"""Real PostgreSQL request-level authentication and project API tests."""

from uuid import uuid4


def test_projects_api_requires_valid_active_user(
    api_client, authenticated_client, test_user, pg_session, login_as
):
    # Both fixtures share the same TestClient instance. Clear the cookie first
    # so the anonymous request is genuinely unauthenticated.
    api_client.cookies.clear()
    anonymous = api_client.get("/api/projects/")
    assert anonymous.status_code == 401

    test_user.is_active = False
    pg_session.commit()
    login_as(authenticated_client, test_user)

    inactive = authenticated_client.get("/api/projects/")
    assert inactive.status_code == 401


def test_project_create_read_update_delete_round_trip(authenticated_client, test_user, tmp_path):
    local_path = str(tmp_path / "registered-project")
    payload = {
        "github_repo_id": uuid4().int % 2_000_000_000,
        "repo_full_name": "wp8-demo/sample-project",
        "repo_url": "https://github.com/wp8-demo/sample-project.git",
        "local_path": local_path,
        "default_branch": "main",
    }

    created = authenticated_client.post("/api/projects/", json=payload)
    assert created.status_code == 201, created.text
    project = created.json()
    project_id = project["id"]
    assert project["repo_full_name"] == payload["repo_full_name"]
    assert project["name"] == "sample-project"

    fetched = authenticated_client.get(f"/api/projects/{project_id}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["id"] == project_id

    updated_path = str(tmp_path / "renamed-project")
    updated = authenticated_client.patch(
        f"/api/projects/{project_id}",
        json={"local_path": updated_path, "default_branch": "develop"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["local_path"] == updated_path
    assert updated.json()["default_branch"] == "develop"

    listed = authenticated_client.get("/api/projects/")
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    assert [item["id"] for item in listed.json()["projects"]] == [project_id]

    deleted = authenticated_client.delete(f"/api/projects/{project_id}")
    assert deleted.status_code == 204

    missing = authenticated_client.get(f"/api/projects/{project_id}")
    assert missing.status_code == 404


def test_project_reads_are_scoped_to_authenticated_owner(
    authenticated_client, test_user, user_factory, project_factory, tmp_path
):
    other_user = user_factory(display_name="Other owner")
    other_project = project_factory(other_user, tmp_path / "other-owner-project")

    response = authenticated_client.get(f"/api/projects/{other_project.id}")
    assert response.status_code == 404

    listing = authenticated_client.get("/api/projects/")
    assert listing.status_code == 200
    assert listing.json()["total"] == 0
    assert listing.json()["projects"] == []
