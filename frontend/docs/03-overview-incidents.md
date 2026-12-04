# Frontend phase 03 — Overview Incidents

## Goal
Implement operator dashboard and core investigation.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `frontend/AGENTS.md` from repository root. Read the previous phase's evidence in `frontend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`frontend/src/app/(console)/{page.tsx,incidents/}`, `frontend/src/features/{incidents,slo}/`.

## Ordered execution
1. Build dashboard with backend metrics and active incident list.
2. Build filters, incident header and stage rail.
3. Render impact, SLO windows, exclusion waterfall and evidence gaps.
4. Add deep links to detail tabs and explicit review status.

## Detailed implementation specification
### Overview `/`
Show active incidents by severity, edge SLI vs objective, remaining 30-day budget, burn tier, pending approvals, platform health. Plot actual time series (not random curves). Table of eight modeled services with owner, request rate, user-visible/internal error rate, burn windows, readiness and excluded counts. Off-edge SLI is N/A, not 100%. Label fixture/live/degraded sources. Show unknown values distinctly. Three alerts: SLO page, worker stall/queue age, controller reversion; display condition, window, evidence and recovery status.

### Incidents `/incidents`
Filter severity/status/service and source. Sort latest, severity or budget impact. Show affected route, cause vs symptom, age, confidence category, owner and processing/review status separately. Link recurring incidents; preserve history. One correlated upstream incident can contain many alerts. Never assume each alert is a new incident.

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

## Acceptance gate
A–D rendered from API; unknown/insufficient metrics show gaps; no hard-coded incident data; list and detail responsive.

## Handoff
Update `frontend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
