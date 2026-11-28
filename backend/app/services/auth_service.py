"""Authentication service for GitHub OAuth."""

import secrets
import hashlib
import json
import base64
import hmac
from datetime import datetime, timezone
from typing import Optional, Tuple
from urllib.parse import urlencode

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas.auth import GitHubOAuthURL, GitHubUser, Token, TokenData
from app.database.session import get_db
from app.models.project import User, GitHubConnection
from app.services.credential_store import store_github_token


class AuthService:
    """Service for handling authentication operations."""

    def __init__(self, db: Session):
        self.db = db

    def get_oauth_url(self, redirect_uri: str) -> Tuple[str, str]:
        """
        Generate GitHub OAuth URL for user authorization.

        Returns:
            Tuple of (oauth_url, state)
        """
        state = secrets.token_urlsafe(32)

        params = {
            "client_id": settings.github_client_id,
            "redirect_uri": redirect_uri,
            "state": state,
            "scope": "repo read:user user:email",
        }

        oauth_url = f"https://github.com/login/oauth/authorize?{urlencode(params)}"

        return oauth_url, state

    async def exchange_code_for_token(self, code: str) -> dict:
        """
        Exchange OAuth authorization code for access token.

        Args:
            code: Authorization code from GitHub callback

        Returns:
            Dictionary with access_token and other token data
        """
        import httpx

        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://github.com/login/oauth/access_token",
                data={
                    "client_id": settings.github_client_id,
                    "client_secret": settings.github_client_secret,
                    "code": code,
                },
                headers={"Accept": "application/json"},
            )
            return response.json()

    async def get_github_user(self, access_token: str) -> GitHubUser:
        """
        Fetch user information from GitHub API.

        Args:
            access_token: OAuth access token

        Returns:
            GitHubUser object with user information
        """
        import httpx

        async with httpx.AsyncClient() as client:
            response = await client.get(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"token {access_token}",
                    "Accept": "application/vnd.github.v3+json",
                },
            )
            data = response.json()

            return GitHubUser(
                id=data.get("id"),
                login=data.get("login", ""),
                email=data.get("email", "") or self._get_user_email(access_token),
                name=data.get("name", data.get("login", "")),
                avatar_url=data.get("avatar_url"),
                html_url=data.get("html_url"),
            )

    def _get_user_email(self, access_token: str) -> str:
        """Get primary email from GitHub."""
        import requests

        response = requests.get(
            "https://api.github.com/user/emails",
            headers={
                "Authorization": f"token {access_token}",
                "Accept": "application/vnd.github.v3+json",
            },
        )
        if response.status_code == 200:
            emails = response.json()
            for email in emails:
                if email.get("primary") and email.get("verified"):
                    return email.get("email", "")

        return ""
        
    def create_or_update_user(
        self,
        github_user: GitHubUser,
        access_token: str,
    ) -> User:
        """Create or update the local user and their GitHub connection."""

        connection = (
            self.db.query(GitHubConnection)
            .filter(GitHubConnection.github_user_id == github_user.id)
            .first()
        )

        credential_ref = store_github_token(
            github_user.id,
            access_token,
        )

        try:
            if connection:
                user = connection.user

                if user is None:
                    raise RuntimeError("GitHub connection has no associated user")

                user.display_name = github_user.name or github_user.login
                user.email = github_user.email or None

                connection.github_username = github_user.login
                connection.credential_ref = credential_ref
                connection.connected_at = datetime.now(timezone.utc)

            else:
                user = User(
                    display_name=github_user.name or github_user.login,
                    email=github_user.email or None,
                )
                self.db.add(user)
                self.db.flush()

                connection = GitHubConnection(
                    user_id=user.id,
                    github_user_id=github_user.id,
                    github_username=github_user.login,
                    credential_ref=credential_ref,
                )
                self.db.add(connection)

            self.db.commit()
            self.db.refresh(user)

            return user

        except Exception:
            self.db.rollback()
            raise

    def create_token(self, user_id: int, github_id: int = None) -> Token:
        """Create a JWT token for the user."""
        # For simplicity, using a basic token structure
        # In production, use proper JWT with PyJWT
        payload = {"user_id": str(user_id), "github_id": github_id}
        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(payload).encode()
        ).decode()

        # Create a simple signature
        signature = hmac.new(
            settings.db_password.encode(),  # Use DB password as secret
            payload_b64.encode(),
            hashlib.sha256,
        ).hexdigest()[:21]

        token = f"{payload_b64}.{signature}"

        return Token(access_token=token, token_type="bearer")

    def verify_token(self, token: str) -> Optional[TokenData]:
        """Verify and decode a token."""
        try:
            parts = token.split(".")
            if len(parts) != 2:
                return None

            payload_b64, signature = parts

            # Verify signature
            expected_sig = hmac.new(
                settings.db_password.encode(),
                payload_b64.encode(),
                hashlib.sha256,
            ).hexdigest()[:21]

            if not hmac.compare_digest(signature, expected_sig):
                return None

            payload = json.loads(base64.urlsafe_b64decode(payload_b64))

            return TokenData(
                user_id=payload.get("user_id"),
                github_id=payload.get("github_id"),
            )
        except Exception:
            return None


def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
    """Dependency provider for AuthService."""
    return AuthService(db)