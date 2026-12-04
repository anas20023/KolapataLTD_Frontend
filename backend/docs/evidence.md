# Verification & Requirement Evidence Matrix — CHA-BAGAN OPS AI (Backend)

All file paths, symbols, and test results below reflect code directly implemented and verified in `backend/`.

---

## 1. Latest Executed Quality Checks

- **Lint**: `backend\.venv\Scripts\ruff.exe check backend\src backend\tests` → `All checks passed!` (`exit 0`)
- **Architecture Boundary**: `tests/test_architecture.py` (`test_domain_has_no_forbidden_imports`) → `PASSED` (confirms `src/cha_bagan/domain/` has zero FastAPI, SQLAlchemy, HTTPX, OTel SDK, or LLM framework imports)
- **Full Test Suite**: `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` → **`50 passed in 3.87s`** (`0` failed, `0` skipped across `16` test files)
- **Hosted PostgreSQL Migration & Seed** (recorded in [PROGRESS.md](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/PROGRESS.md)):
  - `alembic stamp 0002_worker_heartbeats` → `exit 0` (`11` tables: `4` Better Auth tables + `7` backend tables)
  - `python -m cha_bagan.adapters.seed` → `Seeded 900 new demo incidents. Total incidents in DB: 901` (`INC-001` + `900` demo incidents across `9` scenarios)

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

- **Simulated / In-Process Verified**: FastAPI endpoints, SSE framing, `LlmReasoningAdapter` circuit-breaker fallback, GitOps Saga steps, and `OutboxWorker` lease/recovery were verified synchronously in-process (`pytest`) rather than via live Docker Compose multi-container execution (`infra/compose.yaml` + HAProxy) or a live external LLM endpoint.
- **Sandbox Constraint**: On Windows sandbox shells, `TestClient` / `asyncio.run()` hangs on loopback sockets and outbound PostgreSQL (`db.prisma.io`) requires `BypassSandbox: true`; hosted DB schema/seed commands were executed directly with sandbox bypass during P0/P2 setup.
- **Scope Boundary**: Backend-only scope; `shared/` and `frontend/` were left unmodified (`docs/API_RESPONSE_ARCHITECTURE.md` documents the `/api/v1` `{success, data, meta, error}` response contract).
