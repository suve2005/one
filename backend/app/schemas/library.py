"""Pydantic schemas for library management."""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel


class LibrarySyncOut(BaseModel):
    """Library sync state response."""

    id: int
    last_sync_at: Optional[datetime] = None
    last_commit_hash: Optional[str] = None
    library_path: str
    is_synced: bool
    error_message: Optional[str] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class LibrarySyncRequest(BaseModel):
    """Request to sync library."""

    source_url: Optional[str] = None  # Use default if not provided


class LibrarySyncResponse(BaseModel):
    """Response after sync operation."""

    success: bool
    message: str
    sync_state: LibrarySyncOut
    commit_hash: Optional[str] = None


class LibraryStatusResponse(BaseModel):
    """Library status response."""

    is_synced: bool
    library_path: str
    last_commit_hash: Optional[str] = None
    last_sync_at: Optional[datetime] = None
    error_message: Optional[str] = None