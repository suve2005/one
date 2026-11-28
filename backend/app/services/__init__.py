"""Services package.

This package contains business logic for:
- Authentication (auth_service)
- GitHub integration (github_service)
- Project management (project_service)
- Git cloning (clone_service)
- VS Code integration (vscode_service)
"""

from app.services.auth_service import AuthService, get_auth_service
from app.services.github_service import GitHubService, get_github_service
from app.services.project_service import ProjectService, get_project_service
from app.services.clone_service import CloneService, get_clone_service
from app.services.vscode_service import VSCodeService, get_vscode_service

__all__ = [
    "AuthService",
    "get_auth_service",
    "GitHubService",
    "get_github_service",
    "ProjectService",
    "get_project_service",
    "CloneService",
    "get_clone_service",
    "VSCodeService",
    "get_vscode_service",
]