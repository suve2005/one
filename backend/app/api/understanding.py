"""Initial Request Understanding API endpoints (O0.3).

Endpoints for interpreting existing work requests and optional caller-supplied
context into a validated structured understanding response.
"""

from uuid import UUID

from fastapi import APIRouter, Body, Depends, status

from app.api.auth import get_current_user
from app.models.project import User
from app.schemas.understanding import UnderstandingInput, UnderstandingOut
from app.services.understanding_service import (
    RequestUnderstandingService,
    get_request_understanding_service,
)


router = APIRouter(prefix="/request", tags=["request-understanding"])


@router.post(
    "/{request_id}/understand",
    response_model=UnderstandingOut,
    status_code=status.HTTP_200_OK,
    summary="Understand an existing work request",
)
def understand_request(
    request_id: UUID,
    understanding_input: UnderstandingInput | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    service: RequestUnderstandingService = Depends(get_request_understanding_service),
) -> UnderstandingOut:
    """Interpret an existing work request into a structured understanding.

    Stateless and read-only: authorizes the user's ownership of the work
    request's project, builds a nonce-delimited understanding prompt from the
    work request and optional caller-supplied context, invokes Gemini in JSON
    mode via ``ModelInvocationService``, and validates the structured response.

    Supports both an empty HTTP request body and ``{}`` (defaulting to
    ``context_type="initial_idea"`` and resolving the model configuration from
    the engine profile).

    Args:
        request_id: The UUID of the existing work request to analyze.
        understanding_input: Optional context and model configuration payload.
        current_user: The authenticated user requesting the analysis.
        service: The request understanding service.

    Returns:
        UnderstandingOut: Validated structured understanding with invocation
        metadata.

    Raises:
        HTTPException: If the request is not found, the user lacks access, the
            provider invocation fails, or the model returns invalid structured
            output.
    """
    return service.understand_request(
        request_id=request_id,
        user_id=current_user.id,
        understanding_input=understanding_input,
    )
