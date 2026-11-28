"""Clone API endpoints."""

from typing import Optional, AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.schemas.github import CloneRequest, CloneResponse

from app.schemas.clone import (
    CloneJobStatus,
    CloneJobCreate,
    CloneJobUpdate,
    CloneProgressResponse,
    CloneTriggerResponse,
)
from app.schemas.github import GitHubRepoSelect
from app.services.clone_service import CloneService, get_clone_service
from app.services.project_service import ProjectService, get_project_service
from app.database.session import get_db

router = APIRouter()


@router.post("/trigger", response_model=CloneTriggerResponse)
async def trigger_clone(
    repo: GitHubRepoSelect,
    local_path: str = Query(..., description="Local path for the cloned repository"),
    branch: str = Query("main", description="Git branch to clone"),
    clone_service: CloneService = Depends(get_clone_service),
    project_service: ProjectService = Depends(get_project_service),
):
    """
    Trigger a clone operation for a GitHub repository.

    This endpoint initiates the cloning process and returns immediately with
    the job ID for progress tracking.

    Args:
        repo: Repository selection data
        local_path: Local destination path for the clone
        branch: Git branch to clone
        clone_service: Clone service dependency
        project_service: Project service dependency

    Returns:
        CloneTriggerResponse with job ID and status
    """
    # Create clone request
    request = CloneRequest(
        repo_owner=repo.owner,
        repo_name=repo.name,
        repo_full_name=repo.full_name,
        clone_url=repo.clone_url,
        default_branch=repo.default_branch or branch,
        local_path=local_path,
    )

    # Check if project already exists at this path
    existing_project = project_service.get_project_by_local_path(local_path)

    if existing_project and existing_project.is_cloned:
        raise HTTPException(
            status_code=400,
            detail="A project already exists at this location",
        )

    try:
        # Execute the clone
        result = await clone_service.execute_clone(request)

        if result["success"]:
            # The project was created during clone
            project = project_service.get_project_by_local_path(result["local_path"])
            job = clone_service.get_job_by_project(project_id=project.id if project else None)

            return CloneTriggerResponse(
                job_id=job.id if job else None,
                status="completed" if result["success"] else "failed",
                message=result["message"],
            )
        else:
            return CloneTriggerResponse(
                job_id=None,
                status="failed",
                message=result["message"],
            )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Clone failed: {str(e)}",
        )


@router.get("/status/{job_id}", response_model=CloneJobStatus)
async def get_clone_status(
    job_id: int,
    clone_service: CloneService = Depends(get_clone_service),
):
    """
    Get the status of a clone job.

    Args:
        job_id: Clone job ID
        clone_service: Clone service dependency

    Returns:
        CloneJobStatus with current clone job status
    """
    job = clone_service.get_clone_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Clone job not found")

    return job


@router.get("/project/{project_id}/status", response_model=CloneJobStatus)
async def get_project_clone_status(
    project_id: int,
    clone_service: CloneService = Depends(get_clone_service),
):
    """
    Get the clone status for a specific project.

    Args:
        project_id: Project ID
        clone_service: Clone service dependency

    Returns:
        CloneJobStatus with current clone job status
    """
    job = clone_service.get_job_by_project(project_id)
    if not job:
        raise HTTPException(status_code=404, detail="Clone job not found for this project")

    return job


@router.get("/progress/{job_id}", response_model=CloneProgressResponse)
async def get_clone_progress(
    job_id: int,
    clone_service: CloneService = Depends(get_clone_service),
):
    """
    Get the progress of a clone operation.

    Args:
        job_id: Clone job ID
        clone_service: Clone service dependency

    Returns:
        CloneProgressResponse with current progress
    """
    job = clone_service.get_clone_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Clone job not found")

    # Build progress message based on status
    messages = {
        "pending": "Waiting to start",
        "in_progress": "Cloning repository...",
        "completed": "Clone completed successfully",
        "failed": job.error_message or "Clone failed",
    }

    return CloneProgressResponse(
        job_id=job.id,
        status=job.status,
        progress=job.progress,
        message=messages.get(job.status, ""),
    )


# WebSocket endpoint for real-time progress updates
# Note: Full WebSocket implementation requires additional setup
# This is a placeholder for streaming progress updates

async def stream_clone_progress(job_id: int, clone_service: CloneService):
    """
    Generate progress updates for a clone job.

    In a production implementation, this would use WebSockets or Server-Sent Events.
    """
    import asyncio

    while True:
        job = clone_service.get_clone_job(job_id)
        if not job:
            break

        yield f"data: {job.model_dump_json()}\n\n"

        if job.status in ("completed", "failed"):
            break

        await asyncio.sleep(1)