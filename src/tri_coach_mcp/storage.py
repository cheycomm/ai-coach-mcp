from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Tuple

from .migrations import apply_migrations

DEFAULT_DB_PATH = os.getenv("TRICOACH_DB_PATH", "data/tricoach.sqlite")


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _json_loads(value: str) -> Any:
    return json.loads(value)


class Storage:
    """SQLite storage for cache + coach artifacts + ID mappings."""

    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = db_path or DEFAULT_DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with self._connect() as conn:
            cur = conn.cursor()
            cur.executescript(
                """
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS cache_athlete_profile (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cache_events (
                    id TEXT PRIMARY KEY,
                    data TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cache_activities (
                    interval_id TEXT PRIMARY KEY,
                    date TEXT,
                    data TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS cache_wellness (
                    date TEXT PRIMARY KEY,
                    data TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS weekly_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    week_start TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS daily_decisions (
                    date TEXT PRIMARY KEY,
                    decision_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS nutrition_plans (
                    plan_id TEXT PRIMARY KEY,
                    date TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS nutrition_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    plan_id TEXT,
                    outcome_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workout_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dateTime TEXT NOT NULL,
                    workout_id TEXT,
                    outcome_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS id_map_workouts (
                    workout_id TEXT PRIMARY KEY,
                    interval_planned_id TEXT NOT NULL,
                    date TEXT NOT NULL,
                    UNIQUE(workout_id)
                );
                """
            )
            conn.commit()
            apply_migrations(conn)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    # --- cache operations -----------------------------------------------
    def cache_athlete_profile(self, data: Dict[str, Any], fetched_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "REPLACE INTO cache_athlete_profile (id, data, fetched_at) VALUES (1, ?, ?)",
                (_json_dumps(data), fetched_at),
            )
            conn.commit()

    def get_cached_athlete_profile(self) -> Optional[Tuple[Dict[str, Any], str]]:
        with self._connect() as conn:
            row = conn.execute("SELECT data, fetched_at FROM cache_athlete_profile WHERE id=1").fetchone()
            if not row:
                return None
            return _json_loads(row["data"]), row["fetched_at"]

    def cache_events(self, events: List[Dict[str, Any]], fetched_at: str) -> None:
        with self._connect() as conn:
            conn.executemany(
                "REPLACE INTO cache_events (id, data, fetched_at) VALUES (?, ?, ?)",
                [(str(ev.get("id") or ev.get("uuid")), _json_dumps(ev), fetched_at) for ev in events],
            )
            conn.commit()

    def get_cached_events(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT data FROM cache_events").fetchall()
            return [_json_loads(r["data"]) for r in rows]

    def cache_activities(self, activities: List[Dict[str, Any]], fetched_at: str) -> None:
        with self._connect() as conn:
            conn.executemany(
                "REPLACE INTO cache_activities (interval_id, date, data, fetched_at) VALUES (?, ?, ?, ?)",
                [
                    (
                        str(act.get("id") or act.get("uuid")),
                        act.get("date"),
                        _json_dumps(act),
                        fetched_at,
                    )
                    for act in activities
                ],
            )
            conn.commit()

    def get_cached_activities(self, start_iso: str, end_iso: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT data FROM cache_activities WHERE date BETWEEN ? AND ?",
                (start_iso, end_iso),
            ).fetchall()
            return [_json_loads(r["data"]) for r in rows]

    def cache_wellness(self, date_iso: str, data: Dict[str, Any], fetched_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "REPLACE INTO cache_wellness (date, data, fetched_at) VALUES (?, ?, ?)",
                (date_iso, _json_dumps(data), fetched_at),
            )
            conn.commit()

    def get_cached_wellness(self, date_iso: str) -> Optional[Tuple[Dict[str, Any], str]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT data, fetched_at FROM cache_wellness WHERE date = ?", (date_iso,)
            ).fetchone()
            if not row:
                return None
            return _json_loads(row["data"]), row["fetched_at"]

    # --- artifacts ------------------------------------------------------
    def insert_weekly_plan(self, week_start: str, plan_json: Dict[str, Any], created_at: str, idempotency_key: Optional[str] = None) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT OR REPLACE INTO weekly_plans (week_start, plan_json, created_at, idempotency_key) VALUES (?, ?, ?, ?)",
                (week_start, _json_dumps(plan_json), created_at, idempotency_key),
            )
            conn.commit()
            return cur.lastrowid

    def insert_daily_decision(self, date: str, decision_json: Dict[str, Any], created_at: str, idempotency_key: Optional[str] = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "REPLACE INTO daily_decisions (date, decision_json, created_at, idempotency_key) VALUES (?, ?, ?, ?)",
                (date, _json_dumps(decision_json), created_at, idempotency_key),
            )
            conn.commit()

    def insert_nutrition_plan(self, plan_id: str, date: str, plan_json: Dict[str, Any], created_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "REPLACE INTO nutrition_plans (plan_id, date, plan_json, created_at) VALUES (?, ?, ?, ?)",
                (plan_id, date, _json_dumps(plan_json), created_at),
            )
            conn.commit()

    def insert_nutrition_result(self, date: str, outcome_json: Dict[str, Any], created_at: str, plan_id: Optional[str] = None, idempotency_key: Optional[str] = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO nutrition_results (date, plan_id, outcome_json, created_at, idempotency_key) VALUES (?, ?, ?, ?, ?)",
                (date, plan_id, _json_dumps(outcome_json), created_at, idempotency_key),
            )
            conn.commit()

    def insert_workout_result(self, date_time: str, outcome_json: Dict[str, Any], created_at: str, workout_id: Optional[str] = None, idempotency_key: Optional[str] = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO workout_results (dateTime, workout_id, outcome_json, created_at, idempotency_key) VALUES (?, ?, ?, ?, ?)",
                (date_time, workout_id, _json_dumps(outcome_json), created_at, idempotency_key),
            )
            conn.commit()

    # --- ID mappings ----------------------------------------------------
    def upsert_workout_mapping(self, workout_id: str, interval_planned_id: str, date: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "REPLACE INTO id_map_workouts (workout_id, interval_planned_id, date) VALUES (?, ?, ?)",
                (workout_id, interval_planned_id, date),
            )
            conn.commit()

    def get_workout_mapping(self, workout_id: str) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT interval_planned_id FROM id_map_workouts WHERE workout_id = ?",
                (workout_id,),
            ).fetchone()
            if not row:
                return None
            return row["interval_planned_id"]

    # --- snapshots / jobs ------------------------------------------------
    def upsert_cache_meta(self, resource: str, last_sync_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "REPLACE INTO cache_meta (resource, last_sync_at) VALUES (?, ?)",
                (resource, last_sync_at),
            )
            conn.commit()

    def get_cache_meta(self) -> Dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT resource, last_sync_at FROM cache_meta").fetchall()
            return {r["resource"]: r["last_sync_at"] for r in rows}

    def upsert_publish_job(self, idempotency_key: str, kind: str, status: str, plan_hash: Optional[str], week_start: Optional[str], last_error: Optional[str], ts: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO publish_jobs (idempotency_key, kind, status, plan_hash, week_start, last_error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(idempotency_key) DO UPDATE SET status=excluded.status, plan_hash=excluded.plan_hash, week_start=excluded.week_start, last_error=excluded.last_error, updated_at=excluded.updated_at
                """,
                (idempotency_key, kind, status, plan_hash, week_start, last_error, ts, ts),
            )
            conn.commit()

    def get_publish_job(self, idempotency_key: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM publish_jobs WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            return dict(row) if row else None

    def count_publish_jobs(self, status: Optional[str] = None) -> int:
        with self._connect() as conn:
            if status:
                row = conn.execute("SELECT count(1) as c FROM publish_jobs WHERE status=?", (status,)).fetchone()
            else:
                row = conn.execute("SELECT count(1) as c FROM publish_jobs").fetchone()
            return int(row["c"] if row else 0)

    def insert_snapshot(self, idempotency_key: str, kind: str, inputs: Any, features: Any, envelope: Any, guardrails: Any, created_at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO artifact_snapshots (idempotency_key, kind, inputs_json, features_json, envelope_json, guardrails_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    idempotency_key,
                    kind,
                    _json_dumps(inputs),
                    _json_dumps(features),
                    _json_dumps(envelope),
                    _json_dumps(guardrails),
                    created_at,
                ),
            )
            conn.commit()

