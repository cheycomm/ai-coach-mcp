# TriCoach MCP Server (Interval.icu SoR)

Single MCP server exposing 12 coaching tools. Interval.icu is the system-of-record for athlete data and planned/completed workouts. SQLite is used for cache + coach artifacts (plans, decisions, nutrition, outcomes) and ID mappings.

## Setup
1. Python 3.11+
2. Install deps (Poetry or pip):
   - `pip install -r requirements.txt` (if you prefer requirements) or `poetry install`
3. Env vars:
   - `INTERVALS_BASE_URL` (default `https://intervals.icu`)
   - `INTERVALS_API_KEY`
   - `INTERVALS_ATHLETE_ID` (or `INTERVALS_USERNAME` depending on API auth)
   - `TRICOACH_DB_PATH` (default `data/tricoach.sqlite`)

## Run MCP server
```
python -m tri_coach_mcp.server
```

## Tools (high level)
- Data access: `getAthleteProfile`, `getRaceCalendar`, `getTrainingHistory`, `getDailyWellness`
- Compute: `computeTrainingFeatures`
- Planning/adaptation: `proposeWeeklyPlan`, `adjustTodaysPlan`, `proposeNutritionPlan` (all return AgentOutputEnvelope with proposal payload)
- Persistence (validated writes, Interval publish where applicable): `saveWeeklyPlan`, `saveDailyDecision`, `logWorkoutResult`, `logNutritionResult`
- Ops: `getSystemState`

## Example requests/responses
Propose a weekly plan:
```
tool: proposeWeeklyPlan
payload: {"weekStartDate": "01/05/2026", "goals": ["Build aerobic base"]}
response: AgentOutputEnvelope { proposal: WeeklyPlan {...} }
```

Save a weekly plan (publishes planned workouts to Interval.icu):
```
tool: saveWeeklyPlan
payload: { "weekStartDate": "01/05/2026", "plan": <WeeklyPlan object>, "dryRun": true }
response: {"status": "ok", "dryRun": true, "plannedIntervalWrites": [...] }
```

Compute training features from history:
```
tool: computeTrainingFeatures
payload: {"startDate": "12/15/2025", "endDate": "01/05/2026"}
response: { "load": {...}, "intensityDistribution": {...}, "trends": {...}, "flags": [...] }
```

Adjust today’s plan (envelope with Daily Adjustment proposal):
```
tool: adjustTodaysPlan
payload: {
  "date": "01/07/2026",
  "subjective": {"fatigue": 7, "soreness": 5, "stress": 6, "sleepQuality": 3, "motivation": 6, "giStatus": "ok", "notes": ""},
  "constraints": {"timeAvailableMinutes": 60, "equipment": ["trainer"], "weather": "good"}
}
response: AgentOutputEnvelope { proposal: DailyAdjustment {...} }
```

### Ops / health
```
tool: getSystemState
response: { cache: {...last_sync_at...}, publishJobs: {pending, failed}, db: {reachable}, interval: {authOk} }
```

Nutrition for a set of workouts:
```
tool: proposeNutritionPlan
payload: { "date": "01/07/2026", "workouts": [ { "workoutId": "abc", "discipline": "bike", "durationMinutes": 90, "purpose": "aerobic" } ] }
response: AgentOutputEnvelope { proposal: NutritionPlan {...} }
```

## Schemas
- Dates: `MM/DD/YYYY`
- Times: `HH:MM` (24h)
- Envelope:
  ```json
  {
    "agent": "TrainingAgent",
    "version": "1.0",
    "status": "ok",
    "confidence": 0.0,
    "constraints": [],
    "proposal": {},
    "rationale": [],
    "risks": []
  }
  ```

## Notes
- All write tools support `dryRun: true` (validate and return intended Interval/DB operations without writing).
- `saveWeeklyPlan` publishes planned workouts to Interval.icu and stores the plan + `workoutId`→Interval mapping locally (idempotencyKey supported).
- Deterministic validation rules enforced before writes (week alignment, readiness red avoids hard, GI safety on nutrition).

