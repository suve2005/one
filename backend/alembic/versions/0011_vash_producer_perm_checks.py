"""Add missing producer permission check constraints to the Ledger.

Revision ID: 0011_vash_producer_perm_checks
Revises: 0010_vash_producer_instances

The Stage 1B migration created ``vash.producer_event_permissions`` without the
trust-class and assurance-grade CHECK constraints declared by the SQLAlchemy
model.  This migration adds them so the database enforces the same contract as
the model.  It is additive only and does not modify existing tables' data.
"""

from typing import Sequence, Union

from alembic import op


revision: str = "0011_vash_producer_perm_checks"
down_revision: Union[str, Sequence[str], None] = "0010_vash_producer_instances"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE vash.producer_event_permissions
        ADD CONSTRAINT ck_vash_producer_event_permissions_trust
        CHECK (
            trust_class IN (
                'provider_observed', 'runtime_observed', 'system_observed',
                'test_verified', 'orchestrator_assessed', 'agent_reported',
                'human_assessed', 'inferred', 'derived', 'stale_rejected'
            )
        )
        """
    )
    op.execute(
        """
        ALTER TABLE vash.producer_event_permissions
        ADD CONSTRAINT ck_vash_producer_event_permissions_assurance
        CHECK (
            assurance_grade IN ('claimed', 'observed', 'derived', 'attested')
        )
        """
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE vash.producer_event_permissions "
        "DROP CONSTRAINT ck_vash_producer_event_permissions_assurance"
    )
    op.execute(
        "ALTER TABLE vash.producer_event_permissions "
        "DROP CONSTRAINT ck_vash_producer_event_permissions_trust"
    )