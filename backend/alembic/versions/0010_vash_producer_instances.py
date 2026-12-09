"""Add producer installations and original-source provenance to the Ledger.

Revision ID: 0010_vash_producer_instances
Revises: 0009_vash_foundation

This is a pre-release V1 contract adjustment: no Ledger events have been
persisted yet.  It adds the registered producer-instance identity required by
the Recorder and the two persisted original-source fields that participate in
the event hash.  It does not add the Recorder write path, sequencing,
idempotency, notifications or fencing machinery.
"""

from typing import Sequence, Union

from alembic import op


revision: str = "0010_vash_producer_instances"
down_revision: Union[str, Sequence[str], None] = "0009_vash_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # A producer instance is a registered installation of an authenticated
    # producer.  The composite uniqueness scope matches the existing
    # idempotency scope so the same instance key may exist under two producers
    # without ambiguity.
    op.execute(
        """
        CREATE TABLE vash.producer_instances (
            producer_instance_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            producer_id UUID NOT NULL
                REFERENCES vash.producer_registry(producer_id)
                ON DELETE RESTRICT,
            producer_instance_key TEXT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_vash_producer_instances_producer_key
                UNIQUE(producer_id, producer_instance_key),
            CONSTRAINT ck_vash_producer_instances_key_not_blank
                CHECK (length(btrim(producer_instance_key)) > 0)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_vash_producer_instances_producer_enabled "
        "ON vash.producer_instances(producer_id, enabled)"
    )

    # `source` remains the trusted producer_kind snapshot.  These two optional
    # columns preserve the producer-supplied original-source descriptor without
    # collapsing it into source or producer identity.  Absence is represented
    # deterministically by NULL in both columns.
    op.execute(
        "ALTER TABLE vash.ledger_events "
        "ADD COLUMN original_source_kind TEXT NULL"
    )
    op.execute(
        "ALTER TABLE vash.ledger_events "
        "ADD COLUMN original_source_identifier TEXT NULL"
    )
    op.execute(
        """
        ALTER TABLE vash.ledger_events
        ADD CONSTRAINT ck_vash_ledger_events_original_source_kind
        CHECK (
            original_source_kind IS NULL OR original_source_kind IN (
                'agent', 'runtime_adapter', 'provider_adapter',
                'verification_collector', 'orchestrator', 'supervisor',
                'profiler', 'human', 'system'
            )
        )
        """
    )
    op.execute(
        """
        ALTER TABLE vash.ledger_events
        ADD CONSTRAINT ck_vash_ledger_events_original_source_pair
        CHECK (
            (original_source_kind IS NULL
                AND original_source_identifier IS NULL)
            OR (original_source_kind IS NOT NULL
                AND original_source_identifier IS NOT NULL)
        )
        """
    )
    op.execute(
        """
        ALTER TABLE vash.ledger_events
        ADD CONSTRAINT ck_vash_ledger_events_original_source_identifier_length
        CHECK (
            original_source_identifier IS NULL
            OR char_length(original_source_identifier) BETWEEN 1 AND 255
        )
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE vash.ledger_events "
        "DROP CONSTRAINT ck_vash_ledger_events_original_source_identifier_length"
    )
    op.execute(
        "ALTER TABLE vash.ledger_events "
        "DROP CONSTRAINT ck_vash_ledger_events_original_source_pair"
    )
    op.execute(
        "ALTER TABLE vash.ledger_events "
        "DROP CONSTRAINT ck_vash_ledger_events_original_source_kind"
    )
    op.execute(
        "ALTER TABLE vash.ledger_events "
        "DROP COLUMN original_source_identifier"
    )
    op.execute(
        "ALTER TABLE vash.ledger_events DROP COLUMN original_source_kind"
    )

    op.execute("DROP INDEX ix_vash_producer_instances_producer_enabled")
    op.execute("DROP TABLE vash.producer_instances")
