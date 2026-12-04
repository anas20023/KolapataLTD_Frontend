# ADR-0003: Hosted PostgreSQL Persistence, Outbox & Idempotency

- **Status**: Accepted
- **Date**: 2026-12-04
- **Scope**: `adapters/db.py`, `adapters/worker.py`, `alembic/versions/`, `domain/lifecycle.py`

## Context
Two API instances behind HAProxy (`infra/haproxy.cfg`) plus a separate outbox worker must share incident state, prevent duplicate remediation side effects on retries or failovers, preserve audit history while allowing DB projections to survive crashes, and share the hosted PostgreSQL instance cleanly with frontend Better Auth tables.

## Decision
1. **Shared Hosted PostgreSQL (`db.py`)**: Persist backend state across 7 backend tables (`alembic/versions/0001_initial_schema.py` + `0002_worker_heartbeats.py`), leaving Better Auth's `user`, `session`, `account`, and `verification` tables untouched. Remove local SQLite fallback from server startup and gate readiness on live `db.ping()` + pre-start external checks (`startup_checks.py`).
2. **Append-Only Audit & Scoped Idempotency (`lifecycle.py`, `db.py`)**: Never overwrite incident history events (`GET /api/v1/history/{entity_id}`). Require scoped idempotency keys + canonical action digests on action execution: identical `(key, digest)` replays return the original outcome and log `action_replayed`; mismatched payloads return conflict (`IDEMPOTENCY_CONFLICT`).
3. **Transactional Outbox & Worker Leases (`worker.py`, `api.py`)**: Write outbox events in persistence storage (`outbox_events`), stream them via `GET /api/v1/events` supporting `Last-Event-ID`, and claim queued work in `OutboxWorker` with DB lease/heartbeat tracking (`worker_heartbeats`) rather than in-process memory locks (`tests/test_lifecycle.py`, `tests/test_r13_r17.py`).

## Consequences
- **Positive**: Survives API or worker restarts without losing queued work or executing duplicate actions; exposes `worker_heartbeat_age_s` for R13 dead-man alerting.
- **Trade-off**: Relies on network reachability to hosted PostgreSQL unless swapped via `DATABASE_URL` in test/CI environments.
