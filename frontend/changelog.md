# Frontend Changelog — CHA-BAGAN OPS AI

All notable modifications to `frontend/` are recorded here in reverse chronological order.

## [2026-12-05] — Mapped Backend AI Actions, Agent Steps & Incidents in Prisma Schema
- **Changed**:
  - `frontend/prisma/schema.prisma` — Added 17 Prisma models mapped via `@@map(...)` to the backend SQLAlchemy/Alembic PostgreSQL tables (`incidents`, `simulation_runs`, `agent_runs`, `agent_steps`, `remediation_plans`, `saga_steps`, `autonomous_configs`, `platform_settings`, `verification_results`, `history_events`, `operator_corrections`, `observations`, `config_revisions`, `outbox_events`, `worker_heartbeats`, `slo_configs`, `idempotency_keys`).
- **Verification**:
  - `npx prisma validate` (exit 0), `npx prisma generate` (exit 0, Prisma Client `7.10.1`), `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 19 routes).

## [2026-12-05] — Envelope Alignment, Dashboard Speed Fix & Autonomous Ops Controls
- **Changed**:
  - `frontend/src/lib/backend-adapter.ts` & `frontend/src/lib/api.ts` — Added `fetchPaginatedList<T>()` to unwrap restored `{ success, data, meta: { pagination } }` arrays across list endpoints; added `fetchAutonomousStatus()`; raised request timeout to `30_000`ms.
  - `frontend/src/app/api/backend/[...path]/route.ts` — Streamed `text/event-stream` upstream bodies directly for SSE.
  - `frontend/src/features/shared/data-source-banner.tsx` — Distinguished `REQUEST_TIMEOUT` (`Stale Snapshot (Request Timeout)`) from `Backend 503`.
  - `frontend/src/features/console/overview-view.tsx`, `frontend/src/lib/{query-client,events}.ts`, & `frontend/src/components/shell/top-bar.tsx` — Unblocked overview page rendering from `incidentsQuery`, disabled retries on timeouts/503s, and eliminated the 5s SSE/global invalidation loop.
  - `frontend/src/types/api.ts`, `frontend/src/lib/{query-keys,mock-adapter}.ts`, `frontend/src/features/console/{queries,governance-views}.tsx` — Added `AutonomousStatusDto`, `AutonomousTickResponseDto`, hooks, mock handlers, and live Autonomous Simulator & Incident Commander panel on `PlatformView`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 19 routes).

## [2026-12-05] — P5 Backend Integration Sync (Unwrapped DTOs, Real Endpoints, Agent/Scenario Runs)
- **Changed**:
  - `frontend/src/lib/backend-adapter.ts` — Replaced legacy `{ success, data, meta }` envelope & client-side mock-normalization workarounds with direct calls to P5 backend endpoints (`/api/v1/services`, `/api/v1/slo`, `/api/v1/topology`, `/api/v1/observations`, `/api/v1/revisions`, `/api/v1/incidents` with server-side `severity`/`status`/`service`/`page`/`page_size`, `/api/v1/incidents/{id}`, `/api/v1/history/{entity_id}` including `all`, `/api/v1/platform/status`, `/api/v1/approvals`, `/api/v1/agent/runs`, `/api/v1/agent/runs/{id}`, `/api/v1/alerts`, `/api/v1/scenarios`).
  - `frontend/src/types/api.ts` & `frontend/src/lib/query-keys.ts` — Added `AgentRunStepDto`, `AgentRunDetailDto`, `SimulationRunDto`, `ScenarioRunResponseDto`, and `agentRunDetail` query key.
  - `frontend/src/lib/events.ts` — Enabled SSE `/api/v1/events` by default in live mode (`NEXT_PUBLIC_ENABLE_SSE !== "false"`) with automatic polling fallback on error.
  - `frontend/src/features/console/queries.ts` — Removed obsolete `approved: true` (`/actions`) and `recovered: boolean` (`/verification`) client shortcuts; added `plan_id`/`dry_run` on action execution, `useReopenIncidentMutation`, `useResumeIncidentMutation`, `useAgentRunDetailQuery`, `useStartAgentRunMutation`, `useTakeoverAgentRunMutation`, and `useRunScenarioMutation`.
  - `frontend/src/features/console/incident-detail-view.tsx` — Added `Dry Run` action execution, telemetry-driven `Run Verification`, and `Reopen`, `Resume`, and `Run AI Agent` lifecycle buttons.
  - `frontend/src/features/console/governance-views.tsx` — Added `Start Run`, `Inspect Steps` trace viewer, and `Takeover` to `AgentRunsView`; added adapter selector and `Launch Simulation` to `ScenariosView`.
  - `frontend/src/components/shell/top-bar.tsx` — Converted `Autonomy` badge into an interactive `L0`–`L3` dropdown wired to `POST /api/v1/controls/autonomy`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 19 static/partial + dynamic routes).

## [2026-12-04] — `API_RESPONSE_ARCHITECTURE.md` Alignment, Total Counts & 20/Page Pagination
- **Changed**:
  - `frontend/src/lib/api.ts` — Propagates generated `X-Request-Id` header on every outgoing API request per `API_RESPONSE_ARCHITECTURE.md` §8.
  - `frontend/src/lib/backend-adapter.ts` — Enforced `20` per page defaults (`page_size=20`, `limit=20`) across `/api/v1/incidents`, `/api/v1/observations`, `/api/v1/revisions`, and `/api/v1/history/{id}`; replaced hardcoded `primary_service: "ledger-service"` fallback on incident list items with summary-based inference (`"—"` when absent).
  - `frontend/src/features/console/overview-view.tsx` — Displays `meta.pagination.total_items` (e.g. `901 total`) in the Total Incidents KPI card and Incidents header while showing page 1 (`20 per page`).
  - `frontend/src/features/console/incidents-view.tsx` — Enforced server-side `20` per page with First/Previous/Next/Last buttons, direct page jump (`Page #`), range readout (`Showing 1–20 of 901`), and explicit badge when page-local filters are active.
  - `frontend/src/features/console/{operations-views,governance-views,queries}.tsx` — Set default `limit=20` on Evidence, Changes, and Audit Trail, and added `entityId` + `limit` controls to Audit Trail.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 20/20 routes).

## [2026-12-04] — Full Postman Collection Parity (Pagination, Filters, Lifecycle Controls, Metrics)
- **Changed**:
  - `frontend/src/lib/{query-keys,backend-adapter,mock-adapter}.ts` & `frontend/src/features/console/queries.ts` — Added `page`/`page_size` pagination on `/api/v1/incidents`, `limit` + `service` on `/api/v1/observations`, `limit` + `object_name` on `/api/v1/revisions`, `PATCH /api/v1/incidents/{id}`, `GET /health/live`, and `GET /metrics`.
  - `frontend/src/features/console/incidents-view.tsx` — Added status/severity/service filters, `page_size` selector (`10`, `20`, `50`), and `Previous`/`Next` pagination controls backed by `meta.pagination`.
  - `frontend/src/features/console/operations-views.tsx` — Added `service` + `limit` (`20/50/100/200`) filters & cursor readout on `EvidenceView`, and `object_name` + `limit` filters & cursor readout on `ChangesView`.
  - `frontend/src/features/console/incident-detail-view.tsx` — Added `PATCH` severity/request-review form, `Correct Attribution` form alongside Confirm/Decline, ladder selector on `Propose Plan`, `Approve`/`Reject`/`Escalate` plan controls, idempotency-key `Execute / Replay` + `New Key`, `Verify Recovered` / `Fail Verification`, and `Close Incident` with `budget_consumed`.
  - `frontend/src/features/console/governance-views.tsx` — Added live `/metrics` Prometheus exposition card and `/api/backend/openapi.json` link on `PlatformView`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 20/20 routes).

## [2026-12-04] — Disable Mock Mode in `frontend/.env` for Live Backend
- **Changed**:
  - `frontend/.env` — Set `NEXT_PUBLIC_MOCK_MODE=false` so the frontend routes requests through `/api/backend/*` to `BASE_API__URL` (`https://zqk6gw6k-8081.inc1.devtunnels.ms`).
- **Verification**:
  - Probed `https://zqk6gw6k-8081.inc1.devtunnels.ms/health/ready` → `200 OK` (`{"success":true,"data":{"status":"ready"}}`).

## [2026-12-04] — Backend FastAPI Envelope Integration & `BASE_API__URL` Proxy
- **Added**:
  - `frontend/src/app/api/backend/[...path]/route.ts` — Same-origin Next.js BFF proxy forwarding `/api/backend/*` to `process.env.BASE_API__URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000"`, preventing CORS issues and allowing server-only `BASE_API__URL`.
  - `frontend/src/lib/backend-adapter.ts` — Normalizes live FastAPI endpoints (`/health/ready`, `/api/v1/services`, `/api/v1/slo`, `/api/v1/observations`, `/api/v1/revisions`, `/api/v1/incidents`, `/api/v1/incidents/{id}`, `/api/v1/history/{entity_id}`) into frontend DTOs without fabricating missing telemetry.
- **Changed**:
  - `frontend/src/lib/api.ts` — Added `apiFetchEnvelope<T>()` and `{ success, data, meta, error }` envelope unwrapping plus `ApiError` parsing for `BackendErrorBody` (`{ code, message, details }`) and `X-Request-Id`.
  - `frontend/src/types/api.ts` — Added `BackendEnvelope`, `BackendPaginationMeta`, raw backend response interfaces, `UNATTRIBUTED` severity, and nullable metric fields for live endpoints.
  - `frontend/src/lib/events.ts` — Gates SSE `/api/v1/events` behind `NEXT_PUBLIC_ENABLE_SSE=true` and uses tab-aware polling when disabled to avoid 404 console spam against current backend.
  - `frontend/src/features/console/{queries,overview-view,operations-views,incident-detail-view,governance-views}.tsx`, `frontend/src/features/topology/topology-graph.tsx`, `frontend/src/features/shared/data-source-banner.tsx`, `frontend/src/components/shell/top-bar.tsx` — Added live incident lifecycle controls (confirm/decline attribution, propose plan, execute approved action with UUID idempotency key, verify recovery, close incident) and null-safe rendering.
  - `frontend/src/lib/{mock-data,mock-adapter}.ts` & `frontend/.env.example` — Added matching mock lifecycle handlers and documented `BASE_API__URL` / `NEXT_PUBLIC_ENABLE_SSE`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 20/20 routes including `/api/backend/[...path]`).

## [2026-12-04] — Table Cell Wrapping & Column Boundary Fix
- **Root cause**: `TableCell` in `src/components/ui/table.tsx` enforced `whitespace-nowrap`, causing long summaries, routes, and user-agent strings to overflow past `max-w-*` bounds into adjacent columns.
- **Changed**:
  - `frontend/src/components/ui/table.tsx` — Changed `TableCell` default from `whitespace-nowrap` to `whitespace-normal break-words` with `p-2.5`.
  - `frontend/src/features/console/{overview-view,incidents-view,governance-views}.tsx` & `frontend/src/features/auth/session-manager.tsx` — Added explicit wrapping (`min-w-[220px..260px]`, `max-w-*`, `leading-relaxed`) on prose/user-agent columns and `whitespace-nowrap` on short badge/ID/timestamp columns.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 19/19 routes).

## [2026-12-04] — Evidence Readability, GitHub +/- Diffs, Console Icons & Next.js 16 Instant Fix
- **Added**:
  - `frontend/src/features/console/github-diff.tsx` — GitHub-style unified & split line-by-line `+/-` diff viewer with `+N`/`-M` summary counts, dual line-number gutters, and red/green row tinting.
- **Changed**:
  - `frontend/src/features/console/operations-views.tsx` — Upgraded `EvidenceView` (signal kind headers, trace ID pills, formatted PromQL/LogQL/Trace query cards with copy button, structured key-value attribute cards highlighting `UO`/`RL`/`500`/orphan spans), `ChangesView` (source icons, commit/merge/sync BST metadata, `GitHubDiffView`), and `ServicesSloView` (tier icons, budget `Progress` bars, burn window status icons).
  - `frontend/src/features/console/{overview-view,incidents-view,incident-detail-view,governance-views}.tsx` & `frontend/src/features/shared/data-source-banner.tsx` — Added consistent Lucide icons across headings, KPI cards, alert cards, severity badges, incident pipeline stages, tabs, approvals, agent budget `Progress` bars, and platform health cards.
  - `frontend/src/app/(console)/layout.tsx` — Set `export const instant = false` so auth-gated `(console)` routes do not fail Next.js 16 `instant` validation during unauthenticated prerender checks.
  - `frontend/src/features/topology/topology-graph.tsx` — Removed `proOptions={{ hideAttribution: true }}` to resolve the React Flow console warning.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 19/19 routes).

## [2026-12-04] — Animated React Flow Topology Visualization
- **Added**:
  - `frontend/src/features/topology/topology-graph.tsx` — Interactive `@xyflow/react` v13 service dependency graph with custom `ServiceNode` (tier badges, status pulses, RPS, edge error rate with `N/A` for off-edge, owner & pod readiness), `AnimatedTrafficEdge` (SVG `<animateMotion>` flow packets, animated dashed stroke, `503 UO` fault markers), incident path highlight toggle, flow animation pause/play toggle, node inspector panel, MiniMap, Controls, and keyboard-accessible dependency table.
- **Changed**:
  - `frontend/src/app/(console)/topology/page.tsx` — Wired to `TopologyGraphView`.
  - `frontend/src/app/globals.css` — Added `topology-dash` keyframe and theme-aligned `.react-flow__controls-button` styles.
  - `frontend/src/features/console/operations-views.tsx` — Removed old static `TopologyView`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 19/19 routes).

## [2026-12-04] — Structured API Client, Swappable Mock Adapter & Console Views
- **Added**:
  - `frontend/src/types/api.ts` — Provisional DTO contracts aligned with `shared/API_CONTRACT.md` and `pset_final-main/docs/API.md`.
  - `frontend/src/lib/query-keys.ts`, `frontend/src/lib/api.ts` (`ApiError`, timeouts, `AbortSignal`, UUID idempotency key helpers, `NEXT_PUBLIC_MOCK_MODE` swappable transport), and `frontend/src/lib/events.ts` (`GET /events` SSE with `Last-Event-ID`, gap callback, and tab-aware polling fallback).
  - `frontend/src/lib/mock-data.ts` & `frontend/src/lib/mock-adapter.ts` — Development fixture dataset aligned with Kolapata Pay (8 modeled services, Scenarios A–D/F/G/I/Q/R, revisions across all 4 change sources, approvals with 409 conflict behavior, observations, agent runs, audit events, platform status) active only when `NEXT_PUBLIC_MOCK_MODE=true`.
  - `frontend/src/features/console/{queries.ts,overview-view.tsx,incidents-view.tsx,incident-detail-view.tsx,operations-views.tsx,governance-views.tsx}` and `frontend/src/features/shared/data-source-banner.tsx`.
  - `frontend/src/app/(console)/incidents/[id]/page.tsx` (wrapped in `<Suspense>` for `cacheComponents: true`).
- **Changed / removed**:
  - Updated all `(console)` route pages (`/`, `/incidents`, `/services`, `/topology`, `/evidence`, `/changes`, `/approvals`, `/agent`, `/audit`, `/scenarios`, `/platform`) to render structured feature views via TanStack Query hooks.
  - Wired `frontend/src/components/shell/top-bar.tsx` to `usePlatformStatusQuery`, `useKillSwitchMutation`, and `subscribeConsoleEvents`; wrapped `SidebarNavList` in `<Suspense>` inside `frontend/src/components/shell/sidebar.tsx` for dynamic route prerendering.
  - Enabled `NEXT_PUBLIC_MOCK_MODE=true` in local `frontend/.env` for development preview (`.env.example` remains `false`).
  - Removed obsolete `frontend/src/components/shell/route-placeholder.tsx`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 19/19 routes).

## [2026-12-04] — Theme-Matched Favicon & SVG App Icon
- **Changed / added**:
  - `frontend/src/app/icon.svg` (new) — Vector telemetry pulse icon using the `blue-black-cornflower` palette (`#0A0D14` fill, `#20293D` border, `#5AB9FC` pulse stroke).
  - `frontend/src/app/favicon.ico` (replaced starter icon) — 32×32 PNG-wrapped `.ico` matching `icon.svg`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 18/18 routes including `/icon.svg`).

## [2026-12-04] — Login & Registration UI Consistency Fix
- **Issues fixed**:
  - Removed the `<form>` + `Card` zero-gap / uneven `pt-2` footer padding bug where `CardContent` sat flush against `CardFooter` with asymmetric top/bottom footer padding.
  - Replaced duplicated card/form/alert/footer markup across `login` and `register` with a shared `AuthCard`, `AuthField`, and `AuthPasswordInput` (`h-9` inputs, higher-contrast dark/light input surface, password visibility toggles, and `border-destructive/40 bg-destructive/10` error alerts).
  - Extracted `ThemeToggle` so `(auth)/layout.tsx` and `TopBar` share one dark/light theme switcher.
  - Balanced `(auth)/layout.tsx` header/footer framing (`max-w-[420px]` centered card, header bar, consistent footer).
- **Changed / added**:
  - `frontend/src/components/shell/theme-toggle.tsx` (new)
  - `frontend/src/features/auth/auth-card.tsx` (new)
  - `frontend/src/app/(auth)/{layout.tsx,login/page.tsx,register/page.tsx}`
  - `frontend/src/components/shell/top-bar.tsx`
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 17/17 routes).

## [2026-12-04] — Documentation Rules, Changelog & Process Enforcement
- **Added**:
  - `frontend/devrules.md` — Frontend architecture, Next.js 16 `cacheComponents`, Prisma 7 + pooled PostgreSQL, `design-taste-frontend`, and post-modification logging rules.
  - `frontend/changelog.md` — Chronological record of all frontend modifications.
- **Updated**:
  - `frontend/PROGRESS.md` — Logged the `P1017` pooled Postgres fix, schema push, and documentation additions.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0).

## [2026-12-04] — Fix Prisma `P1017` ConnectionClosed & Sync Schema to PostgreSQL
- **Root cause**:
  - `prisma.config.ts` did not import `"dotenv/config"`, so Prisma 7 CLI did not read `.env` (`pooled.db.prisma.io`) and the Better Auth tables had not been pushed yet.
  - `src/lib/prisma.ts` cached a default `pg.Pool` without pooled-Postgres idle/keepalive settings or URL-change invalidation during `next dev` `.env` reloads.
- **Changed**:
  - `frontend/prisma.config.ts` — Added `import "dotenv/config";`.
  - `frontend/src/lib/prisma.ts` — Configured `pg.Pool` (`max: 5`, `idleTimeoutMillis: 5000`, `connectionTimeoutMillis: 10000`, `keepAlive: true`, `allowExitOnIdle: true`, `pool.on("error")`) and `prismaUrl` cache check on `.env` reload.
- **Database & Verification**:
  - `npx prisma db push` → synced `user`, `session`, `account`, `verification` tables to `pooled.db.prisma.io:5432` (exit 0).
  - `npx prisma generate` → regenerated Prisma Client `7.10.1` (exit 0).
  - `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0).

## [2026-12-04] — Theme/Fonts Revision & PostgreSQL + Prisma + Better Auth
- **Changed**:
  - Swapped `@better-auth/mongo-adapter` + `mongodb` for `@prisma/client`, `@prisma/adapter-pg`, `pg`, `prisma`, and `@types/pg` in `frontend/package.json`.
  - Revised `frontend/src/app/layout.tsx` and `frontend/src/app/globals.css` using `design-taste-frontend` (`Host_Grotesk` + `JetBrains_Mono`, `blue-black-cornflower` dark default, `cool-white-slate` light theme, `-0.03em` heading tracking).
- **Added**:
  - `frontend/prisma.config.ts`, `frontend/prisma/schema.prisma`, `frontend/src/lib/prisma.ts`.
  - `frontend/src/lib/auth.ts`, `frontend/src/lib/auth-client.ts`, `frontend/src/app/api/auth/[...all]/route.ts`.
  - `frontend/src/app/(auth)/{layout.tsx,login/page.tsx,register/page.tsx}` for Sign In and Create Account.
  - `frontend/src/components/shell/auth-guard.tsx` + `<Suspense>` protection in `frontend/src/app/(console)/layout.tsx`.
  - `frontend/src/features/auth/session-manager.tsx` mounted on `frontend/src/app/(console)/settings/page.tsx` and operator menu in `frontend/src/components/shell/top-bar.tsx`.
- **Verification**:
  - `npx prisma generate` (exit 0), `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 17/17 routes).

## [2026-12-04] — Phase 01 (`01-bootstrap-design`) Console Bootstrap
- **Added / Changed**:
  - Installed TanStack Query/Table, Zustand, `@xyflow/react`, Recharts, React Hook Form, Zod, `@hookform/resolvers`, Vitest, Testing Library, Playwright, `@types/node@^24`.
  - Added 17 shadcn `base-nova` UI primitives plus `src/components/ui/state-blocks.tsx`.
  - Built `src/components/providers.tsx`, `src/lib/{query-client,format}.ts`, `src/stores/ui.ts`, and `src/components/shell/{nav-items,sidebar,top-bar,console-shell,route-placeholder}.tsx`.
  - Created `src/app/(console)/page.tsx` and placeholder routes for all 11 console destinations; ignored `.agents/**` in `eslint.config.mjs`.
- **Verification**:
  - `npx next typegen` (exit 0), `npx tsc --noEmit` (exit 0), `npm run lint` (exit 0), `npm run build` (exit 0, 15/15 routes).
