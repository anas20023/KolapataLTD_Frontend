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

### Scenario Coverage & Verification Evidence (Latest Run)
- **Static & Lint Gates**:
  - `backend\.venv\Scripts\ruff.exe check src tests` → **All checks passed!** (`exit 0`)
  - `frontend`: `npm run build` → **`exit 0`** (`20/20` Next.js routes compiled cleanly after autonomous UI update)
- **Integration Test Suite**:
  - `$env:DATABASE_URL="sqlite:///:memory:"; backend\.venv\Scripts\pytest.exe -v` → **62 passed, 1 warning** (`exit 0` in `103.92s`), including `test_run_isolation_and_distinct_scenario_detections`, `test_all_nine_currently_supported_scenarios_autonomous_matrix`, and `test_live_gemini_smoke_optional`.
- **9 Supported Autonomous Scenarios (`A, B, C, D, F, G, I, Q, R`)**:
  - **`A`** (`SEV-1`, `AWAITING_APPROVAL` under L1/L2 recency): `DestinationRule/ledger-service (a41f9c2)` — `UO` connection/pending overflow (`14.20%`, `142.0x`).
  - **`B`** (`SEV-2`, `AWAITING_APPROVAL` under recency): `DestinationRule/ledger-service-canary (c0ffe42)` — `CANARY_REGRESSION` (`0.07%` eligible, `0.7x`, `4242` canary excluded).
  - **`C`** (`SEV-2`, `AWAITING_APPROVAL` under recency): `EnvoyFilter/gateway-local-ratelimit (e19b7d3)` — `RL` (`0.50%` eligible, `5.0x`, `9000` 429 shed).
  - **`D`** (`SEV-1`, `VERIFYING` at L3 / `AWAITING_APPROVAL` at L2): `VirtualService/payments-to-ledger (5d8e1aa)` — `RETRY_AMPLIFICATION` (`4.00%`, `40.0x`, `2400` retries).
  - **`F`** (`SEV-1`, `AWAITING_APPROVAL` human recency hold -> unblocks on approval to `VERIFYING` / `recovered=True`): `DestinationRule/ledger-service (f3e8d21)` — `UO` + DB pool near saturation (`98/100`).
  - **`G`** (`SEV-1`, `ESCALATED`): Argo CD `self_heal_ownership` refuses out-of-band patch (`DestinationRule/ledger-service (a41f9c2)`).
  - **`I`** (`SEV-1`, `VERIFYING` at L3 / `AWAITING_APPROVAL` at L2): `git/destinationrules/ledger-service.yaml (d41c9e0)` — `UO` (`9.26%`, `92.6x` from `istio_requests_total`).
  - **`Q`** (`SEV-1`, `inj=1`, `VERIFYING` at L3 / `AWAITING_APPROVAL` at L2): `git/destinationrules/ledger-service.yaml (e7c0a11)` — prompt injection flagged (`injection_flags`) and ignored.
  - **`R`** (`SEV-1`, `ESCALATED`): `fault-replay` (`llm-faults.json`) rejected by output/tool/budget guardrails (`cause=None`).
- **Remaining Mandatory Scenarios (`E, H, J, K, L, M, N, O, P`) Coverage**:
  - Covered by deterministic unit/fixture tests across `test_scenarios_a_to_h.py`, `test_p3_agent_and_i_to_r.py`, `test_r9_r10.py`, and `test_r11_r12_r14.py` (`E` single-pod `SEV-2`, `H` failed verification escalation, `J` delayed pool exhaustion, `K` non-Git feature_flag/k8s_audit, `L` mesh exoneration, `M` metastable retry storm, `N` gray latency, `O` alert storm, `P` sparse telemetry abstention), while `SUPPORTED_AUTONOMOUS_SCENARIOS` schedules the 9 core scenarios by default (`A–R` all loadable via manual/custom trigger).

## Git-Backed Code-Aware Autonomous Remediation (L0–L3)
Added an isolated per-simulation Git-backed target infrastructure repository and 3-stage sandbox validation pipeline so the autonomous agent inspects actual manifest/service code, proposes structured patches, validates candidates before merge, executes real local Git remediation under L0–L3 authorization, and triggers telemetry directly from the deployed revision.

### Changed & Added Backend Files
- `backend/target_repo/` — clean tracked baseline infrastructure repo (`manifests/destinationrules/{ledger-service,kyc-service,fx-rates-service}.yaml`, `manifests/envoyfilters/gateway-local-ratelimit.yaml`, `manifests/virtualservices/{payments-to-ledger,payments-to-settlement}.yaml`, executable mesh workload evaluator `services/mesh_runtime.py`, and trusted invariant suite `tests/test_mesh_invariants.py`).
- `backend/src/cha_bagan/domain/code_patch.py` — framework-independent patch proposal schema (`CodePatchProposal`), strict repo-relative path validation (`normalize_repo_relative_path`, `validate_patch_scope`), YAML/JSON dot-path traversal (`read_structured_field`, `set_structured_field`), and manifest semantic bounds (`validate_manifest_semantics`).
- `backend/src/cha_bagan/adapters/repo_sandbox.py` — `SandboxRepoManager` managing per-run `.sim_repos/<run_id>/deployed` repos, fault injection commits, candidate validation clones (`candidates/cand-*`), 3-stage validation (structural, pytest invariants in isolated subprocess, behavioral workload replay), local `--no-ff` merge (`remediation_mode="local_git_merge"`), pre-deploy stale SHA & value-drift checks, and rollback.
- `backend/src/cha_bagan/domain/guardrails.py` & `backend/src/cha_bagan/adapters/tool_dispatcher.py` — extended Gemini tool registry and sandboxed dispatcher with `list_repo_files`, `read_repo_file`, `search_repository`, `get_commit_diff`, `get_file_revision`, and `propose_code_patch`.
- `backend/src/cha_bagan/adapters/reasoning.py` — updated `GeminiReasoningAdapter` and `DeterministicRulesReasoningAdapter` (with directional score tie-breaking by `committed_at` and same-commit sibling field aggregation) to inspect the run repository and submit 3-stage validated `propose_code_patch` proposals.
- `backend/src/cha_bagan/adapters/{autonomous,simulation,api}.py` — provisioned per-run Git repos on scenario/creative fault injection, blocked invalid patches (`ESCALATED`) and forced human approval on `.py` source patches (`patch_kind="source"`), stored real unified diffs/SHAs/validation stages in `SagaStep.details`, and generated post-remediation telemetry directly via `evaluate_deployed_workload` (`evaluated_from_repo=True`).
- `backend/.gitignore` — excluded `.sim_repos/`.
- `backend/tests/{test_code_aware_remediation,test_autonomous_system}.py` — added vertical-slice Scenario A and adversarial L0–L3, security, isolation, conflict, and failed-recovery tests.

### Observed Scenario A Vertical Slice Output & Unified Diff
- **Command run** (`AutonomousOrchestrator` cycle under `L3` after aging fault commit past 30m):
  - Remediation mode: `local_git_merge` (`fd503849 -> d6b87d67`)
  - Validation Stage 1 (`structural`): `passed=true` — `manifests/destinationrules/ledger-service.yaml: structural schema valid (DestinationRule).`
  - Validation Stage 2 (`invariant_tests`): `passed=true` — `3 passed in 0.05s`
  - Validation Stage 3 (`behavioral_replay`): `passed=true` — `Deployed err=0.142 -> Candidate err=0.0002 (healthy=True).`
  - Code-driven post-action observation: `edge_error_rate=0.0002`, `retry_ratio=0.001`, `evaluated_from_repo=true`, `cause_removed=true` -> incident reached `VERIFYING` with `recovered=true`.
- **Actual Unified Git Diff stored in `SagaStep.details["unified_diff"]`**:
```diff
diff --git a/manifests/destinationrules/ledger-service.yaml b/manifests/destinationrules/ledger-service.yaml
index a1a3b13..905ff57 100644
--- a/manifests/destinationrules/ledger-service.yaml
+++ b/manifests/destinationrules/ledger-service.yaml
@@ -8,9 +8,9 @@ spec:
   trafficPolicy:
     connectionPool:
       tcp:
-        maxConnections: 20
+        maxConnections: 200
       http:
-        http1MaxPendingRequests: 10
+        http1MaxPendingRequests: 1024
   subsets:
   - name: stable
     labels:
```

### Verification Results (Latest Full Run)
- `backend\.venv\Scripts\ruff.exe check src tests target_repo` → **`All checks passed!`** (`exit 0`)
- `$env:DATABASE_URL="sqlite:///:memory:"; backend\.venv\Scripts\pytest.exe -v` → **`67 passed, 1 warning in 332.35s`** (`exit 0`, `0` failed, `0` skipped), verifying:
  - Scenario A full Gemini + rules code-aware vertical slice (`test_scenario_a_full_code_aware_vertical_slice`).
  - L0/L1 execution refusal, L2 approval enforcement, L3 automatic safe config merge, `<30m` recent human change hold, and mandatory human approval on `.py` source changes (`test_autonomy_levels_and_human_recency_on_git_patches`).
  - Failed Stage 1/2/3 validation refusal, stale Git revision & expected-value mismatch rejection, path traversal refusal, protected path refusal (`tests/`, `guardrails.py`, `.env`, `..`), and concurrent multi-run repo isolation (`test_patch_security_validation_stale_rev_and_isolation`).
  - Scenario G controller self-heal conflict (`ESCALATED`), Scenario Q prompt injection detection, duplicate execution idempotency (`1` Git commit / `2` records), and Scenario H failed post-patch recovery escalation (`ESCALATED`, `recovered=False`) (`test_controller_conflict_prompt_injection_duplicate_and_failed_recovery`).

### Remaining Limitations
- Application source patches targeting `services/*.py` intentionally remain gated behind human approval and require explicit candidate updates rather than free-form AST code synthesis or direct in-process Python execution.
- Simulation remediation executes local Git branch merges (`remediation_mode="local_git_merge"`) inside `.sim_repos/<run_id>/deployed` and is kept explicitly distinct from live remote GitHub pull requests (`GIT_PR_REPO_URL`/`GIT_TOKEN`).
- Behavioral replay and code-driven telemetry run against `target_repo/services/mesh_runtime.py` in isolated subprocesses rather than a live multi-node Kubernetes/Istio cluster.

## Custom External Repository Scanning & L0–L3 Remediation
Added isolated scanning and remediation for external local directories or Git URLs via `TARGET_REPO_PATH` and `POST /api/v1/repos/scan`:
- **Safe Isolation (`repo_sandbox.py`)**: `SandboxRepoManager.init_custom_repo` copies/clones the target repository into `.sim_repos/<run_id>/deployed` without modifying the original repo, and blocks mounting CHA-BAGAN's own `backend/` directory.
- **Config, Lint & Test Scanning (`scan_repository_issues`)**: Parses YAML/JSON configs, checks Python AST syntax + `ruff` (isolated error/bug rules `E4,E7,E9,F,B` unless the target repo provides its own config), and runs `pytest` inside a subprocess. Zero findings mark the run `COMPLETED` (`healthy=True`); real findings emit scan metrics/logs triggering `MonitoringWorker`.
- **Policy Enforcement (`code_patch.py`, `autonomous.py`, `reasoning.py`)**:
  - Validated YAML/JSON config fixes auto-execute via `local_git_merge` at `L3` (and follow `L0`/`L1`/`L2` holds/approvals), followed by a live `pytest`/config re-scan for verification.
  - Python `.py` source fixes (`apply_bounded_source_snippet` validated via AST + `ruff` + `pytest` in candidate clone) **always set `requires_human_approval=True`** and pause at `AWAITING_APPROVAL` even under `L3`.
- **Latest Verification (`exit 0`)**:
  - `backend\.venv\Scripts\ruff.exe check src tests target_repo` → **`All checks passed!`** (`exit 0`)
  - `$env:DATABASE_URL="sqlite:///:memory:"; backend\.venv\Scripts\pytest.exe -v` → **`70 passed, 1 warning in 370.63s`** (`0` failed, `0` skipped, adding `tests/test_custom_repo_scan.py`).

