
"""Add provider credentials and project engine configuration.

Revision ID: 0006_engine_configuration
Revises: 0005_project_integration_files
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "0006_engine_configuration"
down_revision = "0005_project_integration_files"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---------------------------------------------------------
    # 1. Provider credentials
    # ---------------------------------------------------------
    op.create_table(
        "provider_credentials",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider_id", sa.String(64), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("credential_ref", sa.String(255), nullable=False, unique=True),
        sa.Column("secret_last_four", sa.String(4), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id",
            "provider_id",
            "label",
            name="uq_provider_credentials_user_provider_label",
        ),
    )

    op.create_index(
        "ix_provider_credentials_user_id",
        "provider_credentials",
        ["user_id"],
    )
    op.create_index(
        "ix_provider_credentials_provider_id",
        "provider_credentials",
        ["provider_id"],
    )

    # ---------------------------------------------------------
    # 2. Engine profiles
    # Supports project-specific and reusable user profiles.
    # ---------------------------------------------------------
    op.create_table(
        "engine_profiles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "scope",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'project'"),
        ),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("provider_id", sa.String(64), nullable=False),
        sa.Column("model_id", sa.String(160), nullable=False),
        sa.Column(
            "credential_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("provider_credentials.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("base_url", sa.String(500), nullable=True),
        sa.Column("temperature", sa.Float(), nullable=True),
        sa.Column("top_p", sa.Float(), nullable=True),
        sa.Column("max_tokens", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "scope IN ('project', 'user')",
            name="ck_engine_profiles_scope",
        ),
        sa.CheckConstraint(
            "(scope = 'project' AND project_id IS NOT NULL) "
            "OR (scope = 'user' AND project_id IS NULL)",
            name="ck_engine_profiles_scope_project",
        ),
        sa.CheckConstraint(
            "temperature IS NULL OR "
            "(temperature >= 0 AND temperature <= 2)",
            name="ck_engine_profiles_temperature",
        ),
        sa.CheckConstraint(
            "top_p IS NULL OR (top_p >= 0 AND top_p <= 1)",
            name="ck_engine_profiles_top_p",
        ),
        sa.CheckConstraint(
            "max_tokens IS NULL OR max_tokens > 0",
            name="ck_engine_profiles_max_tokens",
        ),
    )

    op.create_index(
        "ix_engine_profiles_project_id",
        "engine_profiles",
        ["project_id"],
    )
    op.create_index(
        "ix_engine_profiles_user_id",
        "engine_profiles",
        ["user_id"],
    )

    # Project profile names must be unique within each project.
    op.create_index(
        "uq_engine_profiles_project_name",
        "engine_profiles",
        ["project_id", "name"],
        unique=True,
        postgresql_where=sa.text("scope = 'project'"),
    )

    # Reusable profile names must be unique for each user.
    op.create_index(
        "uq_engine_profiles_user_name",
        "engine_profiles",
        ["user_id", "name"],
        unique=True,
        postgresql_where=sa.text("scope = 'user'"),
    )

    # ---------------------------------------------------------
    # 3. Project engine configuration
    # ---------------------------------------------------------
    op.create_table(
        "project_engine_configs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "mode",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'shared'"),
        ),
        sa.Column(
            "shared_profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("engine_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "project_id",
            name="uq_project_engine_configs_project",
        ),
        sa.CheckConstraint(
            "mode IN ('shared', 'individual')",
            name="ck_project_engine_configs_mode",
        ),
        sa.CheckConstraint(
            "version >= 1",
            name="ck_project_engine_configs_version",
        ),
    )

    # ---------------------------------------------------------
    # 4. Individual agent engine assignments
    # ---------------------------------------------------------
    op.create_table(
        "agent_engine_assignments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("agent_id", sa.String(100), nullable=False),
        sa.Column(
            "engine_profile_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("engine_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "project_id",
            "agent_id",
            name="uq_agent_engine_assignments_project_agent",
        ),
    )

    op.create_index(
        "ix_agent_engine_assignments_project_id",
        "agent_engine_assignments",
        ["project_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_engine_assignments_project_id",
        table_name="agent_engine_assignments",
    )
    op.drop_table("agent_engine_assignments")

    op.drop_table("project_engine_configs")

    op.drop_index(
        "uq_engine_profiles_user_name",
        table_name="engine_profiles",
    )
    op.drop_index(
        "uq_engine_profiles_project_name",
        table_name="engine_profiles",
    )
    op.drop_index(
        "ix_engine_profiles_user_id",
        table_name="engine_profiles",
    )
    op.drop_index(
        "ix_engine_profiles_project_id",
        table_name="engine_profiles",
    )
    op.drop_table("engine_profiles")

    op.drop_index(
        "ix_provider_credentials_provider_id",
        table_name="provider_credentials",
    )
    op.drop_index(
        "ix_provider_credentials_user_id",
        table_name="provider_credentials",
    )
    op.drop_table("provider_credentials")
