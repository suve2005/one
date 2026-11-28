"""Pydantic schemas package.

This package contains all Pydantic models used for:
- Request validation
- Response serialization
- Data transfer between layers
"""

from app.schemas.auth import (
    Token,
    TokenData,
    UserBase,
    UserCreate,
    UserOut,
    UserInDBBase,
    GitHubOAuthURL,
    GitHubOAuthCallback,
    GitHubUser,
)
from app.schemas.github import (
    GitHubRepository,
    GitHubRepositoryDetail,
    GitHubRepoSelect,
    CloneDestination,
    CloneRequest,
    CloneResponse,
)
from app.schemas.projects import (
    ProjectBase,
    ProjectCreate,
    ProjectUpdate,
    ProjectOut,
    ProjectDetail,
    ProjectList,
    ProjectListResponse,
)
from app.schemas.clone import (
    CloneJobStatus,
    CloneJobCreate,
    CloneJobUpdate,
    CloneProgressResponse,
    CloneTriggerResponse,
)

__all__ = [
    # Auth schemas
    "Token",
    "TokenData",
    "UserBase",
    "UserCreate",
    "UserOut",
    "UserInDBBase",
    "GitHubOAuthURL",
    "GitHubOAuthCallback",
    "GitHubUser",
    # GitHub schemas
    "GitHubRepository",
    "GitHubRepositoryDetail",
    "GitHubRepoSelect",
    "CloneDestination",
    "CloneRequest",
    "CloneResponse",
    # Project schemas
    "ProjectBase",
    "ProjectCreate",
    "ProjectUpdate",
    "ProjectOut",
    "ProjectDetail",
    "ProjectList",
    "ProjectListResponse",
    # Clone schemas
    "CloneJobStatus",
    "CloneJobCreate",
    "CloneJobUpdate",
    "CloneProgressResponse",
    "CloneTriggerResponse",
]