Hey, here's a handoff of the work currently on our shared `ledger` branch since the merge.

**Branch:** `ledger`  
**Latest commit:** `66cd7db` — `01: add ledger tables total: 20`

This covers the implementation changes, excluding documentation.

## 1. Existing application and database integration

The branch now includes several changes to integrate the new functionality with the existing application:

- Added the `is_active` field to the existing user model through a database migration.
- Added project-selection timestamp support.
- Consolidated the existing Alembic migration heads through a merge migration.
- Updated authentication, security, dependencies and application initialization.
- Updated existing agent, discovery, skill and project-integration services to accommodate the changes.

Existing users, projects, agents and credentials continue to belong to the original application rather than being duplicated for Vash.

## 2. AI engine and model configuration system

The branch contains a substantial engine configuration implementation.

**Backend additions:**
- `backend/app/models/engine.py`
- `backend/app/schemas/engine.py`
- `backend/app/api/engine.py`
- `backend/app/services/engine_service.py`
- `backend/app/services/engine_connection.py`
- `backend/app/services/engine_credentials.py`
- `backend/app/services/engine_providers.py`

This includes:
- Provider credential management.
- Engine/model profiles.
- Project-level engine configuration.
- Agent-to-engine assignments.
- Provider integration and connection handling.
- Model configuration and related API endpoints.

There are also associated frontend changes in `frontend/src/Engine.jsx`, `frontend/src/api.js` and `frontend/src/styles.css`.

The existing engine system is important for Vash because Vash should reference the application's model/provider identities instead of creating a completely separate configuration system.

## 3. Initial Vash core schema

Added migration:

`0008_vash_core_work_execution.py`

This establishes the initial 12 Vash tables:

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

These establish the database structures for work requests, task organisation, versioned agent/model definitions and execution records.

The Action and Attempt distinction is represented in the schema: a logical action is separate from its physical execution attempt.

## 4. Supporting Vash foundation — latest work

Added migration:

`0009_vash_supporting_foundation.py`

This extends the Vash schema from 12 to 20 tables.

The eight additional tables are:

- `producer_registry`
- `producer_event_permissions`
- `resource_pools`
- `model_resource_pools`
- `resource_reservations`
- `event_stream_counters`
- `ledger_events`
- `model_tier_assessments`

Also added:
- `backend/app/models/vash_foundation.py`
- `backend/app/repositories/vash.py`
- `backend/app/services/vash_core_service.py`

The supporting models provide the storage structures for producer identity, permissions, resource pools, reservations, event records and model capability assessments.

The existing Vash definitions were also linked to the application catalogue:
- `agent_definitions.source_agent_id` references the existing application agent.
- `model_configurations.source_engine_profile_id` references the existing engine profile.

These are optional source links; Vash retains its own execution-time snapshots.

## 5. PostgreSQL testing infrastructure

The branch also includes a dedicated PostgreSQL integration-testing setup:

- PostgreSQL fixtures and database isolation.
- A dedicated integration-test database.
- Migration revision checks.
- Tests for authentication, projects, database integrity, selections and project integrations.
- Vash core schema tests.
- New Stage 1 foundation schema tests.

This gives us a separate way to verify actual PostgreSQL behaviour instead of relying only on SQLite unit tests.

## 6. Current implementation boundaries

The Ledger currently has the schema and basic persistence foundation, but it does not yet have the Stage 2 Recorder implementation.

Specifically, there is currently no completed:
- Event ingestion API.
- Producer authentication/permission enforcement at the Recorder boundary.
- Event submission contract.
- Idempotent event processing.
- Commit-ordered stream sequence handling.
- Canonical event serialization and hash-chain implementation.
- Append-only enforcement and notification handling.

The `ledger_events` table exists, but event writes are deliberately not exposed through the repository.

I have also deliberately avoided implementing workflow allocation, scheduling or other deterministic Orchestrator behaviour. Those decisions remain with the respective owners.

## 7. Current status and next work

The latest Stage 1 implementation has been pushed, but migration and PostgreSQL verification are still outstanding.

One known integration issue: `backend/tests/postgres/conftest.py` still expects `0008_vash_core`. It needs to be updated to recognise `0009_vash_foundation` before the integration tests can run against the new head.

The next major Ledger stage is Stage 2: Recorder and durable event contract.

Before implementing it, we need to agree on the shared event catalogue, event fields, producer requirements and submission contract between Orchestrator and Ledger.


## 6. Stage 2 — Recorder implementation progress

### S2.1 — Event Contract and Producer Validation

**Status: Implemented; independent review pending.**

Added the initial event contract and Recorder validation foundation.

New files:
- `backend/app/schemas/vash_events.py`
- `backend/app/services/vash_recorder.py`
- `backend/tests/test_vash_event_contract.py`
- `backend/tests/test_vash_recorder_validation.py`

Modified:
- `backend/app/repositories/vash.py`

Reported capabilities:

- Versioned event submission contract.
- Strict validation of event structure, event types, timestamps and payloads.
- Rejection of caller-supplied Recorder-controlled fields.
- Separation of authenticated producer identity from original information source.
- Producer resolution through `producer_registry`.
- Producer permission enforcement through `producer_event_permissions`.
- Dot-delimited event permission prefix matching.
- Trust class, assurance grade and fencing requirements resolved from registered permissions.
- Project stream resolution using `project:<project_uuid>`.
- Validation of project and related Vash record references.

Reported tests:
- Focused S2.1 tests: 70 passed, 2 warnings.
- Broader SQLite suite: 332 passed, 1 skipped, 55 errors.

The broader-suite errors were reported in existing test areas involving PostgreSQL-specific model registration and SQLite fixtures. Their causes remain subject to independent verification.

No migrations, public ingestion endpoints, event persistence, sequence allocation, hashing, idempotency implementation, notifications or Orchestrator changes were reported.

### Outstanding issue

Project-to-profile-scope consistency remains unresolved. The implementation uses the resolved producer registry's `profile_scope_id` rather than inventing a default. This must be reconciled with the intended project/profile ownership model before it becomes a persisted event invariant.

### Next work

Continue with Stage 2 hashing and deterministic event representation, followed by transactional Recorder persistence, sequencing and idempotency.

Do not begin Stage 3 Action/Attempt lifecycle implementation until Stage 2 is completed and verified.