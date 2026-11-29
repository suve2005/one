import httpx
import pytest

from unittest.mock import AsyncMock, patch

from app.services.engine_connection import test_provider_connection as check_provider_connection


@pytest.mark.anyio
async def test_successful_openai_connection():
    response = httpx.Response(200)

    with patch("app.services.engine_connection.httpx.AsyncClient") as client:
        client.return_value.__aenter__ = AsyncMock(return_value=client.return_value)
        client.return_value.__aexit__ = AsyncMock(return_value=None)
        client.return_value.get = AsyncMock(return_value=response)

        result = await check_provider_connection("openai", "test-secret")

    assert result["success"] is True
    assert "successful" in result["message"].lower()


@pytest.mark.anyio
async def test_invalid_api_key():
    response = httpx.Response(401)

    with patch("app.services.engine_connection.httpx.AsyncClient") as client:
        client.return_value.__aenter__ = AsyncMock(return_value=client.return_value)
        client.return_value.__aexit__ = AsyncMock(return_value=None)
        client.return_value.get = AsyncMock(return_value=response)

        result = await check_provider_connection("openai", "invalid-secret")

    assert result["success"] is False
    assert "authentication failed" in result["message"].lower()


@pytest.mark.anyio
async def test_missing_api_key():
    result = await check_provider_connection("openai", None)

    assert result["success"] is False
    assert "required" in result["message"].lower()


@pytest.mark.anyio
async def test_unsupported_provider():
    result = await check_provider_connection("unknown-provider", None)

    assert result["success"] is False
    assert "unsupported" in result["message"].lower()


@pytest.mark.anyio
async def test_ollama_rejects_remote_http():
    result = await check_provider_connection(
        "ollama",
        None,
        "http://example.com:11434",
    )

    assert result["success"] is False
    assert "invalid ollama url" in result["message"].lower()


@pytest.mark.anyio
async def test_provider_timeout():
    with patch("app.services.engine_connection.httpx.AsyncClient") as client:
        client.return_value.__aenter__ = AsyncMock(return_value=client.return_value)
        client.return_value.__aexit__ = AsyncMock(return_value=None)
        client.return_value.get = AsyncMock(
            side_effect=httpx.TimeoutException("timeout")
        )

        result = await check_provider_connection("openai", "test-secret")

    assert result["success"] is False
    assert "timed out" in result["message"].lower()