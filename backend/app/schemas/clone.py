"""Pydantic schemas for clone operations."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class CloneJobStatus(BaseModel):
    """Clone job status response."""

    id: int
    project_id: int
    branch: str
    status: str  # pending, in_progress, completed, failed
    progress: int  # 0-100
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class CloneJobCreate(BaseModel):
    """Create clone job request."""

    project_id: int
    branch: str = "main"


class CloneJobUpdate(BaseModel):
    """Update clone job status."""

    status: str
    progress: int
    error_message: Optional[str] = None
    completed_at: Optional[datetime] = None


class CloneProgressResponse(BaseModel):
    """Clone progress response for WebSocket/streaming."""

    job_id: int
    status: str
    progress: int
    message: Optional[str] = None


class CloneTriggerResponse(BaseModel):
    """Response when triggering a clone."""

    job_id: int
    status: str
    message: str