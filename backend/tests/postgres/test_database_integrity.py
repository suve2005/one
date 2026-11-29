"""Direct PostgreSQL constraint, cascade, partial-index and rollback tests."""

from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from app.models.project import CloneJob, GitHubConnection, Project, User
from app.models.selections import ProjectAgentSelection


def test_github_connection_one_to_one_constraint_is_enforced(pg_session, test_user):
    duplicate = GitHubConnection(
        user_id=test_user.id,
        github_user_id=uuid4().int % 2_000_000_000,
        github_username="duplicate-connection",
        credential_ref="duplicate-test-credential",
    )
    pg_session.add(duplicate)

    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_only_one_pending_or_cloning_job_per_project(pg_session, test_project):
    first = CloneJob(project_id=test_project.id, status="pending", progress=0)
    pg_session.add(first)
    pg_session.commit()

    duplicate_active = CloneJob(project_id=test_project.id, status="cloning", progress=10)
    pg_session.add(duplicate_active)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    completed = CloneJob(project_id=test_project.id, status="completed", progress=100)
    pg_session.add(completed)
    pg_session.commit()
    assert completed.id is not None


def test_case_insensitive_project_path_unique_index_is_enforced(
    pg_session, test_user, user_factory, project_factory, tmp_path
):
    project_factory(test_user, tmp_path / "MixedCasePath")
    another_user = user_factory(display_name="Different user")
    duplicate_path = Project(
        user_id=another_user.id,
        github_connection_id=another_user.github_connection.id,
        github_repo_id=uuid4().int % 2_000_000_000,
        repo_full_name="different/repo",
        repo_url="https://github.com/different/repo.git",
        local_path=str(tmp_path / "mixedcasepath"),
    )
    pg_session.add(duplicate_path)

    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_selection_unique_constraint_is_enforced(pg_session, test_project):
    first = ProjectAgentSelection(
        project_id=test_project.id,
        agent_id="same-agent-id",
        sort_order=0,
    )
    second = ProjectAgentSelection(
        project_id=test_project.id,
        agent_id="same-agent-id",
        sort_order=1,
    )
    pg_session.add_all([first, second])

    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_database_foreign_key_cascades_user_deletion(pg_session, test_user, test_project):
    connection_id = test_user.github_connection.id
    project_id = test_project.id

    pg_session.execute(delete(User).where(User.id == test_user.id))
    pg_session.commit()

    remaining_projects = pg_session.execute(
        select(func.count()).select_from(Project).where(Project.id == project_id)
    ).scalar_one()
    remaining_connections = pg_session.execute(
        select(func.count()).select_from(GitHubConnection).where(GitHubConnection.id == connection_id)
    ).scalar_one()

    assert remaining_projects == 0
    assert remaining_connections == 0


def test_transaction_rollback_discards_uncommitted_user(pg_session):
    user = User(display_name="Must Roll Back", email=f"{uuid4().hex}@example.test")
    pg_session.add(user)
    pg_session.flush()
    user_id = user.id
    pg_session.rollback()

    found = pg_session.execute(
        text("SELECT id FROM users WHERE id = :user_id"),
        {"user_id": user_id},
    ).first()
    assert found is None
