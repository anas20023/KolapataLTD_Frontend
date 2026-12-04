# ADR-0006: Native Gemini Function Calling, Hybrid RAG, Simulation Isolation & Frontend Contract Alignment

- **Status**: Proposed (P5 Update Specification)
- **Date**: 2026-12-05
- **Scope**: `backend/src/cha_bagan/`, `backend/knowledge/`, `backend/alembic/`
- **Supersedes / Extends**: Extends ADR-0001, ADR-0003, and ADR-0005; supersedes the OpenAI `/chat/completions` client in `adapters/reasoning.py` and aligns REST JSON formatting from `API_RESPONSE_ARCHITECTURE.md` to match the frozen `frontend/` consumer.

## Context
Post-P4 audit ([METHODOLOGY_AUDIT.md](../METHODOLOGY_AUDIT.md)) identified five structural gaps:
1. `adapters/reasoning.py` implemented single-shot OpenAI-compatible HTTP calls instead of native `google-genai` function calling, and `POST /api/v1/agent/runs` hardcoded a static JSON proposal.
2. No technical RAG knowledge base (`search_knowledge`) existed for mesh failure modes, Envoy flags, topology, or recovery guidance.
3. Seeded database records (`INC-001`, `INC-DEMO-0001..0900`) stored pre-solved `attributed_cause` / `scenario_id` fields directly on `incidents` with no `simulation_runs` / simulated clock isolation, risking answer leakage and future-telemetry leakage.
4. `app.state` stored `autonomy` and `kill_switch_engaged` in process memory rather than PostgreSQL, and `/incidents/{id}/verification` + `/actions` trusted client booleans (`recovered`, `approved`).
5. `backend/adapters/api.py` returned `{success, data, meta, error}` envelopes without `CORSMiddleware` and lacked `/topology`, `/approvals`, `/agent/runs` (GET), `/scenarios`, and `/history/all` formats expected by `frontend/src/types/api.ts`.

## Decision
1. **Native Gemini SDK (`google-genai`) & Typed Tool Dispatcher**: Replace OpenAI `/chat/completions` in `adapters/reasoning.py` with `google-genai` native `FunctionDeclaration`s using `GEMINI_API_KEY` and `GEMINI_MODEL`, manual tool dispatch (`automatic_function_calling` disabled), and multi-turn conversation state preserving native `call_id`s until schema-valid proposal or budget stop. Retain explicit `rules` and `fault` adapters.
2. **Versioned Hybrid RAG (`backend/knowledge/`, `adapters/rag.py`)**: Index clean general SRE reference documents (no solved scenarios or ground truth) using hybrid dense + lexical retrieval compatible with Python 3.14, persisted deterministically under `backend/` or PostgreSQL, and expose `search_knowledge(query, top_k)` as a bounded, untrusted-data tool with source provenance.
3. **Simulation Isolation & Zero Answer Leakage (`simulation_runs`)**: Keep existing seeded DB incidents immutable; run investigations in isolated `simulation_runs` with server-bound `(run_id, sim_clock_utc, phase)`. Strip `attributed_cause`, `scenario_id`, `ruled_out`, and post-action observations from runtime agent tools, RAG, and pre-attribution projections.
4. **DB-Backed Control State & Server-Side Verification**: Move `autonomy` and `kill_switch_engaged` into PostgreSQL `platform_settings`; persist `agent_runs`, `agent_steps`, and `saga_steps`; remove `body.approved` and `body.recovered` client shortcuts in favor of persisted approval digest verification and independent post-action telemetry evaluation.
5. **Frontend-Compatible API Surface (Backend-Only Fix)**: Add `CORSMiddleware`, implement missing routes consumed by `frontend/src/features/console/queries.ts`, and align JSON list/detail/error payloads to `frontend/src/types/api.ts` without touching `frontend/`.

## Consequences
- **Positive**: End-to-end live frontend compatibility without touching `frontend/`; zero answer or future-telemetry leakage; genuine Gemini tool-calling investigation backed by grounded RAG provenance and deterministic safety controls.
- **Trade-off**: Reconciling `api.py` with `frontend/src/types/api.ts` requires updating backend API contract tests (`tests/test_api.py`), `docs/API_RESPONSE_ARCHITECTURE.md`, and the Postman collection.
