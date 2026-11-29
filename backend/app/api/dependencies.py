"""API Dependencies for Agent/Skill Discovery."""

from typing import Generator, Optional
from fastapi import Depends, Request, HTTPException
from sqlalchemy.orm import Session

from app.database.session import SessionLocal, engine, Base
from app.core.config import settings
from app.schemas.auth import TokenData


def get_db() -> Generator:
    """Dependency to get a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Import security functions from the security module
from app.core.security import verify_token, get_current_user, get_authorized_project


# Re-export dependencies for use in routers
__all__ = [
    "get_db",
    "verify_token",
    "get_current_user",
    "get_authorized_project",
]