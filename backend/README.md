# CHA-BAGAN OPS AI — Backend Setup & Run Guide

FastAPI + SQLAlchemy + Alembic backend implementing autonomous fault simulation, continuous telemetry monitoring, native Gemini tool calling with Hybrid RAG, deterministic safety guardrails, GitOps PR remediation sagas, and selective OquMail SMTP alerting.

---

## 1. Directory Structure

```text
backend/
  requirements.txt                # Runtime & dev dependencies
  pyproject.toml                  # Package metadata, ruff & pytest settings
  alembic.ini & alembic/versions/ # Migrations 0001_initial_schema -> 0005_autonomous_config
  config/
    agent.yaml                    # Bounded agent budgets & tool policies
    slo.yaml                      # Service list, 0.999 objective & 4-tier burn thresholds
  knowledge/01..04.md             # Non-leaky SRE runbooks for Hybrid RAG
  target_repo/                    # Git-backed Kolapata Pay manifests, runtime evaluator & invariant tests
  src/cha_bagan/
    domain/                       # 17 framework-free domain modules (including code_patch.py)
    ports/                        # Driven/driving interfaces
    adapters/
      api.py & api_schemas.py     # FastAPI /api/v1/* + /health/* + /metrics + /repos/scan
      autonomous.py               # SimulationWorker, MonitoringWorker, IncidentCommander, Orchestrator
      simulation.py               # Official fixtures (A-R), creative mesh & custom repo scan runner
      repo_sandbox.py             # Isolated per-run Git clones, 3-stage validator & Python/TS/YAML scanner
      reasoning.py                # GeminiReasoningAdapter (google-genai) + DeterministicRules fallback
      tool_dispatcher.py          # 20 server-bound typed tools (incl. repo inspection & propose_code_patch)
      rag.py                      # Hybrid BM25 + hashed vector knowledge index
      email_service.py            # Custom-font HTML SMTP alert service
      db.py                       # PostgreSQL / SQLAlchemy audit store
      worker.py                   # Standalone OutboxWorker & loop runner
```

---

## 2. Prerequisites

- **Python** `3.12+` (verified on `3.13.14`) and **Git**
- **Node.js & npm** (optional; required when scanning TypeScript/JavaScript repositories via `/api/v1/repos/scan`)
- **PostgreSQL** database URL (e.g., Prisma Postgres or local PostgreSQL)
- **Gemini API key** (`GEMINI_API_KEY`) for LLM reasoning (automatically falls back to `DeterministicRulesReasoningAdapter` if absent or rate-limited)
- **OquMail / SMTP credentials** (optional, required for sending incident emails)

---

## 3. Environment Configuration (`backend/.env`)

Create `backend/.env` from `backend/.env.example`:

```dotenv
# Required: PostgreSQL connection string
DATABASE_URL="postgresql://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require"

# Gemini AI Reasoning
GEMINI_API_KEY="your-gemini-api-key"
GEMINI_MODEL="gemini-3.5-flash-lite"
REASONING_ADAPTER=llm
TELEMETRY_ADAPTER=fixture
DEFAULT_AUTONOMY=L3
KILL_SWITCH=false
ALLOWED_ORIGINS=http://localhost:3000,http://127.0.0.1:3000

# Autonomous Loop & Code-Aware Sandbox
AUTONOMOUS_ENABLED=true
AUTONOMOUS_POLL_SECONDS=5
SIMULATOR_MODE=sequential
SIMULATOR_INTERVAL_SECONDS=60
AUTO_SEED_ON_STARTUP=false
CHA_BAGAN_SANDBOX_DIR=
TARGET_REPO_PATH=https://github.com/alifjobaer12/Doctor_Tracker

# SMTP Email Alerts (OquMail API-key relay uses port 2587 + username "apikey")
SMTP_HOST=mail.oqumail.com
SMTP_PORT=2587
SMTP_USERNAME=apikey
SMTP_PASSWORD="your-oqumail-api-key"
SMTP_FROM=your-sender@domain.com
SMTP_USE_TLS=true
SMTP_USE_SSL=false
ALERT_EMAIL_TO=oncall@domain.com
```

> Emails are sent **only** for critical (`SEV-1`) incidents, plans requiring user approval (`approval.requested`), and unusual activities/escalations (`unusual.activity`, `incident.escalated`).

---

## 4. Installation & Database Migration

### Windows (PowerShell)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e . --no-deps
alembic upgrade head
```

### Linux / macOS / Git Bash
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e . --no-deps
alembic upgrade head
```

*(Note: Manual fixture seeding is disabled by default (`AUTO_SEED_ON_STARTUP=false`); the autonomous simulator creates incidents directly from scenarios.)*

---

## 5. Running the Backend Server

### Windows (PowerShell)
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe cha_bagan.adapters.api:app --host 0.0.0.0 --port 8000 --reload
```

### Linux / macOS / Git Bash
```bash
cd backend
.venv/bin/uvicorn cha_bagan.adapters.api:app --host 0.0.0.0 --port 8000 --reload
```

- **API Docs (Swagger UI)**: `http://localhost:8000/docs`
- **Health Check**: `GET http://localhost:8000/health/ready`
- **Autonomous Status / Trigger**: `GET /api/v1/autonomous/status`, `POST /api/v1/autonomous/tick`
- **Custom Repository Scan (`L0`–`L3`)**: `POST /api/v1/repos/scan` (clones `TARGET_REPO_PATH` or request `repo_path_or_url` into an isolated `.sim_repos/` sandbox, scans YAML/JSON configs, Python `ruff`/`pytest`, and Node/TS `tsc`/`eslint`/workspace tests, validates candidate patches in 3 stages, auto-merges validated config patches at `L3`, and holds `.py`/`.ts`/`.js` source fixes for human approval)
- **SMTP Test**: `POST /api/v1/controls/smtp/test`

Optional standalone background worker process (if running decoupled from API lifespan):
```powershell
.\.venv\Scripts\python.exe -m cha_bagan.adapters.worker
```

---

## 6. Running Linter & Tests

Use an in-memory SQLite URL so tests do not mutate your hosted PostgreSQL data:

```powershell
cd backend
$env:DATABASE_URL="sqlite:///:memory:"
.\.venv\Scripts\ruff.exe check src tests target_repo
.\.venv\Scripts\pytest.exe -v
```
