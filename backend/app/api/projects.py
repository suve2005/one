"""Projects API endpoints."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.schemas.projects import (
    ProjectOut,
    ProjectList,
    ProjectListResponse,
    ProjectCreate,
    ProjectUpdate,
)
from app.services.project_service import ProjectService, get_project_service
from app.database.session import get_db

router = APIRouter()


@router.get("/", response_model=ProjectListResponse)
async def list_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    only_cloned: bool = Query(None, description="Filter by clone status"),
    project_service: ProjectService = Depends(get_project_service),
):
    """
    List all projects with pagination.

    Args:
        skip: Number of records to skip
        limit: Maximum number of records to return
        only_cloned: Filter by clone status
        project_service: Project service dependency

    Returns:
        ProjectListResponse with list of projects and total count
    """
    projects = project_service.get_projects(skip=skip, limit=limit, only_cloned=only_cloned)
    total = project_service.count_projects(only_cloned=only_cloned)

    return ProjectListResponse(
        projects=projects,
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: int,
    project_service: ProjectService = Depends(get_project_service),
):
    """
    Get a specific project by ID.

    Args:
        project_id: Project ID
        project_service: Project service dependency

    Returns:
        ProjectOut with project details
    """
    project = project_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.get("/path/{local_path:path}", response_model=ProjectOut)
async def get_project_by_path(
    local_path: str,
    project_service: ProjectService = Depends(get_project_service),
):
    """
    Get a project by local filesystem path.

    Args:
        local_path: Local path to the project

    Returns:
        ProjectOut with project details
    """
    project = project_service.get_project_by_local_path(local_path)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.post("/", response_model=ProjectOut, status_code=201)
async def create_project(
    project_in: ProjectCreate,
    project_service: ProjectService = Depends(get_project_service),
):
    """
    Create a new project record.

    This is typically called when cloning a repository or manually adding a project.

    Args:
        project_in: Project creation data
        project_service: Project service dependency

    Returns:
        ProjectOut with created project details
    """
    project = project_service.create_project(project_in)
    return project


@router.patch("/{project_id}", response_model=ProjectOut)
async def update_project(
    project_id: int,
    project_in: ProjectUpdate,
    project_service: ProjectService = Depends(get_project_service),
):
    """
    Update a project.

    Args:
        project_id: Project ID
        project_in: Project update data
        project_service: Project service dependency

    Returns:
        ProjectOut with updated project details
    """
    project = project_service.update_project(project_id, project_in)
    return project


@router.delete("/{project_id}", status_code=204)
async def delete_project(
    project_id: int,
    project_service: ProjectService = Depends(get_project_service),
):
    """
    Soft delete a project.

    Args:
        project_id: Project ID
        project_service: Project service dependency
    """
    project_service.delete_project(project_id)
    return None