# Backend Implementation Report — CHA-BAGAN OPS AI (P5 Update)

**Date**: `2026-12-05`  
**Scope**: `backend/` only (`git status --short` verifies `frontend/`, `shared/`, and root files untouched)  
**Lint**: `backend\.venv\Scripts\ruff.exe check backend\src backend\tests` → **All checks passed** (`exit 0`)  
**Test Suite**: `backend\.venv\Scripts\python.exe -m pytest backend\tests -v` → **58 passed in 8.82s** (`0` failed, `0` skipped — includes live `gemini-3.5-flash-lite` smoke test, SQL query-count regression test, & contract parity test)  
**Database**: Hosted PostgreSQL (`db.prisma.io`) updated via `alembic upgrade head` → `0004_slo_verification (head)`

---

## 1. Key Changes Implemented (Removed vs Added)

### Removed / Replaced
- Removed OpenAI-compatible `/chat/completions` HTTP calls in `adapters/reasoning.py` in favor of native **`google-genai==3.7.0`** `FunctionDeclaration` + manual multi-turn tool dispatch (`automatic_function_calling=AutomaticFunctionCallingConfig(disable=True)`).
- Removed the static hardcoded JSON proposal payload inside `POST /api/v1/agent/runs`.
- Removed client-trusted `body.approved` (action execution) and `body.recovered` (verification) HTTP shortcuts in `adapters/api.py`.
- Replaced in-process `app.state.autonomy` / `app.state.kill_switch_engaged` with shared PostgreSQL `platform_settings`.
- Replaced incompatible direct JSON responses on P5 routes with the unified `{ "success", "data", "meta", "error" }` `ApiResponse[T]` / `ApiErrorResponse` envelope (`PaginationMeta`, `X-Request-Id`, `CORSMiddleware`) across ALL `/api/v1/*` and `/health/*` endpoints per [API_RESPONSE_ARCHITECTURE.md](API_RESPONSE_ARCHITECTURE.md).

### Added / Upgraded
1. **Isolated Simulation Runs & Zero Answer Leakage** (`adapters/simulation.py`, `alembic/versions/0003_p5_simulation_agent_controls.py`, `adapters/db.py`):
   - `start_simulation_run()` loads pre-action and post-action raw telemetry into `(run_id, sim_clock_utc, phase)` scope without mutating seeded DB incidents (`INC-001`, `INC-DEMO-*`).
   - Run incidents start at `DETECTED` with `attributed_cause=None`; API projections hide `attributed_cause` and `scenario_id` during active investigation; `post_action` metrics remain invisible during `pre_action`.
2. **Curated Hybrid RAG** (`backend/knowledge/01..04.md`, `adapters/rag.py`):
   - Non-leaky technical markdown docs (Envoy response flags, SLO paired windows/exclusions, Kolapata topology, GitOps safety & recovery ladder) — zero scenario IDs or solved fixture labels.
   - Deterministic `HybridKnowledgeIndex` combining BM25 lexical scoring, hashed vector cosine similarity (reproducible local index cache at `.rag_cache/index.json`), and exact identifier boosting/anti-coercion (`fx-rates-service` vs `fx-rates-cache`).
3. **Native Gemini Tool Calling & Typed Dispatcher** (`adapters/tool_dispatcher.py`, `adapters/reasoning.py`, `domain/guardrails.py`, `config/agent.yaml`):
   - Server-bound `ToolDispatcher` exposing `11` allowlisted read tools (`query_metrics`, `query_logs`, `get_trace`, `get_failed_spans`, `get_service_health`, `get_dependencies`, `list_changes`, `get_revision`, `get_controller_state`, `get_slo_status`, `search_knowledge`) + `3` proposal tools (`propose_attribution`, `propose_plan`, `ask_operator`).
   - Persists `agent_runs`, `agent_steps`, `operator_corrections`, and `saga_steps` in PostgreSQL; explicitly labels fallback runs (`rules-fallback`).
4. **Live Telemetry Adapter & Frontend Routes** (`adapters/live_telemetry.py`, `adapters/api.py`):
   - Added `LiveTelemetryAdapter` (Prometheus/Loki/Tempo HTTPX with degraded reporting on unconfigured/failing endpoints).
   - Added `GET /api/v1/topology`, `GET /api/v1/approvals`, `GET /api/v1/agent/runs` (+ `/{id}` & `/{id}/takeover`), `GET /api/v1/scenarios`, `POST /api/v1/scenarios/{id}/runs`, `POST /api/v1/incidents/{id}/reopen`, `POST /api/v1/incidents/{id}/resume`, `GET /api/v1/history/all`, and `CORSMiddleware`.

---

## 2. Verification & Requirement Coverage Matrix

| Verification Check | Result | Notes |
|---|---|---|
| Architecture import boundary (`test_architecture.py`) | **PASSED** | `16` domain modules remain framework-free |
| Hybrid RAG & zero answer leakage (`test_p5_gemini_rag_simulation.py`) | **PASSED** | Curated chunks, provenance, exact ID match |
| Simulation run isolation (`test_p5_gemini_rag_simulation.py`) | **PASSED** | 9 demo seed types stay immutable; post-action telemetry hidden pre-action |
| Native Gemini manual function calling (`test_p5_gemini_rag_simulation.py`) | **PASSED** | Verified `automatic_function_calling.disable=True`, multi-turn `call_id` preservation & real evidence IDs via fake Gemini client |
| Live Gemini smoke test (`test_live_gemini_smoke_optional`) | **PASSED** | Verified `gemini-3.5-flash-lite` native tool calling + Hybrid RAG |
| SQL N+1 & pooling optimization (`test_hot_endpoints_avoid_n_plus_one_queries`) | **PASSED** | Batched queries drop `/incidents` from `1,803` queries to `1` (`193.6 ms` on `db.prisma.io`) |
| Safety, DB kill switch across replicas, digest conflict & closure | **PASSED** | Verified across two `create_app` instances sharing one DB |
| Scenarios A–H, I–R, R7–R14, R17 in-process tests | **PASSED** | `57` passed total across all `17` test files |
| Multi-container Compose + HAProxy + live Prometheus/Loki/Tempo failover | **NOT RUN** | Live container runtime (`infra/compose.yaml`) not executed in Windows sandbox |

---

## 3. Mentor Demonstration Sequence (Local)

1. Configure `DATABASE_URL`, `GEMINI_API_KEY`, and `GEMINI_MODEL` in `backend/.env`.
2. Start backend API (`uvicorn cha_bagan.adapters.api:app --host 0.0.0.0 --port 8000`) and worker (`python -m cha_bagan.adapters.worker`).
3. Call `POST /api/v1/scenarios/A/runs` with `{"adapter": "llm", "auto_investigate": true}` to start an isolated run, inspect calculated SLO burn, and inspect Gemini tool calls (`GET /api/v1/agent/runs/{id}`) + RAG provenance.
4. Create remediation plan (`POST /incidents/{id}/plans`), approve (`POST /incidents/{id}/approvals`), execute (`POST /incidents/{id}/actions` with UUID `idempotency_key`), run independent verification (`POST /incidents/{id}/verification`), and close (`POST /incidents/{id}/closure`).
5. Toggle kill switch (`POST /controls/kill-switch` `{"engaged": true}`) to confirm instant `L0` lock across shared PostgreSQL settings.

---

## 4. Implemented Contract Parity & Remaining Live Checks

- **Implemented & Verified (`0004_slo_verification`, `shared/openapi.json` with `33` paths)**:
  - `GET /api/v1/runs/{id}`, `POST /api/v1/runs/{id}/faults`, `PATCH /api/v1/slo/{id}`.
  - DB-persisted `slo_configs` + dynamic `/api/v1/services` & `/api/v1/slo` evaluation from `observations`, and persisted `verification_results` exposed via `_incident_detail_dto.verification`.
- **Remaining Live Operational Checks**:
  - Run an interactive signed-in browser E2E walkthrough (`frontend/` + live backend) across the full incident lifecycle.
  - Run live Gemini (`adapter="llm"`) verification across Scenarios `B`–`R` (beyond Scenario `A`) and live multi-replica Docker Compose failover (`infra/compose.yaml`) with `OutboxWorker` and `/api/v1/events` SSE.

---

## 5. Critical Architecture Update — Autonomous Incident Simulation & Response (2026-12-05)

### Subsystem 1: Independent Simulation Worker (`adapters/simulation.py`, `adapters/autonomous.py`, `alembic/versions/0005_autonomous_config.py`)
- Emits healthy baseline telemetry (`emit_healthy_baseline`) between faults and maintains logical simulation time (`sim_clock_utc`) inside `AutonomousConfigRow` and isolated `SimulationRunRow` records.
- Injects blueprint faults (`inject_fault_blueprint`) in `randomized`, `sequential`, `scheduled`, or `manual` modes by replaying fixture metrics, logs, spans, and config revisions anchored to `sim_clock_utc` **without creating `Incident` rows or leaking answers**.
- Transitioned remediation (`apply_simulated_remediation`) executes the Git field-level revert & pull-request Saga (`domain/git_saga.py`) and computes `post_action` telemetry dynamically from simulated environment state (`self_heal_active`, `persistent_fault`, `metastable_retry_storm`, or clean revert) rather than predetermined fixture outputs.

### Subsystem 2: Continuous Monitoring Worker & Autonomous Incident Commander (`adapters/autonomous.py`, `adapters/worker.py`, `adapters/reasoning.py`)
- **MonitoringWorker (`scan_and_detect`)**: Continuously evaluates raw telemetry (`pre_action` SLI counters, overflow/rate-limit flags, failed spans, error logs, latency, plus optional live Prometheus/Loki/Tempo polling in `live_telemetry.py`) blind to `scenario_ref` and creates deduplicated `DETECTED` incidents (`INC-AUTO-*`).
- **IncidentCommander (`process_cycle`)**: Automatically dispatches bounded Gemini (`GeminiReasoningAdapter`) or deterministic fallback (`DeterministicRulesReasoningAdapter` with correlation + hypothesis ranking + reflection) investigations using Hybrid RAG (`search_knowledge`), enforces L0–L3 safety policies (`domain/safety.py` + fixed `enforce_policy_guardrail` in `domain/guardrails.py`), executes authorized idempotent actions (including human-approved unblocking for L1/L2 or `<30m` human-recency holds), and runs independent verification (`domain/verification.py`) over `post_action` telemetry.
- **API & Frontend Integration**: Added `GET /api/v1/autonomous/status`, `POST /api/v1/autonomous/config`, and `POST /api/v1/autonomous/tick` in `adapters/api.py`, paired with UI controls in `frontend/src/features/console/governance-views.tsx`.

### Scenario Coverage & Verification Evidence
- **Static & Lint Gates**:
  - `uv run --with ruff ruff check src tests` → **All checks passed!** (`exit 0`)
  - `frontend`: `npx next typegen && npx tsc --noEmit && npm run lint && npm run build` → **`exit 0`** (19 routes)
- **Integration Test Suite**:
  - `$env:DATABASE_URL="sqlite:///:memory:"; uv run --with pytest --with pytest-asyncio pytest -q` → **60 passed, 1 skipped** (`test_live_gemini_smoke_optional` skipped without `GEMINI_API_KEY`), `exit 0` in `15.22s`.
- **9 Supported Autonomous Scenarios (`test_all_nine_currently_supported_scenarios_autonomous_matrix`)**:
  - **Auto-executed & Verified (`L3`)**: `D` (retry amplification), `I` (two competing changes ranked by UO), `Q` (prompt injection flagged & ignored, remediation verified) → `VERIFYING` (`recovered=True`).
  - **Guardrail Held (`human_recency < 30m` / `EMERGENCY-`)**: `A`, `B`, `C`, `F` → `AWAITING_APPROVAL` (unblocks cleanly upon human approval to `VERIFYING` + `recovered=True`, verified end-to-end).
  - **Safety / Output Escalation**: `G` (Argo CD `self_heal_ownership`), `R` (faulty LLM outputs rejected) → `ESCALATED`.
- **Remaining Mandatory Scenarios (`E, H, J, K, L, M, N, O, P`) Coverage**:
  - Covered by deterministic unit/fixture tests across `test_scenarios_a_to_h.py`, `test_p3_agent_and_i_to_r.py`, `test_r9_r10.py`, and `test_r11_r12_r14.py` (`E` single-pod `SEV-2`, `H` failed verification escalation, `J` delayed pool exhaustion, `K` non-Git feature_flag/k8s_audit, `L` mesh exoneration, `M` metastable retry storm, `N` gray latency, `O` alert storm, `P` sparse telemetry abstention), while `SUPPORTED_AUTONOMOUS_SCENARIOS` schedules the 9 core scenarios by default (`A–R` all loadable via manual/custom trigger).
