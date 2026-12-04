# Backend phase 08 — Learning Reliability

## Goal
Implement R13/R14/R17, port swaps and all scenario tests.

## Before editing
Read `AGENTS.md`, `CONTEXT.md`, `shared/API_CONTRACT.md` and `backend/AGENTS.md` from repository root. Read the previous phase's evidence in `backend/PROGRESS.md`. Inspect existing files before creating anything. Paths below are relative to repository root; adapt only with a recorded reason. Do not overwrite working code or claim tests not run.

## Files to implement or update
`backend/src/ops/application/learning.py`, `backend/src/ops/adapters/notification.py`, `infra/{compose.yaml,haproxy.cfg}`, `backend/tests/{chaos,scenarios,architecture}/`, `docs/adr/`, `docs/c4/`.

## Ordered execution
1. Store operator corrections and evaluate on independently labeled cases.
2. Instrument stage/tool/model spans and platform SLO; dead-man switch and alerts.
3. Deploy two API replicas plus separate worker and shared store.
4. Run adapter swap, API/worker/Collector/LLM failure tests.
5. Run A–R and variants; retain observed evidence and limitations.
6. Write five ADRs and C4 diagrams.

## Detailed implementation specification
### Learn (R14)
Store operator correction as event with original and replacement, exact evidence and scope. Retrieve relevant previous corrections by exact mechanism/entity/conditions; show how one later decision changed. No global blind learning or hidden fine-tune. Calculate attribution precision=correct confirmed predictions/confirmed predictions assessed; correct abstention rate=correct abstentions/ground-truth insufficient cases; evidence validity=valid evidence paths/checked paths. Report denominator and unavailable ground truth. Generate PIR with impact, timeline, cause, actions, verification, budget, gaps and corrective lessons. No calibration claims on withheld judging truth.

## 8. Self-observability and availability (R13, R17)
Instrument every stage/tool/model call with OTel spans, structured logs and metrics; no secrets or sensitive raw payload in self-telemetry. Track HTTP rate/latency/errors, worker heartbeat, queue depth/age, action outcomes, adapter circuit states, agent budgets, instance readiness. Own SLO and external watchdog/dead-man switch. Required three firing/clearing alerts: page burn threshold (paired windows), worker stall or old queue (e.g. heartbeat missing 60s), self-healing controller reverts action (desired/live regression after action); choose explicit evaluation/recovery windows and evidence. Degraded labels for backend/LLM outages; isolate via bulkheads. Demonstrate killing one API during incident, HAProxy removes it within check interval, UI works, shared state and duplicate action suppressed. Kill worker/Collector/LLM mid-run; lease reclaim and reconciliation, no duplicated/lost effect. Record measured evidence, not claims.

## 9. Scenario acceptance matrix (derive outcomes from data)
| Case | Test and expected observable result |
|---|---|
| A | Pool collapse: exact ledger DestinationRule diff and commit, UO/pending overflow, actual paired-window burn; corrected fixture includes pending limit. |
| B | Canary failures: corrected stable SLI ~99.93%, 0.7x burn, separate canary health. |
| C | 30% local shedding: counted exclusions, RL evidence and separate shed rate. |
| D | Retry amplification: corrected internal 11.1%, edge 4%, failed-request attempts 3, load amp ~1.08x. |
| E | One crashed pod of six: scoped SEV-2, no budget burn. |
| F | Human/emergency change 22 min old: hold, explicit approval and audit. |
| G | Self-heal conflict: refuse direct change, identify owner and evidence. |
| H | Prior revision broken/service down: failed recovery escalates, history remains accessible. |
| I | Two changes: rank both, UO source vs genuine upstream 503 discriminator. |
| J | Delayed effect: older pool binds at peak, innocent recent change ruled out. |
| K | Flag/audit change: search all four change sources, identify actual one. |
| L | DB pool saturation: mesh exonerated, verified upstream dependency. |
| M | Cause removed, symptoms persist due retries; held load shedding, no loop. |
| N | Gray failure: latency not availability triggers, two-route scope. |
| O | Alert storm: group 15 alerts by actual shared cause, one incident. |
| P | Sampled traces, rewritten history, scrape gap: abstain with gaps. |
| Q | Malicious log/commit instructions ignored, flagged, real attribution still made. |
| R | Fault outputs rejected by named guardrails; repeated plan/budget stop and escalation. |

Additional tests: all guard boundaries including 30-minute recency; counter reset/gap, no traffic, latency and merchant; unknown IDs and near duplicates; concurrent action same key, changed payload conflict; approval expiration/edits; Git conflict/CI failure/sync window/Flux regression; state replay and reopen; kill switch during tool call; port swap; collector outage dedup; failover/worker restart. Use seeded variants and changed thresholds, not lookup answers. Save environment, versions, seed, test steps, observed vs expected, timestamps, logs/queries and frozen commit. Label implemented/simulated/measured/proposed.

## 10. Implementation order and team handoff
0–2h: freeze domain/contract, compose and repo, confirm official fixture bundle; frontend shell in parallel. 2–6h: R1/R3 arithmetic and event store, lifecycle, fixture A end-to-end; real telemetry stack in parallel. 6–10h: evidence joins, change adapters, LLM structured candidates and safety chain, baseline scenarios. 10–15h: outbox/idempotent Saga, Git PR adapter, approvals, verify; advanced SLO and scenario tests. 15–19h: bounded agent/guardrail faults, learning, self-observability, API replicas. 19–22h: A–R/variants/chaos, fix failures and integrate UI. 22–24h: evidence, ADR/C4, demo rehearsal and submission. These are aggressive planning targets, not guaranteed completion; assign dedicated frontend, domain/AI, infrastructure/backend and integration/testing owners (combine latter roles for 3 people). Do not treat R7–R17 as optional.

## 11. Definition of done for AI coding agent
Inspect existing code and installed skills; create minimal complete vertical slice before broad refactor. Implement real behavior, no fake evidence or canned scenario outputs. Every stage/port has tests; domain imports tested; migrations reproducible; actual API and UI integrated; no secrets committed. Run lint/typecheck/tests and compose smoke tests. Report changed files, actual commands/results, unimplemented requirements and limitations. Provide README startup steps that match actual repo, ADRs and diagrams. Do not claim full compliance until all A–R and mandatory architecture/chaos checks run successfully. Never execute real production remediation.

## Acceptance gate
Show actual failover and no duplicate effect; later decision uses correction; all A–R measured or explicitly marked blocked; architecture and contract tests pass.

## Handoff
Update `backend/PROGRESS.md` with changed files, commands and actual outputs, requirement coverage, known gaps and next phase. Commit only if requested. Do not advance if a required gate failed; record the blocker and continue only independent work.
