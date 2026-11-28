## Status supersession notice - November 28, 2026

# AI Engineering Workspace — Next Milestone Handoff

**Product repository:** `https://github.com/suve2005/one`  
**Product branch inspected:** `main`  
**Inspection date:** 2026-11-28  
**Purpose:** Handoff for continuing work while the teammate is temporarily unavailable.

---

## 1. Repository distinction — important

There are two separate repositories:

- **Product:** `suve2005/one` — the AI Engineering Workspace application. This is where the next implementation branch belongs.
- **External source library:** `suve2005/personal-agent-toolkit` — the canonical agent, skill, and template content that the product will clone and read at runtime.

Do not copy the toolkit into the product repository or maintain a second editable copy of its specifications. The application should clone it into the user's central local library directory:

- Windows: `%USERPROFILE%\.ai-workspace\library\personal-agent-toolkit\`
- macOS/Linux: `~/.ai-workspace/library/personal-agent-toolkit/`

The folder is outside the product repository. The product owns the clone/sync/cache behavior; the toolkit remains the source of truth.

## 2. `one` main-branch inspection

Inspected `main` at commit:

`fe16fe1ef2d27548a870426f15ca6f166f554a4a`

The latest visible commit message was `fix: imports in backend`. The import corrections that were fixed interactively earlier are present in this `main` snapshot: `github_service.py` imports `get_db` and imports `GitHubUser` from `schemas.auth`; `clone_service.py` and `api/clone.py` import `CloneRequest` / `CloneResponse` from `schemas.github`.

The product already has:

- React frontend under `frontend/`.
- FastAPI backend under `backend/app/`.
- PostgreSQL / SQLAlchemy setup.
- A consolidated active Alembic directory at `backend/alembic/`.
- Phase 1 database reference files under `backend/DB/`.
- Phase 1 migration `backend/alembic/versions/0001_phase1_initial_schema.py`.
- Existing OAuth, GitHub repository, project, clone, and VS Code modules.

There are currently no Agent/Skill discovery routers, library initialization/synchronization service, project agent/skill selection models, or configuration validation service in `main`.

### Main-branch blocker to resolve before project-scoped discovery

`backend/alembic/versions/0001_phase1_initial_schema.py` defines UUID primary keys and ownership/connection relationships:

- `users.id` is UUID.
- `github_connections.id` and `user_id` are UUID.
- `projects.id` and `user_id` are UUID; projects refer to `github_connection_id` and store `repo_full_name`.
- `clone_jobs.id` and `project_id` are UUID; status values include `pending`, `cloning`, `completed`, `failed`, and `cancelled`.

But committed `backend/app/models/project.py` still defines integer IDs and legacy columns such as `owner`, `name`, `full_name`, `is_cloned`, `clone_in_progress`, and integer clone-job references. `backend/app/services/project_service.py` also uses those legacy fields and does not consistently enforce the Phase 1 ownership model.

This must be reconciled before adding selection tables that reference `projects.id`, and before claiming project-level authorization is sound. Do not run the Phase 1 migration against a database with legacy tables. Do not edit an already-applied migration to conceal the mismatch; use an additive migration for future schema changes.

Other visible follow-up concerns from the main branch:

- `frontend/src/api.js` expects `/api/github/me` and `/api/github/connection`; these are not in the currently registered backend routes.
- Frontend clone payload uses `repository_id`, `repository_full_name`, `destination`, and `folder_name`; the backend clone route has a different request contract.
- `backend/app/main.py` currently allows wildcard CORS origins together with credentials; configure explicit trusted local frontend origins.
- `ISSUE_TRACKER.md` and parts of `README.md` contain stale implementation claims and old setup commands. Update documentation as part of the appropriate cleanup, not by assuming every listed task is verified.

## 3. Runtime checks already performed in the current local checkout

These were confirmed by the user during the current development session:

| Check | Result | Evidence / notes |
|---|---|---|
| Docker PostgreSQL container starts | Passed | `ai-workspace-postgres` started and became healthy. |
| Frontend Vite server | Passed | `npm run dev` from `frontend/` showed the application. |
| FastAPI process | Passed | Uvicorn logged `Application startup complete.` |
| Swagger docs | Passed | `http://localhost:8000/docs` loaded. |
| Database connectivity | Passed | Python connection query `SELECT 1` returned `1`. |
| `/health` | Passed | Returned `{"status":"healthy"}`. |
| `/api/auth/github-url` | Passed | Generated an OAuth authorization URL and state. |
| Full GitHub account flow | Not verified | OAuth appeared to use a friend's GitHub account; defer the full test until the app milestone is complete. |
| Project CRUD / clone end-to-end | Not verified | Agreed to defer larger integration tests until implementation is complete. |
| Alembic heads/history | Not verified | Earlier command failed because `backend/alembic.ini` had a UTF-8 BOM; the BOM-removal fix was suggested, but successful rerun has not been confirmed. |
| ORM against Phase 1 schema | Not compatible on committed `main` | Static code inspection shows integer/legacy ORM fields against UUID Phase 1 migration. |

### Startup fixes made locally during testing

The user applied these edits in their local checkout while starting the backend:

- Installed `email-validator` in the existing local environment after Pydantic reported it missing. The current tracked `backend/requirements.txt` does **not** declare it, so dependency reproducibility remains an outstanding small fix.
- The GitHubUser, `get_db`, and `CloneRequest` / `CloneResponse` import corrections are already present in the currently inspected GitHub `main` snapshot. Do not reapply them.
- The Compose YAML mount correction was made in the user's working tree and the inspected `main` Compose file should be checked before assuming whether it is committed.

Do not ask the user to repeat these fixes. Check the chosen branch before suggesting edits; do not reapply import fixes that are already present in `main`.

## 4. `personal-agent-toolkit` main-branch inspection

Inspected toolkit `main` at commit:

`3399177cec3f3eea1a4d4eb182db78eb4098bb19`

Its canonical structure includes:

- `agents/` — 8 canonical agent specification files (`architect.md`, `coder.md`, `debugger.md`, `orchestrator.md`, `researcher.md`, `security-reviewer.md`, `software-engineer.md`, `test-engineer.md`).
- `skills/` — 54 canonical `SKILL.md` files organised beneath 18 numbered domain directories (`01-...` through `18-...`). Some domain folders currently contain only README placeholders; do not assume every domain has a skill.
- `templates/AGENTS.md` and `templates/CLAUDE.md` — the two compulsory templates called out by the product requirements. They are not selectable agents/skills and must not be installed in this milestone.
- `.claude/agents/` — Claude Code adapter files, not separate canonical agents.
- `.claude/skills/` — symlink/launcher integration layer, not a second skill catalog.

### Metadata mismatch that must inform the parser

Canonical agent files are Markdown documents with headings/sections (for example, `Identity`, `Core Objectives`, `Responsibilities`, `Operating Workflow`, `Boundaries`, and `Definition of Done`). They are not YAML-frontmatter agent records in the inspected `main` tree.

Skill `SKILL.md` files use YAML frontmatter, typically including `name` and `description`, followed by Markdown instructions. Do not assume the richer proposed fields (`purpose`, `capabilities`, `dependencies`, `compatibility`) exist in every skill. A quick search did not establish a canonical structured dependency or compatibility declaration format in the toolkit.

Therefore:

- Parse the actual current canonical format.
- Extract agent sections from Markdown where unambiguous.
- Parse skill YAML frontmatter for fields actually present.
- Return null/empty optional values when information is absent.
- Detect dependency/compatibility data only when explicitly declared in a real, agreed structured format.
- Do not infer dependencies from prose, README notes, slash-command links, or `.claude` symlinks.
- Preserve all original Markdown files unchanged.
- Resolve the final stable-ID convention explicitly before persistence. A path-derived slug is a possible adapter, but it is a breaking identifier if the canonical path is renamed; do not silently invent IDs from display names.

## 5. Recommended next implementation branch

Create the feature branch in the **product repository `one`**, not in `personal-agent-toolkit`:

`feature/agent-skill-discovery-foundation`

If creating a fresh local clone of the product:

```powershell
git clone https://github.com/suve2005/one.git
cd one
git switch -c feature/agent-skill-discovery-foundation
```

If `one` is already cloned in a separate clean working directory:

```powershell
git status --short
# Confirm this is the clean clone you intend to use.
git switch main
git pull --ff-only origin main
git switch -c feature/agent-skill-discovery-foundation
```

Do not overwrite, reset, or discard the user's existing `integration` checkout or its uncommitted work. Prefer a separate clone/worktree so the in-progress app can remain available.

## 6. Implementation sequence

Do not try to implement the full discovery milestone in one large change. Use small verified slices.

### Slice 0 — Baseline and contract review

- Confirm branch is based on the inspected `one/main` commit or a newer reviewed `main`.
- Inspect `git status`, dependency files, API routes, model imports, Alembic config, and existing tests.
- Confirm which local startup fixes are already committed and which exist only in the user's working tree.
- Keep root `pyproject.toml`, `.python-version`, and `uv.lock` untouched unless the user separately approves an environment change.

### Slice 1 — Reconcile Phase 1 data model and authorization

- Align `User`, `GitHubConnection`, `Project`, and `CloneJob` ORM models with the UUID Phase 1 schema.
- Reconcile auth user creation, project/clone services, Pydantic schemas, and route IDs as one coherent change.
- Add ownership checks using the authenticated user; never trust a client-supplied owner ID.
- Fix CORS to allow explicit local frontend origin(s) with credentials.
- Align the existing frontend/backend GitHub and clone contracts, but do not expand beyond current Phase 1 scope.
- Add/execute focused tests; do not run destructive migrations against existing data.

### Slice 2 — Library initialization and explicit synchronization

Target directory:

`Path.home() / ".ai-workspace" / "library" / "personal-agent-toolkit"`

Required behavior:

- On first use only, clone `https://github.com/suve2005/personal-agent-toolkit.git` if the destination does not exist.
- On later application starts, reuse the existing local clone. Never run `git pull` automatically during startup.
- Provide an explicit authenticated library sync/update operation.
- Verify the directory is a Git repository and that its origin matches the configured toolkit repository; report invalid/missing state clearly.
- Record current commit hash and last successful synchronization time in a library-level `LibrarySync` record, not a project-owned record.
- Make synchronization failure safe: retain the last known-good checkout, report the failure, and do not return a fake empty catalog.
- Prevent concurrent sync operations; validate the new checkout before replacing the current one.
- Invalidate the in-memory metadata/catalog cache only after a successful library update.

Candidate API surface to align with the approved contract:

- `GET /api/library/status` — initialized state, validity, current commit, last sync time, sync-in-progress state.
- `POST /api/library/initialize` — ensure first-use clone exists; idempotent; no pull when already initialized.
- `POST /api/library/sync` — explicit update only.

These library-management routes must require authentication. Do not expose raw filesystem paths or Git credentials in responses.

### Slice 3 — Read-only discovery and diagnostics

- Add read-only agent/skill discovery services around the actual toolkit structure.
- Scan only canonical `agents/` and `skills/`; never double-count `.claude/` adapters/symlinks.
- Add detail/list/domain endpoints and diagnostic responses.
- Include the toolkit commit and deterministic catalog revision in catalog metadata.
- Make a malformed definition diagnostic local to that file; it must not crash discovery of valid siblings.

### Slice 4 — Project selections and database persistence

After Phase 1 ownership is sound:

- Add `project_configurations` (or the approved equivalent) plus `project_agent_selections` and `project_skill_selections` using UUID `project_id` foreign keys and `ON DELETE CASCADE`.
- Selection tables have an `id`, `project_id`, stable item ID, and `sort_order`; uniqueness on `(project_id, agent_id)` / `(project_id, skill_id)`.
- No `is_selected`: a row exists if selected.
- Replacing agent selections must not alter skill selections, and vice versa.
- Store selected IDs and necessary revision/hash/timestamp metadata only; never copy canonical descriptions or Markdown bodies into PostgreSQL.
- Use atomic full-set replacement and a configuration version for stale-write detection.

### Slice 5 — Validation and tests

- Validate saved selections against the current catalog without mutating them.
- Report missing/unavailable definitions and explicitly declared dependency/compatibility issues only.
- Do not silently remove selections, infer dependency rules, introduce a compatibility matrix, execute agents/skills, install templates, or generate project files.
- Add unit, integration, authorization, persistence, cache, and synchronization failure tests.

## 7. Agreed milestone boundary

Included:

- Central library initialization/access and explicit sync.
- Agent/skill discovery, metadata parsing, diagnostics and domain grouping.
- Per-project agent/skill selection and persistence.
- Configuration validation.
- Backend tests and API documentation.
- Frontend browsing/selection/validation UI when the backend contract is stable.

Explicitly deferred:

- Agent execution.
- Skill execution.
- AI model/provider configuration.
- Runtime installation.
- Project configuration generation.
- Installing `AGENTS.md` / `CLAUDE.md` (the templates are only verified in this milestone).
- VS Code integration for the next configuration stage.

## 8. Handoff message for teammate

> I reviewed `suve2005/one` on `main` and the current `personal-agent-toolkit` on its `main`. The product is `one`; the toolkit is an external source library that the app will clone into `~/.ai-workspace/library/personal-agent-toolkit/`, not vendor into the product repo.
>
> The toolkit currently has 8 canonical agent Markdown files, 54 `SKILL.md` files across 18 numbered domain folders, and the required `templates/AGENTS.md` and `templates/CLAUDE.md`. The canonical agent files do not use YAML frontmatter; skill frontmatter generally provides only `name` and `description`. `.claude/agents` and `.claude/skills` are adapters/symlinks and must not be treated as duplicate catalog content. Dependency/compatibility fields are not established as a structured format, so we should parse only explicitly declared metadata and not invent a format.
>
> Before building discovery endpoints, the product's Phase 1 foundation needs reconciliation: the Phase 1 Alembic schema uses UUIDs and ownership/connection foreign keys, while committed ORM models and services still use integer IDs and legacy columns. We should fix ORM/auth/project/clone contracts and ownership together first, using additive migrations only. Then implement first-use-only library clone, explicit sync, commit/last-sync tracking, safe failure handling, and cache invalidation after successful updates. After that, build read-only discovery, then project selections, then validation. `is_selected` is removed; a selection row represents a selected item. `LibrarySync` is library-level, not project-level.
>
> I will work on a separate branch in `suve2005/one`: `feature/agent-skill-discovery-foundation`. No changes are proposed to the toolkit repository in this branch. The `AGENTS.md` and `CLAUDE.md` templates are not selectable and must not be installed in this milestone. Agent/skill execution, model configuration, runtime installation, project file generation and VS Code integration remain out of scope.
>
> Previously verified in my current local checkout: PostgreSQL starts and accepts `SELECT 1`; Vite starts; FastAPI starts; Swagger loads; `/health` and `/api/auth/github-url` work. GitHub OAuth identity, full project/clone flow and complete integration tests remain intentionally unverified until the app implementation is complete. Do not repeat the startup fixes already recorded in the project status log; first check whether they are present in the branch.

## 9. Next immediate action

Create the separate product clone and branch. Then inspect its local diff/status and run a static comparison against the UUID Phase 1 migration before editing. The first code task is **Phase 1 ORM/auth/project compatibility**, not the discovery routes.


## Status supersession notice — November 28, 2026

This document records the original discovery-milestone planning baseline. Its proposed implementation sequence and statements that Phase 1 ORM/auth compatibility is still pending are historical, not current task instructions.

For current implementation status, completed slices, API surface, security constraints and remaining verification work, consult the repository-root `IMPLEMENTATION_HANDOFF.md`.

Do not repeat already implemented Phase 1, library, catalog, selection or validation work without first inspecting the current branch and working tree.
