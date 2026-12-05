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
   - `domain/` (`16` framework-free Python modules): SLO paired-window math & exclusions, failure-mode attribution, blast-radius analysis, 8-gate safety chain, state-machine lifecycle, idempotent saga, OTLP ingestion, 5-layer agent guardrails, and post-action verification.
   - `ports/`: Protocol interfaces decoupling domain logic from persistence, LLMs, and telemetry.
   - `adapters/`: FastAPI (`/api/v1/*`), SQLAlchemy + hosted PostgreSQL (`db.prisma.io`), Alembic migrations (`0001`–`0005`), native `google-genai` tool dispatcher, Hybrid BM25 + vector RAG (`knowledge/01..04.md`), and OquMail STARTTLS SMTP alert service.
2. **Two Independent Autonomous Subsystems (`autonomous.py` & `simulation.py`)**:
   - **Subsystem 1 — Simulator (`SimulationWorker`)**: Generates healthy baselines and creative mesh telemetry across all 8 services (`gateway-edge`, `payments-api`, `ledger-service`, `kyc-service`, `fx-rates-service`, `fx-rates-cache`, `settlement-service`, `notification-service`) at configurable intervals (`1, 2, 5, 10 mins`), including **non-problem healthy checks** as well as `SEV-2` degradations and `SEV-1` outages.
   - **Subsystem 2 — Monitor & Incident Commander (`MonitoringWorker` + `IncidentCommander`)**: Evaluates raw telemetry **blind to simulator labels**, filters out healthy/non-problem streams, creates deduplicated incidents, dispatches bounded Gemini + Hybrid RAG investigations, enforces `L0–L3` + safety gates, executes GitOps revert PR sagas when authorized, and independently verifies recovery from post-action telemetry.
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
    Orch --> Sim["SimulationWorker (Creative Mesh + Scenarios)"]
    Orch --> Mon["MonitoringWorker (Blind Telemetry Eval)"]
    Orch --> Cmd["IncidentCommander (Gemini + Guardrails)"]
    Cmd --> RAG["Hybrid RAG (BM25 + Vector)"]
    Cmd --> Tools["Typed ToolDispatcher (14 Tools)"]
    Orch --> Outbox["OutboxWorker"]
    Outbox -->|"SEV-1 / Approval / Unusual"| SMTP["OquMail SMTP Relay (:2587 STARTTLS)"]
```

### Autonomous Incident & Safety Pipeline

```mermaid
flowchart TD
    Start["Timer (1 / 2 / 5 / 10 min) or Manual Trigger"] --> Gen["Creative Mesh Generator / Scenario Blueprint"]
    Gen --> Eval{"MonitoringWorker: SLO / Flag Anomaly?"}
    Eval -->|"Within SLO (Non-Problem)"| Clean["Mark Sim COMPLETED (No Incident)"]
    Eval -->|"Anomaly Found"| Inc["Create Incident (DETECTED) + Enqueue Outbox"]
    Inc --> Inv["Gemini Native Tool Loop + Hybrid RAG (Max 12 Steps / 30 Tools)"]
    Inv --> Guard{"5-Layer Guardrails + 8-Gate Safety Chain"}
    Guard -->|"L0 / Self-Heal / Faulty Output"| Esc["ESCALATED + Unusual/Escalation Email"]
    Guard -->|"L1/L2 or <30m Human Recency"| Hold["AWAITING_APPROVAL + Approval Email"]
    Hold -->|"Operator Approves"| Exec["Idempotent Git PR Saga + Post-Action Sim"]
    Guard -->|"L3 + Safe Reversible"| Exec
    Exec --> Ver{"Independent Recovery Verification (5m Hold)"}
    Ver -->|"Cause Removed & SLI Recovered"| Done["Verified Recovered"]
    Ver -->|"Persistent / Retry Storm"| Esc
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
- **Automated Test & Build Results**:
  - **Backend Lint**: `ruff check src tests` → `All checks passed!` (`exit 0`)
  - **Backend Tests**: `pytest -q` (with `DATABASE_URL=sqlite:///:memory:`) → **`63 passed`** (`exit 0`, covering architecture boundaries, R1–R17, Scenarios A–R, run isolation, creative mesh generation, selective SMTP alerts, and plan versioning)
  - **Frontend Checks**: `npx next typegen`, `npx tsc --noEmit`, `npm run lint` (`0` errors, `0` warnings), and `npm run build` (`20/20` routes) → `exit 0`

---

## 5. Quick Links

- **Backend Setup & Run Guide**: [backend/README.md](./backend/README.md)
- **Frontend Setup & Run Guide**: [frontend/README.md](./frontend/README.md)
- **Domain & Contract Specs**: [CONTEXT.md](./CONTEXT.md), [shared/API_CONTRACT.md](./shared/API_CONTRACT.md), [shared/ACCEPTANCE.md](./shared/ACCEPTANCE.md)
