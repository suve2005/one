"""Database model for tracking project integration files.

This model tracks which files from the toolkit library have been
integrated into each project, with content hashes for conflict detection.
"""

from datetime import datetime
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, Boolean, UniqueConstraint, Index, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.database.session import Base


class ProjectIntegrationFile(Base):
    """Tracks integration of toolkit files into a project.

    This model enables:
    - Per-file tracking with content hashes for conflict detection
    - Staged integration workflow with rollback capability
    - User-explicit update workflow
    - Integration status monitoring (installed, modified, conflicted, removed)
    """

    __tablename__ = "project_integration_files"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    # Project association
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Source and destination paths
    source_toolkit_path = Column(
        String(1024),
        nullable=False,
        comment="Path within toolkit library (e.g., 'agents/architect.md')",
    )

    destination_project_path = Column(
        String(1024),
        nullable=False,
        comment="Where file is installed in project (e.g., '.claude/agents/architect.md')",
    )

    # Integration metadata
    integration_type = Column(
        String(50),
        nullable=False,
        comment="Type of integration: 'agent', 'skill', or 'template'",
    )

    # Content tracking for conflict detection
    content_hash = Column(
        String(64),
        nullable=False,
        comment="SHA256 hash of file content at installation time",
    )

    # Version tracking
    source_version = Column(
        String(40),
        nullable=True,
        comment="Version identifier from toolkit source",
    )

    source_commit = Column(
        String(40),
        nullable=True,
        comment="Git commit hash at time of source file origin",
    )

    toolkit_revision = Column(
        String(40),
        nullable=True,
        comment="Toolkit repository commit hash during integration",
    )

    # Timestamps
    installed_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
        comment="When the file was installed to the project",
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

    # Status tracking
    status = Column(
        String(20),
        nullable=False,
        server_default=text("'installed'"),
        comment="Integration status: 'installed', 'modified', 'conflicted', 'removed'",
    )

    # Relationships
    project = relationship("Project", backref="integration_files")

    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "source_toolkit_path",
            "destination_project_path",
            name="uq_project_integration_file",
        ),
        Index("ix_project_integration_files_project_id", "project_id"),
        Index("ix_project_integration_files_source_path", "source_toolkit_path"),
        Index("ix_project_integration_files_content_hash", "content_hash"),
        Index("ix_project_integration_files_status", "status"),
        Index("ix_project_integration_files_installed_at", "installed_at"),
    )


# Valid integration types
INTEGRATION_TYPES = ["agent", "skill", "template"]

# Valid status values
INTEGRATION_STATUSES = ["installed", "modified", "conflicted", "removed"]


def validate_integration_type(integration_type: str) -> bool:
    """Validate that an integration type is valid."""
    return integration_type in INTEGRATION_TYPES


def validate_status(status: str) -> bool:
    """Validate that a status value is valid."""
    return status in INTEGRATION_STATUSES