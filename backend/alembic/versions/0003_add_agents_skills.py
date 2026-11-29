"""Phase 2 database schema for Agent and Skill Discovery.

Revision ID: 0003_add_agents_skills
Revises: 0002_add_library_sync
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = "0003_add_agents_skills"
down_revision = "0002_add_library_sync"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Agents table - stores agent definitions from the library
    op.create_table(
        "agents",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("uuid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("file_path", sa.String(length=1024), nullable=False),
        sa.Column("author", sa.String(length=255), nullable=True),
        sa.Column("version", sa.String(length=100), nullable=True),
        sa.Column("tags", postgresql.JSONB(), nullable=False),
        sa.Column("requirements", postgresql.JSONB(), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=True),
        sa.Column("tools_schema", postgresql.JSONB(), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("library_sync_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["library_sync_id"],
            ["library_sync.id"],
        ),
        sa.UniqueConstraint("uuid", name="uq_agent_uuid"),
        sa.UniqueConstraint("name", "file_path", name="uq_agent_name_file_path"),
    )
    op.create_index("ix_agents_name", "agents", ["name"])
    op.create_index("ix_agents_category", "agents", ["category"])

    # 2. Skills table - stores skill definitions from the library
    op.create_table(
        "skills",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("uuid", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("file_path", sa.String(length=1024), nullable=False),
        sa.Column("author", sa.String(length=255), nullable=True),
        sa.Column("version", sa.String(length=100), nullable=True),
        sa.Column("tags", postgresql.JSONB(), nullable=False),
        sa.Column("skill_type", sa.String(length=50), nullable=False),
        sa.Column("executable_path", sa.String(length=1024), nullable=True),
        sa.Column("dependencies", postgresql.JSONB(), nullable=False),
        sa.Column("instruction_prompt", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("library_sync_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["library_sync_id"],
            ["library_sync.id"],
        ),
        sa.UniqueConstraint("uuid", name="uq_skills_uuid"),
        sa.UniqueConstraint("name", "file_path", name="uq_skill_name_file_path"),
    )
    op.create_index("ix_skills_name", "skills", ["name"])
    op.create_index("ix_skills_skill_type", "skills", ["skill_type"])
    op.create_index("ix_skills_category", "skills", ["category"])

    # 3. AgentSkillDependencies table - tracks which agents require which skills
    op.create_table(
        "agent_skill_dependencies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("agent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_required", sa.Boolean(), nullable=False),
        sa.Column("version_constraint", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"]),
        sa.ForeignKeyConstraint(["skill_id"], ["skills.id"]),
        sa.UniqueConstraint("agent_id", "skill_id", name="uq_agent_skill_dependency"),
    )

    # 4. UnresolvedDependencies table - for reporting missing dependencies
    op.create_table(
        "unresolved_dependencies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("dependency_type", sa.String(length=50), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dependency_slug", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
    )
    op.create_index(
        "ix_unresolved_dep_project_type", "unresolved_dependencies", ["project_id", "dependency_type"]
    )
    op.create_index("ix_unresolved_dep_slug", "unresolved_dependencies", ["dependency_slug"])


def downgrade() -> None:
    op.drop_table("unresolved_dependencies")
    op.drop_table("agent_skill_dependencies")
    op.drop_table("skills")
    op.drop_table("agents")