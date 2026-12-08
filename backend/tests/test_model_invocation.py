"""Tests for the Model Invocation component (O0.2) and GEMINI_API_KEY .env configuration."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import HTTPException, status
import httpx
import pytest


@pytest.fixture(autouse=True)
def _isolate_gemini_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent any test from inheriting GEMINI_API_KEY from the host or root .env."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


class TestGeminiEnvConfiguration:
    """Tests for root .env resolution and GEMINI_API_KEY config accessors."""

    def test_repo_root_env_path_is_independent_of_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """config.REPO_ROOT / '.env' resolves to repo root regardless of working directory."""
        from app.core import config

        expected_repo_root = Path(__file__).resolve().parents[2]
        assert config.REPO_ROOT == expected_repo_root
        assert config.ROOT_DIR == expected_repo_root
        assert config.BACKEND_DIR == expected_repo_root / "backend"
        expected_env_path = expected_repo_root / ".env"
        assert config.REPO_ROOT / ".env" == expected_env_path

        monkeypatch.chdir(tmp_path)
        assert Path.cwd() == tmp_path
        assert config.REPO_ROOT / ".env" == expected_env_path

    def test_load_dotenv_populates_when_unset_and_preserves_existing_env(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """load_dotenv(override=False) loads from .env when unset and preserves process env."""
        from app.core.config import get_gemini_api_key

        tmp_env = tmp_path / ".env"
        tmp_env.write_text("GEMINI_API_KEY=dotenv-fake-key-123\n", encoding="utf-8")

        # 1. Unset in process env -> populated from .env file
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        assert load_dotenv(tmp_env, override=False) is True
        assert os.getenv("GEMINI_API_KEY") == "dotenv-fake-key-123"
        assert get_gemini_api_key() == "dotenv-fake-key-123"

        # 2. Already set in process env -> preserved (override=False)
        monkeypatch.setenv("GEMINI_API_KEY", "process-env-fake-key-456")
        load_dotenv(tmp_env, override=False)
        assert os.getenv("GEMINI_API_KEY") == "process-env-fake-key-456"
        assert get_gemini_api_key() == "process-env-fake-key-456"

    @pytest.mark.parametrize(
        ("env_value", "expected"),
        [
            (None, None),
            ("", None),
            ("   \t\n  ", None),
            ("  fake-key-123  ", "fake-key-123"),
        ],
    )
    def test_get_gemini_api_key_and_settings_property(
        self,
        monkeypatch: pytest.MonkeyPatch,
        env_value: str | None,
        expected: str | None,
    ) -> None:
        """get_gemini_api_key() and settings.gemini_api_key normalize missing/blank/padded keys."""
        from app.core.config import get_gemini_api_key, settings

        if env_value is None:
            monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        else:
            monkeypatch.setenv("GEMINI_API_KEY", env_value)

        assert get_gemini_api_key() == expected
        assert settings.gemini_api_key == expected

    def test_gemini_api_key_not_stored_in_settings_dict(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Secret must be read dynamically and never cached in settings.__dict__."""
        from app.core.config import settings

        secret = "fake-dynamic-secret-not-cached-789"
        monkeypatch.setenv("GEMINI_API_KEY", secret)

        assert settings.gemini_api_key == secret
        assert "gemini_api_key" not in settings.__dict__
        assert "GEMINI_API_KEY" not in settings.__dict__
        assert secret not in str(settings.__dict__)

        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        assert settings.gemini_api_key is None


class TestInvokeModelSuccess:
    """Tests for successful model invocation."""

    def test_success_returns_valid_response(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Gemini invocation succeeds via GEMINI_API_KEY with zero DB credentials or Keychain calls."""
        from app.models.engine import ProviderCredential
        from app.models.project import Project
        from app.schemas.invocation import InvocationOut
        from app.services.invocation_service import ModelInvocationService

        secret = "fake-gemini-key-success-12345"
        monkeypatch.setenv("GEMINI_API_KEY", f"  {secret}  ")
        caplog.set_level(logging.DEBUG)

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()
        model_config_id = uuid4()

        work_request = SimpleNamespace(
            request_id=request_id,
            title="Test request",
            original_request="Build a FastAPI application.",
            project_id=project_id,
            user_id=user_id,
            status="created",
        )
        model_config = SimpleNamespace(
            model_configuration_id=model_config_id,
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            model_version=None,
            enabled=True,
            execution_kind="hosted",
            source_engine_profile_id=None,
        )
        provider_info = {
            "id": "google-gemini",
            "name": "Google Gemini",
            "requires_api_key": True,
            "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
            "models": ["Gemini 2.5 Pro", "Gemini 2.5 Flash"],
        }

        db = MagicMock()

        def _query(cls):
            q = MagicMock()
            if cls is Project:
                q.filter.return_value.first.return_value = SimpleNamespace(
                    id=project_id, user_id=user_id
                )
            else:
                q.filter.return_value.first.return_value = None
            return q

        db.query.side_effect = _query

        service = ModelInvocationService(db)

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": "Build a FastAPI application with authentication and PostgreSQL."
                            }
                        ]
                    }
                }
            ]
        }

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=None)

        with (
            patch.object(service, "_resolve_model_configuration", return_value=model_config),
            patch("app.services.invocation_service.get_provider", return_value=provider_info),
            patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
            patch("keyring.get_password") as mock_keyring_get,
            patch(
                "app.services.invocation_service.httpx.Client", return_value=mock_client
            ) as mock_client_cls,
            patch.object(service.repository, "get_work_request", return_value=work_request),
        ):
            result = service.invoke_model(request_id=request_id, user_id=user_id)

        # Verify response structure
        assert isinstance(result, InvocationOut)
        assert result.status == "succeeded"
        assert (
            result.response_text
            == "Build a FastAPI application with authentication and PostgreSQL."
        )
        assert result.provider_id == "google-gemini"
        assert result.model_id == "Gemini 2.5 Flash"
        assert result.work_request_id == request_id
        assert result.invocation_id is not None
        assert result.execution_duration_ms is not None
        assert result.created_at is not None

        # Zero DB ProviderCredential queries and zero Keychain calls
        assert all(
            call.args[0] is not ProviderCredential for call in db.query.call_args_list
        )
        mock_get_secret.assert_not_called()
        mock_keyring_get.assert_not_called()

        # API key sent exclusively via x-goog-api-key header, never in URL, logs, or output
        mock_client_cls.assert_called_once_with(timeout=30.0, follow_redirects=False)
        mock_client.post.assert_called_once()
        called_url = mock_client.post.call_args.args[0]
        called_headers = mock_client.post.call_args.kwargs["headers"]
        assert "?key=" not in called_url
        assert secret not in called_url
        assert called_headers["x-goog-api-key"] == secret
        assert secret not in caplog.text
        assert secret not in result.model_dump_json()


class TestInvokeModelNotFound:
    """Tests for 404 error handling when work request not found."""

    def test_returns_404_when_work_request_missing(self) -> None:
        """Should return 404 when work request doesn't exist."""
        from app.services.invocation_service import ModelInvocationService

        db = MagicMock()
        db.get.return_value = None
        service = ModelInvocationService(db)

        with pytest.raises(HTTPException) as exc_info:
            service.invoke_model(request_id=uuid4(), user_id=uuid4())

        assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND
        assert "not found" in exc_info.value.detail.lower()


class TestInvokeModelForbidden:
    """Tests for 403 error handling when user lacks permission."""

    def test_returns_403_when_user_does_not_own_project(self) -> None:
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

        with patch.object(service.repository, "get_work_request", return_value=work_request):
            with patch.object(db, "query") as mock_query:
                mock_query.return_value.filter.return_value.first.return_value = None

                with pytest.raises(HTTPException) as exc_info:
                    service.invoke_model(request_id=request_id, user_id=user_id)

                assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN


class TestInvokeModelMissingApiKey:
    """Tests for missing or blank GEMINI_API_KEY credential handling."""

    @pytest.mark.parametrize("env_value", [None, "", "   \t\n  "])
    def test_returns_503_when_gemini_api_key_missing_or_blank(
        self, monkeypatch: pytest.MonkeyPatch, env_value: str | None
    ) -> None:
        """Missing or blank GEMINI_API_KEY raises 503 with zero HTTP or Keychain calls."""
        from app.models.engine import ProviderCredential
        from app.models.project import Project
        from app.services.invocation_service import ModelInvocationService

        if env_value is None:
            monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        else:
            monkeypatch.setenv("GEMINI_API_KEY", env_value)

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()

        work_request = SimpleNamespace(
            request_id=request_id,
            project_id=project_id,
            user_id=user_id,
            original_request="Test",
        )
        model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            model_version=None,
            enabled=True,
            source_engine_profile_id=None,
        )

        db = MagicMock()

        def _query(cls):
            q = MagicMock()
            if cls is Project:
                q.filter.return_value.first.return_value = SimpleNamespace(
                    id=project_id, user_id=user_id
                )
            else:
                q.filter.return_value.first.return_value = None
            return q

        db.query.side_effect = _query
        service = ModelInvocationService(db)

        with (
            patch.object(service.repository, "get_work_request", return_value=work_request),
            patch.object(service, "_resolve_model_configuration", return_value=model_config),
            patch(
                "app.services.invocation_service.get_provider",
                return_value={
                    "id": "google-gemini",
                    "requires_api_key": True,
                    "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
                },
            ),
            patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
            patch("keyring.get_password") as mock_keyring_get,
            patch("app.services.invocation_service.httpx.Client") as mock_client_cls,
        ):
            with pytest.raises(HTTPException) as exc_info:
                service.invoke_model(request_id=request_id, user_id=user_id)

        assert exc_info.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert "GEMINI_API_KEY" in exc_info.value.detail
        mock_client_cls.assert_not_called()
        mock_get_secret.assert_not_called()
        mock_keyring_get.assert_not_called()
        assert all(
            call.args[0] is not ProviderCredential for call in db.query.call_args_list
        )


class TestInvokeModelProviderErrors:
    """Tests for provider API error handling."""

    @pytest.mark.parametrize(
        ("upstream_status", "expected_status"),
        [
            (401, status.HTTP_401_UNAUTHORIZED),
            (403, status.HTTP_403_FORBIDDEN),
            (429, status.HTTP_429_TOO_MANY_REQUESTS),
            (500, status.HTTP_502_BAD_GATEWAY),
            (502, status.HTTP_502_BAD_GATEWAY),
            (503, status.HTTP_503_SERVICE_UNAVAILABLE),
        ],
    )
    def test_maps_upstream_provider_error_statuses(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        upstream_status: int,
        expected_status: int,
    ) -> None:
        """Should map Gemini upstream 401/403/429/500/502/503 responses without leaking secret."""
        from app.services.invocation_service import ModelInvocationService

        secret = "fake-error-test-secret-abc"
        monkeypatch.setenv("GEMINI_API_KEY", secret)
        caplog.set_level(logging.DEBUG)

        request_id = uuid4()
        user_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.original_request = "Test"

        db = MagicMock()
        service = ModelInvocationService(db)

        model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            model_version=None,
            enabled=True,
        )

        mock_response = MagicMock()
        mock_response.status_code = upstream_status

        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=None)

        with (
            patch.object(service.repository, "get_work_request", return_value=work_request),
            patch.object(service, "_resolve_model_configuration", return_value=model_config),
            patch(
                "app.services.invocation_service.get_provider",
                return_value={
                    "id": "google-gemini",
                    "requires_api_key": True,
                    "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
                },
            ),
            patch("app.services.invocation_service.httpx.Client", return_value=mock_client),
        ):
            with pytest.raises(HTTPException) as exc_info:
                service.invoke_model(request_id=request_id, user_id=user_id)

        assert exc_info.value.status_code == expected_status
        assert secret not in str(exc_info.value.detail)
        assert secret not in caplog.text


class TestInvokeModelTimeout:
    """Tests for timeout handling."""

    @pytest.mark.parametrize(
        "timeout_exc",
        [
            TimeoutError("Request timed out"),
            httpx.TimeoutException("Gemini request timed out"),
        ],
    )
    def test_handles_timeout_gracefully(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        timeout_exc: Exception,
    ) -> None:
        """Should map TimeoutError and httpx.TimeoutException to 502 without leaking secret."""
        from app.services.invocation_service import ModelInvocationService

        secret = "fake-timeout-secret-xyz"
        monkeypatch.setenv("GEMINI_API_KEY", secret)
        caplog.set_level(logging.DEBUG)

        request_id = uuid4()
        user_id = uuid4()

        work_request = MagicMock()
        work_request.request_id = request_id
        work_request.project_id = uuid4()
        work_request.user_id = user_id
        work_request.original_request = "Test"

        db = MagicMock()
        service = ModelInvocationService(db)

        model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            model_version=None,
            enabled=True,
        )

        mock_client = MagicMock()
        mock_client.post.side_effect = timeout_exc
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=None)

        with (
            patch.object(service.repository, "get_work_request", return_value=work_request),
            patch.object(service, "_resolve_model_configuration", return_value=model_config),
            patch(
                "app.services.invocation_service.get_provider",
                return_value={
                    "id": "google-gemini",
                    "requires_api_key": True,
                },
            ),
            patch("app.services.invocation_service.httpx.Client", return_value=mock_client),
        ):
            with pytest.raises(HTTPException) as exc_info:
                service.invoke_model(request_id=request_id, user_id=user_id)

        assert exc_info.value.status_code == status.HTTP_502_BAD_GATEWAY
        assert secret not in str(exc_info.value.detail)
        assert secret not in caplog.text


class TestInvokeModelInvalidProvider:
    """Tests for provider and model validation errors."""

    def test_returns_404_for_unknown_provider(self) -> None:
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

        model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            provider_key="unknown-provider",
            model_key="Unknown Model",
            model_version=None,
            enabled=True,
        )

        with (
            patch.object(service.repository, "get_work_request", return_value=work_request),
            patch.object(service, "_resolve_model_configuration", return_value=model_config),
            patch("app.services.invocation_service.get_provider", return_value=None),
        ):
            with pytest.raises(HTTPException) as exc_info:
                service.invoke_model(request_id=request_id, user_id=user_id)

        assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND

    def test_returns_400_for_non_gemini_provider(self) -> None:
        """Should return 400 when catalog provider is not google-gemini."""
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

        model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            provider_key="openai",
            model_key="GPT-4.1",
            model_version=None,
            enabled=True,
        )

        with (
            patch.object(service.repository, "get_work_request", return_value=work_request),
            patch.object(service, "_resolve_model_configuration", return_value=model_config),
        ):
            with pytest.raises(HTTPException) as exc_info:
                service.invoke_model(request_id=request_id, user_id=user_id)

        assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
        assert "openai" in exc_info.value.detail.lower()

    def test_returns_422_for_unmapped_gemini_model(self) -> None:
        """Should return 422 when Gemini model_key does not map to a supported API ID."""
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

        model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            provider_key="google-gemini",
            model_key="Gemini 99",
            model_version=None,
            enabled=True,
        )

        with (
            patch.object(service.repository, "get_work_request", return_value=work_request),
            patch.object(service, "_resolve_model_configuration", return_value=model_config),
        ):
            with pytest.raises(HTTPException) as exc_info:
                service.invoke_model(request_id=request_id, user_id=user_id)

        assert exc_info.value.status_code == 422
        assert "Gemini 99" in exc_info.value.detail


class TestInvocationOutputSchema:
    """Tests for InvocationOut schema validation."""

    def test_schema_accepts_all_required_fields(self) -> None:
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

    def test_schema_handles_none_token_counts(self) -> None:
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

    def test_schema_handles_error_response(self) -> None:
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


class TestExplicitModelConfigurationResolution:
    """Service-level tests for explicit model_configuration_id handling."""

    def test_explicit_model_config_uses_repository_get_model_configuration(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Explicit model_configuration_id resolves via VashRepository.get_model_configuration."""
        from app.models.engine import ProviderCredential
        from app.models.project import Project
        from app.models.vash import ModelConfiguration, WorkRequest
        from app.services.invocation_service import ModelInvocationService

        monkeypatch.setenv("GEMINI_API_KEY", "fake-explicit-config-secret")

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()
        model_config_id = uuid4()

        work_request = SimpleNamespace(
            request_id=request_id,
            project_id=project_id,
            user_id=user_id,
            original_request="Generate a migration script.",
            profile_scope_id="scope-a",
        )
        model_config = SimpleNamespace(
            model_configuration_id=model_config_id,
            provider_key="google-gemini",
            model_key="Gemini 2.5 Pro",
            model_version=None,
            enabled=True,
            source_engine_profile_id=None,
        )
        project = SimpleNamespace(id=project_id, user_id=user_id)

        db = MagicMock()
        db.get.side_effect = lambda cls, pk: (
            work_request
            if cls is WorkRequest and pk == request_id
            else model_config
            if cls is ModelConfiguration and pk == model_config_id
            else None
        )

        def _query(cls):
            q = MagicMock()
            if cls is Project:
                q.filter.return_value.first.return_value = project
            else:
                q.filter.return_value.first.return_value = None
            return q

        db.query.side_effect = _query

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Migration ready."}]}}]
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None

        service = ModelInvocationService(db)
        with (
            patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
            patch("keyring.get_password") as mock_keyring_get,
            patch("app.services.invocation_service.httpx.Client", return_value=mock_client),
        ):
            result = service.invoke_model(
                request_id=request_id,
                user_id=user_id,
                model_configuration_id=model_config_id,
            )

        assert result.model_config_id == model_config_id
        assert result.model_id == "Gemini 2.5 Pro"
        assert result.response_text == "Migration ready."
        db.get.assert_any_call(ModelConfiguration, model_config_id)
        assert all(
            call.args[0] is not ProviderCredential for call in db.query.call_args_list
        )
        mock_get_secret.assert_not_called()
        mock_keyring_get.assert_not_called()

    def test_explicit_model_config_missing_raises_404(self) -> None:
        """Missing explicit model_configuration_id raises 404."""
        from app.models.vash import WorkRequest
        from app.services.invocation_service import ModelInvocationService

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()
        work_request = SimpleNamespace(
            request_id=request_id,
            project_id=project_id,
            user_id=user_id,
            original_request="Hi",
        )
        db = MagicMock()
        db.get.side_effect = lambda cls, pk: work_request if cls is WorkRequest else None
        db.query.return_value.filter.return_value.first.return_value = SimpleNamespace(
            id=project_id, user_id=user_id
        )

        service = ModelInvocationService(db)
        with pytest.raises(HTTPException) as exc_info:
            service.invoke_model(
                request_id=request_id,
                user_id=user_id,
                model_configuration_id=uuid4(),
            )

        assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND

    def test_disabled_model_config_raises_422(self) -> None:
        """Disabled ModelConfiguration (enabled=False) raises 422 before provider lookup."""
        from app.models.vash import ModelConfiguration, WorkRequest
        from app.services.invocation_service import ModelInvocationService

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()
        model_config_id = uuid4()
        work_request = SimpleNamespace(
            request_id=request_id,
            project_id=project_id,
            user_id=user_id,
            original_request="Hi",
        )
        model_config = SimpleNamespace(
            model_configuration_id=model_config_id,
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            enabled=False,
        )
        db = MagicMock()
        db.get.side_effect = lambda cls, pk: (
            work_request
            if cls is WorkRequest
            else model_config
            if cls is ModelConfiguration
            else None
        )
        db.query.return_value.filter.return_value.first.return_value = SimpleNamespace(
            id=project_id, user_id=user_id
        )

        service = ModelInvocationService(db)
        with pytest.raises(HTTPException) as exc_info:
            service.invoke_model(
                request_id=request_id,
                user_id=user_id,
                model_configuration_id=model_config_id,
            )

        assert exc_info.value.status_code == 422


class TestResolveModelConfiguration:
    """Service-level unit tests for _resolve_model_configuration() fallback chain."""

    def test_resolves_shared_profile_first_and_matches_source_profile_id(self) -> None:
        """Shared ProjectEngineConfig profile takes priority and matches source_engine_profile_id."""
        from app.models.engine import EngineProfile, ProjectEngineConfig
        from app.models.vash import ModelConfiguration
        from app.services.invocation_service import ModelInvocationService

        user_id = uuid4()
        project_id = uuid4()
        shared_profile_id = uuid4()

        work_request = SimpleNamespace(
            project_id=project_id, profile_scope_id="scope-1"
        )
        project_config = SimpleNamespace(
            project_id=project_id, shared_profile_id=shared_profile_id
        )
        shared_profile = SimpleNamespace(
            id=shared_profile_id,
            user_id=user_id,
            provider_id="google-gemini",
            model_id="Gemini 2.5 Pro",
        )
        expected_model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            source_engine_profile_id=shared_profile_id,
            enabled=True,
        )

        db = MagicMock()
        profile_calls = []

        def _query(cls):
            q = MagicMock()
            if cls is ProjectEngineConfig:
                q.filter.return_value.first.return_value = project_config
            elif cls is EngineProfile:
                profile_calls.append(cls)
                q.filter.return_value.first.return_value = shared_profile
            elif cls is ModelConfiguration:
                q.filter.return_value.first.return_value = expected_model_config
            return q

        db.query.side_effect = _query
        service = ModelInvocationService(db)

        resolved = service._resolve_model_configuration(
            work_request=work_request, user_id=user_id
        )

        assert resolved is expected_model_config
        assert len(profile_calls) == 1

    def test_falls_back_from_shared_to_project_profile(self) -> None:
        """When no shared profile is set, falls back to project-scoped EngineProfile."""
        from app.models.engine import EngineProfile, ProjectEngineConfig
        from app.models.vash import ModelConfiguration
        from app.services.invocation_service import ModelInvocationService

        user_id = uuid4()
        project_id = uuid4()
        project_profile = SimpleNamespace(
            id=uuid4(),
            user_id=user_id,
            project_id=project_id,
            scope="project",
            provider_id="google-gemini",
            model_id="Gemini 2.5 Flash",
        )
        expected_model_config = SimpleNamespace(
            model_configuration_id=uuid4(), enabled=True
        )

        db = MagicMock()
        profile_query_results = iter([project_profile])

        def _query(cls):
            q = MagicMock()
            if cls is ProjectEngineConfig:
                q.filter.return_value.first.return_value = SimpleNamespace(
                    project_id=project_id, shared_profile_id=None
                )
            elif cls is EngineProfile:
                q.filter.return_value.first.return_value = next(
                    profile_query_results, None
                )
            elif cls is ModelConfiguration:
                q.filter.return_value.first.return_value = expected_model_config
            return q

        db.query.side_effect = _query
        service = ModelInvocationService(db)

        resolved = service._resolve_model_configuration(
            work_request=SimpleNamespace(
                project_id=project_id, profile_scope_id="scope-1"
            ),
            user_id=user_id,
        )

        assert resolved is expected_model_config

    def test_falls_back_to_user_profile_and_scope_provider_model_lookup(self) -> None:
        """Falls back shared -> project -> user profile, then source_engine_profile_id -> scope/provider/model."""
        from app.models.engine import EngineProfile, ProjectEngineConfig
        from app.models.vash import ModelConfiguration
        from app.services.invocation_service import ModelInvocationService

        user_id = uuid4()
        project_id = uuid4()
        user_profile = SimpleNamespace(
            id=uuid4(),
            user_id=user_id,
            project_id=None,
            scope="user",
            provider_id="google-gemini",
            model_id="Gemini 2.0 Flash",
        )
        fallback_model_config = SimpleNamespace(
            model_configuration_id=uuid4(),
            provider_key="google-gemini",
            model_key="Gemini 2.0 Flash",
            enabled=True,
        )

        db = MagicMock()
        profile_results = iter([None, None, user_profile])
        model_config_results = iter([None, fallback_model_config])

        def _query(cls):
            q = MagicMock()
            if cls is ProjectEngineConfig:
                q.filter.return_value.first.return_value = SimpleNamespace(
                    project_id=project_id, shared_profile_id=uuid4()
                )
            elif cls is EngineProfile:
                q.filter.return_value.first.return_value = next(profile_results, None)
            elif cls is ModelConfiguration:
                q.filter.return_value.first.return_value = next(
                    model_config_results, None
                )
            return q

        db.query.side_effect = _query
        service = ModelInvocationService(db)

        resolved = service._resolve_model_configuration(
            work_request=SimpleNamespace(
                project_id=project_id, profile_scope_id="scope-1"
            ),
            user_id=user_id,
        )

        assert resolved is fallback_model_config

    def test_returns_none_when_no_engine_profile_exists(self) -> None:
        """Returns None when shared, project, and user profiles are all absent."""
        from app.services.invocation_service import ModelInvocationService

        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        service = ModelInvocationService(db)

        resolved = service._resolve_model_configuration(
            work_request=SimpleNamespace(
                project_id=uuid4(), profile_scope_id="scope-1"
            ),
            user_id=uuid4(),
        )

        assert resolved is None


class TestGeminiEnvOnlyCredentialHandling:
    """Tests confirming Gemini invocation ignores DB ProviderCredential and OS Keychain."""

    def test_ignores_profile_credential_and_uses_gemini_api_key_exclusively(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Even when source_engine_profile_id points to an EngineProfile, uses GEMINI_API_KEY only."""
        from app.models.engine import EngineProfile, ProviderCredential
        from app.models.project import Project
        from app.models.vash import ModelConfiguration, WorkRequest
        from app.services.invocation_service import ModelInvocationService

        secret = "fake-env-only-gemini-secret-555"
        monkeypatch.setenv("GEMINI_API_KEY", f"  {secret}  ")
        caplog.set_level(logging.DEBUG)

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()
        model_config_id = uuid4()
        profile_id = uuid4()
        profile_cred_id = uuid4()

        work_request = SimpleNamespace(
            request_id=request_id,
            project_id=project_id,
            user_id=user_id,
            original_request="Explain async IO.",
            profile_scope_id="scope-1",
        )
        model_config = SimpleNamespace(
            model_configuration_id=model_config_id,
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            model_version=None,
            enabled=True,
            source_engine_profile_id=profile_id,
        )
        profile = SimpleNamespace(
            id=profile_id,
            user_id=user_id,
            credential_id=profile_cred_id,
        )

        db = MagicMock()
        db.get.side_effect = lambda cls, pk: (
            work_request
            if cls is WorkRequest
            else model_config
            if cls is ModelConfiguration
            else None
        )

        def _query(cls):
            q = MagicMock()
            if cls is Project:
                q.filter.return_value.first.return_value = SimpleNamespace(
                    id=project_id, user_id=user_id
                )
            elif cls is EngineProfile:
                q.filter.return_value.first.return_value = profile
            else:
                q.filter.return_value.first.return_value = None
            return q

        db.query.side_effect = _query

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Async IO explained."}]}}]
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None

        service = ModelInvocationService(db)
        with (
            patch("app.services.engine_credentials.get_provider_secret") as mock_get_secret,
            patch("keyring.get_password") as mock_keyring_get,
            patch("app.services.invocation_service.httpx.Client", return_value=mock_client),
        ):
            result = service.invoke_model(
                request_id=request_id,
                user_id=user_id,
                model_configuration_id=model_config_id,
            )

        assert result.status == "succeeded"
        assert result.response_text == "Async IO explained."
        assert all(
            call.args[0] is not ProviderCredential for call in db.query.call_args_list
        )
        mock_get_secret.assert_not_called()
        mock_keyring_get.assert_not_called()

        called_url = mock_client.post.call_args.args[0]
        called_headers = mock_client.post.call_args.kwargs["headers"]
        assert "?key=" not in called_url
        assert secret not in called_url
        assert called_headers["x-goog-api-key"] == secret
        assert secret not in caplog.text
        assert secret not in result.model_dump_json()


class TestGeminiResponseParsingAndSanitization:
    """Tests for multi-part Gemini text, usageMetadata/0/bool handling, and sanitized errors."""

    def test_concatenates_multipart_gemini_text_and_ignores_non_text_parts(self) -> None:
        """Multi-part candidates[0].content.parts text entries are concatenated in order."""
        from app.services.invocation_service import ModelInvocationService

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "Part 1. "},
                            {"inlineData": {"mimeType": "image/png", "data": "abc"}},
                            {"text": "Part 2."},
                            "unexpected-non-dict-part",
                            {"text": 12345},
                        ]
                    }
                }
            ]
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None

        service = ModelInvocationService(MagicMock())
        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
            parsed = service._send_to_gemini(
                provider={
                    "default_base_url": "https://generativelanguage.googleapis.com/v1beta"
                },
                resolved_model_id="gemini-2.5-flash",
                api_key="test-key",
                user_goal="Say hi",
            )

        assert parsed.text == "Part 1. Part 2."

    def test_bool_token_counts_are_rejected_as_none(self) -> None:
        """Boolean values in usageMetadata (isinstance(True, int)) must be rejected as None."""
        from app.services.invocation_service import ModelInvocationService

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Hello"}]}}],
            "usageMetadata": {
                "promptTokenCount": True,
                "candidatesTokenCount": False,
                "totalTokenCount": True,
            },
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None

        service = ModelInvocationService(MagicMock())
        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
            parsed = service._send_to_gemini(
                provider={
                    "default_base_url": "https://generativelanguage.googleapis.com/v1beta"
                },
                resolved_model_id="gemini-2.5-flash",
                api_key="test-key",
                user_goal="Say hi",
            )

        assert parsed.input_token_count is None
        assert parsed.output_token_count is None
        assert parsed.total_token_count is None

    def test_missing_usage_metadata_leaves_token_counts_none(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Omitted usageMetadata results in None input/output/total token counts."""
        from app.models.project import Project
        from app.models.vash import ModelConfiguration, WorkRequest
        from app.services.invocation_service import ModelInvocationService

        monkeypatch.setenv("GEMINI_API_KEY", "fake-usage-none-key")

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()
        model_config_id = uuid4()

        work_request = SimpleNamespace(
            request_id=request_id,
            project_id=project_id,
            user_id=user_id,
            original_request="Hi",
        )
        model_config = SimpleNamespace(
            model_configuration_id=model_config_id,
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            model_version=None,
            enabled=True,
            source_engine_profile_id=None,
        )

        db = MagicMock()
        db.get.side_effect = lambda cls, pk: (
            work_request
            if cls is WorkRequest
            else model_config
            if cls is ModelConfiguration
            else None
        )

        def _query(cls):
            q = MagicMock()
            if cls is Project:
                q.filter.return_value.first.return_value = SimpleNamespace(
                    id=project_id, user_id=user_id
                )
            else:
                q.filter.return_value.first.return_value = None
            return q

        db.query.side_effect = _query

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "No usage"}]}}]
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None

        service = ModelInvocationService(db)
        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
            result = service.invoke_model(
                request_id=request_id,
                user_id=user_id,
                model_configuration_id=model_config_id,
            )

        assert result.input_token_count is None
        assert result.output_token_count is None
        assert result.total_token_count is None

    def test_zero_tokens_computed_total_when_total_omitted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """0 prompt + 0 candidate tokens with omitted totalTokenCount computes total=0 (not None)."""
        from app.models.project import Project
        from app.models.vash import ModelConfiguration, WorkRequest
        from app.services.invocation_service import ModelInvocationService

        monkeypatch.setenv("GEMINI_API_KEY", "fake-zero-token-key")

        request_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()
        model_config_id = uuid4()

        work_request = SimpleNamespace(
            request_id=request_id,
            project_id=project_id,
            user_id=user_id,
            original_request="Hi",
        )
        model_config = SimpleNamespace(
            model_configuration_id=model_config_id,
            provider_key="google-gemini",
            model_key="Gemini 2.5 Flash",
            model_version=None,
            enabled=True,
            source_engine_profile_id=None,
        )

        db = MagicMock()
        db.get.side_effect = lambda cls, pk: (
            work_request
            if cls is WorkRequest
            else model_config
            if cls is ModelConfiguration
            else None
        )

        def _query(cls):
            q = MagicMock()
            if cls is Project:
                q.filter.return_value.first.return_value = SimpleNamespace(
                    id=project_id, user_id=user_id
                )
            else:
                q.filter.return_value.first.return_value = None
            return q

        db.query.side_effect = _query

        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Zero usage"}]}}],
            "usageMetadata": {
                "promptTokenCount": 0,
                "candidatesTokenCount": 0,
            },
        }
        mock_client = MagicMock()
        mock_client.post.return_value = mock_response
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None

        service = ModelInvocationService(db)
        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
            result = service.invoke_model(
                request_id=request_id,
                user_id=user_id,
                model_configuration_id=model_config_id,
            )

        assert result.input_token_count == 0
        assert result.output_token_count == 0
        assert result.total_token_count == 0

    def test_unexpected_exception_is_sanitized_and_never_leaks_api_key(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Unexpected errors in _send_to_gemini raise 502 with generic detail and no secret leak."""
        from app.services.invocation_service import ModelInvocationService

        caplog.set_level(logging.DEBUG)
        secret = "super-sensitive-api-key-xyz"
        mock_client = MagicMock()
        mock_client.post.side_effect = RuntimeError(f"boom with {secret}")
        mock_client.__enter__.return_value = mock_client
        mock_client.__exit__.return_value = None

        service = ModelInvocationService(MagicMock())
        with patch("app.services.invocation_service.httpx.Client", return_value=mock_client):
            with pytest.raises(HTTPException) as exc_info:
                service._send_to_gemini(
                    provider={
                        "default_base_url": "https://generativelanguage.googleapis.com/v1beta"
                    },
                    resolved_model_id="gemini-2.5-flash",
                    api_key=secret,
                    user_goal="Hello",
                )

        assert exc_info.value.status_code == status.HTTP_502_BAD_GATEWAY
        assert secret not in str(exc_info.value.detail)
        assert "boom" not in str(exc_info.value.detail)
        assert secret not in caplog.text
