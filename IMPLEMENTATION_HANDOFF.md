## Current implementation status - November 28, 2026

# AI Engineering Workspace — Implementation Handoff

> Living implementation notes for agents continuing work on this repository.
> Read this before modifying the backend.

## 1. Repository boundaries

- Product repository: `suve2005/one`.
- External source library: `suve2005/personal-agent-toolkit`.
- The toolkit is the canonical source for agent, skill, and template definitions.
- Never copy the toolkit into this repository or maintain a second editable copy.
- Toolkit operations must work on the user's local filesystem.

## 2. Implementation source of truth

Follow these documents:

- `AI_Workspace_next_milestone_handoff.md`
- `backend/DB/POST_MERGE_COMPATIBILITY.md`
- `backend/DB/README.md`
- `docs/project_brief.md`
- `docs/architecture-decision.md`

The Phase 1 Alembic migration defines the existing database contract.
Do not rewrite an already-applied migration to accommodate application code.
Use additive migrations for future schema changes.

## 3. Current implementation work — Slice 1

The backend is being reconciled with the Phase 1 PostgreSQL schema.

### Database models

The intended model structure is:

- `User`: UUID primary key, display name, email and timestamps.
- `GitHubConnection`: UUID primary key, UUID user foreign key, GitHub account ID, username and credential reference.
- `Project`: UUID primary key, UUID user foreign key, optional GitHub connection foreign key, repository metadata and local path.
- `CloneJob`: UUID primary key, UUID project foreign key, status, progress, current step and timestamps.

Do not reintroduce legacy database fields such as integer IDs, `deleted_at`,
`is_cloned`, `clone_in_progress`, or clone-job `branch`.

### Authentication

- GitHub OAuth creates or updates a local application user.
- GitHub accounts are stored in `github_connections`.
- The browser receives an HTTP-only application session cookie.
- Normal authenticated requests resolve the local user from that session.
- GitHub access tokens must never be stored in PostgreSQL or frontend code.
- `credential_ref` points to a credential held by the operating system credential store.
- Use the credential-store service instead of passing GitHub tokens through API URLs.

### Project management

- Project IDs are UUIDs.
- Project operations must be scoped to the authenticated user.
- Never trust a client-supplied owner or user ID.
- Project deletion removes the database record and related clone-job records.
- Deleting a project record must not silently delete its local repository directory.

### Cloning

- The frontend request uses `repository_id`, `repository_full_name`,
  `destination`, and `folder_name`.
- Projects and clone jobs are created before the clone operation runs.
- Clone jobs use the Phase 1 status values:
  `pending`, `cloning`, `completed`, `failed`, and `cancelled`.
- Clone status and progress requests must enforce project ownership.
- Private repository credentials must not appear in clone URLs, command
  arguments, API responses, or logs.

## 4. Toolkit library — Slice 2

Canonical local location:

- Windows: `%USERPROFILE%\.ai-workspace\library\personal-agent-toolkit\`
- macOS/Linux: `~/.ai-workspace/library/personal-agent-toolkit/`

Required behavior:

- Clone the toolkit on first use if it does not exist.
- Reuse the existing local clone on subsequent starts.
- Never automatically pull updates at application startup.
- Provide an explicit authenticated synchronization operation.
- Verify the local Git repository and its configured origin.
- Track the current commit and last successful sync time in a library-level
  `LibrarySync` record.
- Preserve the last known-good checkout if synchronization fails.
- Prevent concurrent sync operations.
- Invalidate the catalog cache only after a successful update.
- Do not expose raw filesystem paths or Git credentials through the API.

Expected API operations:

- `GET /api/library/status`
- `POST /api/library/initialize`
- `POST /api/library/sync`

## 5. Discovery — Slice 3

Read only canonical toolkit locations:

- `agents/`
- `skills/`

Do not count `.claude/agents/` or `.claude/skills/` as separate catalog items.

Current canonical toolkit structure:

- 8 agent Markdown files.
- 54 `SKILL.md` files across 18 numbered domain directories.
- `templates/AGENTS.md` and `templates/CLAUDE.md` are compulsory templates,
  not selectable agents or skills.

Metadata parsing rules:

- Agent definitions are Markdown documents with headings and sections.
  They are not assumed to have YAML frontmatter.
- Skill definitions use YAML frontmatter, typically including `name`
  and `description`.
- Parse only metadata that actually exists.
- Optional missing fields must remain empty or null.
- Do not infer dependencies or compatibility from prose.
- Do not count adapter files or symlinks as canonical definitions.
- A malformed definition should produce a diagnostic for that file without
  preventing valid sibling definitions from being discovered.
- Preserve original toolkit Markdown files unchanged.

## 6. Project selections — Slice 4

After project ownership is established, add persistence for:

- Project agent selections.
- Project skill selections.
- Project configuration/version metadata.

Requirements:

- Use UUID project foreign keys with `ON DELETE CASCADE`.
- A row represents a selected item; do not add an `is_selected` column.
- Enforce uniqueness for each project/item combination.
- Agent and skill selections must be independently replaceable.
- Replacing one selection set must not modify the other.
- Use atomic full-set replacement.
- Include configuration-version handling for stale-write detection.
- Store stable IDs and necessary revision/hash/timestamp metadata only.
- Never copy canonical Markdown bodies or descriptions into PostgreSQL.

## 7. Validation — Slice 5

Validation must:

- Compare saved selections against the current catalog.
- Report missing or unavailable definitions.
- Report only explicitly declared dependency or compatibility issues.
- Never silently delete or modify saved selections.
- Never invent dependencies or a compatibility matrix.
- Never execute agents or skills.

## 8. Explicitly deferred

Do not implement these as part of the current milestone:

- Agent execution.
- Skill execution.
- Model/provider configuration.
- Runtime installation.
- Project configuration generation.
- Installing `AGENTS.md` or `CLAUDE.md`.
- VS Code configuration integration.
- Copying toolkit definitions into this repository.

## 9. Development constraints

- Keep changes minimal and limited to required functionality.
- Preserve existing teammate code and unrelated features.
- Do not modify the separate toolkit repository.
- Do not modify `pyproject.toml`, `.python-version`, or `uv.lock`.
- Do not run destructive database operations.
- Do not run migrations against an existing database without checking its state.
- Do not claim functionality is verified before the final verification pass.

## 10. Verification status

The implementation is currently in progress.

The project owner has explicitly deferred all testing, runtime checks,
compatibility audits, and database migration checks until all implementation
slices are complete.

Do not interrupt implementation to start a verification pass.
Record discovered issues for the final integration and repair stage.

Update this document when a slice is completed. Distinguish implemented
functionality from functionality that has actually been verified.

## 11. Slice 2 implementation progress

### Toolkit library management

The following implementation has been added but is not yet verified:

- `backend/app/models/library.py`
  - Adds the library-level `LibrarySync` record.
- `backend/alembic/versions/0002_library_sync.py`
  - Adds the library sync tracking table through an additive migration.
- `backend/app/services/library_service.py`
  - Uses `~/.ai-workspace/library/personal-agent-toolkit/` as the local checkout.
  - Clones the public toolkit repository on first initialization.
  - Reuses an existing valid checkout without automatically pulling.
  - Supports explicit synchronization using a temporary fresh clone.
  - Validates the Git repository and its origin.
  - Retains the previous checkout if synchronization fails.
  - Tracks the current commit and last successful sync time.
  - Prevents concurrent library operations within the running backend process.
- `backend/app/api/library.py`
  - Adds authenticated status, initialize, and sync endpoints.
- `backend/app/main.py`
  - Registers the library router.

### API contract

- `GET /api/library/status`
- `POST /api/library/initialize`
- `POST /api/library/sync`

The API does not expose local filesystem paths or Git credentials.

### Important implementation boundary

Library initialization does not automatically update an existing checkout. Only the explicit sync endpoint updates it.

The discovery catalog, metadata parser, diagnostics, cache, project selections, and configuration validation have not yet been implemented.

### Verification

These changes have not yet been tested or run. Database migrations have not been applied. Verify them during the consolidated final integration and repair stage.


## 12. Slice 3 implementation progress

### Read-only catalog discovery

Implemented, pending consolidated verification:

- `backend/app/services/discovery_service.py`
  - Scans only canonical `agents/*.md` and `skills/**/SKILL.md`.
  - Excludes `.claude/` adapters and symlinks.
  - Extracts agent titles and level-two Markdown sections.
  - Reads skill YAML frontmatter with PyYAML.
  - Uses path-derived IDs rather than display-name-derived IDs.
  - Groups skills by their numbered top-level domain directory.
  - Includes empty skill domains.
  - Reports unreadable or malformed definitions without stopping sibling discovery.
  - Provides an in-memory catalog cache.
  - Computes a deterministic SHA-256 catalog revision from canonical file paths and contents.
  - Reports the toolkit Git commit separately from the catalog revision.

- `backend/app/schemas/catalog.py`
  - Defines list, detail, domain, and diagnostic response schemas.

- `backend/app/api/catalog.py`
  - Adds authenticated read-only discovery endpoints.

- `backend/app/main.py`
  - Registers the catalog router.

- `backend/app/services/library_service.py`
  - Invalidates the catalog cache after successful initial clone and explicit sync.

### Discovery endpoints

- `GET /api/agents`
- `GET /api/agents/{agent_id}`
- `GET /api/skills`
- `GET /api/skills/domains`
- `GET /api/skills/{skill_id}`
- `GET /api/catalog/diagnostics`

Skill list endpoint accepts an optional `domain` query parameter.

### Identifier convention

Agent IDs are paths relative to the canonical `agents/` directory without the `.md` suffix.

Skill IDs are paths relative to the canonical `skills/` directory, using the directory containing `SKILL.md`.

These IDs are path-derived. Renaming a canonical directory or agent file changes its ID. Do not silently convert them to display-name slugs.

### Verification

Implementation only; no discovery tests, API checks, or runtime checks have been run. Verify during the consolidated final integration stage.

## 13. Slice 4 implementation progress

### Project selections and configuration versioning

Implemented, pending consolidated verification:

- `backend/app/models/selections.py`
  - Adds `ProjectConfiguration`, `ProjectAgentSelection`, and `ProjectSkillSelection`.
  - Selection rows store stable toolkit IDs and sort order.
  - Unique constraints prevent duplicate selected IDs within a project.
  - Project foreign keys cascade on project deletion.
  - No `is_selected` column is used.

- `backend/alembic/versions/0003_project_selections.py`
  - Adds the three selection/configuration tables.
  - Follows the library migration `0002_library_sync`.
  - Does not modify earlier migrations.

- `backend/app/schemas/selections.py`
  - Defines full-set replacement requests and selection responses.
  - Allows an empty list to clear one selection type.
  - Rejects duplicate and invalid IDs.

- `backend/app/services/selection_service.py`
  - Enforces project ownership.
  - Uses a shared configuration version.
  - Locks the configuration row during replacement.
  - Replaces agent and skill selections independently.
  - Uses atomic database transactions.
  - Rejects stale updates with a version conflict.

- `backend/app/api/selections.py`
  - Adds authenticated read and replace endpoints.
- `backend/app/main.py`
  - Registers the selection router.

### Selection API

- `GET /api/projects/{project_id}/selections/agents`
- `PUT /api/projects/{project_id}/selections/agents`
- `GET /api/projects/{project_id}/selections/skills`
- `PUT /api/projects/{project_id}/selections/skills`

Replacement request:

    {
      "item_ids": [
        "architect",
        "coder"
      ],
      "expected_version": 1
    }

The response returns the selected IDs, the new configuration version, and
the configuration update timestamp.

Agent and skill selections share the configuration version but are stored
and replaced independently. A replacement of one set never deletes the
other set.

Selection IDs are not checked against the current toolkit catalog during
replacement. The validation stage reports missing or unavailable definitions
without silently changing stored selections.

### Verification

Implementation only. No tests, migrations, or runtime checks have been run.
All verification remains deferred to the final integration and repair stage.

## Slice 5 — Project configuration validation

### Implemented scope

Added a read-only configuration validation endpoint:

- `GET /api/projects/{project_id}/configuration/validation`

The endpoint:

- Checks that the project belongs to the authenticated user.
- Reads the project's saved agent and skill selections.
- Compares saved IDs against the current toolkit catalog.
- Reports selected agents and skills that are no longer available.
- Checks explicitly declared metadata requirements.
- Checks explicitly declared metadata incompatibilities.
- Returns the catalog revision and saved configuration version.

### Validation behavior

Validation does not modify project configuration or selection rows.

It does not silently remove unavailable selections, change selection order, or create a configuration record.

If a project has no configuration record, the returned configuration version is `0`.

Only explicit catalog metadata is considered for dependency and compatibility validation.

Currently recognized metadata keys:

- `requires`: one catalog item ID or a list of catalog item IDs that must also be selected.
- `incompatible_with`: one catalog item ID or a list of catalog item IDs that must not be selected alongside the declaring item.

Descriptions, Markdown prose, inferred relationships, and undeclared compatibility assumptions are not validation rules.

### Deferred

- Executing selected agents or skills.
- Installing or generating toolkit files.
- Automatically fixing invalid selections.
- Inferring dependencies or compatibility.
- Frontend configuration and validation UI.

### Verification status

Implementation added, but runtime verification remains deferred until all feature slices are complete.


# Current implementation status — November 28, 2026

## Product repository

- Repository: `suve2005/one`
- Working branch: `phase2`
- Toolkit repository: `suve2005/personal-agent-toolkit`
- The toolkit remains a separate canonical repository. Do not vendor its source into this product.

## Implemented backend slices

The following implementation slices have been added to the `phase2` branch:

1. Phase 1 UUID-based ORM, authentication, project and clone integration.
2. Toolkit library initialization and explicit synchronization.
3. Agent and skill catalog discovery and diagnostics.
4. Project agent and skill selections with configuration versioning.
5. Read-only project configuration validation.

The implementation includes corresponding API routers, schemas, services, models and Alembic migrations.

## Current API surface

- Authentication: `/api/auth`
- GitHub integration: `/api/github`
- Projects: `/api/projects`
- Clone operations: `/api/clone`
- Toolkit library: `/api/library`
- Agent and skill catalog: `/api/agents`, `/api/skills`
- Project selections: `/api/projects/{project_id}/selections/agents` and `/api/projects/{project_id}/selections/skills`
- Configuration validation: `/api/projects/{project_id}/configuration/validation`

## Important implementation constraints

- Use UUIDs for local users, projects and clone jobs in accordance with the Phase 1 schema.
- Enforce authenticated project ownership in project-specific operations.
- GitHub OAuth credentials belong in the operating-system credential store, not PostgreSQL or frontend storage.
- The toolkit is cloned into the user's `.ai-workspace/library/personal-agent-toolkit` directory.
- Never automatically pull the toolkit during application startup.
- Toolkit synchronization is explicit and must preserve the last known-good checkout on failure.
- Catalog discovery reads canonical `agents/` and `skills/` definitions only.
- A selection row represents a selected item; do not introduce an `is_selected` flag.
- Agent and skill selections are replaced independently.
- Configuration validation must not mutate saved selections.
- Never infer dependencies or compatibility from Markdown prose.
- Do not execute agents or skills, install templates, generate project files, or implement frontend functionality as part of this backend milestone.

## Security notes

- Application session tokens use a dedicated `SESSION_SECRET_KEY`, not the database password.
- Session tokens have a 24-hour expiration.
- Never commit `.env`, GitHub credentials, or the session signing secret.
- OAuth state must be signed and validated as a one-time value.

## Verification status

Feature implementation and static integration repairs are in progress.

Do not claim the complete implementation is verified until the consolidated verification pass has been completed.

The remaining work is:

1. Complete the static integration audit.
2. Inspect the complete Git diff and migration chain.
3. Run focused backend tests.
4. Verify application startup and API behavior.
5. Verify migrations against the intended database only after inspecting its current revision and schema.
6. Update this section with actual verification results.

Do not repeat completed feature slices or overwrite unrelated work.
