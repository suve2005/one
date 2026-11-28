"""Pydantic schemas for GitHub integration."""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel


class GitHubRepository(BaseModel):
    """GitHub repository info for listing."""

    id: int
    name: str
    full_name: str
    owner: str
    description: Optional[str] = None
    private: bool
    html_url: str
    clone_url: str
    default_branch: str
    language: Optional[str] = None
    forks_count: int = 0
    stargazers_count: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class GitHubRepositoryDetail(BaseModel):
    """Detailed GitHub repository information."""

    id: int
    node_id: Optional[str] = None
    name: str
    full_name: str
    private: bool
    owner: dict
    html_url: str
    description: Optional[str] = None
    fork: bool
    url: Optional[str] = None
    clone_url: str
    ssh_url: Optional[str] = None
    default_branch: str
    language: Optional[str] = None
    permissions: Optional[dict] = None
    forks_count: int = 0
    stargazers_count: int = 0
    watchers_count: int = 0
    size: int = 0
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    pushed_at: Optional[datetime] = None
    git_url: Optional[str] = None
    mirror_url: Optional[str] = None


class GitHubRepoSelect(BaseModel):
    """Repository selection from user's list."""

    owner: str
    name: str
    full_name: str
    description: Optional[str] = None
    private: bool
    clone_url: str
    default_branch: str
    html_url: str
    stargazers_count: int = 0


class CloneDestination(BaseModel):
    """Local clone destination."""

    path: str


class CloneRequest(BaseModel):
    """Clone request from frontend."""

    repo_owner: str
    repo_name: str
    repo_full_name: str
    clone_url: str
    default_branch: str
    local_path: str


class CloneResponse(BaseModel):
    """Response after initiating clone."""

    success: bool
    message: str
    project_id: Optional[int] = None
    job_id: Optional[int] = None