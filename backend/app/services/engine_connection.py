
"""Provider-specific connection checks. Never return API keys or secrets."""

from urllib.parse import urlsplit

import httpx

from app.services.engine_providers import get_provider


DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "google-gemini": "https://generativelanguage.googleapis.com/v1beta",
    "xai": "https://api.x.ai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}


def validate_ollama_base_url(base_url: str) -> bool:
    """Allow HTTPS endpoints or HTTP endpoints on the local machine."""

    try:
        parsed = urlsplit(base_url)

        if parsed.scheme not in ("http", "https"):
            return False

        if not parsed.hostname:
            return False

        if parsed.username or parsed.password:
            return False

        if parsed.query or parsed.fragment:
            return False

        if parsed.port is not None and not (1 <= parsed.port <= 65535):
            return False

        if parsed.scheme == "http":
            hostname = parsed.hostname.lower()

            if hostname not in ("localhost", "127.0.0.1", "::1"):
                return False

        return True

    except ValueError:
        return False


async def test_provider_connection(
    provider_id: str,
    api_key: str | None,
    base_url: str | None = None,
) -> dict:
    provider_id = provider_id.strip().lower()
    provider = get_provider(provider_id)

    if not provider:
        return {
            "success": False,
            "message": "Unsupported provider.",
        }

    if provider["requires_api_key"] and not api_key:
        return {
            "success": False,
            "message": "An API key is required for this provider.",
        }

    if base_url and not provider["supports_base_url"]:
        return {
            "success": False,
            "message": "This provider does not allow a custom base URL.",
        }

    if provider_id == "ollama":
        effective_base_url = (
            base_url or "http://localhost:11434"
        ).rstrip("/")

        if not validate_ollama_base_url(effective_base_url):
            return {
                "success": False,
                "message": "Invalid Ollama URL. Use a valid HTTPS URL or a local HTTP URL.",
            }

        url = effective_base_url + "/api/tags"
        headers = {}

    elif provider_id == "anthropic":
        url = (
            base_url or DEFAULT_BASE_URLS[provider_id]
        ).rstrip("/") + "/models"

        headers = {
            "x-api-key": api_key or "",
            "anthropic-version": "2023-06-01",
        }

    elif provider_id == "google-gemini":
        url = (
            base_url or DEFAULT_BASE_URLS[provider_id]
        ).rstrip("/") + "/models"

        headers = {
            "x-goog-api-key": api_key or "",
        }

    else:
        url = (
            base_url or DEFAULT_BASE_URLS[provider_id]
        ).rstrip("/") + "/models"

        headers = {
            "Authorization": f"Bearer {api_key or ''}",
        }

    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            follow_redirects=False,
        ) as client:

            response = await client.get(
                url,
                headers=headers,
            )

        if 200 <= response.status_code < 300:
            return {
                "success": True,
                "message": "Connection successful.",
            }

        if response.status_code in (401, 403):
            return {
                "success": False,
                "message": (
                    "Authentication failed. Check the saved API key "
                    "and provider permissions."
                ),
            }

        if response.status_code == 404:
            return {
                "success": False,
                "message": (
                    "Provider endpoint was not found. "
                    "Check the configured base URL."
                ),
            }

        return {
            "success": False,
            "message": f"Provider returned HTTP {response.status_code}.",
        }

    except httpx.TimeoutException:
        return {
            "success": False,
            "message": "Connection timed out.",
        }

    except (httpx.HTTPError, ValueError):
        return {
            "success": False,
            "message": "Could not reach the provider endpoint.",
        }
