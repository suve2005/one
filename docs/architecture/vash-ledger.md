# Vash Ledger — Architecture and Implementation Reference

**Status:** Stage 1 foundation, Stage 2 Recorder, and Stage 3 Packages A and B (Action/Attempt lifecycle, execution ownership, leases and fencing) are present on the `ledger` branch.  
**Scope:** Current Vash database foundation, the S2.1–S2.4 Recorder contract, the Package A lifecycle contract, and the Package B lease/authority contract.  
**Last reviewed against repository:** 2026-12-15.

This is the maintained technical reference for agents and developers working on Vash Ledger. It records the current contracts, implementation boundaries, source locations, migrations, and verification entry points. It is not a replacement for reading the relevant source and tests before changing them.

## 1. How to use this document

Before changing Ledger code:

1. Read this reference and the current status in [`../handoff.md`](../handoff.md).
2. Read the relevant implementation and its focused tests before editing.
3. Treat the ORM models and Alembic migrations as the database implementation evidence; treat tests as executable examples of behavior.
4. If code, migration, tests, and this document disagree, report the discrepancy and establish the current intended contract before changing behavior. Do not silently choose one.
5. Update this reference and the handoff when an accepted contract, implementation location, migration, or known limitation changes.

The repository's top-level `.agents/skills/documentation-and-adrs/SKILL.md` describes the documentation conventions. `.agents/skills/context-engineering/SKILL.md` describes how agents should load focused context rather than re-discovering the whole repository.

## 2. Architectural role and boundaries

Vash Ledger is the durable structured history and evidence layer for Vash. It records what happened, which registered producer submitted it, what trusted provenance applies, and how events relate to the project's work records.

The Ledger is not a second Orchestrator. **O remains responsible for workflow decisions, task allocation, worker roles, and model assignment.** The Ledger stores validated facts and provides dependable history for O and later consumers.

The implementation extends the existing application:

- PostgreSQL schema: `vash`.
- Existing application projects, agents, engine profiles, and credentials remain owned by the existing application.
- Vash stores execution-time definitions/snapshots and optional links back to existing catalogue records.
- V1 has one event stream per project. Its identifier is `project:<project_uuid>`.
- The persisted `ledger_events` table is authoritative. PostgreSQL notifications are only wake-up signals.

### 2.1 Stage numbering used by this repository

Use the following numbering consistently. The earlier roadmap draft counted the initial audit as Stage 1 and consequently shifted the later labels by one; that numbering is replaced by [`../roadmap.md`](../roadmap.md).

| Stage | Responsibility | Current state |
|---|---|---|
| Stage 0 | Current-state and capability audit | Completed as the initial baseline |
| Stage 1 | Core schema integration and supporting foundation | Implemented in migrations `0008` and `0009` |
| Stage 2 | Recorder and durable event contract | S2.1–S2.4 implemented; see this document |
| Stage 3 | Action/Attempt lifecycle, leases, fencing, and uncertain-outcome recovery | Packages A (lifecycle) and B (execution ownership, leases, fencing) implemented and verified together; runtime adapters and remaining recovery work are later stages |
| Stage 4 | Runtime adapter | Later |
| Stage 5 | Workspace evidence and verification | Later |
| Stage 6 | Reader and evidence packets | Later; S2.4 only provides a small internal forward-replay primitive |
| Stage 7 | O allocation integration | Later |
| Stage 8 | Profiler | Later |
| Stage 9 | Supervisor, quota, and UI integration | Later |
| Stage 10 | Integrity hardening and operational safeguards | Later |

The `actions` and `action_attempts` tables have a guarded lifecycle service (Stage 3 Package A). Execution ownership now lives in the Stage 3 Package B `execution_leases` and `execution_lease_domains` tables; the legacy `work_item_leases` table keeps its Stage 1 shape and is deliberately unused by the lease service.

## 3. Documentation map

The Vash architecture reference is split by responsibility. This file keeps the overview, the Stage 1 schema
foundation, the migration sequence, the source map and the verification entry points.

- [`vash-recorder.md`](vash-recorder.md) — Stage 2 Recorder contract (event submission, canonical hashing,
  transactional persistence, idempotency, append-only protection and notifications).
- [`vash-lifecycle.md`](vash-lifecycle.md) — Stage 3 Package A Action/Attempt lifecycle contract (operations,
  guards, status projection and transaction/concurrency model).
- [`vash-execution.md`](vash-execution.md) — Stage 3 Package B execution ownership contract (workspace identity,
  write scopes, lease modes, acquisition/renewal/release/expiry, internal execution authority and fencing
  integration).

## 4. Stage 1 — Core schema foundation

### 4.1 Core execution schema (`0008_vash_core`)

Migration: `backend/alembic/versions/0008_vash_core_work_execution.py`.

It creates the initial 12 Vash tables:

- `vash.work_requests`
- `vash.work_items`
- `vash.task_revisions`
- `vash.task_dependencies`
- `vash.execution_cycles`
- `vash.agent_definitions`
- `vash.model_configurations`
- `vash.agent_runs`
- `vash.model_segments`
- `vash.work_item_leases`
- `vash.actions`
- `vash.action_attempts`

These tables establish the data model for work requests, task decomposition and revisions, execution cycles, agent/model snapshots, leases, logical Actions, and physical Attempts.

### 4.2 Supporting foundation (`0009_vash_foundation`)

Migration: `backend/alembic/versions/0009_vash_supporting_foundation.py`.

It adds eight tables:

- `vash.producer_registry`
- `vash.producer_event_permissions`
- `vash.resource_pools`
- `vash.model_resource_pools`
- `vash.resource_reservations`
- `vash.event_stream_counters`
- `vash.ledger_events`
- `vash.model_tier_assessments`

Relevant model files:

- `backend/app/models/vash_structure.py` — core structure models (work requests, work items, task revisions and dependencies, execution cycles, agent definitions, model configurations and agent runs).
- `backend/app/models/vash_execution.py` — execution and lease models (work item leases, execution lease domains and leases, logical Actions and physical Attempts).
- `backend/app/models/vash.py` — compatibility facade re-exporting the model classes above.
- `backend/app/models/vash_foundation.py` — producer, resource, stream, ledger-event, and assessment models.

`agent_definitions.source_agent_id` and `model_configurations.source_engine_profile_id` are optional links to the existing application catalogue. Vash keeps its own execution-time snapshots rather than duplicating the existing application identities.

## 5. Migration sequence

The Vash-specific migration chain on the inspected `ledger` branch is:

| Revision | File | Purpose |
|---|---|---|
| `0008_vash_core` | `0008_vash_core_work_execution.py` | Initial 12 core work/execution tables |
| `0009_vash_foundation` | `0009_vash_supporting_foundation.py` | Eight supporting producer/resource/ledger tables |
| `0010_vash_producer_instances` | `0010_vash_producer_instances.py` | Producer installations and persisted original-source fields |
| `0011_vash_producer_perm_checks` | `0011_vash_producer_perm_checks.py` | Adds trust-class and assurance-grade checks omitted from the prior migration |
| `0012_vash_event_hardening` | `0012_vash_event_hardening.py` | Append-only and post-commit notification triggers |
| `0013_vash_execution_leases` | `0013_vash_execution_leases.py` | Additive execution-lease domains and leases for Stage 3 Package B |

The inspected migration head is `0013_vash_execution_leases`. Always verify the local branch's Alembic heads/current revision before running migrations; do not infer the local development database revision from this document.

## 6. Source map

| Concern | Main implementation (current line anchors) | Focused tests |
|---|---|---|
| Event input schema | `backend/app/schemas/vash_events.py` — `EventSubmission` (L101), `EventOriginalSource` (L77) | `backend/tests/test_vash_event_contract.py` |
| Producer validation | `backend/app/services/vash_recorder.py` — `ProducerContext` (L142), `validate()` (L315), producer/instance/permission resolution (`_resolve_producer()` L423, `_resolve_producer_instance()` L453, `_resolve_permission()` L491) | `backend/tests/test_vash_recorder_validation.py` |
| Canonical JSON and event hash | `backend/app/services/vash_event_hashing.py` — `CanonicalLedgerEvent` (L161), `canonicalize_json()` (L223), `canonical_event_document()` (L233), `compute_event_hash()` (L322), `verify_event_hash()` (L351) | `backend/tests/test_vash_event_hashing.py` |
| Strict raw payload validation | `EventSubmission._validate_payload_is_canonical_json()` in `backend/app/schemas/vash_events.py` (L213) | `backend/tests/test_vash_payload_validation.py` |
| Event persistence and idempotency | `RecorderValidationService.append_event()` (L1033), `append_event_in_transaction()` (L1082), `_insert_event()` (L1105), `_is_idempotency_unique_violation()` (L274), `_content_matches()` (L1202), `_canonical_event()` (L1229) in `backend/app/services/vash_recorder.py` | `backend/tests/postgres/test_vash_recorder_persistence.py` |
| Ledger repository operations | `backend/app/repositories/vash.py` — idempotency lookup (L363), insert (L383), forward query (L386), counter read/create/lock/advance (L410–460) | PostgreSQL Recorder/event-stream tests |
| Action/Attempt lifecycle | `backend/app/services/vash_action_lifecycle.py` — `ActionLifecycleError` (L176), `ActionLifecycleService` (L270), `create_action()` (L288), `abandon_action()` (L414), `request_attempt()` (L481), `start_attempt()` (L573), `record_outcome()` (L626), `reconcile_attempt()` (L831) | `backend/tests/postgres/test_vash_action_lifecycle.py` |
| Lifecycle repository helpers | `backend/app/repositories/vash.py` — `find_action_by_logical_key()` (L211), `lock_action()` (L230), `lock_action_attempt()` (L254), `list_action_attempts()` (L267), `get_latest_action_attempt()` (L275) | PostgreSQL lifecycle tests |
| Event and producer models | `backend/app/models/vash_foundation.py` — producer models (L32–157), stream counter (L297), ledger event (L314) | `backend/tests/postgres/test_vash_foundation_schema.py` |
| Core structure models | `backend/app/models/vash_structure.py` — work requests, work items, task revisions and dependencies, execution cycles, agent definitions, model configurations, agent runs | `backend/tests/postgres/test_vash_schema.py` |
| Execution and lease models | `backend/app/models/vash_execution.py` — work item leases, execution lease domains and leases, `Action`, `ActionAttempt` | `backend/tests/postgres/test_vash_schema.py` |
| Execution leases | `backend/app/services/vash_lease.py` — `LeaseService`, `LeaseGrant`, `LeaseError` | `backend/tests/postgres/test_vash_execution_lease.py` |
| Internal execution authority | `backend/app/services/vash_authority.py` — `ExecutionAuthority`, `AuthorityValidationError`, `lock_valid_authority()` | `backend/tests/postgres/test_vash_execution_lease.py` |
| Write-scope contract | `backend/app/services/vash_workspace_scope.py` — `WorkspaceScope`, `parse_write_scope()` | `backend/tests/test_vash_workspace_scope.py`, `backend/tests/postgres/test_vash_execution_lease.py` |
| Notification decoding and replay | `backend/app/services/vash_event_stream.py` — channel (L27), payload decoder (L43), `LedgerEventStream` (L87), `current_position()` (L97), `read_after()` (L109) | `backend/tests/postgres/test_vash_event_stream.py` |
| Database trigger functions | `backend/alembic/versions/0012_vash_event_hardening.py` | `backend/tests/postgres/test_vash_event_stream.py` |

`VashRepository` contains the database access used by the Recorder, event stream and lifecycle service. Important methods include `get_producer()`, `get_producer_instance()`, `list_producer_permissions()`, `find_event_by_idempotency()`, `add_event()`, `ensure_stream_counter()`, `lock_stream_counter()`, `advance_stream_counter()`, `list_events_after()`, `get_stream_counter()`, `find_action_by_logical_key()`, `lock_action()`, `lock_action_attempt()`, `list_action_attempts()`, and `get_latest_action_attempt()`.

## 7. Focused verification

Run commands from the `backend/` directory in PowerShell. Use the isolated test database only for PostgreSQL integration tests.

### Unit/contract suite

```powershell
..\.venv\Scripts\python.exe -m pytest `
  tests/test_vash_event_contract.py `
  tests/test_vash_recorder_validation.py `
  tests/test_vash_event_hashing.py `
  tests/test_vash_payload_validation.py `
  tests/test_vash_workspace_scope.py `
  -q
```

### PostgreSQL Stage 2 suite

```powershell
$env:DB_NAME = 'ai_engineering_workspace_api_test'
..\.venv\Scripts\python.exe -m pytest `
  -c tests/postgres/pytest.ini `
  tests/postgres/test_vash_event_stream.py `
  tests/postgres/test_vash_recorder_persistence.py `
  tests/postgres/test_vash_recorder_contract.py `
  tests/postgres/test_vash_foundation_schema.py `
  tests/postgres/test_vash_schema.py `
  -q --tb=short
```

### PostgreSQL Stage 3 Package A suite

```powershell
$env:DB_NAME = 'ai_engineering_workspace_api_test'
..\.venv\Scripts\python.exe -m pytest `
  -c tests/postgres/pytest.ini `
  tests/postgres/test_vash_action_lifecycle.py `
  -q --tb=short
```

### PostgreSQL Stage 3 Package B suite

```powershell
$env:DB_NAME = 'ai_engineering_workspace_api_test'
..\.venv\Scripts\python.exe -m pytest `
  -c tests/postgres/pytest.ini `
  tests/postgres/test_vash_execution_lease.py `
  tests/postgres/test_vash_action_lifecycle.py `
  -q --tb=short
```

### Migration round-trip (isolated database only)

```powershell
$env:DB_NAME = 'ai_engineering_workspace_api_test'
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m alembic downgrade -1
..\.venv\Scripts\python.exe -m alembic upgrade head
```

### Recorded results

Stage 2 completion and close-out results on the implementation branch:

- Unit/contract suite: **214 passed** (207 original tests plus 7 write-scope contract unit tests).
- Combined focused PostgreSQL suite: **52 passed** (51 Stage 2 tests plus the close-out idempotency-classification regression).
- S2.4 migration downgrade/upgrade round-trip succeeded on `ai_engineering_workspace_api_test`; the event-stream and persistence subset then reported **21 passed**.

Stage 3 Package A verification on 2026-12-15, with PostgreSQL reachable on the isolated test database at revision `0012_vash_event_hardening`:

- Unit/contract suite after the Recorder refactor: **214 passed** (207 original tests plus 7 write-scope contract unit tests).
- New lifecycle PostgreSQL suite: **9 passed**.
- Existing Stage 2 PostgreSQL suite re-run after the Recorder refactor: **52 passed**.
- Combined focused PostgreSQL set (Stage 2 + Package A): **61 passed**.

Stage 3 Package B verification on 2026-12-15, after migrating the isolated test database to `0013_vash_execution_leases`:

- `0013` upgrade → downgrade → upgrade round-trip succeeded on `ai_engineering_workspace_api_test`.
- New execution-lease PostgreSQL suite: **27 passed** (concurrent disjoint scopes in one workspace, concurrent overlapping scopes, concurrent isolated workspaces, idempotent concurrent acquisition for one run, ambiguous-scope conservatism, and lease/release rollback when their Ledger event cannot be validated).
- Package A + Package B verified together: **36 passed** (9 lifecycle + 27 lease tests).
- Vash-focused PostgreSQL set (schema, recorder contract/persistence, lifecycle, leases): **88 passed**.
- Vash unit/contract suite: **214 passed** (207 original Stage 2/3A unit tests plus 7 write-scope contract unit tests).

These results are from the commands above. The broader repository suites have unrelated pre-existing failures and are not the Ledger acceptance gate.

**Database safety:** never run test migrations or PostgreSQL integration tests against the development database `ai_engineering_workspace`. The isolated database is `ai_engineering_workspace_api_test`.

## 8. Known limitations and explicit non-goals

These are intentional boundaries, not undocumented features to fill in independently:

1. **Producer authentication/registration:** no production authentication boundary currently constructs `ProducerContext`; no dedicated producer-instance registration service/API exists. Do not expose event ingestion until this trust boundary is designed and implemented.
2. **Producer-instance database relationship:** `ledger_events.producer_instance_key` is denormalized text. There is no composite foreign key from `(producer_id, producer_instance_key)` to `producer_instances`; the Recorder currently enforces this relationship.
3. **Profile scope:** `profile_scope_id` comes from the trusted producer registry. Project/profile-scope consistency remains unresolved and is not proven by the Recorder.
4. **Fencing:** fenced event types now require a trusted internal `ExecutionAuthority`, validated against the active, unexpired lease with a matching owner/token/workspace/scope. The Recorder injects the token; submissions cannot supply one. A non-fenced event persists a null fencing token. Token enforcement only covers cooperating backend code: there is no filesystem or runtime interception.
5. **Notifications:** PostgreSQL `NOTIFY` is best-effort and not durable. The current code does not implement a long-running subscriber or acknowledgement mechanism.
6. **Append-only scope:** row triggers reject `UPDATE`/`DELETE`, but not `TRUNCATE` or privileged trigger disabling. Stronger role separation and tamper hardening are Stage 10.
7. **Reader/API:** S2.4 adds an internal forward-replay primitive only. Public Reader APIs and evidence packets are later work.
8. **Action/Attempt and leases:** Stage 3 Packages A and B implement the internal lifecycle and execution ownership with atomic Ledger events. The Action row lock remains a short database transaction lock; authority is backed by `execution_leases`.
9. **Ownership is advisory to cooperating code:** the lease service does not intercept filesystem writes, tools or runtimes, and cannot stop an uncooperative process. It rejects stale authoritative events and worker transitions; physical enforcement belongs to the Stage 4 runtime adapter and Stage 5 verification work.
10. **No Supervisor or reaper:** there is no heartbeat service, background lease reaper or automatic takeover. Expiry is evaluated lazily during acquisition and authority validation, and expiry never auto-fails an Action/Attempt. Runtime adapters, automatic recovery/reaping, public lifecycle/lease APIs, O allocation and production producer registration remain later work.
11. **Conservative conflict rules:** verification conflicts with all writers because Stage 5 snapshots do not exist; case-insensitive workspace and path comparison can merge distinct paths into one domain. Both choices prefer false conflicts over unsafe concurrency.

Do not silently remove these caveats from future documentation. When a limitation is resolved, update the relevant section with the implementation path, migration, and verification evidence.
