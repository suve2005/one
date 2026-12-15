"""Isolated PostgreSQL API integration-test fixtures.

These tests intentionally refuse to run against any database except the
reserved ai_engineering_workspace_api_test database.
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.database.session import engine, get_db
from app.models.project import GitHubConnection, Project, User
from app.services.auth_service import AuthService


TEST_DATABASE_NAME = "ai_engineering_workspace_api_test"
EXPECTED_ALEMBIC_REVISION = "0013_vash_execution_leases"
TEST_SESSION_SECRET = "wp8-postgres-integration-test-secret-minimum-32-chars"

TestSessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)

TRUNCATE_SQL = """
TRUNCATE TABLE
    public.agent_skill_dependencies,
    public.agents,
    public.clone_jobs,
    public.github_connections,
    public.project_agent_selections,
    public.project_configurations,
    public.project_integration_files,
    public.project_skill_selections,
    public.projects,
    public.skills,
    public.unresolved_dependencies,
    public.users,
    public.library_sync,
    vash.execution_leases,
    vash.execution_lease_domains
CASCADE
"""


@pytest.fixture(scope="session")
def pg_engine():
    """Validate target database, host, and migration head before any tests run."""
    if engine.url.database != TEST_DATABASE_NAME:
        pytest.exit(
            "Refusing to run PostgreSQL integration tests. DB_NAME must be "
            f"{TEST_DATABASE_NAME!r}, but the application engine targets "
            f"{engine.url.database!r}. Use backend/run_wp8_postgres_tests.ps1.",
            returncode=2,
        )

    if engine.url.host not in {"127.0.0.1", "localhost"}:
        pytest.exit(
            "Refusing to run PostgreSQL integration tests against a non-local host.",
            returncode=2,
        )

    try:
        with engine.connect() as connection:
            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
    except Exception as exc:  # pragma: no cover - startup diagnostic
        pytest.exit(
            "Could not validate the PostgreSQL test database. Create it and run "
            f"alembic upgrade head first. Details: {exc}",
            returncode=2,
        )

    if database_name != TEST_DATABASE_NAME:
        pytest.exit("Connected database name did not match the WP8 test database.", returncode=2)

    if revision != EXPECTED_ALEMBIC_REVISION:
        pytest.exit(
            f"PostgreSQL test database is at {revision!r}; expected "
            f"{EXPECTED_ALEMBIC_REVISION!r}. Run alembic upgrade head.",
            returncode=2,
        )

    yield engine


@pytest.fixture(autouse=True)
def isolate_test_data(pg_engine):
    """Start and end every test with empty application tables in the test DB."""
    with pg_engine.begin() as connection:
        connection.execute(text(TRUNCATE_SQL))

    yield

    with pg_engine.begin() as connection:
        connection.execute(text(TRUNCATE_SQL))


@pytest.fixture
def pg_session(pg_engine):
    session = TestSessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture
def api_client(pg_engine):
    """Run the real FastAPI application with request-scoped PostgreSQL sessions."""

    # Imported lazily so schema-only PostgreSQL tests still run when an
    # unrelated API route cannot be imported under the installed FastAPI
    # version.  API tests fail in the fixture, not during collection.
    from app.main import app

    def override_get_db():
        session = TestSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def session_secret(monkeypatch):
    monkeypatch.setattr(settings, "session_secret_key", TEST_SESSION_SECRET)
    return TEST_SESSION_SECRET


@pytest.fixture
def login_as(session_secret):
    """Return a helper that authenticates a TestClient as a persisted user."""

    def _login(client: TestClient, user: User) -> TestClient:
        token = AuthService(db=None).create_token(user_id=str(user.id)).access_token
        client.cookies.set("access_token", token)
        return client

    return _login


@pytest.fixture
def authenticated_client(api_client, test_user, login_as):
    return login_as(api_client, test_user)


@pytest.fixture
def user_factory(pg_session):
    def _create_user(
        display_name: str = "PostgreSQL Test User",
        email: str | None = None,
        connect_github: bool = True,
    ) -> User:
        user = User(
            display_name=display_name,
            email=email or f"{uuid4().hex}@example.test",
            is_active=True,
        )
        pg_session.add(user)
        pg_session.flush()

        if connect_github:
            connection = GitHubConnection(
                user_id=user.id,
                github_user_id=uuid4().int % 2_000_000_000,
                github_username=f"test-{uuid4().hex[:10]}",
                credential_ref=f"test-credential-{uuid4().hex}",
            )
            pg_session.add(connection)
            pg_session.flush()

        pg_session.commit()
        pg_session.refresh(user)
        return user

    return _create_user


@pytest.fixture
def test_user(user_factory):
    return user_factory()


@pytest.fixture
def project_factory(pg_session, tmp_path):
    def _create_project(user: User, local_path: Path | str | None = None) -> Project:
        repo_id = uuid4().int % 2_000_000_000
        project = Project(
            user_id=user.id,
            github_connection_id=user.github_connection.id if user.github_connection else None,
            github_repo_id=repo_id,
            repo_full_name=f"wp8-test/repository-{repo_id}",
            repo_url=f"https://github.com/wp8-test/repository-{repo_id}.git",
            default_branch="main",
            local_path=str(local_path or (tmp_path / f"project-{repo_id}")),
        )
        pg_session.add(project)
        pg_session.commit()
        pg_session.refresh(project)
        return project

    return _create_project


@pytest.fixture
def test_project(test_user, project_factory, tmp_path):
    return project_factory(test_user, tmp_path / "test-project")


@pytest.fixture
def other_user(user_factory):
    """Create a second user for testing cross-user access."""
    return user_factory(display_name="Other User", email="other@example.com")


@pytest.fixture
def other_user_headers(other_user, pg_session, session_secret):
    """Create authorization headers for a different user."""
    from app.services.auth_service import AuthService

    from app.core import config as app_config
    original_secret = app_config.settings.session_secret_key
    app_config.settings.session_secret_key = session_secret

    token = AuthService(pg_session).create_token(user_id=str(other_user.id)).access_token
    app_config.settings.session_secret_key = original_secret

    return {"Cookie": f"access_token={token}"}


@pytest.fixture
def auth_headers(test_user, pg_session, session_secret):
    """Create authorization headers with access token for test_user."""
    from app.services.auth_service import AuthService

    from app.core import config as app_config
    original_secret = app_config.settings.session_secret_key
    app_config.settings.session_secret_key = session_secret

    token = AuthService(pg_session).create_token(user_id=str(test_user.id)).access_token
    app_config.settings.session_secret_key = original_secret

    return {"Cookie": f"access_token={token}"}


@pytest.fixture
def client(api_client, auth_headers):
    """Create a TestClient with authentication headers."""
    return api_client
