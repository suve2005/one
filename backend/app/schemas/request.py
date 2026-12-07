"""Pydantic schemas for request/goal handling."""

from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, computed_field, validator


class RequestIn(BaseModel):
    """Input schema for submitting a development goal."""

    title: str = Field(
        ...,
        description="A short title/summary of the development goal.",
        min_length=1,
        max_length=200,
    )
    original_request: str = Field(
        ...,
        description="The full development goal description.",
        min_length=1,
    )
    input_mode: str = Field(
        "provided_plan",
        description="The mode of request input. 'provided_plan' means a plan was provided, "
        "'outcome' means only the desired outcome is specified, "
        "'hybrid' means both a plan and outcome are provided.",
    )
    project_id: UUID = Field(
        ...,
        description="The ID of the project this request belongs to.",
    )

    @validator("input_mode")
    def validate_input_mode(cls, v):
        """Validate that input_mode is one of the allowed values."""
        valid_modes = {"provided_plan", "outcome", "hybrid"}
        if v not in valid_modes:
            raise ValueError(
                f"input_mode must be one of {valid_modes}, got '{v}'"
            )
        return v


class RequestOut(BaseModel):
    """Output schema for a submitted request."""

    model_config = ConfigDict(from_attributes=True)

    request_id: UUID
    title: str
    original_request: str
    input_mode: str
    status: str
    project_id: UUID
    user_id: UUID | None = None
    created_at: str

    @computed_field
    @property
    def is_active(self) -> bool:
        return self.status == "created"


class RequestListItem(BaseModel):
    """Schema for a request in a list response."""

    model_config = ConfigDict(from_attributes=True)

    request_id: UUID
    title: str
    original_request: str
    input_mode: str
    status: str
    created_at: str