"""Real PostgreSQL tests for project agent/skill selection persistence."""

from sqlalchemy import select

from app.models.selections import (
    ProjectAgentSelection,
    ProjectConfiguration,
    ProjectSkillSelection,
)


def test_agent_and_skill_selection_round_trip_versioning_and_timestamps(
    authenticated_client, test_project, pg_session
):
    project_id = str(test_project.id)

    initial = authenticated_client.get(f"/api/projects/{project_id}/selections/agents")
    assert initial.status_code == 200, initial.text
    assert initial.json()["item_ids"] == []
    assert initial.json()["version"] == 1

    agents = authenticated_client.put(
        f"/api/projects/{project_id}/selections/agents",
        json={"item_ids": ["01-architect", "02-reviewer"], "expected_version": 1},
    )
    assert agents.status_code == 200, agents.text
    assert agents.json()["item_ids"] == ["01-architect", "02-reviewer"]
    assert agents.json()["version"] == 2

    skills = authenticated_client.put(
        f"/api/projects/{project_id}/selections/skills",
        json={"item_ids": ["01-requirements-planning/test-skill"], "expected_version": 2},
    )
    assert skills.status_code == 200, skills.text
    assert skills.json()["version"] == 3

    agents_read = authenticated_client.get(f"/api/projects/{project_id}/selections/agents")
    skills_read = authenticated_client.get(f"/api/projects/{project_id}/selections/skills")
    assert agents_read.json()["item_ids"] == ["01-architect", "02-reviewer"]
    assert skills_read.json()["item_ids"] == ["01-requirements-planning/test-skill"]
    assert agents_read.json()["version"] == skills_read.json()["version"] == 3

    stale = authenticated_client.put(
        f"/api/projects/{project_id}/selections/agents",
        json={"item_ids": ["03-stale-update"], "expected_version": 2},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["current_version"] == 3

    config = pg_session.execute(
        select(ProjectConfiguration).where(ProjectConfiguration.project_id == test_project.id)
    ).scalar_one()
    agent_rows = pg_session.execute(
        select(ProjectAgentSelection).where(ProjectAgentSelection.project_id == test_project.id)
    ).scalars().all()
    skill_rows = pg_session.execute(
        select(ProjectSkillSelection).where(ProjectSkillSelection.project_id == test_project.id)
    ).scalars().all()

    assert config.version == 3
    assert len(agent_rows) == 2 and all(row.created_at is not None for row in agent_rows)
    assert len(skill_rows) == 1 and skill_rows[0].created_at is not None


def test_selection_schema_rejects_duplicate_or_invalid_ids(authenticated_client, test_project):
    project_id = str(test_project.id)

    duplicate = authenticated_client.put(
        f"/api/projects/{project_id}/selections/agents",
        json={"item_ids": ["same", "same"], "expected_version": 1},
    )
    assert duplicate.status_code == 422

    invalid = authenticated_client.put(
        f"/api/projects/{project_id}/selections/agents",
        json={"item_ids": ["valid"], "expected_version": 0},
    )
    assert invalid.status_code == 422


def test_selection_api_does_not_expose_another_users_project(
    authenticated_client, user_factory, project_factory, tmp_path
):
    other_user = user_factory(display_name="Selection owner")
    other_project = project_factory(other_user, tmp_path / "private-selection-project")

    response = authenticated_client.get(
        f"/api/projects/{other_project.id}/selections/agents"
    )
    assert response.status_code == 404
