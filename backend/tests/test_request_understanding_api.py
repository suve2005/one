"""API-level tests for the Initial Request Understanding endpoint (O0.3).

Uses FastAPI TestClient against an isolated test FastAPI app mounting
``understanding.router`` with ``prefix="/api"`` (matching ``backend/app/main.py``)
as well as direct verification tests against the real ``app.main:app`` instance
(confirming both ``POST /api/request/{request_id}/understand`` and
``POST /api/request/{request_id}/invoke`` are registered, auth is enforced, and
end-to-end understanding succeeds with real DI).

All Gemini HTTP calls are mocked and GEMINI_API_KEY is isolated per test via
monkeypatch; zero external network calls, zero Keychain lookups, and zero real
API keys are used.
"""

from __future__ import annotations

import ast
import json
import logging
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import understanding as understanding_api
from app.api.auth import get_current_user
from app.database.session import get_db
from app.models.engine import EngineProfile, ProjectEngineConfig, ProviderCredential
from app.models.project import Project
from app.models.vash import ModelConfiguration, WorkRequest
from app.repositories.vash import VashRepository
from app.schemas.understanding import ContextType, UnderstandingOut
from app.services.understanding_service import INVALID_UNDERSTANDING_DETAIL


TEST_SECRET = "fake-gemini-o03-api-secret-do-not-leak-54321"
UNTRUSTED_MODEL_SENTINEL = "SENTINEL-UNTRUSTED-RAW-MODEL-OUTPUT-998877"


@pytest.fixture(autouse=True)
def _isolate_gemini_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent any test from inheriting GEMINI_API_KEY from the host or root .env."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def _build_test_app() -> FastAPI:
    """Create a FastAPI app mounting understanding.router exactly like app.main."""
    app = FastAPI()
    app.include_router(
        understanding_api.router,
        prefix="/api",
        tags=["request-understanding"],
    )
    return app


def _make_work_request(
    *,
    request_id: UUID | None = None,
    project_id: UUID | None = None,
    user_id: UUID | None = None,
    title: str = "Electric car platform",
    original_request: str = "Build the engine first.",
    profile_scope_id: str = "scope-o03",
) -> SimpleNamespace:
    return SimpleNamespace(
        request_id=request_id or uuid4(),
        project_id=project_id or uuid4(),
        user_id=user_id or uuid4(),
        title=title,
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
    """Build a mock SQLAlchemy Session dispatching db.get and db.query by model."""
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


def _assert_zero_db_writes(mock_db: MagicMock) -> None:
    """Assert the mock DB session received zero mutating calls."""
    mock_db.add.assert_not_called()
    mock_db.add_all.assert_not_called()
    mock_db.flush.assert_not_called()
    mock_db.commit.assert_not_called()
    mock_db.delete.assert_not_called()


def _valid_understanding_json(context_type: ContextType = "initial_idea") -> str:
    details: dict | None = None
    if context_type == "discovery_conversation":
        details = {
            "detail_type": "discovery_conversation",
            "settled_decisions": ["Target web and desktop clients"],
            "open_questions": ["Should offline mode be in v1?"],
            "unresolved_contradictions": ["Single-region vs multi-region latency target"],
        }
    elif context_type == "project_brief":
        details = {
            "detail_type": "project_brief",
            "in_scope_items": ["Core API", "CLI client"],
            "out_of_scope_items": ["Native mobile app"],
            "key_deliverables": ["OpenAPI spec", "Backend service"],
        }
    elif context_type == "agreed_specification":
        details = {
            "detail_type": "agreed_specification",
            "confirmed_requirements": ["800V DC bus architecture", "CAN-FD telemetry"],
            "subsystems_or_components": ["Traction motor", "Battery pack", "Inverter"],
            "interface_or_integration_constraints": ["ISO 26262 ASIL-C safety interface"],
            "spec_gaps_or_conflicts": ["Thermal derating curve TBD"],
        }
    elif context_type == "component_request":
        details = {
            "detail_type": "component_request",
            "target_component": "Electric propulsion motor / drivetrain engine",
            "applicable_project_requirements": ["800V DC bus compatibility"],
            "related_components_and_interfaces": [
                "Battery Management System (BMS)",
                "Power inverter CAN-FD bus",
            ],
            "deferred_components": ["Chassis suspension", "Cabin infotainment"],
            "conflicts_with_project_context": [
                "Request refers to 'engine' while electric vehicle spec uses traction motor"
            ],
        }

    payload = {
        "objective": "Understand the requested electric vehicle propulsion work.",
        "domain": "Automotive Electric Vehicle Engineering",
        "desired_outcome": "Clear, structured understanding of scope, constraints, and gaps.",
        "main_capabilities": ["Propulsion motor subsystem specification"],
        "constraints": ["Must integrate with parent vehicle platform"],
        "ambiguities": ["Clarify peak continuous power rating"],
        "missing_information": ["Cooling loop thermal dissipation limit"],
        "assumptions_to_validate": ["Single-motor architecture assumed"],
        "context_details": details,
    }
    return json.dumps(payload)


def _make_httpx_mock(
    *,
    status_code: int = 200,
    response_text: str | None = None,
    json_payload: object | None = None,
    json_side_effect: Exception | None = None,
    post_side_effect: Exception | None = None,
) -> tuple[MagicMock, MagicMock]:
    """Build a mocked httpx.Client context manager and response."""
    mock_response = MagicMock()
    mock_response.status_code = status_code
    if json_side_effect is not None:
        mock_response.json.side_effect = json_side_effect
    elif json_payload is not None:
        mock_response.json.return_value = json_payload
    else:
        text_value = (
            response_text
            if response_text is not None
            else _valid_understanding_json("initial_idea")
        )
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": text_value}]}}],
            "usageMetadata": {
                "promptTokenCount": 140,
                "candidatesTokenCount": 95,
                "totalTokenCount": 235,
            },
        }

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
# 1. Route Registration Checks (AST + Real app.main:app OpenAPI)
# ---------------------------------------------------------------------------


def test_main_mounts_understanding_and_invocation_routers_with_api_prefix():
    """AST + OpenAPI check confirming both O0.3 understand and O0.2 invoke routes."""
    main_py = Path(__file__).resolve().parents[1] / "app" / "main.py"
    tree = ast.parse(main_py.read_text(encoding="utf-8"))

    matched_routers: dict[str, list[dict]] = {"understanding": [], "invocation": []}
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
            and first_arg.value.id in matched_routers
            and first_arg.attr == "router"
        ):
            kw_map = {
                kw.arg: kw.value.value
                for kw in node.keywords
                if isinstance(kw.value, ast.Constant)
            }
            matched_routers[first_arg.value.id].append(kw_map)

    assert len(matched_routers["understanding"]) == 1
    assert matched_routers["understanding"][0].get("prefix") == "/api"
    assert len(matched_routers["invocation"]) == 1
    assert matched_routers["invocation"][0].get("prefix") == "/api"
    assert understanding_api.router.prefix == "/request"

    with patch("sqlalchemy.create_engine"):
        from app.main import app as real_app

    paths = real_app.openapi()["paths"]
    assert "/api/request/{request_id}/understand" in paths
    assert "post" in paths["/api/request/{request_id}/understand"]
    assert "/api/request/{request_id}/invoke" in paths
    assert "post" in paths["/api/request/{request_id}/invoke"]
    assert "/api/api/{request_id}/understand" not in paths


# ---------------------------------------------------------------------------
# 2. Empty Body & {} Body Defaults + Fallback Resolution + Explicit Model Config
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("send_empty_json", [False, True])
def test_empty_body_and_empty_json_object_succeed_with_engine_profile_fallback(
    test_app, current_user, monkeypatch, caplog, send_empty_json
):
    """Both empty HTTP body and {} body default to initial_idea and engine-profile fallback."""
    monkeypatch.setenv("GEMINI_API_KEY", f"  {TEST_SECRET}  ")
    caplog.set_level(logging.DEBUG)

    request_id = uuid4()
    project_id = uuid4()
    profile_id = uuid4()
    model_config_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
        original_request="Build an internal release dashboard.",
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    project_engine_config = SimpleNamespace(
        project_id=project_id,
        shared_profile_id=profile_id,
    )
    engine_profile = SimpleNamespace(
        id=profile_id,
        user_id=current_user.id,
        project_id=project_id,
        scope="project",
        provider_id="google-gemini",
        model_id="Gemini 2.5 Flash",
    )
    model_config = _make_model_config(
        model_config_id=model_config_id,
        source_engine_profile_id=profile_id,
    )
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
        engine_profile=engine_profile,
        project_engine_config=project_engine_config,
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

    mock_client, _ = _make_httpx_mock(
        response_text=_valid_understanding_json("initial_idea")
    )

    with (
        patch("app.services.engine_credentials.get_provider_secret") as mock_secret,
        patch("keyring.get_password") as mock_keyring,
        patch(
            "app.services.invocation_service.httpx.Client",
            return_value=mock_client,
        ) as mock_client_cls,
    ):
        with TestClient(test_app) as client:
            if send_empty_json:
                response = client.post(
                    f"/api/request/{request_id}/understand",
                    json={},
                )
            else:
                response = client.post(f"/api/request/{request_id}/understand")

    assert response.status_code == 200
    parsed = UnderstandingOut.model_validate(response.json())
    assert parsed.request_id == request_id
    assert parsed.context_type == "initial_idea"
    assert parsed.supplied_context_kinds == ["work_request"]
    assert parsed.understanding.context_details is None
    assert parsed.model_config_id == model_config_id
    assert parsed.provider_id == "google-gemini"
    assert parsed.model_id == "Gemini 2.5 Flash"
    assert parsed.input_token_count == 140
    assert parsed.output_token_count == 95
    assert parsed.total_token_count == 235

    assert generator_events == ["entered", "closed"]
    _assert_zero_db_writes(mock_db)
    _assert_no_provider_credential_queries(mock_db)
    mock_secret.assert_not_called()
    mock_keyring.assert_not_called()

    # Verify Gemini HTTP transport security & payload parameters
    mock_client_cls.assert_called_once_with(timeout=30.0, follow_redirects=False)
    called_url = mock_client.post.call_args.args[0]
    called_headers = mock_client.post.call_args.kwargs["headers"]
    called_json = mock_client.post.call_args.kwargs["json"]
    assert (
        called_url
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    )
    assert "?key=" not in called_url
    assert TEST_SECRET not in called_url
    assert called_headers["x-goog-api-key"] == TEST_SECRET
    assert called_headers["Content-Type"] == "application/json"
    assert "systemInstruction" in called_json
    assert called_json["generationConfig"] == {
        "responseMimeType": "application/json",
        "temperature": 0.1,
    }
    assert TEST_SECRET not in response.text
    assert TEST_SECRET not in caplog.text


def test_explicit_model_configuration_id_resolves_via_vash_repository(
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
    model_config = _make_model_config(
        model_config_id=model_config_id,
        model_key="Gemini 2.5 Pro",
    )
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    mock_client, _ = _make_httpx_mock(
        response_text=_valid_understanding_json("initial_idea")
    )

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
                f"/api/request/{request_id}/understand",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 200
    parsed = UnderstandingOut.model_validate(response.json())
    assert parsed.model_config_id == model_config_id
    assert parsed.model_id == "Gemini 2.5 Pro"
    spy_get_model_config.assert_called_once()
    assert spy_get_model_config.call_args.args[1] == model_config_id
    mock_db.get.assert_any_call(ModelConfiguration, model_config_id)
    called_url = mock_client.post.call_args.args[0]
    assert called_url.endswith("/models/gemini-2.5-pro:generateContent")
    _assert_zero_db_writes(mock_db)
    _assert_no_provider_credential_queries(mock_db)


# ---------------------------------------------------------------------------
# 3. End-to-End Mocked Tests for ALL 5 Context Types (including EV component_request)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("context_type", "request_body", "expected_supplied_kinds"),
    [
        (
            "initial_idea",
            {"context_type": "initial_idea"},
            ["work_request"],
        ),
        (
            "discovery_conversation",
            {
                "context_type": "discovery_conversation",
                "conversation_history": [
                    {"role": "user", "content": "We want an EV telemetry portal."},
                    {"role": "assistant", "content": "What sampling rate is needed?"},
                ],
            },
            ["work_request", "conversation_history"],
        ),
        (
            "project_brief",
            {
                "context_type": "project_brief",
                "project_brief": "Build an electric sedan software platform for fleet ops.",
            },
            ["work_request", "project_brief"],
        ),
        (
            "agreed_specification",
            {
                "context_type": "agreed_specification",
                "project_specification": "800V battery pack, rear traction motor, CAN-FD bus.",
            },
            ["work_request", "project_specification"],
        ),
        (
            "component_request",
            {
                "context_type": "component_request",
                "project_specification": (
                    "Electric Car Specification: 800V battery pack, permanent-magnet "
                    "traction motor, silicon-carbide inverter, CAN-FD BMS interface."
                ),
            },
            ["work_request", "project_specification"],
        ),
        (
            "component_request",
            {
                "context_type": "component_request",
            },
            ["work_request"],
        ),
    ],
)
def test_all_five_context_types_end_to_end_including_ev_component_scenarios(
    test_app,
    current_user,
    monkeypatch,
    context_type: ContextType,
    request_body: dict,
    expected_supplied_kinds: list[str],
):
    """All 5 context_types succeed end-to-end, including EV component_request with & without spec."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
        title="Electric car project",
        original_request="Build the engine first.",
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
        response_text=_valid_understanding_json(context_type)
    )

    body = {"model_configuration_id": str(model_config_id), **request_body}

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/understand",
                json=body,
            )

    assert response.status_code == 200
    parsed = UnderstandingOut.model_validate(response.json())
    assert parsed.context_type == context_type
    assert parsed.supplied_context_kinds == expected_supplied_kinds

    if context_type == "initial_idea":
        assert parsed.understanding.context_details is None
    else:
        assert parsed.understanding.context_details is not None
        assert parsed.understanding.context_details.detail_type == context_type

    # Inspect outgoing Gemini payload
    sent_payload = mock_client.post.call_args.kwargs["json"]
    system_text = sent_payload["systemInstruction"]["parts"][0]["text"]
    user_text = sent_payload["contents"][0]["parts"][0]["text"]

    assert sent_payload["generationConfig"] == {
        "responseMimeType": "application/json",
        "temperature": 0.1,
    }
    assert f"ACTIVE CONTEXT TYPE: {context_type}" in system_text

    # Nonce matches between system instruction and user prompt blocks
    nonce_match = re.search(r"<context_data_([0-9a-f]{16}) ", user_text)
    assert nonce_match is not None
    nonce = nonce_match.group(1)
    assert f"<context_data_{nonce} ...>...</context_data_{nonce}>" in system_text

    if context_type == "component_request":
        has_parent = "project_specification" in request_body or "project_brief" in request_body
        if has_parent:
            assert "MISSING PARENT CONTEXT INSTRUCTION" not in system_text
            assert 'field="project_specification"' in user_text
        else:
            assert "MISSING PARENT CONTEXT INSTRUCTION" in system_text
            assert 'field="project_specification"' not in user_text

    _assert_zero_db_writes(mock_db)


# ---------------------------------------------------------------------------
# 4. Repeated Calls, Distinct Invocation IDs, & Immutability
# ---------------------------------------------------------------------------


def test_repeated_understanding_calls_return_distinct_invocation_ids_and_do_not_mutate(
    test_app, current_user, monkeypatch
):
    """Repeated calls yield distinct invocation_ids, leave original_request intact, and do zero DB writes."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)

    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()
    original_text = "Build the engine first."

    work_request = _make_work_request(
        request_id=request_id,
        project_id=project_id,
        user_id=current_user.id,
        original_request=original_text,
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

    mock_client_1, _ = _make_httpx_mock(
        response_text=_valid_understanding_json("initial_idea")
    )
    mock_client_2, _ = _make_httpx_mock(
        response_text=_valid_understanding_json("component_request")
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        side_effect=[mock_client_1, mock_client_2],
    ):
        with TestClient(test_app) as client:
            resp_1 = client.post(
                f"/api/request/{request_id}/understand",
                json={"model_configuration_id": str(model_config_id)},
            )
            resp_2 = client.post(
                f"/api/request/{request_id}/understand",
                json={
                    "model_configuration_id": str(model_config_id),
                    "context_type": "component_request",
                    "project_specification": "800V EV spec",
                },
            )

    assert resp_1.status_code == 200
    assert resp_2.status_code == 200
    parsed_1 = UnderstandingOut.model_validate(resp_1.json())
    parsed_2 = UnderstandingOut.model_validate(resp_2.json())

    assert parsed_1.invocation_id != parsed_2.invocation_id
    assert parsed_1.context_type == "initial_idea"
    assert parsed_2.context_type == "component_request"
    assert work_request.original_request == original_text
    _assert_zero_db_writes(mock_db)


# ---------------------------------------------------------------------------
# 5. Auth, Ownership, Lookup, Validation, Model/Provider & Upstream Errors
# ---------------------------------------------------------------------------


def test_missing_and_invalid_access_token_cookie_return_401(test_app):
    """Unauthenticated or tampered cookie returns 401 without calling httpx."""
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            resp_missing = client.post(f"/api/request/{uuid4()}/understand", json={})
            client.cookies.set("access_token", "tampered.invalid-jwt")
            resp_invalid = client.post(f"/api/request/{uuid4()}/understand", json={})

    assert resp_missing.status_code == 401
    assert resp_invalid.status_code == 401
    mock_client_cls.assert_not_called()


def test_project_ownership_denied_returns_403_without_credential_or_http(
    test_app, current_user
):
    """Non-owner receives 403 before touching GEMINI_API_KEY, Keychain, or HTTP."""
    request_id = uuid4()
    work_request = _make_work_request(request_id=request_id, user_id=uuid4())
    mock_db = _make_mock_db(work_request=work_request, project=None)

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with (
        patch("app.services.invocation_service.get_gemini_api_key") as mock_env_key,
        patch("app.services.engine_credentials.get_provider_secret") as mock_secret,
        patch("keyring.get_password") as mock_keyring,
        patch("app.services.invocation_service.httpx.Client") as mock_client_cls,
    ):
        with TestClient(test_app) as client:
            response = client.post(f"/api/request/{request_id}/understand", json={})

    assert response.status_code == 403
    mock_env_key.assert_not_called()
    mock_secret.assert_not_called()
    mock_keyring.assert_not_called()
    mock_client_cls.assert_not_called()


def test_missing_work_request_returns_404(test_app, current_user):
    mock_db = _make_mock_db(work_request=None)
    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(f"/api/request/{uuid4()}/understand", json={})

    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()
    mock_client_cls.assert_not_called()


@pytest.mark.parametrize(
    ("path_id", "payload"),
    [
        ("not-a-uuid", {}),
        (str(uuid4()), {"model_configuration_id": "not-a-uuid"}),
        (str(uuid4()), {"unknown_key": "forbidden"}),
        (str(uuid4()), {"context_type": "invalid_type"}),
        (str(uuid4()), {"context_type": "discovery_conversation"}),
        (str(uuid4()), {"context_type": "discovery_conversation", "conversation_history": []}),
        (str(uuid4()), {"context_type": "project_brief"}),
        (str(uuid4()), {"context_type": "agreed_specification"}),
        (str(uuid4()), {"additional_context": "has\x00null"}),
    ],
)
def test_invalid_inputs_return_422_without_calling_http(
    test_app, current_user, path_id: str, payload: dict
):
    mock_db = _make_mock_db()
    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{path_id}/understand",
                json=payload,
            )

    assert response.status_code == 422
    mock_client_cls.assert_not_called()


@pytest.mark.parametrize(
    ("model_kwargs", "expected_status"),
    [
        ({"enabled": False}, 422),
        ({"provider_key": "google-gemini", "model_key": "Gemini 99"}, 422),
        ({"provider_key": "openai", "model_key": "GPT-4.1"}, 400),
        ({"provider_key": "unknown-provider", "model_key": "Mystery"}, 404),
    ],
)
def test_model_and_provider_guard_errors(
    test_app, current_user, model_kwargs: dict, expected_status: int
):
    request_id = uuid4()
    project_id = uuid4()
    model_config_id = uuid4()

    work_request = _make_work_request(
        request_id=request_id, project_id=project_id, user_id=current_user.id
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(
        model_config_id=model_config_id, **model_kwargs
    )
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    test_app.dependency_overrides[get_current_user] = lambda: current_user
    test_app.dependency_overrides[get_db] = lambda: mock_db

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/understand",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == expected_status
    mock_client_cls.assert_not_called()


@pytest.mark.parametrize("env_value", [None, "", "   \t\n  "])
def test_missing_or_blank_gemini_api_key_returns_503(
    test_app, current_user, monkeypatch, env_value: str | None
):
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
        patch("app.services.engine_credentials.get_provider_secret") as mock_secret,
        patch("keyring.get_password") as mock_keyring,
        patch("app.services.invocation_service.httpx.Client") as mock_client_cls,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/understand",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 503
    assert "GEMINI_API_KEY" in response.json()["detail"]
    mock_client_cls.assert_not_called()
    mock_secret.assert_not_called()
    mock_keyring.assert_not_called()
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
def test_upstream_gemini_http_error_mapping_without_secret_leak(
    test_app, current_user, monkeypatch, caplog, upstream_status: int, expected_status: int
):
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)
    caplog.set_level(logging.DEBUG)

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
                f"/api/request/{request_id}/understand",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == expected_status
    assert TEST_SECRET not in response.text
    assert TEST_SECRET not in caplog.text


@pytest.mark.parametrize(
    "transport_exc",
    [
        httpx.TimeoutException(f"timeout for {TEST_SECRET}"),
        httpx.ConnectError(f"connect error with {TEST_SECRET}"),
    ],
)
def test_upstream_transport_errors_return_502_without_secret_leak(
    test_app, current_user, monkeypatch, caplog, transport_exc: Exception
):
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)
    caplog.set_level(logging.DEBUG)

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

    mock_client, _ = _make_httpx_mock(post_side_effect=transport_exc)

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/understand",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 502
    assert TEST_SECRET not in response.text
    assert TEST_SECRET not in caplog.text


# ---------------------------------------------------------------------------
# 6. Malformed Model Output Fail-Closed 502 & Raw Output Hygiene
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad_model_text",
    [
        f"Not valid JSON at all {UNTRUSTED_MODEL_SENTINEL}",
        f"Sure! Here is JSON {UNTRUSTED_MODEL_SENTINEL}:\n{_valid_understanding_json('initial_idea')}",
        json.dumps(
            {
                "objective": f"Missing fields {UNTRUSTED_MODEL_SENTINEL}",
                "domain": "Automotive",
            }
        ),
        json.dumps(
            {
                **json.loads(_valid_understanding_json("initial_idea")),
                "tasks": [f"Forbidden plan {UNTRUSTED_MODEL_SENTINEL}"],
            }
        ),
        json.dumps(
            {
                **json.loads(_valid_understanding_json("project_brief")),
                "objective": UNTRUSTED_MODEL_SENTINEL,
            }
        ),
    ],
)
def test_invalid_model_json_returns_generic_502_without_echoing_raw_output_or_secret(
    test_app, current_user, monkeypatch, caplog, bad_model_text: str
):
    """Malformed, prose-wrapped, missing-field, extra-key, or wrong-detail_type model output -> 502."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_SECRET)
    caplog.set_level(logging.DEBUG)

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

    mock_client, _ = _make_httpx_mock(response_text=bad_model_text)

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        with TestClient(test_app) as client:
            response = client.post(
                f"/api/request/{request_id}/understand",
                json={"model_configuration_id": str(model_config_id)},
            )

    assert response.status_code == 502
    assert response.json() == {"detail": INVALID_UNDERSTANDING_DETAIL}
    assert UNTRUSTED_MODEL_SENTINEL not in response.text
    assert UNTRUSTED_MODEL_SENTINEL not in caplog.text
    assert TEST_SECRET not in response.text
    assert TEST_SECRET not in caplog.text
    _assert_zero_db_writes(mock_db)


# ---------------------------------------------------------------------------
# 7. Real app.main:app Auth & End-to-End Verification
# ---------------------------------------------------------------------------


def test_real_app_enforces_auth_and_succeeds_end_to_end(
    current_user, monkeypatch, caplog
):
    """Real app.main:app enforces 401 unauthenticated and returns 200 when authenticated."""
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
        original_request="Build the engine first.",
    )
    project = SimpleNamespace(id=project_id, user_id=current_user.id)
    model_config = _make_model_config(model_config_id=model_config_id)
    mock_db = _make_mock_db(
        work_request=work_request,
        project=project,
        model_config=model_config,
    )

    # 1. Unauthenticated -> 401
    try:
        real_app.dependency_overrides[get_db] = lambda: mock_db
        with patch("app.services.invocation_service.httpx.Client") as mock_http:
            with TestClient(real_app) as client:
                unauth_resp = client.post(f"/api/request/{request_id}/understand")
    finally:
        real_app.dependency_overrides.clear()

    assert unauth_resp.status_code == 401
    mock_http.assert_not_called()

    # 2. Authenticated -> 200 with full DI chain
    mock_client, _ = _make_httpx_mock(
        response_text=_valid_understanding_json("component_request")
    )
    try:
        real_app.dependency_overrides[get_current_user] = lambda: current_user
        real_app.dependency_overrides[get_db] = lambda: mock_db
        with (
            patch("app.services.engine_credentials.get_provider_secret") as mock_secret,
            patch("keyring.get_password") as mock_keyring,
            patch(
                "app.services.invocation_service.httpx.Client",
                return_value=mock_client,
            ),
        ):
            with TestClient(real_app) as client:
                ok_resp = client.post(
                    f"/api/request/{request_id}/understand",
                    json={
                        "model_configuration_id": str(model_config_id),
                        "context_type": "component_request",
                        "project_specification": "800V EV specification.",
                    },
                )
    finally:
        real_app.dependency_overrides.clear()

    assert ok_resp.status_code == 200
    parsed = UnderstandingOut.model_validate(ok_resp.json())
    assert parsed.request_id == request_id
    assert parsed.context_type == "component_request"
    assert parsed.supplied_context_kinds == ["work_request", "project_specification"]
    assert parsed.understanding.context_details is not None
    assert parsed.understanding.context_details.detail_type == "component_request"
    assert TEST_SECRET not in ok_resp.text
    assert TEST_SECRET not in caplog.text
    _assert_zero_db_writes(mock_db)
    _assert_no_provider_credential_queries(mock_db)
    mock_secret.assert_not_called()
    mock_keyring.assert_not_called()
