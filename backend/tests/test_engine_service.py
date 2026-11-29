
"""Unit tests for AI engine configuration services.

These tests use mocked database sessions and do not require PostgreSQL.
"""

from unittest.mock import MagicMock, patch
from uuid import uuid4

import sqlalchemy

# Prevent SQLAlchemy from initializing the PostgreSQL driver during
# test collection. These tests never open a database connection.
with patch("sqlalchemy.create_engine"):
    from app.services import engine_service as service

from app.models.engine import EngineProfile
from app.schemas.engine import EngineConfigUpdate, ProfileCreate


def make_ids():
    return uuid4(), uuid4()


def test_owned_project_returns_project_for_owner():
    project_id, user_id = make_ids()
    project = MagicMock(id=project_id, user_id=user_id)
    db = MagicMock()
    db.scalar.return_value = project

    result = service.owned_project(db, project_id, user_id)

    assert result is project
    db.scalar.assert_called_once()


def test_owned_project_rejects_project_not_owned():
    project_id, user_id = make_ids()
    db = MagicMock()
    db.scalar.return_value = None

    try:
        service.owned_project(db, project_id, user_id)
        assert False, "Expected EngineServiceError"
    except service.EngineServiceError as exc:
        assert exc.status_code == 404


def test_create_project_profile_uses_project_scope():
    project_id, user_id = make_ids()
    db = MagicMock()
    db.scalar.return_value = MagicMock()

    payload = ProfileCreate(
        name="Project Engine",
        scope="project",
        provider_id="ollama",
        model_id="Llama 3.3",
    )

    with patch.object(service, "validate_profile_payload"):
        result = service.create_profile(
            db, project_id, user_id, payload
        )

    assert isinstance(result, EngineProfile)
    assert result.project_id == project_id
    assert result.user_id == user_id
    assert result.scope == "project"
    db.add.assert_called_once_with(result)
    db.commit.assert_called_once()


def test_create_user_profile_is_reusable_across_projects():
    project_id, user_id = make_ids()
    db = MagicMock()
    db.scalar.return_value = MagicMock()

    payload = ProfileCreate(
        name="Reusable Engine",
        scope="user",
        provider_id="ollama",
        model_id="Llama 3.3",
    )

    with patch.object(service, "validate_profile_payload"):
        result = service.create_profile(
            db, project_id, user_id, payload
        )

    assert result.project_id is None
    assert result.user_id == user_id
    assert result.scope == "user"
    db.add.assert_called_once_with(result)
    db.commit.assert_called_once()


def test_switching_to_individual_preserves_assignments():
    project_id, user_id = make_ids()
    shared_profile_id = uuid4()

    config = MagicMock()
    config.mode = "shared"
    config.shared_profile_id = shared_profile_id
    config.version = 3

    db = MagicMock()
    db.scalar.return_value = config

    payload = EngineConfigUpdate(mode="individual")

    with (
        patch.object(service, "owned_project"),
        patch.object(service, "get_profile"),
    ):
        result = service.update_config(
            db, project_id, user_id, payload
        )

    assert result.mode == "individual"
    assert result.shared_profile_id == shared_profile_id
    assert result.version == 4

    # Assignments must not be deleted when omitted.
    db.query.assert_not_called()
    db.commit.assert_called_once()


def test_individual_mode_updates_assignments_when_explicitly_supplied():
    project_id, user_id = make_ids()
    profile_id = uuid4()

    config = MagicMock()
    config.mode = "individual"
    config.shared_profile_id = None
    config.version = 1

    db = MagicMock()
    db.scalar.return_value = config

    payload = EngineConfigUpdate(
        mode="individual",
        assignments=[
            {
                "agent_id": "supervisor",
                "engine_profile_id": profile_id,
            }
        ],
    )

    with (
        patch.object(service, "owned_project"),
        patch.object(service, "get_profile"),
    ):
        service.update_config(db, project_id, user_id, payload)

    db.query.assert_called_once()
    db.query.return_value.filter.return_value.delete.assert_called_once()

    added_assignment = db.add.call_args.args[0]
    assert added_assignment.project_id == project_id
    assert added_assignment.agent_id == "supervisor"
    assert added_assignment.engine_profile_id == profile_id


def test_shared_mode_rejects_assignment_changes():
    project_id, user_id = make_ids()
    shared_profile_id = uuid4()

    config = MagicMock()
    config.mode = "individual"
    config.shared_profile_id = shared_profile_id
    config.version = 2

    db = MagicMock()
    db.scalar.return_value = config

    payload = EngineConfigUpdate(
        mode="shared",
        assignments=[],
    )

    with (
        patch.object(service, "owned_project"),
        patch.object(service, "get_profile"),
    ):
        try:
            service.update_config(
                db, project_id, user_id, payload
            )
            assert False, "Expected EngineServiceError"
        except service.EngineServiceError as exc:
            assert exc.status_code == 422

    db.commit.assert_not_called()


def test_profile_in_use_cannot_be_deleted():
    project_id, user_id = make_ids()
    profile_id = uuid4()

    db = MagicMock()
    db.scalar.return_value = uuid4()

    with patch.object(
        service, "get_profile", return_value=MagicMock()
    ):
        try:
            service.delete_profile(
                db, project_id, user_id, profile_id
            )
            assert False, "Expected EngineServiceError"
        except service.EngineServiceError as exc:
            assert exc.status_code == 409

    db.delete.assert_not_called()
    db.commit.assert_not_called()
