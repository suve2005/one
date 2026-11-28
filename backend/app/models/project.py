"""Database models for the AI Engineering Workspace."""

from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Boolean, JSON, Text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
import uuid

from app.database.session import Base


class User(Base):
    """User model for authentication and project ownership."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(UUID(as_uuid=True), unique=True, default=uuid.uuid4)
    github_id = Column(Integer, unique=True, nullable=True, index=True)
    github_username = Column(String(255), nullable=True, unique=True, index=True)
    github_email = Column(String(255), nullable=True, unique=True)
    email = Column(String(255), unique=True, index=True)
    hashed_password = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    is_superuser = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Project(Base):
    """Project model representing a cloned GitHub repository."""

    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(UUID(as_uuid=True), unique=True, default=uuid.uuid4)

    # GitHub repository information
    github_repo_id = Column(Integer, nullable=True, unique=True, index=True)
    owner = Column(String(255), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    full_name = Column(String(511), nullable=False, unique=True)
    description = Column(Text, nullable=True)
    private = Column(Boolean, default=False)

    # Local filesystem information
    local_path = Column(String(1024), nullable=False, unique=True)
    is_cloned = Column(Boolean, default=False)

    # Metadata
    default_branch = Column(String(255), default="main")
    language = Column(String(100), nullable=True)
    stars = Column(Integer, default=0)

    # Clone job tracking
    clone_in_progress = Column(Boolean, default=False)
    clone_error = Column(Text, nullable=True)

    # GitHub webhook URL (if subscribed)
    github_webhook_url = Column(String(1024), nullable=True)

    # Stored settings as JSON
    settings = Column(JSON, default=dict)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    cloned_at = Column(DateTime, nullable=True)
    deleted_at = Column(DateTime, nullable=True)


class CloneJob(Base):
    """Model for tracking clone jobs and progress."""

    __tablename__ = "clone_jobs"

    id = Column(Integer, primary_key=True, index=True)
    project_id = Column(Integer, ForeignKey("projects.id"), nullable=False, index=True)
    branch = Column(String(255), nullable=False, default="main")
    status = Column(String(50), nullable=False, default="pending", index=True)  # pending, in_progress, completed, failed
    progress = Column(Integer, nullable=False, default=0)  # 0-100
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship to project
    project = relationship("Project", backref="clone_jobs")