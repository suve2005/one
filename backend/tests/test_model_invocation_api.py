"""API-level tests for the Model Invocation endpoint (O0.2).

Uses FastAPI TestClient against an isolated test FastAPI app mounting
``invocation.router`` with ``prefix="/api"`` (matching ``backend/app/main.py``)
as well as direct verification tests against the real ``app.main:app`` instance
(confirming route registration, auth enforcement, and successful invocation).

All Gemini HTTP calls are mocked and GEMINI_API_KEY is isolated per test via
monkeypatch; zero external network calls, zero Keychain lookups, and zero real
API keys are used.
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import invocation as invocation_api
from app.api.auth import get_current_user
from app.database.session import get_db
from app.models.engine import EngineProfile, ProjectEngineConfig, ProviderCredential
from app.models.project import Project
from app.models.vash import ModelConfiguration, WorkRequest
from app.repositories.vash import VashRepository
from app.schemas.invocation import InvocationOut


TEST_SECRET = "fake-gemini-secret-do-not-leak-98765"


@pytest.fixture(autouse=True)
def _isolate_gemini_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent any test from inheriting GEMINI_API_KEY from the host or root .env."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def _build_test_app() -> FastAPI:
    """Create a FastAPI app mounting invocation.router exactly like app.main."""
    app = FastAPI()
    app.include_router(
        invocation_api.router,
        prefix="/api",
        tags=["model-invocation"],
    )
    return app


def _make_work_request(
    *,
    request_id: UUID | None = None,
    project_id: UUID | None = None,
    user_id: UUID | None = None,
    original_request: str = "Build a FastAPI service for RelayForge.",
    profile_scope_id: str = "scope-1",
) -> SimpleNamespace:
    return SimpleNamespace(
        request_id=request_id or uuid4(),
        project_id=project_id or uuid4(),
        user_id=user_id or uuid4(),
        title="Sample work request",
        original_request=original_request,
        profile_scope_id=profile_scope_id,
        status="created",
    )


def _make_model_config(
    *,
    model_config_id: UUID | None = None,
    provider_key: str = "google-gemini",
    model_key: str = "Gemini 2.5 Flash",
    model_version: str | None = None,
    enabled: bool = True,
    source_engine_profile_id: UUID | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        model_configuration_id=model_config_id or uuid4(),
        provider_key=provider_key,
        model_key=model_key,
        model_version=model_version,
        enabled=enabled,
        source_engine_profile_id=source_engine_profile_id,
    )


def _make_mock_db(
    *,
    work_request: object | None = None,
    project: object | None = None,
    model_config: object | None = None,
    engine_profile: object | None = None,
    project_engine_config: object | None = None,
) -> MagicMock:
    """Build a mock SQLAlchemy Session that dispatches db.get and db.query by model.

    Intentionally has zero ProviderCredential wiring because Gemini invocation
    reads credentials exclusively from GEMINI_API_KEY.
    """
    db = MagicMock()

    def _get_side_effect(model_cls, pk):
        if model_cls is WorkRequest:
            if work_request is not None and work_request.request_id == pk:
                return work_request
            return None
        if model_cls is ModelConfiguration:
            if model_config is not None and model_config.model_configuration_id == pk:
                return model_config
            return None
        return None

    db.get.side_effect = _get_side_effect

    def _query_side_effect(model_cls):
        query_mock = MagicMock()
        filter_mock = MagicMock()
        query_mock.filter.return_value = filter_mock

        if model_cls is Project:
            filter_mock.first.return_value = project
        elif model_cls is EngineProfile:
            filter_mock.first.return_value = engine_profile
        elif model_cls is ProjectEngineConfig:
            filter_mock.first.return_value = project_engine_config
        elif model_cls is ModelConfiguration:
            filter_mock.first.return_value = model_config
        else:
            filter_mock.first.return_value = None

        return query_mock

    db.query.side_effect = _query_side_effect
    return db


def _assert_no_provider_credential_queries(mock_db: MagicMock) -> None:
    """Assert db.query was never called with ProviderCredential."""
    assert all(
        call.args[0] is not ProviderCredential for call in mock_db.query.call_args_list
    )


def _make_httpx_mock(
    *,
    status_code: int = 200,
    json_payload: object | None = None,
    json_side_effect: Exception | None = None,
    post_side_effect: Exception | None = None,
) -> tuple[MagicMock, MagicMock]:
    """Build a mocked httpx.Client context manager and response."""
    mock_response = MagicMock()
    mock_response.status_code = status_code
    if json_side_effect is not None:
        mock_response.json.side_effect = json_side_effect
    else:
        mock_response.json.return_value = (
            json_payload
            if json_payload is not None
            else {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "Mocked Gemini response text."}]
                        }
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 14,
                    "candidatesTokenCount": 26,
                    "totalTokenCount": 40,
                },
            }
        )

    mock_client = MagicMock()
    if post_side_effect is not None:
        mock_client.post.side_effect = post_side_effect
    else:
        mock_client.post.return_value = mock_response
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = None
    return mock_client, mock_response


@pytest.fixture
def test_app() -> FastAPI:
    app = _build_test_app()
    try:
        yield app
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def current_user() -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), is_active=True)


# ---------------------------------------------------------------------------
# 1. Endpoint Path & Main Router Mount Verification
# ---------------------------------------------------------------------------


def test_main_mounts_invocation_router_with_api_prefix():
    """Static check: backend/app/main.py mounts invocation.router with prefix='/api'."""
    main_py = Path(__file__).resolve().parents[1] / "app" / "main.py"
    tree = ast.parse(main_py.read_text(encoding="utf-8"))

    matched_calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "app"
            and func.attr == "include_router"
        ):
            continue
        if not node.args:
            continue
        first_arg = node.args[0]
        if (
            isinstance(first_arg, ast.Attribute)
            and isinstance(first_arg.value, ast.Name)
            and first_arg.value.id == "invocation"
            and first_arg.attr == "router"
        ):
            prefix_kw = {
                kw.arg: kw.value.value
                for kw in node.keywords
                if isinstance(kw.value, ast.Constant)
            }
            matched_calls.append(prefix_kw)

    assert len(matched_calls) == 1, (
        "Expected app.include_router(invocation.router, ...) once in backend/app/main.py"
    )
    assert matched_calls[0].get("prefix") == "/api"
    assert invocation_api.router.prefix == "/request"


def test_legacy_double_api_path_returns_404(test_app, current_user):
    """Legacy POST /api/api/{request_id}/invoke must return 404."""
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with TestClient(test_app) as client:
        response = client.post(
            f"/api/api/{uuid4()}/invoke",
            json={"model_configuration_id": str(uuid4())},
        )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# 2. Real FastAPI DI & Successful Invocation Verification
# ---------------------------------------------------------------------------


def test_successful_invocation_via_endpoint_with_real_di(
    test_app, current_user, monkeypatch, caplog
):
    """POST /api/request/{request_id}/invoke succeeds via GEMINI_API_KEY with real DI and zero Keychain/DB credentials."""
    monkeypatch.setenv("GEMINI_API_KEY", f"  {TEST_SECRET}  ")
    caplog.set_level(logging.DEBUG)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
        original_request="Design a clean REST API.",
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(
        model_config_id=model_config_id,
        provider_key="google-gemini",
        model_key="Gemini 2.5 Flash",
    )
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    # Override ONLY get_current_user and get_db (never get_model_invocation_service)
    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock()

    with (
        patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
        patch("keyring.get_password") as mock_keyring_get,
        patch(
            "app.services.invocation_service.httpx.Client",
            return_value=mock_client,
        ) as mock_client_cls,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    body = response.json()
    parsed = InvocationOut.model_validate(body)

    assert parsed.model_config_id == model_config_id
    assert parsed.provider_id == "google-gemini"
    assert parsed.model_id == "Gemini 2.5 Flash"
    assert parsed.work_request_id == request_id
    assert parsed.status == "succeeded"
    assert parsed.response_text == "Mocked Gemini response text."
    assert parsed.input_token_count == 14
    assert parsed.output_token_count == 26
    assert parsed.total_token_count == 40
    assert parsed.execution_duration_ms is not None and parsed.execution_duration_ms >= 0
    assert parsed.error_code is None
    assert parsed.error_message is None

    # Verify zero ProviderCredential DB queries and zero Keychain calls
    _assert_no_provider_credential_queries(mock_db)
    mock_get_secret.assert_not_called()
    mock_keyring_get.assert_not_called()

    # Verify httpx.Client security & timeout parameters
    mock_client_cls.assert_called_once_with(timeout=30.0, follow_redirects=False)

    # Verify exact URL (no ?key= query param) and trimmed x-goog-api-key header
    mock_client.post.assert_called_once()
    call_args, call_kwargs = mock_client.post.call_args
    called_url = call_args[0]
    assert (
        called_url
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    assert "?key=" not in called_url
    assert TEST_SECRET not in called_url
    assert call_kwargs["headers"]["x-goog-api-key"] == TEST_SECRET
    assert call_kwargs["headers"]["Content-Type"] == "application/json"
    assert call_kwargs["json"] == {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": "Design a clean REST API."}],
            }
        ]
    }

    # Verify API secret never leaks in HTTP response body or captured logs
    assert TEST_SECRET not in response.text
    assert TEST_SECRET not in caplog.text


def test_invocation_ignores_engine_profile_credential_and_uses_env_key(
    test_app, current_user, monkeypatch
):
    """Even when model_config.source_engine_profile_id links to an EngineProfile, uses GEMINI_API_KEY only."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    profile_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    profile = SimpleNamespace(
        id=profile_id,
        user_id=current_user.id,
        credential_id=uuid4(),
    )
    model_config = _make_model_config(
        model_config_id=model_config_id,
        source_engine_profile_id=profile_id,
    )
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
        engine_profile=profile,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock()

    with (
        patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
        patch("keyring.get_password") as mock_keyring_get,
        patch(
            "app.services.invocation_service.httpx.Client",
            return_value=mock_client,
        ),
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    _assert_no_provider_credential_queries(mock_db)
    mock_get_secret.assert_not_called()
    mock_keyring_get.assert_not_called()
    assert mock_client.post.call_args.kwargs["headers"]["x-goog-api-key"] == TEST_SECRET
    assert TEST_SECRET not in response.text


def test_real_di_works_with_generator_get_db(test_app, current_user, monkeypatch):
    """get_model_invocation_service(db=Depends(get_db)) works with a real generator get_db."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    generator_events: list[str] = []

    def gen_db():
        generator_events.append("entered")
        try:
            yield mock_db
        finally:
            generator_events.append("closed")

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = gen_db

    mock_client, _ = _make_httpx_mock()

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    assert generator_events == ["entered", "closed"]
    _assert_no_provider_credential_queries(mock_db)


def test_explicit_model_configuration_id_resolved_via_vash_repository(
    test_app, current_user, monkeypatch
):
    """Explicit model_configuration_id resolves via VashRepository.get_model_configuration."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock()

    with (
        patch.object(
            VashRepository,
            "get_model_configuration",
            wraps=VashRepository.get_model_configuration,
            autospec=True,
        ) as spy_get_model_config,
        patch(
            "app.services.invocation_service.httpx.Client",
            return_value=mock_client,
        ),
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    assert response.json()["model_config_id"] == str(model_config_id)
    spy_get_model_config.assert_called_once()
    assert spy_get_model_config.call_args.args[1] == model_config_id
    mock_db.get.assert_any_call(ModelConfiguration, model_config_id)
    _assert_no_provider_credential_queries(mock_db)


# ---------------------------------------------------------------------------
# 3. Authentication & Project Ownership Enforcement
# ---------------------------------------------------------------------------


def test_missing_access_token_cookie_returns_401(test_app):
    """Unauthenticated request (no access_token cookie) returns 401 without calling httpx."""
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{uuid4()}/invoke",
                json={"model_configuration_id": str(uuid4())},
            )

    assert response.status_code == 401
    mock_client_cls.assert_not_called()


def test_invalid_access_token_cookie_returns_401(test_app):
    """Invalid access_token cookie returns 401 without calling httpx."""
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            client.cookies.set("access_token", "tampered.invalid-token")
            response = client.post(
                f"/api/request/{uuid4()}/invoke",
                json={"model_configuration_id": str(uuid4())},
            )

    assert response.status_code == 401
    mock_client_cls.assert_not_called()


def test_work_request_not_found_returns_404(test_app, current_user):
    """Returns 404 when get_work_request returns None."""
    mock_db = _make_mock_db(work_request=None)
    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{uuid4()}/invoke",
                json={"model_configuration_id": str(uuid4())},
            )

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()
    mock_client_cls.assert_not_called()


def test_project_ownership_denied_returns_403_without_credential_or_http(
    test_app, current_user
):
    """User not owning work_request.project_id gets 403 with no credential or HTTP calls."""
    request_id = uuid4()
    work_request = _make_work_request(request_id=request_id, user_id=uuid4())
    mock_db = _make_mock_db(work_request=work_request, project=None)

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with (
        patch("app.services.invocation_service.get_gemini_api_key") as mock_env_key,
        patch("app.services.engine_credentials.get_provider_secret") as mock_secret,
        patch("keyring.get_password") as mock_keyring_get,
        patch("app.services.invocation_service.httpx.Client") as mock_client_cls,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(uuid4())},
            )

    assert response.status_code == 403
    mock_env_key.assert_not_called()
    mock_secret.assert_not_called()
    mock_keyring_get.assert_not_called()
    mock_client_cls.assert_not_called()


# ---------------------------------------------------------------------------
# 4. Missing or Invalid Model Configuration & Scope Guards
# ---------------------------------------------------------------------------


def test_missing_model_configuration_returns_404(test_app, current_user):
    """Missing explicit model configuration returns 404 and never calls httpx."""
    request_id = uuid4()
    project_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    mock_db = _make_mock_db(
        work_request=work_request, project=project, model_config=None
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(uuid4())},
            )

    assert response.status_code == 404
    mock_client_cls.assert_not_called()


def test_invalid_uuid_payload_returns_422(test_app, current_user):
    """Invalid UUID in request payload returns 422 and never calls httpx."""
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{uuid4()}/invoke",
                json={"model_configuration_id": "not-a-valid-uuid"},
            )

    assert response.status_code == 422
    mock_client_cls.assert_not_called()


def test_disabled_model_configuration_returns_422(test_app, current_user):
    """Disabled ModelConfiguration (enabled=False) returns 422 without calling httpx."""
    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id, enabled=False)
    mock_db = _make_mock_db(
        work_request=work_request, project=project, model_config=model_config
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 422
    assert "disabled" in response.json()["detail"].lower()
    mock_client_cls.assert_not_called()


def test_unknown_provider_returns_404(test_app, current_user):
    """Unknown provider not in catalog returns 404 without calling httpx."""
    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(
        model_config_id=model_config_id,
        provider_key="unknown-provider",
        model_key="Unknown Model",
    )
    mock_db = _make_mock_db(
        work_request=work_request, project=project, model_config=model_config
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 404
    mock_client_cls.assert_not_called()


def test_non_gemini_catalog_provider_returns_400(test_app, current_user):
    """Non-Gemini catalog provider (openai) returns 400 without calling httpx."""
    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(
        model_config_id=model_config_id,
        provider_key="openai",
        model_key="GPT-4.1",
    )
    mock_db = _make_mock_db(
        work_request=work_request, project=project, model_config=model_config
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 400
    assert "openai" in response.json()["detail"].lower()
    mock_client_cls.assert_not_called()


def test_unmapped_gemini_model_key_returns_422(test_app, current_user):
    """Unmapped Gemini model key ('Gemini 99') returns 422 without calling httpx."""
    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(
        model_config_id=model_config_id,
        provider_key="google-gemini",
        model_key="Gemini 99",
    )
    mock_db = _make_mock_db(
        work_request=work_request, project=project, model_config=model_config
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 422
    assert "Gemini 99" in response.json()["detail"]
    mock_client_cls.assert_not_called()


# ---------------------------------------------------------------------------
# 5. GEMINI_API_KEY Missing/Blank & Provider Error Mapping
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("env_value", [None, "", "   \t\n  "])
def test_missing_or_blank_gemini_api_key_returns_503(
    test_app, current_user, monkeypatch, env_value
):
    """Missing or blank GEMINI_API_KEY returns 503 with zero HTTP or Keychain calls."""
    if env_value is None:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("GEMINI_API_KEY", env_value)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with (
        patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
        patch("keyring.get_password") as mock_keyring_get,
        patch("app.services.invocation_service.httpx.Client") as mock_client_cls,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
    mock_client_cls.assert_not_called()
    mock_get_secret.assert_not_called()
    mock_keyring_get.assert_not_called()
    _assert_no_provider_credential_queries(mock_db)


@pytest.mark.parametrize(
    ("upstream_status", "expected_status"),
    [
        (401, 401),
        (403, 403),
        (429, 429),
        (500, 502),
        (502, 502),
        (503, 503),
    ],
)
def test_provider_http_status_error_mapping(
    test_app, current_user, monkeypatch, upstream_status, expected_status
):
    """Gemini upstream HTTP errors map to expected FastAPI status codes."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock(status_code=upstream_status)

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == expected_status
    assert TEST_SECRET not in response.text


def test_provider_invalid_json_returns_502(test_app, current_user, monkeypatch):
    """Invalid JSON from Gemini 200 response returns 502."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock(
        status_code=200, json_side_effect=ValueError("malformed json")
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 502
    assert TEST_SECRET not in response.text


def test_provider_timeout_exception_returns_502(test_app, current_user, monkeypatch):
    """httpx.TimeoutException returns 502 without leaking secret."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock(
        post_side_effect=httpx.TimeoutException(f"timed out for {TEST_SECRET}")
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 502
    assert TEST_SECRET not in response.text


def test_provider_connect_error_returns_502_without_leaking_secret(
    test_app, current_user, monkeypatch
):
    """httpx.ConnectError returns 502 and sanitizes any secret in exception details."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock(
        post_side_effect=httpx.ConnectError(
            f"connection reset while sending x-goog-api-key={TEST_SECRET}"
        )
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 502
    assert TEST_SECRET not in response.text


# ---------------------------------------------------------------------------
# 6. Response Schema & Token Count Edge Cases
# ---------------------------------------------------------------------------


def test_usage_metadata_absent_sets_none_token_counts(
    test_app, current_user, monkeypatch
):
    """When usageMetadata is missing from Gemini response, token counts are None."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock(
        json_payload={
            "candidates": [
                {"content": {"parts": [{"text": "No usage metadata here."}]}}
            ]
        }
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    parsed = InvocationOut.model_validate(response.json())
    assert parsed.status == "succeeded"
    assert parsed.response_text == "No usage metadata here."
    assert parsed.input_token_count is None
    assert parsed.output_token_count is None
    assert parsed.total_token_count is None


def test_usage_metadata_zero_tokens_preserved_not_none(
    test_app, current_user, monkeypatch
):
    """Zero token counts (0) must be preserved as 0 rather than coerced to None."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock(
        json_payload={
            "candidates": [{"content": {"parts": [{"text": "Empty usage."}]}}],
            "usageMetadata": {
                "promptTokenCount": 0,
                "candidatesTokenCount": 0,
                "totalTokenCount": 0,
            },
        }
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    parsed = InvocationOut.model_validate(response.json())
    assert parsed.input_token_count == 0
    assert parsed.output_token_count == 0
    assert parsed.total_token_count == 0


# ---------------------------------------------------------------------------
# 7. Parametrized Gemini Display-Name Mapping Across All 4 Models
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("display_name", "expected_api_id"),
    [
        ("Gemini 2.5 Pro", "gemini-2.5-pro"),
        ("Gemini 2.5 Flash", "gemini-2.5-flash"),
        ("Gemini 2.5 Flash-Lite", "gemini-2.5-flash-lite"),
        ("Gemini 2.0 Flash", "gemini-2.0-flash"),
    ],
)
def test_all_four_gemini_display_names_map_to_canonical_endpoint(
    test_app, current_user, monkeypatch, display_name, expected_api_id
):
    """All 4 catalog Gemini display names map to their canonical generateContent URL."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(
        model_config_id=model_config_id,
        provider_key="google-gemini",
        model_key=display_name,
    )
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock()

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/invoke",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    parsed = InvocationOut.model_validate(response.json())
    assert parsed.model_id == display_name
    assert parsed.provider_id == "google-gemini"

    called_url = mock_client.post.call_args.args[0]
    assert (
        called_url
        == f"https://generativelanguage.googleapis.com/v1beta/models/{expected_api_id}:generateContent"
    )
    assert "?key=" not in called_url


# ---------------------------------------------------------------------------
# 8. Real app.main:app Route Registration, Auth & Invocation Verification
# ---------------------------------------------------------------------------


def test_real_app_registers_invoke_route_and_enforces_auth():
    """Real app.main:app exposes POST /api/request/{request_id}/invoke and enforces 401."""
    with patch("sqlalchemy.create_engine"):
        from app.main import app as real_app

    paths = real_app.openapi()["paths"]
    assert "/api/request/{request_id}/invoke" in paths
    assert "post" in paths["/api/request/{request_id}/invoke"]
    assert "/api/api/{request_id}/invoke" not in paths

    mock_db = _make_mock_db()
    try:
        real_app.dependency_overrides[get_db] = lambda: mock_db
        with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
            with TestClient(real_app) as client:
                unauth_response = client.post(
                    f"/api/request/{uuid4()}/invoke",
                    json={"model_configuration_id": str(uuid4())},
                )
                legacy_response = client.post(
                    f"/api/api/{uuid4()}/invoke",
                    json={"model_configuration_id": str(uuid4())},
                )
    finally:
        real_app.dependency_overrides.clear()

    assert unauth_response.status_code == 401
    assert legacy_response.status_code == 404
    mock_client_cls.assert_not_called()


def test_real_app_invoke_endpoint_succeeds_with_mocked_provider(
    current_user, monkeypatch, caplog
):
    """POST /api/request/{request_id}/invoke on real app.main:app returns 200 via GEMINI_API_KEY."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)
    caplog.set_level(logging.DEBUG)

    with patch("sqlalchemy.create_engine"):
        from app.main import app as real_app

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
        original_request="Verify real app.main:app invocation routing.",
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(
        model_config_id=model_config_id,
        provider_key="google-gemini",
        model_key="Gemini 2.5 Flash",
    )
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )
    mock_client, _ = _make_httpx_mock()

    try:
        real_app.dependency_overrides[get_current_user] = lambda: current_user
        real_app.dependency_overrides[get_db] = lambda: mock_db

        with (
            patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
            patch("keyring.get_password") as mock_keyring_get,
            patch(
                "app.services.invocation_service.httpx.Client",
                return_value=mock_client,
            ),
        ):
            with TestClient(real_app) as client:
                response = client.post(
                    f"/api/request/{request_id}/invoke",
                    json={"model_configuration_id": str(model_config_id)},
                )
    finally:
        real_app.dependency_overrides.clear()

    assert response.status_code == 200
    parsed = InvocationOut.model_validate(response.json())
    assert parsed.work_request_id == request_id
    assert parsed.model_config_id == model_config_id
    assert parsed.provider_id == "google-gemini"
    assert parsed.model_id == "Gemini 2.5 Flash"
    assert parsed.status == "succeeded"
    assert parsed.response_text == "Mocked Gemini response text."
    assert parsed.input_token_count == 14
    assert parsed.output_token_count == 26
    assert parsed.total_token_count == 40
    assert TEST_SECRET not in response.text
    assert TEST_SECRET not in caplog.text
    _assert_no_provider_credential_queries(mock_db)
    mock_get_secret.assert_not_called()
    mock_keyring_get.assert_not_called()
