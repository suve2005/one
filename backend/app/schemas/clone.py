"""Pydantic schemas for clone operations."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class CloneTriggerRequest(BaseModel):
    """Clone request sent by the frontend."""

    repository_id: int
    repository_full_name: str
    destination: str
    folder_name: str


class CloneJobStatus(BaseModel):
    """Clone job status response."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    status: str
    progress: int
    current_step: Optional[str] = None
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CloneJobCreate(BaseModel):
    """Create clone job request."""

    project_id: UUID


class CloneJobUpdate(BaseModel):
    """Update clone job status."""

    status: str
    progress: int
    current_step: Optional[str] = None
    error_message: Optional[str] = None
    completed_at: Optional[datetime] = None


class CloneProgressResponse(BaseModel):
    """Clone progress response for polling."""

    job_id: UUID
    status: str
    progress: int
    message: Optional[str] = None


class CloneTriggerResponse(BaseModel):
    """Response when triggering a clone."""

    job_id: UUID
    project_id: UUID
    status: str
    message: str