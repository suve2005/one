"""Request Handler API endpoints.

Endpoints for receiving and validating user development goals.
"""

from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.project import User, Project
from app.schemas.request import RequestIn, RequestOut
from app.services.request_service import RequestHandlerService, get_request_handler_service
from app.api.auth import get_current_user


router = APIRouter(prefix="/request", tags=["request"])


@router.post(
    "/",
    response_model=RequestOut,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a development goal as a work request",
)
async def submit_request(
    request_in: RequestIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: RequestHandlerService = Depends(get_request_handler_service),
) -> RequestOut:
    """Submit a development goal as a work request.

    Receives a user's development goal, validates the input, verifies project
    ownership, and persists the request to the database.

    The request handler does NOT invoke AI models or initiate execution - it only
    validates and persists the work request for subsequent Orchestrator processing.

    Args:
        request_in: The validated request input containing title, original_request,
            input_mode, and project_id.
        current_user: The authenticated user making the request.
        db: Database session.
        service: The request handler service.

    Returns:
        RequestOut: The persisted request with generated ID and status.
    """
    # The project_id must belong to the authenticated user
    project = (
        db.query(Project)
        .filter(Project.id == request_in.project_id, Project.user_id == current_user.id)
        .first()
    )
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found or you don't have access to it",
        )

    return service.submit_request(
        title=request_in.title,
        original_request=request_in.original_request,
        input_mode=request_in.input_mode,
        project_id=request_in.project_id,
        user_id=current_user.id,
    )


@router.get(
    "/{request_id}",
    response_model=RequestOut,
    summary="Get a work request by ID",
)
async def get_request(
    request_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: RequestHandlerService = Depends(get_request_handler_service),
) -> RequestOut:
    """Get a work request by its ID.

    Retrieves a previously submitted work request. The user can only access
    requests associated with their own projects.

    Args:
        request_id: The UUID of the work request to retrieve.
        current_user: The authenticated user making the request.
        db: Database session.
        service: The request handler service.

    Returns:
        RequestOut: The work request details.

    Raises:
        HTTPException: If the request is not found or the user doesn't have access.
    """
    # Check that the project associated with this request belongs to the user
    work_request = service.get_request(request_id)
    if not work_request:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Work request not found",
        )

    # Verify user has access to the project
    project = (
        db.query(Project)
        .filter(Project.id == work_request.project_id, Project.user_id == current_user.id)
        .first()
    )
    if not project:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied - you don't own the project for this request",
        )

    return work_request


@router.get(
    "/",
    response_model=list[RequestOut],
    summary="List work requests for a project",
)
async def list_requests(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    service: RequestHandlerService = Depends(get_request_handler_service),
) -> list[RequestOut]:
    """List work requests for a project.

    Retrieves all work requests associated with a project. The user can only
    access requests for their own projects.

    Args:
        project_id: The UUID of the project to list requests for.
        current_user: The authenticated user making the request.
        db: Database session.
        service: The request handler service.

    Returns:
        list[RequestOut]: List of work requests for the project.

    Raises:
        HTTPException: If the user doesn't have access to the project.
    """
    # Verify user has access to the project
    project = (
        db.query(Project)
        .filter(Project.id == project_id, Project.user_id == current_user.id)
        .first()
    )
    if not project:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied - you don't own this project",
        )

    return service.list_requests(project_id)


def get_request_handler_service(db: Session = Depends(get_db)) -> RequestHandlerService:
    """Dependency provider for RequestHandlerService."""
    return RequestHandlerService(db)