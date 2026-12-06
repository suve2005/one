
import httpx
import pytest

from unittest.mock import AsyncMock, patch

from app.services.engine_connection import (
    test_provider_connection as check_provider_connection,
    validate_ollama_base_url,
)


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


# Ollama URL security tests


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:11434",
        "http://127.0.0.1:11434",
        "http://[::1]:11434",
    ],
)
def test_ollama_accepts_local_http(url):
    assert validate_ollama_base_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com:11434",
        "http://192.168.1.10:11434",
        "http://10.0.0.1:11434",
        "http://172.16.0.1:11434",
        "http://169.254.169.254",
    ],
)
def test_ollama_rejects_remote_or_private_http(url):
    assert validate_ollama_base_url(url) is False


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript://example.com",
        "http://",
        "https://",
        "http://user:password@localhost:11434",
        "https://example.com/path?token=secret",
        "https://example.com/path#fragment",
        "http://localhost:99999",
        "http://localhost:0",
        "http://localhost:11434\n.evil.com",
    ],
)
def test_ollama_rejects_malformed_or_unsafe_urls(url):
    assert validate_ollama_base_url(url) is False


@patch("app.services.engine_connection.socket.getaddrinfo")
def test_ollama_accepts_public_https(mock_getaddrinfo):
    mock_getaddrinfo.return_value = [
        (2, 1, 6, "", ("93.184.216.34", 443)),
    ]

    assert validate_ollama_base_url("https://example.com") is True


@pytest.mark.parametrize(
    "ip_address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.10",
        "169.254.169.254",
        "::1",
        "fc00::1",
        "fe80::1",
    ],
)
@patch("app.services.engine_connection.socket.getaddrinfo")
def test_ollama_rejects_private_https_destinations(
    mock_getaddrinfo,
    ip_address,
):
    mock_getaddrinfo.return_value = [
        (2, 1, 6, "", (ip_address, 443)),
    ]

    assert validate_ollama_base_url("https://example.com") is False


@patch("app.services.engine_connection.socket.getaddrinfo")
def test_ollama_rejects_mixed_public_and_private_dns(mock_getaddrinfo):
    mock_getaddrinfo.return_value = [
        (2, 1, 6, "", ("93.184.216.34", 443)),
        (2, 1, 6, "", ("192.168.1.10", 443)),
    ]

    assert validate_ollama_base_url("https://example.com") is False


@patch("app.services.engine_connection.socket.getaddrinfo")
def test_ollama_rejects_dns_resolution_failure(mock_getaddrinfo):
    mock_getaddrinfo.side_effect = OSError("DNS resolution failed")

    assert validate_ollama_base_url("https://example.com") is False


@patch("app.services.engine_connection.socket.getaddrinfo")
def test_ollama_rejects_empty_dns_response(mock_getaddrinfo):
    mock_getaddrinfo.return_value = []

    assert validate_ollama_base_url("https://example.com") is False
