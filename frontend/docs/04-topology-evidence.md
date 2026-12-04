# Frontend phase 04 — Topology Evidence

## Goal
Build service graph, evidence explorer and attribution review.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `frontend/AGENTS.md` from repository root. Read the previous phase's evidence in `frontend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`frontend/src/app/(console)/{topology,services,evidence,changes}/`, `frontend/src/features/{topology,evidence,slo}/`.

## Ordered execution
1. Render graph using exact backend nodes and edges.
2. Implement metrics/logs/traces/change evidence detail drawer.
3. Show competing hypotheses and exact configuration diff.
4. Implement attribution correction and decline with rationale.
5. Add merchant/latency and configuration editing views.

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

### Topology `/topology`
React Flow nodes for gateway-edge, payments-api, ledger-service, kyc-service, fx-rates-service, fx-rates-cache, settlement-service, notification-service. Known edge path gateway → payments → ledger/kyc/fx-rates-service; off-edge nodes visually separated. Render actual backend graph edges, not invented dependencies. Distinguish affected caller and constrained upstream, canary subset, healthy/unhealthy/unknown. Highlight path from evidence; select node for owner/metrics; legend and keyboard-accessible list alternative. Never fuzzy-match fx-rates-cache to fx-rates-service.

### Services and settings
Service directory/SLI pages with charts, per-merchant view (M-1007), latency p99 route breakdown, error budget, exclusion breakdown. Settings edits objective, windows, thresholds, exclusion rules, low-traffic guard, budget method and verification hold; validate locally and server-side. Recompute stored data without ingesting again. Show configuration revision and resulting metrics. Operator role switch for demo only; backend verifies role. Autonomy L0/L1/L2/L3 and global kill switch; kill switch drops all incidents to L0 within one step, display confirmed server state.

### Evidence and changes
Search/filter exact entity, trace ID, request ID, time range, metric/log/trace/change source. Query limits; paginate. Logs/commits/PR text treated as untrusted text (no HTML execution). Show suspected prompt injection marker and original raw data. Link evidence IDs to drawer/deep link.

## Acceptance gate
Graph never invents edge; FX near-duplicate stays distinct; evidence opens original records; correction appears in history; SLO changes recompute.

## Handoff
Update `frontend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
