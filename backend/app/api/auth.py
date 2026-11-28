"""Authentication API endpoints."""

import hashlib
import hmac
from datetime import datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import Optional

from fastapi import APIRouter, Body, Cookie, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.schemas.auth import GitHubOAuthURL, GitHubUser, Token
from app.services.auth_service import AuthService, get_auth_service
from app.database.session import get_db
from app.services.credential_store import get_github_token

from uuid import UUID
from app.models.project import User

router = APIRouter()

def get_current_user(
    access_token: Optional[str] = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated local user from the session cookie."""

    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    token_data = AuthService(db).verify_token(access_token)

    if not token_data or not token_data.user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session",
        )

    try:
        user_id = UUID(token_data.user_id)
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session user ID",
        )

    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found",
        )

    return user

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
    secret = settings.session_secret_key

    if not secret or len(secret) < 32:
        raise RuntimeError("SESSION_SECRET_KEY is not configured correctly")

    signature = hmac.new(
        secret.encode(),
        state.encode(),
        hashlib.sha256,
    ).hexdigest()

    return f"{state}.{signature}"


def _verify_signed_state(signed_state: str) -> Optional[str]:
    """Verify signed state and return the original state if valid."""
    try:
        secret = settings.session_secret_key

        if not secret or len(secret) < 32:
            return None

        parts = signed_state.split(".")

        if len(parts) != 2:
            return None

        state, signature = parts

        expected_signature = hmac.new(
            secret.encode(),
            state.encode(),
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_signature):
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
    """Return an OAuth URL containing the signed state parameter."""

    oauth_url, original_state = get_github_oauth_service().get_oauth_url(
        settings.github_redirect_uri
    )

    _store_oauth_state(original_state)

    signed_state = _sign_state(original_state)

    parts = urlsplit(oauth_url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["state"] = signed_state

    signed_oauth_url = urlunsplit((
        parts.scheme,
        parts.netloc,
        parts.path,
        urlencode(query),
        parts.fragment,
    ))

    return GitHubOAuthURL(
        url=signed_oauth_url,
        state=signed_state,
    )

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
    """Handle GitHub OAuth callback and establish a local session."""

    original_state = _verify_signed_state(state)
    if not original_state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or tampered state parameter",
        )

    if not _validate_oauth_state(original_state):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired state parameter",
        )

    auth_service = AuthService(db)

    try:
        oauth_response = await auth_service.exchange_code_for_token(code)
        access_token = oauth_response.get("access_token")

        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to get access token from GitHub",
            )

        github_user = await auth_service.get_github_user(access_token)

        user = auth_service.create_or_update_user(
            github_user=github_user,
            access_token=access_token,
        )

        token = auth_service.create_token(
            user_id=str(user.id),
            github_id=github_user.id,
        )

        response = RedirectResponse(
            url=settings.frontend_url,
            status_code=303,
        )

        response.set_cookie(
            key="access_token",
            value=token.access_token,
            httponly=True,
            secure=settings.frontend_url.startswith("https://"),
            samesite="lax",
            max_age=60 * 60 * 24,
            path="/",
        )

        return response

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"OAuth callback failed: {str(e)}",
        )


@router.get("/github/user", response_model=GitHubUser)
async def get_current_github_user(
    current_user: User = Depends(get_current_user),
):
    """Get the authenticated user's GitHub profile."""

    connection = current_user.github_connection

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="GitHub account is not connected",
        )

    try:
        access_token = get_github_token(connection.credential_ref)
    except (LookupError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="GitHub credential unavailable. Reconnect your account.",
        )

    try:
        return await AuthService(None).get_github_user(access_token)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unable to retrieve GitHub profile",
        )

@router.post("/test-token", response_model=GitHubUser)
async def test_github_token(
    access_token: str = Body(..., embed=True),
):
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
