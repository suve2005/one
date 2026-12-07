"""Pydantic schemas for model invocation requests and responses."""

from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class InvocationInput(BaseModel):
    """Input schema for model invocation."""

    model_configuration_id: UUID = Field(
        ...,
        description="The model configuration ID to use for invocation.",
    )
    # The user goal is taken from the associated WorkRequest.original_request


class InvocationOut(BaseModel):
    """Output schema for a model invocation."""

    model_config_id: UUID = Field(
        description="The model configuration used for this invocation.",
    )
    provider_id: str = Field(
        description="The AI provider identity.",
    )
    model_id: str = Field(
        description="The selected model identity.",
    )
    invocation_id: UUID = Field(
        description="Unique identifier for this invocation.",
    )
    work_request_id: UUID = Field(
        description="The originating work request ID.",
    )
    status: str = Field(
        description="Invocation status: 'succeeded', 'failed', 'timeout'.",
    )
    response_text: str | None = Field(
        default=None,
        description="The model's response text, if available.",
    )
    input_token_count: int | None = Field(
        default=None,
        description="Number of input tokens, if available.",
    )
    output_token_count: int | None = Field(
        default=None,
        description="Number of output tokens, if available.",
    )
    total_token_count: int | None = Field(
        default=None,
        description="Total token count, if available.",
    )
    execution_duration_ms: int | None = Field(
        default=None,
        description="Execution duration in milliseconds, if available.",
    )
    error_code: str | None = Field(
        default=None,
        description="Provider error code, if applicable.",
    )
    error_message: str | None = Field(
        default=None,
        description="Provider error message, if applicable.",
    )
    created_at: datetime = Field(
        description="Invocation creation timestamp.",
    )

    model_config = ConfigDict(from_attributes=True)


class InvocationListItem(BaseModel):
    """Schema for an invocation in a list response."""

    model_config_id: UUID
    provider_id: str
    model_id: str
    invocation_id: UUID
    work_request_id: UUID
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)