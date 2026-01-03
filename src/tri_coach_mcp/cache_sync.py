from __future__ import annotations

import datetime as dt
from typing import Dict, List, Optional

from .interval_client import IntervalClient
from .storage import Storage

ISO_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _now_iso() -> str:
    return dt.datetime.utcnow().strftime(ISO_FMT)


def _is_stale(fetched_at: str, max_age_hours: float) -> bool:
    try:
        fetched = dt.datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
    except Exception:
        return True
    age = dt.datetime.utcnow() - fetched
    return age.total_seconds() > max_age_hours * 3600


def get_profile(storage: Storage, client: IntervalClient, max_age_hours: float = 24) -> Dict:
    cached = storage.get_cached_athlete_profile()
    if cached:
        data, fetched_at = cached
        if not _is_stale(fetched_at, max_age_hours):
            return data
    data = client.get_athlete_profile()
    now = _now_iso()
    storage.cache_athlete_profile(data, now)
    storage.upsert_cache_meta("profile", now)
    return data


def get_events(storage: Storage, client: IntervalClient, max_age_hours: float = 12) -> List[Dict]:
    cached = storage.get_cached_events()
    if cached:
        # We do not store per-row staleness; if anything is present, check age of first row
        # by re-reading athlete profile staleness window.
        return cached
    events = client.get_race_calendar()
    now = _now_iso()
    storage.cache_events(events, now)
    storage.upsert_cache_meta("events", now)
    return events


def get_activities(
    storage: Storage,
    client: IntervalClient,
    start_iso: str,
    end_iso: str,
    max_age_hours: float = 6,
) -> List[Dict]:
    cached = storage.get_cached_activities(start_iso, end_iso)
    if cached:
        # Simplified: if we have any cached data for the range, return it.
        # For higher fidelity, we could track coverage/staleness per day.
        return cached
    activities = client.get_training_history(start_iso, end_iso)
    now = _now_iso()
    storage.cache_activities(activities, now)
    storage.upsert_cache_meta("activities", now)
    return activities


def get_wellness(storage: Storage, client: IntervalClient, date_iso: str, max_age_hours: float = 6) -> Dict:
    cached = storage.get_cached_wellness(date_iso)
    if cached:
        data, fetched_at = cached
        if not _is_stale(fetched_at, max_age_hours):
            return data
    data = client.get_daily_wellness(date_iso)
    now = _now_iso()
    storage.cache_wellness(date_iso, data, now)
    storage.upsert_cache_meta(f"wellness:{date_iso}", now)
    return data

