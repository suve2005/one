# Vash — Implementation Roadmap

The goal is to build Vash's execution history and evidence infrastructure inside the existing AI Engineering Workspace application. The Ledger is the reliable structured record of what happened and what evidence supports it; it is not another Orchestrator.

**Numbering convention:** Stage 0 is the initial repository/capability audit. Stage 1 is core schema integration. Stage 2 is the Recorder. This is the convention used by `docs/handoff.md` and the implementation discussions. Older notes that numbered the audit as Stage 1 and shifted subsequent stages by one are superseded by this roadmap.

## 1. Architectural principles

- **One Orchestrator:** O controls workflow, task allocation, worker roles, and model assignments. Specialist agents do not become independent schedulers.
- **Trusted recording:** events enter through the Recorder boundary. Producers do not assign their own trusted identity, stream sequence, trust class, or hashes.
- **Durable history:** PostgreSQL is the canonical structured store. Event validation, idempotency, sequence allocation, and hash-chain integrity belong to the Recorder.
- **Safe execution tracking:** a logical Action is distinct from each physical Attempt. Retries, leases, fencing, and uncertain external outcomes require explicit lifecycle rules.
- **Evidence-bound verification:** verification results must refer to the exact workspace/task state and scope that were tested.
- **Bounded reads:** future Reader/evidence-packet work should provide reproducible bounded views instead of requiring O to replay the whole event history.
- **Supporting components stay in their lanes:** Profiler derives model-performance information; Supervisor detects mechanical execution/resource signals. Neither takes over O's decisions.
- **Avoid log-archive bloat:** retain useful structured events, observations, references, and hashes rather than routinely storing full conversations, complete diffs, or every heartbeat.

## 2. Stages and status

| Stage | Name | Objective | Status |
|---|---|---|---|
| 0 | Current-state and capability audit | Inspect the repository, database, migrations, application models, and runtime capabilities. Establish the verified baseline and compatibility gaps. | Completed as the initial baseline |
| 1 | Core schema integration | Map Vash entities to the existing application and add the initial work/execution and supporting database structures without duplicating application identities. | Implemented (`0008_vash_core`, `0009_vash_foundation`) |
| 2 | Recorder and durable event contract | Validate producer submissions, canonicalize and hash events, persist them transactionally with idempotency and per-stream order, protect persisted events, and provide notification/replay primitives. | S2.1–S2.4 implemented; see [`architecture/vash-recorder.md`](architecture/vash-recorder.md) |
| 3 | Action/Attempt lifecycle | Implement logical Action and physical Attempt lifecycles, execution ownership/leases, fencing, retries, and recovery when an external operation's outcome is uncertain. | Packages A and B implemented and verified together; runtime adapter and remaining recovery work are later |
| 4 | Runtime adapter | Connect verified OpenCode/runtime events to the trusted Recorder without assuming telemetry the runtime does not expose. | Later |
| 5 | Workspace evidence and verification | Record compact workspace/file-change observations and snapshots, and bind verification results to the exact state tested. | Later |
| 6 | Reader and evidence packets | Build deterministic, bounded reads and reproducible evidence packets for O and application consumers. | Later |
| 7 | O allocation integration | Record O's assignments and decisions with the evidence and configuration references behind them. | Later |
| 8 | Profiler | Develop task-level model-performance profiles and prediction calibration from comparable, verified evidence. | Later |
| 9 | Supervisor, quota, and UI integration | Add mechanical execution monitoring, resource/quota observations, and read APIs for the existing frontend. | Later |
| 10 | Integrity hardening | Add database privilege controls, external signed checkpoints, backup/recovery procedures, and operational safeguards. | Later |

### 2.1 Stage 2 sub-stages

| Sub-stage | Responsibility | Status |
|---|---|---|
| S2.1 | Event submission contract and producer validation | Implemented |
| S2.2 | Deterministic serialization and event hashing | Implemented |
| S2.3 | Transactional persistence, sequence allocation, hash-chain continuation, and idempotency | Implemented |
| S2.4 | Append-only row protection, post-commit PostgreSQL notifications, and persisted forward replay | Implemented |

S2.4's accepted notification contract is channel `vash_ledger_events` with JSON fields `event_id`, `stream_id`, and `stream_seq`. Notifications are wake-up signals; replay from the persisted event stream is authoritative. See [`architecture/vash-recorder.md`](architecture/vash-recorder.md) for the full contract and limitations.

### 2.2 Stage 3 sub-stages

| Sub-stage | Responsibility | Status |
|---|---|---|
| 3A | Internal Action/Attempt lifecycle, guarded transitions, atomic Ledger events, unknown-outcome reconciliation and explicit abandonment | Implemented (see [`architecture/vash-lifecycle.md`](architecture/vash-lifecycle.md)) |
| 3B | Execution ownership, leases, fencing and stale-worker protection | Implemented and verified together with 3A (see [`architecture/vash-execution.md`](architecture/vash-execution.md)) |

Stage 3 is marked complete only because Packages 3A and 3B were verified together (lifecycle tests plus the execution-lease suite). Neither package implements automatic retries, backoff scheduling, runtime adapters, filesystem interception, public APIs, a Supervisor/reaper or O allocation integration. Recovery of orphaned executions is an explicit caller decision; automated recovery remains later work.

## 3. Current implementation boundaries

The Stage 2 Recorder is an internal trusted service, not a public ingestion API. A production authentication/registration boundary for constructing `ProducerContext` is still missing. Fencing is implemented for fenced event types through an internal `ExecutionAuthority`; submissions still cannot supply tokens. These are known prerequisites/limitations, not permission to invent a substitute implementation.

Stage 3 Packages A and B provide the internal Action/Attempt lifecycle and execution ownership on top of the existing execution tables plus the additive `execution_leases`/`execution_lease_domains` tables: guarded transitions, atomic Ledger events, workspace/scope conflict rules, monotonic fencing tokens, and stale-worker rejection. The lease suite also covers concurrent disjoint scopes in one workspace, concurrent overlapping scopes, concurrent isolated workspaces, idempotent concurrent acquisition for one run, ambiguous-scope conservatism, and rollback of a lease row when its Ledger event cannot be validated. The legacy `work_item_leases` table is unchanged and unused. Ownership is advisory to cooperating backend code; there is no filesystem or runtime interception, Supervisor or reaper.

Broader tamper hardening, including privilege separation and protection against privileged trigger disabling or `TRUNCATE`, belongs to Stage 10. S2.4 currently provides row-level `UPDATE`/`DELETE` protection only.

## 4. Development workflow

Two working modes are supported:

- **Study and build:** learn the concepts required for the current stage, relate them to Vash's design, then implement.
- **Agentic build:** use the architecture/reference docs and focused instructions as durable context; use repository agents/tools for inspection, implementation, and tests; review completion reports against the actual code and tests.

Both modes follow the same stages and acceptance boundaries. A completed stage should leave behind:

1. Its accepted scope and decisions in the architecture/reference documents.
2. A current handoff status and next stage.
3. A concise implementation file map.
4. Focused verification commands and actual outcomes.
5. Explicit unresolved limitations and approval gates.

Keep tests proportionate: test the important invariants and risky boundaries rather than adding a separate test for every trivial permutation. Use PostgreSQL for PostgreSQL-specific transactions, triggers, concurrency, and migration behavior.

## 5. Database and repository safety

- Extend the existing application and database; do not create a parallel Vash identity or project system.
- Reconcile ORM models with Alembic migrations before schema changes.
- Use `ai_engineering_workspace_api_test` for isolated PostgreSQL integration tests.
- Never run migration experiments or PostgreSQL integration tests against the development database `ai_engineering_workspace`.
- Do not modify the separate contributor-owned root handoff documents `LEDGER_COMPATIBILITY_REPORT.md` and `ORCHESTRATOR_HANDOFF_SUMMARY.md` when updating Ledger documentation.
- Do not commit, push, reset, clean, or discard work unless the repository owner explicitly directs it.
