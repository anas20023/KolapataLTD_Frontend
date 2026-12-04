# Project context — CHA-BAGAN OPS AI

Source of truth: official 45-page Grand Finale challenge statement (Part II §§17–21 supersedes Part I). R1–R17 and scenarios A–R mandatory. 24-hour build; local deployment accepted. Confirm competition rulebook permits AI assistance before use.

Fictional Kolapata Pay has 22 services; focus on eight: gateway-edge → payments-api → ledger-service, kyc-service, fx-rates-service. Off-edge: fx-rates-cache, settlement-service, notification-service. Do not infer additional dependencies. Primary symptom: payments-api 503s despite healthy pods; corrected pool scenario includes maxConnections 200→20 and lower http1MaxPendingRequests. UO and upstream_rq_pending_overflow distinguish fast rejection; connection overflow alone queues. Distinguish commit/merge/sync times. Real users can still experience excluded canary or shed failures; report separately.

Pipeline: Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn. AI reasons over evidence, deterministic domain enforces rules, humans control authorization. No production writes. Use UTC internally and Asia/Dhaka for display.

Corrected arithmetic: B 4,242 failed canary + 18 stable failures / 30,000 total; stable failures 18/25,758 ≈0.07%, burn 0.7×. D 3,600 failed attempts /32,400 attempts ≈11.1%; attempts per failed request 3; load amplification ≈1.08×. A 5-minute sample alone cannot establish 1h burn; clean previous 55m implies 11.8×. Never invent history. See backend README for full requirement and scenario matrix.

Stack: Next.js App Router + TypeScript + Tailwind/shadcn; TanStack Query/Table, Zustand UI, React Flow, Recharts, Zod/forms. Python 3.12 + FastAPI/Pydantic, PostgreSQL/SQLAlchemy/Alembic, separate worker, custom bounded LLM adapter, OTel Collector/Prometheus/Loki/Tempo, local Git, HAProxy, Docker Compose. Choices are implementation recommendations, not required brands.

Repository convention: `frontend/`, `backend/`, `infra/`, `shared/`, `docs/`, `backend/fixtures/`. Do not create competing root compose or fixture paths. Original official fixture bundle not supplied here; obtain it or label permitted synthetic replacements. Runtime source files are not included in this documentation pack.
