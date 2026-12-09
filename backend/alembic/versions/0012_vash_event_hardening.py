"""Protect persisted ledger events and notify consumers after commit.

Revision ID: 0012_vash_event_hardening
Revises: 0011_vash_producer_perm_checks

Scope (S2.4):

* ``vash.ledger_events`` is append-only.  A row trigger rejects UPDATE and
  DELETE after the Recorder has persisted an event.  INSERT remains available,
  and the mutable ``vash.event_stream_counters`` row is deliberately untouched.
* A committed insert emits a best-effort wake-up on the PostgreSQL
  ``vash_ledger_events`` channel.  PostgreSQL delivers ``NOTIFY`` payloads only
  after the inserting transaction commits, and discards them on rollback.

Notifications are wake-up signals, not the source of truth.  Consumers recover
from the persisted event stream using each event's authoritative
``stream_id``/``stream_seq`` position.

Row triggers do not intercept ``TRUNCATE``, and a table owner can disable a
trigger.  Database-owner privilege separation and broader tamper hardening are
Stage 11 work and are intentionally not introduced here.
"""

from typing import Sequence, Union

from alembic import op


revision: str = "0012_vash_event_hardening"
down_revision: Union[str, Sequence[str], None] = "0011_vash_producer_perm_checks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION vash.reject_ledger_event_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION
                'vash.ledger_events is append-only; % is not permitted',
                TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_vash_ledger_events_append_only
        BEFORE UPDATE OR DELETE ON vash.ledger_events
        FOR EACH ROW
        EXECUTE FUNCTION vash.reject_ledger_event_mutation()
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION vash.notify_ledger_event_inserted()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            PERFORM pg_notify(
                'vash_ledger_events',
                json_build_object(
                    'event_id', NEW.event_id,
                    'stream_id', NEW.stream_id,
                    'stream_seq', NEW.stream_seq
                )::text
            );
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_vash_ledger_events_notify
        AFTER INSERT ON vash.ledger_events
        FOR EACH ROW
        EXECUTE FUNCTION vash.notify_ledger_event_inserted()
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_vash_ledger_events_notify "
        "ON vash.ledger_events"
    )
    op.execute("DROP FUNCTION IF EXISTS vash.notify_ledger_event_inserted()")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_vash_ledger_events_append_only "
        "ON vash.ledger_events"
    )
    op.execute("DROP FUNCTION IF EXISTS vash.reject_ledger_event_mutation()")
