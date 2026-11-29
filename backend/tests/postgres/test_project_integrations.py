"""Real PostgreSQL API tests for toolkit-file integration records.

The toolkit checkout is a tiny temporary local Git repository. No GitHub or
other network service is called, and project files live under pytest tmp_path.
"""

import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def toolkit_repo(tmp_path):
    root = tmp_path / "temporary-toolkit"
    agent_file = root / "agents" / "sample-agent.md"
    agent_file.parent.mkdir(parents=True)
    agent_file.write_text("# Sample Agent\n\nOriginal toolkit content.\n", encoding="utf-8")

    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True, text=True)
    subprocess.run(["git", "config", "user.email", "wp8@example.test"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.name", "WP8 Integration Tests"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(
        ["git", "commit", "-m", "Create test toolkit fixture"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return root


@pytest.fixture
def integration_client(authenticated_client, toolkit_repo, monkeypatch):
    from app.services import library_service

    monkeypatch.setattr(library_service, "get_toolkit_path", lambda: str(toolkit_repo))
    return authenticated_client


def _install_url(project_id: str) -> str:
    return (
        f"/api/projects/{project_id}/integrations/agents/sample-agent.md/install"
    )


def test_integration_install_list_status_and_remove_flow(
    integration_client, test_project
):
    project_id = str(test_project.id)

    empty_status = integration_client.get(
        f"/api/projects/{project_id}/integration/status"
    )
    assert empty_status.status_code == 200, empty_status.text
    assert empty_status.json()["total_integrated"] == 0

    installed = integration_client.post(
        _install_url(project_id),
        params={
            "destination_path": ".claude/agents/sample-agent.md",
            "integration_type": "agent",
        },
    )
    assert installed.status_code == 201, installed.text
    record = installed.json()
    assert record["status"] == "installed"
    assert len(record["content_hash"]) == 64
    assert record["created_at"]
    assert record["updated_at"]

    destination = Path(test_project.local_path) / ".claude/agents/sample-agent.md"
    assert destination.is_file()
    assert destination.read_text(encoding="utf-8").startswith("# Sample Agent")

    listed = integration_client.get(f"/api/projects/{project_id}/integrations")
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 1
    assert listed.json()[0]["integration_type"] == "agent"

    marked = integration_client.patch(
        f"/api/projects/{project_id}/integrations/agents/sample-agent.md/status",
        params={"status": "modified"},
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["status"] == "modified"

    summary = integration_client.get(
        f"/api/projects/{project_id}/integration/status"
    )
    assert summary.json()["by_status"] == {"modified": 1}

    removed = integration_client.post(
        f"/api/projects/{project_id}/integrations/agents/sample-agent.md/remove"
    )
    assert removed.status_code == 204

    final_summary = integration_client.get(
        f"/api/projects/{project_id}/integration/status"
    )
    assert final_summary.status_code == 200
    assert final_summary.json()["by_status"] == {"removed": 1}


def test_reinstall_refuses_to_overwrite_a_user_modified_destination(
    integration_client, test_project
):
    project_id = str(test_project.id)
    params = {
        "destination_path": ".claude/agents/sample-agent.md",
        "integration_type": "agent",
    }

    first = integration_client.post(_install_url(project_id), params=params)
    assert first.status_code == 201, first.text

    destination = Path(test_project.local_path) / ".claude/agents/sample-agent.md"
    destination.write_text("User changed this file locally.\n", encoding="utf-8")

    conflict = integration_client.post(_install_url(project_id), params=params)
    assert conflict.status_code == 409, conflict.text
    assert destination.read_text(encoding="utf-8") == "User changed this file locally.\n"


def test_install_rejects_path_traversal(integration_client, test_project):
    response = integration_client.post(
        _install_url(str(test_project.id)),
        params={"destination_path": "../outside-project.txt", "integration_type": "agent"},
    )
    assert response.status_code == 400


def test_reinstall_with_identical_content_is_idempotent(
    integration_client, test_project
):
    project_id = str(test_project.id)
    params = {
        "destination_path": ".claude/agents/sample-agent.md",
        "integration_type": "agent",
    }

    first = integration_client.post(_install_url(project_id), params=params)
    assert first.status_code == 201, first.text

    second = integration_client.post(_install_url(project_id), params=params)
    assert second.status_code == 201, second.text

    assert second.json()["content_hash"] == first.json()["content_hash"]
    assert second.json()["status"] == "installed"

    listed = integration_client.get(
        f"/api/projects/{project_id}/integrations"
    )
    assert listed.status_code == 200, listed.text
    assert len(listed.json()) == 1


def test_conflicted_record_never_bypasses_overwrite_protection(
    integration_client, test_project
):
    project_id = str(test_project.id)
    params = {
        "destination_path": ".claude/agents/sample-agent.md",
        "integration_type": "agent",
    }

    first = integration_client.post(_install_url(project_id), params=params)
    assert first.status_code == 201, first.text

    destination = Path(test_project.local_path) / ".claude/agents/sample-agent.md"
    user_content = "User's important local changes.\n"
    destination.write_text(user_content, encoding="utf-8")

    marked = integration_client.patch(
        f"/api/projects/{project_id}/integrations/agents/sample-agent.md/status",
        params={"status": "conflicted"},
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["status"] == "conflicted"

    conflict = integration_client.post(_install_url(project_id), params=params)

    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["detail"]["message"] == "Conflict detected"
    assert conflict.json()["detail"]["details"]["destination_modified"] is True
    assert destination.read_text(encoding="utf-8") == user_content

    listed = integration_client.get(
        f"/api/projects/{project_id}/integrations"
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["status"] == "conflicted"


def test_force_reinstall_explicitly_overwrites_modified_destination(
    integration_client, test_project
):
    project_id = str(test_project.id)
    params = {
        "destination_path": ".claude/agents/sample-agent.md",
        "integration_type": "agent",
    }

    first = integration_client.post(_install_url(project_id), params=params)
    assert first.status_code == 201, first.text

    destination = Path(test_project.local_path) / ".claude/agents/sample-agent.md"
    destination.write_text("User changed this file locally.\n", encoding="utf-8")

    forced = integration_client.post(
        _install_url(project_id),
        params={**params, "force": "true"},
    )

    assert forced.status_code == 201, forced.text
    assert forced.json()["status"] == "installed"
    assert destination.read_text(encoding="utf-8") == (
        "# Sample Agent\n\nOriginal toolkit content.\n"
    )


def test_install_refuses_to_overwrite_untracked_destination(
    integration_client, test_project
):
    project_id = str(test_project.id)

    destination = Path(test_project.local_path) / ".claude/agents/sample-agent.md"
    destination.parent.mkdir(parents=True, exist_ok=True)

    user_content = "Existing user file not tracked by the integration system.\n"
    destination.write_text(user_content, encoding="utf-8")

    response = integration_client.post(
        _install_url(project_id),
        params={
            "destination_path": ".claude/agents/sample-agent.md",
            "integration_type": "agent",
        },
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"]["details"]["recorded_installation_hash"] is None
    assert destination.read_text(encoding="utf-8") == user_content
