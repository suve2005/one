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

from dataclasses import dataclass
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, status
import httpx
from sqlalchemy.orm import Session

from app.core.config import get_gemini_api_key
from app.database.session import get_db
from app.models.engine import EngineProfile, ProjectEngineConfig
from app.models.project import Project
from app.models.vash import ModelConfiguration, WorkRequest
from app.repositories.vash import VashRepository
from app.schemas.invocation import InvocationOut
from app.services.engine_providers import get_provider, resolve_provider_model_id


@dataclass(frozen=True)
class _GeminiResponse:
    """Parsed response data returned by the Gemini generateContent API."""

    text: str | None
    input_token_count: int | None
    output_token_count: int | None
    total_token_count: int | None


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

    def get_authorized_work_request(
        self,
        *,
        request_id: UUID,
        user_id: UUID,
    ) -> WorkRequest:
        """Retrieve a work request and verify the user owns its project.

        Args:
            request_id: The work request ID to retrieve.
            user_id: The authenticated user ID to authorize.

        Returns:
            WorkRequest: The authorized work request record.

        Raises:
            HTTPException: 404 if the work request does not exist, 403 if the
                user does not own the project associated with the work request.
        """
        # Step 1: Retrieve the work request
        work_request = self.repository.get_work_request(request_id)
        if not work_request:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Work request {request_id} not found",
            )

        # Step 2: Validate user has access to the project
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

        return work_request

    def invoke_for_work_request(
        self,
        *,
        work_request: WorkRequest,
        user_id: UUID,
        request_id: UUID | None = None,
        model_configuration_id: UUID | None = None,
        prompt_text: str | None = None,
        system_instruction: str | None = None,
        response_mime_type: str | None = None,
        temperature: float | None = None,
    ) -> InvocationOut:
        """Invoke the configured model for an already-authorized work request.

        Args:
            work_request: The authorized work request record (never mutated).
            user_id: The authenticated user making the invocation.
            request_id: Optional explicit request ID to record on InvocationOut;
                defaults to ``work_request.request_id``.
            model_configuration_id: Optional explicit model configuration ID to use.
                If not provided, resolves from engine profile for the user/project.
            prompt_text: Optional prompt override; defaults to
                ``work_request.original_request``.
            system_instruction: Optional Gemini ``systemInstruction`` text.
            response_mime_type: Optional Gemini ``generationConfig.responseMimeType``.
            temperature: Optional Gemini ``generationConfig.temperature``.

        Returns:
            InvocationOut: The structured invocation response.

        Raises:
            HTTPException: If model configuration resolution fails or the model
                invocation fails.
        """
        effective_request_id = (
            request_id if request_id is not None else work_request.request_id
        )
        effective_prompt = (
            prompt_text if prompt_text is not None else work_request.original_request
        )

        # Step 3: Retrieve the model configuration
        # Use explicit model_configuration_id if provided, otherwise resolve from engine profile
        if model_configuration_id:
            model_configuration = self.repository.get_model_configuration(
                model_configuration_id
            )
            if not model_configuration:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Model configuration {model_configuration_id} not found",
                )
        else:
            model_configuration = self._resolve_model_configuration(
                work_request=work_request,
                user_id=user_id,
            )
            if not model_configuration:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No model configuration found for this work request",
                )

        if model_configuration.enabled is False:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Model configuration {model_configuration.model_configuration_id} "
                    "is disabled"
                ),
            )

        # Step 4: Resolve provider, enforce O0.2 scope guard, and resolve API model ID
        raw_provider_id = model_configuration.provider_key
        model_key = model_configuration.model_key
        raw_model_version = getattr(model_configuration, "model_version", None)
        model_version = raw_model_version if isinstance(raw_model_version, str) else None

        provider = get_provider(raw_provider_id)
        if not provider:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Provider {raw_provider_id} not found in catalog",
            )

        provider_id = provider["id"]

        if provider_id != "google-gemini":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Model invocation is not yet supported for provider '{provider_id}'",
            )

        resolved_model_id = resolve_provider_model_id(
            provider_id,
            model_key,
            model_version,
        )
        if resolved_model_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unsupported model '{model_key}' for provider '{provider_id}'",
            )

        # Step 5: Read Gemini API key exclusively from GEMINI_API_KEY (.env / environment)
        api_key = get_gemini_api_key()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "Gemini API key is not configured. "
                    "Set GEMINI_API_KEY in the environment or root .env file."
                ),
            )

        # Step 6: Send the prompt to the selected model
        invocation_id = uuid4()
        execution_start = time.time()
        gemini_response = self._send_to_gemini(
            provider=provider,
            resolved_model_id=resolved_model_id,
            api_key=api_key,
            user_goal=effective_prompt,
            system_instruction=system_instruction,
            response_mime_type=response_mime_type,
            temperature=temperature,
        )
        execution_duration_ms = int((time.time() - execution_start) * 1000)

        # Step 7: Extract text and token counts
        response_text = gemini_response.text
        input_token_count = gemini_response.input_token_count
        output_token_count = gemini_response.output_token_count
        if gemini_response.total_token_count is not None:
            total_token_count = gemini_response.total_token_count
        elif input_token_count is not None and output_token_count is not None:
            total_token_count = input_token_count + output_token_count
        else:
            total_token_count = None

        # Step 8: Build and return the structured response
        return InvocationOut(
            model_config_id=model_configuration.model_configuration_id,
            provider_id=provider_id,
            model_id=model_key,
            invocation_id=invocation_id,
            work_request_id=effective_request_id,
            status="succeeded" if response_text is not None else "failed",
            response_text=response_text,
            input_token_count=input_token_count,
            output_token_count=output_token_count,
            total_token_count=total_token_count,
            execution_duration_ms=execution_duration_ms,
            error_code=None,
            error_message=None,
            created_at=datetime.now(timezone.utc),
        )

    def invoke_model(
        self,
        *,
        request_id: UUID,
        user_id: UUID,
        model_configuration_id: UUID | None = None,
    ) -> InvocationOut:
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
        work_request = self.get_authorized_work_request(
            request_id=request_id,
            user_id=user_id,
        )
        return self.invoke_for_work_request(
            work_request=work_request,
            request_id=request_id,
            user_id=user_id,
            model_configuration_id=model_configuration_id,
        )

    def _resolve_model_configuration(
        self, *, work_request: WorkRequest, user_id: UUID
    ) -> ModelConfiguration | None:
        """Resolve the model configuration for a work request.

        Looks up the project's shared engine profile first, then falls back to
        a project-scoped profile and finally a user-scoped profile. Once a
        profile is resolved, matches an enabled ``ModelConfiguration`` by
        ``source_engine_profile_id`` first, then by scope/provider/model.

        Args:
            work_request: The work request to find a model for.
            user_id: The authenticated user.

        Returns:
            The model configuration if found, None otherwise.
        """
        profile: EngineProfile | None = None

        project_config = (
            self.repository.db.query(ProjectEngineConfig)
            .filter(ProjectEngineConfig.project_id == work_request.project_id)
            .first()
        )
        if project_config and project_config.shared_profile_id:
            profile = (
                self.repository.db.query(EngineProfile)
                .filter(
                    EngineProfile.id == project_config.shared_profile_id,
                    EngineProfile.user_id == user_id,
                )
                .first()
            )

        if not profile:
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

        model_config = (
            self.repository.db.query(ModelConfiguration)
            .filter(
                ModelConfiguration.source_engine_profile_id == profile.id,
                ModelConfiguration.enabled.is_(True),
            )
            .first()
        )

        if model_config is None:
            model_config = (
                self.repository.db.query(ModelConfiguration)
                .filter(
                    ModelConfiguration.profile_scope_id == work_request.profile_scope_id,
                    ModelConfiguration.provider_key == profile.provider_id,
                    ModelConfiguration.model_key == profile.model_id,
                    ModelConfiguration.enabled.is_(True),
                )
                .first()
            )

        return model_config

    def _send_to_gemini(
        self,
        *,
        provider: dict,
        resolved_model_id: str,
        api_key: str,
        user_goal: str,
        system_instruction: str | None = None,
        response_mime_type: str | None = None,
        temperature: float | None = None,
    ) -> _GeminiResponse:
        """Send a user goal to the Gemini generateContent API.

        Args:
            provider: The provider catalog entry.
            resolved_model_id: Validated Gemini API model ID (e.g., "gemini-2.5-flash").
            api_key: The API key for authentication via x-goog-api-key header.
            user_goal: The user prompt text sent as the user content part.
            system_instruction: Optional Gemini ``systemInstruction`` text.
            response_mime_type: Optional Gemini ``generationConfig.responseMimeType``.
            temperature: Optional Gemini ``generationConfig.temperature``.

        Returns:
            _GeminiResponse: Extracted response text and optional token counts.
        """
        base_url = (
            provider.get("default_base_url")
            or "https://generativelanguage.googleapis.com/v1beta"
        )
        endpoint = f"{base_url.rstrip('/')}/models/{resolved_model_id}:generateContent"

        payload: dict[str, object] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": user_goal}],
                }
            ]
        }

        if system_instruction is not None:
            payload["systemInstruction"] = {
                "parts": [{"text": system_instruction}],
            }

        if response_mime_type is not None or temperature is not None:
            generation_config: dict[str, object] = {}
            if response_mime_type is not None:
                generation_config["responseMimeType"] = response_mime_type
            if temperature is not None:
                generation_config["temperature"] = temperature
            payload["generationConfig"] = generation_config

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }

        try:
            with httpx.Client(timeout=30.0, follow_redirects=False) as client:
                response = client.post(
                    endpoint,
                    json=payload,
                    headers=headers,
                )

                if 200 <= response.status_code < 300:
                    try:
                        result = response.json()
                    except ValueError:
                        raise HTTPException(
                            status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="Invalid JSON response from Gemini API",
                        )

                    if not isinstance(result, dict):
                        raise HTTPException(
                            status_code=status.HTTP_502_BAD_GATEWAY,
                            detail="Unexpected response structure from Gemini API",
                        )

                    text: str | None = None
                    candidates = result.get("candidates")
                    if isinstance(candidates, list) and candidates:
                        first_candidate = candidates[0]
                        if isinstance(first_candidate, dict):
                            content = first_candidate.get("content")
                            if isinstance(content, dict):
                                parts = content.get("parts")
                                if isinstance(parts, list):
                                    text_parts = [
                                        part["text"]
                                        for part in parts
                                        if isinstance(part, dict)
                                        and isinstance(part.get("text"), str)
                                    ]
                                    if text_parts:
                                        text = "".join(text_parts)

                    input_tokens: int | None = None
                    output_tokens: int | None = None
                    total_tokens: int | None = None
                    usage = result.get("usageMetadata")
                    if isinstance(usage, dict):
                        prompt_tokens = usage.get("promptTokenCount")
                        candidates_tokens = usage.get("candidatesTokenCount")
                        total_usage_tokens = usage.get("totalTokenCount")
                        if isinstance(prompt_tokens, int) and not isinstance(
                            prompt_tokens, bool
                        ):
                            input_tokens = prompt_tokens
                        if isinstance(candidates_tokens, int) and not isinstance(
                            candidates_tokens, bool
                        ):
                            output_tokens = candidates_tokens
                        if isinstance(total_usage_tokens, int) and not isinstance(
                            total_usage_tokens, bool
                        ):
                            total_tokens = total_usage_tokens

                    return _GeminiResponse(
                        text=text,
                        input_token_count=input_tokens,
                        output_token_count=output_tokens,
                        total_token_count=total_tokens,
                    )

                if response.status_code == 401:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail="Invalid API key for Gemini provider",
                    )
                if response.status_code == 403:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Access denied to Gemini model",
                    )
                if response.status_code == 429:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Gemini API rate limit exceeded",
                    )
                if response.status_code == 503:
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Gemini API temporarily unavailable",
                    )

                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Gemini API returned status {response.status_code}",
                )

        except HTTPException:
            raise
        except (httpx.TimeoutException, TimeoutError):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Gemini API request timed out",
            )
        except httpx.HTTPError:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to communicate with Gemini API",
            )
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Unexpected error communicating with Gemini API",
            )


def get_model_invocation_service(
    db: Session = Depends(get_db),
) -> ModelInvocationService:
    """Dependency function for FastAPI injection.

    Args:
        db: Database session injected by FastAPI.

    Returns:
        ModelInvocationService instance.
    """
    return ModelInvocationService(db)



