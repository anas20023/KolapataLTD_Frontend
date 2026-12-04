# Frontend phase 02 — Api State

## Goal
Establish typed API integration and reliable state.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `frontend/AGENTS.md` from repository root. Read the previous phase's evidence in `frontend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`frontend/src/lib/{api,query-client,events,format}.ts`, `frontend/src/types/api.generated.ts`, `frontend/src/stores/ui.ts`, `frontend/src/features/shared/`.

## Ordered execution
1. Use backend OpenAPI or clearly labeled provisional contracts.
2. Implement query hooks, errors, aborts and pagination.
3. Add SSE reconnect and polling fallback.
4. Implement stable action idempotency key and mutation invalidation.
5. Test API error states and disconnect.

## Detailed implementation specification
## 6. API and client behavior
Use one fetch wrapper with JSON errors `{error,message,detail}`, abort signals, timeouts and typed result. Query keys by entity/filter/run; use pagination. Mutations invalidate affected queries; never optimistically mark action executed or incident resolved. On 400/422 show field errors; 404 unknown ID; 403 permission; 409 specific conflict; 503 preserve last known data, label stale and provide review/retry. GET retry bounded; POST only retry with same key when safe. Each action submission generates one UUID idempotency key and reuses it on retry, persists pending key until outcome. Duplicate 200 renders original outcome and replay event.

Use `GET /events` SSE with event IDs, reconnect and Last-Event-ID; fallback polling (2–5s active, slower inactive; stop hidden tabs). Refresh snapshot after gaps. Cross-instance streams read shared event store. Use TanStack Query as server state; Zustand only sidebar/theme/filters. For development, fixtures/MSW behind explicit MOCK mode; no mock success in integrated demo.

Proposed routes (prefix `/api/v1`): GET services, slo, observations, incidents, incidents/{id}, revisions, history/{id}, topology, approvals, agent/runs, agent/runs/{id}, platform/status, alerts, scenarios, runs/{id}, events; PATCH slo/{id}, incidents/{id}; POST incidents/{id}/{attribution,plans,approvals,actions,verification,closure,reopen,resume}, scenarios/{id}/runs, runs/{id}/faults, agent/runs/{id}/takeover, controls/autonomy, controls/kill-switch. See backend guide for contract. Backend may rename before types are frozen; coordinate first.

## Acceptance gate
No false optimistic success; 409 specific errors visible; stale data labeled; mock mode explicitly marked and disabled in live mode.

## Handoff
Update `frontend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
