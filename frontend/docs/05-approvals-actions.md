# Frontend phase 05 — Approvals Actions

## Goal
Build safe operator workflow and recovery verification.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `frontend/AGENTS.md` from repository root. Read the previous phase's evidence in `frontend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`frontend/src/app/(console)/approvals/`, `frontend/src/features/{approvals,incidents}/`, `frontend/src/components/shared/`.

## Ordered execution
1. Render ladder plan and named guard results.
2. Add exact action review, approve/edit/reject and expiry.
3. Implement dry-run and idempotent execute UI.
4. Render Saga/PR/CI/sync status and compensation history.
5. Show independent verification flags and human closure/reopen.

## Detailed implementation specification
### Incident detail `/incidents/[id]` — primary judging screen
Header: incident ID, summary, severity and rationale, lifecycle status, review status, owner, autonomy, last update. Stage rail: Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn, with skipped/held/failed reason. Tabs or anchored panels:
- Overview: impact, affected journeys/routes/pods, edge vs internal errors, retry counters and amplification, evidence gaps.
- SLO: raw and corrected rate, numerator/denominator, per-exclusion count and counterfactual without each exclusion, four long/short windows, thresholds and data sufficiency; latency, merchant and no-data views; Occurrences/Timeslices method; export configuration.
- Attribution: ranked candidates, exact object/field/old/new/change event, mechanism, supporting and contradictory evidence, ruled-out alternatives, author/merger/bot/service account; insufficient evidence and one review question. Confirm/correct/decline with rationale.
- Evidence: metric chart, original log, trace span, query text, source/time range, stable IDs, missing links. Open exact evidence/query (or configured Grafana link). Show orphan client span as evidence, not fabricated server span.
- Changes: syntax-highlighted before/after diff, commit/merge/sync times, source Git/GitOps/audit/flag; emergency record, ownership and sync window.
- Plan: ordered ladder retry/backoff, refresh, circuit-break, fallback, rollback, quarantine, escalate. Display preconditions, target, exact arguments, dry-run, reversibility, idempotency class, scope, safety guard outcomes, refusal and approval role. Do not enable blocked controller conflict via generic approval.
- Execution: action IDs, idempotency keys, Saga step status, PR/CI/merge/sync links, compensations, replay outcomes. Simulated vs local Git execution explicitly labeled.
- Verification: separate cause removed and symptom resolved indicators; hold period progress, fresh SLI samples, failed recovery and escalation. Close only with server-recorded verification and human rationale. Reopen preserves old closure.
- Trajectory: ordered steps with input digest, reasoning summary (not hidden chain-of-thought), tool/arguments/result, guardrail decisions, elapsed time/tokens; budget and termination reason. Support replay view, not re-execution.
- History/PIR: append-only events, actor, timestamp, before/after and evidence; post-incident report, budget consumed, corrections and measured calibration.

### Approvals
Queue with incident, target, risk, requester, required role, expiry, exact plan version and action arguments. Approve/edit/reject/escalate with mandatory rationale. Edit creates new version and invalidates previous approval. Confirmation dialog shows exact before/after, target, impact and safety restrictions. Timeout escalates, never auto-approves. Show stale version or 409 conflict; refresh and require new review. Backend is authoritative.

## Acceptance gate
Approval edits invalidate prior approval; duplicate submits reuse key; controller refusal cannot be overridden in UI; failed recovery stays open.

## Handoff
Update `frontend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
