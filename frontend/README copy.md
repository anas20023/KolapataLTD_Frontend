# CHA-BAGAN OPS AI — Frontend implementation guide

> Audience: AI coding agent and frontend developers. Source: AI Builders Hackathon 2026 Grand Finale challenge, sections 1–21, especially Part II (pp. 41–45). This is a proposed implementation contract, not a claim that features are implemented. Follow the official rulebook for permitted assistance.

## 1. Mission and non-negotiables
Build an interactive incident command console for fictional Kolapata Pay. Support R1–R17, scenarios A–R. The operator must understand what is burning, why, what can safely change, and whether recovery occurred. Do not create a chatbot-first dashboard. Use backend-derived truth, never hard-code scenario outcomes. Keep all actions simulated or confined to local demo Git infrastructure. Use Part II corrected readings. Store/display timezone-aware timestamps; display Asia/Dhaka (UTC+6). English required; Bangla optional.

## 2. Stack and setup
Next.js App Router, TypeScript strict, Tailwind, shadcn/ui, Lucide, TanStack Query/Table, Zustand (UI only), React Flow, Recharts, React Hook Form, Zod, Vitest, Playwright. Use existing project versions and configured AI skills; do not replace working scaffolding. For a new project:

```bash
npx create-next-app@latest frontend --typescript --tailwind --eslint --app --src-dir
cd frontend
npx shadcn@latest init
npm install @tanstack/react-query @tanstack/react-table zustand @xyflow/react recharts lucide-react react-hook-form zod @hookform/resolvers
npm install -D vitest @testing-library/react @testing-library/jest-dom @playwright/test
npx shadcn@latest add button card badge table tabs dialog sheet select input textarea tooltip alert skeleton dropdown-menu separator scroll-area switch progress
```
Pin tested versions in lockfile. Set `NEXT_PUBLIC_API_BASE_URL=http://localhost:8080/api/v1` in `.env.local`. No model or DB secrets in client. Backend guide defines proposed endpoints. Generate TS types from FastAPI `/openapi.json` (e.g. openapi-typescript); align generated types before integration. Use same-origin reverse proxy if convenient; otherwise configure CORS explicitly.

## 3. Structure
```text
src/
  app/
    layout.tsx
    (console)/layout.tsx
    (console)/page.tsx
    (console)/incidents/page.tsx
    (console)/incidents/[id]/page.tsx
    (console)/services/page.tsx
    (console)/services/[id]/page.tsx
    (console)/topology/page.tsx
    (console)/evidence/page.tsx
    (console)/changes/page.tsx
    (console)/approvals/page.tsx
    (console)/agent/page.tsx
    (console)/audit/page.tsx
    (console)/scenarios/page.tsx
    (console)/platform/page.tsx
    (console)/settings/page.tsx
  components/ui/             # shadcn primitives
  components/shell/          # sidebar, command bar, status strip
  features/{slo,incidents,evidence,topology,approvals,agent,audit,scenarios,platform}/
  lib/{api,query-client,format,permissions,events}.ts
  types/api.generated.ts
  stores/ui.ts
  tests/
```
Keep route components small; place domain-specific presentation in features. Server components for shell/static content; client components for graphs, forms and interactive views. No backend policy reimplementation. Use CSS tokens and accessible primitives.

## 4. Visual design
Professional SRE incident console, compact rather than marketing style. Dark default with light toggle; neutral slate surfaces, thin borders, restrained red (critical), amber (review), green (verified), blue (information). Never rely on color alone. Desktop sidebar ~240px, top bar showing demo mode, operator, active autonomy level, kill switch, connection health and BST clock. Collapse sidebar into sheet on small screens. Use consistent tabular number styling, explicit units, meaningful empty/loading/error states. Tables may scroll horizontally on mobile; charts have text equivalents. All controls keyboard accessible, visible focus and accessible names. Do not decorate with stock images or huge gradients.

## 5. Screen implementation specifications

### Overview `/`
Show active incidents by severity, edge SLI vs objective, remaining 30-day budget, burn tier, pending approvals, platform health. Plot actual time series (not random curves). Table of eight modeled services with owner, request rate, user-visible/internal error rate, burn windows, readiness and excluded counts. Off-edge SLI is N/A, not 100%. Label fixture/live/degraded sources. Show unknown values distinctly. Three alerts: SLO page, worker stall/queue age, controller reversion; display condition, window, evidence and recovery status.

### Incidents `/incidents`
Filter severity/status/service and source. Sort latest, severity or budget impact. Show affected route, cause vs symptom, age, confidence category, owner and processing/review status separately. Link recurring incidents; preserve history. One correlated upstream incident can contain many alerts. Never assume each alert is a new incident.

### Incident detail `/incidents/[id]` — primary judging screen
Header: incident ID, summary, severity and rationale, lifecycle status, review status, owner, autonomy, last update. Stage rail: Collect → Observe → Correlate → Attribute → Decide → Remediate → Verify → Learn, with skipped/held/failed reason. Tabs or anchored panels:
- Overview: impact, affected journeys/routes/pods, edge vs internal errors, retry counters and amplification, evidence gaps.
- SLO: raw and corrected rate, numerator/denominator, per-exclusion count and counterfactual without each exclusion, four long/short windows, thresholds and data sufficiency; latency, merchant and no-data views; Occurrences/Timeslices method; export configuration.
- Attribution: ranked candidates, exact object/field/old/new/change event, mechanism, supporting and contradictory evidence, ruled-out alternatives, author/merger/bot/service account; insufficient evidence and one review question. Confirm/correct/decline with rationale.
- Evidence: metric chart, original log, trace span, query text, source/time range, stable IDs, missing links. Open exact evidence/query (or configured Grafana link). Show orphan client span as evidence, not fabricated server span.
- Changes: syntax-highlighted before/after diff, commit/merge/sync times, source Git/GitOps/audit/flag; emergency record, ownership and sync window.
- Plan: ordered ladder retry/backoff, refresh, circuit-break, fallback, rollback, quarantine, escalate. Display preconditions, target, exact arguments, dry-run, reversibility, idempotency class, scope, safety guard outcomes, refusal and approval role. Do not enable blocked controller conflict via generic approval.
- Execution: action IDs, idempotency keys, Saga step status, PR/CI/merge/sync links, compensations, replay outcomes. Simulated vs local Git execution explicitly labeled.
- Verification: separate cause removed and symptom resolved indicators; hold period progress, fresh SLI samples, failed recovery and escalation. Close only with server-recorded verification and human rationale. Reopen preserves old closure.
- Trajectory: ordered steps with input digest, reasoning summary (not hidden chain-of-thought), tool/arguments/result, guardrail decisions, elapsed time/tokens; budget and termination reason. Support replay view, not re-execution.
- History/PIR: append-only events, actor, timestamp, before/after and evidence; post-incident report, budget consumed, corrections and measured calibration.

### Topology `/topology`
React Flow nodes for gateway-edge, payments-api, ledger-service, kyc-service, fx-rates-service, fx-rates-cache, settlement-service, notification-service. Known edge path gateway → payments → ledger/kyc/fx-rates-service; off-edge nodes visually separated. Render actual backend graph edges, not invented dependencies. Distinguish affected caller and constrained upstream, canary subset, healthy/unhealthy/unknown. Highlight path from evidence; select node for owner/metrics; legend and keyboard-accessible list alternative. Never fuzzy-match fx-rates-cache to fx-rates-service.

### Services and settings
Service directory/SLI pages with charts, per-merchant view (M-1007), latency p99 route breakdown, error budget, exclusion breakdown. Settings edits objective, windows, thresholds, exclusion rules, low-traffic guard, budget method and verification hold; validate locally and server-side. Recompute stored data without ingesting again. Show configuration revision and resulting metrics. Operator role switch for demo only; backend verifies role. Autonomy L0/L1/L2/L3 and global kill switch; kill switch drops all incidents to L0 within one step, display confirmed server state.

### Evidence and changes
Search/filter exact entity, trace ID, request ID, time range, metric/log/trace/change source. Query limits; paginate. Logs/commits/PR text treated as untrusted text (no HTML execution). Show suspected prompt injection marker and original raw data. Link evidence IDs to drawer/deep link.

### Approvals
Queue with incident, target, risk, requester, required role, expiry, exact plan version and action arguments. Approve/edit/reject/escalate with mandatory rationale. Edit creates new version and invalidates previous approval. Confirmation dialog shows exact before/after, target, impact and safety restrictions. Timeout escalates, never auto-approves. Show stale version or 409 conflict; refresh and require new review. Backend is authoritative.

### Agent `/agent`
Active runs, model/adapter status, tool calls, remaining step/token/time budgets, trajectories, take-over and stop controls. Expose one precise NEEDS_REVIEW question. Show malformed output, unknown evidence ID, prohibited tool, loop and injection guard results. No model confidence percentages unless genuinely calibrated. Show measured precision/abstention/evidence validity and sample sizes; not invented values.

### Scenario lab `/scenarios`
Catalog A–R (see backend guide), fixture version, seed, replay speed, source adapter and fault controls. Start isolated run and show run ID/progress; permit changing conditions rather than selecting canned outcomes. Fault controls for collector/backend/worker/LLM, action replay, controller mode and failed verification. Do not erase history on run/reset. Explicit demo-only labeling. Show observed vs expected, evidence and limitations; never mark passed before observed checks.

### Platform and audit
Worker heartbeat/queue age/depth, action outcomes, API request rate/latency, instance health and LB failover, OTel collector/backends, dead-man switch, alerts. Label degraded mode and whether writes are blocked. Audit filter actor/event/entity/time; export JSON/CSV if available. Keep monitoring UI independent of observed service health.

## 6. API and client behavior
Use one fetch wrapper with JSON errors `{error,message,detail}`, abort signals, timeouts and typed result. Query keys by entity/filter/run; use pagination. Mutations invalidate affected queries; never optimistically mark action executed or incident resolved. On 400/422 show field errors; 404 unknown ID; 403 permission; 409 specific conflict; 503 preserve last known data, label stale and provide review/retry. GET retry bounded; POST only retry with same key when safe. Each action submission generates one UUID idempotency key and reuses it on retry, persists pending key until outcome. Duplicate 200 renders original outcome and replay event.

Use `GET /events` SSE with event IDs, reconnect and Last-Event-ID; fallback polling (2–5s active, slower inactive; stop hidden tabs). Refresh snapshot after gaps. Cross-instance streams read shared event store. Use TanStack Query as server state; Zustand only sidebar/theme/filters. For development, fixtures/MSW behind explicit MOCK mode; no mock success in integrated demo.

Proposed routes (prefix `/api/v1`): GET services, slo, observations, incidents, incidents/{id}, revisions, history/{id}, topology, approvals, agent/runs, agent/runs/{id}, platform/status, alerts, scenarios, runs/{id}, events; PATCH slo/{id}, incidents/{id}; POST incidents/{id}/{attribution,plans,approvals,actions,verification,closure,reopen,resume}, scenarios/{id}/runs, runs/{id}/faults, agent/runs/{id}/takeover, controls/autonomy, controls/kill-switch. See backend guide for contract. Backend may rename before types are frozen; coordinate first.

## 7. Test and acceptance checklist
- Render all lifecycle states and separate review states; skeleton, empty, stale, disconnected and denied.
- A/B/C/D: display corrected SLI arithmetic, long-window sufficiency and retry distinctions; changing SLO updates tier without re-ingest.
- E/F/G/H: pod scope, recent human hold, controller refusal, failed recovery escalation; no false closure.
- I–R: ranked alternatives, delayed effect, external change, dependency cause, metastability, latency/merchant scopes, grouping, blind spot, injection, model faults.
- Approval edit invalidates old approval; double click/retry uses same idempotency key; server denial remains visible.
- Kill switch and takeover are server-confirmed; no misleading success while offline.
- Kill API instance and monitored service during incident: UI recovers and history persists; test via real integration, not mocked status.
- `npm run lint`, `npx tsc --noEmit`, `npm run build`, unit tests and Playwright. Test keyboard, responsive and dark/light states.

## 8. Build sequence for AI agent
1. Inspect existing repository and configured skills; create route shell, theme, types, API client and shared state patterns.
2. Build overview and incident detail with real API contract; use explicitly labeled mock adapters only while backend unavailable.
3. Implement evidence, SLO, topology and attribution review. Wire actual IDs and counterfactual values.
4. Implement plan/approval/action/verification/closure with server enforcement and error handling.
5. Implement scenario lab, trajectory, kill switch, platform health, alerts, corrections and learning views.
6. Add tests, run build, integrate against backend and verify all A–R; report unmet requirements and observed failures.

## 9. AI coding instructions
Work in small complete vertical slices. Read existing code before editing; preserve existing conventions. Do not install redundant libraries. Never invent API fields or scenario outcomes; coordinate OpenAPI updates. No TODO-only controls or decorative fake interactions. Never expose raw secrets or hidden model reasoning. Never add real production remediation. After each slice report files changed, commands run, actual results, blockers and remaining R coverage. A screenshot is not proof of successful remediation.
