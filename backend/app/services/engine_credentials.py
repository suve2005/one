
"""AI provider secrets stored in OS keyring, never in the database."""

import keyring
from keyring.errors import PasswordDeleteError

SERVICE_NAME = "one.ai-provider"


class CredentialStoreError(RuntimeError):
    """Raised when secure credential storage is unavailable."""


def store_provider_secret(
    user_id: str,
    credential_id: str,
    secret: str,
) -> str:
    ref = f"ai:{user_id}:{credential_id}"

    try:
        keyring.set_password(SERVICE_NAME, ref, secret)
    except Exception as exc:
        raise CredentialStoreError(
            "Secure credential storage is unavailable on this machine."
        ) from exc

    return ref


def get_provider_secret(credential_ref: str) -> str | None:
    try:
        return keyring.get_password(SERVICE_NAME, credential_ref)
    except Exception as exc:
        raise CredentialStoreError(
            "Secure credential storage is unavailable."
        ) from exc


def delete_provider_secret(credential_ref: str) -> None:
    try:
        keyring.delete_password(SERVICE_NAME, credential_ref)
    except PasswordDeleteError:
        # Deleting an already-missing secret is harmless.
        return
    except Exception as exc:
        raise CredentialStoreError(
            "Secure credential storage is unavailable."
        ) from exc
