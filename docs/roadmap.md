# Vash Ledger — Implementation Roadmap Summary

The goal is to build **Vash Ledger and its supporting infrastructure inside the existing Vash application**. The Ledger will become the reliable source of structured history and evidence for Vash's operations: what happened, which agent or runtime produced it, what can be trusted about it, and what evidence supports the current state.

It is not intended to become another Orchestrator. **O remains the central decision-maker**, while the Ledger provides the reliable records and information O needs to make decisions.

## 1. Core architecture principles

- **One Orchestrator:** O controls workflow, task allocation, agent roles and exact model assignments. Agents are specialist workers, not independent schedulers.
- **Deterministic recording:** All events enter through a trusted Recorder. Agents and models do not write directly to PostgreSQL or assign themselves trusted identities.
- **Reliable history:** PostgreSQL is the canonical structured store. Events need validation, idempotency, ordered cursors and integrity protection.
- **Safe execution tracking:** A logical Action is distinct from each physical Attempt. Retries, uncertain outcomes, leases and stale workers must be handled safely.
- **Evidence-based verification:** Verification must refer to the exact workspace snapshot, task revision and scope that were tested.
- **Bounded reads:** A Reader produces reproducible evidence packets and current-state views instead of making O replay the entire event history.
- **Supporting components stay in their lanes:** Profiler derives model-performance information; Supervisor detects mechanical issues and resource signals. Neither takes over O's decision-making.

The design also avoids turning the Ledger into a massive log archive. It should retain useful structured events, observations, references and hashes rather than routinely storing full conversations, complete diffs or every heartbeat.

## 2. Implementation sequence

The roadmap has 11 stages, including an initial preparation stage:

1. **Current-state audit:** Inspect the actual repository, database, migrations, existing application features and runtime capabilities. Establish what already exists and what is still unknown.
2. **Core schema integration:** Map Vash's logical entities to the existing application and introduce the first safe database structures without duplicating existing users, projects or configuration.
3. **Recorder:** Build the trusted event-ingestion path, including producer permissions, validation, idempotency, ordered event storage and hash-chain integrity.
4. **Action/Attempt lifecycle:** Implement execution state tracking, leases, fencing and recovery when an external operation's outcome is uncertain.
5. **Runtime adapter:** Connect verified OpenCode/runtime events to the Recorder without assuming unsupported telemetry is available.
6. **Workspace evidence and verification:** Record compact file-change observations and snapshots, then bind verification results to the exact state tested.
7. **Reader and evidence packets:** Build deterministic, bounded reads that O and the application can use reliably.
8. **O allocation integration:** Record O's assignments and decisions, together with the evidence and configuration references behind them.
9. **Profiler:** Develop task-level model-performance profiles and prediction calibration using comparable, verified evidence.
10. **Supervisor, quota and UI integration:** Add mechanical execution monitoring, resource/quota observations and read APIs for the existing frontend.
11. **Integrity hardening:** Complete database privilege controls, external signed checkpoints, backup/recovery procedures and operational safeguards.

## 3. How development will work

There are two interchangeable working modes:

- **Study and build:** Learn the concepts needed for the current stage, connect them to Vash's design and code, then implement them. The intention is to learn through building rather than follow a separate textbook course.
- **Agentic build:** Use ChatGPT for architecture interpretation, data contracts, core implementation and review, while OpenCode handles repository inspection, tests, debugging and targeted code changes.

Both modes follow the same implementation order and acceptance criteria. We can switch between them without restarting completed work.

## 4. Important constraints

Vash will extend the existing application rather than create a second Ledger application or database. Existing authentication, projects, libraries, engine configuration and frontend functionality must be preserved.

The proposed SQL schema is a design reference, not something to blindly execute against the current database. Existing IDs, ORM models and Alembic migrations must first be reconciled. Git changes, migrations and database operations must also be protected and independently verified.

## 5. Where development starts

The first task is **Stage 0: Current-state and capability mapping**.

Before implementing the Ledger schema, we need to understand the current `ledger` branch, local working tree, PostgreSQL structure, existing application models, migration history and what OpenCode actually exposes.

The result should be a verified baseline and a clear compatibility/gap report. Only then do we move into the first database implementation.

**Overall direction:** Build the Ledger as a dependable foundation for Vash's execution history, evidence, verification and future decision-making — incrementally, inside the existing application, without changing O's architectural role or introducing unnecessary complexity.