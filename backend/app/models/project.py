"""Database models matching the Phase 1 PostgreSQL schema."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database.session import Base


class User(Base):
    """Local application user."""

    __tablename__ = "users"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    display_name = Column(String(100), nullable=True)
    email = Column(String(255), nullable=True)
    is_active = Column("is_active", Boolean, nullable=False, server_default=text("true"))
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

    github_connection = relationship(
        "GitHubConnection",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )
    projects = relationship(
        "Project",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class GitHubConnection(Base):
    """GitHub account linked to a local application user."""

    __tablename__ = "github_connections"
    __table_args__ = (
        UniqueConstraint(
            "github_user_id",
            name="github_connections_github_user_id_key",
        ),
        UniqueConstraint(
            "user_id",
            name="github_connections_user_id_key",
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
    )
    github_user_id = Column(BigInteger, nullable=False)
    github_username = Column(String(100), nullable=False)
    credential_ref = Column(String(255), nullable=False)
    connected_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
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

    user = relationship("User", back_populates="github_connection")
    projects = relationship("Project", back_populates="github_connection")


class Project(Base):
    """A GitHub repository registered in the local workspace."""

    __tablename__ = "projects"
    __table_args__ = (
        Index(
            "uq_projects_local_path",
            func.lower(text("local_path")),
            unique=True,
        ),
        Index("ix_projects_user_id", "user_id"),
        Index("ix_projects_github_repo_id", "github_repo_id"),
        Index("ix_projects_github_connection_id", "github_connection_id"),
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
    )
    github_connection_id = Column(
        UUID(as_uuid=True),
        ForeignKey("github_connections.id", ondelete="SET NULL"),
        nullable=True,
    )
    github_repo_id = Column(BigInteger, nullable=False)
    repo_full_name = Column(String(511), nullable=False)
    repo_url = Column(Text, nullable=False)
    default_branch = Column(String(255), nullable=True)
    local_path = Column(Text, nullable=False)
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

    user = relationship("User", back_populates="projects")
    github_connection = relationship(
        "GitHubConnection",
        back_populates="projects",
    )
    clone_jobs = relationship(
        "CloneJob",
        back_populates="project",
        cascade="all, delete-orphan",
    )


class CloneJob(Base):
    """Status and progress for a repository clone operation."""

    __tablename__ = "clone_jobs"
    __table_args__ = (
        CheckConstraint(
            "progress >= 0 AND progress <= 100",
            name="clone_jobs_progress_check",
        ),
        CheckConstraint(
            "status IN ('pending', 'cloning', 'completed', 'failed', 'cancelled')",
            name="clone_jobs_status_check",
        ),
        Index(
            "ix_clone_jobs_project_created",
            "project_id",
            text("created_at DESC"),
        ),
        Index("ix_clone_jobs_status", "status"),
        Index(
            "uq_clone_jobs_one_active_per_project",
            "project_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'cloning')"),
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
    status = Column(
        String(20),
        nullable=False,
        server_default=text("'pending'"),
    )
    progress = Column(
        SmallInteger,
        nullable=False,
        server_default=text("0"),
    )
    current_step = Column(String(100), nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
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

    project = relationship("Project", back_populates="clone_jobs")