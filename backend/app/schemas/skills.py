"""Pydantic schemas for Skill Discovery & Selection."""

from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID

from pydantic import BaseModel, Field


class SkillBase(BaseModel):
    """Base skill schema with core identity."""

    id: str
    name: str
    description: Optional[str] = None
    domain: Optional[str] = None
    file_path: Optional[str] = None


class SkillDetail(SkillBase):
    """Detailed skill schema with all parsed metadata."""

    capabilities: List[str] = []
    dependencies: List[str] = []
    compatibility: List[str] = []
    instruction_prompt: Optional[str] = None
    category: Optional[str] = None
    skill_type: Optional[str] = None


class SkillListResponse(BaseModel):
    """Paginated list of skills."""

    skills: List[SkillBase]
    total: int
    skip: int = 0
    limit: int = 100


class DomainListResponse(BaseModel):
    """List of available skill domains."""

    domains: List[str]


class SkillSelectionCreate(BaseModel):
    """Schema for selecting a skill for a project."""

    skill_id: str = Field(..., description="Stable skill identifier from library (includes domain prefix)")


class SkillSelectionUpdate(BaseModel):
    """Schema for updating a skill selection."""

    sort_order: Optional[int] = Field(None, ge=0)


class SkillSelectionOut(BaseModel):
    """Skill selection output schema."""

    id: UUID
    project_id: UUID
    skill_id: str
    sort_order: int
    created_at: datetime

    class Config:
        from_attributes = True


class ProjectSkillConfig(BaseModel):
    """Project skill configuration summary."""

    project_id: UUID
    selected_skills: List[SkillSelectionOut]
    available_skills: List[SkillBase]