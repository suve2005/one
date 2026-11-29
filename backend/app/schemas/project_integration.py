"""Pydantic schemas for Project Integration File tracking.

These schemas define the API contracts for the project integration
workflow, including file tracking, conflict detection, and status management.
"""

from datetime import datetime
from typing import Optional, Literal, List
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


# Valid types and statuses as TypedDict-style literals for Pydantic V2
IntegrationType = Literal["agent", "skill", "template"]
IntegrationStatus = Literal["installed", "modified", "conflicted", "removed"]


class ProjectIntegrationFileBase(BaseModel):
    """Base schema for project integration file data."""

    source_toolkit_path: str = Field(
        ...,
        description="Path within toolkit library (e.g., 'agents/architect.md')",
        max_length=1024,
    )

    destination_project_path: str = Field(
        ...,
        description="Where file is installed in project (e.g., '.claude/agents/architect.md')",
        max_length=1024,
    )

    integration_type: IntegrationType = Field(
        ...,
        description="Type of integration: 'agent', 'skill', or 'template'",
    )

    content_hash: str = Field(
        ...,
        description="SHA256 hash of file content at installation time",
        min_length=64,
        max_length=64,
    )

    source_version: Optional[str] = Field(
        None,
        description="Version identifier from toolkit source",
        max_length=40,
    )

    source_commit: Optional[str] = Field(
        None,
        description="Git commit hash at time of source file origin",
        max_length=40,
    )

    toolkit_revision: Optional[str] = Field(
        None,
        description="Toolkit repository commit hash during integration",
        max_length=40,
    )

    installed_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="When the file was installed to the project",
    )

    status: IntegrationStatus = Field(
        default="installed",
        description="Integration status: 'installed', 'modified', 'conflicted', 'removed'",
    )

    @field_validator("content_hash")
    @classmethod
    def validate_hash(cls, v: str) -> str:
        """Validate that content_hash is a valid SHA256 hex string."""
        if not all(c in "0123456789abcdef" for c in v.lower()):
            raise ValueError("content_hash must be a valid SHA256 hex string")
        return v.lower()

    @field_validator("source_commit", "toolkit_revision")
    @classmethod
    def validate_commit(cls, v: Optional[str]) -> Optional[str]:
        """Validate that commit hashes are valid git commit hashes."""
        if v is None:
            return v
        if len(v) != 40:
            raise ValueError("Git commit hash must be 40 characters")
        if not all(c in "0123456789abcdef" for c in v.lower()):
            raise ValueError("Git commit hash must be a valid hex string")
        return v.lower()


class ProjectIntegrationFileCreate(ProjectIntegrationFileBase):
    """Schema for creating a new project integration file record."""

    project_id: UUID = Field(..., description="ID of the project")


class ProjectIntegrationFileUpdate(BaseModel):
    """Schema for updating an existing project integration file."""

    destination_project_path: Optional[str] = Field(
        None,
        description="Updated destination path",
        max_length=1024,
    )

    status: Optional[IntegrationStatus] = Field(
        None,
        description="Updated integration status",
    )

    content_hash: Optional[str] = Field(
        None,
        description="Updated content hash",
        min_length=64,
        max_length=64,
    )

    source_version: Optional[str] = Field(
        None,
        max_length=40,
        description="Updated source version",
    )

    source_commit: Optional[str] = Field(
        None,
        max_length=40,
        description="Updated source commit",
    )

    toolkit_revision: Optional[str] = Field(
        None,
        max_length=40,
        description="Updated toolkit revision",
    )

    @field_validator("content_hash")
    @classmethod
    def validate_hash(cls, v: Optional[str]) -> Optional[str]:
        """Validate that content_hash is a valid SHA256 hex string."""
        if v is None:
            return v
        if not all(c in "0123456789abcdef" for c in v.lower()):
            raise ValueError("content_hash must be a valid SHA256 hex string")
        return v.lower()


class ProjectIntegrationFileOut(BaseModel):
    """Schema for outputting a project integration file record."""

    id: UUID
    project_id: UUID
    source_toolkit_path: str
    destination_project_path: str
    integration_type: IntegrationType
    content_hash: str
    source_version: Optional[str]
    source_commit: Optional[str]
    toolkit_revision: Optional[str]
    installed_at: datetime
    status: IntegrationStatus
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class IntegrationConflict(BaseModel):
    """Schema for reporting an integration conflict."""

    project_id: UUID
    source_toolkit_path: str
    installed_hash: str
    current_hash: str
    conflict_type: Literal["content_modified", "file_deleted", "version_mismatch"]
    resolution_required: bool = True

    class Config:
        from_attributes = True


class IntegrationStatusSummary(BaseModel):
    """Schema for summary of project integration status."""

    project_id: UUID
    total_integrated: int
    by_type: dict[str, int]  # {"agent": N, "skill": M, "template": K}
    by_status: dict[str, int]  # {"installed": N, "modified": M, "conflicted": K, "removed": 0}
    has_conflicts: bool
    last_updated_at: Optional[datetime] = None


class ToolkitsVersionsResponse(BaseModel):
    """Schema for listing available toolkits and their versions."""

    toolkits: list[dict[str, str]]  # [{"name": "personal-agent-toolkit", "version_or_latest": "..."}]


class IntegrationFileOut(BaseModel):
    """Simplified output schema for integration file listing."""

    source_toolkit_path: str
    destination_project_path: str
    integration_type: IntegrationType
    status: IntegrationStatus
    installed_at: datetime
    has_conflict: bool = False

    class Config:
        from_attributes = True


# =============================================================================
# New Schemas for File Content Preview and Batch Operations
# =============================================================================

class FileContentPreview(BaseModel):
    """Schema for file content preview response."""

    source_path: str
    content_preview: str
    total_lines: int
    is_too_large: bool = False
    download_url: Optional[str] = None

    class Config:
        from_attributes = True


class DestinationPathValidation(BaseModel):
    """Base schema for validation of destination paths."""

    destination_project_path: str = Field(
        ...,
        description="Destination path in project (e.g., '.claude/agents/architect.md')",
        max_length=1024,
    )

    @field_validator("destination_project_path")
    @classmethod
    def validate_destination_path(cls, v: str) -> str:
        """Validate destination path for security and correctness.

        Ensures:
        - Path is not absolute
        - No path traversal (../)
        - No null bytes
        - No invalid characters
        """
        if not v:
            raise ValueError("Path cannot be empty")

        # Check for null bytes
        if "\x00" in v:
            raise ValueError("Path cannot contain null bytes")

        # Check for absolute path (Unix and Windows)
        if v.startswith("/") or (len(v) > 1 and v[1] == ":"):
            raise ValueError("Path cannot be absolute")

        # Check for path traversal
        if ".." in v:
            raise ValueError("Path cannot contain parent directory references (..)")

        # Check for invalid characters
        invalid_chars = ["\x00", "\n", "\r"]
        for char in invalid_chars:
            if char in v:
                raise ValueError(f"Path cannot contain invalid character")

        # Normalize and check again for encoded traversal attempts
        normalized = v.replace("\\", "/")
        if ".." in normalized:
            raise ValueError("Path cannot contain parent directory references (..)")

        return v


class BatchInstallRequest(BaseModel):
    """Request schema for batch installation of integrations."""

    integrations: List[dict] = Field(
        ...,
        description="List of integration requests",
        min_length=1,
    )


class BatchInstallRequestItem(BaseModel):
    """Individual integration request in a batch."""

    source_path: str = Field(..., description="Path to file in toolkit")
    destination_path: str = Field(..., description="Destination path in project")
    integration_type: str = Field(default="template", description="Type: 'agent', 'skill', or 'template'")
    force: bool = Field(default=False, description="Force overwrite if file exists")


class BatchInstallResult(BaseModel):
    """Result for an individual file in a batch installation."""

    source_path: str
    destination_path: str
    success: bool
    message: Optional[str] = None
    error_code: Optional[str] = None
    integration_type: Optional[str] = None
    content_hash: Optional[str] = None

    class Config:
        from_attributes = True


class BatchInstallationSummary(BaseModel):
    """Schema for batch installation response summary."""

    total_files: int
    successful: int
    failed: int
    skipped: int = 0
    results: List[BatchInstallResult]

    class Config:
        from_attributes = True