# Frontend Development Rules — CHA-BAGAN OPS AI

These rules govern all changes inside `frontend/`. They complement [AGENTS.md](./AGENTS.md), root [AGENTS.md](../AGENTS.md), and [CONTEXT.md](../CONTEXT.md).

## 1. Stack & Architecture Invariants
- **Framework**: Next.js `16.4.6` (App Router only) with `cacheComponents: true`, `partialPrefetching: true`, and `reactCompiler: true` in `next.config.ts`.
- **React**: `19.3.0`. Rely on React Compiler; omit manual `useMemo`/`useCallback` unless profiling or stabilizing an external subscription requires it.
- **Styling & UI**: Tailwind CSS `v4.3.3` via `@tailwindcss/turbopack` + `shadcn` (`base-nova` style) backed by `@base-ui/react`. Use `@base-ui/react` `render={<Component />}` props instead of Radix `asChild`.
- **State split**:
  - Server/API/session state → `@tanstack/react-query` (never trigger synchronous `setState` inside `useEffect`, per `react-hooks/set-state-in-effect`).
  - Client UI state only (theme, mobile drawer, local filters) → `zustand` (`src/stores/ui.ts`).
- **Database & Auth**: PostgreSQL + Prisma ORM `7.10.1` (`@prisma/adapter-pg` + `pg`) and Better Auth (`src/lib/auth.ts`, `src/lib/auth-client.ts`). Never import MongoDB adapters or store database/model secrets in client code.

## 2. Next.js 16 `cacheComponents` & Auth Boundaries
- Because `cacheComponents: true` is active, any Server Component reading request-time APIs (`headers()`, `cookies()`, `auth.api.getSession`) must be wrapped inside a `<Suspense>` boundary (see `src/app/(console)/layout.tsx` + `src/components/shell/auth-guard.tsx`).
- Keep route pages in `src/app/(console)/` concise; move domain logic and interactive views into `src/features/<domain>/`.

## 3. PostgreSQL & Prisma 7 Rules
- `prisma.config.ts` must import `"dotenv/config"` so Prisma CLI (`npx prisma db push`, `migrate`, `generate`) reads `DATABASE_URL` from `.env`.
- `src/lib/prisma.ts` uses a lazy `Proxy` + `pg.Pool` tuned for serverless/pooled PostgreSQL (`pooled.db.prisma.io`: bounded pool size, `idleTimeoutMillis: 5000`, `keepAlive: true`, `allowExitOnIdle: true`, pool `error` handler, and URL-keyed caching so `.env` reloads in `next dev` never reuse stale pools).
- Whenever `prisma/schema.prisma` changes, run `npx prisma db push` (or create a migration) and `npx prisma generate`.
- Keep `src/generated/**` and `.agents/**` ignored in `eslint.config.mjs`.

## 4. Visual Design, Formatting & Safety
- Follow `design-taste-frontend` (`blue-black-cornflower` dark default, `cool-white-slate` light toggle, `Host_Grotesk` UI/display with `-0.03em` heading tracking, `JetBrains_Mono` for telemetry/IDs/timestamps).
- Use restrained semantic status tokens (`--status-critical`, `--status-review`, `--status-verified`, `--status-info`) and never rely on color alone.
- Store and compare timestamps in UTC internally; display operator-facing timestamps in `Asia/Dhaka` (`BST`) via `src/lib/format.ts` with `tabular-nums`.
- Never fabricate telemetry, mock production approvals, or weaken deterministic safety/authorization boundaries.

## 5. Verification & Process Logging After Every Modification
After **every** code or configuration modification in `frontend/`:
1. Update `frontend/changelog.md` with what changed, affected paths, and why.
2. Update `frontend/PROGRESS.md` with changed paths, executed commands, actual exit codes, and any remaining gaps or blockers.
3. Run the verification gates in `frontend/` before reporting completion:
   - `npx next typegen`
   - `npx tsc --noEmit`
   - `npm run lint`
   - `npm run build`
4. Never claim a command or test passed without running it after the final edit.
