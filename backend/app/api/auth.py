"""Authentication API endpoints."""

import hashlib
import hmac
from datetime import datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas.auth import GitHubOAuthURL, GitHubUser, Token
from app.services.auth_service import AuthService, get_auth_service
from app.database.session import get_db

router = APIRouter()


# In-memory storage for OAuth state (in production, use Redis or database)
_oauth_states: dict = {}


def _store_oauth_state(state: str, timeout_minutes: int = 10) -> None:
    """Store OAuth state with expiration."""
    _oauth_states[state] = datetime.utcnow() + timedelta(minutes=timeout_minutes)


def _validate_oauth_state(state: str) -> bool:
    """Validate OAuth state and clean up expired states."""
    # Clean up expired states
    now = datetime.utcnow()
    expired_states = [s for s, exp in _oauth_states.items() if exp < now]
    for s in expired_states:
        del _oauth_states[s]

    if state not in _oauth_states:
        return False

    del _oauth_states[state]  # One-time use
    return True


def _sign_state(state: str) -> str:
    """Sign state parameter to prevent tampering."""
    signature = hmac.new(
        settings.db_password.encode(),
        state.encode(),
        hashlib.sha256,
    ).hexdigest()[:21]
    return f"{state}.{signature}"


def _verify_signed_state(signed_state: str) -> Optional[str]:
    """Verify signed state and return the original state if valid."""
    try:
        parts = signed_state.split(".")
        if len(parts) != 2:
            return None

        state, signature = parts
        expected_sig = hmac.new(
            settings.db_password.encode(),
            state.encode(),
            hashlib.sha256,
        ).hexdigest()[:21]

        if not hmac.compare_digest(signature, expected_sig):
            return None

        return state
    except Exception:
        return None


@router.get("/github/login")
async def github_login():
    """Redirect the browser to GitHub OAuth using a signed one-time state."""
    oauth_url, original_state = AuthService(None).get_oauth_url(settings.github_redirect_uri)
    _store_oauth_state(original_state)

    parts = urlsplit(oauth_url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["state"] = _sign_state(original_state)
    redirect_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)
@router.get("/github-url", response_model=GitHubOAuthURL)
async def get_github_oauth_url():
    """
    Get the GitHub OAuth URL for user authorization.

    Returns:
        GitHubOAuthURL with the authorization URL and signed state parameter
    """
    oauth_url, state = get_github_oauth_service().get_oauth_url(settings.github_redirect_uri)

    # Store state for later validation
    _store_oauth_state(state)

    # Return signed state (frontend will pass this back via cookie)
    return GitHubOAuthURL(url=oauth_url, state=_sign_state(state))


def get_github_oauth_service() -> AuthService:
    """Helper to get AuthService without DB dependency for OAuth flow."""
    # Simple instance without DB for OAuth URL generation
    from app.core.config import settings
    return AuthService(None)


@router.get("/github/callback")
async def github_oauth_callback(
    request: Request,
    code: str,
    state: str,
    db: Session = Depends(get_db),
):
    """
    Handle GitHub OAuth callback.

    This endpoint is called by GitHub after the user authorizes the application.
    GitHub redirects via HTTP GET with code and state as query parameters.

    Args:
        request: FastAPI request object
        code: OAuth authorization code from GitHub
        state: OAuth state parameter (must match what was generated)

    Returns:
        Redirect response to frontend with JWT in secure cookie
    """
    # Verify signed state
    original_state = _verify_signed_state(state)
    if not original_state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or tampered state parameter",
        )

    # Validate state matches what was stored (CSRF protection)
    if not _validate_oauth_state(original_state):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired state parameter",
        )

    auth_service = AuthService(db)

    try:
        # Exchange code for access token
        token_data = await auth_service.exchange_code_for_token(code)
        access_token = token_data.get("access_token")

        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to get access token from GitHub",
            )

        # Get user info from GitHub
        github_user = await auth_service.get_github_user(access_token)

        # Create or update user in database
        # TODO: Implement user creation/updating logic
        # For now, just return the token

        # Create our internal JWT token
        token = auth_service.create_token(
            user_id=github_user.id,
            github_id=github_user.id,
        )

        # Set JWT in HTTP-only cookie and redirect to frontend
        frontend_url = settings.frontend_url

        response = RedirectResponse(url=frontend_url, status_code=303)

        # Set secure HTTP-only cookie
        response.set_cookie(
            key="access_token",
            value=token.access_token,
            httponly=True,
            secure=settings.debug is False,  # Set True in production with HTTPS
            samesite="lax",
            max_age=60 * 60 * 24,  # 24 hours
            path="/",
        )

        return response

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"OAuth callback failed: {str(e)}",
        )


@router.get("/github/user", response_model=GitHubUser)
async def get_current_github_user(
    token: str,
    db: Session = Depends(get_db),
):
    """
    Get the current authenticated GitHub user's information.

    Args:
        token: Access token from OAuth flow

    Returns:
        GitHubUser with user information
    """
    auth_service = AuthService(db)

    # Verify token
    token_data = auth_service.verify_token(token)
    if not token_data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    try:
        github_user = await auth_service.get_github_user(token)
        return github_user
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get GitHub user: {str(e)}",
        )


@router.post("/test-token", response_model=GitHubUser)
async def test_github_token(access_token: str):
    """
    Test if a GitHub access token is valid and get user info.

    This endpoint is useful for the frontend to verify connection status.

    Args:
        access_token: GitHub OAuth access token

    Returns:
        GitHubUser if token is valid
    """
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Access token is required",
        )

    auth_service = AuthService(None)

    try:
        github_user = await auth_service.get_github_user(access_token)
        return github_user
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {str(e)}",
        )
