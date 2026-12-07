# Stage 1 — Core Schema Integration

- **Workstream:** Ledger
- **Base branch:** `ledger`
- **Base commit:** `9bf7bdf73432ea22c1a88c81186c6a8b21e83ab4` (`docs`)
- **Status:** Implementation package prepared; PostgreSQL application/tests intentionally deferred
- **Architecture baseline:** Vash v0.6

## Objective

Complete the core Vash persistence foundation inside the existing application. Reuse existing application identities and keep the Ledger as the only structured source of truth. This package adds the supporting schema needed before Stage 2 Recorder implementation; it does not implement event ingestion or workflow decisions.

## Existing application identity mapping

| Existing application object | Vash mapping | Rule |
|---|---|---|
| `public.users.id` (`UUID`) | `vash.work_requests.user_id` | Direct foreign key; do not create a second user table. |
| `public.projects.id` (`UUID`) | `vash.work_requests.project_id`, `vash.work_items.project_id`, and `vash.ledger_events.project_id` | Direct UUID reference; historical event references use `RESTRICT`, not cascade deletion. |
| `public.agents.id` (`UUID`) | `vash.agent_definitions.source_agent_id` | Optional source link to the existing agent-catalogue row. Vash still stores its versioned role/policy snapshot; it does not copy the full agent prompt into the Ledger. |
| `public.project_agent_selections.agent_id` (`TEXT`) | No direct foreign key | This is a project selection/preference record, not the Vash execution identity. O assigns a specific Vash `agent_definition_id` to a run. |
| `public.engine_profiles.id` (`UUID`) | `vash.model_configurations.source_engine_profile_id` | Optional source link. Vash `model_configurations` preserve the execution-time model/runtime identity and fingerprint independently of the mutable UI profile. |
| `public.provider_credentials` | No credential copy in Vash | Secrets remain in the existing credential subsystem. Vash model configuration snapshots must contain non-secret execution settings only. |

`profile_scope_id` remains a Vash-owned opaque scope key. It is deliberately not cast from a project UUID: model profiles are global to the Vash installation/team, while project context and work are project-scoped. The application integration must supply the configured Vash scope key consistently.

## Table boundary for Stage 1

### Already present in migration `0008_vash_core`

- `work_requests`
- `work_items`
- `task_revisions`
- `task_dependencies`
- `execution_cycles`
- `agent_definitions`
- `model_configurations`
- `agent_runs`
- `model_segments`
- `work_item_leases`
- `actions`
- `action_attempts`

### Added by migration `0009_vash_foundation`

- `producer_registry`
- `producer_event_permissions`
- `resource_pools`
- `model_resource_pools`
- `resource_reservations`
- `event_stream_counters`
- `ledger_events`
- `model_tier_assessments`

This gives Stage 1 a 20-table foundation. `quota_forecasts`, Orchestrator decisions, workspace evidence, verification, findings, evidence packets, project context, model profiles, predictions and integrity checkpoints remain in their later roadmap stages.

## Stage 1 repository/service boundary

`backend/app/repositories/vash.py` contains persistence-only accessors. It flushes rows to obtain generated identifiers but never commits; transaction ownership remains with the caller. It exposes query/create access for the core persisted entities and does not expose a Ledger-event insertion method.

`backend/app/services/vash_core_service.py` is a thin query façade. It does not perform planning, allocation, scheduling, assignment, retry, trust, verification or any owner-defined algorithm.

The Orchestrator-facing shared contract is intentionally not frozen by this package. The two workstream owners must agree that contract before their modules integrate.

## Explicitly deferred to Stage 2

- Recorder API/ingestion route.
- Authenticated producer resolution and producer permission enforcement at the request boundary.
- Assignment of trust class, assurance grade and fencing requirements by the trusted Recorder.
- Event envelope construction and schema-version handling.
- Idempotent event submission behavior.
- Commit-ordered cursor allocation and transaction/locking implementation.
- Canonical serialization and event hash construction.
- Append-only triggers/permissions and post-commit notification handling.
- Durable reconnect/backfill behavior.

The Stage 1 migration creates the storage structures only. No SQL trigger or direct worker write path is added here.

## Explicitly excluded future-stage structures

- Stage 5: file changes, workspace snapshots, verification runs, findings.
- Stage 6: Reader projections, evidence packets and claim/citation validation.
- Stage 7: `orchestrator_decisions` and decision receipts.
- Stage 8: model profile observations, global profile snapshots and predictions.
- Stage 9: quota forecasts and Supervisor/frontend read integration.
- Stage 10: signed external integrity checkpoints and privilege hardening.

## Acceptance criteria

- [ ] Migration `0009_vash_foundation` upgrades after `0008_vash_core` on an isolated PostgreSQL database.
- [ ] Existing app user/project/agent/engine-profile identities are reused through the documented links.
- [ ] New ORM models are registered for PostgreSQL without breaking SQLite unit-test imports.
- [ ] Repository methods do not commit or implement workflow decisions.
- [ ] Recorder writes remain unavailable outside the future Stage 2 Recorder.
- [ ] PostgreSQL schema/migration tests pass and existing application regressions pass.

## Verification state

No database migration or PostgreSQL tests were run while preparing this package, per the current instruction to defer those checks. The package is therefore **prepared, not verified**. Do not mark Stage 1 complete until the acceptance checks are executed and recorded.
