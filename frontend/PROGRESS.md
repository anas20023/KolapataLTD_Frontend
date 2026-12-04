# Progress — frontend

All phases initially NOT STARTED.

| Phase | Status | Tests / evidence | Blocker |
|---|---|---|---|
| 01-bootstrap-design | PASS | `npx tsc --noEmit` (0), `npm run lint` (0), `npm run build` (0, 15/15 routes) | — |
| 02-api-state | NOT STARTED | — | — |
| 03-overview-incidents | NOT STARTED | — | — |
| 04-topology-evidence | NOT STARTED | — | — |
| 05-approvals-actions | NOT STARTED | — | — |
| 06-agent-scenario-platform | NOT STARTED | — | — |
| 07-integration-tests | NOT STARTED | — | — |

## Session log
Append date, changed paths, commands with exit codes, actual results and next phase. Do not mark PASS without a real run.

### 2026-12-04 — Phase 01 (`01-bootstrap-design`)
- **Changed / added paths**:
  - `frontend/package.json`, `frontend/package-lock.json` (installed `@tanstack/react-query`, `@tanstack/react-table`, `zustand`, `@xyflow/react`, `recharts`, `react-hook-form`, `zod`, `@hookform/resolvers`; devDependencies `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `@playwright/test`, `@types/node@^24`)
  - `frontend/src/components/ui/{card,badge,table,tabs,dialog,sheet,select,input,textarea,tooltip,alert,skeleton,dropdown-menu,separator,scroll-area,switch,progress}.tsx`, `frontend/src/components/ui/state-blocks.tsx`
  - `frontend/src/components/providers.tsx`
  - `frontend/src/components/shell/{nav-items.ts,sidebar.tsx,top-bar.tsx,console-shell.tsx,route-placeholder.tsx}`
  - `frontend/src/lib/{query-client.ts,format.ts}`
  - `frontend/src/stores/ui.ts`
  - `frontend/src/app/{layout.tsx,globals.css}`
  - `frontend/src/app/(console)/{layout.tsx,page.tsx}` + placeholder routes for `/incidents`, `/services`, `/topology`, `/evidence`, `/changes`, `/approvals`, `/agent`, `/audit`, `/scenarios`, `/platform`, `/settings` (removed starter `src/app/page.tsx`)
  - `frontend/eslint.config.mjs` (added `.agents/**` to `globalIgnores`), `frontend/.env.example`
- **Commands & results**:
  - `npx next typegen` → exit 0
  - `npx tsc --noEmit` → exit 0
  - `npm run lint` → exit 0
  - `npm run build` → exit 0 (15/15 routes prerendered)
- **Known gaps**:
  - Top bar status badges (Operator, Autonomy, Kill Switch, API health) are static placeholders until Phase 02 binds the API client/SSE stream and Phase 05 wires controls.
  - Visual browser check at desktop/mobile viewports not yet executed interactively.
- **Next phase**: `02-api-state`

### 2026-12-04 — Theme/Fonts Revision & PostgreSQL + Prisma + Better Auth
- **Changed / added paths**:
  - `frontend/package.json`, `frontend/package-lock.json` (removed `@better-auth/mongo-adapter`, `mongodb`; installed `@prisma/client`, `@prisma/adapter-pg`, `pg`, `prisma`, `@types/pg`)
  - `frontend/src/app/{layout.tsx,globals.css}` (updated to `Host_Grotesk` + `JetBrains_Mono`, `design-taste-frontend` `blue-black-cornflower` dark default & `cool-white-slate` light theme)
  - `frontend/prisma.config.ts`, `frontend/prisma/schema.prisma`, `frontend/src/lib/prisma.ts`
  - `frontend/src/lib/{auth,auth-client}.ts`, `frontend/src/app/api/auth/[...all]/route.ts`
  - `frontend/src/app/(auth)/{layout.tsx,login/page.tsx,register/page.tsx}`
  - `frontend/src/components/shell/{auth-guard.tsx,top-bar.tsx}`, `frontend/src/app/(console)/layout.tsx`, `frontend/src/app/(console)/settings/page.tsx`, `frontend/src/features/auth/session-manager.tsx`
  - `frontend/.env.example`, `frontend/eslint.config.mjs`
- **Commands & results**:
  - `npx prisma generate` → exit 0 (`src/generated/prisma`)
  - `npx next typegen` → exit 0
  - `npx tsc --noEmit` → exit 0
  - `npm run lint` → exit 0
  - `npm run build` → exit 0 (17/17 routes built; `/login`, `/register` static; `/api/auth/[...all]` dynamic; console routes partial-prerendered with `AuthGuard`)
- **Note**: Live PostgreSQL `prisma db push` / runtime sign-up & login verification requires a running PostgreSQL instance and `DATABASE_URL` + `BETTER_AUTH_SECRET` in `.env`.

### 2026-12-04 — Fix Prisma `P1017` ConnectionClosed, Schema Push, `devrules.md` & `changelog.md`
- **Changed / added paths**:
  - `frontend/prisma.config.ts` (added `import "dotenv/config"` so Prisma 7 CLI reads `DATABASE_URL` from `.env`)
  - `frontend/src/lib/prisma.ts` (configured `pg.Pool` for pooled PostgreSQL with `max: 5`, `idleTimeoutMillis: 5000`, `connectionTimeoutMillis: 10000`, `keepAlive: true`, `allowExitOnIdle: true`, pool `error` listener, and `prismaUrl` cache check on `.env` reload)
  - `frontend/devrules.md`, `frontend/changelog.md`
- **Commands & results**:
  - `npx prisma db push` → exit 0 (synced `user`, `session`, `account`, `verification` tables to `pooled.db.prisma.io:5432`)
  - `npx prisma generate` → exit 0 (`src/generated/prisma`)
  - `npx next typegen` → exit 0
  - `npx tsc --noEmit` → exit 0
  - `npm run lint` → exit 0
  - `npm run build` → exit 0 (17/17 routes built)
- **Next phase**: `02-api-state` (remember to update `PROGRESS.md` and `changelog.md` after every modification)

### 2026-12-04 — Login & Registration UI Consistency Fix
- **Changed / added paths**:
  - `frontend/src/components/shell/theme-toggle.tsx`, `frontend/src/components/shell/top-bar.tsx`
  - `frontend/src/features/auth/auth-card.tsx`
  - `frontend/src/app/(auth)/{layout.tsx,login/page.tsx,register/page.tsx}`
  - `frontend/changelog.md`
- **Commands & results**:
  - `npx next typegen` → exit 0
  - `npx tsc --noEmit` → exit 0
  - `npm run lint` → exit 0
  - `npm run build` → exit 0 (17/17 routes built)
- **Next phase**: `02-api-state`

### 2026-12-04 — Theme-Matched Favicon & SVG App Icon
- **Changed / added paths**:
  - `frontend/src/app/icon.svg`, `frontend/src/app/favicon.ico`
  - `frontend/changelog.md`
- **Commands & results**:
  - `npx next typegen` → exit 0
  - `npx tsc --noEmit` → exit 0
  - `npm run lint` → exit 0
  - `npm run build` → exit 0 (18/18 routes built, including `/icon.svg`)
- **Next phase**: `02-api-state`
