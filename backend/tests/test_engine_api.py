
"""API route tests for AI engine configuration."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import sqlalchemy
import pytest
from fastapi.testclient import TestClient

# Prevent PostgreSQL driver initialization during application import.
with patch("sqlalchemy.create_engine"):
    from app.main import app

from app.api.auth import get_current_user
from app.database.session import get_db
from app.api import engine as engine_api


@pytest.fixture
def client():
    test_user = SimpleNamespace(id=uuid4())
    mock_db = MagicMock()
    mock_db.scalars.return_value = []

    app.dependency_overrides[get_current_user] = lambda: test_user
    app.dependency_overrides[get_db] = lambda: mock_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def test_provider_catalogue_is_public():
    with TestClient(app) as test_client:
        response = test_client.get("/api/engine/providers")

    assert response.status_code == 200
    data = response.json()

    assert "providers" in data
    assert len(data["providers"]) == 9


def test_provider_detail_returns_models():
    with TestClient(app) as test_client:
        response = test_client.get(
            "/api/engine/providers/openai/models"
        )

    assert response.status_code == 200
    data = response.json()

    assert data["provider_id"] == "openai"
    assert len(data["models"]) > 0


def test_unknown_provider_returns_404():
    with TestClient(app) as test_client:
        response = test_client.get(
            "/api/engine/providers/unknown-provider"
        )

    assert response.status_code == 404


def test_credentials_require_authentication():
    with TestClient(app) as test_client:
        response = test_client.get("/api/engine/credentials")

    assert response.status_code == 401


def test_authenticated_user_can_list_credentials(client):
    response = client.get("/api/engine/credentials")

    assert response.status_code == 200
    assert response.json() == []


def test_credential_response_does_not_expose_api_key(client):
    credential_id = uuid4()

    credential = SimpleNamespace(
        id=credential_id,
        provider_id="openai",
        label="Main OpenAI",
        secret_last_four="cret",
        created_at="2026-01-01T00:00:00Z",
        updated_at="2026-01-01T00:00:00Z",
    )

    with patch.object(
        engine_api,
        "create_credential",
        return_value=credential,
    ):
        response = client.post(
            "/api/engine/credentials",
            json={
                "provider_id": "openai",
                "label": "Main OpenAI",
                "api_key": "test-secret",
            },
        )

    assert response.status_code == 201
    data = response.json()

    assert data["id"] == str(credential_id)
    assert data["provider_id"] == "openai"
    assert data["secret_last_four"] == "cret"
    assert "api_key" not in data
    assert "credential_ref" not in data
    assert "test-secret" not in response.text


def test_project_engine_configuration_route(client):
    project_id = uuid4()
    expected_config = {
        "project_id": str(project_id),
        "mode": "shared",
        "shared_profile_id": None,
        "version": 0,
        "assignments": [],
    }

    with patch.object(
        engine_api,
        "read_config",
        return_value=expected_config,
    ):
        response = client.get(
            f"/api/projects/{project_id}/engine"
        )

    assert response.status_code == 200
    assert response.json() == expected_config


def test_project_engine_configuration_requires_authentication():
    project_id = uuid4()

    with TestClient(app) as test_client:
        response = test_client.get(
            f"/api/projects/{project_id}/engine"
        )

    assert response.status_code == 401
