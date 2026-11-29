"""Pydantic schemas for Agent Discovery & Selection."""

from datetime import datetime
from typing import Optional, List, Dict, Any
from uuid import UUID

from pydantic import BaseModel, Field


class AgentBase(BaseModel):
    """Base agent schema with core identity."""

    id: str
    name: str
    description: Optional[str] = None
    file_path: Optional[str] = None


class AgentDetail(AgentBase):
    """Detailed agent schema with all parsed metadata."""

    responsibilities: List[str] = []
    objectives: List[str] = []
    skills: List[str] = []
    domains: List[str] = []
    system_prompt: Optional[str] = None
    tools_schema: Dict[str, Any] = {}
    category: Optional[str] = None


class AgentListResponse(BaseModel):
    """Paginated list of agents."""

    agents: List[AgentBase]
    total: int
    skip: int = 0
    limit: int = 100


class AgentSelectionCreate(BaseModel):
    """Schema for selecting an agent for a project."""

    agent_id: str = Field(..., description="Stable agent identifier from library")


class AgentSelectionUpdate(BaseModel):
    """Schema for updating an agent selection."""

    sort_order: Optional[int] = Field(None, ge=0)


class AgentSelectionOut(BaseModel):
    """Agent selection output schema."""

    id: UUID
    project_id: UUID
    agent_id: str
    sort_order: int
    created_at: datetime

    class Config:
        from_attributes = True


class ProjectAgentConfig(BaseModel):
    """Project agent configuration summary."""

    project_id: UUID
    selected_agents: List[AgentSelectionOut]
    available_agents: List[AgentBase]