"""Add project integration files table for tracking toolkit file installations.

This migration creates the project_integration_files table which tracks:
- Which files from the toolkit library are installed in each project
- Content hashes for conflict detection
- Integration status (installed, modified, conflicted, removed)
- Version tracking for integration provenance
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "0005_project_integration_files"
down_revision = "0004_project_selections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_integration_files",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "source_toolkit_path",
            sa.String(1024),
            nullable=False,
        ),
        sa.Column(
            "destination_project_path",
            sa.String(1024),
            nullable=False,
        ),
        sa.Column(
            "integration_type",
            sa.String(50),
            nullable=False,
        ),
        sa.Column(
            "content_hash",
            sa.String(64),
            nullable=False,
        ),
        sa.Column(
            "source_version",
            sa.String(40),
            nullable=True,
        ),
        sa.Column(
            "source_commit",
            sa.String(40),
            nullable=True,
        ),
        sa.Column(
            "toolkit_revision",
            sa.String(40),
            nullable=True,
        ),
        sa.Column(
            "installed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(20),
            server_default=sa.text("'installed'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="project_integration_files_project_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="project_integration_files_pkey"),
        sa.UniqueConstraint(
            "project_id",
            "source_toolkit_path",
            "destination_project_path",
            name="uq_project_integration_file",
        ),
    )

    # Create indexes for efficient lookups
    op.create_index(
        "ix_project_integration_files_project_id",
        "project_integration_files",
        ["project_id"],
    )
    op.create_index(
        "ix_project_integration_files_source_path",
        "project_integration_files",
        ["source_toolkit_path"],
    )
    op.create_index(
        "ix_project_integration_files_content_hash",
        "project_integration_files",
        ["content_hash"],
    )
    op.create_index(
        "ix_project_integration_files_status",
        "project_integration_files",
        ["status"],
    )
    op.create_index(
        "ix_project_integration_files_installed_at",
        "project_integration_files",
        ["installed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_project_integration_files_installed_at",
        table_name="project_integration_files",
    )
    op.drop_index(
        "ix_project_integration_files_status",
        table_name="project_integration_files",
    )
    op.drop_index(
        "ix_project_integration_files_content_hash",
        table_name="project_integration_files",
    )
    op.drop_index(
        "ix_project_integration_files_source_path",
        table_name="project_integration_files",
    )
    op.drop_index(
        "ix_project_integration_files_project_id",
        table_name="project_integration_files",
    )
    op.drop_table("project_integration_files")