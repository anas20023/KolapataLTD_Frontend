# Backend phase 07 — Api Integration

> **P5 Alignment Note (`2026-12-05`)**: Per [METHODOLOGY_AUDIT.md](METHODOLOGY_AUDIT.md) and [ADR-0006](adr/0006-gemini-native-tools-hybrid-rag-and-simulation-isolation.md), `frontend/` is read-only and consumes `{items, total, next_cursor, source}` list payloads, direct resource DTOs, and `{error, message, detail, fields?}` error JSON (`frontend/src/types/api.ts`). P5 aligns `/api/v1/*`, adds `CORSMiddleware`, removes client `body.approved`/`body.recovered` shortcuts, and adds `/topology`, `/approvals`, `/agent/runs` (GET), `/scenarios`, `/scenarios/{id}/runs`, and `/history/all`. Legacy `backend/src/ops/` paths map to actual `backend/src/cha_bagan/`.

## Goal
Expose shared API contract and worker operations.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md`, `backend/docs/API_RESPONSE_ARCHITECTURE.md`, and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/src/ops/api/{main,routes,schemas,errors,middleware,auth,dependencies}.py`, `backend/src/ops/worker.py`, `shared/openapi.json`, `backend/tests/integration/`.

## Ordered execution
1. Implement centralized Pydantic response models (`ApiResponse[T]`, `ApiErrorResponse`, `ApiMeta`, `PaginationMeta`, `ValidationDetail`), `ErrorCode` registry, standard `AppApiError` exceptions, global FastAPI exception handlers, and `X-Request-Id` middleware per `backend/docs/API_RESPONSE_ARCHITECTURE.md`.
2. Define request/response DTOs and seeded roles; keep domain models independent of HTTP schemas.
3. Implement query endpoints (with offset/cursor `meta.pagination`) and command endpoints.
4. Validate all IDs, actor permission, versions, and idempotency in exact validation order.
5. Implement durable SSE cursor (`{id, type, timestamp, request_id, version, payload}`, `Last-Event-ID`) and polling fallback; preserve native Prometheus `/metrics` and binary download exceptions.
6. Export OpenAPI and review with frontend agent; freeze schema before integration.

## Detailed implementation specification
## 7. Lifecycle and API
States per §9: DETECTED→ATTRIBUTING→ATTRIBUTED or NEEDS_REVIEW; NEEDS_REVIEW→ATTRIBUTING with input; ATTRIBUTED→PLANNING→AWAITING_APPROVAL or EXECUTING; rejection→NEEDS_REVIEW; approved→EXECUTING→VERIFYING→RESOLVED only with human closure; failed verify→PLANNING or ESCALATED; ESCALATED→PLANNING on human resume; reopened RESOLVED→ATTRIBUTING with original closure preserved. Track processing vs human review separately. State transition command validates expected version. Write refusal and escalation events; never mutate history.

Prefix `/api/v1`. GET /services, /slo, /observations, /incidents, /incidents/{id}, /revisions, /history/{id}, /topology, /approvals, /agent/runs, /agent/runs/{id}, /platform/status, /alerts, /scenarios, /runs/{id}, /events. PATCH /slo/{id} config version, /incidents/{id} permitted severity/review change. POST /incidents/{id}/attribution (confirm/correct/decline + evidence/rationale/version), /plans (candidate and action proposals), /approvals (plan_version/action_digest/decision/rationale), /actions (action_id/idempotency_key/dry_run), /verification (request evaluator, never accept arbitrary recovered bool), /closure (rationale/version), /reopen, /resume. POST /scenarios/{id}/runs (seed, fixture variant, adapter), /runs/{id}/faults, /agent/runs/{id}/takeover, /controls/autonomy, /controls/kill-switch. Health routes outside prefix. Freeze OpenAPI with frontend.

Incident detail DTO: id, summary, severity/reason, status, review_status, version, run_id, stage_results, slo (counts/windows/exclusions/coverage), impact, attribution (candidates/evidence/gaps), plan, actions, verification, agent_run_id, history links, timestamps, permitted_commands (advisory). Missing values nullable with reason, not fabricated. List endpoints paginated via `meta.pagination` (`offset` for bounded lists, `cursor` for streams/observations/history); query evidence by exact ID. SSE event IDs backed by DB outbox/event log (`{id, type, timestamp, request_id, version, payload}`); reconnect after `Last-Event-ID`; snapshot refresh on gap. Polling fallback. 202 for queued work and run/job ID.

Validation order: field/type → identifier resolution → idempotency → authorization/approval → state preconditions. Authenticated demo actor resolved server-side, not trusted request body; seeded role accounts fine. Every JSON REST endpoint MUST return the standardized `{success, data, meta, error}` envelope defined in `backend/docs/API_RESPONSE_ARCHITECTURE.md`: 422 `VALIDATION_ERROR`, 400 `INVALID_REQUEST`, 401 `UNAUTHORIZED`, 403 `FORBIDDEN`, 404 `RESOURCE_NOT_FOUND`, 409 conflicts (`APPROVAL_REQUIRED`, `STALE_RESOURCE_VERSION`, `SAFETY_CHECK_FAILED`, `INVALID_STATE_TRANSITION`, `VERIFICATION_FAILED`, `IDEMPOTENCY_CONFLICT`), 503 unavailable (`SERVICE_UNAVAILABLE`, `AI_PROVIDER_ERROR`, `TELEMETRY_UNAVAILABLE`). Replay same completed command 200 original result inside `ApiResponse` plus recorded replay even after state advances (authenticate caller before exposing outcome). Never accept unverified IDs. No endpoint permits direct state assignment to RESOLVED.

## Acceptance gate
API contract and integration tests cover: success envelope, error envelope, `VALIDATION_ERROR` details, offset/cursor `meta.pagination`, `X-Request-Id` propagation, RFC 3339 UTC timestamps, `401`/`403` auth errors, idempotency replay & `IDEMPOTENCY_CONFLICT`, OpenAPI schema validation, and SSE event contract; no direct status mutation; exported OpenAPI matches running API.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
