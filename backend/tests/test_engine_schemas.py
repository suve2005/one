
"""Validation tests for AI engine API schemas."""

import pytest
from pydantic import ValidationError
from uuid import uuid4

from app.schemas.engine import (
    CredentialCreate,
    CredentialUpdate,
    ProfileCreate,
    AssignmentInput,
    EngineConfigUpdate,
    ConnectionTestRequest,
)


def test_credential_create_accepts_valid_data():
    payload = CredentialCreate(
        provider_id="OPENAI",
        label="Main OpenAI",
        api_key="test-secret-key",
    )

    assert payload.provider_id == "openai"
    assert payload.label == "Main OpenAI"


def test_credential_create_rejects_empty_label():
    with pytest.raises(ValidationError):
        CredentialCreate(
            provider_id="openai",
            label="   ",
            api_key="test-secret",
        )


def test_credential_create_rejects_empty_api_key():
    with pytest.raises(ValidationError):
        CredentialCreate(
            provider_id="openai",
            label="Main",
            api_key="   ",
        )


def test_credential_create_rejects_unsupported_provider():
    with pytest.raises(ValidationError):
        CredentialCreate(
            provider_id="unknown",
            label="Main",
            api_key="test-secret",
        )


def test_credential_update_rejects_empty_label():
    with pytest.raises(ValidationError):
        CredentialUpdate(label="   ")


def test_credential_update_rejects_empty_api_key():
    with pytest.raises(ValidationError):
        CredentialUpdate(api_key="   ")


def test_profile_create_accepts_supported_model():
    payload = ProfileCreate(
        name="Local Engine",
        scope="user",
        provider_id="ollama",
        model_id="Llama 3.3",
    )

    payload.validate_model()

    assert payload.scope == "user"
    assert payload.provider_id == "ollama"


def test_profile_create_rejects_unsupported_model():
    payload = ProfileCreate(
        name="Invalid Engine",
        provider_id="openai",
        model_id="Unknown Model",
        credential_id=uuid4(),
    )

    with pytest.raises(ValueError):
        payload.validate_model()


def test_profile_create_rejects_custom_url_for_openai():
    payload = ProfileCreate(
        name="Invalid URL Profile",
        provider_id="openai",
        model_id="GPT-4.1",
        credential_id=uuid4(),
        base_url="https://example.com",
    )

    with pytest.raises(ValueError):
        payload.validate_model()


def test_profile_create_rejects_missing_api_credential():
    payload = ProfileCreate(
        name="Missing Credential",
        provider_id="openai",
        model_id="GPT-4.1",
    )

    with pytest.raises(ValueError):
        payload.validate_model()


def test_assignment_rejects_empty_agent_id():
    with pytest.raises(ValidationError):
        AssignmentInput(
            agent_id="   ",
            engine_profile_id=uuid4(),
        )


def test_engine_config_preserves_omitted_assignments():
    payload = EngineConfigUpdate(mode="individual")

    assert "assignments" not in payload.model_fields_set
    assert payload.assignments is None


def test_engine_config_distinguishes_explicit_empty_assignments():
    payload = EngineConfigUpdate(
        mode="individual",
        assignments=[],
    )

    assert "assignments" in payload.model_fields_set
    assert payload.assignments == []


def test_connection_test_hides_api_key_from_repr():
    payload = ConnectionTestRequest(
        provider_id="openai",
        api_key="secret-value",
    )

    assert "secret-value" not in repr(payload)
