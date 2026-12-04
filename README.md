# Antigravity implementation pack — start here

This is a documentation-only overlay for a fresh monorepo, not runnable application code. Extract into repository root, retaining hidden `.agents/` directory. Do not replace existing code. Open the repository root in Antigravity. Official docs: https://antigravity.google/docs/rules/ and https://antigravity.google/docs/ide/workflows/. Workspace versions differ; if slash workflows are unavailable, use the explicit prompts below. AGENTS.md files are explicit entry points even where nested rules are not auto-loaded.

## Start in order
1. Read root AGENTS.md and CONTEXT.md. Obtain official fixtures and verify competition rules.
2. Open backend agent: “Read root AGENTS.md and backend/AGENTS.md. Execute backend phase 01 only. Run the acceptance gate and update backend/PROGRESS.md.”
3. Open frontend agent in a separate conversation: “Read root AGENTS.md and frontend/AGENTS.md. Execute frontend phase 01 only. Do not change backend files. Run acceptance tests and update frontend/PROGRESS.md.”
4. Use `/build-backend` and `/build-frontend` for the next phase if supported, or repeat explicit prompts with the next phase number. Agents may work in parallel on independent phases, but freeze shared API before integration.
5. Run final acceptance matrix and keep truthful evidence. Do not claim completed implementation from this pack alone.

## Folder map
- Root AGENTS.md, CONTEXT.md, CLOUD.md: invariants, domain and deployment.
- shared/: API contract, handoff and acceptance matrix.
- backend/: AGENTS.md, README.md, PROGRESS.md, eight numbered phases.
- frontend/: AGENTS.md, README.md, PROGRESS.md, seven numbered phases.
- .agents/: workspace rule and two phase workflows.

The full README files retain detailed implementation context. Numbered phase files repeat relevant excerpts so agents can work in smaller contexts. The selected source layout is `backend/src/ops` and root `infra`. Next.js scaffolding must preserve documentation already in frontend; initialize in a temporary sibling directory if create-next-app refuses nonempty directories. Use selected stack and pin actual installed versions. No packages or application tests were run while producing this documentation.
