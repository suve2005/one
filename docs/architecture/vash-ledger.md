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

## 3. Stage 1 — Core schema foundation

### 3.1 Core execution schema (`0008_vash_core`)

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

### 3.2 Supporting foundation (`0009_vash_foundation`)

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

- `backend/app/models/vash.py` — core work/execution models.
- `backend/app/models/vash_foundation.py` — producer, resource, stream, ledger-event, and assessment models.

`agent_definitions.source_agent_id` and `model_configurations.source_engine_profile_id` are optional links to the existing application catalogue. Vash keeps its own execution-time snapshots rather than duplicating the existing application identities.

## 4. Stage 2 — Recorder contract

Stage 2 builds the trusted path for accepting, validating, hashing, persisting, and preserving ledger events. It does not expose a public ingestion API or implement the Action/Attempt lifecycle.

### 4.1 S2.1 — Event submission contract and producer validation

**Primary files**

- `backend/app/schemas/vash_events.py`
- `backend/app/services/vash_recorder.py`
- `backend/app/repositories/vash.py`
- `backend/tests/test_vash_event_contract.py`
- `backend/tests/test_vash_recorder_validation.py`

`EventSubmission` is the untrusted producer-submitted shape. The Pydantic model forbids extra fields and explicitly rejects Recorder-controlled fields, including producer identity, instance identity, stream identity/sequence, source category, trust/assurance, fencing, receipt time, event ID, hashes, and profile scope.

V1 submission rules include:

- `schema_version` currently supports version `1` only.
- `event_type` is a lowercase dotted identifier with at least two segments (for example, `agent.report.completed`).
- `occurred_at` must be timezone-aware.
- `project_id` identifies the project owning the V1 stream.
- Related Vash IDs are optional references; the Recorder validates their existence and project/request relationships.
- `idempotency_key` is optional, nonblank when present, and bounded to 255 characters.
- `payload` must be a JSON object supported by the canonical JSON serializer and no larger than 64 KiB measured as canonical UTF-8 bytes.
- `original_source` is optional descriptive provenance. Its kind is one of `agent`, `runtime_adapter`, `provider_adapter`, `verification_collector`, `orchestrator`, `supervisor`, `profiler`, `human`, or `system`; its identifier is 1–255 characters.

`original_source` describes where the information originated. It is not the authenticated producer identity and does not grant trust.

#### Trusted producer context

`ProducerContext` carries `producer_id`, `producer_instance_key`, and optional `authenticated_subject`. It is intended to be constructed by trusted backend code after authentication; it must never be deserialized from the event request body.

Validation resolves and checks:

- The producer exists and is enabled.
- The producer instance exists under that producer and is enabled.
- An optional authenticated subject matches the producer's registered subject.
- An enabled permission covers the submitted event type. Matching uses complete dot-delimited prefix boundaries; the longest matching enabled prefix wins.
- `trust_class`, `assurance_grade`, and `requires_fencing` come from the selected permission, not the submission.
- An event whose matched permission requires fencing is accepted only when trusted backend code supplies a validated internal `ExecutionAuthority` (Stage 3 Package B). The Recorder re-validates that authority against the persisted lease row using database time and injects the token itself; a submission can never supply a fencing token.
- `source` is the trusted `producer_registry.producer_kind` snapshot.
- The V1 stream is `project:<project_uuid>`.
- The project and supplied related Vash records satisfy the current reference checks.

**Important boundary:** the repository currently has no production authentication boundary that constructs `ProducerContext`, and no dedicated producer-instance registration service/API. The repository has producer-instance persistence/lookup methods, but the trusted authentication-to-instance binding is not complete. Current validation code must not be mistaken for a finished public ingestion boundary.

### 4.2 S2.2 — Canonical serialization and event hashing

**Primary file:** `backend/app/services/vash_event_hashing.py`  
**Tests:** `backend/tests/test_vash_event_hashing.py`

The canonical document has this outer shape:

```json
{"canonical_version":1,"event":{...}}
```

Canonicalization rules:

- Compact JSON with no insignificant whitespace.
- Object keys are strings and sorted by Unicode code point.
- Arrays preserve their original order.
- Strings are UTF-8 without ASCII escaping or Unicode normalization; quotes, backslashes, and control characters are escaped. U+0000 and unpaired surrogates are rejected.
- Supported values are `None`, booleans, integers, finite floats, strings, lists, and mappings with string keys. Unsupported Python values are rejected rather than coerced.
- Float rendering uses Python's shortest round-trip representation converted to PostgreSQL-compatible plain numeric text. Negative zero is rejected; `1.0` remains distinct from integer `1`.
- Timestamps must be timezone-aware and are normalized to UTC as `YYYY-MM-DDTHH:MM:SS.ffffffZ`.
- UUIDs use lowercase hyphenated text.
- Every hashed field is present in the document; absent optional values are explicit `null`.

`HASHED_EVENT_FIELDS` contains:

`stream_id`, `stream_seq`, `producer_id`, `producer_instance_key`, `event_type`, `schema_version`, `source`, `original_source_kind`, `original_source_identifier`, `trust_class`, `assurance_grade`, `requires_fencing`, `occurred_at`, `profile_scope_id`, `project_id`, `request_id`, `work_item_id`, `task_revision_id`, `cycle_id`, `agent_run_id`, `agent_definition_id`, `model_configuration_id`, `model_segment_id`, `resource_pool_id`, `action_id`, `attempt_id`, `fencing_token`, `idempotency_key`, `correlation_id`, `causation_event_id`, and `payload`.

The hash is:

```text
SHA-256(
  b"vash.ledger.event.v1"
  || uint64_big_endian(len(canonical_document_bytes))
  || canonical_document_bytes
  || previous_hash_encoding
)
```

`previous_hash_encoding` is `b"\x00"` for the first event in a stream, or `b"\x01" || 32-byte previous_hash` otherwise. The stored digest is 32 bytes; its canonical text representation is 64 lowercase hexadecimal characters.

`event_id`, `received_at`, `previous_event_hash` as a document field, `event_hash`, and `payload_hash` are not included as ordinary document fields. The predecessor hash is instead appended in the separately marked preimage suffix. `verify_event_hash` recomputes the hash and compares it with `hmac.compare_digest`.

Do not change canonicalization, the domain tag, field set, or preimage format without an explicit contract revision and corresponding migration/compatibility decision. Frozen regression vectors protect the existing V1 contract.

### 4.3 S2.3 — Transactional Recorder persistence

**Primary files**

- `backend/app/services/vash_recorder.py`
- `backend/app/repositories/vash.py`
- `backend/tests/postgres/test_vash_recorder_persistence.py`

`RecorderValidationService.append_event(validated_event)` owns the persistence transaction. The repository provides database operations; it does not independently assign sequence numbers, compute hashes, or decide idempotency.

Append sequence:

1. Reject a fencing-required event unless trusted code supplied a validated internal execution authority, inject that authority's token, and reject any unexpected non-null fencing token on a non-fenced event.
2. For an idempotent submission, look up the existing row using the database idempotency identity.
3. Create the stream counter if absent using PostgreSQL `INSERT ... ON CONFLICT DO NOTHING`.
4. Lock the counter row with `SELECT ... FOR UPDATE`.
5. Allocate `stream_seq = last_committed_sequence + 1` and read the stored predecessor hash.
6. Build the canonical event with the allocated sequence and calculate its event hash.
7. Insert the event and update the counter in the same transaction.
8. Commit and refresh the inserted record.
9. On failure, roll back so the event and counter update cannot be partially committed.

The row lock serializes appends to the same stream. Different streams use different counter rows. Initial counter creation is safe under concurrent first appends.

#### Idempotency

The existing partial unique index is the concurrency authority:

```text
(stream_id, producer_id, producer_instance_key, idempotency_key)
WHERE idempotency_key IS NOT NULL
```

Equivalent-content comparison uses the submitted event content:

- `event_type`, `schema_version`, `occurred_at`, `project_id`;
- `request_id`, `work_item_id`, `task_revision_id`, `cycle_id`, `agent_run_id`, `agent_definition_id`, `model_configuration_id`, `model_segment_id`, `resource_pool_id`, `action_id`, `attempt_id`;
- `correlation_id`, `causation_event_id`, and `idempotency_key`;
- `original_source_kind`, `original_source_identifier`, and canonicalized `payload`.

Timestamps are compared after canonical UTC normalization. Payloads are compared using canonical JSON. The original-source fields participate in comparison and hashing.

Server-assigned sequence, predecessor hash, event hash, event ID, receipt time, and trusted provenance resolved from the registry/permission are not treated as producer-submitted content for retry equivalence.

Behavior:

- Same identity and equivalent content: return the existing event without allocating another sequence.
- Same identity and different content: raise `RecorderIdempotencyConflictError` (`idempotency_conflict`).
- Concurrent duplicate: a violation of `uq_vash_ledger_events_idempotency` is the only integrity failure that triggers duplicate recovery. The failed transaction is rolled back, the existing event is read again, and it is returned or reported as a conflict. If no matching idempotency row exists, the original integrity error is re-raised.
- Other integrity failures, including the stream-sequence unique constraint, are rolled back and re-raised as the original error; they are never treated as an idempotent retry. The classifier checks PostgreSQL SQLSTATE `23505` together with the reported constraint name.

### 4.4 S2.4 — Append-only protection, notifications, and replay

**Primary files**

- `backend/alembic/versions/0012_vash_event_hardening.py`
- `backend/app/services/vash_event_stream.py`
- `backend/app/repositories/vash.py`
- `backend/tests/postgres/test_vash_event_stream.py`

#### Append-only protection

Migration `0012_vash_event_hardening` creates:

- `vash.reject_ledger_event_mutation()`;
- `trg_vash_ledger_events_append_only`, a row-level `BEFORE UPDATE OR DELETE` trigger on `vash.ledger_events`.

Event insertion remains allowed. The mutable `vash.event_stream_counters` table is not protected by this trigger because the Recorder must advance it during an append.

This is row-level append-only protection, not complete tamper-proof immutability. The trigger does not intercept `TRUNCATE`, and a sufficiently privileged table owner can disable triggers. Role separation and stronger tamper controls are Stage 10 work.

#### Notification contract — accepted V1

The insert trigger calls PostgreSQL `pg_notify` on:

```text
vash_ledger_events
```

The JSON payload contains exactly the identifying fields needed for a consumer to locate the event:

```json
{"event_id":"<uuid>","stream_id":"project:<uuid>","stream_seq":1}
```

PostgreSQL delivers the notification only after the inserting transaction commits and drops it on rollback. Notifications are best-effort wake-up signals: they are not a durable queue, event payload, acknowledgement, or source of truth. A consumer must read the persisted event stream to obtain authoritative data.

`LedgerEventNotification.from_payload()` decodes and validates the payload. The current implementation provides the decoder and channel constant; it does not provide a durable listener/subscriber service.

#### Durable forward replay primitive

`LedgerEventStream` provides:

- `current_position(stream_id)`: reads `event_stream_counters.last_committed_sequence`; returns `0` when no counter exists.
- `read_after(stream_id, after_sequence=0, limit=500)`: returns persisted events for that stream where `stream_seq > after_sequence`, ordered ascending by `stream_seq`. Negative cursors and non-positive limits are rejected.

The repository query is `list_events_after()`. A consumer's durable cursor is the last processed `(stream_id, stream_seq)` position. After reconnecting or noticing a notification, the consumer queries persisted events after its cursor. Missed, duplicate, or late notifications therefore do not determine which events are processed.

This is an internal read/replay primitive only. No public Reader API, durable subscriber, notification history table, or evidence-packet implementation was added in S2.4.

## 5. Stage 3 Package A — Action/Attempt lifecycle

**Status:** implemented on the `ledger` branch. This package covers the internal Action/Attempt lifecycle only. Leases, fencing, runtime adapters, workspace isolation, O allocation integration and public APIs are not part of Package A.

### 5.1 Scope and boundaries

An **Action** is one logical operation. An **Attempt** is one physical execution of that operation. Retries create new Attempts under the same Action; a genuinely new logical operation requires a new Action.

The service records lifecycle facts. O remains responsible for deciding whether to retry, reconcile, continue or abandon. Package A does not implement automatic retries, backoff scheduling, retry policy, external execution, model selection or provider/tool invocation.

Producer identity stays trusted input. Every public method accepts an internally constructed `ProducerContext`; the service never derives producer identity from caller-supplied request data. The missing production authentication/registration boundary remains a documented limitation, not something this package fabricates.

### 5.2 Source files

| File | Responsibility |
|---|---|
| `backend/app/services/vash_action_lifecycle.py` | `ActionLifecycleService`, `ActionLifecycleError`, typed event names, status projections and guards |
| `backend/app/repositories/vash.py` | Logical-key lookup, Action/Attempt row locks, attempt listing and latest-attempt lookup |
| `backend/app/services/vash_recorder.py` | `append_event_in_transaction()` for caller-owned transactions; `append_event()` retains its Stage 2 standalone behaviour |
| `backend/tests/postgres/test_vash_action_lifecycle.py` | Focused PostgreSQL lifecycle, concurrency and rollback tests |

### 5.3 Operations

| Method | Behaviour |
|---|---|
| `create_action(...)` | Resolve the request/project, validate related references, create the Action as `pending`, and append `action.created`. A duplicate `(request_id, logical_key)` returns the existing Action without another event. Different operation attributes under the same key raise `action_logical_key_conflict`. |
| `request_attempt(...)` | Lock the Action, guard the current state, allocate `attempt_number = latest + 1`, insert the Attempt as `requested`, set the Action to `pending`, and append `action.attempt.requested`. Retry is explicit; there is no scheduler. |
| `start_attempt(...)` | Guard `requested → running`, set `started_at`, project the Action to `running`, and append `action.attempt.started`. An Action bound to an Agent Run requires a validated execution authority (Package B); a control-only Action does not. |
| `record_outcome(...)` | Record `succeeded`, `failed`, `cancelled_confirmed` or `outcome_unknown` from `requested` or `running`. Success requires a prior `started`; failure, cancellation and unknown outcomes are also recordable directly from `requested` (for example a pre-execution abort). Sets outcome fields and `ended_at`, projects the Action, and appends the matching event. A run-bound Action requires a validated execution authority unless trusted control code passes `control_override=True`. |
| `reconcile_attempt(...)` | Guard `outcome_unknown → succeeded|failed|cancelled_confirmed` with explicit evidence, append `action.attempt.reconciled`, then append the terminal event whose `causation_event_id` is the reconciliation event. |
| `abandon_action(...)` | Guard that no Attempt is executing or unresolved (and that the latest Attempt is not a confirmed success), set `abandoned`, and append `action.abandoned`. Repeating the request is a no-op. |

### 5.4 Status projection and guards

Action status is a current summary of the latest Attempt:

| Latest Attempt | Action status |
|---|---|
| none, or `requested` | `pending` |
| `running` | `running` |
| `succeeded` | `completed` |
| `failed` | `failed` |
| `outcome_unknown` | `outcome_unknown` |
| `cancelled_confirmed` | `cancelled_confirmed` |

`abandoned` is an explicit Action-level decision and does not come from an Attempt status. `completed_at` is set for `completed`, `failed`, `cancelled_confirmed` and `abandoned`; it stays null for `pending`, `running` and `outcome_unknown`.

Guards:

- A new Attempt is rejected while the latest Attempt is `requested`, `running` or `outcome_unknown` (`attempt_in_progress` / `attempt_unresolved`).
- A `completed` Action is not retried as the same logical operation (`action_completed`). A new operation gets a new Action.
- Terminal Attempts cannot be mutated or re-recorded (`invalid_transition`). A `requested` Attempt cannot be reported as `succeeded` without first being started (`invalid_transition`); it may still be recorded as `failed`, `cancelled_confirmed` or `outcome_unknown`.
- An `outcome_unknown` Attempt can only be resolved by `reconcile_attempt()` with a structured evidence descriptor (`attempt_not_reconcilable` for other states). Recording `failed` directly is rejected.
- An Action with a `requested`, `running`, `outcome_unknown` or successful latest Attempt cannot be abandoned (`action_not_abandonable`).
- Transitions on an `abandoned` Action are rejected (`action_abandoned`).

### 5.5 Ledger event contract

Every lifecycle change appends an immutable event through the Recorder:

| Event type | Meaning |
|---|---|
| `action.created` | Logical Action created |
| `action.abandoned` | Action explicitly abandoned |
| `action.attempt.requested` | New physical Attempt durably recorded before execution |
| `action.attempt.started` | Execution is about to begin |
| `action.attempt.succeeded` | Confirmed success |
| `action.attempt.failed` | Confirmed failure |
| `action.attempt.outcome_unknown` | Outcome is unresolved |
| `action.attempt.cancelled_confirmed` | Confirmed cancellation |
| `action.attempt.reconciled` | Unknown outcome resolved with evidence |

Attempt events carry `action_id`, `attempt_id` and `attempt_number`; the Recorder validates project/request scope and that the Attempt belongs to the Action. Payloads add only bounded outcome metadata such as error class/code, a short error summary or reason, usage counters, a reconciliation status, an evidence kind/reference and a `retry_of_attempt_id`. Full prompts, transcripts, secrets and large tool outputs are never stored.

Idempotency keys are deterministic per transition, for example `action.created:<action_id>`, `action.attempt.requested:<attempt_id>` and `action.attempt.failed:<attempt_id>`. Reconciliation's terminal event uses `causation_event_id = reconciliation event`, and the reconciliation event may use a supplied evidence event as its causation event.

### 5.6 Transaction and concurrency model

Each public operation owns its transaction. The Action projection mutation and every Ledger event for that change are committed together through `RecorderValidationService.append_event_in_transaction()`, which performs the existing stream-counter lock, sequence allocation, hashing and insert without committing or rolling back. Any failure rolls the whole operation back, so a projection cannot commit without its event and an event cannot commit without its projection.

`append_event()` keeps the Stage 2 contract: it owns its commit, performs duplicate recovery only for `uq_vash_ledger_events_idempotency`, and re-raises unrelated integrity failures. The in-transaction path deliberately does not attempt duplicate recovery because that would require rolling back the caller's projection changes.

Concurrency controls:

- The Action row (`SELECT ... FOR UPDATE`) is the serialisation point. `request_attempt`, `start_attempt`, `record_outcome`, `reconcile_attempt` and `abandon_action` lock the Action before reading or changing attempt state.
- Attempt-number allocation happens under that lock, so concurrent requests cannot allocate the same number or create two in-flight Attempts. The existing `(action_id, attempt_number)` unique constraint remains a backstop.
- When both rows are needed, the Action is locked before the Attempt to keep lock ordering consistent.
- Duplicate Action creation uses `(request_id, logical_key)` plus the database unique index. A concurrent unique violation rolls back and re-reads the winning Action; unrelated integrity failures are re-raised.

### 5.7 Crash, timeout, retry and reconciliation behaviour

| Situation | Behaviour |
|---|---|
| Process terminates after `requested` commits | The Attempt remains `requested` and the Action remains `pending`. No failure is inferred. The caller must explicitly resolve the Attempt; a retry is blocked meanwhile. |
| Process terminates after `running` commits | The Attempt remains `running`. The caller records `outcome_unknown` (or a confirmed outcome if it has evidence) and retries remain blocked until reconciliation. |
| External timeout where the operation may have taken effect | Record `outcome_unknown`. It is never silently converted to failure. |
| Evidence arrives for an unknown outcome | `reconcile_attempt()` records the evidence and the resolved terminal outcome; the Action summary updates in the same transaction. |
| Confirmed failure or cancellation | A new Attempt may be requested explicitly; it receives the next Attempt number under the same Action. |
| Missing terminal event | Nothing automatically fails the Attempt. There is no background reaper in this package. |
| Database failure between projection and event | The single transaction rolls both back. |

### 5.8 Package A limitations

- Package A alone has no leases, fencing, ownership handoff or stale-worker protection; those are supplied by Package B. The Action row lock is database-local and short-lived; it is not an execution lease.
- No runtime adapter, external tool/provider invocation or workspace isolation.
- No public API routes and no production producer authentication/registration boundary.
- No automatic recovery/reaper for orphaned `requested` or `running` Attempts; resolution is an explicit caller decision.
- No retry policy. `idempotency_semantics` and `effect_type` are recorded for O to interpret; the service does not enforce `never_auto_retry` or `reconcile_before_retry`.
- Lifecycle events require the trusted producer to hold an enabled permission covering `action.*`.
- The service owns the transaction boundary for each operation; callers must not have unrelated uncommitted work in the same session.

## 6. Stage 3 Package B — Execution ownership, leases and fencing

**Status:** implemented on the `ledger` branch and verified together with Package A. This package adds temporary execution ownership, workspace/scope conflict rules, a monotonic fencing token and stale-worker rejection. It does not add scheduling, retries, a runtime adapter, filesystem interception, a Supervisor/reaper or a public API.

### 6.1 Scope and boundaries

A lease grants one Agent Run temporary authority to work in a specific workspace and write scope. O still decides which run executes, when it retries and what an outcome means. The service records ownership facts and guards their use.

The package introduces two additive tables:

| Table | Purpose |
|---|---|
| `vash.execution_lease_domains` | One monotonic fencing-token counter per normalized workspace. |
| `vash.execution_leases` | One grant per acquisition: owner Agent Run, work item/request, workspace, normalized scope, mode, token, status and expiry. Released/expired rows are retained as history. |

The legacy `vash.work_item_leases` table is unchanged and is not used by this package. Its one-row-per-work-item shape cannot represent concurrent ownership of disjoint scopes in a shared workspace.

### 6.2 Workspace identity and conflict domain

Ownership is keyed by the normalized `agent_runs.workspace_reference`, not by `work_item_id`:

- The reference is required for acquisition; a run without one receives `workspace_reference_required`.
- Backslashes become `/`, duplicate trailing separators are removed, the value is case-folded, and a value that resolves to a filesystem root is rejected.
- Two runs on different Work Items (or different requests) that resolve to the same workspace key share one conflict domain. This protects the same underlying directory across work items.
- Case-folding is conservative: two differently-cased references share a domain, which can only add conflicts, never remove one.

### 6.3 V1 write-scope contract

`agent_runs.write_scope` previously had no usable application format. Package B defines a small documented V1 shape:

```json
{"paths": ["src/api", "docs/handbook.md"]}
```

Rules:

- `{"paths": [...]}` declares the repo-relative paths the run may write.
- A missing `paths` key, a non-list value, an empty list or any unrecognized object is **workspace-wide**. Missing, malformed or ambiguous scope is never treated as proof of disjointness.
- Paths are normalized (backslashes, duplicate separators, `.` segments), case-folded and sorted. A maximum of 64 paths of 256 characters each is enforced.
- Absolute paths, Windows drive-qualified paths and any `..` segment are rejected (`invalid_write_scope`) instead of normalized, because they would escape the workspace.
- A path and its ancestor or descendant overlap (`src` overlaps `src/api`; `src` does not overlap `srcx`). Comparison is by path segment, not raw string prefix.
- Persisted leases always store a normalized object: `{"mode": "paths", "paths": [...]}` or `{"mode": "workspace"}`.

### 6.4 Lease modes

Participation mode selects the lease mode. Existence alone never grants write authority:

| `agent_runs.participation_mode` | Lease mode | Behaviour |
|---|---|---|
| `write` | `write` | Conflicts with overlapping writers and with any verification lease. |
| `read_only` | `read` | Never blocks writers or other readers. |
| `support` | `read` | Same as read-only. |
| `verification` | `verification` | Conservatively conflicts with every write or verification lease in the workspace. |

Verification is workspace-wide because Stage 5 snapshots do not exist: a verification run must not execute against a mutable workspace while writers can invalidate its evidence, and a writer must not start while verification is running. Read leases do not block verification (they cannot mutate the workspace).

### 6.5 Acquisition, renewal, release and expiry

| Operation | Contract |
|---|---|
| `acquire(...)` | Resolve request/work item/run and confirm the run belongs to both. Lock the Agent Run, then the workspace domain, then existing leases. Reject a conflicting active lease (`workspace_conflict`). Lazily mark expired active leases `released` with reason `expired`. Allocate the next fencing token, insert the lease, update the run's `fencing_token`/`lease_owner_key`/`lease_expires_at`, and append `lease.acquired` in the same transaction. |
| Re-acquire | A still-valid lease for the same run, workspace, mode and scope is returned without another event or token. A run holding a different active authority receives `run_already_leased`. |
| `renew(...)` | Requires the current owner and an authority that matches the persisted row. Extends `expires_at` using database time. Owner and token never change. An expired lease is not revived (`stale_execution_authority`) and renewal emits no event. |
| `release(...)` | Requires the current owner. Sets `released`, `released_at` and a bounded reason, clears the run's lease snapshot when its token still matches, and appends one `lease.released` event. Repeating the release is a no-op. |
| Expiry | Evaluated with PostgreSQL's clock during acquisition and authority validation. An expired lease cannot authorize or renew. Takeover is allowed and allocates a newer token. Expiry never auto-fails an Action or Attempt. |

Fencing tokens are monotonic per workspace domain. Allocation uses `max(persisted counter, every token still visible in the workspace) + 1`, so a domain row that lagged its lease history cannot reuse an old owner's token. There is no global-maximum-token check.

### 6.6 Internal execution authority

`ExecutionAuthority` (`backend/app/services/vash_authority.py`) is an in-process, immutable proof created only by the lease service after persisted ownership is established. It binds:

- lease identity (`lease_id`)
- owner Agent Run
- work item and request
- normalized workspace key
- lease mode
- fencing token
- normalized scope paths

It is never deserialized from an API request or event submission. Trusted code re-validates it against the persisted lease before an authoritative write:

1. Lock the Agent Run row.
2. Lock the lease with `status = 'active' AND expires_at > now()` (database time).
3. Compare every bound field, including the exact fencing token and normalized scope.

Missing/expired/released rows fail as `stale_execution_authority`; a field mismatch fails as `execution_authority_mismatch` (the first mismatched field is reported). A released, expired or superseded lease can never validate, so an old token stops authorizing immediately.

### 6.7 Recorder and lifecycle integration

`RecorderValidationService.validate()` accepts an optional trusted `execution_authority`:

- A permission with `requires_fencing=True` and no authority is rejected as `fencing_authority_required`.
- With an authority, the fence is re-validated and the Recorder injects the authoritative token into the Ledger event. Callers never supply it.
- The submission's `agent_run_id`/`work_item_id`/`request_id` must match the authority.
- Non-fenced events remain unchanged: null token, and an unexpected token is rejected as `unexpected_fencing_token`. Hashing, canonicalisation, idempotency and the `append_event()` / `append_event_in_transaction()` split are untouched.

`ActionLifecycleService.start_attempt()` and `record_outcome()` require a validated authority for an Action bound to an Agent Run:

- A missing authority is rejected as `execution_authority_required`.
- An authority for another run/work item/request is rejected as `execution_authority_mismatch`.
- A `write`, `external_side_effect` or `unknown` effect requires `write` lease mode; otherwise `execution_authority_insufficient`.
- Trusted control code may pass `control_override=True` to record an observed outcome without worker authority; reconciliation remains the path for unknown outcomes. These operations are not blocked by the worker's lease expiring.
- A stale worker cannot start an Attempt or assert success/failure. The rejection happens before the projection commits, so the Attempt/Event roll back atomically.

### 6.8 Lease events

Only two lease events exist:

| Event | Payload |
|---|---|
| `lease.acquired` | `lease_id`, `agent_run_id`, `work_item_id`, `workspace_key`, `lease_mode`, `fencing_token`, `expires_at`, normalized `scope`, and `previous_lease_id`/`previous_fencing_token` on takeover |
| `lease.released` | `lease_id`, `agent_run_id`, `workspace_key`, `lease_mode`, `fencing_token`, bounded `reason` |

Routine renewal and routine expiry emit no event. Lease state and its event commit in one transaction through `append_event_in_transaction()`. Payloads are bounded and contain no prompts, transcripts, secrets or large outputs.

### 6.9 Transaction and locking model

- Lock order: Agent Run → workspace domain → lease rows. The Action lifecycle locks Action → Attempt before re-validating an authority, which then locks Agent Run → lease; no cycle exists because lease operations never wait on Actions.
- Competing acquisitions in one workspace serialise on the domain row; different workspaces do not block each other.
- Disjoint path scopes in one workspace may be held simultaneously; overlapping scopes and workspace-wide (ambiguous) scopes conflict with anything else in that workspace.
- Concurrent acquisitions for the same Agent Run are idempotent: the losing request returns the already granted authority without a second lease row or event.
- Authority validation holds the run and lease locks until the caller's transaction ends, so a concurrent release cannot slip between validation and the write.
- Idempotency keys are deterministic: `lease.acquired:<lease_id>` and `lease.released:<lease_id>`.
- A lease row and its `lease.acquired`/`lease.released` event commit together. If the event cannot be validated (for example the producer lacks the `lease.*` permission), the lease/domain change rolls back with it; no partial persistence is possible.

### 6.10 Package B source files

| File | Responsibility |
|---|---|
| `backend/app/services/vash_lease.py` | `LeaseService`, `LeaseGrant`, `LeaseError`; acquire/renew/release/validate |
| `backend/app/services/vash_authority.py` | `ExecutionAuthority`, `AuthorityValidationError`, lease re-validation |
| `backend/app/services/vash_workspace_scope.py` | V1 scope parsing, normalization and overlap rules |
| `backend/app/models/vash.py` | `ExecutionLease`, `ExecutionLeaseDomain` |
| `backend/app/repositories/vash.py` | Run/lease/domain locks, database clock, lease queries |
| `backend/app/services/vash_recorder.py` | Fenced validation and server-side token injection |
| `backend/app/services/vash_action_lifecycle.py` | Worker authority checks on start/outcome |
| `backend/alembic/versions/0013_vash_execution_leases.py` | Additive lease tables and indexes |
| `backend/tests/postgres/test_vash_execution_lease.py` | Focused lease, conflict, expiry, takeover, fencing, concurrency and rollback tests |

## 7. Migration sequence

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

## 8. Source map

| Concern | Main implementation (current line anchors) | Focused tests |
|---|---|---|
| Event input schema | `backend/app/schemas/vash_events.py` — `EventSubmission` (L101), `EventOriginalSource` (L77) | `backend/tests/test_vash_event_contract.py` |
| Producer validation | `backend/app/services/vash_recorder.py` — `ProducerContext` (L134), `validate()` (L305), producer/instance/permission resolution (L602–705) | `backend/tests/test_vash_recorder_validation.py` |
| Canonical JSON and event hash | `backend/app/services/vash_event_hashing.py` — `CanonicalLedgerEvent` (L161), `canonicalize_json()` (L223), `canonical_event_document()` (L233), `compute_event_hash()` (L322), `verify_event_hash()` (L351) | `backend/tests/test_vash_event_hashing.py` |
| Strict raw payload validation | `EventSubmission._validate_payload_is_canonical_json()` in `backend/app/schemas/vash_events.py` (L213) | `backend/tests/test_vash_payload_validation.py` |
| Event persistence and idempotency | `RecorderValidationService.append_event()` (L352), `append_event_in_transaction()` (L401), `_insert_event()` (L440), `_is_idempotency_unique_violation()` (L266), `_content_matches()` (L537), `_canonical_event()` (L564) in `backend/app/services/vash_recorder.py` | `backend/tests/postgres/test_vash_recorder_persistence.py` |
| Ledger repository operations | `backend/app/repositories/vash.py` — idempotency lookup (L363), insert (L383), forward query (L386), counter read/create/lock/advance (L410–460) | PostgreSQL Recorder/event-stream tests |
| Action/Attempt lifecycle | `backend/app/services/vash_action_lifecycle.py` — `ActionLifecycleError` (L161), `ActionLifecycleService` (L255), `create_action()` (L274), `abandon_action()` (L400), `request_attempt()` (L469), `start_attempt()` (L561), `record_outcome()` (L602), `reconcile_attempt()` (L762) | `backend/tests/postgres/test_vash_action_lifecycle.py` |
| Lifecycle repository helpers | `backend/app/repositories/vash.py` — `find_action_by_logical_key()` (L211), `lock_action()` (L230), `lock_action_attempt()` (L254), `list_action_attempts()` (L267), `get_latest_action_attempt()` (L275) | PostgreSQL lifecycle tests |
| Event and producer models | `backend/app/models/vash_foundation.py` — producer models (L32–157), stream counter (L297), ledger event (L314) | `backend/tests/postgres/test_vash_foundation_schema.py` |
| Core work/execution models | `backend/app/models/vash.py` — `Action` (L1004), `ActionAttempt` (L1120), `ExecutionLease`, `ExecutionLeaseDomain`, plus work/run models | `backend/tests/postgres/test_vash_schema.py` |
| Execution leases | `backend/app/services/vash_lease.py` — `LeaseService`, `LeaseGrant`, `LeaseError` | `backend/tests/postgres/test_vash_execution_lease.py` |
| Internal execution authority | `backend/app/services/vash_authority.py` — `ExecutionAuthority`, `AuthorityValidationError`, `lock_valid_authority()` | `backend/tests/postgres/test_vash_execution_lease.py` |
| Write-scope contract | `backend/app/services/vash_workspace_scope.py` — `WorkspaceScope`, `parse_write_scope()` | `backend/tests/test_vash_workspace_scope.py`, `backend/tests/postgres/test_vash_execution_lease.py` |
| Notification decoding and replay | `backend/app/services/vash_event_stream.py` — channel (L27), payload decoder (L43), `LedgerEventStream` (L87), `current_position()` (L97), `read_after()` (L109) | `backend/tests/postgres/test_vash_event_stream.py` |
| Database trigger functions | `backend/alembic/versions/0012_vash_event_hardening.py` | `backend/tests/postgres/test_vash_event_stream.py` |

`VashRepository` contains the database access used by the Recorder, event stream and lifecycle service. Important methods include `get_producer()`, `get_producer_instance()`, `list_producer_permissions()`, `find_event_by_idempotency()`, `add_event()`, `ensure_stream_counter()`, `lock_stream_counter()`, `advance_stream_counter()`, `list_events_after()`, `get_stream_counter()`, `find_action_by_logical_key()`, `lock_action()`, `lock_action_attempt()`, `list_action_attempts()`, and `get_latest_action_attempt()`.

## 9. Focused verification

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

## 10. Known limitations and explicit non-goals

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
