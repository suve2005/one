"""Schemas for project agent and skill selections."""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class SelectionReplaceRequest(BaseModel):
    """Replace the complete selection set for one selection type."""

    item_ids: list[str] = Field(default_factory=list)
    expected_version: int = Field(ge=1)

    @field_validator("item_ids")
    @classmethod
    def validate_item_ids(cls, value: list[str]) -> list[str]:
        if any(not item.strip() or len(item) > 500 for item in value):
            raise ValueError("Selection IDs must be non-empty and at most 500 characters")

        if len(value) != len(set(value)):
            raise ValueError("Duplicate selection IDs are not allowed")

        return value


class SelectionResponse(BaseModel):
    """Current selected IDs and configuration version."""

    item_ids: list[str]
    version: int
    updated_at: datetime