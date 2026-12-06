
"""Pydantic request/response schemas for engine configuration."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.engine_providers import get_provider, is_supported_model


def clean_required_text(value: str, field_name: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{field_name} cannot be empty.")
    return value


class CredentialCreate(BaseModel):
    provider_id: str = Field(min_length=2, max_length=64)
    label: str = Field(min_length=1, max_length=100)
    api_key: str = Field(min_length=1, max_length=4096, repr=False)

    @field_validator("provider_id")
    @classmethod
    def validate_provider(cls, value):
        value = value.strip().lower()
        provider = get_provider(value)

        if not provider or not provider["requires_api_key"]:
            raise ValueError("A supported API-key provider is required.")

        return value

    @field_validator("label")
    @classmethod
    def validate_label(cls, value):
        return clean_required_text(value, "Credential label")

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, value):
        return clean_required_text(value, "API key")


class CredentialUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=100)
    api_key: str | None = Field(default=None, min_length=1, max_length=4096, repr=False)

    @field_validator("label")
    @classmethod
    def validate_label(cls, value):
        if value is None:
            return None
        return clean_required_text(value, "Credential label")

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, value):
        if value is None:
            return None
        return clean_required_text(value, "API key")


class CredentialRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_id: str
    label: str
    secret_last_four: str | None
    created_at: datetime
    updated_at: datetime


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scope: Literal["project", "user"] = "project"
    provider_id: str = Field(min_length=2, max_length=64)
    model_id: str = Field(min_length=1, max_length=160)
    credential_id: UUID | None = None
    base_url: str | None = Field(default=None, max_length=500)
    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, ge=0, le=1)
    max_tokens: int | None = Field(default=None, gt=0)

    @field_validator("provider_id")
    @classmethod
    def normalize_provider(cls, value):
        return clean_required_text(value, "Provider ID").lower()

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value):
        return clean_required_text(value, "Profile name")

    @field_validator("model_id")
    @classmethod
    def normalize_model(cls, value):
        return clean_required_text(value, "Model ID")

    def validate_model(self):
        provider = get_provider(self.provider_id)

        if not provider or not is_supported_model(self.provider_id, self.model_id):
            raise ValueError("Unsupported provider/model combination.")

        if not provider["supports_base_url"] and self.base_url:
            raise ValueError("This provider does not allow a custom base URL.")

        if provider["requires_api_key"] and not self.credential_id:
            raise ValueError("Select a saved API credential for this provider.")

        if not provider["requires_api_key"] and self.credential_id:
            raise ValueError("This provider does not require an API credential.")


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID | None
    user_id: UUID
    scope: Literal["project", "user"]
    name: str
    provider_id: str
    model_id: str
    credential_id: UUID | None
    base_url: str | None
    temperature: float | None
    top_p: float | None
    max_tokens: int | None
    created_at: datetime
    updated_at: datetime


class AssignmentInput(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100)
    engine_profile_id: UUID

    @field_validator("agent_id")
    @classmethod
    def validate_agent_id(cls, value):
        return clean_required_text(value, "Agent ID")


class EngineConfigUpdate(BaseModel):
    mode: Literal["shared", "individual"]

    # Omitted means preserve the previously saved shared profile.
    shared_profile_id: UUID | None = None

    # None means preserve existing assignments.
    # An explicit [] means clear all assignments.
    assignments: list[AssignmentInput] | None = None


class EngineConfigRead(BaseModel):
    project_id: UUID
    mode: Literal["shared", "individual"]
    shared_profile_id: UUID | None
    version: int
    assignments: list[AssignmentInput]


class ConnectionTestRequest(BaseModel):
    profile_id: UUID | None = None
    provider_id: str | None = None
    model_id: str | None = None
    credential_id: UUID | None = None
    api_key: str | None = Field(default=None, repr=False)
    base_url: str | None = Field(default=None, max_length=500)

    @field_validator("provider_id")
    @classmethod
    def normalize_provider(cls, value):
        if value is None:
            return None
        return clean_required_text(value, "Provider ID").lower()

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, value):
        if value is None:
            return None
        return clean_required_text(value, "API key")
