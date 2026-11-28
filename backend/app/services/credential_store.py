"""Secure storage for GitHub OAuth credentials."""

import keyring

SERVICE_NAME = "one.github"
REFERENCE_PREFIX = f"keyring:{SERVICE_NAME}:"


def store_github_token(github_user_id: int, access_token: str) -> str:
    """Store a GitHub token and return its non-secret reference."""
    if not access_token:
        raise ValueError("GitHub access token cannot be empty")

    account = str(github_user_id)
    keyring.set_password(SERVICE_NAME, account, access_token)

    return f"{REFERENCE_PREFIX}{account}"


def get_github_token(credential_ref: str) -> str:
    """Retrieve a GitHub token using its stored reference."""
    if not credential_ref.startswith(REFERENCE_PREFIX):
        raise ValueError("Invalid GitHub credential reference")

    account = credential_ref[len(REFERENCE_PREFIX):]
    if not account.isdecimal():
        raise ValueError("Invalid GitHub credential reference")

    token = keyring.get_password(SERVICE_NAME, account)

    if not token:
        raise LookupError("GitHub credential was not found")

    return token


def delete_github_token(credential_ref: str) -> None:
    """Delete a stored GitHub token if it exists."""
    if not credential_ref.startswith(REFERENCE_PREFIX):
        raise ValueError("Invalid GitHub credential reference")

    account = credential_ref[len(REFERENCE_PREFIX):]
    if not account.isdecimal():
        raise ValueError("Invalid GitHub credential reference")

    if keyring.get_password(SERVICE_NAME, account) is None:
        return

    keyring.delete_password(SERVICE_NAME, account)