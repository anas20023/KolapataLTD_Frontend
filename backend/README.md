# CHA-BAGAN OPS AI — Backend

> Agentic SRE & Service-Mesh Incident Commander (AI Builders Hackathon 2026 Grand Finale). Implements requirements **R1–R17** and Scenarios **A–R** using a strict hexagonal architecture (`src/cha_bagan/{domain,ports,adapters}`). All timestamps are stored in UTC; safety, guardrails, and state transitions run deterministically outside LLM reasoning.

---

## 1. Architecture & Repository Layout

```text
backend/
  pyproject.toml                  # Dependencies, ruff & pytest config
  alembic.ini & alembic/versions/ # 0001_initial_schema.py, 0002_worker_heartbeats.py
  config/slo.yaml                 # SLO objective (0.999), exclusions, 4-tier burn ladder, guardrails
  src/cha_bagan/
    domain/                       # 16 framework-free Python modules (enforced by test_architecture.py)
      models.py                   # Core DTOs & enums (IncidentStatus, Severity, AutonomyLevel, etc.)
      sli.py                      # R1: Request/series SLI, 3 exclusions, counterfactuals, paired windows
      attribution.py              # R2: UO/UC/UT/UH/RL failure-mode classification & evidence attribution
      blast_radius.py             # R3: Reverse dependency blast radius, retry amplification, severity
      safety.py                   # R4: Ordered recovery ladder & 8-guard safety chain
      lifecycle.py                # R5-R6: State machine, scoped idempotency, verification-gated closure
      telemetry_ingest.py         # R7: OTLP semconv normalization, dedup, collector-gap detection
      slo_72h.py                  # R8: 72h counter resets/gaps, Occurrences vs Timeslices, OpenSLO export
      correlate.py                # R9: QueryBudget correlation across metrics/logs/traces
      change_attribution.py       # R10: 4-source causal attribution (Git, GitOps, K8s audit, feature flags)
      git_saga.py                 # R11: Field-level CAS revert PR planning, ArgoCD/Flux checks, Saga
      verification.py             # R12: Cause-removed vs symptom-resolved & metastable retry-storm handling
      observability.py            # R13: Dead-man switch & 3 platform alerts
      learning.py                 # R14: Operator correction reuse, calibration metrics, PIR generation
      guardrails.py               # R15-R16: Input, tool, output, policy & repetition/budget guardrails
      agent_loop.py               # R15-R16: Bounded agent loop, trajectory log, L0-L3 & kill switch
    ports/
      driven.py & driving.py      # Protocol/ABC interfaces (AuditStore, Reasoning, IncidentCommand, etc.)
    adapters/
      api.py & api_schemas.py     # FastAPI `/api/v1/*`, `{success, data, meta, error}` envelope, SSE
      db.py                       # Hosted PostgreSQL SQLAlchemy store (`DATABASE_URL` in `.env`)
      seed.py                     # Scenario A (`INC-001`) + 900 demo incidents seeder
      fixture_loader.py           # Loader for `docs/problem-statement/fixtures/`
      in_memory.py                # Deterministic in-memory store for isolated unit/scenario tests
      startup_checks.py           # Pre-start dependency verification (PostgreSQL & configured URLs)
      telemetry_meta.py           # OpenTelemetry SDK `trace_stage` spans & counters
      worker.py                   # Separate outbox processor (`OutboxWorker`) with DB heartbeats
      reasoning.py                # `DeterministicRules`, `FaultReplay`, and `Llm` adapters
  infra/
    haproxy.cfg & compose.yaml    # HAProxy (:8080) -> api-1 (:8001) + api-2 (:8002) + worker
  tests/                          # 16 test files covering architecture, R1-R17, Scenarios A-R, API
  docs/
    adr/                          # 5 Architecture Decision Records
    c4/c4-diagrams.md             # C4 Level 1 (Context) & Level 2 (Container) Mermaid diagrams
    evidence.md                   # Requirement (R1-R17) & Scenario (A-R) traceability matrix
    API_RESPONSE_ARCHITECTURE.md  # Unified response envelope & 26-code ErrorCode contract
    postman/cha-bagan-ops-ai.postman_collection.json
```

---

## 2. Quickstart (Local Development)

Run commands from `backend/`:

```powershell
# 1. Create & activate virtual environment (Python 3.12+)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 2. Configure environment in backend/.env (never commit secrets)
# Required: DATABASE_URL=postgresql+psycopg://...
# Optional external reasoning: LLM_BASE_URL, LLM_MODEL, LLM_API_KEY

# 3. Apply / verify database migrations & seed demo data
alembic upgrade head
python -m cha_bagan.adapters.seed

# 4. Run linter and full test suite
ruff check src tests
pytest tests -v

# 5. Start API server & background worker (separate terminals)
uvicorn cha_bagan.adapters.api:app --host 0.0.0.0 --port 8000
python -m cha_bagan.adapters.worker
```

### Multi-Replica Local Stack (Docker Compose + HAProxy)
From `backend/`:
```bash
docker compose -f infra/compose.yaml up -d --build
# Exposes HAProxy round-robin gateway on http://localhost:8080 (checks GET /health/ready)
```

---

## 3. HTTP API & Controls Overview

All `/api/v1/*` endpoints return the unified envelope `{ "success": bool, "data": ..., "meta": ..., "error": ... }` (see [API_RESPONSE_ARCHITECTURE.md](docs/API_RESPONSE_ARCHITECTURE.md)). Interactive docs are served at `/docs` (Swagger UI), `/redoc`, and `/openapi.json`, with a ready collection in [cha-bagan-ops-ai.postman_collection.json](docs/postman/cha-bagan-ops-ai.postman_collection.json).

- **Health & Metrics**: `GET /health/live`, `GET /health/ready`, `GET /metrics`
- **Config & Telemetry**: `GET /api/v1/services`, `GET /api/v1/slo`, `GET /api/v1/observations`, `GET /api/v1/revisions`
- **Incident Lifecycle**: `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, `PATCH /api/v1/incidents/{id}`, `POST /api/v1/incidents/{id}/{attribution,plans,approvals,actions,verification,closure}`, `GET /api/v1/history/{entity_id}`
- **Platform, Streaming & Agent Controls**: `GET /api/v1/platform/status`, `GET /api/v1/alerts`, `GET /api/v1/events` (SSE with `Last-Event-ID`), `POST /api/v1/controls/kill-switch`, `POST /api/v1/controls/autonomy`, `POST /api/v1/agent/runs`

---

## 4. Architecture Decisions, C4 Diagrams & Verification Evidence

- **ADRs (`docs/adr/`)**:
  1. [ADR-0001: Hexagonal Architecture Boundary](docs/adr/0001-hexagonal-architecture-boundary.md)
  2. [ADR-0002: Telemetry Normalization & Paired-Window SLO Semantics](docs/adr/0002-telemetry-and-slo-semantics.md)
  3. [ADR-0003: Hosted PostgreSQL Persistence, Outbox & Idempotency](docs/adr/0003-event-persistence-and-idempotency.md)
  4. [ADR-0004: GitOps Conflict Avoidance & Verification Saga](docs/adr/0004-gitops-conflict-avoidance-and-saga.md)
  5. [ADR-0005: Bounded Agent & Deterministic Guardrails Outside the Model](docs/adr/0005-guardrails-outside-model.md)
- **Diagrams**: [C4 Context & Container Diagrams](docs/c4/c4-diagrams.md)
- **Verification Matrix**: [Requirement & Scenario Evidence (`R1–R17`, `A–R`)](docs/evidence.md)
