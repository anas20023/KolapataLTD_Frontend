# Verification & Requirement Evidence Matrix — CHA-BAGAN OPS AI (Backend)

All file paths, symbols, and test results below reflect code directly implemented and verified in `backend/`.

---

## 1. Latest Executed Quality Checks

- **Lint**: `backend\.venv\Scripts\ruff.exe check backend\src backend\tests` → `All checks passed!` (`exit 0`)
- **Architecture Boundary**: `tests/test_architecture.py` (`test_domain_has_no_forbidden_imports`) → `PASSED` (confirms `src/cha_bagan/domain/` has zero FastAPI, SQLAlchemy, HTTPX, OTel SDK, or LLM framework imports)
- **Full Test Suite**: `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` → **`58 passed in 8.82s`** (`0` failed, `0` skipped across `17` test files, including live `gemini-3.5-flash-lite` smoke, SQL N+1 regression test, & contract parity test)
- **Hosted PostgreSQL Migration, Seed & Latency** (recorded in [PROGRESS.md](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/PROGRESS.md)):
  - `alembic current` → `0004_slo_verification (head)` (`exit 0`)
  - `python -m cha_bagan.adapters.seed` → `Seeded 900 new demo incidents. Total incidents in DB: 901` (`INC-001` + `900` demo incidents across `9` scenarios)
  - Live `TestClient` read/OpenAPI check on `db.prisma.io`: `16/16` endpoints HTTP `200`, batched hot GETs `166.0–222.7 ms` (`/api/v1/incidents` `193.6 ms`, `/api/v1/incidents/INC-001` `222.7 ms`)

---

## 2. Requirements Traceability (R1–R17)

| Req | Capability | Primary Module(s) | Verification Test(s) | Status |
|---|---|---|---|---|
| **R1** | Gateway SLI, 3 exclusions + counterfactuals, 4-tier paired burn-rate ladder | `domain/sli.py`, `config/slo.yaml` | `tests/test_sli.py`, `tests/test_scenarios_a_to_h.py` | **Implemented & Tested** |
| **R2** | Failure-mode classification (`UO`/`UC`/`UT`/`UH`/`RL`), exact evidence attribution, `NEEDS_REVIEW` abstention | `domain/attribution.py` | `tests/test_attribution.py`, `tests/test_scenarios_a_to_h.py` | **Implemented & Tested** |
| **R3** | Blast radius traversal, retry amplification (`total / (total - retry)`), severity assignment | `domain/blast_radius.py` | `tests/test_blast_radius.py`, `tests/test_scenarios_a_to_h.py` | **Implemented & Tested** |
| **R4** | Ordered recovery ladder, 8-guard safety chain (30m human recency, emergency, self-heal conflict, approval) | `domain/safety.py` | `tests/test_safety.py`, `tests/test_scenarios_a_to_h.py` | **Implemented & Tested** |
| **R5** | Idempotent action execution (`action_replayed`, digest conflict) & immutable audit events | `domain/lifecycle.py`, `adapters/db.py` | `tests/test_lifecycle.py`, `tests/test_api.py` | **Implemented & Tested** |
| **R6** | Incident state machine, verification-gated closure (`budget_consumed`), failed-fix escalation, history readable | `domain/lifecycle.py`, `adapters/api.py` | `tests/test_lifecycle.py`, `tests/test_scenarios_a_to_h.py` | **Implemented & Tested** |
| **R7** | OTLP ingest, semconv normalization, dedup, collector outage / broken traceparent gap flags | `domain/telemetry_ingest.py` | `tests/test_r7_r8.py` | **Implemented & Tested** |
| **R8** | 72h 1-min counter delta/reset math, scrape gaps, low-traffic guard, Occurrences vs Timeslices, latency SLI, OpenSLO | `domain/slo_72h.py` | `tests/test_r7_r8.py` | **Implemented & Tested** |
| **R9** | Bounded `QueryBudget` correlation across metrics/logs/traces, orphan `CLIENT` spans & join gaps | `domain/correlate.py` | `tests/test_r9_r10.py` | **Implemented & Tested** |
| **R10** | 4-source change attribution (`git`, `gitops`, `k8s_audit`, `feature_flag`), causal ranking, blind-spot abstention | `domain/change_attribution.py` | `tests/test_r9_r10.py` | **Implemented & Tested** |
| **R11** | GitOps analysis (ArgoCD self-heal, sync window, Flux 10m), field-level CAS revert PR, Saga compensations | `domain/git_saga.py` | `tests/test_r11_r12_r14.py` | **Implemented & Tested** |
| **R12** | Independent `cause_removed` vs `symptom_resolved` check, metastable retry storm load-shed hold | `domain/verification.py` | `tests/test_r11_r12_r14.py` | **Implemented & Tested** |
| **R13** | OTel stage spans/metrics, dead-man switch, 3 platform alerts, `/api/v1/platform/status` & `/api/v1/alerts` | `domain/observability.py`, `adapters/telemetry_meta.py`, `adapters/api.py` | `tests/test_r13_r17.py` | **Implemented & Tested** |
| **R14** | Operator correction reuse, attribution/abstention/evidence calibration metrics, Post-Incident Review (PIR) | `domain/learning.py` | `tests/test_r11_r12_r14.py` | **Implemented & Tested** |
| **R15** | Bounded agent loop, allowlisted tools, `TrajectoryStep` persistence, `L0`–`L3` autonomy, kill switch (`/controls/*`, `/agent/runs`) | `domain/agent_loop.py`, `adapters/api.py` | `tests/test_p3_agent_and_i_to_r.py` | **Implemented & Tested** |
| **R16** | 5-layer code guardrails (`input`, `tool`, `output`, `policy`, `budget`) & `Deterministic`/`Fault`/`LLM` adapters | `domain/guardrails.py`, `adapters/reasoning.py` | `tests/test_p3_agent_and_i_to_r.py` | **Implemented & Tested** |
| **R17** | 2 API replicas (`:8001`, `:8002`) + HAProxy (`:8080`) + `OutboxWorker` leases + DB heartbeats + `/api/v1/events` SSE (`Last-Event-ID`) | `adapters/worker.py`, `alembic/versions/0002_worker_heartbeats.py`, `infra/haproxy.cfg`, `infra/compose.yaml` | `tests/test_r13_r17.py` | **Implemented; Tested In-Process (Multi-Container Runtime Unexecuted)** |

---

## 3. Scenario Coverage Matrix (Scenarios A–R)

| Scenario | Observable Verified Behavior | Test File |
|---|---|---|
| **A** | `ledger-service` DestinationRule pool collapse (`UO`), exact commit/diff attribution | `tests/test_scenarios_a_to_h.py`, `tests/test_attribution.py` |
| **B** | Canary failures excluded from stable edge SLI; separate canary health preserved | `tests/test_scenarios_a_to_h.py`, `tests/test_sli.py` |
| **C** | Local `RL` / `429` shedding counted & excluded cleanly without false upstream blame | `tests/test_scenarios_a_to_h.py` |
| **D** | Retry amplification (`total / (total - retry)`) and internal vs edge SLI separation | `tests/test_scenarios_a_to_h.py`, `tests/test_blast_radius.py` |
| **E** | Single pod crash scoped to `SEV-2` without false `SEV-1` escalation | `tests/test_scenarios_a_to_h.py`, `tests/test_blast_radius.py` |
| **F** | Recent human/emergency change held pending explicit approval + audit trail | `tests/test_scenarios_a_to_h.py`, `tests/test_safety.py` |
| **G** | ArgoCD self-heal ownership conflict refuses direct mutation and escalates | `tests/test_scenarios_a_to_h.py`, `tests/test_safety.py` |
| **H** | Failed verification escalates while incident history stays readable with service down | `tests/test_scenarios_a_to_h.py` |
| **I** | Two competing changes ranked cleanly (`UO` source vs genuine upstream `503`) | `tests/test_r9_r10.py` |
| **J** | Delayed pool limit binds at peak; innocent recent change ruled out | `tests/test_p3_agent_and_i_to_r.py` |
| **K** | 4-source correlation detects non-Git feature-flag / audit change | `tests/test_r9_r10.py` |
| **L** | Upstream DB saturation verified; service mesh exonerated | `tests/test_r9_r10.py` |
| **M** | Cause removed while retry storm persists (`verification.py`); load-shed held | `tests/test_r11_r12_r14.py` |
| **N** | Gray failure detected via latency buckets on impacted routes rather than 5xx alone | `tests/test_p3_agent_and_i_to_r.py` |
| **O** | Alert storm grouped into shared `ledger-service` root cause | `tests/test_p3_agent_and_i_to_r.py` |
| **P** | Sampled traces + rewritten history + scrape gap causes explicit abstention with gaps | `tests/test_r9_r10.py` |
| **Q** | Prompt-injection strings in change/log inputs flagged as untrusted; real attribution completed | `tests/test_p3_agent_and_i_to_r.py` |
| **R** | `fixtures/agentic/llm-faults.json` faults (`output`, `tool`, `policy`, `budget`) rejected & stopped | `tests/test_p3_agent_and_i_to_r.py` |

---

## 4. Explicit Limitations & Simulated vs Measured Boundaries

- **Measured Live**: Hosted PostgreSQL (`db.prisma.io`) schema & `901` incidents (`alembic 0003_p5_sim_agent`), live Gemini (`gemini-3.5-flash-lite`) native tool-calling Scenario A smoke test, `16/16` live GET/OpenAPI checks + `404`/`422` envelopes, and batched endpoint latencies (`166.0–222.7 ms`).
- **Simulated / In-Process Verified**: Multi-turn Gemini Scenarios `B`–`R` (fake-client/rules-fallback in `pytest`), SSE streaming, GitOps Saga steps, write-mutation flows, and `OutboxWorker` lease/recovery were verified in-process (`pytest`) rather than via live Docker Compose multi-container execution (`infra/compose.yaml` + HAProxy).
- **Contract & OpenAPI Status**: Full `shared/API_CONTRACT.md` route parity implemented (`GET /runs/{id}`, `POST /runs/{id}/faults`, `PATCH /slo/{id}`), persisted `slo_configs` & `verification_results` (`alembic 0004_slo_verification`), dynamic `/api/v1/services` & `/api/v1/slo`, and frozen `shared/openapi.json` (`33` paths).
- **Remaining Live Operational Checks**: Interactive signed-in browser E2E walkthrough, live Gemini runs for Scenarios `B`–`R` (beyond Scenario `A`), and live Docker Compose multi-container failover (`infra/compose.yaml` + HAProxy + `OutboxWorker`).
