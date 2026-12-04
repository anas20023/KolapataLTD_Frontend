# Acceptance and source traceability

Use official §13 and §21 scenarios, corrected §17, R7–R17 §§18–20. All are required. Expected outcomes are test assertions only, not runtime branching.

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

## Requirement ownership
| Requirements | Backend phase | Frontend phase |
|---|---|---|
| R1,R3,R8 | 04 | 03,04 |
| R2,R10 | 05 | 04 |
| R4,R5,R6,R11,R12 | 06 | 05 |
| R7,R9 | 03 | 04 |
| R13,R14,R17 | 08 | 06,07 |
| R15,R16 | 05,06 | 05,06 |

Mandatory patterns, adapter swap, five ADRs and C4 diagrams: backend phases 01–08. Every test starts NOT RUN; only actual evidence changes status.
