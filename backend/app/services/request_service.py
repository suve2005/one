"""Request Handler service for receiving and validating user development goals.

This service is the entry point for the Orchestrator's Request Handler component.
It receives a development goal from the user through the backend API, validates
the input, and makes it available to the Orchestrator for subsequent processing.

The request handler does NOT invoke AI models or initiate execution - it only
validates and persists the work request.
"""

from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.vash import WorkRequest
from app.repositories.vash import VashRepository
from app.schemas.request import RequestIn, RequestOut


class RequestHandlerService:
    """Service that handles incoming development goal requests."""

    def __init__(self, db: Session) -> None:
        self.repository = VashRepository(db)

    def submit_request(
        self,
        *,
        title: str,
        original_request: str,
        input_mode: str,
        project_id: UUID,
        user_id: UUID | None = None,
    ) -> RequestOut:
        """Submit a new development goal as a work request.

        Args:
            title: A short title/summary of the development goal.
            original_request: The full development goal description.
            input_mode: The mode of request input ('provided_plan', 'outcome', 'hybrid').
            project_id: The ID of the project this request belongs to.
            user_id: The ID of the authenticated user submitting the request.

        Returns:
            RequestOut: The persisted request with generated ID.

        Raises:
            HTTPException: If the input is invalid or the project is not found.
        """
        # Validate input_mode
        valid_modes = {"provided_plan", "outcome", "hybrid"}
        if input_mode not in valid_modes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"input_mode must be one of {valid_modes}",
            )

        # Check that the project exists and belongs to the user (if user_id provided)
        if user_id is not None:
            from app.models.project import Project

            project = (
                self.repository.db.query(Project)
                .filter(Project.id == project_id, Project.user_id == user_id)
                .first()
            )
            if not project:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Project not found or you don't have access to it",
                )
        else:
            # If no user_id, just check project exists
            from app.models.project import Project

            project = self.repository.db.query(Project).filter(Project.id == project_id).first()
            if not project:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Project not found",
                )

        # Create the work request
        work_request = WorkRequest(
            title=title,
            original_request=original_request,
            input_mode=input_mode,
            project_id=project_id,
            user_id=user_id,
            status="created",
        )

        persisted_request = self.repository.add_work_request(work_request)

        return RequestOut(
            request_id=persisted_request.request_id,
            title=persisted_request.title,
            original_request=persisted_request.original_request,
            input_mode=persisted_request.input_mode,
            status=persisted_request.status,
            project_id=persisted_request.project_id,
            user_id=persisted_request.user_id,
            created_at=persisted_request.created_at.isoformat() if persisted_request.created_at else "",
        )

    def get_request(self, request_id: UUID) -> RequestOut | None:
        """Get a work request by its ID."""
        work_request = self.repository.get_work_request(request_id)
        if not work_request:
            return None

        return RequestOut(
            request_id=work_request.request_id,
            title=work_request.title,
            original_request=work_request.original_request,
            input_mode=work_request.input_mode,
            status=work_request.status,
            project_id=work_request.project_id,
            user_id=work_request.user_id,
            created_at=work_request.created_at.isoformat() if work_request.created_at else "",
        )

    def list_requests(self, project_id: UUID) -> list[RequestOut]:
        """List all work requests for a project."""
        requests = self.repository.list_work_requests(project_id)
        return [
            RequestOut(
                request_id=req.request_id,
                title=req.title,
                original_request=req.original_request,
                input_mode=req.input_mode,
                status=req.status,
                project_id=req.project_id,
                user_id=req.user_id,
                created_at=req.created_at.isoformat() if req.created_at else "",
            )
            for req in requests
        ]


def get_request_handler_service(db: Session = None) -> RequestHandlerService:
    """Dependency provider for RequestHandlerService.

    Args:
        db: Database session (injected by FastAPI dependency).

    Returns:
        RequestHandlerService instance.
    """
    if db is None:
        from app.database.session import get_db
        db = get_db()
    return RequestHandlerService(db)