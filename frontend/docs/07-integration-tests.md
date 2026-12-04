# Frontend phase 07 — Integration Tests

## Goal
Validate all workflows against backend, accessibility and production build.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `frontend/AGENTS.md` from repository root. Read the previous phase's evidence in `frontend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`frontend/tests/`, `frontend/playwright.config.ts`, `frontend/vitest.config.ts`, `frontend/README.md`.

## Ordered execution
1. Regenerate types from actual OpenAPI.
2. Disable mock mode; run integration with local infrastructure.
3. Test incident, approval, replay, outage, kill switch, closure and A–R.
4. Run lint, typecheck, unit tests, Playwright and build.
5. Capture observed failures and evidence; update startup instructions.

## Detailed implementation specification
## 7. Test and acceptance checklist
- Render all lifecycle states and separate review states; skeleton, empty, stale, disconnected and denied.
- A/B/C/D: display corrected SLI arithmetic, long-window sufficiency and retry distinctions; changing SLO updates tier without re-ingest.
- E/F/G/H: pod scope, recent human hold, controller refusal, failed recovery escalation; no false closure.
- I–R: ranked alternatives, delayed effect, external change, dependency cause, metastability, latency/merchant scopes, grouping, blind spot, injection, model faults.
- Approval edit invalidates old approval; double click/retry uses same idempotency key; server denial remains visible.
- Kill switch and takeover are server-confirmed; no misleading success while offline.
- Kill API instance and monitored service during incident: UI recovers and history persists; test via real integration, not mocked status.
- `npm run lint`, `npx tsc --noEmit`, `npm run build`, unit tests and Playwright. Test keyboard, responsive and dark/light states.

## 8. Build sequence for AI agent
1. Inspect existing repository and configured skills; create route shell, theme, types, API client and shared state patterns.
2. Build overview and incident detail with real API contract; use explicitly labeled mock adapters only while backend unavailable.
3. Implement evidence, SLO, topology and attribution review. Wire actual IDs and counterfactual values.
4. Implement plan/approval/action/verification/closure with server enforcement and error handling.
5. Implement scenario lab, trajectory, kill switch, platform health, alerts, corrections and learning views.
6. Add tests, run build, integrate against backend and verify all A–R; report unmet requirements and observed failures.

## 9. AI coding instructions
Work in small complete vertical slices. Read existing code before editing; preserve existing conventions. Do not install redundant libraries. Never invent API fields or scenario outcomes; coordinate OpenAPI updates. No TODO-only controls or decorative fake interactions. Never expose raw secrets or hidden model reasoning. Never add real production remediation. After each slice report files changed, commands run, actual results, blockers and remaining R coverage. A screenshot is not proof of successful remediation.

## Acceptance gate
Actual commands and outputs recorded; no untested success claims; unresolved defects listed; no secrets shipped.

## Handoff
Update `frontend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
