"""Pydantic schemas for project management."""

from datetime import datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel


class ProjectBase(BaseModel):
    """Base project schema."""

    owner: str
    name: str
    full_name: str
    description: Optional[str] = None
    private: bool = False


class ProjectCreate(ProjectBase):
    """Project creation schema."""

    local_path: str
    clone_url: str
    default_branch: str = "main"
    github_repo_id: Optional[int] = None


class ProjectUpdate(BaseModel):
    """Project update schema."""

    local_path: Optional[str] = None
    is_cloned: Optional[bool] = None
    clone_in_progress: Optional[bool] = None
    clone_error: Optional[str] = None
    settings: Optional[Dict[str, Any]] = None


class ProjectOut(ProjectBase):
    """Project output schema."""

    id: int
    uuid: str
    local_path: str
    is_cloned: bool
    clone_in_progress: bool
    github_repo_id: Optional[int] = None
    language: Optional[str] = None
    stars: int = 0
    cloned_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ProjectDetail(ProjectOut):
    """Detailed project schema with additional fields."""

    clone_error: Optional[str] = None
    default_branch: str = "main"
    settings: Dict[str, Any] = {}


class ProjectList(BaseModel):
    """Project list response."""

    id: int
    uuid: str
    full_name: str
    local_path: str
    is_cloned: bool
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ProjectListResponse(BaseModel):
    """List of projects response."""

    projects: list[ProjectList]
    total: int
    skip: int = 0
    limit: int = 100