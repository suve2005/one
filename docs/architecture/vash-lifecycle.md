# Vash Action/Attempt Lifecycle — Stage 3 Package A

**Status:** implemented on the `ledger` branch. This package covers the internal Action/Attempt lifecycle only. Leases, fencing, runtime adapters, workspace isolation, O allocation integration and public APIs are not part of Package A.

### Scope and boundaries

An **Action** is one logical operation. An **Attempt** is one physical execution of that operation. Retries create new Attempts under the same Action; a genuinely new logical operation requires a new Action.

The service records lifecycle facts. O remains responsible for deciding whether to retry, reconcile, continue or abandon. Package A does not implement automatic retries, backoff scheduling, retry policy, external execution, model selection or provider/tool invocation.

Producer identity stays trusted input. Every public method accepts an internally constructed `ProducerContext`; the service never derives producer identity from caller-supplied request data. The missing production authentication/registration boundary remains a documented limitation, not something this package fabricates.

### Source files

| File | Responsibility |
|---|---|
| `backend/app/services/vash_action_lifecycle.py` | `ActionLifecycleService`, `ActionLifecycleError`, typed event names, status projections and guards |
| `backend/app/repositories/vash.py` | Logical-key lookup, Action/Attempt row locks, attempt listing and latest-attempt lookup |
| `backend/app/services/vash_recorder.py` | `append_event_in_transaction()` for caller-owned transactions; `append_event()` retains its Stage 2 standalone behaviour |
| `backend/tests/postgres/test_vash_action_lifecycle.py` | Focused PostgreSQL lifecycle, concurrency and rollback tests |

### Operations

| Method | Behaviour |
|---|---|
| `create_action(...)` | Resolve the request/project, validate related references, create the Action as `pending`, and append `action.created`. A duplicate `(request_id, logical_key)` returns the existing Action without another event. Different operation attributes under the same key raise `action_logical_key_conflict`. |
| `request_attempt(...)` | Lock the Action, guard the current state, allocate `attempt_number = latest + 1`, insert the Attempt as `requested`, set the Action to `pending`, and append `action.attempt.requested`. Retry is explicit; there is no scheduler. |
| `start_attempt(...)` | Guard `requested → running`, set `started_at`, project the Action to `running`, and append `action.attempt.started`. An Action bound to an Agent Run requires a validated execution authority (Package B); a control-only Action does not. |
| `record_outcome(...)` | Record `succeeded`, `failed`, `cancelled_confirmed` or `outcome_unknown` from `requested` or `running`. Success requires a prior `started`; failure, cancellation and unknown outcomes are also recordable directly from `requested` (for example a pre-execution abort). Sets outcome fields and `ended_at`, projects the Action, and appends the matching event. A run-bound Action requires a validated execution authority unless trusted control code passes `control_override=True`. |
| `reconcile_attempt(...)` | Guard `outcome_unknown → succeeded|failed|cancelled_confirmed` with explicit evidence, append `action.attempt.reconciled`, then append the terminal event whose `causation_event_id` is the reconciliation event. |
| `abandon_action(...)` | Guard that no Attempt is executing or unresolved (and that the latest Attempt is not a confirmed success), set `abandoned`, and append `action.abandoned`. Repeating the request is a no-op. |

### Status projection and guards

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

### Ledger event contract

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

### Transaction and concurrency model

Each public operation owns its transaction. The Action projection mutation and every Ledger event for that change are committed together through `RecorderValidationService.append_event_in_transaction()`, which performs the existing stream-counter lock, sequence allocation, hashing and insert without committing or rolling back. Any failure rolls the whole operation back, so a projection cannot commit without its event and an event cannot commit without its projection.

`append_event()` keeps the Stage 2 contract: it owns its commit, performs duplicate recovery only for `uq_vash_ledger_events_idempotency`, and re-raises unrelated integrity failures. The in-transaction path deliberately does not attempt duplicate recovery because that would require rolling back the caller's projection changes.

Concurrency controls:

- The Action row (`SELECT ... FOR UPDATE`) is the serialisation point. `request_attempt`, `start_attempt`, `record_outcome`, `reconcile_attempt` and `abandon_action` lock the Action before reading or changing attempt state.
- Attempt-number allocation happens under that lock, so concurrent requests cannot allocate the same number or create two in-flight Attempts. The existing `(action_id, attempt_number)` unique constraint remains a backstop.
- When both rows are needed, the Action is locked before the Attempt to keep lock ordering consistent.
- Duplicate Action creation uses `(request_id, logical_key)` plus the database unique index. A concurrent unique violation rolls back and re-reads the winning Action; unrelated integrity failures are re-raised.

### Crash, timeout, retry and reconciliation behaviour

| Situation | Behaviour |
|---|---|
| Process terminates after `requested` commits | The Attempt remains `requested` and the Action remains `pending`. No failure is inferred. The caller must explicitly resolve the Attempt; a retry is blocked meanwhile. |
| Process terminates after `running` commits | The Attempt remains `running`. The caller records `outcome_unknown` (or a confirmed outcome if it has evidence) and retries remain blocked until reconciliation. |
| External timeout where the operation may have taken effect | Record `outcome_unknown`. It is never silently converted to failure. |
| Evidence arrives for an unknown outcome | `reconcile_attempt()` records the evidence and the resolved terminal outcome; the Action summary updates in the same transaction. |
| Confirmed failure or cancellation | A new Attempt may be requested explicitly; it receives the next Attempt number under the same Action. |
| Missing terminal event | Nothing automatically fails the Attempt. There is no background reaper in this package. |
| Database failure between projection and event | The single transaction rolls both back. |

### Package A limitations

- Package A alone has no leases, fencing, ownership handoff or stale-worker protection; those are supplied by Package B. The Action row lock is database-local and short-lived; it is not an execution lease.
- No runtime adapter, external tool/provider invocation or workspace isolation.
- No public API routes and no production producer authentication/registration boundary.
- No automatic recovery/reaper for orphaned `requested` or `running` Attempts; resolution is an explicit caller decision.
- No retry policy. `idempotency_semantics` and `effect_type` are recorded for O to interpret; the service does not enforce `never_auto_retry` or `reconcile_before_retry`.
- Lifecycle events require the trusted producer to hold an enabled permission covering `action.*`.
- The service owns the transaction boundary for each operation; callers must not have unrelated uncommitted work in the same session.
