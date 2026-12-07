"""Model Invocation API endpoints.

Endpoints for triggering model invocation on existing work requests.
"""

from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.database.session import get_db
from app.models.project import User
from app.services.invocation_service import (
    ModelInvocationService,
    get_model_invocation_service,
)
from app.schemas.invocation import InvocationInput, InvocationOut


router = APIRouter(prefix="/api", tags=["model-invocation"])


@router.post(
    "/{request_id}/invoke",
    response_model=InvocationOut,
    status_code=status.HTTP_200_OK,
    summary="Invoke model for a work request",
)
async def invoke_model(
    request_id: UUID,
    invocation_input: InvocationInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: ModelInvocationService = Depends(get_model_invocation_service),
) -> InvocationOut:  # type: ignore
    """Invoke the configured AI model for an existing work request.

    Retrieves the work request, validates user ownership, resolves the
    model configuration from the engine registry, sends the original
    user goal to the selected model, and returns the model response
    with invocation metadata.

    Conceptual flow:
        WorkRequest → Model Configuration → Provider Adapter → Gemini API → Model Response

    Args:
        request_id: The UUID of the work request to invoke the model for.
        invocation_input: The model configuration to use for invocation.
        current_user: The authenticated user making the invocation.
        db: Database session.
        service: The model invocation service.

    Returns:
        InvocationOut: The structured invocation response containing
        the model's response and metadata.

    Raises:
        HTTPException: If the request is not found, the user doesn't have
            access, or the model invocation fails.
    """
    return service.invoke_model(
        request_id=request_id,
        user_id=current_user.id,
        model_configuration_id=invocation_input.model_configuration_id,
    )