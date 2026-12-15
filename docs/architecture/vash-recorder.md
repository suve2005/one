# Vash Recorder — Stage 2 Contract

Stage 2 builds the trusted path for accepting, validating, hashing, persisting, and preserving ledger events. It does not expose a public ingestion API or implement the Action/Attempt lifecycle.

### S2.1 — Event submission contract and producer validation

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

### S2.2 — Canonical serialization and event hashing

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

### S2.3 — Transactional Recorder persistence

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

### S2.4 — Append-only protection, notifications, and replay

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
