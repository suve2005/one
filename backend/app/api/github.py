"""GitHub API endpoints for repository operations."""

import logging
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.schemas.github import GitHubRepository
from app.schemas.auth import GitHubUser
from app.services.github_service import GitHubService, get_github_service
from app.services.auth_service import AuthService, get_auth_service
from app.database.session import get_db

from fastapi import Response
from app.models.project import User
from app.api.auth import get_current_user
from app.services.credential_store import (
    get_github_token,
    delete_github_token,
)

router = APIRouter()

logger = logging.getLogger(__name__)

def _get_user_github_token(user: User) -> str:
    """Retrieve the connected user's GitHub token."""

    connection = user.github_connection

    if not connection:
        raise HTTPException(
            status_code=401,
            detail="GitHub account is not connected",
        )

    try:
        return get_github_token(connection.credential_ref)
    except (LookupError, ValueError):
        raise HTTPException(
            status_code=401,
            detail="GitHub credential is unavailable. Reconnect your account.",
        )

@router.get("/me", response_model=GitHubUser)
async def get_current_user_profile(
    current_user: User = Depends(get_current_user),
    github_service: GitHubService = Depends(get_github_service),
):
    """Return the connected GitHub user's profile."""

    access_token = _get_user_github_token(current_user)

    try:
        return await github_service.auth_service.get_github_user(access_token)
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="GitHub authentication failed. Reconnect your account.",
        )

def get_combined_services(
    db: Session = Depends(get_db),
) -> tuple:
    """Get both GitHub service and auth service."""
    return GitHubService(db, AuthService(db)), AuthService(db)


@router.get("/repositories", response_model=List[GitHubRepository])
async def list_repositories(
    current_user: User = Depends(get_current_user),
    github_service: GitHubService = Depends(get_github_service),
):
    """List repositories using the connected user's stored GitHub credential."""

    access_token = _get_user_github_token(current_user)

    try:
        return await github_service.get_user_repositories(access_token)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Failed to fetch GitHub repositories",
        )

@router.get("/repositories/{owner}/{name}", response_model=GitHubRepository)
async def get_repository(
    owner: str,
    name: str,
    current_user: User = Depends(get_current_user),
    github_service: GitHubService = Depends(get_github_service),
):
    """Get repository details using the connected GitHub credential."""

    access_token = _get_user_github_token(current_user)

    try:
        repo = await github_service.get_repository_details(
            owner,
            name,
            access_token,
        )
        if not repo:
            raise HTTPException(status_code=404, detail="Repository not found")
        return repo
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Failed to fetch repository",
        )


@router.get("/user", response_model=GitHubUser)
async def get_user(
    current_user: User = Depends(get_current_user),
    github_service: GitHubService = Depends(get_github_service),
):
    """Get the connected GitHub user's information."""

    access_token = _get_user_github_token(current_user)

    try:
        return await github_service.auth_service.get_github_user(access_token)
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Failed to retrieve GitHub user",
        )

@router.get("/test-connection", response_model=GitHubUser)
async def test_github_connection(
    current_user: User = Depends(get_current_user),
    github_service: GitHubService = Depends(get_github_service),
):
    """Test the stored GitHub credential."""

    access_token = _get_user_github_token(current_user)

    try:
        if not await github_service.test_connection(access_token):
            raise HTTPException(
                status_code=401,
                detail="GitHub connection is no longer valid",
            )

        return await github_service.auth_service.get_github_user(access_token)

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="GitHub connection test failed",
        )

@router.delete("/connection", status_code=204)
def disconnect_github_connection(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Disconnect GitHub without deleting the local user or their projects."""

    connection = current_user.github_connection

    if connection is None:
        return Response(status_code=204)

    credential_ref = connection.credential_ref
    connection_id = str(connection.id)

    db.delete(connection)

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to disconnect the GitHub account",
        ) from exc

    try:
        delete_github_token(credential_ref)
    except Exception:
        logger.exception(
            "GitHub connection %s was disconnected, but its stored credential "
            "could not be removed",
            connection_id,
        )

    return Response(status_code=204)