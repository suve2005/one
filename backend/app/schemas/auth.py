"""Pydantic schemas for authentication."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr


class Token(BaseModel):
    """Token response schema."""

    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    """Token data schema."""

    user_id: Optional[int] = None
    github_id: Optional[int] = None


class UserBase(BaseModel):
    """Base user schema."""

    email: Optional[EmailStr] = None
    github_id: Optional[int] = None
    github_username: Optional[str] = None
    is_active: Optional[bool] = True


class UserCreate(UserBase):
    """User creation schema."""

    email: EmailStr


class UserOut(UserBase):
    """User output schema."""

    id: int
    uuid: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class UserInDBBase(UserBase):
    """Base user in database schema."""

    id: int
    hashed_password: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class GitHubOAuthURL(BaseModel):
    """GitHub OAuth URL response."""

    url: str
    state: str


class GitHubOAuthCallback(BaseModel):
    """GitHub OAuth callback parameters."""

    code: str
    state: str


class GitHubUser(BaseModel):
    """GitHub user information."""

    id: int
    login: str
    email: str
    name: str
    avatar_url: Optional[str] = None
    html_url: Optional[str] = None