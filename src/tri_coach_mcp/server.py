from __future__ import annotations

import datetime as dt
import json
from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import Context, FastMCP

from .cache_sync import get_activities, get_events, get_profile, get_wellness
from .date_utils import format_mmddyyyy, parse_mmddyyyy, to_iso_date
from .errors import structured_error
from .features import compute_training_features
from .idempotency import derive_key
from .interval_client import IntervalClient, build_client
from .orchestrators import adjust_todays_plan, propose_nutrition_plan, propose_weekly_plan
from .schemas import (
    AdjustTodaysPlanRequest,
    AgentOutputEnvelope,
    ComputeTrainingFeaturesRequest,
    DailyWellnessRequest,
    LogNutritionResultRequest,
    LogWorkoutResultRequest,
    ProposeNutritionPlanRequest,
    ProposeWeeklyPlanRequest,
    SaveDailyDecisionRequest,
    SaveWeeklyPlanRequest,
    TrainingHistoryRequest,
)
from .storage import Storage
from .validators import validate_daily_decision, validate_nutrition_plan, validate_weekly_plan

mcp = FastMCP("tri-coach-mcp")

_storage: Optional[Storage] = None
_client: Optional[IntervalClient] = None


def storage() -> Storage:
    global _storage
    if _storage is None:
        _storage = Storage()
    return _storage


def client() -> IntervalClient:
    global _client
    if _client is None:
        _client = build_client()
    return _client


def _mmdd_to_iso(date_str: str) -> str:
    return to_iso_date(parse_mmddyyyy(date_str))


def _now_iso() -> str:
    return dt.datetime.utcnow().isoformat()


@mcp.tool()
def getAthleteProfile(ctx: Context) -> Dict[str, Any]:
    return get_profile(storage(), client())


@mcp.tool()
def getRaceCalendar(ctx: Context) -> List[Dict[str, Any]]:
    return get_events(storage(), client())


@mcp.tool()
def getTrainingHistory(ctx: Context, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    req = TrainingHistoryRequest(**payload)
    return get_activities(storage(), client(), _mmdd_to_iso(req.startDate), _mmdd_to_iso(req.endDate))


@mcp.tool()
def getDailyWellness(ctx: Context, payload: Dict[str, Any]) -> Dict[str, Any]:
    req = DailyWellnessRequest(**payload)
    return get_wellness(storage(), client(), _mmdd_to_iso(req.date))


@mcp.tool()
def computeTrainingFeatures(ctx: Context, payload: Dict[str, Any]) -> Dict[str, Any]:
    req = ComputeTrainingFeaturesRequest(**payload)
    acts = get_activities(storage(), client(), _mmdd_to_iso(req.startDate), _mmdd_to_iso(req.endDate))
    return compute_training_features(req.startDate, req.endDate, acts)


@mcp.tool()
def proposeWeeklyPlan(ctx: Context, payload: Dict[str, Any]) -> AgentOutputEnvelope:
    req = ProposeWeeklyPlanRequest(**payload)
    prof = get_profile(storage(), client())
    events = get_events(storage(), client())
    acts = get_activities(storage(), client(), _mmdd_to_iso(req.weekStartDate), _mmdd_to_iso(req.weekStartDate))
    wellness = get_wellness(storage(), client(), _mmdd_to_iso(req.weekStartDate))
    return propose_weekly_plan(req, prof, events, acts, wellness)


@mcp.tool()
def adjustTodaysPlan(ctx: Context, payload: Dict[str, Any]) -> AgentOutputEnvelope:
    req = AdjustTodaysPlanRequest(**payload)
    wellness = get_wellness(storage(), client(), _mmdd_to_iso(req.date))
    return adjust_todays_plan(req, todays_planned=None, wellness=wellness)


@mcp.tool()
def proposeNutritionPlan(ctx: Context, payload: Dict[str, Any]) -> AgentOutputEnvelope:
    req = ProposeNutritionPlanRequest(**payload)
    return propose_nutrition_plan(req)


@mcp.tool()
def getSystemState(ctx: Context) -> Dict[str, Any]:
    st = storage()
    cache_meta = st.get_cache_meta()
    pending = st.count_publish_jobs("pending")
    failed = st.count_publish_jobs("failed")
    db_ok = True
    interval_ok = False
    try:
        interval_ok = client().check_auth()
    except Exception:
        interval_ok = False
    return {
        "cache": cache_meta,
        "publishJobs": {"pending": pending, "failed": failed},
        "db": {"reachable": db_ok},
        "interval": {"authOk": interval_ok},
    }


def _planned_payload_for_interval(day_date: dt.date, workout: Dict[str, Any]) -> Dict[str, Any]:
    start_time = workout["planned"]["startTime"]
    # Combine date and time into ISO start datetime
    start_dt = dt.datetime.combine(day_date, dt.time.fromisoformat(start_time))
    return {
        "name": workout["name"],
        "sport": workout["discipline"],
        "start_date_local": start_dt.isoformat(),
        "duration_minutes": workout["planned"]["durationMinutes"],
        "structure": workout.get("structure"),
        "notes": "; ".join(workout.get("notes", [])),
    }


@mcp.tool()
def saveWeeklyPlan(ctx: Context, payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        req = SaveWeeklyPlanRequest(**payload)
        plan = req.plan
        validate_weekly_plan(plan)
        c = client()
        st = storage()
        plan_dump = plan.model_dump()
        idem = derive_key(f"weekly:{req.weekStartDate}", plan_dump, req.idempotencyKey)
        ops: List[Dict[str, Any]] = []
        for day in plan.days:
            day_date = parse_mmddyyyy(day.date)
            for w in day.workouts:
                body = _planned_payload_for_interval(day_date, w.model_dump())
                ops.append({"workoutId": w.workoutId, "payload": body})
        if req.dryRun:
            return {"status": "ok", "dryRun": True, "plannedIntervalWrites": ops, "idempotencyKey": idem}

        st.upsert_publish_job(idem, "weekly_plan", "pending", None, req.weekStartDate, None, _now_iso())
        for op in ops:
            body = op["payload"]
            wid = op["workoutId"]
            existing = st.get_workout_mapping(wid)
            if existing:
                resp = c.update_planned_workout(existing, body)
                interval_id = existing
            else:
                resp = c.create_planned_workout(body)
                interval_id = str(resp.get("id") or resp.get("uuid") or "")
            if interval_id:
                st.upsert_workout_mapping(wid, interval_id, body.get("start_date_local", ""))

        st.insert_weekly_plan(req.weekStartDate, plan_dump, _now_iso(), idem)
        st.upsert_publish_job(idem, "weekly_plan", "published", None, req.weekStartDate, None, _now_iso())
        st.insert_snapshot(
            idem,
            "weekly_plan",
            inputs={},
            features={},
            envelope={"constraints": [], "rationale": [], "risks": [], "confidence": 0.0},
            guardrails=[],
            created_at=_now_iso(),
        )
        return {"status": "ok", "idempotencyKey": idem}
    except Exception as exc:
        try:
            st.upsert_publish_job(idem, "weekly_plan", "failed", None, req.weekStartDate, str(exc), _now_iso())  # type: ignore
        except Exception:
            pass
        return structured_error(exc)


@mcp.tool()
def saveDailyDecision(ctx: Context, payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        req = SaveDailyDecisionRequest(**payload)
        decision = req.decision
        validate_daily_decision(decision)
        idem = derive_key(f"daily:{req.date}", decision.model_dump(), req.idempotencyKey)
        if req.dryRun:
            return {"status": "ok", "dryRun": True, "plannedWrites": ["daily_decisions"], "idempotencyKey": idem}
        storage().insert_daily_decision(req.date, decision.model_dump(), _now_iso(), idem)
        storage().insert_snapshot(
            idem,
            "daily_decision",
            inputs={"subjective": decision.input.subjective.model_dump(), "constraints": decision.input.constraints.model_dump() if decision.input.constraints else {}},
            features={},
            envelope={"constraints": decision.explanation.watchFor, "rationale": decision.explanation.because, "risks": decision.readiness.signals, "confidence": 0.0},
            guardrails=[g for g in decision.decision.guardrails],
            created_at=_now_iso(),
        )
        return {"status": "ok", "idempotencyKey": idem}
    except Exception as exc:
        return structured_error(exc)


@mcp.tool()
def logWorkoutResult(ctx: Context, payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        req = LogWorkoutResultRequest(**payload)
        st = storage()
        idem = derive_key(f"workout:{req.workoutId or req.dateTime}", req.outcome, req.idempotencyKey)
        if req.dryRun:
            return {"status": "ok", "dryRun": True, "plannedWrites": ["workout_results"], "notes": bool(req.workoutId), "idempotencyKey": idem}
        st.insert_workout_result(req.dateTime, req.outcome, _now_iso(), req.workoutId, idem)
        if req.workoutId:
            interval_id = st.get_workout_mapping(req.workoutId)
            if interval_id:
                note = f"Outcome: {json.dumps(req.outcome)}"
                try:
                    client().attach_note_to_activity(interval_id, note)
                except Exception:
                    pass
        return {"status": "ok"}
    except Exception as exc:
        return structured_error(exc)


@mcp.tool()
def logNutritionResult(ctx: Context, payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        req = LogNutritionResultRequest(**payload)
        idem = derive_key(f"nutrition:{req.planId or req.date}", req.outcome, req.idempotencyKey)
        if req.dryRun:
            return {"status": "ok", "dryRun": True, "plannedWrites": ["nutrition_results"], "idempotencyKey": idem}
        storage().insert_nutrition_result(req.date, req.outcome, _now_iso(), req.planId, idem)
        return {"status": "ok", "idempotencyKey": idem}
    except Exception as exc:
        return structured_error(exc)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

