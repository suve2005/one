"""PostgreSQL integration tests for Initial Request Understanding (O0.3).

Runs against the isolated ``ai_engineering_workspace_api_test`` PostgreSQL
database using the fixtures in ``backend/tests/postgres/conftest.py``.
All Gemini HTTP calls are mocked via ``httpx.Client`` and ``GEMINI_API_KEY``
is isolated via ``monkeypatch``; zero real API calls or keys are used.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi import status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.engine import EngineProfile, ProjectEngineConfig
from app.models.vash import ModelConfiguration, WorkRequest
from app.schemas.understanding import ContextType, UnderstandingOut
from app.services.understanding_service import INVALID_UNDERSTANDING_DETAIL


TEST_GEMINI_SECRET = "fake-pg-o03-gemini-secret-do-not-leak"


@pytest.fixture(autouse=True)
def _isolate_gemini_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent any test from inheriting GEMINI_API_KEY from the host or root .env."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def _valid_understanding_json(context_type: ContextType = "initial_idea") -> str:
    details: dict | None = None
    if context_type == "component_request":
        details = {
            "detail_type": "component_request",
            "target_component": "Electric propulsion motor subsystem",
            "applicable_project_requirements": ["800V DC bus compatibility"],
            "related_components_and_interfaces": ["Battery BMS CAN-FD interface"],
            "deferred_components": ["Cabin infotainment"],
            "conflicts_with_project_context": [],
        }

    return json.dumps(
        {
            "objective": "Understand the requested electric vehicle propulsion work.",
            "domain": "Automotive Electric Vehicle Engineering",
            "desired_outcome": "Validated structured understanding without mutations.",
            "main_capabilities": ["Propulsion motor specification"],
            "constraints": ["Must integrate with parent EV platform"],
            "ambiguities": ["Target peak torque curve not stated"],
            "missing_information": ["Cooling loop flow-rate budget"],
            "assumptions_to_validate": ["Single-motor rear-axle layout assumed"],
            "context_details": details,
        }
    )


def _make_httpx_mock(*, response_text: str) -> MagicMock:
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "candidates": [{"content": {"parts": [{"text": response_text}]}}],
        "usageMetadata": {
            "promptTokenCount": 110,
            "candidatesTokenCount": 80,
            "totalTokenCount": 190,
        },
    }
    mock_client = MagicMock()
    mock_client.post.return_value = mock_response
    mock_client.__enter__.return_value = mock_client
    mock_client.__exit__.return_value = None
    return mock_client


@pytest.fixture
def seeded_o03_fixture(
    api_client,
    auth_headers,
    test_user,
    test_project,
    pg_session,
    pg_engine,
):
    """Seed a real WorkRequest (via POST /api/request/), EngineProfile,
    ProjectEngineConfig, and Gemini ModelConfiguration, cleaning up
    vash.model_configurations in teardown so conftest.py requires zero edits.
    """
    submit_response = api_client.post(
        "/api/request/",
        headers=auth_headers,
        json={
            "title": "Electric car propulsion request",
            "original_request": "Build the engine first.",
            "input_mode": "outcome",
            "project_id": str(test_project.id),
        },
    )
    assert submit_response.status_code == status.HTTP_201_CREATED, (
        f"Expected 201 from POST /api/request/, got {submit_response.status_code}: "
        f"{submit_response.text}"
    )
    request_id = UUID(submit_response.json()["request_id"])

    with Session(pg_engine) as verify_session:
        persisted_wr = verify_session.get(WorkRequest, request_id)
        assert persisted_wr is not None
        profile_scope_id = persisted_wr.profile_scope_id

    engine_profile = EngineProfile(
        user_id=test_user.id,
        project_id=test_project.id,
        scope="project",
        name=f"O0.3 Gemini Profile {uuid4().hex[:8]}",
        provider_id="google-gemini",
        model_id="Gemini 2.5 Flash",
    )
    pg_session.add(engine_profile)
    pg_session.flush()

    project_engine_config = ProjectEngineConfig(
        project_id=test_project.id,
        mode="shared",
        shared_profile_id=engine_profile.id,
        version=1,
    )
    pg_session.add(project_engine_config)
    pg_session.flush()

    model_config = ModelConfiguration(
        profile_scope_id=profile_scope_id,
        execution_kind="hosted",
        provider_key="google-gemini",
        model_key="Gemini 2.5 Flash",
        runtime_family="gemini-api",
        configuration_fingerprint=f"o03-pg-gemini-{uuid4().hex}",
        source_engine_profile_id=engine_profile.id,
        configuration={},
        enabled=True,
    )
    pg_session.add(model_config)
    pg_session.commit()
    pg_session.refresh(model_config)

    try:
        yield SimpleNamespace(
            request_id=request_id,
            engine_profile_id=engine_profile.id,
            project_engine_config_id=project_engine_config.id,
            model_configuration_id=model_config.model_configuration_id,
        )
    finally:
        with pg_engine.begin() as conn:
            conn.execute(text("DELETE FROM vash.model_configurations"))


def _snapshot_work_request(pg_engine, request_id: UUID) -> tuple[str, str, str, object]:
    """Query a fresh DB session for immutable WorkRequest fields."""
    with Session(pg_engine) as fresh_session:
        wr = fresh_session.get(WorkRequest, request_id)
        assert wr is not None
        return (wr.original_request, wr.title, wr.status, wr.updated_at)


def _count_ledger_events(pg_engine) -> int:
    """Count rows in vash.ledger_events using a fresh connection."""
    with pg_engine.connect() as conn:
        return int(conn.execute(text("SELECT count(*) FROM vash.ledger_events")).scalar_one())


def test_understand_with_explicit_model_config_and_omitted_body_fallback(
    api_client,
    auth_headers,
    seeded_o03_fixture,
    pg_engine,
    monkeypatch,
):
    """POST /api/request/{id}/understand succeeds with explicit model_configuration_id AND omitted body."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_GEMINI_SECRET)
    request_id = seeded_o03_fixture.request_id
    model_config_id = seeded_o03_fixture.model_configuration_id

    before_snapshot = _snapshot_work_request(pg_engine, request_id)

    mock_client_1 = _make_httpx_mock(
        response_text=_valid_understanding_json("initial_idea")
    )
    mock_client_2 = _make_httpx_mock(
        response_text=_valid_understanding_json("initial_idea")
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        side_effect=[mock_client_1, mock_client_2],
    ):
        resp_explicit = api_client.post(
            f"/api/request/{request_id}/understand",
            headers=auth_headers,
            json={"model_configuration_id": str(model_config_id)},
        )
        resp_omitted = api_client.post(
            f"/api/request/{request_id}/understand",
            headers=auth_headers,
        )

    assert resp_explicit.status_code == status.HTTP_200_OK
    parsed_explicit = UnderstandingOut.model_validate(resp_explicit.json())
    assert parsed_explicit.request_id == request_id
    assert parsed_explicit.model_config_id == model_config_id
    assert parsed_explicit.context_type == "initial_idea"
    assert parsed_explicit.supplied_context_kinds == ["work_request"]
    assert parsed_explicit.understanding.context_details is None

    assert resp_omitted.status_code == status.HTTP_200_OK
    parsed_omitted = UnderstandingOut.model_validate(resp_omitted.json())
    assert parsed_omitted.request_id == request_id
    assert parsed_omitted.model_config_id == model_config_id
    assert parsed_omitted.context_type == "initial_idea"
    assert parsed_omitted.supplied_context_kinds == ["work_request"]
    assert parsed_omitted.invocation_id != parsed_explicit.invocation_id

    assert _snapshot_work_request(pg_engine, request_id) == before_snapshot
    assert _count_ledger_events(pg_engine) == 0


def test_repeated_calls_with_different_contexts_preserve_work_request_and_zero_ledger_events(
    api_client,
    auth_headers,
    seeded_o03_fixture,
    pg_engine,
    monkeypatch,
):
    """Repeated calls (initial_idea then component_request with spec) leave DB completely unchanged."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_GEMINI_SECRET)
    request_id = seeded_o03_fixture.request_id

    before_snapshot = _snapshot_work_request(pg_engine, request_id)
    assert _count_ledger_events(pg_engine) == 0

    mock_client_1 = _make_httpx_mock(
        response_text=_valid_understanding_json("initial_idea")
    )
    mock_client_2 = _make_httpx_mock(
        response_text=_valid_understanding_json("component_request")
    )

    with patch(
        "app.services.invocation_service.httpx.Client",
        side_effect=[mock_client_1, mock_client_2],
    ):
        resp_idea = api_client.post(
            f"/api/request/{request_id}/understand",
            headers=auth_headers,
            json={"context_type": "initial_idea"},
        )
        resp_component = api_client.post(
            f"/api/request/{request_id}/understand",
            headers=auth_headers,
            json={
                "context_type": "component_request",
                "project_specification": (
                    "Electric Car Specification: 800V DC battery pack, rear traction "
                    "motor, silicon-carbide inverter, CAN-FD BMS interface."
                ),
            },
        )

    assert resp_idea.status_code == status.HTTP_200_OK
    assert resp_component.status_code == status.HTTP_200_OK

    parsed_idea = UnderstandingOut.model_validate(resp_idea.json())
    parsed_component = UnderstandingOut.model_validate(resp_component.json())

    assert parsed_idea.invocation_id != parsed_component.invocation_id
    assert parsed_idea.context_type == "initial_idea"
    assert parsed_idea.understanding.context_details is None
    assert parsed_component.context_type == "component_request"
    assert parsed_component.supplied_context_kinds == [
        "work_request",
        "project_specification",
    ]
    assert parsed_component.understanding.context_details is not None
    assert (
        parsed_component.understanding.context_details.detail_type
        == "component_request"
    )

    # Fresh-session re-query proves vash.work_requests and vash.ledger_events are untouched
    assert _snapshot_work_request(pg_engine, request_id) == before_snapshot
    assert _count_ledger_events(pg_engine) == 0


def test_cross_user_access_returns_403_with_zero_http_calls(
    api_client,
    other_user_headers,
    seeded_o03_fixture,
    pg_engine,
    monkeypatch,
):
    """Cross-user request returns 403 Forbidden with zero Gemini HTTP calls."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_GEMINI_SECRET)
    request_id = seeded_o03_fixture.request_id
    before_snapshot = _snapshot_work_request(pg_engine, request_id)

    with patch("app.services.invocation_service.httpx.Client") as mock_client_cls:
        response = api_client.post(
            f"/api/request/{request_id}/understand",
            headers=other_user_headers,
            json={},
        )

    assert response.status_code == status.HTTP_403_FORBIDDEN
    mock_client_cls.assert_not_called()
    assert _snapshot_work_request(pg_engine, request_id) == before_snapshot
    assert _count_ledger_events(pg_engine) == 0


def test_malformed_gemini_json_returns_502_and_leaves_db_unchanged(
    api_client,
    auth_headers,
    seeded_o03_fixture,
    pg_engine,
    monkeypatch,
):
    """Malformed Gemini output returns 502 with generic detail and leaves PostgreSQL unchanged."""
    monkeypatch.setenv("GEMINI_API_KEY", TEST_GEMINI_SECRET)
    request_id = seeded_o03_fixture.request_id
    before_snapshot = _snapshot_work_request(pg_engine, request_id)

    mock_client = _make_httpx_mock(response_text="NOT-JSON-UNTRUSTED-SENTINEL-XYZ")

    with patch(
        "app.services.invocation_service.httpx.Client",
        return_value=mock_client,
    ):
        response = api_client.post(
            f"/api/request/{request_id}/understand",
            headers=auth_headers,
            json={},
        )

    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    assert response.json() == {"detail": INVALID_UNDERSTANDING_DETAIL}
    assert "NOT-JSON-UNTRUSTED-SENTINEL-XYZ" not in response.text
    assert TEST_GEMINI_SECRET not in response.text
    assert _snapshot_work_request(pg_engine, request_id) == before_snapshot
    assert _count_ledger_events(pg_engine) == 0
