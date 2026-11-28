"""Project agent and skill selection endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.api.auth import get_current_user
from app.models.project import User
from app.schemas.selections import (
    SelectionReplaceRequest,
    SelectionResponse,
)
from app.services.selection_service import (
    SelectionService,
    SelectionVersionConflict,
    get_selection_service,
)


router = APIRouter()


def _version_conflict(exc: SelectionVersionConflict):
    raise HTTPException(
        status_code=409,
        detail={
            "message": str(exc),
            "current_version": exc.current_version,
        },
    )


@router.get(
    "/{project_id}/selections/agents",
    response_model=SelectionResponse,
)
def get_agent_selections(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    service: SelectionService = Depends(get_selection_service),
):
    """Get the selected agents for a project."""

    return service.get_selections(
        project_id,
        current_user.id,
        "agents",
    )


@router.put(
    "/{project_id}/selections/agents",
    response_model=SelectionResponse,
)
def replace_agent_selections(
    project_id: UUID,
    request: SelectionReplaceRequest,
    current_user: User = Depends(get_current_user),
    service: SelectionService = Depends(get_selection_service),
):
    """Replace the complete agent selection set."""

    try:
        return service.replace_selections(
            project_id,
            current_user.id,
            "agents",
            request.item_ids,
            request.expected_version,
        )
    except SelectionVersionConflict as exc:
        _version_conflict(exc)


@router.get(
    "/{project_id}/selections/skills",
    response_model=SelectionResponse,
)
def get_skill_selections(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    service: SelectionService = Depends(get_selection_service),
):
    """Get the selected skills for a project."""

    return service.get_selections(
        project_id,
        current_user.id,
        "skills",
    )


@router.put(
    "/{project_id}/selections/skills",
    response_model=SelectionResponse,
)
def replace_skill_selections(
    project_id: UUID,
    request: SelectionReplaceRequest,
    current_user: User = Depends(get_current_user),
    service: SelectionService = Depends(get_selection_service),
):
    """Replace the complete skill selection set."""

    try:
        return service.replace_selections(
            project_id,
            current_user.id,
            "skills",
            request.item_ids,
            request.expected_version,
        )
    except SelectionVersionConflict as exc:
        _version_conflict(exc)