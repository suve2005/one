"""Add created_at timestamps to project selection tables.

Revision ID: 0007_selection_timestamps
Revises: 0006_add_user_is_active
"""

from alembic import op
import sqlalchemy as sa


revision = "0007_selection_timestamps"
down_revision = "0006_add_user_is_active"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "project_agent_selections",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column(
        "project_skill_selections",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("project_skill_selections", "created_at")
    op.drop_column("project_agent_selections", "created_at")
