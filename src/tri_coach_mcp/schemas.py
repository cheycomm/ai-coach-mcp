from __future__ import annotations

import datetime as dt
import re
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

DATE_RE = re.compile(r"^\\d{2}/\\d{2}/\\d{4}$")
TIME_RE = re.compile(r"^\\d{2}:\\d{2}$")


def _validate_date_str(v: str) -> str:
    if not DATE_RE.match(v):
        raise ValueError("date must be MM/DD/YYYY")
    return v


def _validate_time_str(v: str) -> str:
    if not TIME_RE.match(v):
        raise ValueError("time must be HH:MM (24h)")
    hh, mm = map(int, v.split(":"))
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        raise ValueError("time out of range")
    return v


# --- Envelope -----------------------------------------------------------
class AgentOutputEnvelope(BaseModel):
    agent: str = "TrainingAgent"
    version: str = "1.0"
    status: Literal["ok", "error"] = "ok"
    confidence: float = 0.0
    constraints: List[str] = Field(default_factory=list)
    proposal: Dict[str, Any] = Field(default_factory=dict)
    rationale: List[str] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)


# --- Weekly plan --------------------------------------------------------
class Phase(BaseModel):
    name: Literal["Base", "Build", "Peak", "Taper", "Recovery", "Maintenance"]
    focus: List[Literal["aerobic", "threshold", "speed", "technique", "strength", "recovery"]]


class ConstraintApplied(BaseModel):
    type: Literal["schedule", "health", "risk", "preference"]
    rule: str


class IntensityGuidanceRun(BaseModel):
    easy: float
    moderate: float
    hard: float


class IntensityGuidanceBike(BaseModel):
    z1z2: float
    z3: float
    z4plus: float


class IntensityGuidanceSwim(BaseModel):
    easy: float
    moderate: float
    hard: float


class WeeklyTargets(BaseModel):
    sessions: Dict[str, int]
    timeMinutes: Dict[str, int]
    intensityGuidance: Dict[str, Dict[str, float]]


class WorkoutIntensity(BaseModel):
    type: Literal["hr", "power", "pace", "rpe"]
    target: str


class WorkoutStructure(BaseModel):
    warmup: List[str] = Field(default_factory=list)
    main: List[str] = Field(default_factory=list)
    cooldown: List[str] = Field(default_factory=list)


class Guardrail(BaseModel):
    type: Literal["cap", "avoid", "must"]
    rule: str
    value: str


class FuelingHint(BaseModel):
    pre: str
    during: str
    post: str


class PlannedDetail(BaseModel):
    startTime: str
    durationMinutes: int
    distanceMiles: Optional[float] = None
    intensity: WorkoutIntensity

    @field_validator("startTime")
    @classmethod
    def _validate_time(cls, v: str) -> str:
        return _validate_time_str(v)

    @field_validator("durationMinutes")
    @classmethod
    def _non_negative(cls, v: int) -> int:
        if v < 0:
            raise ValueError("durationMinutes must be non-negative")
        return v


class Workout(BaseModel):
    workoutId: str
    discipline: Literal["swim", "bike", "run", "strength", "mobility"]
    name: str
    purpose: Literal["aerobic", "tempo", "threshold", "vo2", "speed", "skills", "recovery", "strength"]
    planned: PlannedDetail
    structure: WorkoutStructure
    notes: List[str] = Field(default_factory=list)
    fuelingHint: Optional[FuelingHint] = None
    guardrails: List[Guardrail] = Field(default_factory=list)


class DayPlan(BaseModel):
    day: int
    date: str
    workouts: List[Workout]

    @field_validator("day")
    @classmethod
    def _day_range(cls, v: int) -> int:
        if v < 1 or v > 7:
            raise ValueError("day must be 1-7")
        return v

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


class Explanation(BaseModel):
    summary: str
    keyTradeoffs: List[str]
    whyNot: List[str]


class GeneratedBy(BaseModel):
    system: str
    model: str
    timestamp: str


class WeeklyPlan(BaseModel):
    schemaVersion: str = "1.0"
    startDate: str
    endDate: str
    phase: Phase
    weekObjectives: List[str]
    constraintsApplied: List[ConstraintApplied]
    weeklyTargets: WeeklyTargets
    days: List[DayPlan]
    reviewChecklist: List[str]
    explanation: Explanation
    generatedBy: GeneratedBy

    @field_validator("startDate", "endDate")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


# --- Daily adjustment ---------------------------------------------------
class Subjective(BaseModel):
    fatigue: int
    soreness: int
    stress: int
    sleepQuality: int
    motivation: int
    giStatus: Literal["good", "ok", "poor"]
    notes: str


class Constraints(BaseModel):
    timeAvailableMinutes: int
    equipment: List[Literal["trainer", "roadbike", "pool", "track", "gym"]] = Field(default_factory=list)
    weather: Literal["unknown", "good", "bad"]


class ReadinessSignal(BaseModel):
    signal: Literal["resting_hr_up", "sleep_low", "legs_heavy", "gi_flare", "pain_flag"]
    severity: Literal["low", "med", "high"]


class DecisionWorkout(BaseModel):
    workoutId: str
    discipline: Literal["swim", "bike", "run", "strength", "mobility"]
    name: str
    planned: Dict[str, Any]
    structure: WorkoutStructure


class DecisionModification(BaseModel):
    type: Literal["reduce_duration", "reduce_intensity", "replace_intervals", "move_day"]
    detail: str


class DecisionGuardrail(BaseModel):
    type: Literal["cap", "avoid", "must"]
    rule: str
    value: str


class Decision(BaseModel):
    action: Literal["keep", "modify", "swap", "reduce", "rest"]
    workoutSelected: Optional[DecisionWorkout] = None
    modifications: List[DecisionModification] = Field(default_factory=list)
    guardrails: List[DecisionGuardrail] = Field(default_factory=list)


class AuditAgent(BaseModel):
    agent: Literal["HealthAgent", "RiskAgent"]
    confidence: float


class DailyExplanation(BaseModel):
    summary: str
    because: List[str]
    watchFor: List[str]


class DailyInput(BaseModel):
    subjective: Subjective
    constraints: Constraints


class Readiness(BaseModel):
    status: Literal["green", "yellow", "red"]
    signals: List[ReadinessSignal]


class NutritionDirective(BaseModel):
    shouldGeneratePlan: bool
    focus: List[Literal["carb_support", "hydration", "low_fodmap", "electrolytes"]]


class DailyAdjustment(BaseModel):
    schemaVersion: str = "1.0"
    date: str
    input: DailyInput
    readiness: Readiness
    decision: Decision
    nutrition: NutritionDirective
    explanation: DailyExplanation
    audit: Dict[str, Any]

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


# --- Nutrition plan -----------------------------------------------------
class WorkoutContext(BaseModel):
    workoutId: str
    discipline: Literal["swim", "bike", "run", "strength", "mobility"]
    durationMinutes: int
    purpose: str


class NutritionItemPre(BaseModel):
    timeMinutesBefore: int
    item: str
    carbs_g: int
    protein_g: int
    notes: str


class NutritionItemDuring(BaseModel):
    everyMinutes: int
    item: str
    carbs_g_per_hour: int
    sodium_mg_per_hour: int
    fluid_oz_per_hour: int


class NutritionItemPost(BaseModel):
    timeMinutesAfter: int
    item: str
    carbs_g: int
    protein_g: int
    notes: str


class NutritionFallback(BaseModel):
    trigger: Literal["cramps", "nausea", "diarrhea", "bloating"]
    do: str


class PerWorkoutNutrition(BaseModel):
    workoutId: str
    pre: List[NutritionItemPre]
    during: List[NutritionItemDuring]
    post: List[NutritionItemPost]
    giFallback: List[NutritionFallback]


class HydrationAllDay(BaseModel):
    fluid_oz_total_range: List[int]
    sodium_mg_total_range: List[int]
    notes: List[str]


class NutritionPlan(BaseModel):
    schemaVersion: str = "1.0"
    date: str
    planId: str
    context: Dict[str, Any]
    dailyPriorities: List[str]
    perWorkout: List[PerWorkoutNutrition]
    hydrationAllDay: HydrationAllDay
    shoppingPrep: List[str]
    exclusions: List[str]
    generatedBy: Dict[str, Any]

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


# --- Tool request payloads ---------------------------------------------
class TrainingHistoryRequest(BaseModel):
    startDate: str
    endDate: str

    @model_validator(mode="after")
    def _dates(self):
        self.startDate = _validate_date_str(self.startDate)
        self.endDate = _validate_date_str(self.endDate)
        return self


class DailyWellnessRequest(BaseModel):
    date: str

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


class ComputeTrainingFeaturesRequest(BaseModel):
    startDate: str
    endDate: str

    @model_validator(mode="after")
    def _dates(self):
        self.startDate = _validate_date_str(self.startDate)
        self.endDate = _validate_date_str(self.endDate)
        return self


class ProposeWeeklyPlanRequest(BaseModel):
    weekStartDate: str
    goals: Optional[List[str]] = None

    @field_validator("weekStartDate")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


class AdjustTodaysPlanRequest(BaseModel):
    date: str
    subjective: Subjective
    constraints: Optional[Constraints] = None

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


class ProposeNutritionPlanRequest(BaseModel):
    date: str
    workouts: List[WorkoutContext]

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


class SaveWeeklyPlanRequest(BaseModel):
    weekStartDate: str
    plan: WeeklyPlan
    idempotencyKey: Optional[str] = None
    dryRun: Optional[bool] = False

    @field_validator("weekStartDate")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


class SaveDailyDecisionRequest(BaseModel):
    date: str
    decision: DailyAdjustment
    idempotencyKey: Optional[str] = None
    dryRun: Optional[bool] = False

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)


class LogWorkoutResultRequest(BaseModel):
    dateTime: str
    workoutId: Optional[str] = None
    outcome: Dict[str, Any]
    idempotencyKey: Optional[str] = None
    dryRun: Optional[bool] = False


class LogNutritionResultRequest(BaseModel):
    date: str
    planId: Optional[str] = None
    outcome: Dict[str, Any]
    idempotencyKey: Optional[str] = None
    dryRun: Optional[bool] = False

    @field_validator("date")
    @classmethod
    def _date_fmt(cls, v: str) -> str:
        return _validate_date_str(v)

