from __future__ import annotations

import datetime as dt
import uuid
from typing import Dict, List, Optional

from . import date_utils
from .features import compute_training_features
from .schemas import (
    AdjustTodaysPlanRequest,
    AgentOutputEnvelope,
    DailyAdjustment,
    Decision,
    DecisionWorkout,
    NutritionDirective,
    NutritionPlan,
    ProposeNutritionPlanRequest,
    ProposeWeeklyPlanRequest,
    WeeklyPlan,
    Workout,
    WorkoutContext,
    WorkoutIntensity,
    WorkoutStructure,
    PlannedDetail,
    FuelingHint,
    Guardrail,
    Phase,
    ConstraintApplied,
    WeeklyTargets,
    Explanation,
    GeneratedBy,
    DayPlan,
    Readiness,
    ReadinessSignal,
    DailyExplanation,
    DecisionModification,
)


def _new_workout_id() -> str:
    return str(uuid.uuid4())


def _default_weekly_targets() -> WeeklyTargets:
    return WeeklyTargets(
        sessions={"swim": 2, "bike": 3, "run": 3, "strength": 2, "mobility": 2},
        timeMinutes={"swim": 90, "bike": 240, "run": 180, "strength": 90, "mobility": 60, "total": 660},
        intensityGuidance={
            "run": {"easy": 0.6, "moderate": 0.3, "hard": 0.1},
            "bike": {"z1z2": 0.6, "z3": 0.25, "z4plus": 0.15},
            "swim": {"easy": 0.5, "moderate": 0.35, "hard": 0.15},
        },
    )


def _base_workout(discipline: str, purpose: str, start_time: str, duration: int) -> Workout:
    intensity = WorkoutIntensity(type="rpe", target="RPE 6" if purpose != "recovery" else "RPE 3-4")
    structure = WorkoutStructure(
        warmup=["10 min easy"],
        main=[f"{duration - 20} min steady {purpose}"],
        cooldown=["10 min easy"],
    )
    fueling = FuelingHint(
        pre="200-300 kcal, low fiber",
        during="Electrolytes if >60 min",
        post="25g protein + 1-1.2 g/kg carbs",
    )
    return Workout(
        workoutId=_new_workout_id(),
        discipline=discipline,  # type: ignore
        name=f"{discipline.title()} {purpose}",
        purpose=purpose,  # type: ignore
        planned=PlannedDetail(
            startTime=start_time,
            durationMinutes=duration,
            distanceMiles=None,
            intensity=intensity,
        ),
        structure=structure,
        notes=[],
        fuelingHint=fueling,
        guardrails=[
            Guardrail(type="cap", rule="rpe", value="7"),
        ],
    )


def propose_weekly_plan(
    req: ProposeWeeklyPlanRequest,
    profile: Dict,
    events: List[Dict],
    activities: List[Dict],
    wellness: Optional[Dict],
    model_name: str = "tri-coach-orchestrator",
) -> AgentOutputEnvelope:
    features = compute_training_features(req.weekStartDate, date_utils.format_mmddyyyy(date_utils.parse_mmddyyyy(req.weekStartDate) + dt.timedelta(days=6)), activities)
    start = date_utils.parse_mmddyyyy(req.weekStartDate)
    week_dates = list(date_utils.week_dates(start))
    # Simple deterministic week: alternate run/bike, include swim twice.
    disciplines_cycle = ["run", "bike", "run", "bike", "swim", "strength", "run"]
    purposes_cycle = ["aerobic", "tempo", "aerobic", "threshold", "skills", "strength", "recovery"]
    days: List[DayPlan] = []
    for idx, d in enumerate(week_dates):
        discipline = disciplines_cycle[idx % len(disciplines_cycle)]
        purpose = purposes_cycle[idx % len(purposes_cycle)]
        workout = _base_workout(discipline, purpose, start_time="06:30", duration=60)
        days.append(
            DayPlan(
                day=idx + 1,
                date=date_utils.format_mmddyyyy(d),
                workouts=[workout],
            )
        )
    weekly_plan = WeeklyPlan(
        startDate=req.weekStartDate,
        endDate=date_utils.format_mmddyyyy(week_dates[-1]),
        phase=Phase(name="Build", focus=["aerobic", "threshold"]),
        weekObjectives=req.goals or ["Build aerobic durability", "Maintain speed touch"],
        constraintsApplied=[ConstraintApplied(type="schedule", rule="Balanced across week")],
        weeklyTargets=_default_weekly_targets(),
        days=days,
        reviewChecklist=["One rest-ish day", "Long run not back-to-back with intensity"],
        explanation=Explanation(
            summary="Progressive aerobic focus with controlled threshold touch.",
            keyTradeoffs=["Kept hard sessions limited", "Prioritized consistency"],
            whyNot=["Avoided back-to-back hard days due to recovery risk"],
        ),
        generatedBy=GeneratedBy(
            system="TriCoach",
            model=model_name,
            timestamp=dt.datetime.utcnow().isoformat(),
        ),
    )
    envelope = AgentOutputEnvelope(
        confidence=0.35,
        constraints=[],
        proposal=weekly_plan.model_dump(),
        rationale=["Based on recent load and goals"] if req.goals else ["Default build template"],
        risks=features.get("flags", []),
    )
    return envelope


def adjust_todays_plan(
    req: AdjustTodaysPlanRequest,
    todays_planned: Optional[List[Workout]],
    wellness: Optional[Dict],
    model_name: str = "tri-coach-orchestrator",
) -> AgentOutputEnvelope:
    readiness_status = "green"
    signals: List[ReadinessSignal] = []
    if req.subjective.fatigue >= 7 or req.subjective.soreness >= 7:
        readiness_status = "yellow"
        signals.append(ReadinessSignal(signal="legs_heavy", severity="med"))
    if req.subjective.sleepQuality <= 3 or req.subjective.giStatus == "poor":
        readiness_status = "yellow"
        signals.append(ReadinessSignal(signal="sleep_low", severity="med"))
    if req.subjective.fatigue >= 8 and req.subjective.stress >= 8:
        readiness_status = "red"
        signals.append(ReadinessSignal(signal="pain_flag", severity="high"))

    selected = None
    if todays_planned:
        base = todays_planned[0]
        selected = DecisionWorkout(
            workoutId=base.workoutId,
            discipline=base.discipline,
            name=base.name,
            planned=base.planned.model_dump(),
            structure=base.structure,
        )

    modifications: List[DecisionModification] = []
    guardrails = []
    if readiness_status == "red" and selected:
        modifications.append(DecisionModification(type="reduce_duration", detail="Cut to 50% volume"))
        guardrails.append({"type": "avoid", "rule": "hard_intervals", "value": "true"})

    decision = Decision(
        action="keep" if readiness_status == "green" else "reduce",
        workoutSelected=selected,
        modifications=modifications,
        guardrails=[],
    )

    daily = DailyAdjustment(
        date=req.date,
        input={"subjective": req.subjective, "constraints": req.constraints or {}},  # type: ignore
        readiness=Readiness(status=readiness_status, signals=signals),
        decision=decision,
        nutrition=NutritionDirective(shouldGeneratePlan=True, focus=["carb_support", "hydration"]),
        explanation=DailyExplanation(
            summary="Adjusted based on readiness",
            because=["Subjective inputs considered"],
            watchFor=["Escalating fatigue" if readiness_status != "green" else "None"],
        ),
        audit={"agentsConsulted": [{"agent": "HealthAgent", "confidence": 0.5}, {"agent": "RiskAgent", "confidence": 0.5}]},
    )
    return AgentOutputEnvelope(
        confidence=0.4,
        proposal=daily.model_dump(),
        rationale=["Adjusted per subjective readiness"],
        risks=["readiness_red"] if readiness_status == "red" else [],
    )


def propose_nutrition_plan(req: ProposeNutritionPlanRequest, model_name: str = "tri-coach-orchestrator") -> AgentOutputEnvelope:
    per_workout = []
    for w in req.workouts:
        per_workout.append(
            {
                "workoutId": w.workoutId,
                "pre": [
                    {"timeMinutesBefore": 90, "item": "Bagel + honey", "carbs_g": 60, "protein_g": 5, "notes": "Low fiber"},
                ],
                "during": [
                    {"everyMinutes": 25, "item": "Drink mix", "carbs_g_per_hour": 60, "sodium_mg_per_hour": 600, "fluid_oz_per_hour": 20}
                ],
                "post": [
                    {"timeMinutesAfter": 30, "item": "Protein shake + fruit", "carbs_g": 60, "protein_g": 25, "notes": "Replenish glycogen"}
                ],
                "giFallback": [
                    {"trigger": "nausea", "do": "Switch to water + small sips, reduce intensity"},
                ],
            }
        )
    plan = NutritionPlan(
        date=req.date,
        planId=str(uuid.uuid4()),
        context={"workouts": [w.model_dump() for w in req.workouts], "giStatus": "ok", "sweatProfile": "average", "heat": "unknown"},
        dailyPriorities=["Fuel before long sessions", "Hydrate throughout day"],
        perWorkout=per_workout,  # type: ignore
        hydrationAllDay={"fluid_oz_total_range": [80, 110], "sodium_mg_total_range": [2000, 3500], "notes": ["Increase in heat"]},
        shoppingPrep=["Electrolyte mix", "Rice cakes", "Fruit", "Lean protein"],
        exclusions=["High-fiber pre-session if GI sensitive"],
        generatedBy={"model": model_name, "timestamp": dt.datetime.utcnow().isoformat()},
    )
    return AgentOutputEnvelope(
        confidence=0.45,
        proposal=plan.model_dump(),
        rationale=["Standard endurance fueling template"],
        risks=[],
    )

