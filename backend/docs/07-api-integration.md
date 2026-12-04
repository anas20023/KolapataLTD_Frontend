# Backend phase 07 — Api Integration

## Goal
Expose shared API contract and worker operations.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/src/ops/api/{routes,schemas,auth,dependencies}.py`, `backend/src/ops/worker.py`, `shared/openapi.json`, `backend/tests/integration/`.

## Ordered execution
1. Define request/response DTOs and seeded roles.
2. Implement query endpoints and command endpoints.
3. Validate all IDs, actor permission, versions and idempotency.
4. Implement durable SSE cursor and polling fallback.
5. Export OpenAPI and review with frontend agent; freeze schema before integration.

## Detailed implementation specification
## 7. Lifecycle and API
States per §9: DETECTED→ATTRIBUTING→ATTRIBUTED or NEEDS_REVIEW; NEEDS_REVIEW→ATTRIBUTING with input; ATTRIBUTED→PLANNING→AWAITING_APPROVAL or EXECUTING; rejection→NEEDS_REVIEW; approved→EXECUTING→VERIFYING→RESOLVED only with human closure; failed verify→PLANNING or ESCALATED; ESCALATED→PLANNING on human resume; reopened RESOLVED→ATTRIBUTING with original closure preserved. Track processing vs human review separately. State transition command validates expected version. Write refusal and escalation events; never mutate history.

Prefix `/api/v1`. GET /services, /slo, /observations, /incidents, /incidents/{id}, /revisions, /history/{id}, /topology, /approvals, /agent/runs, /agent/runs/{id}, /platform/status, /alerts, /scenarios, /runs/{id}, /events. PATCH /slo/{id} config version, /incidents/{id} permitted severity/review change. POST /incidents/{id}/attribution (confirm/correct/decline + evidence/rationale/version), /plans (candidate and action proposals), /approvals (plan_version/action_digest/decision/rationale), /actions (action_id/idempotency_key/dry_run), /verification (request evaluator, never accept arbitrary recovered bool), /closure (rationale/version), /reopen, /resume. POST /scenarios/{id}/runs (seed, fixture variant, adapter), /runs/{id}/faults, /agent/runs/{id}/takeover, /controls/autonomy, /controls/kill-switch. Health routes outside prefix. Freeze OpenAPI with frontend.

Incident detail DTO: id, summary, severity/reason, status, review_status, version, run_id, stage_results, slo (counts/windows/exclusions/coverage), impact, attribution (candidates/evidence/gaps), plan, actions, verification, agent_run_id, history links, timestamps, permitted_commands (advisory). Missing values nullable with reason, not fabricated. List endpoints paginated; query evidence by exact ID. SSE event IDs backed by DB outbox/event log; reconnect after ID; snapshot refresh on gap. Polling fallback. 202 for queued work and run/job ID.

Validation order: field/type → identifier resolution → idempotency → authorization/approval → state preconditions. Authenticated demo actor resolved server-side, not trusted request body; seeded role accounts fine. 400/422 invalid, 404 unknown, 403 unauthorized, 409 conflicts (approval missing, stale plan, human change, invalid state, verification missing), 503 unavailable. `{error,message,detail}` with specific code. Replay same completed command 200 original result plus recorded replay even after state advances (authenticate caller before exposing outcome). Never accept unverified IDs. No endpoint permits direct state assignment to RESOLVED.

## Acceptance gate
API integration tests cover error codes and original replay outcome; no direct status mutation; exported OpenAPI matches running API.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
