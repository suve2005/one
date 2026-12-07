# Workstream Ownership

## Ledger — user-owned workstream

Owns the Vash Ledger and its PostgreSQL-backed persistence foundation,
including schema, migrations, data contracts, and Ledger-side interfaces.

## Orchestrator — teammate-owned workstream

Owns Orchestrator-side work that does not require PostgreSQL changes.

The Orchestrator workstream must not independently modify Ledger tables,
Alembic migrations, database session/configuration, or Ledger persistence
contracts. If an Orchestrator requirement needs a database change, raise it
as an interface request for coordination with the Ledger owner.

## Shared boundary

Both workstreams must coordinate changes to shared API/event contracts,
identifiers, status semantics, and integration points before implementation.

## No assumed algorithm ownership

These ownership boundaries do not authorize either workstream or an external
assistant to invent deterministic algorithms. Algorithm design remains
outside scope unless explicitly agreed by the project owners.
