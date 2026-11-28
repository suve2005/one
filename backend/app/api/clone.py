"""Clone API endpoints."""

import asyncio
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.schemas.clone import (
    CloneJobStatus,
    CloneProgressResponse,
    CloneTriggerRequest,
    CloneTriggerResponse,
)
from app.services.clone_service import (
    CloneService,
    get_clone_service,
    run_clone_job,
)
from app.api.auth import get_current_user
from app.models.project import User


router = APIRouter()


@router.post("/trigger", response_model=CloneTriggerResponse, status_code=202)
async def trigger_clone(
    request: CloneTriggerRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    clone_service: CloneService = Depends(get_clone_service),
):
    """Create a clone job and schedule its execution."""

    project, job = clone_service.create_clone(request, current_user)

    background_tasks.add_task(run_clone_job, job.id)

    return CloneTriggerResponse(
        job_id=job.id,
        project_id=project.id,
        status=job.status,
        message="Clone job started",
    )


@router.get("/status/{job_id}", response_model=CloneJobStatus)
async def get_clone_status(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    clone_service: CloneService = Depends(get_clone_service),
):
    """Get the status of a clone job."""

    job = clone_service.get_clone_job(job_id, current_user.id)

    if not job:
        raise HTTPException(
            status_code=404,
            detail="Clone job not found",
        )

    return job


@router.get(
    "/project/{project_id}/status",
    response_model=CloneJobStatus,
)
async def get_project_clone_status(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    clone_service: CloneService = Depends(get_clone_service),
):
    """Get the latest clone job for a project."""

    job = clone_service.get_job_by_project(
        project_id,
        current_user.id,
    )

    if not job:
        raise HTTPException(
            status_code=404,
            detail="Clone job not found for this project",
        )

    return job


@router.get(
    "/progress/{job_id}",
    response_model=CloneProgressResponse,
)
async def get_clone_progress(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    clone_service: CloneService = Depends(get_clone_service),
):
    """Get the progress of a clone operation."""

    job = clone_service.get_clone_job(job_id, current_user.id)

    if not job:
        raise HTTPException(
            status_code=404,
            detail="Clone job not found",
        )

    messages = {
        "pending": "Waiting to start",
        "cloning": "Cloning repository...",
        "completed": "Clone completed successfully",
        "failed": job.error_message or "Clone failed",
        "cancelled": "Clone cancelled",
    }

    return CloneProgressResponse(
        job_id=job.id,
        status=job.status,
        progress=job.progress,
        message=messages.get(job.status, ""),
    )


async def stream_clone_progress(
    job_id: UUID,
    clone_service: CloneService,
    user_id: UUID,
):
    """Generate progress updates for a clone job."""

    while True:
        job = clone_service.get_clone_job(job_id, user_id)

        if not job:
            break

        yield f"data: {job.model_dump_json()}\n\n"

        if job.status in ("completed", "failed", "cancelled"):
            break

        await asyncio.sleep(1)