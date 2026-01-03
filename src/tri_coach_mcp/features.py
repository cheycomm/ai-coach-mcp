from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List

from . import date_utils


def _get_minutes(act: Dict[str, Any]) -> float:
    if "duration" in act and isinstance(act["duration"], (int, float)):
        return float(act["duration"]) / 60.0
    if "moving_time" in act and isinstance(act["moving_time"], (int, float)):
        return float(act["moving_time"]) / 60.0
    if "elapsed_time" in act and isinstance(act["elapsed_time"], (int, float)):
        return float(act["elapsed_time"]) / 60.0
    return 0.0


def _get_load(act: Dict[str, Any]) -> float:
    if "tss" in act and isinstance(act["tss"], (int, float)):
        return float(act["tss"])
    minutes = _get_minutes(act)
    intensity_factor = act.get("intensity_factor") or act.get("if") or 1.0
    try:
        intensity_factor = float(intensity_factor)
    except Exception:
        intensity_factor = 1.0
    return minutes * intensity_factor


def _get_zone(act: Dict[str, Any]) -> str:
    val = str(act.get("intensity", "")).lower()
    if "easy" in val or "z1" in val or "z2" in val:
        return "easy"
    if "moderate" in val or "tempo" in val or "z3" in val:
        return "moderate"
    if "hard" in val or "z4" in val or "z5" in val or "vo2" in val:
        return "hard"
    return "easy"


def _discipline(act: Dict[str, Any]) -> str:
    sport = str(act.get("sport", act.get("type", ""))).lower()
    if "run" in sport:
        return "run"
    if "ride" in sport or "bike" in sport or "cycle" in sport:
        return "bike"
    if "swim" in sport:
        return "swim"
    if "strength" in sport or "gym" in sport:
        return "strength"
    return "other"


def compute_training_features(start_date: str, end_date: str, activities: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute simple load/intensity/trend flags from activities."""
    start = date_utils.parse_mmddyyyy(start_date)
    end = date_utils.parse_mmddyyyy(end_date)

    # Aggregate load
    total_load = 0.0
    daily_load: Dict[dt.date, float] = {}
    intensity_dist = {
        "run": {"easy": 0.0, "moderate": 0.0, "hard": 0.0},
        "bike": {"z1z2": 0.0, "z3": 0.0, "z4plus": 0.0},
        "swim": {"easy": 0.0, "moderate": 0.0, "hard": 0.0},
    }

    for act in activities:
        load = _get_load(act)
        total_load += load
        date_iso = act.get("date") or act.get("start_date_local") or act.get("start_date")
        try:
            act_date = dt.date.fromisoformat(str(date_iso)[:10]) if date_iso else None
        except Exception:
            act_date = None
        if act_date:
            daily_load[act_date] = daily_load.get(act_date, 0.0) + load
        disc = _discipline(act)
        zone = _get_zone(act)
        if disc == "run":
            intensity_dist["run"][zone] = intensity_dist["run"].get(zone, 0.0) + load
        if disc == "bike":
            key = "z1z2" if zone == "easy" else "z3" if zone == "moderate" else "z4plus"
            intensity_dist["bike"][key] = intensity_dist["bike"].get(key, 0.0) + load
        if disc == "swim":
            intensity_dist["swim"][zone] = intensity_dist["swim"].get(zone, 0.0) + load

    # Trends: acute/chronic load
    def sum_window(days: int) -> float:
        cutoff = end - dt.timedelta(days=days - 1)
        return sum(load for d, load in daily_load.items() if d >= cutoff and d <= end)

    acute = sum_window(7)
    chronic = sum_window(28)
    acute_chronic_ratio = acute / chronic if chronic > 0 else None
    monotony = None
    if acute > 0:
        loads = [daily_load.get(end - dt.timedelta(days=i), 0.0) for i in range(7)]
        avg = sum(loads) / 7.0
        variance = sum((l - avg) ** 2 for l in loads) / 7.0
        std = variance ** 0.5
        if std > 0:
            monotony = avg / std

    flags = []
    if acute_chronic_ratio and acute_chronic_ratio > 1.5:
        flags.append("rapid_ramp")
    if monotony and monotony > 2.0:
        flags.append("high_monotony")
    if total_load == 0:
        flags.append("missing_data")

    return {
        "load": {"total": total_load, "acute_7d": acute, "chronic_28d": chronic},
        "intensityDistribution": intensity_dist,
        "trends": {"acute_chronic_ratio": acute_chronic_ratio, "monotony": monotony},
        "flags": flags,
    }

