"""Model invocation service for sending user goals to AI models.

This service handles the model invocation workflow:
1. Retrieve a work request by ID
2. Validate user ownership/permissions
3. Resolve the model configuration from the engine registry
4. Send the original user goal to the selected model
5. Capture invocation metadata
6. Return a structured response
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.vash import WorkRequest, ModelConfiguration
from app.models.engine import EngineProfile, ProviderCredential
from app.repositories.vash import VashRepository
from app.services.engine_providers import get_provider, list_models
from app.services.engine_credentials import get_provider_secret, CredentialStoreError
from app.schemas.invocation import InvocationInput, InvocationOut, InvocationListItem

import httpx  # noqa: F401 - imported for module-level access in tests
import keyring  # noqa: F401 - imported for module-level access in tests


class InvocationError(Exception):
    """Base exception for invocation errors."""

    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class ModelNotFoundError(InvocationError):
    """Raised when the model configuration is not found."""


class PermissionError(InvocationError):
    """Raised when the user doesn't have access to the work request."""


class ProviderError(InvocationError):
    """Raised when the provider connection fails."""


class ModelInvocationService:
    """Service that handles model invocation for work requests."""

    def __init__(self, db: Session) -> None:
        self.repository = VashRepository(db)

    def invoke_model(self, *, request_id: UUID, user_id: UUID, model_configuration_id: UUID | None = None) -> InvocationOut:
        """Invoke the configured model for a work request.

        Args:
            request_id: The work request ID to invoke the model for.
            user_id: The authenticated user making the invocation.
            model_configuration_id: Optional explicit model configuration ID to use.
                If not provided, resolves from engine profile for the user/project.

        Returns:
            InvocationOut: The structured invocation response.

        Raises:
            HTTPException: If the request is not found, user doesn't have access,
                or the model invocation fails.
        """
        start_time = time.time()

        # Step 1: Retrieve the work request
        work_request = self.repository.get_work_request(request_id)
        if not work_request:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Work request {request_id} not found",
            )

        # Step 2: Validate user has access to the project
        from app.models.project import Project

        project = (
            self.repository.db.query(Project)
            .filter(Project.id == work_request.project_id, Project.user_id == user_id)
            .first()
        )
        if not project:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied - you don't own the project for this request",
            )

        # Step 3: Retrieve the model configuration
        # Use explicit model_configuration_id if provided, otherwise resolve from engine profile
        if model_configuration_id:
            # Use the explicitly provided model configuration
            model_configuration = db.get(ModelConfiguration, model_configuration_id)
            if not model_configuration:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Model configuration {model_configuration_id} not found",
                )
        else:
            # Resolve from engine profile for the user/project
            model_configuration = self._resolve_model_configuration(
                work_request=work_request,
                user_id=user_id,
            )
            if not model_configuration:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No model configuration found for this work request",
                )

        # Step 4: Resolve provider and model configuration
        provider_id = model_configuration.provider_key
        model_key = model_configuration.model_key
        model_version = model_configuration.model_version

        provider = get_provider(provider_id)
        if not provider:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Provider {provider_id} not found in catalog",
            )

        # Step 5: Get API credential if required
        api_key = None
        if provider["requires_api_key"]:
            # Look for credential associated with the user/project
            credential = (
                self.repository.db.query(ProviderCredential)
                .filter(
                    ProviderCredential.user_id == user_id,
                    ProviderCredential.provider_id == provider_id,
                )
                .first()
            )
            if credential:
                try:
                    api_key = get_provider_secret(credential.credential_ref)
                except CredentialStoreError:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Provider credential unavailable in secure storage",
                    )

        # Step 6: Send the original user goal to the selected model
        invocation_id = uuid4()
        execution_duration_ms = None
        response_text = None
        input_token_count = None
        output_token_count = None
        total_token_count = None
        error_code = None
        error_message = None

        try:
            execution_start = time.time()
            response_text = self._send_to_gemini(
                provider=provider,
                model_key=model_key,
                model_version=model_version,
                api_key=api_key,
                user_goal=work_request.original_request,
            )
            execution_duration_ms = int((time.time() - execution_start) * 1000)

            # Step 7: Token counts may be available from the response
            # For Gemini API, we try to extract token usage if provided
            if response_text is not None:
                # Token counts are optional - may not be available
                pass

        except HTTPException:
            raise
        except Exception as exc:
            # Capture provider error information
            error_code = type(exc).__name__
            error_message = str(exc)
            response_text = None
            execution_duration_ms = int((time.time() - start_time) * 1000)

        # Step 8: Build and return the structured response
        total_token_count = input_token_count + output_token_count if input_token_count and output_token_count else None

        return InvocationOut(
            model_config_id=model_configuration.model_configuration_id,
            provider_id=provider_id,
            model_id=model_key,
            invocation_id=invocation_id,
            work_request_id=request_id,
            status="succeeded" if response_text is not None else "failed",
            response_text=response_text,
            input_token_count=input_token_count,
            output_token_count=output_token_count,
            total_token_count=total_token_count,
            execution_duration_ms=execution_duration_ms,
            error_code=error_code,
            error_message=error_message,
            created_at=datetime.now(timezone.utc),
        )

    def _resolve_model_configuration(
        self, *, work_request: WorkRequest, user_id: UUID
    ) -> ModelConfiguration | None:
        """Resolve the model configuration for a work request.

        In the current schema, model configurations are linked through
        engine profiles and project configurations. This method looks up
        the appropriate configuration based on the work request's project.

        Args:
            work_request: The work request to find a model for.
            user_id: The authenticated user.

        Returns:
            The model configuration if found, None otherwise.
        """
        # Look up engine profiles for this project/user
        from app.models.engine import EngineProfile

        # Try project-scoped profile first
        profile = (
            self.repository.db.query(EngineProfile)
            .filter(
                EngineProfile.user_id == user_id,
                EngineProfile.project_id == work_request.project_id,
                EngineProfile.scope == "project",
            )
            .first()
        )

        if not profile:
            # Try user-scoped profile
            profile = (
                self.repository.db.query(EngineProfile)
                .filter(
                    EngineProfile.user_id == user_id,
                    EngineProfile.project_id.is_(None),
                    EngineProfile.scope == "user",
                )
                .first()
            )

        if not profile:
            return None

        # Look up the model configuration associated with this profile
        from app.models.vash import ModelConfiguration as MC

        model_config = (
            self.repository.db.query(MC)
            .filter(
                MC.profile_scope_id == profile.profile_scope_id,
                MC.execution_kind == "hosted",
                MC.provider_key == profile.provider_id,
                MC.model_key == profile.model_id,
            )
            .first()
        )

        return model_config

    def _send_to_gemini(
        self,
        *,
        provider: dict,
        model_key: str,
        model_version: str | None,
        api_key: str | None,
        user_goal: str,
    ) -> str | None:
        """Send a user goal to the Gemini model and return the response.

        Uses the existing engine connection infrastructure.

        Args:
            provider: The provider catalog entry.
            model_key: The model identifier (e.g., "Gemini 2.5 Pro").
            model_version: Optional model version.
            api_key: The API key for authentication.
            user_goal: The user's original development goal.

        Returns:
            The model's response text, or None if the call fails.
        """
        import httpx

        # Build the API endpoint
        # Gemini API: https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent
        base_url = provider.get("default_base_url", "https://generativelanguage.googleapis.com/v1beta")

        # Construct the model name
        model_name = model_key
        if model_version:
            model_name = f"{model_name}{model_version}"

        endpoint = f"{base_url}/models/{model_name}:generateContent?key={api_key}" if api_key else f"{base_url}/models/{model_name}:generateContent"

        # Prepare the request payload for Gemini
        # Gemini expects: {"contents": [{"role": "user", "parts": [{"text": "..."}]}]}
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_goal}],
                }
            ]
        }

        headers = {
            "Content-Type": "application/json",
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(
                    endpoint,
                    json=payload,
                    headers=headers,
                )

                if 200 <= response.status_code < 300:
                    # Parse Gemini response
                    result = response.json()
                    # Gemini response structure: {"candidates": [{"content": {"parts": [{"text": "..."}]}]}}
                    candidates = result.get("candidates", [])
                    if candidates and len(candidates) > 0:
                        content = candidates[0].get("content", {})
                        parts = content.get("parts", [])
                        if parts and len(parts) > 0:
                            return parts[0].get("text")

                    # Fallback: return raw response
                    return str(result)

                # Handle specific error status codes
                if response.status_code == 401:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid API key for Gemini provider",
                    )
                elif response.status_code == 429:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Gemini API rate limit exceeded",
                    )
                elif response.status_code == 403:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Access denied to Gemini model",
                    )
                else:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail=f"Gemini API returned status {response.status_code}",
                    )

        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Failed to communicate with Gemini API: {str(exc)}",
            )


def get_model_invocation_service() -> ModelInvocationService:
    """Dependency function for FastAPI injection.

    Returns:
        ModelInvocationService instance.
    """
    from app.database.session import get_db
    from app.services.invocation_service import ModelInvocationService
    db = get_db()
    return ModelInvocationService(db)


