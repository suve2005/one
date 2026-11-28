"""Database models for project agent and skill selections."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID

from app.database.session import Base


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