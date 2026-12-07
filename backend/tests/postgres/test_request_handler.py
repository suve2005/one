"""Tests for the Request Handler component (O0.1)."""

import pytest
from fastapi import status


def test_submit_request_invalid_input_mode(client, auth_headers, test_project):
    """Submit request with invalid input_mode should fail."""
    response = client.post(
        "/api/request/",
        headers=auth_headers,
        json={
            "title": "Test request",
            "original_request": "Build something",
            "input_mode": "invalid_mode",
            "project_id": str(test_project.id),
        },
    )
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_submit_request_missing_fields(client, auth_headers, test_project):
    """Submit request with missing required fields should fail."""
    response = client.post(
        "/api/request/",
        headers=auth_headers,
        json={
            "title": "Test request",
            # missing original_request, input_mode, project_id
        },
    )
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_submit_request_success(client, auth_headers, test_project):
    """Submit a valid request should succeed and persist it."""
    response = client.post(
        "/api/request/",
        headers=auth_headers,
        json={
            "title": "Build FastAPI app",
            "original_request": "Build a FastAPI application for managing student records with authentication and PostgreSQL.",
            "input_mode": "outcome",
            "project_id": str(test_project.id),
        },
    )
    assert response.status_code == status.HTTP_201_CREATED
    data = response.json()
    assert data["title"] == "Build FastAPI app"
    assert data["input_mode"] == "outcome"
    assert data["status"] == "created"
    assert "request_id" in data


def test_get_request_success(client, auth_headers, test_project):
    """Get a previously submitted request should succeed."""
    # First submit a request
    submit_response = client.post(
        "/api/request/",
        headers=auth_headers,
        json={
            "title": "Build FastAPI app",
            "original_request": "Build a FastAPI application.",
            "input_mode": "outcome",
            "project_id": str(test_project.id),
        },
    )
    request_id = submit_response.json()["request_id"]

    # Now retrieve it
    response = client.get(
        f"/api/request/{request_id}",
        headers=auth_headers,
    )
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["title"] == "Build FastAPI app"


def test_get_request_forbidden_for_other_user(
    client, auth_headers, other_user_headers, test_project
):
    """Get a request should forbid access if user doesn't own the project."""
    # Submit a request as the first user
    submit_response = client.post(
        "/api/request/",
        headers=auth_headers,
        json={
            "title": "Build FastAPI app",
            "original_request": "Build a FastAPI application.",
            "input_mode": "outcome",
            "project_id": str(test_project.id),
        },
    )
    request_id = submit_response.json()["request_id"]

    # Try to get it as a different user
    response = client.get(
        f"/api/request/{request_id}",
        headers=other_user_headers,
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_list_requests_success(client, auth_headers, test_project):
    """List requests for a project should succeed."""
    # Submit a few requests
    for i in range(3):
        client.post(
            "/api/request/",
            headers=auth_headers,
            json={
                "title": f"Request {i}",
                "original_request": f"Build request {i}.",
                "input_mode": "outcome",
                "project_id": str(test_project.id),
            },
        )

    # List them
    response = client.get(
        "/api/request/",
        headers=auth_headers,
    )
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert len(data) == 3


def test_list_requests_forbidden_for_other_user(
    client, auth_headers, other_user_headers, test_project
):
    """List requests should forbid access if user doesn't own the project."""
    # This test assumes test_project belongs to the first user
    response = client.get(
        "/api/request/",
        headers=other_user_headers,
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN