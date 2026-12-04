# CHA-BAGAN OPS AI — Backend

> Agentic SRE & Service-Mesh Incident Commander (AI Builders Hackathon 2026 Grand Finale). Implements requirements **R1–R17** and Scenarios **A–R** using a strict hexagonal architecture (`src/cha_bagan/{domain,ports,adapters}`). All timestamps are stored in UTC; safety, guardrails, and authorization live deterministically in Python code outside the LLM.

> [!NOTE]
> **Implementation Status (`P0–P4 Complete` → `P5 Audit & Upgrade Planned`)**:
> Core domain logic (`16` modules), hosted PostgreSQL + Alembic, fixture coverage (`A–R` in unit/in-process suites, `50 passed`), and `OutboxWorker`/HAProxy configs are implemented. Read [METHODOLOGY_AUDIT.md](docs/METHODOLOGY_AUDIT.md) for the exact gap analysis before starting **P5** (adding `google-genai` native function calling, Hybrid RAG, `simulation_runs` isolation with zero answer leakage, PostgreSQL-backed control state, live telemetry adapters, and aligning `/api/v1` with `frontend/src/types/api.ts`).

---

## 1. Architecture & Repository Layout

```text
backend/
  pyproject.toml                  # Dependencies, ruff & pytest config
  alembic.ini & alembic/versions/ # 0001_initial_schema.py, 0002_worker_heartbeats.py (+ P5 0003 planned)
  config/slo.yaml                 # SLO objective (0.999), exclusions, 4-tier burn ladder, guardrails
  knowledge/                      # (P5) Curated non-leaky SRE docs for Hybrid RAG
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
      api.py & api_schemas.py     # FastAPI `/api/v1/*` with unified `{success, data, meta, error}` envelope & CORSMiddleware
      db.py                       # Hosted PostgreSQL SQLAlchemy store (`DATABASE_URL` in `.env`)
      seed.py                     # Scenario A (`INC-001`) + 900 demo incidents seeder (P5 adds raw run telemetry)
      fixture_loader.py           # Loader for `docs/problem-statement/fixtures/`
      in_memory.py                # Deterministic in-memory store for isolated unit/scenario tests
      startup_checks.py           # Pre-start dependency verification (PostgreSQL & configured URLs)
      telemetry_meta.py           # OpenTelemetry SDK `trace_stage` spans & counters
      worker.py                   # Separate outbox processor (`OutboxWorker`) with DB heartbeats
      reasoning.py                # DeterministicRules, FaultReplay, and LLM adapter (P5 upgrades to google-genai)
  infra/
    haproxy.cfg & compose.yaml    # HAProxy (:8080) -> api-1 (:8001) + api-2 (:8002) + worker
  tests/                          # 16 test files covering architecture, R1-R17, Scenarios A-R, API
  docs/
    METHODOLOGY_AUDIT.md          # Complete codebase vs Gemini/RAG/Frontend specification audit
    adr/                          # 6 Architecture Decision Records (`0001`–`0006`)
    c4/c4-diagrams.md             # C4 Level 1 (Context) & Level 2 (Container) Mermaid diagrams
    evidence.md                   # Requirement (R1-R17) & Scenario (A-R) traceability matrix
    API_RESPONSE_ARCHITECTURE.md  # API contract documentation & P5 frontend-compatibility note
    postman/cha-bagan-ops-ai.postman_collection.json
```

---

## 2. Environment Variables (Placeholders Only — Never Commit Secrets)

Configure inside `backend/.env`:

```dotenv
# Required: Hosted PostgreSQL connection string
DATABASE_URL=

# P5 Target: Gemini native function calling + adapter modes
GEMINI_API_KEY=
GEMINI_MODEL=
REASONING_ADAPTER=llm          # llm | rules | fault
TELEMETRY_ADAPTER=fixture      # fixture | live
DEFAULT_AUTONOMY=L1            # L0 | L1 | L2 | L3
KILL_SWITCH=false
ALLOWED_ORIGINS=http://localhost:3000
```

*(Note: legacy P3 code in `adapters/reasoning.py` currently reads `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`, which P5 replaces with `google-genai` using `GEMINI_API_KEY` and `GEMINI_MODEL`.)*

---

## 3. Quickstart (Current Verified Commands)

Run commands from `backend/`:

```powershell
# 1. Create & activate virtual environment (Python 3.12+; verified on 3.14.6)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# 2. Apply / verify database migrations & seed demo data
alembic upgrade head
python -m cha_bagan.adapters.seed

# 3. Run linter and full test suite
ruff check src tests
pytest tests -v

# 4. Start API server & background worker (separate terminals)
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

## 4. Architecture Decisions, Audit, Diagrams & Evidence

- **Audit**: [Backend Methodology Audit (`METHODOLOGY_AUDIT.md`)](docs/METHODOLOGY_AUDIT.md)
- **ADRs (`docs/adr/`)**:
  1. [ADR-0001: Hexagonal Architecture Boundary](docs/adr/0001-hexagonal-architecture-boundary.md)
  2. [ADR-0002: Telemetry Normalization & Paired-Window SLO Semantics](docs/adr/0002-telemetry-and-slo-semantics.md)
  3. [ADR-0003: Hosted PostgreSQL Persistence, Outbox & Idempotency](docs/adr/0003-event-persistence-and-idempotency.md)
  4. [ADR-0004: GitOps Conflict Avoidance & Verification Saga](docs/adr/0004-gitops-conflict-avoidance-and-saga.md)
  5. [ADR-0005: Bounded Agent & Deterministic Guardrails Outside the Model](docs/adr/0005-guardrails-outside-model.md)
  6. [ADR-0006: Native Gemini Function Calling, Hybrid RAG, Simulation Isolation & Frontend Contract Alignment](docs/adr/0006-gemini-native-tools-hybrid-rag-and-simulation-isolation.md)
- **Diagrams**: [C4 Context & Container Diagrams](docs/c4/c4-diagrams.md)
- **Verification Matrix**: [Requirement & Scenario Evidence (`R1–R17`, `A–R`)](docs/evidence.md)
