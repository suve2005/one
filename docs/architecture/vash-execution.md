# Vash Execution Ownership — Stage 3 Package B

**Status:** implemented on the `ledger` branch and verified together with Package A. This package adds temporary execution ownership, workspace/scope conflict rules, a monotonic fencing token and stale-worker rejection. It does not add scheduling, retries, a runtime adapter, filesystem interception, a Supervisor/reaper or a public API.

### Scope and boundaries

A lease grants one Agent Run temporary authority to work in a specific workspace and write scope. O still decides which run executes, when it retries and what an outcome means. The service records ownership facts and guards their use.

The package introduces two additive tables:

| Table | Purpose |
|---|---|
| `vash.execution_lease_domains` | One monotonic fencing-token counter per normalized workspace. |
| `vash.execution_leases` | One grant per acquisition: owner Agent Run, work item/request, workspace, normalized scope, mode, token, status and expiry. Released/expired rows are retained as history. |

The legacy `vash.work_item_leases` table is unchanged and is not used by this package. Its one-row-per-work-item shape cannot represent concurrent ownership of disjoint scopes in a shared workspace.

### Workspace identity and conflict domain

Ownership is keyed by the normalized `agent_runs.workspace_reference`, not by `work_item_id`:

- The reference is required for acquisition; a run without one receives `workspace_reference_required`.
- Backslashes become `/`, duplicate trailing separators are removed, the value is case-folded, and a value that resolves to a filesystem root is rejected.
- Two runs on different Work Items (or different requests) that resolve to the same workspace key share one conflict domain. This protects the same underlying directory across work items.
- Case-folding is conservative: two differently-cased references share a domain, which can only add conflicts, never remove one.

### V1 write-scope contract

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

### Lease modes

Participation mode selects the lease mode. Existence alone never grants write authority:

| `agent_runs.participation_mode` | Lease mode | Behaviour |
|---|---|---|
| `write` | `write` | Conflicts with overlapping writers and with any verification lease. |
| `read_only` | `read` | Never blocks writers or other readers. |
| `support` | `read` | Same as read-only. |
| `verification` | `verification` | Conservatively conflicts with every write or verification lease in the workspace. |

Verification is workspace-wide because Stage 5 snapshots do not exist: a verification run must not execute against a mutable workspace while writers can invalidate its evidence, and a writer must not start while verification is running. Read leases do not block verification (they cannot mutate the workspace).

### Acquisition, renewal, release and expiry

| Operation | Contract |
|---|---|
| `acquire(...)` | Resolve request/work item/run and confirm the run belongs to both. Lock the Agent Run, then the workspace domain, then existing leases. Reject a conflicting active lease (`workspace_conflict`). Lazily mark expired active leases `released` with reason `expired`. Allocate the next fencing token, insert the lease, update the run's `fencing_token`/`lease_owner_key`/`lease_expires_at`, and append `lease.acquired` in the same transaction. |
| Re-acquire | A still-valid lease for the same run, workspace, mode and scope is returned without another event or token. A run holding a different active authority receives `run_already_leased`. |
| `renew(...)` | Requires the current owner and an authority that matches the persisted row. Extends `expires_at` using database time. Owner and token never change. An expired lease is not revived (`stale_execution_authority`) and renewal emits no event. |
| `release(...)` | Requires the current owner. Sets `released`, `released_at` and a bounded reason, clears the run's lease snapshot when its token still matches, and appends one `lease.released` event. Repeating the release is a no-op. |
| Expiry | Evaluated with PostgreSQL's clock during acquisition and authority validation. An expired lease cannot authorize or renew. Takeover is allowed and allocates a newer token. Expiry never auto-fails an Action or Attempt. |

Fencing tokens are monotonic per workspace domain. Allocation uses `max(persisted counter, every token still visible in the workspace) + 1`, so a domain row that lagged its lease history cannot reuse an old owner's token. There is no global-maximum-token check.

### Internal execution authority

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

### Recorder and lifecycle integration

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

### Lease events

Only two lease events exist:

| Event | Payload |
|---|---|
| `lease.acquired` | `lease_id`, `agent_run_id`, `work_item_id`, `workspace_key`, `lease_mode`, `fencing_token`, `expires_at`, normalized `scope`, and `previous_lease_id`/`previous_fencing_token` on takeover |
| `lease.released` | `lease_id`, `agent_run_id`, `workspace_key`, `lease_mode`, `fencing_token`, bounded `reason` |

Routine renewal and routine expiry emit no event. Lease state and its event commit in one transaction through `append_event_in_transaction()`. Payloads are bounded and contain no prompts, transcripts, secrets or large outputs.

### Transaction and locking model

- Lock order: Agent Run → workspace domain → lease rows. The Action lifecycle locks Action → Attempt before re-validating an authority, which then locks Agent Run → lease; no cycle exists because lease operations never wait on Actions.
- Competing acquisitions in one workspace serialise on the domain row; different workspaces do not block each other.
- Disjoint path scopes in one workspace may be held simultaneously; overlapping scopes and workspace-wide (ambiguous) scopes conflict with anything else in that workspace.
- Concurrent acquisitions for the same Agent Run are idempotent: the losing request returns the already granted authority without a second lease row or event.
- Authority validation holds the run and lease locks until the caller's transaction ends, so a concurrent release cannot slip between validation and the write.
- Idempotency keys are deterministic: `lease.acquired:<lease_id>` and `lease.released:<lease_id>`.
- A lease row and its `lease.acquired`/`lease.released` event commit together. If the event cannot be validated (for example the producer lacks the `lease.*` permission), the lease/domain change rolls back with it; no partial persistence is possible.

### Package B source files

| File | Responsibility |
|---|---|
| `backend/app/services/vash_lease.py` | `LeaseService`, `LeaseGrant`, `LeaseError`; acquire/renew/release/validate |
| `backend/app/services/vash_authority.py` | `ExecutionAuthority`, `AuthorityValidationError`, lease re-validation |
| `backend/app/services/vash_workspace_scope.py` | V1 scope parsing, normalization and overlap rules |
| `backend/app/models/vash_execution.py` | `ExecutionLease`, `ExecutionLeaseDomain`, `WorkItemLease`, `Action`, `ActionAttempt` |
| `backend/app/repositories/vash.py` | Run/lease/domain locks, database clock, lease queries |
| `backend/app/services/vash_recorder.py` | Fenced validation and server-side token injection |
| `backend/app/services/vash_action_lifecycle.py` | Worker authority checks on start/outcome |
| `backend/alembic/versions/0013_vash_execution_leases.py` | Additive lease tables and indexes |
| `backend/tests/postgres/test_vash_execution_lease.py` | Focused lease, conflict, expiry, takeover, fencing, concurrency and rollback tests |
