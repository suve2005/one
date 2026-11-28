"""GitHub API endpoints for repository operations."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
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
    access_token: str = Query(..., description="GitHub OAuth access token"),
    github_service: GitHubService = Depends(get_github_service),
):
    """
    Get detailed information about a specific repository.

    Args:
        owner: Repository owner
        name: Repository name
        access_token: GitHub OAuth access token

    Returns:
        GitHubRepository with detailed information
    """
    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Access token is required",
        )

    try:
        repo = await github_service.get_repository_details(owner, name, access_token)
        if not repo:
            raise HTTPException(status_code=404, detail="Repository not found")
        return repo
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch repository: {str(e)}",
        )


@router.get("/user", response_model=GitHubUser)
async def get_user(
    access_token: str = Query(..., description="GitHub OAuth access token"),
    github_service: GitHubService = Depends(get_github_service),
):
    """
    Get the authenticated user's information.

    Args:
        access_token: GitHub OAuth access token

    Returns:
        GitHubUser with user information
    """
    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Access token is required",
        )

    try:
        user = await github_service.auth_service.get_github_user(access_token)
        return user
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch user: {str(e)}",
        )


@router.get("/test-connection", response_model=GitHubUser)
async def test_github_connection(
    access_token: str = Query(..., description="GitHub OAuth access token"),
    github_service: GitHubService = Depends(get_github_service),
):
    """
    Test the GitHub connection with the provided access token.

    This endpoint verifies that the access token is valid and returns
    basic user information to confirm the connection is working.

    Args:
        access_token: GitHub OAuth access token

    Returns:
        GitHubUser if connection is successful
    """
    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Access token is required",
        )

    try:
        user = await github_service.get_github_user(access_token)
        return user
    except Exception as e:
        raise HTTPException(
            status_code=401,
            detail=f"Connection test failed: {str(e)}",
        )

@router.delete("/connection", status_code=204)
async def disconnect_github(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove the linked GitHub account and its locally stored credential."""

    connection = current_user.github_connection

    if not connection:
        return Response(status_code=204)

    delete_github_token(connection.credential_ref)

    db.delete(connection)
    db.commit()

    return Response(status_code=204)