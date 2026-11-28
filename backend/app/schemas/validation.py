from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ConfigurationValidationIssue(BaseModel):
    code: str
    severity: Literal["error", "warning"]
    item_type: Literal["agent", "skill", "configuration"]
    item_id: str | None = None
    related_item_id: str | None = None
    message: str


class ConfigurationValidationResponse(BaseModel):
    project_id: UUID
    valid: bool
    catalog_revision: str | None = None
    configuration_version: int
    selected_agents: int
    selected_skills: int
    issues: list[ConfigurationValidationIssue] = Field(default_factory=list)