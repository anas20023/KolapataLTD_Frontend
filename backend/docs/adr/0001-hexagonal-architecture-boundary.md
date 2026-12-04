# ADR-0001: Hexagonal Architecture Boundary

- **Status**: Accepted
- **Date**: 2026-12-04
- **Scope**: `backend/src/cha_bagan/`

## Context
CHA-BAGAN OPS AI mixes deterministic SRE domain rules (SLI math, failure-mode attribution, safety chain, lifecycle transitions, guardrails) with replaceable external systems (PostgreSQL, FastAPI, OpenTelemetry, LLM HTTP endpoints, fixtures). Tight coupling to FastAPI, SQLAlchemy, or LLM SDKs makes deterministic verification slow and risks leaking non-deterministic framework state into policy decisions.

## Decision
Partition the backend into three layers under `backend/src/cha_bagan/`:
- `domain/` (`16` modules): Pure Python domain types and decision functions (`models.py`, `sli.py`, `attribution.py`, `blast_radius.py`, `safety.py`, `lifecycle.py`, `telemetry_ingest.py`, `slo_72h.py`, `correlate.py`, `change_attribution.py`, `git_saga.py`, `verification.py`, `observability.py`, `learning.py`, `guardrails.py`, `agent_loop.py`). Zero imports from FastAPI, SQLAlchemy, HTTPX, OTel SDK, or third-party AI SDKs.
- `ports/` (`driven.py`, `driving.py`): Protocol/ABC boundaries (`MetricsQuery`, `LogQuery`, `TraceQuery`, `ChangeEvent`, `Remediation`, `Reasoning`, `Notification`, `AuditStore`, `Clock`, `IncidentCommand`).
- `adapters/` (`10` modules): Concrete FastAPI, PostgreSQL/SQLAlchemy, fixture, in-memory, seed, startup check, worker, OTel meta-telemetry, and reasoning (`DeterministicRulesReasoningAdapter`, `FaultReplayReasoningAdapter`, `LlmReasoningAdapter`) implementations.

Enforce the boundary automatically via `tests/test_architecture.py` (`test_domain_has_no_forbidden_imports`).

## Consequences
- **Positive**: All R1–R16 core rules run sub-second in unit/scenario tests without DB or HTTP setup; adapters swap without altering domain math or guards.
- **Trade-off**: Requires explicit DTO translation at `adapters/api_schemas.py` and `adapters/db.py` boundaries.
