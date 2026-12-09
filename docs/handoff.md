# Vash — Current Engineering Handoff

**Working branch:** `ledger`  
**Last updated:** 2026-12-09  
**Scope:** Current Vash/Ledger implementation status and next stage.

This is the current handoff snapshot, not a chronological log of every implementation session. The detailed contracts and file map live in [`architecture/vash-ledger.md`](architecture/vash-ledger.md). The active sequence is in [`roadmap.md`](roadmap.md).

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
| Stage 3 | Action/Attempt lifecycle, leases, fencing, uncertain-outcome recovery | Next |

Stage numbering is defined in [`roadmap.md`](roadmap.md). Do not use the older numbering that called the Recorder Stage 3 and shifted later stages.

## 3. Stage 1 — Database foundation

The initial Vash execution schema is in migration `0008_vash_core_work_execution.py` (revision `0008_vash_core`). It creates the core work/execution tables, including `actions`, `action_attempts`, and `work_item_leases`.

Migration `0009_vash_supporting_foundation.py` (revision `0009_vash_foundation`) adds the supporting producer, resource, stream-counter, ledger-event, and model-assessment tables.

The core models are in:

- `backend/app/models/vash.py`
- `backend/app/models/vash_foundation.py`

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

For full behavior, field lists, hash details, exact repository methods, tests, and limitations, read [`architecture/vash-ledger.md`](architecture/vash-ledger.md).

## 5. Migration state

The inspected Vash migration chain is:

1. `0008_vash_core`
2. `0009_vash_foundation`
3. `0010_vash_producer_instances`
4. `0011_vash_producer_perm_checks`
5. `0012_vash_event_hardening`

The inspected branch head is `0012_vash_event_hardening`. Check the local `alembic heads` and `alembic current` before database work. Do not infer the development database revision from the test database or from this handoff.

## 6. Verification record

Focused Stage 2 results after S2.4 and the close-out error-classification review:

- Unit/contract tests: **207 passed**.
- Combined relevant PostgreSQL tests: **52 passed** (51 Stage 2 tests plus the close-out regression).
- S2.4 migration downgrade/upgrade round-trip succeeded on the isolated test database; the event-stream and persistence subset then reported **21 passed**.

The focused tests are the Stage 2 verification gate. The broader repository suites have unrelated pre-existing failures; do not expand this Ledger task into fixing unrelated Orchestrator or application test failures.

PostgreSQL test database:

```powershell
$env:DB_NAME = 'ai_engineering_workspace_api_test'
```

Never use `ai_engineering_workspace` for tests or migration experiments. See the architecture reference for exact focused pytest commands.

## 7. Known limitations — do not silently work around

1. No production authentication boundary currently creates `ProducerContext`; the trusted producer-instance registration/authentication binding is incomplete. Do not expose a public event-ingestion API until this is addressed.
2. `ledger_events` has no composite FK to `producer_instances`; producer-instance ownership is enforced by the Recorder.
3. `profile_scope_id` is copied from the producer registry. Project/profile-scope consistency is unresolved.
4. Fencing is not implemented. Events requiring fencing are rejected; non-fenced events use a null fencing token.
5. Append-only protection rejects row `UPDATE` and `DELETE`, but does not block `TRUNCATE` or a privileged owner disabling triggers. Broader privilege/tamper hardening is Stage 10.
6. Notifications are not durable and there is no long-running listener/acknowledgement service yet.
7. S2.4 replay is an internal primitive, not a public Reader API or evidence-packet implementation.

## 8. Next work

**Next: Stage 3 — Action/Attempt lifecycle.** The database already has the core Action, Attempt, and lease structures from Stage 1, but the runtime lifecycle and authority semantics still need to be implemented.

Stage 3 must be designed against the existing schema and Ledger contracts. In particular, do not invent a fencing algorithm or lifecycle transition rules in a documentation-only update. Establish the required state model, attempt relationships, lease/authority rules, and uncertain-outcome behavior before implementation.

No Stage 2 work should be reopened unless code review or a concrete failure identifies a defect in the accepted contract.
