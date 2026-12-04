# Backend agent instructions

You own `backend/` and `infra/` plus the OpenAPI export. Read root `AGENTS.md` and `CONTEXT.md`, `shared/API_CONTRACT.md`, `shared/ACCEPTANCE.md`, `backend/docs/API_RESPONSE_ARCHITECTURE.md`, and your `README.md` before editing. Do not edit the other agent's source without agreement. Coordinate shared API contract updates in `shared/HANDOFF.md`. Existing code and installed skills should be inspected first.

## Phase order
1. `backend/docs/01-bootstrap.md`
2. `backend/docs/02-persistence-lifecycle.md`
3. `backend/docs/03-telemetry-collection.md`
4. `backend/docs/04-slo-impact.md`
5. `backend/docs/05-attribution-ai.md`
6. `backend/docs/06-remediation-verification.md`
7. `backend/docs/07-api-integration.md`
8. `backend/docs/08-learning-reliability.md`

## Execution protocol
For each phase: inspect current files → list planned edits → implement → run gates → record actual results in `PROGRESS.md` → proceed to next phase. If a gate is blocked, record why and do independent work only. Never turn missing fixture data into fake success. No production access or destructive commands. Do not publish or commit without approval. Keep secrets in ignored environment files.
