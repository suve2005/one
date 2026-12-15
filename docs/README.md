# Documentation Index

This index lists the active documentation for the AI Engineering Workspace / Vash repository.

## Where information belongs

- **Root `README.md`** — project overview, high-level architecture, technology stack, setup and run instructions.
- **`docs/roadmap.md`** — canonical stage numbering, stage status, architectural principles and scope boundaries.
- **`docs/handoff.md`** — current engineering state snapshot: current stage, completed work, known limitations and the next implementation step.
- **`docs/architecture/`** — stable technical architecture and contracts, split by responsibility.
- **`docs/decisions/`** — architecture decision records (one decision per file).
- **`docs/archive/`** — historical documents. Archived findings are historical and must be revalidated against current code before use.

## Active documents

| Document | Purpose |
|---|---|
| [`../README.md`](../README.md) | Project overview, high-level architecture, technology stack, setup and run instructions. |
| [`roadmap.md`](roadmap.md) | Canonical stage numbering, stage status, architectural principles and scope boundaries. |
| [`handoff.md`](handoff.md) | Current engineering state snapshot. |
| [`architecture/vash-ledger.md`](architecture/vash-ledger.md) | Vash overview, architectural boundaries, Stage 1 schema foundation, migration sequence, source map and verification entry points. |
| [`architecture/vash-recorder.md`](architecture/vash-recorder.md) | Stage 2 Recorder contract: event submission, canonical hashing, transactional persistence, idempotency, append-only protection and notifications. |
| [`architecture/vash-lifecycle.md`](architecture/vash-lifecycle.md) | Stage 3 Package A Action/Attempt lifecycle contract: operations, guards, status projection and transaction/concurrency model. |
| [`architecture/vash-execution.md`](architecture/vash-execution.md) | Stage 3 Package B execution ownership contract: workspace identity, write scopes, lease modes, acquisition/renewal/release/expiry, internal execution authority and fencing integration. |
| [`decisions/architecture-decision.md`](decisions/architecture-decision.md) | ADR-001: Technical Stack Selection for AI Engineering Workspace (status: Proposed). |
| [`archive/`](archive/) | Historical and superseded documents. |

## Historical documents

The `docs/archive/` directory retains historical handoffs, issue tracking, project brief and investigation reports.
These documents are not active instructions. Before relying on an archived statement, verify it against the current
code, the active architecture documents, and the roadmap.
