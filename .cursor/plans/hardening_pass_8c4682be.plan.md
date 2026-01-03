---
name: Hardening Pass
overview: "Add safe retries and operational robustness: idempotency + publish state machine, mapping integrity, schema versioning/migrations, audit snapshots, better rate-limit handling, dry-run mode, and a getSystemHealth tool."
todos:
  - id: idempotency-keys
    content: Extend write-tool request schemas with optional idempotencyKey (and dryRun for saveWeeklyPlan) and implement deterministic derivation via canonical JSON hashing.
    status: pending
  - id: sqlite-uniques
    content: Add SQLite migrations, idempotency_key columns with UNIQUE constraints, publish_jobs state table, and snapshot tables for auditability.
    status: pending
  - id: publish-state-machine
    content: Implement publish job workflow for saveWeeklyPlan to avoid duplicates and ensure mapping integrity; write artifacts only after successful Interval publish.
    status: pending
  - id: dry-run
    content: "Add dryRun behavior to saveWeeklyPlan: validate and return planned Interval operations without writing."
    status: pending
  - id: health-tool
    content: Add getSystemHealth tool reporting DB connectivity, Interval auth check, last sync times, and counts of pending/failed publish jobs.
    status: pending
  - id: structured-errors
    content: Standardize error responses with field paths for schema/validator failures across tools.
    status: pending
  - id: audit-snapshots
    content: Persist rationale/risks/constraints and features snapshot used for weekly plan and daily decision at save time.
    status: pending
  - id: rate-limit
    content: Improve Interval client handling of HTTP 429 with retry/backoff and respect caching windows consistently.
    status: pending
  - id: readme-update
    content: Update README to document deterministic rules module exposure, idempotency/dryRun semantics, and system health tool.
    status: pending
---

# Hardening pass: idempotency, publish integrity, schema versioning, auditability

## Scope (what will change)

- Extend tool inputs with **optional** fields (`idempotencyKey`, `dryRun`, `schemaVersion`) and add one new tool: **`getSystemHealth()`**.
- Make writes safe to retry: **no duplicate rows**, and no duplicate Interval publishes.
- Make Interval publish robust: publish **state machine** and mapping integrity.
- Make artifacts durable over schema changes: proposal-level **schema versioning** + basic SQLite migrations.
- Improve observability/audit: persist **features snapshots + rationale/risks** at decision time.

## API / tool changes (non-breaking)

- `saveWeeklyPlan({ weekStartDate, plan, idempotencyKey?, dryRun? })`
- `idempotencyKey` default derived from `weekStartDate + sha256(planJsonCanonical)`.
- `dryRun=true` returns a preview of Interval operations + validation results without writing.
- `saveDailyDecision({ date, decision, idempotencyKey? })`
- `idempotencyKey` default derived from `date + sha256(decisionJsonCanonical)`.
- `logWorkoutResult({ dateTime, workoutId?, outcome, idempotencyKey? })`
- `idempotencyKey` default derived from `(workoutId||dateTime) + sha256(outcomeJsonCanonical)`.
- `logNutritionResult({ date, planId?, outcome, idempotencyKey? })` (same pattern).
- New tool: `getSystemHealth()`
- Returns DB reachable, Interval auth ok, last cache fetch times, pending publishes count.
- Proposal payload versioning:
- Add `schemaVersion` to **WeeklyPlan/DailyAdjustment/NutritionPlan** payloads (not just envelope).

## Data model changes (SQLite)

- Add tables/columns:
- `migrations` table (applied migration ids)
- `publish_jobs` table: `idempotency_key` (unique), `kind` (weekly_plan), `status` (pending/published/failed), `plan_hash`, `week_start`, `last_error`, timestamps
- Add `idempotency_key` columns + **UNIQUE constraints** to:
    - `weekly_plans`
    - `daily_decisions`
    - `workout_results`
    - `nutrition_results`
- Add `artifact_snapshots` table keyed by idempotency_key with:
    - `features_json`, `envelope_json`, `constraints_json`

## Publish workflow (mapping integrity)

- `saveWeeklyPlan`:
- Validate + compute `plan_hash`.
- If `dryRun=true`: return `{status:"ok", dryRun:true, operations:[...], validation:[...]}`.
- Else:
    - Create (or find) a `publish_jobs` row by `idempotency_key`.
    - If already `published`, return ok immediately (idempotent).
    - Attempt Interval publishes (create/update) while recording mapping updates.
    - Only after Interval publishes succeed: write `weekly_plans` artifact + mappings and mark job `published`.
    - On failure: mark job `failed` with error; do **not** write plan artifact.

## Structured validation errors

- Introduce a small error format:
- `{ status: "error", errors: [ { path: "days[3].workouts[0].planned.durationMinutes", message: "..." } ] }`
- Convert Pydantic validation errors (loc paths) + deterministic validator errors into this structure.

## Rate limits + backoff

- Enhance `interval_client.py`:
- Special-case HTTP 429 with retry-after/backoff.
- Keep retries bounded; surface clear errors when exhausted.
- Enhance cache sync:
- Track last fetch timestamps per resource; respect staleness windows consistently.

## Files to change/add

- Update:
- [`src/tri_coach_mcp/schemas.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/schemas.py) (add optional fields + schemaVersion)
- [`src/tri_coach_mcp/storage.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/storage.py) (unique constraints, publish_jobs, migrations, snapshots)
- [`src/tri_coach_mcp/interval_client.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/interval_client.py) (429 handling)
- [`src/tri_coach_mcp/validators.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/validators.py) (structured error paths)
- [`src/tri_coach_mcp/server.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/server.py) (idempotency, dryRun, getSystemHealth, error shaping)
- [`src/tri_coach_mcp/cache_sync.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/cache_sync.py) (consistent staleness + last sync)
- [`README.md`](/Users/todd.michels/projects/ai-coach-mcp/README.md) (document deterministic rules + idempotency/dryRun/health)
- Add:
- [`src/tri_coach_mcp/idempotency.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/idempotency.py) (canonical JSON + hash derivation helpers)
- [`src/tri_coach_mcp/errors.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/errors.py) (ValidationError with path list + converters)
- [`src/tri_coach_mcp/migrations.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/migrations.py) (apply migrations at startup)
- [`src/tri_coach_mcp/rules.py`](/Users/todd.michels/projects/ai-coach-mcp/src/tri_coach_mcp/rules.py) (deterministic rules catalog returned in constraints)

## Implementation todos

- `idempotency-keys`: Add optional `idempotencyKey` to write tools; derive defaults via canonical JSON hashing.
- `sqlite-uniques`: Add `idempotency_key` columns and UNIQUE constraints; add `publish_jobs` + `migrations` + snapshot tables.
- `publish-state-machine`: Implement pending/published/failed workflow for `saveWeeklyPlan` with mapping integrity and safe retries.
- `dry-run`: Add `dryRun` support for `saveWeeklyPlan` returning planned operations.
- `health-tool`: Add `getSystemHealth` tool (DB ok, Interval auth ok, last sync, pending publishes).