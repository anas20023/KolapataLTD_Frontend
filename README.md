# CHA-BAGAN OPS AI — Autonomous Incident Commander

> **Autonomous SRE & Service-Mesh Incident Management System** for **Kolapata Pay**, combining continuous multi-service fault & baseline simulation, independent telemetry anomaly detection, bounded native Gemini tool calling with Hybrid RAG, deterministic safety guardrails, human-in-the-loop authorization, and selective SMTP alerting.

---

## 1. Problem Understanding

Modern payment service meshes fail in subtle ways where **symptoms at the edge do not equal root causes**:
- A downstream connection pool limit (`UO`), retry amplification (`URX`), local rate-limit shedding (`429 RL`), or canary release regression can manifest as `503`s at `gateway-edge` or `payments-api`.
- Untrusted telemetry logs, traces, and commit messages can contain **prompt-injection overrides** or incomplete observations, while LLM outputs can hallucinate evidence IDs or propose unsafe actions.
- Autonomous remediation must **never bypass deterministic safety rules**: recent human/emergency changes (`<30m`), GitOps `self_heal` ownership, non-idempotent steps, and `L0–L3` autonomy policies require deterministic enforcement outside the AI model.

---

## 2. Implementation Methodology

### Architectural Principles
1. **Strict Hexagonal Boundary (`backend/src/cha_bagan/`)**:
   - `domain/` (`17` framework-free Python modules): SLO paired-window math & exclusions, failure-mode attribution, blast-radius analysis, 8-gate safety chain, state-machine lifecycle, idempotent saga, OTLP ingestion, 5-layer agent guardrails, post-action verification, and `code_patch.py` repository scope/AST/schema validation.
   - `ports/`: Protocol interfaces decoupling domain logic from persistence, LLMs, and telemetry.
   - `adapters/`: FastAPI (`/api/v1/*`, `/repos/scan`), SQLAlchemy + hosted PostgreSQL (`db.prisma.io`), Alembic migrations (`0001`–`0005`), isolated per-run Git sandbox (`repo_sandbox.py`), native `google-genai` tool dispatcher (`20` typed tools including `list_repo_files`, `read_repo_file`, `search_repository`, `get_commit_diff`, `get_file_revision`, `propose_code_patch`), Hybrid BM25 + vector RAG (`knowledge/01..04.md`), and OquMail STARTTLS SMTP alert service.
2. **Two Independent Autonomous Subsystems (`autonomous.py` & `simulation.py`)**:
   - **Subsystem 1 — Simulator & Target Repos (`SimulationWorker` + `SandboxRepoManager`)**: Clones `backend/target_repo/` (or an external local/Git repo via `TARGET_REPO_PATH` / `/api/v1/repos/scan`) into isolated per-run workspaces (`backend/.sim_repos/<run_id>/deployed`), injects real Git fault commits or scans YAML/JSON configs + Python (`ruff`/`pytest`) + Node/TS (`tsc`/`eslint`/workspace tests), and emits telemetry directly from the deployed revision.
   - **Subsystem 2 — Monitor & Incident Commander (`MonitoringWorker` + `IncidentCommander`)**: Evaluates raw telemetry **blind to simulator labels**, filters out healthy/non-problem streams, creates deduplicated incidents, dispatches bounded Gemini + Hybrid RAG + repository inspection runs, validates candidate fixes across **3 independent stages** (structural/syntax, trusted tests/lint, behavioral/issue-reduction replay in isolated `candidates/` clones), enforces `L0–L3` + human approval on source files, merges approved/L3 config patches via local Git (`local_git_merge`), and independently verifies recovery from live post-action telemetry/re-scans.
3. **Selective SMTP Alerting (`email_service.py`)**:
   - Renders a custom-font HTML email template (`Plus Jakarta Sans` + `IBM Plex Mono`) with plain-text fallback.
   - Sends notifications **only** for: **(1) Critical (`SEV-1`) incidents**, **(2) Human approval requests (`approval.requested`)**, and **(3) Unusual activities / escalations (`unusual.activity`, `incident.escalated`)**.
4. **Live-API-Only Next.js Console (`frontend/`)**:
   - Next.js `16.4.6` App Router + React `19.3` + Tailwind CSS + React Flow topology + Better Auth (`PostgreSQL + Prisma 7`).
   - Zero static mock data: services default to `ready`/`healthy`, topology dynamically highlights actual affected mesh nodes and edges, and `/autonomous` provides `1/2/5/10 min` loop controls, creative/scenario injection, SMTP test, and inline approvals.

---

## 3. Architecture & Workflow Diagrams

### System Architecture

```mermaid
flowchart LR
    User["Operator Browser"] --> Next["Next.js Console (:3000) + Better Auth"]
    Next -->|"REST /api/v1 & SSE"| API["FastAPI Backend (:8000)"]
    API --> PG[("PostgreSQL (Alembic + Prisma)")]
    API --> Orch["AutonomousOrchestrator"]
    Orch --> Sim["SimulationWorker + RepoScanner"]
    Sim --> GitSandbox[".sim_repos/<run_id>/deployed + candidates"]
    Orch --> Mon["MonitoringWorker (Blind Telemetry Eval)"]
    Orch --> Cmd["IncidentCommander (Gemini + Guardrails)"]
    Cmd --> RAG["Hybrid RAG (BM25 + Vector)"]
    Cmd --> Tools["Typed ToolDispatcher (20 Tools + 3-Stage Validator)"]
    Tools --> GitSandbox
    Orch --> Outbox["OutboxWorker"]
    Outbox -->|"SEV-1 / Approval / Unusual"| SMTP["OquMail SMTP Relay (:2587 STARTTLS)"]
```

### Autonomous Code-Aware Incident & Safety Pipeline

```mermaid
flowchart TD
    Start["Timer, Scenario Run, or /api/v1/repos/scan"] --> Gen["Clone target_repo/ or External Repo into .sim_repos/<run_id>"]
    Gen --> Eval{"MonitoringWorker / Scanner: Anomaly or Code/Test Error?"}
    Eval -->|"Healthy (0 Findings / Within SLO)"| Clean["Mark Run COMPLETED (No Incident)"]
    Eval -->|"Fault Found"| Inc["Create Incident (DETECTED) + Enqueue Outbox"]
    Inc --> Inv["Gemini Native Tool Loop + Repo Inspection + propose_code_patch"]
    Inv --> Val["3-Stage Candidate Clone Validation (Schema/AST + Tests/Lint + Replay)"]
    Val --> Guard{"5-Layer Guardrails + L0-L3 + Source Gate"}
    Guard -->|"L0 / Self-Heal / Failed Validation / Injection"| Esc["ESCALATED + Escalation Email"]
    Guard -->|"L1/L2, <30m Human Commit, or Source Code (.py/.ts/.js)"| Hold["AWAITING_APPROVAL + Approval Email"]
    Hold -->|"Operator Approves"| Exec["Local Git fix/* Merge (local_git_merge) + Post-Action Re-Eval"]
    Guard -->|"L3 + Validated Safe Config Fix"| Exec
    Exec --> Ver{"Independent Code-Driven Recovery Verification"}
    Ver -->|"Cause Removed & Healthy"| Done["Verified Recovered"]
    Ver -->|"Fault Persists"| Esc
```

### Kolapata Pay Service Mesh Topology

```mermaid
flowchart LR
    GW["gateway-edge (Edge)"] -->|"HTTP/gRPC"| PAY["payments-api (Core)"]
    PAY -->|"gRPC"| LED["ledger-service (Core)"]
    PAY -->|"gRPC"| KYC["kyc-service (Core)"]
    PAY -->|"HTTP/2"| FX["fx-rates-service (Core)"]
    PAY -->|"async"| SET["settlement-service (Off-Edge)"]
    PAY -->|"async"| NOTIF["notification-service (Off-Edge)"]
    FX -->|"cache"| CACHE["fx-rates-cache (Off-Edge)"]
```

---

## 4. Key Outcomes & Verification Evidence

- **All 9 Autonomous Scenarios (`A, B, C, D, F, G, I, Q, R`) Verified End-to-End** with strict `run_id` isolation (zero Scenario A bleed), distinct severities (`SEV-2` for Canary `B` & Rate-Limit `C`; `SEV-1` for `A, D, F, G, I, Q, R`), and distinct telemetry-driven diagnoses.
- **Creative Multi-Service Simulation**: Dynamically rotates faults and healthy checks across `kyc-service`, `fx-rates-service`, `settlement-service`, `notification-service`, `fx-rates-cache`, `gateway-edge`, `payments-api`, and `ledger-service` — with services reporting **healthy/ready by default** when no active unrecovered incidents exist.
- **Git-Backed Code-Aware Remediation (`L0`–`L3`) & Custom Repo Scanning**: Isolated per-run Git repositories (`backend/.sim_repos/<run_id>/deployed`), 3-stage candidate validation (`structural` + `tests/lint` + `behavioral/finding reduction`), mandatory human-approval gating on `.py`/`.ts`/`.js` source edits, automatic `L3` config merges, and `POST /api/v1/repos/scan` supporting external Python, YAML/JSON, and Node.js/TypeScript workspaces (verified live against `https://github.com/alifjobaer12/Doctor_Tracker`).
- **Automated Test & Build Results**:
  - **Backend Lint**: `ruff check src tests target_repo` → `All checks passed!` (`exit 0`)
  - **Backend Tests**: `pytest -v` (with `DATABASE_URL=sqlite:///:memory:`) → **`71 passed`** (`exit 0`, covering architecture boundaries, R1–R17, Scenarios A–R, run isolation, creative mesh generation, selective SMTP alerts, code-aware `L0`–`L3` remediation, and custom Python/Node/TS repository scanning)
  - **Frontend Checks**: `npx next typegen`, `npx tsc --noEmit`, `npm run lint` (`0` errors, `0` warnings), and `npm run build` (`20/20` routes) → `exit 0`

---

## 5. Quick Links

- **Backend Setup & Run Guide**: [backend/README.md](./backend/README.md)
- **Frontend Setup & Run Guide**: [frontend/README.md](./frontend/README.md)
- **Domain & Contract Specs**: [CONTEXT.md](./CONTEXT.md), [shared/API_CONTRACT.md](./shared/API_CONTRACT.md), [shared/ACCEPTANCE.md](./shared/ACCEPTANCE.md)
