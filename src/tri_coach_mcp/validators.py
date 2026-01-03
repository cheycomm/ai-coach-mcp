from __future__ import annotations

import datetime as dt
from typing import Dict, List, Optional

from . import date_utils
from .schemas import DailyAdjustment, NutritionPlan, WeeklyPlan


def validate_weekly_plan(plan: WeeklyPlan, discipline_caps: Optional[Dict[str, int]] = None) -> None:
    errors: List[str] = []
    start = date_utils.parse_mmddyyyy(plan.startDate)
    end = date_utils.parse_mmddyyyy(plan.endDate)
    if not date_utils.is_monday(start):
        errors.append("startDate must be a Monday")
    if end != start + dt.timedelta(days=6):
        errors.append("endDate must be startDate + 6 days")

    date_map = {d.day: d.date for d in plan.days}
    for day in plan.days:
        expected_date = start + dt.timedelta(days=day.day - 1)
        if date_utils.parse_mmddyyyy(day.date) != expected_date:
            errors.append(f"day {day.day} date must equal startDate + {day.day - 1} days")
        for w in day.workouts:
            if w.planned.durationMinutes < 0:
                errors.append(f"workout {w.workoutId} durationMinutes cannot be negative")
            if discipline_caps and w.discipline in discipline_caps:
                cap = discipline_caps[w.discipline]
                if w.planned.durationMinutes > cap:
                    errors.append(f"workout {w.workoutId} exceeds cap for {w.discipline} ({cap} min)")
    if len(date_map) != len(plan.days):
        errors.append("duplicate day numbers in plan")
    if errors:
        raise ValueError("; ".join(errors))


def _is_hard_intensity(target: str) -> bool:
    target_lower = target.lower()
    hard_tokens = ["z4", "z5", "vo2", "hard", "rpe 8", "rpe 9", "rpe10", "rpe 10"]
    return any(tok in target_lower for tok in hard_tokens)


def validate_daily_decision(decision: DailyAdjustment) -> None:
    errors: List[str] = []
    if decision.readiness.status == "red":
        sel = decision.decision.workoutSelected
        if sel:
            purpose = getattr(sel, "purpose", None) or sel.planned.get("purpose") if isinstance(sel.planned, dict) else None
            if purpose and purpose in {"threshold", "vo2", "speed"}:
                errors.append("readiness red cannot schedule hard purpose")
            intensity_target = None
            if isinstance(sel.planned, dict):
                intensity_target = sel.planned.get("intensity", {}).get("target")
            if intensity_target and _is_hard_intensity(intensity_target):
                errors.append("readiness red cannot schedule hard intensity")
    if errors:
        raise ValueError("; ".join(errors))


def validate_nutrition_plan(plan: NutritionPlan) -> None:
    errors: List[str] = []
    gi_status = None
    if isinstance(plan.context, dict):
        gi_status = plan.context.get("giStatus")
    unsafe_keywords = ["bean", "broccoli", "cabbage", "fried", "cream", "butter", "high-fiber"]
    if gi_status == "poor":
        for pw in plan.perWorkout:
            for pre in pw.pre:
                text = pre.item.lower()
                if any(k in text for k in unsafe_keywords):
                    errors.append("giStatus=poor disallows high-fiber/high-fat pre items")
    if errors:
        raise ValueError("; ".join(errors))

