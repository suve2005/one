
"""Database models for AI engine configuration."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID

from app.database.session import Base


class ProviderCredential(Base):
    __tablename__ = "provider_credentials"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "provider_id",
            "label",
            name="uq_provider_credentials_user_provider_label",
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider_id = Column(String(64), nullable=False, index=True)
    label = Column(String(100), nullable=False)
    credential_ref = Column(String(255), nullable=False, unique=True)
    secret_last_four = Column(String(4), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class EngineProfile(Base):
    """
    An engine profile can belong to one project or be reusable
    across projects owned by the same user.

    Project profile:
        scope = "project"
        project_id = a project UUID

    User reusable profile:
        scope = "user"
        project_id = None
    """

    __tablename__ = "engine_profiles"

    __table_args__ = (
        CheckConstraint(
            "scope IN ('project', 'user')",
            name="ck_engine_profiles_scope",
        ),
        CheckConstraint(
            "(scope = 'project' AND project_id IS NOT NULL) "
            "OR (scope = 'user' AND project_id IS NULL)",
            name="ck_engine_profiles_scope_project",
        ),
        CheckConstraint(
            "temperature IS NULL OR "
            "(temperature >= 0 AND temperature <= 2)",
            name="ck_engine_profiles_temperature",
        ),
        CheckConstraint(
            "top_p IS NULL OR (top_p >= 0 AND top_p <= 1)",
            name="ck_engine_profiles_top_p",
        ),
        CheckConstraint(
            "max_tokens IS NULL OR max_tokens > 0",
            name="ck_engine_profiles_max_tokens",
        ),
        Index(
            "uq_engine_profiles_project_name",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("scope = 'project'"),
        ),
        Index(
            "uq_engine_profiles_user_name",
            "user_id",
            "name",
            unique=True,
            postgresql_where=text("scope = 'user'"),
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
        nullable=True,
        index=True,
    )

    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    scope = Column(
        String(20),
        nullable=False,
        server_default=text("'project'"),
    )

    name = Column(String(100), nullable=False)
    provider_id = Column(String(64), nullable=False)
    model_id = Column(String(160), nullable=False)

    credential_id = Column(
        UUID(as_uuid=True),
        ForeignKey("provider_credentials.id", ondelete="SET NULL"),
        nullable=True,
    )

    base_url = Column(String(500), nullable=True)
    temperature = Column(Float, nullable=True)
    top_p = Column(Float, nullable=True)
    max_tokens = Column(Integer, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ProjectEngineConfig(Base):
    __tablename__ = "project_engine_configs"

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            name="uq_project_engine_configs_project",
        ),
        CheckConstraint(
            "mode IN ('shared', 'individual')",
            name="ck_project_engine_configs_mode",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_project_engine_configs_version",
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

    mode = Column(
        String(20),
        nullable=False,
        server_default=text("'shared'"),
    )

    shared_profile_id = Column(
        UUID(as_uuid=True),
        ForeignKey("engine_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )

    version = Column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class AgentEngineAssignment(Base):
    __tablename__ = "agent_engine_assignments"

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "agent_id",
            name="uq_agent_engine_assignments_project_agent",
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
        index=True,
    )

    agent_id = Column(String(100), nullable=False)

    engine_profile_id = Column(
        UUID(as_uuid=True),
        ForeignKey("engine_profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
