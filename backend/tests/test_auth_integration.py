"""Request-level tests for the session authentication and project authorization contract."""

import base64
import hashlib
import hmac
import json
import time
from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import get_authorized_project, get_current_user, verify_token
from app.database.session import get_db
from app.models.project import Project as AppProject
from app.models.project import User as AppUser
from app.services.auth_service import AuthService


TEST_SESSION_SECRET = "wp2-test-session-secret-with-at-least-32-characters"


@pytest.fixture
def session_secret(monkeypatch):
    monkeypatch.setattr(settings, "session_secret_key", TEST_SESSION_SECRET)
    return TEST_SESSION_SECRET


@pytest.fixture
def auth_client(db_session, session_secret):
    """Exercise the real FastAPI dependency through an HTTP request and cookie."""
    app = FastAPI()

    @app.get("/protected")
    def protected(current_user: AppUser = Depends(get_current_user)):
        return {"user_id": str(current_user.id)}

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client


def _signed_token(user_id: str, secret: str, expires_at: int, github_id: int | None = 12345) -> str:
    payload = {
        "user_id": user_id,
        "github_id": github_id,
        "exp": expires_at,
    }
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii").rstrip("=")
    signature = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload_b64}.{signature}"


def _issue_token(user_id: str, github_id: int = 12345) -> str:
    return AuthService(db=None).create_token(user_id=user_id, github_id=github_id).access_token


def _load_app_user(db_session, user_id):
    return db_session.query(AppUser).filter(AppUser.id == user_id).first()


def test_auth_dependencies_are_one_shared_callable():
    from app.api.auth import get_current_user as oauth_router_dependency
    from app.api.dependencies import get_current_user as shared_router_dependency
    from app.api.dependencies import get_db as api_get_db

    assert oauth_router_dependency is get_current_user
    assert shared_router_dependency is get_current_user
    assert api_get_db is get_db


def test_auth_service_issues_full_sha256_token_and_verifies_it(db_session, test_user, session_secret, monkeypatch):
    monkeypatch.setattr(settings, "db_password", "not-the-session-signing-key")
    token = AuthService(db_session).create_token(str(test_user.id), github_id=98765)

    payload_part, signature = token.access_token.split(".")
    assert len(signature) == 64
    assert verify_token(token.access_token) is not None
    assert verify_token(token.access_token).user_id == str(test_user.id)
    assert len(payload_part) > 0


def test_valid_cookie_authenticates_through_fastapi_request(auth_client, test_user):
    token = _issue_token(str(test_user.id))

    response = auth_client.get("/protected", cookies={"access_token": token})

    assert response.status_code == 200
    assert response.json() == {"user_id": str(test_user.id)}


def test_missing_cookie_returns_401(auth_client):
    response = auth_client.get("/protected")
    assert response.status_code == 401


def test_tampered_signature_returns_401(auth_client, test_user):
    token = _issue_token(str(test_user.id))
    payload, signature = token.rsplit(".", 1)
    replacement = "0" if signature[-1] != "0" else "1"
    tampered_token = f"{payload}.{signature[:-1]}{replacement}"

    response = auth_client.get("/protected", cookies={"access_token": tampered_token})
    assert response.status_code == 401


def test_expired_token_returns_401(auth_client, test_user, session_secret):
    expired_token = _signed_token(str(test_user.id), session_secret, expires_at=1)

    response = auth_client.get("/protected", cookies={"access_token": expired_token})
    assert response.status_code == 401


def test_malformed_token_returns_401(auth_client):
    response = auth_client.get("/protected", cookies={"access_token": "not.a.valid.token"})
    assert response.status_code == 401


def test_invalid_uuid_user_id_returns_401(auth_client):
    token = _issue_token("not-a-uuid")
    response = auth_client.get("/protected", cookies={"access_token": token})
    assert response.status_code == 401


def test_unknown_user_returns_401(auth_client):
    token = _issue_token(str(uuid4()))
    response = auth_client.get("/protected", cookies={"access_token": token})
    assert response.status_code == 401


def test_inactive_user_returns_401(auth_client, db_session, test_user):
    user = _load_app_user(db_session, test_user.id)
    assert user is not None
    user.is_active = False
    db_session.commit()

    token = _issue_token(str(test_user.id))
    response = auth_client.get("/protected", cookies={"access_token": token})

    assert response.status_code == 401


def test_valid_user_can_access_owned_project(db_session, test_user, test_project):
    user = _load_app_user(db_session, test_user.id)
    project = get_authorized_project(
        project_id=test_project.id,
        current_user=user,
        db=db_session,
    )
    assert project.id == test_project.id


def test_user_cannot_access_another_users_project(db_session, test_user, test_project):
    user = _load_app_user(db_session, test_user.id)
    other_user = AppUser(
        id=uuid4(),
        display_name="Another User",
        email="another-user@example.com",
        is_active=True,
    )
    db_session.add(other_user)
    project_record = db_session.query(AppProject).filter(AppProject.id == test_project.id).first()
    project_record.user_id = other_user.id
    db_session.commit()

    with pytest.raises(HTTPException) as exc_info:
        get_authorized_project(
            project_id=test_project.id,
            current_user=user,
            db=db_session,
        )

    assert exc_info.value.status_code == 403


def test_missing_project_returns_404(db_session, test_user):
    user = _load_app_user(db_session, test_user.id)

    with pytest.raises(HTTPException) as exc_info:
        get_authorized_project(
            project_id=uuid4(),
            current_user=user,
            db=db_session,
        )

    assert exc_info.value.status_code == 404


def test_verifier_rejects_missing_or_short_session_secret(monkeypatch):
    monkeypatch.setattr(settings, "session_secret_key", "too-short")
    assert verify_token("payload.signature") is None
