# Shared API contract — frozen with OpenAPI (`shared/openapi.json`)

Both agents read this file. Backend owns `shared/openapi.json`; frontend generates types from it. Proposed contract below is not an existing service. Coordinate changes in `shared/HANDOFF.md` before editing either client or server.

## 7. Lifecycle and API
States per §9: DETECTED→ATTRIBUTING→ATTRIBUTED or NEEDS_REVIEW; NEEDS_REVIEW→ATTRIBUTING with input; ATTRIBUTED→PLANNING→AWAITING_APPROVAL or EXECUTING; rejection→NEEDS_REVIEW; approved→EXECUTING→VERIFYING→RESOLVED only with human closure; failed verify→PLANNING or ESCALATED; ESCALATED→PLANNING on human resume; reopened RESOLVED→ATTRIBUTING with original closure preserved. Track processing vs human review separately. State transition command validates expected version. Write refusal and escalation events; never mutate history.

Prefix `/api/v1`. GET /services, /slo, /observations, /incidents, /incidents/{id}, /revisions, /history/{id}, /topology, /approvals, /agent/runs, /agent/runs/{id}, /platform/status, /alerts, /scenarios, /runs/{id}, /events. PATCH /slo/{id} config version, /incidents/{id} permitted severity/review change. POST /incidents/{id}/attribution (confirm/correct/decline + evidence/rationale/version), /plans (candidate and action proposals), /approvals (plan_version/action_digest/decision/rationale), /actions (action_id/idempotency_key/dry_run), /verification (request evaluator, never accept arbitrary recovered bool), /closure (rationale/version), /reopen, /resume. POST /scenarios/{id}/runs (seed, fixture variant, adapter), /runs/{id}/faults, /agent/runs/{id}/takeover, /controls/autonomy, /controls/kill-switch. Health routes outside prefix. Freeze OpenAPI with frontend.

Incident detail DTO: id, summary, severity/reason, status, review_status, version, run_id, stage_results, slo (counts/windows/exclusions/coverage), impact, attribution (candidates/evidence/gaps), plan, actions, verification, agent_run_id, history links, timestamps, permitted_commands (advisory). Missing values nullable with reason, not fabricated. List endpoints paginated; query evidence by exact ID. SSE event IDs backed by DB outbox/event log; reconnect after ID; snapshot refresh on gap. Polling fallback. 202 for queued work and run/job ID.

Validation order: field/type → identifier resolution → idempotency → authorization/approval → state preconditions. Authenticated demo actor resolved server-side, not trusted request body; seeded role accounts fine. 400/422 invalid, 404 unknown, 403 unauthorized, 409 conflicts (approval missing, stale plan, human change, invalid state, verification missing), 503 unavailable. `{error,message,detail}` with specific code. Replay same completed command 200 original result plus recorded replay even after state advances (authenticate caller before exposing outcome). Never accept unverified IDs. No endpoint permits direct state assignment to RESOLVED.

## Frontend integration requirements
## 6. API and client behavior
Use one fetch wrapper with JSON errors `{error,message,detail}`, abort signals, timeouts and typed result. Query keys by entity/filter/run; use pagination. Mutations invalidate affected queries; never optimistically mark action executed or incident resolved. On 400/422 show field errors; 404 unknown ID; 403 permission; 409 specific conflict; 503 preserve last known data, label stale and provide review/retry. GET retry bounded; POST only retry with same key when safe. Each action submission generates one UUID idempotency key and reuses it on retry, persists pending key until outcome. Duplicate 200 renders original outcome and replay event.

Use `GET /events` SSE with event IDs, reconnect and Last-Event-ID; fallback polling (2–5s active, slower inactive; stop hidden tabs). Refresh snapshot after gaps. Cross-instance streams read shared event store. Use TanStack Query as server state; Zustand only sidebar/theme/filters. For development, fixtures/MSW behind explicit MOCK mode; no mock success in integrated demo.

Proposed routes (prefix `/api/v1`): GET services, slo, observations, incidents, incidents/{id}, revisions, history/{id}, topology, approvals, agent/runs, agent/runs/{id}, platform/status, alerts, scenarios, runs/{id}, events; PATCH slo/{id}, incidents/{id}; POST incidents/{id}/{attribution,plans,approvals,actions,verification,closure,reopen,resume}, scenarios/{id}/runs, runs/{id}/faults, agent/runs/{id}/takeover, controls/autonomy, controls/kill-switch. See backend guide for contract. Backend may rename before types are frozen; coordinate first.

## Contract freeze checklist
- [x] Agree exact DTO fields, nullable values and enum spellings.
- [x] Agree auth mechanism, seeded roles, pagination cursor and timestamps.
- [x] Agree error codes, action digest, version and idempotency behavior.
- [x] Export running OpenAPI; generate TS types; test real responses (`shared/openapi.json`, `33` paths).
- [x] Record changes in HANDOFF.md. No independent incompatible schemas.
