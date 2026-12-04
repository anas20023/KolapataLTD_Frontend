# Frontend phase 06 — Agent Scenario Platform

## Goal
Expose agent trajectory, controls, faults, audit and health.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `frontend/AGENTS.md` from repository root. Read the previous phase's evidence in `frontend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`frontend/src/app/(console)/{agent,scenarios,platform,audit,settings}/`, `frontend/src/features/{agent,scenarios,platform,audit}/`.

## Ordered execution
1. Display recorded steps, budgets, tool results and guardrail rejections.
2. Implement server-confirmed autonomy, takeover and kill switch.
3. Build scenario runner with fixture version and run isolation.
4. Render system health, alerts and failover; show calibration and PIR.
5. Add persistent history and audit filtering.

## Detailed implementation specification
### Services and settings
Service directory/SLI pages with charts, per-merchant view (M-1007), latency p99 route breakdown, error budget, exclusion breakdown. Settings edits objective, windows, thresholds, exclusion rules, low-traffic guard, budget method and verification hold; validate locally and server-side. Recompute stored data without ingesting again. Show configuration revision and resulting metrics. Operator role switch for demo only; backend verifies role. Autonomy L0/L1/L2/L3 and global kill switch; kill switch drops all incidents to L0 within one step, display confirmed server state.

### Agent `/agent`
Active runs, model/adapter status, tool calls, remaining step/token/time budgets, trajectories, take-over and stop controls. Expose one precise NEEDS_REVIEW question. Show malformed output, unknown evidence ID, prohibited tool, loop and injection guard results. No model confidence percentages unless genuinely calibrated. Show measured precision/abstention/evidence validity and sample sizes; not invented values.

### Scenario lab `/scenarios`
Catalog A–R (see backend guide), fixture version, seed, replay speed, source adapter and fault controls. Start isolated run and show run ID/progress; permit changing conditions rather than selecting canned outcomes. Fault controls for collector/backend/worker/LLM, action replay, controller mode and failed verification. Do not erase history on run/reset. Explicit demo-only labeling. Show observed vs expected, evidence and limitations; never mark passed before observed checks.

### Platform and audit
Worker heartbeat/queue age/depth, action outcomes, API request rate/latency, instance health and LB failover, OTel collector/backends, dead-man switch, alerts. Label degraded mode and whether writes are blocked. Audit filter actor/event/entity/time; export JSON/CSV if available. Keep monitoring UI independent of observed service health.

## Acceptance gate
Q/R show real rejection reasons; kill switch confirmed by server; unavailable LLM shown degraded; no fake pass or fabricated model reasoning.

## Handoff
Update `frontend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
