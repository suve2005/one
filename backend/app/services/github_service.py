"""GitHub service for API operations."""

from typing import List, Optional
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.github import GitHubRepository
from app.schemas.auth import GitHubUser
from app.services.auth_service import AuthService


class GitHubService:
    """Service for GitHub API operations."""

    def __init__(self, db: Session, auth_service: AuthService):
        self.db = db
        self.auth_service = auth_service

    async def get_user_repositories(self, access_token: str) -> List[GitHubRepository]:
        """
        Get all repositories accessible to the authenticated user.

        Args:
            access_token: OAuth access token

        Returns:
            List of GitHubRepository objects
        """
        import httpx

        repos = []

        async with httpx.AsyncClient() as client:
            # Get user's own repositories
            response = await client.get(
                "https://api.github.com/user/repos",
                headers={
                    "Authorization": f"token {access_token}",
                    "Accept": "application/vnd.github.v3+json",
                },
                params={"per_page": 100, "type": "all"},
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to fetch repositories",
                )

            data = response.json()

            for repo in data:
                repos.append(
                    GitHubRepository(
                        id=repo.get("id"),
                        name=repo.get("name", ""),
                        full_name=repo.get("full_name", ""),
                        owner=repo.get("owner", {}).get("login", ""),
                        description=repo.get("description"),
                        private=repo.get("private", False),
                        html_url=repo.get("html_url", ""),
                        clone_url=repo.get("clone_url", ""),
                        default_branch=repo.get("default_branch", "main"),
                        language=self._detect_primary_language(repo),
                        forks_count=repo.get("forks_count", 0),
                        stargazers_count=repo.get("stargazers_count", 0),
                        created_at=repo.get("created_at"),
                        updated_at=repo.get("updated_at"),
                    )
                )

        return repos

    async def search_user_repos(self, query: str, access_token: str,
                                 owner: Optional[str] = None) -> List[GitHubRepository]:
        """
        Search for repositories by user.

        Args:
            query: Search query
            access_token: OAuth access token
            owner: Optional owner to filter by

        Returns:
            List of matching GitHubRepository objects
        """
        import httpx

        repos = []
        search_query = query

        if owner:
            search_query = f"user:{owner} {query}"

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://api.github.com/search/repositories",
                headers={
                    "Authorization": f"token {access_token}",
                    "Accept": "application/vnd.github.v3+json",
                },
                params={"q": search_query, "per_page": 50},
            )

            if response.status_code == 200:
                data = response.json()
                for item in data.get("items", []):
                    repos.append(
                        GitHubRepository(
                            id=item.get("id"),
                            name=item.get("name", ""),
                            full_name=item.get("full_name", ""),
                            owner=item.get("owner", {}).get("login", ""),
                            description=item.get("description"),
                            private=item.get("private", False),
                            html_url=item.get("html_url", ""),
                            clone_url=item.get("clone_url", ""),
                            default_branch=item.get("default_branch", "main"),
                            language=self._detect_primary_language(item),
                            forks_count=item.get("forks_count", 0),
                            stargazers_count=item.get("stargazers_count", 0),
                            created_at=item.get("created_at"),
                            updated_at=item.get("updated_at"),
                        )
                    )

        return repos

    async def get_repository_details(
        self, owner: str, name: str, access_token: str
    ) -> Optional[GitHubRepository]:
        """
        Get detailed information for a specific repository.

        Args:
            owner: Repository owner
            name: Repository name
            access_token: OAuth access token

        Returns:
            GitHubRepository object or None if not found
        """
        import httpx

        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"https://api.github.com/repos/{owner}/{name}",
                headers={
                    "Authorization": f"token {access_token}",
                    "Accept": "application/vnd.github.v3+json",
                },
            )

            if response.status_code == 404:
                return None

            if response.status_code != 200:
                raise HTTPException(
                    status_code=response.status_code,
                    detail="Failed to fetch repository details",
                )

            data = response.json()

            return GitHubRepository(
                id=data.get("id"),
                name=data.get("name", ""),
                full_name=data.get("full_name", ""),
                owner=data.get("owner", {}).get("login", ""),
                description=data.get("description"),
                private=data.get("private", False),
                html_url=data.get("html_url", ""),
                clone_url=data.get("clone_url", ""),
                default_branch=data.get("default_branch", "main"),
                language=self._detect_primary_language(data),
                forks_count=data.get("forks_count", 0),
                stargazers_count=data.get("stargazers_count", 0),
                created_at=data.get("created_at"),
                updated_at=data.get("updated_at"),
            )

    def _detect_primary_language(self, repo_data: dict) -> Optional[str]:
        """Extract primary language from repo data."""
        languages = repo_data.get("languages") or repo_data.get("language")
        if isinstance(languages, dict):
            return list(languages.keys())[0] if languages else None
        return languages

    async def test_connection(self, access_token: str) -> bool:
        """Test if the access token is valid."""
        import httpx

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"token {access_token}",
                    "Accept": "application/vnd.github.v3+json",
                },
            )
            return response.status_code == 200


def get_github_service(db: Session = Depends(get_db)) -> GitHubService:
    """Dependency provider for GitHubService."""
    # Note: In real implementation, auth_service should be passed based on current user
    # This is a simplified pattern for demonstration
    from app.services.auth_service import get_auth_service
    auth_service = AuthService(db)
    return GitHubService(db, auth_service)