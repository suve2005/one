
"""Initial Phase 1 database schema.

Revision ID: 0001_phase1
Revises:
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0001_phase1"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Users
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("display_name", sa.String(100)),
        sa.Column("email", sa.String(255)),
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
        sa.PrimaryKeyConstraint("id", name="users_pkey"),
    )

    # 2. GitHub connections
    op.create_table(
        "github_connections",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("github_user_id", sa.BigInteger(), nullable=False),
        sa.Column("github_username", sa.String(100), nullable=False),
        sa.Column("credential_ref", sa.String(255), nullable=False),
        sa.Column(
            "connected_at",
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
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="github_connections_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name="github_connections_pkey",
        ),
        sa.UniqueConstraint(
            "github_user_id",
            name="github_connections_github_user_id_key",
        ),
        sa.UniqueConstraint(
            "user_id",
            name="github_connections_user_id_key",
        ),
    )

    # 3. Projects
    op.create_table(
        "projects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("github_connection_id", postgresql.UUID(as_uuid=True)),
        sa.Column("github_repo_id", sa.BigInteger(), nullable=False),
        sa.Column("repo_full_name", sa.String(511), nullable=False),
        sa.Column("repo_url", sa.Text(), nullable=False),
        sa.Column("default_branch", sa.String(255)),
        sa.Column("local_path", sa.Text(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["github_connection_id"],
            ["github_connections.id"],
            name="projects_github_connection_id_fkey",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="projects_user_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="projects_pkey"),
    )

    op.create_index(
        "uq_projects_local_path",
        "projects",
        [sa.text("lower(local_path)")],
        unique=True,
    )
    op.create_index("ix_projects_user_id", "projects", ["user_id"])
    op.create_index(
        "ix_projects_github_repo_id",
        "projects",
        ["github_repo_id"],
    )
    op.create_index(
        "ix_projects_github_connection_id",
        "projects",
        ["github_connection_id"],
    )

    # 4. Clone jobs
    op.create_table(
        "clone_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.String(20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "progress",
            sa.SmallInteger(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("current_step", sa.String(100)),
        sa.Column("error_message", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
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
        sa.CheckConstraint(
            "progress >= 0 AND progress <= 100",
            name="clone_jobs_progress_check",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'cloning', 'completed', 'failed', 'cancelled')",
            name="clone_jobs_status_check",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="clone_jobs_project_id_fkey",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="clone_jobs_pkey"),
    )

    op.create_index(
        "ix_clone_jobs_project_created",
        "clone_jobs",
        ["project_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_clone_jobs_status",
        "clone_jobs",
        ["status"],
    )
    op.create_index(
        "uq_clone_jobs_one_active_per_project",
        "clone_jobs",
        ["project_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending', 'cloning')"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_clone_jobs_one_active_per_project",
        table_name="clone_jobs",
    )
    op.drop_index("ix_clone_jobs_status", table_name="clone_jobs")
    op.drop_index(
        "ix_clone_jobs_project_created",
        table_name="clone_jobs",
    )
    op.drop_table("clone_jobs")

    op.drop_index(
        "ix_projects_github_connection_id",
        table_name="projects",
    )
    op.drop_index(
        "ix_projects_github_repo_id",
        table_name="projects",
    )
    op.drop_index("ix_projects_user_id", table_name="projects")
    op.drop_index(
        "uq_projects_local_path",
        table_name="projects",
    )
    op.drop_table("projects")

    op.drop_table("github_connections")
    op.drop_table("users")
