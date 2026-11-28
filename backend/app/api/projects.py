"""Projects API endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.schemas.projects import (
    ProjectOut,
    ProjectList,
    ProjectListResponse,
    ProjectCreate,
    ProjectUpdate,
)
from app.services.project_service import ProjectService, get_project_service
from app.api.auth import get_current_user
from app.models.project import User


router = APIRouter()


@router.get("/", response_model=ProjectListResponse)
async def list_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    only_cloned: bool | None = Query(None),
    current_user: User = Depends(get_current_user),
    project_service: ProjectService = Depends(get_project_service),
):
    """List the authenticated user's projects."""

    projects = project_service.get_projects(
        user_id=current_user.id,
        skip=skip,
        limit=limit,
        only_cloned=only_cloned,
    )
    total = project_service.count_projects(
        user_id=current_user.id,
        only_cloned=only_cloned,
    )

    return ProjectListResponse(
        projects=projects,
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/path/{local_path:path}", response_model=ProjectOut)
async def get_project_by_path(
    local_path: str,
    current_user: User = Depends(get_current_user),
    project_service: ProjectService = Depends(get_project_service),
):
    """Get one of the authenticated user's projects by local path."""

    project = project_service.get_project_by_local_path(
        local_path,
        current_user.id,
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    return project


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    project_service: ProjectService = Depends(get_project_service),
):
    """Get one of the authenticated user's projects."""

    project = project_service.get_project(project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    return project


@router.post("/", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    project_in: ProjectCreate,
    current_user: User = Depends(get_current_user),
    project_service: ProjectService = Depends(get_project_service),
):
    """Register a GitHub repository as a project."""

    return project_service.create_project(project_in, current_user)


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: UUID,
    project_in: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    project_service: ProjectService = Depends(get_project_service),
):
    """Update one of the authenticated user's projects."""

    return project_service.update_project(
        project_id,
        project_in,
        current_user.id,
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    project_service: ProjectService = Depends(get_project_service),
):
    """Delete one of the authenticated user's project records."""

    project_service.delete_project(project_id, current_user.id)
    return None