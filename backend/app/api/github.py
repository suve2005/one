"""GitHub API endpoints for repository operations."""

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.schemas.github import GitHubRepository
from app.schemas.auth import GitHubUser
from app.services.github_service import GitHubService, get_github_service
from app.services.auth_service import AuthService, get_auth_service
from app.database.session import get_db

router = APIRouter()


def get_combined_services(
    db: Session = Depends(get_db),
) -> tuple:
    """Get both GitHub service and auth service."""
    return GitHubService(db, AuthService(db)), AuthService(db)


@router.get("/repositories", response_model=List[GitHubRepository])
async def list_repositories(
    access_token: str = Query(..., description="GitHub OAuth access token"),
    github_service: GitHubService = Depends(get_github_service),
):
    """
    List all repositories accessible to the authenticated user.

    Args:
        access_token: GitHub OAuth access token
        github_service: GitHub service dependency

    Returns:
        List of GitHubRepository objects
    """
    if not access_token:
        raise HTTPException(
            status_code=401,
            detail="Access token is required",
        )

    try:
        repos = await github_service.get_user_repositories(access_token)
        return repos
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to fetch repositories: {str(e)}",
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