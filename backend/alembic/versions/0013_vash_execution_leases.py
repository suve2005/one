"""Add execution lease domains and execution leases for Stage 3B.

Revision ID: 0013_vash_execution_leases
Revises: 0012_vash_event_hardening

The Stage 1 ``work_item_leases`` table holds one row per work item and cannot
represent concurrent ownership of disjoint scopes in a shared workspace.  Stage
3B adds two tables instead:

* ``execution_lease_domains`` holds one monotonic fencing-token counter per
  normalized workspace.  Acquisition locks the row, so competing acquisitions
  inside a workspace serialise without a global lock.
* ``execution_leases`` records each grant: owner Agent Run, work item/request,
  workspace, normalized write scope, fencing token, status and expiry.  Expired
  and released rows are retained as history; takeover inserts a new row with a
  higher token.

``work_item_leases`` is intentionally left unchanged.  No existing migration is
edited.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0013_vash_execution_leases"
down_revision: Union[str, Sequence[str], None] = "0012_vash_event_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "vash"

JSON_OBJECT_DEFAULT = sa.text("'{}'::jsonb")


def upgrade() -> None:
    op.create_table(
        "execution_lease_domains",
        sa.Column("workspace_key", sa.Text(), primary_key=True),
        sa.Column(
            "last_fencing_token",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "last_fencing_token >= 0",
            name="ck_vash_execution_lease_domains_token",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "execution_leases",
        sa.Column(
            "lease_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("workspace_key", sa.Text(), nullable=False),
        sa.Column(
            "agent_run_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("lease_mode", sa.Text(), nullable=False),
        sa.Column(
            "write_scope",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.Column("fencing_token", sa.BigInteger(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
        sa.Column(
            "acquired_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("release_reason", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_key"],
            [f"{SCHEMA}.execution_lease_domains.workspace_key"],
            name="fk_vash_execution_leases_domain",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            [f"{SCHEMA}.agent_runs.agent_run_id"],
            name="fk_vash_execution_leases_agent_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["work_item_id"],
            [f"{SCHEMA}.work_items.work_item_id"],
            name="fk_vash_execution_leases_work_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            [f"{SCHEMA}.work_requests.request_id"],
            name="fk_vash_execution_leases_request",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "lease_mode IN ('write', 'read', 'verification')",
            name="ck_vash_execution_leases_mode",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'released')",
            name="ck_vash_execution_leases_status",
        ),
        sa.CheckConstraint(
            "fencing_token >= 0",
            name="ck_vash_execution_leases_fencing_token",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(write_scope) = 'object'",
            name="ck_vash_execution_leases_write_scope_object",
        ),
        schema=SCHEMA,
    )

    op.create_index(
        "ix_vash_execution_leases_workspace_status",
        "execution_leases",
        ["workspace_key", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_execution_leases_request",
        "execution_leases",
        ["request_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "uq_vash_execution_leases_active_agent_run",
        "execution_leases",
        ["agent_run_id"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_vash_execution_leases_active_agent_run",
        table_name="execution_leases",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_vash_execution_leases_request",
        table_name="execution_leases",
        schema=SCHEMA,
    )
    op.drop_index(
        "ix_vash_execution_leases_workspace_status",
        table_name="execution_leases",
        schema=SCHEMA,
    )
    op.drop_table("execution_leases", schema=SCHEMA)
    op.drop_table("execution_lease_domains", schema=SCHEMA)
