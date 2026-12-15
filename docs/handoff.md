# Vash — Current Engineering Handoff

**Working branch:** `ledger`  
**Last updated:** 2026-12-15  
**Scope:** Current Vash/Ledger implementation status and next stage.

This is the current handoff snapshot, not a chronological log of every implementation session. The detailed contracts and file map live in the architecture references under [`architecture/`](architecture/): [`architecture/vash-ledger.md`](architecture/vash-ledger.md) (overview, Stage 1 schema foundation, migration sequence, source map and verification entry points), [`architecture/vash-recorder.md`](architecture/vash-recorder.md) (Stage 2 Recorder contract), [`architecture/vash-lifecycle.md`](architecture/vash-lifecycle.md) (Stage 3 Package A Action/Attempt lifecycle) and [`architecture/vash-execution.md`](architecture/vash-execution.md) (Stage 3 Package B execution ownership, leases and fencing). The active sequence is in [`roadmap.md`](roadmap.md).

## 1. Project boundary

Vash extends the existing AI Engineering Workspace application. It does not create a second application identity system or replace the Orchestrator.

- O remains the workflow decision-maker and owns allocation, scheduling, worker roles, and model assignments.
- Ledger records validated events and provides durable history/evidence for later consumers.
- Existing application projects, agents, engine profiles, and credentials remain the source catalogue identities. Vash uses optional references and keeps its own execution-time snapshots.
- User-owned Ledger work and the other contributor's Orchestrator work must remain separated. Do not edit the two contributor-owned root handoff documents: `LEDGER_COMPATIBILITY_REPORT.md` and `ORCHESTRATOR_HANDOFF_SUMMARY.md`.

## 2. Current stage status

| Stage | Scope | Status |
|---|---|---|
| Stage 0 | Current-state audit | Completed |
| Stage 1 | Core schema and supporting foundation | Implemented |
| Stage 2 | Recorder and durable event contract | S2.1–S2.4 implemented; focused verification reported green |
| Stage 3 | Action/Attempt lifecycle, leases, fencing, uncertain-outcome recovery | Packages A (lifecycle) and B (execution ownership, leases, fencing) implemented and verified together; runtime adapter and remaining recovery work are later |

Stage numbering is defined in [`roadmap.md`](roadmap.md). Do not use the older numbering that called the Recorder Stage 3 and shifted later stages.

## 3. Stage 1 — Database foundation

The initial Vash execution schema is in migration `0008_vash_core_work_execution.py` (revision `0008_vash_core`). It creates the core work/execution tables, including `actions`, `action_attempts`, and `work_item_leases`.

Migration `0009_vash_supporting_foundation.py` (revision `0009_vash_foundation`) adds the supporting producer, resource, stream-counter, ledger-event, and model-assessment tables.

The core models are in:

- `backend/app/models/vash_structure.py` (core structure records: work requests, work items, task revisions and dependencies, execution cycles, agent definitions, model configurations and agent runs)
- `backend/app/models/vash_execution.py` (execution and lease records: work item leases, execution lease domains and leases, logical Actions and physical Attempts)
- `backend/app/models/vash.py` (compatibility facade re-exporting the model classes above)
- `backend/app/models/vash_foundation.py` (producer, resource, stream counter, ledger event, and model assessment models)

## 4. Stage 2 — Recorder completion

### S2.1 — Event contract and producer validation

- `backend/app/schemas/vash_events.py` defines the versioned submission contract.
- `backend/app/services/vash_recorder.py` resolves producers, producer instances, permissions, stream identity, and related-record references.
- Caller-supplied Recorder-controlled fields are rejected.
- Producer trust/assurance/fencing requirements come from the matched enabled permission. `source` is resolved from the producer registry; `original_source` remains separate descriptive provenance.

### S2.2 — Canonical serialization and hashing

- `backend/app/services/vash_event_hashing.py` owns canonical JSON, canonical timestamps, event hash creation, and hash verification.
- The V1 SHA-256 preimage uses domain tag `vash.ledger.event.v1`, a big-endian 64-bit canonical-document length, the canonical bytes, and an explicitly marked genesis/predecessor encoding.
- `original_source_kind` and `original_source_identifier` are included in the canonical hash document.

### S2.3 — Transactional persistence

- `RecorderValidationService.append_event()` persists a validated event and advances its stream counter in one transaction.
- A per-stream counter row is created with `ON CONFLICT DO NOTHING`, then locked with `SELECT ... FOR UPDATE` for sequence/hash allocation.
- The existing partial unique index is the idempotency concurrency authority. Equivalent retries return the existing event; different content under the same identity raises `idempotency_conflict`.
- Only a violation of `uq_vash_ledger_events_idempotency` triggers duplicate recovery. Unrelated integrity failures, including the stream-sequence constraint, are rolled back and re-raised.
- Failures roll back the event and counter change together.

### S2.4 — Append-only protection, notification, and replay

- Migration `0012_vash_event_hardening.py` installs row triggers that reject `UPDATE`/`DELETE` on `vash.ledger_events` and emit a PostgreSQL notification after inserts commit.
- Accepted notification channel: `vash_ledger_events`.
- Accepted payload fields: `event_id`, `stream_id`, `stream_seq`.
- `backend/app/services/vash_event_stream.py` decodes notification payloads and provides `current_position()` / `read_after()` over persisted data. Notifications remain best-effort wake-up signals; persisted events are authoritative.

For full behavior, field lists, hash details, exact repository methods, tests, and limitations, read [`architecture/vash-recorder.md`](architecture/vash-recorder.md).

## 5. Stage 3 — Action/Attempt lifecycle and execution ownership

Package A implements the internal lifecycle; Package B adds execution ownership, leases, fencing and stale-worker protection. Neither package implements automatic retries, the runtime adapter, filesystem interception, a Supervisor/reaper, public APIs or O allocation.

### Implemented operations

- `ActionLifecycleService.create_action()` creates the logical Action as `pending`, or returns the existing `(request_id, logical_key)` Action without a duplicate event. Different attributes under the same key raise `action_logical_key_conflict`.
- `request_attempt()` creates the next Attempt as `requested` with `attempt_number = latest + 1`.
- `start_attempt()` records `requested → running` before external execution begins.
- `record_outcome()` records `succeeded`, `failed`, `cancelled_confirmed` or `outcome_unknown`.
- `reconcile_attempt()` resolves `outcome_unknown` with explicit evidence.
- `abandon_action()` marks the Action `abandoned` only when no Attempt is executing or unresolved.

O remains the decision-maker. There are no automatic retries, backoff schedules or retry policies. `idempotency_semantics` and `effect_type` are recorded for O to interpret.

### Status projection

Action status summarizes the latest Attempt: none/`requested` → `pending`; `running` → `running`; `succeeded` → `completed`; other Attempt outcomes map to the same Action status. `abandoned` is an explicit Action decision.

### Events

`action.created`, `action.abandoned`, `action.attempt.requested`, `action.attempt.started`, `action.attempt.succeeded`, `action.attempt.failed`, `action.attempt.outcome_unknown`, `action.attempt.cancelled_confirmed`, and `action.attempt.reconciled`.

Every lifecycle change commits its Action/Attempt projection and Ledger event atomically. `RecorderValidationService.append_event_in_transaction()` performs the existing sequence allocation, hashing and insert on a caller-owned transaction; `append_event()` retains its Stage 2 standalone commit/idempotency behaviour.

### Source files

- `backend/app/services/vash_action_lifecycle.py`
- `backend/app/repositories/vash.py` (logical-key lookup, Action/Attempt locks, attempt listing/latest lookup)
- `backend/app/services/vash_recorder.py` (caller-owned transaction append)
- `backend/tests/postgres/test_vash_action_lifecycle.py`

### Crash, timeout and reconciliation behaviour

A crash after `requested` or `running` committed leaves that state in place; no failure is inferred and no retry is allowed until the caller resolves the Attempt. An external timeout is recorded as `outcome_unknown`, never silently as failure. Reconciliation is the only path that resolves it. Missing terminal events have no automatic reaper in this package.

For the full contract, guards, concurrency model and limitations, read [`architecture/vash-lifecycle.md`](architecture/vash-lifecycle.md).

### Package B — execution ownership, leases and fencing

- `LeaseService` (`backend/app/services/vash_lease.py`) provides `acquire()`, `renew()`, `release()` and `validate_authority()`.
- Ownership is keyed by the normalized `agent_runs.workspace_reference`, so different Work Items sharing one workspace conflict. Read-only leases never block writers; verification leases conservatively conflict with all writers because Stage 5 snapshots do not exist.
- `agent_runs.write_scope` V1 is `{"paths": [...]}`. Missing, blank, malformed or empty scope means workspace-wide. Absolute, drive-qualified and `..` paths are rejected. Path and ancestor/descendant overlap conflict.
- Fencing tokens are monotonic per workspace domain and never global. Takeover after expiry/release issues a newer token; an old token stops authorizing immediately.
- `ExecutionAuthority` (`backend/app/services/vash_authority.py`) is created only by trusted backend code after lease validation and is re-validated against the locked lease row before use.
- The Recorder accepts an optional internal authority, injects the token itself for fencing-required event types and rejects stale/mismatched authority. Submissions still cannot supply tokens.
- `ActionLifecycleService.start_attempt()` and `record_outcome()` require authority for an Action bound to an Agent Run. A stale worker cannot start or assert success/failure; write-effect Actions require `write` lease mode. Trusted control outcomes (`control_override=True`) and reconciliation are not blocked by worker lease expiry.
- Lease changes and `lease.acquired`/`lease.released` events commit atomically. Renewal and expiry emit no event.
- Migration `0013_vash_execution_leases` adds `execution_lease_domains` and `execution_leases`. The legacy `work_item_leases` table is unchanged and unused.

Limitations: leases are advisory to cooperating backend code; there is no filesystem/runtime interception, background reaper, heartbeat service, Supervisor or public lease API. Expiry is evaluated lazily and never auto-fails an Action/Attempt. See [`architecture/vash-execution.md`](architecture/vash-execution.md).

## 6. Migration state

The inspected Vash migration chain is:

1. `0008_vash_core`
2. `0009_vash_foundation`
3. `0010_vash_producer_instances`
4. `0011_vash_producer_perm_checks`
5. `0012_vash_event_hardening`
6. `0013_vash_execution_leases`

The inspected branch head is `0013_vash_execution_leases`. Check the local `alembic heads` and `alembic current` before database work. Do not infer the development database revision from the test database or from this handoff.

## 7. Verification record

Focused Stage 2 results after S2.4 and the close-out error-classification review:

- Unit/contract tests: **214 passed** (207 original Stage 2/3A unit tests plus 7 write-scope contract unit tests).
- Combined relevant PostgreSQL tests: **52 passed** (51 Stage 2 tests plus the close-out regression).
- S2.4 migration downgrade/upgrade round-trip succeeded on the isolated test database; the event-stream and persistence subset then reported **21 passed**.

Stage 3 Package A results on 2026-12-15, against `ai_engineering_workspace_api_test` at revision `0012_vash_event_hardening`:

- Unit/contract suite after the Recorder refactor: **214 passed** (207 original tests plus 7 write-scope contract unit tests).
- New Action/Attempt lifecycle PostgreSQL suite: **9 passed**.
- Stage 2 PostgreSQL suite re-run after the Recorder refactor: **52 passed**.
- Combined focused PostgreSQL set (Stage 2 + Package A): **61 passed**.

Stage 3 Package B results on 2026-12-15, against `ai_engineering_workspace_api_test` at revision `0013_vash_execution_leases`:

- `0013` upgrade → downgrade → upgrade round-trip: **succeeded** on the isolated test database.
- New execution-lease PostgreSQL suite: **27 passed** (concurrent disjoint scopes in one workspace, concurrent overlapping scopes, concurrent isolated workspaces, idempotent concurrent acquisition for one run, ambiguous-scope conservatism, and lease/release rollback when their Ledger event cannot be validated).
- Package A + Package B verified together: **36 passed** (9 lifecycle + 27 lease tests).
- Vash-focused PostgreSQL set (schema, recorder contract/persistence, lifecycle, leases): **88 passed**.
- Vash unit/contract suite: **214 passed** (207 original Stage 2/3A unit tests plus 7 write-scope contract unit tests).

The focused tests are the Stage 2/Package A verification gate. The broader repository suites have unrelated pre-existing failures; do not expand this Ledger task into fixing unrelated Orchestrator or application test failures.

PostgreSQL test database:

```powershell
$env:DB_NAME = 'ai_engineering_workspace_api_test'
```

Never use `ai_engineering_workspace` for tests or migration experiments. See the architecture reference for exact focused pytest commands.

## 8. Known limitations — do not silently work around

1. No production authentication boundary currently creates `ProducerContext`; the trusted producer-instance registration/authentication binding is incomplete. Do not expose a public event-ingestion API or public lifecycle API until this is addressed.
2. `ledger_events` has no composite FK to `producer_instances`; producer-instance ownership is enforced by the Recorder.
3. `profile_scope_id` is copied from the producer registry. Project/profile-scope consistency is unresolved.
4. Fencing is implemented for event types whose matched permission requires it: trusted code supplies an internal `ExecutionAuthority`, the Recorder re-validates it against the active/unexpired lease and injects the token. Submissions cannot supply tokens, and non-fenced events use a null token. Fencing only constrains cooperating backend code; there is no filesystem/runtime interception.
5. Append-only protection rejects row `UPDATE` and `DELETE`, but does not block `TRUNCATE` or a privileged owner disabling triggers. Broader privilege/tamper hardening is Stage 10.
6. Notifications are not durable and there is no long-running listener/acknowledgement service yet.
7. S2.4 replay is an internal primitive, not a public Reader API or evidence-packet implementation.
8. Stage 3 Packages A and B implement the internal lifecycle and execution ownership with atomic Ledger events. There is no runtime adapter, filesystem enforcement, background reaper/heartbeat, Supervisor or public API. The Action row lock is a short database transaction lock; execution authority is backed by `execution_leases`. `requested`/`running` Attempts left by a crash require an explicit caller resolution.
9. Lifecycle and lease events require the trusted producer to hold enabled permissions covering `action.*` and `lease.*` respectively. The service owns each operation's transaction boundary.
10. Lease ownership is advisory to cooperating code and cannot stop an uncooperative process. Expiry is evaluated lazily and never auto-fails an Action/Attempt. Verification conflicts conservatively with all writers until Stage 5 snapshots exist.

## 9. Next work

**Next: Stage 4 — runtime adapter.** Stage 3 Packages A and B are implemented and verified together: the lifecycle records Actions/Attempts, and execution ownership is guarded by leases, fencing and stale-worker rejection. Ownership is advisory to cooperating backend code; the runtime adapter must enforce it at the execution boundary and must not claim filesystem interception that does not exist.

A production authentication/registration boundary for `ProducerContext`, public lifecycle/lease APIs, O allocation integration and automatic recovery of orphaned Attempts remain later work.

The runtime adapter (Stage 4) remains later work and must not assume telemetry the runtime does not expose.

No Stage 2 or Package A work should be reopened unless code review or a concrete failure identifies a defect in the accepted contract.
