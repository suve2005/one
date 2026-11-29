"""Add the active flag expected by the User ORM model.

Revision ID: 0006_add_user_is_active
Revises: 0005_project_integration_files
"""

from alembic import op
import sqlalchemy as sa


revision = "0006_add_user_is_active"
down_revision = "0005_project_integration_files"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing rows receive TRUE; new rows use the same server-side default.
    op.add_column(
        "users",
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "is_active")
