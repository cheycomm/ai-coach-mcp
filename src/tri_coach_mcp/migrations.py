from __future__ import annotations

import sqlite3
from typing import Callable, List, Tuple


Migration = Tuple[str, Callable[[sqlite3.Connection], None]]


def _safe_execute(conn: sqlite3.Connection, sql: str) -> None:
    try:
        conn.execute(sql)
    except sqlite3.OperationalError:
        # Ignore if already applied / column exists.
        pass


def migrations() -> List[Migration]:
    return [
        (
            "add_idempotency_columns",
            lambda conn: [
                _safe_execute(conn, "ALTER TABLE weekly_plans ADD COLUMN idempotency_key TEXT UNIQUE"),
                _safe_execute(conn, "ALTER TABLE daily_decisions ADD COLUMN idempotency_key TEXT UNIQUE"),
                _safe_execute(conn, "ALTER TABLE workout_results ADD COLUMN idempotency_key TEXT UNIQUE"),
                _safe_execute(conn, "ALTER TABLE nutrition_results ADD COLUMN idempotency_key TEXT UNIQUE"),
            ],
        ),
        (
            "create_publish_jobs",
            lambda conn: _safe_execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS publish_jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    plan_hash TEXT,
                    week_start TEXT,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """,
            ),
        ),
        (
            "create_artifact_snapshots",
            lambda conn: _safe_execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS artifact_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    idempotency_key TEXT UNIQUE NOT NULL,
                    kind TEXT NOT NULL,
                    inputs_json TEXT,
                    features_json TEXT,
                    envelope_json TEXT,
                    guardrails_json TEXT,
                    created_at TEXT NOT NULL
                );
                """,
            ),
        ),
        (
            "create_cache_meta",
            lambda conn: _safe_execute(
                conn,
                """
                CREATE TABLE IF NOT EXISTS cache_meta (
                    resource TEXT PRIMARY KEY,
                    last_sync_at TEXT
                );
                """,
            ),
        ),
    ]


def apply_migrations(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS migrations (id TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    for mig_id, func in migrations():
        exists = conn.execute("SELECT 1 FROM migrations WHERE id = ?", (mig_id,)).fetchone()
        if exists:
            continue
        # Run migration
        result = func(conn)
        conn.execute("INSERT INTO migrations (id, applied_at) VALUES (?, datetime('now'))", (mig_id,))
    conn.commit()

