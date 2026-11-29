"""Add shared toolkit library sync tracking."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0002_add_library_sync"
down_revision = "0001_phase1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "library_sync",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "library_key",
            sa.String(100),
            server_default=sa.text("'personal-agent-toolkit'"),
            nullable=False,
        ),
        sa.Column("repository_url", sa.String(500), nullable=False),
        sa.Column("commit_hash", sa.String(40), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="library_sync_pkey"),
        sa.UniqueConstraint("library_key", name="library_sync_library_key_key"),
    )


def downgrade() -> None:
    op.drop_table("library_sync")