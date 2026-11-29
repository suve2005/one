"""API endpoints for Project Integration Management.

Provides endpoints for:
- Installing toolkit files into projects
- Detecting conflicts between installed files and toolkit changes
- Managing integration status
- Rolling back integrations
- File content preview
- Batch operations
"""

import os
from pathlib import Path
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Path as FastAPIPath
from fastapi import status as http_status
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user, get_authorized_project
from app.schemas.project_integration import (
    ProjectIntegrationFileOut,
    IntegrationStatusSummary,
    IntegrationConflict,
    IntegrationFileOut,
    FileContentPreview,
    BatchInstallRequest,
    BatchInstallResult,
    BatchInstallationSummary,
    DestinationPathValidation,
)
from app.services.project_integration_service import (
    ProjectToolkitIntegrationService,
    IntegrationError,
    ConflictDetectedError,
)
from app.services.library_service import LibraryService, get_library_service
from app.models.project_integration import INTEGRATION_TYPES, INTEGRATION_STATUSES

# Default preview settings
DEFAULT_PREVIEW_LINES = 50
MAX_PREVIEW_CHARACTERS = 10000


router = APIRouter(prefix="/api/projects", tags=["project-integration"])


def _get_integration_service(
    db: Session = Depends(get_db),
    library_service: LibraryService = Depends(get_library_service),
) -> ProjectToolkitIntegrationService:
    """Dependency provider for ProjectToolkitIntegrationService."""

    return ProjectToolkitIntegrationService(db, library_service)


def _resolve_integration_type(type_str: str) -> str:
    """Resolve integration type string, normalizing variations."""
    type_lower = type_str.lower().strip()

    # Common aliases
    aliases = {
        "agent": "agent",
        "agents": "agent",
        "skill": "skill",
        "skills": "skill",
        "template": "template",
        "templates": "template",
        "claude": "template",
        "claude-md": "template",
        ".claude": "template",
    }

    return aliases.get(type_lower, type_lower)


def validate_destination_path(destination_path: str) -> str:
    """Validate destination path for security and correctness.

    Ensures:
    - Path is not absolute
    - No path traversal (../)
    - No null bytes
    - No invalid characters
    - Is a valid relative path

    Args:
        destination_path: The destination path to validate

    Returns:
        The validated path

    Raises:
        HTTPException: If validation fails
    """
    if not destination_path:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="Path cannot be empty",
        )

    # Check for null bytes
    if "\x00" in destination_path:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="Path cannot contain null bytes",
        )

    # Check for absolute path (Unix and Windows)
    if destination_path.startswith("/"):
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="Path cannot be absolute (use relative path)",
        )

    if len(destination_path) > 1 and destination_path[1] == ":":
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="Path cannot be absolute (Windows drive letter)",
        )

    # Check for path traversal
    if ".." in destination_path:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="Path cannot contain parent directory references (..)",
        )

    # Check for invalid characters
    invalid_chars = ["\x00", "\n", "\r"]
    for char in invalid_chars:
        if char in destination_path:
            raise HTTPException(
                status_code=http_status.HTTP_400_BAD_REQUEST,
                detail="Path contains invalid characters",
            )

    # Normalize separators and check again for encoded traversal attempts
    normalized = destination_path.replace("\\", "/")
    if ".." in normalized:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="Path cannot contain parent directory references (..)",
        )

    return destination_path


@router.get(
    "/{project_id}/integration/status",
    response_model=IntegrationStatusSummary,
)
async def get_integration_status(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Get integration status summary for a project. Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    return service.get_integration_status(project_id)


@router.get(
    "/{project_id}/integrations",
    response_model=List[IntegrationFileOut],
)
async def list_project_integrations(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    integration_type: Optional[str] = Query(None, description="Filter by 'agent', 'skill', or 'template'"),
    status: Optional[str] = Query(None, description="Filter by integration status"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """List all integration records for a project. Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    # Normalize integration type if provided
    if integration_type:
        integration_type = _resolve_integration_type(integration_type)
        if integration_type not in INTEGRATION_TYPES:
            raise HTTPException(
                status_code=http_status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid integration type: {integration_type}. Must be one of: {INTEGRATION_TYPES}"
            )

    if status and status not in INTEGRATION_STATUSES:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status: {status}. Must be one of: {INTEGRATION_STATUSES}"
        )

    records = service.get_project_integrations(
        project_id=project_id,
        integration_type=integration_type,
        status=status,
    )

    return [
        IntegrationFileOut(
            source_toolkit_path=r.source_toolkit_path,
            destination_project_path=r.destination_project_path,
            integration_type=r.integration_type,
            status=r.status,
            installed_at=r.installed_at,
            has_conflict=r.status == "conflicted",
        )
        for r in records
    ]


@router.get(
    "/{project_id}/integration/conflicts",
    response_model=List[IntegrationConflict],
)
async def detect_conflicts(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Detect conflicts between installed files and toolkit changes. Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    conflicts = service.detect_toolkit_conflicts(project_id)

    return [
        IntegrationConflict(
            project_id=project_id,
            source_path=c["source_path"],
            installed_hash=c["installed_hash"],
            current_hash=c["current_hash"],
            conflict_type=c["type"],
            resolution_required=c["type"] != "missing",
        )
        for c in conflicts
    ]


@router.post(
    "/{project_id}/integrations/{source_path:path}/install",
    response_model=ProjectIntegrationFileOut,
    status_code=http_status.HTTP_201_CREATED,
)
async def install_file(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    source_path: str = FastAPIPath(..., description="Path to file in toolkit (e.g., 'agents/architect.md')"),
    destination_path: str = Query(..., description="Destination path in project (e.g., '.claude/agents/architect.md')"),
    integration_type: Optional[str] = Query("template", description="Type: 'agent', 'skill', or 'template'"),
    force: bool = Query(False, description="Force overwrite if file exists"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Install a toolkit file into a project. Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    # Resolve and validate integration type
    integration_type = _resolve_integration_type(integration_type or "template")

    if integration_type not in INTEGRATION_TYPES:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid integration type: {integration_type}. Must be one of: {INTEGRATION_TYPES}",
        )

    # Use the project's local path as the destination directory
    destination_dir = Path(project.local_path)

    try:
        # Validate destination path for security
        validated_path = validate_destination_path(destination_path)

        record = service.record_installation(
            project_id=project_id,
            source_toolkit_path=source_path,
            destination_project_path=validated_path,
            integration_type=integration_type,
            destination_dir=destination_dir,
            force=force,
        )

        return ProjectIntegrationFileOut(
            id=record.id,
            project_id=record.project_id,
            source_toolkit_path=record.source_toolkit_path,
            destination_project_path=record.destination_project_path,
            integration_type=record.integration_type,
            content_hash=record.content_hash,
            source_version=record.source_version,
            source_commit=record.source_commit,
            toolkit_revision=record.toolkit_revision,
            installed_at=record.installed_at,
            status=record.status,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    except ConflictDetectedError as e:
        raise HTTPException(
            status_code=http_status.HTTP_409_CONFLICT,
            detail={
                "message": "Conflict detected",
                "source_path": e.source_path,
                "installed_hash": e.installed_hash[:16] + "...",
                "current_hash": e.current_hash[:16] + "...",
                "details": e.details,
            },
        )
    except IntegrationError as e:
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )


@router.post(
    "/{project_id}/integrations/{source_path:path}/remove",
    status_code=http_status.HTTP_204_NO_CONTENT,
)
async def remove_integration(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    source_path: str = FastAPIPath(..., description="Path of the integration to remove"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Remove (mark as removed) an integration. Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    success = service.remove_integration(project_id, source_path)

    if not success:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail="Integration not found",
        )

    return None


@router.post(
    "/{project_id}/integrations/{source_path:path}/rollback",
    response_model=IntegrationStatusSummary,
)
async def rollback_integration(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    source_path: str = FastAPIPath(..., description="Path of the integration to rollback"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Rollback an integration (mark as removed). Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    success = service.rollback_integration(project_id, source_path)

    if not success:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail="Integration not found",
        )

    return service.get_integration_status(project_id)


@router.patch(
    "/{project_id}/integrations/{source_path:path}/status",
    response_model=ProjectIntegrationFileOut,
)
async def update_integration_status(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    source_path: str = FastAPIPath(..., description="Path of the integration"),
    status: str = Query(..., description="New status: 'installed', 'modified', 'conflicted', 'removed'"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Update the status of an integration record. Requires project ownership."""

    if status not in INTEGRATION_STATUSES:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status: {status}. Must be one of: {INTEGRATION_STATUSES}",
        )

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    updated = service.mark_status(project_id, source_path, status)

    if not updated:
        raise HTTPException(
            status_code=http_status.HTTP_404_NOT_FOUND,
            detail="Integration not found",
        )

    return ProjectIntegrationFileOut(
        id=updated.id,
        project_id=updated.project_id,
        source_toolkit_path=updated.source_toolkit_path,
        destination_project_path=updated.destination_project_path,
        integration_type=updated.integration_type,
        content_hash=updated.content_hash,
        source_version=updated.source_version,
        source_commit=updated.source_commit,
        toolkit_revision=updated.toolkit_revision,
        installed_at=updated.installed_at,
        status=updated.status,
        created_at=updated.created_at,
        updated_at=updated.updated_at,
    )


# =============================================================================
# File Content Preview Endpoint
# =============================================================================

@router.get(
    "/{project_id}/integrations/{source_path:path}/preview",
    response_model=FileContentPreview,
)
async def preview_file_content(
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    source_path: str = FastAPIPath(..., description="Path to file in toolkit (e.g., 'agents/architect.md')"),
    lines: int = Query(DEFAULT_PREVIEW_LINES, ge=1, le=1000, description="Number of lines to preview"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Preview file content from toolkit library. Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    preview = service.preview_file_content(
        source_path=source_path,
        max_lines=lines,
    )

    return preview


# =============================================================================
# Batch Operations Endpoint
# =============================================================================

@router.post(
    "/{project_id}/integrations/batch-install",
    response_model=BatchInstallationSummary,
    status_code=http_status.HTTP_200_OK,
)
async def batch_install_integrations(
    request: BatchInstallRequest,
    project_id: UUID = FastAPIPath(..., description="Project UUID"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ProjectToolkitIntegrationService = Depends(_get_integration_service),
):
    """Install multiple integrations in a single batch. Requires project ownership."""

    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)

    # Use the project's local path as the destination directory
    destination_dir = Path(project.local_path)

    results = service.batch_install(
        project_id=project_id,
        integrations=request.integrations,
        destination_dir=destination_dir,
    )

    successful = sum(1 for r in results if r.success)
    failed = sum(1 for r in results if not r.success)
    skipped = sum(1 for r in results if r.error_code == "skipped")

    return BatchInstallationSummary(
        total_files=len(results),
        successful=successful,
        failed=failed,
        skipped=skipped,
        results=results,
    )