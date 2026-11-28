"""Initial database schema.

Revision ID: 20240101_initial
Revises:
Create Date: 2024-01-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20240101_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    """Upgrade schema."""
    # Create users table
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("github_id", sa.Integer(), nullable=True),
        sa.Column("github_username", sa.String(length=255), nullable=True),
        sa.Column("github_email", sa.String(length=255), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("is_superuser", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("uuid"),
        sa.UniqueConstraint("github_id"),
        sa.UniqueConstraint("github_username"),
        sa.UniqueConstraint("github_email"),
        sa.UniqueConstraint("email"),
    )
    op.create_index(op.f("ix_users_github_id"), "users", ["github_id"], unique=True)
    op.create_index(
        op.f("ix_users_github_username"), "users", ["github_username"], unique=True
    )
    op.create_index(op.f("ix_users_id"), "users", ["id"], unique=False)
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    # Create projects table
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("github_repo_id", sa.Integer(), nullable=True),
        sa.Column("owner", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=511), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("private", sa.Boolean(), nullable=False),
        sa.Column("local_path", sa.String(length=1024), nullable=False),
        sa.Column("is_cloned", sa.Boolean(), nullable=False),
        sa.Column("default_branch", sa.String(length=255), nullable=False),
        sa.Column("language", sa.String(length=100), nullable=True),
        sa.Column("stars", sa.Integer(), nullable=False),
        sa.Column("clone_in_progress", sa.Boolean(), nullable=False),
        sa.Column("clone_error", sa.Text(), nullable=True),
        sa.Column(
            "github_webhook_url", sa.String(length=1024), nullable=True
        ),
        sa.Column("settings", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("cloned_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("uuid"),
        sa.UniqueConstraint("full_name"),
    )
    op.create_index(
        op.f("ix_projects_github_repo_id"),
        "projects",
        ["github_repo_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_projects_local_path"), "projects", ["local_path"], unique=True
    )
    op.create_index(
        op.f("ix_projects_owner"), "projects", ["owner"], unique=False
    )
    op.create_index(
        op.f("ix_projects_full_name"), "projects", ["full_name"], unique=True
    )

    # Create clone_jobs table
    op.create_table(
        "clone_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),#note an issue it must be uuid
        sa.Column("branch", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=50), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_clone_jobs_project_id"), "clone_jobs", ["project_id"])
    op.create_index(op.f("ix_clone_jobs_status"), "clone_jobs", ["status"])


def downgrade():
    """Downgrade schema."""
    op.drop_index(op.f("ix_clone_jobs_status"), table_name="clone_jobs")
    op.drop_index(op.f("ix_clone_jobs_project_id"), table_name="clone_jobs")
    op.drop_table("clone_jobs")

    op.drop_index(op.f("ix_projects_full_name"), table_name="projects")
    op.drop_index(op.f("ix_projects_owner"), table_name="projects")
    op.drop_index(op.f("ix_projects_local_path"), table_name="projects")
    op.drop_index(op.f("ix_projects_github_repo_id"), table_name="projects")
    op.drop_table("projects")

    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_index(op.f("ix_users_id"), table_name="users")
    op.drop_index(
        op.f("ix_users_github_username"), table_name="users"
    )
    op.drop_index(op.f("ix_users_github_id"), table_name="users")
    op.drop_table("users")