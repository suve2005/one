"""Security utilities for authentication and authorization."""

import base64
import json
import hashlib
import hmac
import uuid
from typing import Optional, Union
from uuid import UUID

from fastapi import Request, HTTPException, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.session import get_db
from app.models.project import User, Project
from app.schemas.auth import TokenData


def verify_token(token: str) -> Optional[TokenData]:
    """
    Verify and decode a JWT-like token.

    The existing token format is: {payload_base64}.{hmac_signature}
    Uses the DB password as the signing key (consistent with existing auth_service.py).
    """
    try:
        parts = token.split(".")
        if len(parts) != 2:
            return None

        payload_b64, signature = parts

        # Verify signature using the same method as auth_service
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


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    """
    Get the current authenticated user from the JWT cookie.

    Reads the 'access_token' HTTP-only cookie set during GitHub OAuth callback,
    verifies the token signature, and returns the corresponding User object.

    Raises 401 if no valid token is found or user not active.
    """
    # Read the access_token cookie
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required - no access token cookie found",
        )

    # Verify the token
    token_data = verify_token(token)
    if not token_data:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authentication token",
        )

    # Fetch user from database - handle both UUID and string user_id
    user_id = token_data.user_id
    if isinstance(user_id, str):
        try:
            user_id = UUID(user_id)
        except ValueError:
            raise HTTPException(status_code=401, detail="Invalid user_id format")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=401,
            detail="User not found",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Inactive user",
        )

    return user


def get_authorized_project(
    project_id: Union[str, UUID, int],
    current_user: User = Depends(lambda: None),  # Will be overridden by depends
    db: Session = Depends(get_db),
) -> Project:
    """
    Verify that the current user owns or has access to the project.

    Check that the project's user_id matches the current user's id.
    Raises 403 if the user doesn't have access, 404 if project not found.
    """
    # Convert project_id to UUID if needed
    pid = project_id
    if isinstance(pid, int):
        # Convert int to string for UUID comparison (handles legacy int IDs)
        if pid <= 0:
            raise HTTPException(status_code=404, detail="Project not found")
        pid = str(uuid.UUID(int=pid))
    elif isinstance(pid, str):
        try:
            pid = UUID(pid)
        except ValueError:
            raise HTTPException(status_code=404, detail="Project not found")

    project = db.query(Project).filter(Project.id == pid).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Check ownership: project's user_id must match current user's id
    if project.user_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="Access denied - you don't own this project",
        )

    return project


# Convenience dependency that combines auth + project check
def get_authorized_project_dependency(
    project_id: Union[str, UUID, int],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Project:
    """
    Combined dependency that authenticates the user and verifies project access.

    Usage: Depends(get_authorized_project_dependency)
    """
    return get_authorized_project(project_id=project_id, current_user=current_user, db=db)