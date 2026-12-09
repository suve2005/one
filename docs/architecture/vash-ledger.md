# Vash Ledger — Architecture and Implementation Reference

**Status:** Stage 1 foundation and Stage 2 Recorder implementation are present on the `ledger` branch.  
**Scope:** Current Vash database foundation and the S2.1–S2.4 Recorder contract.  
**Last reviewed against repository:** 2026-12-09.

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
| Stage 3 | Action/Attempt lifecycle, leases, fencing, and uncertain-outcome recovery | Next Ledger stage; schema structures already exist, lifecycle behavior is not yet complete |
| Stage 4 | Runtime adapter | Later |
| Stage 5 | Workspace evidence and verification | Later |
| Stage 6 | Reader and evidence packets | Later; S2.4 only provides a small internal forward-replay primitive |
| Stage 7 | O allocation integration | Later |
| Stage 8 | Profiler | Later |
| Stage 9 | Supervisor, quota, and UI integration | Later |
| Stage 10 | Integrity hardening and operational safeguards | Later |

The fact that `actions`, `action_attempts`, and `work_item_leases` tables already exist does not mean the Stage 3 lifecycle, lease, or fencing behavior is implemented.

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

1. Reject an event requiring fencing and reject any unexpected non-null fencing token.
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

## 5. Migration sequence

The Vash-specific migration chain on the inspected `ledger` branch is:

| Revision | File | Purpose |
|---|---|---|
| `0008_vash_core` | `0008_vash_core_work_execution.py` | Initial 12 core work/execution tables |
| `0009_vash_foundation` | `0009_vash_supporting_foundation.py` | Eight supporting producer/resource/ledger tables |
| `0010_vash_producer_instances` | `0010_vash_producer_instances.py` | Producer installations and persisted original-source fields |
| `0011_vash_producer_perm_checks` | `0011_vash_producer_perm_checks.py` | Adds trust-class and assurance-grade checks omitted from the prior migration |
| `0012_vash_event_hardening` | `0012_vash_event_hardening.py` | Append-only and post-commit notification triggers |

The inspected migration head is `0012_vash_event_hardening`. Always verify the local branch's Alembic heads/current revision before running migrations; do not infer the local development database revision from this document.

## 6. Source map

| Concern | Main implementation (current line anchors) | Focused tests |
|---|---|---|
| Event input schema | `backend/app/schemas/vash_events.py` — `EventSubmission` (L101), `EventOriginalSource` (L77) | `backend/tests/test_vash_event_contract.py` |
| Producer validation | `backend/app/services/vash_recorder.py` — `ProducerContext` (L130), `validate()` (L301), producer/instance/permission resolution (L559–662) | `backend/tests/test_vash_recorder_validation.py` |
| Canonical JSON and event hash | `backend/app/services/vash_event_hashing.py` — `CanonicalLedgerEvent` (L161), `canonicalize_json()` (L223), `canonical_event_document()` (L233), `compute_event_hash()` (L322), `verify_event_hash()` (L351) | `backend/tests/test_vash_event_hashing.py` |
| Strict raw payload validation | `EventSubmission._validate_payload_is_canonical_json()` in `backend/app/schemas/vash_events.py` (L213) | `backend/tests/test_vash_payload_validation.py` |
| Event persistence and idempotency | `RecorderValidationService.append_event()` (L348), `_is_idempotency_unique_violation()` (L262), `_content_matches()` (L494), `_canonical_event()` (L521) in `backend/app/services/vash_recorder.py` | `backend/tests/postgres/test_vash_recorder_persistence.py` |
| Ledger repository operations | `backend/app/repositories/vash.py` — idempotency lookup (L296), insert (L316), forward query (L319), counter read/create/lock/advance (L343–397) | PostgreSQL Recorder/event-stream tests |
| Event and producer models | `backend/app/models/vash_foundation.py` — producer models (L32–157), stream counter (L297), ledger event (L314) | `backend/tests/postgres/test_vash_foundation_schema.py` |
| Core work/execution models | `backend/app/models/vash.py` — `Action` (L1004), `ActionAttempt` (L1120), plus work/run models | `backend/tests/postgres/test_vash_schema.py` |
| Notification decoding and replay | `backend/app/services/vash_event_stream.py` — channel (L27), payload decoder (L43), `LedgerEventStream` (L87), `current_position()` (L97), `read_after()` (L109) | `backend/tests/postgres/test_vash_event_stream.py` |
| Database trigger functions | `backend/alembic/versions/0012_vash_event_hardening.py` | `backend/tests/postgres/test_vash_event_stream.py` |

`VashRepository` contains the database access used by the Recorder and event stream. Important methods include `get_producer()`, `get_producer_instance()`, `list_producer_permissions()`, `find_event_by_idempotency()`, `add_event()`, `ensure_stream_counter()`, `lock_stream_counter()`, `advance_stream_counter()`, `list_events_after()`, and `get_stream_counter()`.

## 7. Focused verification

Run commands from the `backend/` directory in PowerShell. Use the isolated test database only for PostgreSQL integration tests.

### Unit/contract suite

```powershell
..\.venv\Scripts\python.exe -m pytest `
  tests/test_vash_event_contract.py `
  tests/test_vash_recorder_validation.py `
  tests/test_vash_event_hashing.py `
  tests/test_vash_payload_validation.py `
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

Stage 2 completion and close-out results on the implementation branch:

- Unit/contract suite: **207 passed**.
- Combined focused PostgreSQL suite: **52 passed** (51 Stage 2 tests plus the close-out idempotency-classification regression).
- S2.4 migration downgrade/upgrade round-trip succeeded on `ai_engineering_workspace_api_test`; the event-stream and persistence subset then reported **21 passed**.

These are recorded test reports, not a claim that this documentation update reran the tests. The broader repository suites had unrelated pre-existing failures and are not the Stage 2 acceptance gate.

**Database safety:** never run test migrations or PostgreSQL integration tests against the development database `ai_engineering_workspace`. The isolated database is `ai_engineering_workspace_api_test`.

## 8. Known limitations and explicit non-goals

These are intentional boundaries, not undocumented features to fill in independently:

1. **Producer authentication/registration:** no production authentication boundary currently constructs `ProducerContext`; no dedicated producer-instance registration service/API exists. Do not expose event ingestion until this trust boundary is designed and implemented.
2. **Producer-instance database relationship:** `ledger_events.producer_instance_key` is denormalized text. There is no composite foreign key from `(producer_id, producer_instance_key)` to `producer_instances`; the Recorder currently enforces this relationship.
3. **Profile scope:** `profile_scope_id` comes from the trusted producer registry. Project/profile-scope consistency remains unresolved and is not proven by the Recorder.
4. **Fencing:** there is no authoritative V1 token resolution/validation mechanism. A permission with `requires_fencing=True` is rejected. A non-fenced event persists a null fencing token.
5. **Notifications:** PostgreSQL `NOTIFY` is best-effort and not durable. The current code does not implement a long-running subscriber or acknowledgement mechanism.
6. **Append-only scope:** row triggers reject `UPDATE`/`DELETE`, but not `TRUNCATE` or privileged trigger disabling. Stronger role separation and tamper hardening are Stage 10.
7. **Reader/API:** S2.4 adds an internal forward-replay primitive only. Public Reader APIs and evidence packets are later work.
8. **Action/Attempt:** the schema exists, but Stage 3 lifecycle and fencing behavior is not implemented by Stage 2.

Do not silently remove these caveats from future documentation. When a limitation is resolved, update the relevant section with the implementation path, migration, and verification evidence.
