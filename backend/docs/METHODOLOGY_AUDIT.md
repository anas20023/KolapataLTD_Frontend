# Backend Methodology Audit — CHA-BAGAN OPS AI

> **Audit Date**: `2026-12-05`  
> **Scope**: `backend/` inspected against `frontend/` API consumers, hosted PostgreSQL seed logic, and the **Gemini API + Hybrid RAG + Native Tool Calling + Bounded Agent** specification.  
> **Baseline Checks**: `ruff check backend\src backend\tests` (`All checks passed!`), `pytest backend\tests -v` (`50 passed in 3.98s`).

---

## 1. Environment & Dependency Inventory (Names Only — No Secrets)

- **Python / Package Manager**: Python `3.14.6` in `backend\.venv`; editable package `cha-bagan-ops-ai==0.1.0` (`pyproject.toml`).
- **Configured `.env` keys**: `DATABASE_URL` only. (`GEMINI_API_KEY`, `GEMINI_MODEL`, `REASONING_ADAPTER`, `TELEMETRY_ADAPTER`, `DEFAULT_AUTONOMY`, `KILL_SWITCH` are **not yet configured**.)
- **Installed AI/RAG Packages**: `httpx==0.29.0`, `pydantic==2.14.4`, `opentelemetry-sdk==1.45.3`. (`google-genai`, `faiss-cpu`, `sentence-transformers` are **not installed**.)
- **PostgreSQL Schema (`alembic/` `0002_worker_heartbeats`)**:
  - Backend tables (`7` active + `1` legacy/alembic): `incidents`, `history_events`, `idempotency_keys`, `observations`, `config_revisions`, `remediation_plans`, `outbox_events`, `worker_heartbeats`.
  - Better Auth tables (`4`, owned by frontend Prisma): `user`, `session`, `account`, `verification`.
- **Entrypoints & Commands**:
  - API: `uvicorn cha_bagan.adapters.api:app --host 0.0.0.0 --port 8000`
  - Worker: `python -m cha_bagan.adapters.worker`
  - Seeder: `python -m cha_bagan.adapters.seed`
  - Migrations: `alembic upgrade head` (from `backend/`)
  - Compose: `docker compose -f infra/compose.yaml up -d --build` (from `backend/`)

---

## 2. Capability Audit Matrix

| Capability | Status | File & Symbol | Evidence | Gap | Proposed Change |
|---|---|---|---|---|---|
| **Hexagonal Boundary & Ports** | Implemented | [driven.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/ports/driven.py), [driving.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/ports/driving.py), `tests/test_architecture.py` | `16` domain modules pass zero-framework import test | Domain `agent_loop.py` accepts pre-supplied `raw_outputs` instead of driving multi-turn tool calls | Extend `Reasoning` / tool dispatcher port for multi-turn native function calling |
| **Deterministic SLO & Exclusions (R1, R8)** | Implemented | `domain/sli.py`, `domain/slo_72h.py`, `config/slo.yaml` | `test_sli.py`, `test_r7_r8.py`, `test_scenarios_a_to_h.py` pass | Computed mainly in unit tests / seed time; `/api/v1/slo` returns raw YAML | Compute live per-run SLIs, counterfactuals, and 4 paired windows dynamically in `SloServiceDto` |
| **Failure Attribution & Blast Radius (R2, R3, R10)** | Implemented | `domain/attribution.py`, `domain/blast_radius.py`, `domain/change_attribution.py` | Verified on Scenarios A–E, I, K, L, P | Not yet invoked dynamically via agent tool calls inside `simulation_runs` | Wire into read/proposal tools and validate candidate diffs against observed revisions |
| **9 Seeded Simulation Cases & Leakage Isolation** | **Partial / Leaky** | [seed.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/adapters/seed.py#L23-L353), [db.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/adapters/db.py#L53-L130) | `INC-001` + `INC-DEMO-0001..0900` seeded across 9 templates | Demo rows have `attributed_cause` + `scenario_id` + `ruled_out` pre-populated and **zero** `observations` / `config_revisions`; no `simulation_runs` or `sim_clock_utc` | Add `simulation_runs` & `evaluation_truth` tables; populate pre/post-action raw telemetry per scenario; project non-leaky DTOs (`attributed_cause` hidden before attribution) |
| **Hybrid RAG & Knowledge Corpus** | **Missing** | *(None)* | Repo grep for `faiss\|bge\|embedding\|search_knowledge` returned `0` matches | Zero curated tech docs, zero chunker, zero dense/BM25 index, zero provenance tracking | Add curated `backend/knowledge/` docs (no ground truth), deterministic hybrid retriever (`adapters/rag.py`), and `search_knowledge` tool |
| **Gemini Adapter & Native Function Calling** | **Missing (Wrong Provider)** | [reasoning.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/adapters/reasoning.py#L46-L81), [pyproject.toml](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/pyproject.toml) | `LlmReasoningAdapter` uses OpenAI `/chat/completions` (`LLM_BASE_URL`, `LLM_MODEL="gpt-4o-mini"`) | No `google-genai` dependency, no `GEMINI_API_KEY`/`GEMINI_MODEL`, no `FunctionDeclaration`, single-shot call only | Install `google-genai`; implement native manual tool-calling loop with typed tool dispatcher (`adapters/tool_dispatcher.py`) |
| **Bounded Agent Trigger & Trajectory Persistence** | **Partial (Hardcoded)** | [api.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/adapters/api.py#L890-L919), [agent_loop.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/domain/agent_loop.py) | Scenario Q/R tests pass on static outputs | `POST /api/v1/agent/runs` hardcodes a static `"DestinationRule/ledger-service"` payload for non-fault runs; trajectories are not persisted to DB | Trigger loop from computed SLO burn; persist `agent_runs` + `agent_steps` and atomic budgets in PostgreSQL |
| **5-Layer Code Guardrails (R15, R16)** | Implemented (In-Process) | [guardrails.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/domain/guardrails.py), `tests/test_p3_agent_and_i_to_r.py` | Rejects `llm-faults.json` output/tool/policy/budget faults; flags Scenario Q injection | Needs argument/scope validation for all 11 read tools + proposal tools in tool dispatcher | Extend tool dispatcher validation + strict Pydantic schemas matching spec §5.C/D |
| **Safety Chain, Approval & Simulated Executor (R4, R5, R11)** | **Partial (Client Trust Shortcut)** | [api.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/adapters/api.py#L544-L764), `domain/safety.py`, `domain/git_saga.py` | 8-guard chain and Git Saga tests pass in unit suite | `api.py` checks `body.approved` boolean instead of persisted `RemediationPlanRow` digest/version; uses `lambda` executor and unscoped `revs[0]`; `kill_switch_engaged` lives only on `app.state` | Verify persisted `plan_version` + `action_digest` + DB `platform_settings.kill_switch_engaged`; wire `SimulatedClusterAdapter` & Git PR Saga DB checkpoints |
| **Independent Verification & Closure (R6, R12)** | **Partial (Client Bool Shortcut)** | [api.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/adapters/api.py#L163-L166), `domain/verification.py` | `evaluate_recovery_state` handles Scenario M in unit tests | `POST /incidents/{id}/verification` trusts client `body.recovered: bool` | Read post-action observations for hold window and compute recovery deterministically |
| **Frontend API Compatibility & CORS (P5.F)** | **Broken Contract** | [api.py](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/backend/src/cha_bagan/adapters/api.py) vs [frontend/src/types/api.ts](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/frontend/src/types/api.ts), [queries.ts](file:///j:/ALIF/hacathon_sylet/KolapataLTD_Frontend/frontend/src/features/console/queries.ts) | Frontend calls `13` endpoints expecting unwrapped DTOs / `{items,total,next_cursor,source}` / `{error,message,detail}` | Current API uses `{success,data,meta,error}`, lacks `CORSMiddleware`, misses `/topology`, `/approvals`, `/agent/runs` (GET), `/scenarios`, `/history/all`, and mismatches `/services`, `/slo`, `/incidents/{id}` DTOs | Add `CORSMiddleware`, missing routes, and align responses/errors to `frontend/src/types/api.ts` |
| **Part II Live Telemetry & Multi-Replica Runtime (R7, R13, R17)** | Partial / Unverified Runtime | `domain/telemetry_ingest.py`, `adapters/worker.py`, `infra/compose.yaml`, `infra/haproxy.cfg` | Unit & in-process tests pass (`test_r13_r17.py`) | No live Prometheus/Loki/Tempo HTTP adapters; Compose + HAProxy + worker failover not run in live container test | Add live query adapters (`TELEMETRY_ADAPTER=live`), local collector metrics ingest, and run Compose failover verification |

---

## 3. Immediate Action Order (P5)

1. Align `/api/v1` API contract & CORS with `frontend/` (without touching `frontend/`).
2. Add DB migrations for `simulation_runs`, `platform_settings`, `agent_runs`, `agent_steps`, `saga_steps`, and non-leaky telemetry projections.
3. Build `backend/knowledge/` + deterministic Hybrid RAG retriever (`search_knowledge`).
4. Replace OpenAI `/chat/completions` and hardcoded `start_agent_run` with `google-genai` native tool calling + typed tool dispatcher + DB-backed guardrails/approvals/post-action verification.
5. Expand tests (`fake Gemini`, gated live Gemini smoke test, RAG retrieval, simulation isolation, concurrency, live collector/failover) and publish `backend/docs/IMPLEMENTATION_REPORT.md`.
