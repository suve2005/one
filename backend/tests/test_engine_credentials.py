
"""Unit tests for secure AI provider credential storage."""

from unittest.mock import patch

import pytest
from keyring.errors import PasswordDeleteError

from app.services.engine_credentials import (
    SERVICE_NAME,
    CredentialStoreError,
    store_provider_secret,
    get_provider_secret,
    delete_provider_secret,
)


def test_store_secret_uses_ai_provider_keyring_namespace():
    with patch(
        "app.services.engine_credentials.keyring.set_password"
    ) as set_password:
        result = store_provider_secret(
            "user-123",
            "credential-456",
            "test-secret",
        )

    assert result == "ai:user-123:credential-456"
    set_password.assert_called_once_with(
        SERVICE_NAME,
        result,
        "test-secret",
    )


def test_get_secret_reads_from_keyring():
    with patch(
        "app.services.engine_credentials.keyring.get_password",
        return_value="test-secret",
    ) as get_password:
        result = get_provider_secret("ai:user-123:credential-456")

    assert result == "test-secret"
    get_password.assert_called_once_with(
        SERVICE_NAME,
        "ai:user-123:credential-456",
    )


def test_get_missing_secret_returns_none():
    with patch(
        "app.services.engine_credentials.keyring.get_password",
        return_value=None,
    ):
        result = get_provider_secret("missing-reference")

    assert result is None


def test_delete_secret_uses_keyring():
    with patch(
        "app.services.engine_credentials.keyring.delete_password"
    ) as delete_password:
        delete_provider_secret("ai:user-123:credential-456")

    delete_password.assert_called_once_with(
        SERVICE_NAME,
        "ai:user-123:credential-456",
    )


def test_deleting_missing_secret_is_harmless():
    with patch(
        "app.services.engine_credentials.keyring.delete_password",
        side_effect=PasswordDeleteError("Secret not found"),
    ):
        delete_provider_secret("missing-reference")


def test_store_failure_raises_safe_error():
    with patch(
        "app.services.engine_credentials.keyring.set_password",
        side_effect=RuntimeError("backend unavailable"),
    ):
        with pytest.raises(CredentialStoreError) as exc:
            store_provider_secret(
                "user-123",
                "credential-456",
                "test-secret",
            )

    assert "Secure credential storage is unavailable" in str(exc.value)
    assert "test-secret" not in str(exc.value)


def test_get_failure_raises_safe_error():
    with patch(
        "app.services.engine_credentials.keyring.get_password",
        side_effect=RuntimeError("backend unavailable"),
    ):
        with pytest.raises(CredentialStoreError):
            get_provider_secret("credential-reference")


def test_delete_failure_raises_safe_error():
    with patch(
        "app.services.engine_credentials.keyring.delete_password",
        side_effect=RuntimeError("backend unavailable"),
    ):
        with pytest.raises(CredentialStoreError):
            delete_provider_secret("credential-reference")
