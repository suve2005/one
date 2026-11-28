"""Pydantic schemas for project management."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, computed_field


class ProjectCreate(BaseModel):
    """Project creation schema."""

    github_repo_id: int
    repo_full_name: str
    repo_url: str
    local_path: str
    default_branch: str = "main"


class ProjectUpdate(BaseModel):
    """Project update schema."""

    local_path: str | None = None
    default_branch: str | None = None


class ProjectOut(BaseModel):
    """Project output schema."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    github_repo_id: int
    repo_full_name: str
    repo_url: str
    default_branch: str | None = None
    local_path: str
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def full_name(self) -> str:
        return self.repo_full_name

    @computed_field
    @property
    def name(self) -> str:
        return self.repo_full_name.rsplit("/", 1)[-1]


class ProjectList(BaseModel):
    """Project list response item."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repo_full_name: str
    local_path: str
    created_at: datetime

    @computed_field
    @property
    def full_name(self) -> str:
        return self.repo_full_name

    @computed_field
    @property
    def name(self) -> str:
        return self.repo_full_name.rsplit("/", 1)[-1]


class ProjectListResponse(BaseModel):
    """List of projects response."""

    projects: list[ProjectList]
    total: int
    skip: int = 0
    limit: int = 100