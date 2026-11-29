"""Database models for project agent and skill selections."""

from datetime import datetime
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, Boolean, UniqueConstraint, Index, func, text
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from app.database.session import Base


class Agent(Base):
    """An agent definition from the toolkit library."""

    __tablename__ = "agents"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    name = Column(String(255), nullable=False)
    uuid = Column(UUID(as_uuid=True), nullable=False)
    description = Column(Text, nullable=True)
    file_path = Column(String(1024), nullable=False)
    author = Column(String(255), nullable=True)
    version = Column(String(100), nullable=True)
    tags = Column(JSONB, nullable=False)
    requirements = Column(JSONB, nullable=False)
    system_prompt = Column(Text, nullable=True)
    tools_schema = Column(JSONB, nullable=False)
    category = Column(String(100), nullable=True)
    is_active = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    updated_at = Column(DateTime(timezone=True), nullable=True)
    library_sync_id = Column(
        UUID(as_uuid=True),
        ForeignKey("library_sync.id"),
        nullable=False,
    )

    library_sync = relationship("LibrarySync", backref="agents")
    agent_skills = relationship("AgentSkillDependency", backref="agent")

    __table_args__ = (
        Index("ix_agents_name", "name"),
        Index("ix_agents_category", "category"),
        UniqueConstraint("uuid", name="uq_agent_uuid"),
        UniqueConstraint("name", "file_path", name="uq_agent_name_file_path"),
    )


class Skill(Base):
    """A skill definition from the toolkit library."""

    __tablename__ = "skills"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    name = Column(String(255), nullable=False)
    uuid = Column(UUID(as_uuid=True), nullable=False)
    description = Column(Text, nullable=True)
    file_path = Column(String(1024), nullable=False)
    author = Column(String(255), nullable=True)
    version = Column(String(100), nullable=True)
    tags = Column(JSONB, nullable=False)
    skill_type = Column(String(50), nullable=False)
    executable_path = Column(String(1024), nullable=True)
    dependencies = Column(JSONB, nullable=False)
    instruction_prompt = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False)
    category = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    updated_at = Column(DateTime(timezone=True), nullable=True)
    library_sync_id = Column(
        UUID(as_uuid=True),
        ForeignKey("library_sync.id"),
        nullable=False,
    )

    library_sync = relationship("LibrarySync", backref="skills")
    agent_skills = relationship("AgentSkillDependency", backref="skill")

    __table_args__ = (
        Index("ix_skills_name", "name"),
        Index("ix_skills_skill_type", "skill_type"),
        Index("ix_skills_category", "category"),
        UniqueConstraint("uuid", name="uq_skills_uuid"),
        UniqueConstraint("name", "file_path", name="uq_skill_name_file_path"),
    )


class AgentSkillDependency(Base):
    """Tracks which agents require which skills."""

    __tablename__ = "agent_skill_dependencies"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    agent_id = Column(UUID(as_uuid=True), ForeignKey("agents.id"), nullable=False)
    skill_id = Column(UUID(as_uuid=True), ForeignKey("skills.id"), nullable=False)
    is_required = Column(Boolean, nullable=False)
    version_constraint = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))

    __table_args__ = (
        UniqueConstraint("agent_id", "skill_id", name="uq_agent_skill_dependency"),
    )


class UnresolvedDependency(Base):
    """Record of unresolved dependencies for reporting.

    Used to report dependencies that cannot be resolved.
    """

    __tablename__ = "unresolved_dependencies"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    project_id = Column(
        UUID(as_uuid=True), ForeignKey("projects.id"), nullable=True
    )
    dependency_type = Column(String(50), nullable=False)  # "agent", "skill"
    parent_id = Column(
        UUID(as_uuid=True), nullable=False
    )
    dependency_slug = Column(String(255), nullable=False)
    reason = Column(String(500), nullable=True)
    first_seen_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_seen_at = Column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        Index("ix_unresolved_dep_project_type", "project_id", "dependency_type"),
        Index("ix_unresolved_dep_slug", "dependency_slug"),
    )


class ProjectConfiguration(Base):
    """Shared version record for a project's configuration selections."""

    __tablename__ = "project_configurations"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    version = Column(Integer, nullable=False, server_default=text("1"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ProjectAgentSelection(Base):
    """An agent selected for a project."""

    __tablename__ = "project_agent_selections"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "agent_id",
            name="uq_project_agent_selections_project_agent",
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_id = Column(String(500), nullable=False)
    sort_order = Column(Integer, nullable=False, server_default=text("0"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ProjectSkillSelection(Base):
    """A skill selected for a project."""

    __tablename__ = "project_skill_selections"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "skill_id",
            name="uq_project_skill_selections_project_skill",
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    skill_id = Column(String(500), nullable=False)
    sort_order = Column(Integer, nullable=False, server_default=text("0"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )