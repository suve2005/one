"""Tests for the Model Invocation component (O0.2)."""

from unittest.mock import MagicMock, patch
from uuid import uuid4, UUID
from datetime import datetime, timezone

import pytest
from fastapi import status, HTTPException
from pydantic import ValidationError


class TestInvokeModelSuccess:
    """Tests for successful model invocation."""

    def test_success_returns_valid_response(self):
        """Model invocation should return InvocationOut with correct fields on success."""
        from app.services.invocation_service import ModelInvocationService
        from app.schemas.invocation import InvocationOut

        request_id = uuid4()
        user_id = uuid4()
        model_config_id = uuid4()

        # Mock work request
        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.title = "Test request"
        work_request.original_request = "Build a FastAPI application."
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.status = "created"

        # Mock model configuration
        model_config = MagicMock()
        model_config.model_configuration_id = model_config_id
        model_config.provider_key = "google-gemini"
        model_config.model_key = "Gemini 2.5 Flash"
        model_config.model_version = None
        model_config.execution_kind = "hosted"

        # Mock provider
        provider_info = {
            "id": "google-gemini",
            "name": "Google Gemini",
            "requires_api_key": True,
            "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
            "models": ["Gemini 2.5 Pro", "Gemini 2.5 Flash"],
        }

        db = MagicMock()

        # Create service with mocked session
        service = ModelInvocationService(db)

        with patch.object(service, '_resolve_model_configuration', return_value=model_config):
            with patch("app.services.invocation_service.get_provider", return_value=provider_info):
                with patch("app.services.invocation_service.get_provider_secret", return_value="test-api-key"):
                    # Create a proper mock for the httpx context manager
                    mock_response = MagicMock()
                    mock_response.status_code = 200
                    mock_response.json.return_value = {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {"text": "Build a FastAPI application with authentication and PostgreSQL."}
                                    ]
                                }
                            }
                        ]
                    }

                    mock_client = MagicMock()
                    mock_client.post.return_value = mock_response
                    mock_client.__enter__ = MagicMock(return_value=mock_client)
                    mock_client.__exit__ = MagicMock(return_value=None)

                    with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
                        with patch.object(service.repository, 'get_work_request', return_value=work_request):
                            with patch.object(db, 'query') as mock_query:
                                mock_query.return_value.filter.return_value.first.side_effect = [
                                    MagicMock(id=work_request.project_id, user_id=user_id),  # Project
                                    model_config,  # Model config
                                ]

                                result = service.invoke_model(request_id=request_id, user_id=user_id)

                                # Verify response structure
                                assert isinstance(result, InvocationOut)
                                assert result.status == "succeeded"
                                assert result.response_text == "Build a FastAPI application with authentication and PostgreSQL."
                                assert result.provider_id == "google-gemini"
                                assert result.model_id == "Gemini 2.5 Flash"
                                assert result.work_request_id == request_id
                                assert result.invocation_id is not None
                                assert result.execution_duration_ms is not None
                                assert result.created_at is not None


class TestInvokeModelNotFound:
    """Tests for 404 error handling when work request not found."""

    def test_returns_404_when_work_request_missing(self):
        """Should return 404 when work request doesn't exist."""
        from app.services.invocation_service import ModelInvocationService

        service = ModelInvocationService(MagicMock())

        with pytest.raises(HTTPException) as exc_info:
            service.invoke_model(request_id=uuid4(), user_id=uuid4())

        assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND
        assert "not found" in exc_info.value.detail.lower()


class TestInvokeModelForbidden:
    """Tests for 403 error handling when user lacks permission."""

    def test_returns_403_when_user_does_not_own_project(self):
        """Should return 403 when user doesn't own the project."""
        from app.services.invocation_service import ModelInvocationService

        request_id = uuid4()
        user_id = uuid4()
        different_user_id = uuid4()
        project_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = project_id
        work_request.user_id = different_user_id

        db = MagicMock()

        service = ModelInvocationService(db)

        with patch.object(service.repository, 'get_work_request', return_value=work_request):
            with patch.object(db, 'query') as mock_query:
                # Project query returns None - user doesn't own it
                mock_query.return_value.filter.return_value.first.return_value = None

                with pytest.raises(HTTPException) as exc_info:
                    service.invoke_model(request_id=request_id, user_id=user_id)

                assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN


class TestInvokeModelNoCredential:
    """Tests for credential handling."""

    def test_returns_503_when_credential_unavailable(self):
        """Should return 503 when credential store is unavailable."""
        from app.services.invocation_service import ModelInvocationService, CredentialStoreError

        request_id = uuid4()
        user_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.original_request = "Test"

        db = MagicMock()

        service = ModelInvocationService(db)

        model_config = MagicMock()
        model_config.model_configuration_id = uuid4()
        model_config.provider_key = "google-gemini"
        model_config.model_key = "Gemini 2.5 Flash"

        with patch.object(service.repository, 'get_work_request', return_value=work_request):
            with patch.object(service, '_resolve_model_configuration', return_value=model_config):
                with patch("app.services.invocation_service.get_provider", return_value={
                    "id": "google-gemini",
                    "requires_api_key": True,
                }):
                    with patch("app.services.invocation_service.get_provider_secret", side_effect=CredentialStoreError("Unavailable")):
                        with patch.object(db, 'query') as mock_query:
                            mock_query.return_value.filter.return_value.first.return_value = MagicMock(
                                credential_ref=f"ai:{user_id}:test"
                            )

                            with pytest.raises(HTTPException) as exc_info:
                                service.invoke_model(request_id=request_id, user_id=user_id)

                            assert exc_info.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE


class TestInvokeModelProviderErrors:
    """Tests for provider API error handling."""

    def test_returns_401_on_invalid_api_key(self):
        """Should return 401 when Gemini returns 401."""
        from app.services.invocation_service import ModelInvocationService

        request_id = uuid4()
        user_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.original_request = "Test"

        db = MagicMock()

        service = ModelInvocationService(db)

        model_config = MagicMock()
        model_config.model_configuration_id = uuid4()
        model_config.provider_key = "google-gemini"
        model_config.model_key = "Gemini 2.5 Flash"

        with patch.object(service.repository, 'get_work_request', return_value=work_request):
            with patch.object(service, '_resolve_model_configuration', return_value=model_config):
                with patch("app.services.invocation_service.get_provider", return_value={
                    "id": "google-gemini",
                    "requires_api_key": True,
                    "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
                }):
                    with patch("app.services.invocation_service.get_provider_secret", return_value="invalid-key"):
                        # Create mock for 401 error from provider
                        mock_response = MagicMock()
                        mock_response.status_code = 401

                        mock_client = MagicMock()
                        mock_client.post.return_value = mock_response
                        mock_client.__enter__ = MagicMock(return_value=mock_client)
                        mock_client.__exit__ = MagicMock(return_value=None)

                        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
                            with pytest.raises(HTTPException) as exc_info:
                                service.invoke_model(request_id=request_id, user_id=user_id)

                            assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED

    def test_returns_429_on_rate_limit(self):
        """Should return 429 when Gemini returns 429."""
        from app.services.invocation_service import ModelInvocationService

        request_id = uuid4()
        user_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.original_request = "Test"

        db = MagicMock()

        service = ModelInvocationService(db)

        model_config = MagicMock()
        model_config.model_configuration_id = uuid4()
        model_config.provider_key = "google-gemini"
        model_config.model_key = "Gemini 2.5 Flash"

        with patch.object(service.repository, 'get_work_request', return_value=work_request):
            with patch.object(service, '_resolve_model_configuration', return_value=model_config):
                with patch("app.services.invocation_service.get_provider", return_value={
                    "id": "google-gemini",
                    "requires_api_key": True,
                    "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
                }):
                    with patch("app.services.invocation_service.get_provider_secret", return_value="test-key"):
                        # Create mock for 429 error from provider
                        mock_response = MagicMock()
                        mock_response.status_code = 429

                        mock_client = MagicMock()
                        mock_client.post.return_value = mock_response
                        mock_client.__enter__ = MagicMock(return_value=mock_client)
                        mock_client.__exit__ = MagicMock(return_value=None)

                        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
                            with pytest.raises(HTTPException) as exc_info:
                                service.invoke_model(request_id=request_id, user_id=user_id)

                            assert exc_info.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS


class TestInvokeModelTimeout:
    """Tests for timeout handling."""

    def test_handles_timeout_gracefully(self):
        """Should handle timeout errors from httpx."""
        from app.services.invocation_service import ModelInvocationService

        request_id = uuid4()
        user_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.original_request = "Test"

        db = MagicMock()

        service = ModelInvocationService(db)

        model_config = MagicMock()
        model_config.model_configuration_id = uuid4()
        model_config.provider_key = "google-gemini"
        model_config.model_key = "Gemini 2.5 Flash"

        with patch.object(service.repository, 'get_work_request', return_value=work_request):
            with patch.object(service, '_resolve_model_configuration', return_value=model_config):
                with patch("app.services.invocation_service.get_provider", return_value={
                    "id": "google-gemini",
                    "requires_api_key": True,
                }):
                    with patch("app.services.invocation_service.get_provider_secret", return_value="test-key"):
                        # Create mock client that raises timeout
                        mock_client = MagicMock()
                        mock_client.post.side_effect = TimeoutError("Request timed out")
                        mock_client.__enter__ = MagicMock(return_value=mock_client)
                        mock_client.__exit__ = MagicMock(return_value=None)

                        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
                            with pytest.raises(HTTPException) as exc_info:
                                service.invoke_model(request_id=request_id, user_id=user_id)

                            # Should be 502 Bad Gateway for communication failure
                            assert exc_info.value.status_code == status.HTTP_502_BAD_GATEWAY


class TestInvokeModelInvalidProvider:
    """Tests for unknown provider handling."""

    def test_returns_404_for_unknown_provider(self):
        """Should return 404 when provider is not in catalog."""
        from app.services.invocation_service import ModelInvocationService

        request_id = uuid4()
        user_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.original_request = "Test"

        db = MagicMock()

        service = ModelInvocationService(db)

        model_config = MagicMock()
        model_config.model_configuration_id = uuid4()
        model_config.provider_key = "unknown-provider"
        model_config.model_key = "Unknown Model"

        with patch.object(service.repository, 'get_work_request', return_value=work_request):
            with patch.object(service, '_resolve_model_configuration', return_value=model_config):
                with patch("app.services.invocation_service.get_provider", return_value=None):
                    with pytest.raises(HTTPException) as exc_info:
                        service.invoke_model(request_id=request_id, user_id=user_id)

                    assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND


class TestInvocationOutputSchema:
    """Tests for InvocationOut schema validation."""

    def test_schema_accepts_all_required_fields(self):
        """InvocationOut should accept all required fields."""
        from app.schemas.invocation import InvocationOut

        result = InvocationOut(
            model_config_id=uuid4(),
            provider_id="google-gemini",
            model_id="Gemini 2.5 Flash",
            invocation_id=uuid4(),
            work_request_id=uuid4(),
            status="succeeded",
            response_text="Test response",
            input_token_count=100,
            output_token_count=50,
            total_token_count=150,
            execution_duration_ms=1234,
            error_code=None,
            error_message=None,
            created_at=datetime.now(timezone.utc),
        )

        assert result.status == "succeeded"
        assert result.response_text == "Test response"

    def test_schema_handles_none_token_counts(self):
        """InvocationOut should handle None token counts explicitly."""
        from app.schemas.invocation import InvocationOut

        result = InvocationOut(
            model_config_id=uuid4(),
            provider_id="google-gemini",
            model_id="Gemini 2.5 Flash",
            invocation_id=uuid4(),
            work_request_id=uuid4(),
            status="succeeded",
            response_text="Test response",
            input_token_count=None,
            output_token_count=None,
            total_token_count=None,
            execution_duration_ms=1234,
            error_code=None,
            error_message=None,
            created_at=datetime.now(timezone.utc),
        )

        assert result.input_token_count is None
        assert result.output_token_count is None
        assert result.total_token_count is None

    def test_schema_handles_error_response(self):
        """InvocationOut should handle error responses appropriately."""
        from app.schemas.invocation import InvocationOut

        result = InvocationOut(
            model_config_id=uuid4(),
            provider_id="google-gemini",
            model_id="Gemini 2.5 Flash",
            invocation_id=uuid4(),
            work_request_id=uuid4(),
            status="failed",
            response_text=None,
            input_token_count=None,
            output_token_count=None,
            total_token_count=None,
            execution_duration_ms=500,
            error_code="TimeoutError",
            error_message="Request timed out",
            created_at=datetime.now(timezone.utc),
        )

        assert result.status == "failed"
        assert result.response_text is None
        assert result.error_code == "TimeoutError"