from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services.discovery_service import LibraryNotReadyError
from app.api.auth import get_current_user
from app.models.project import User
from app.schemas.validation import ConfigurationValidationResponse
from app.services.validation_service import (
    ConfigurationValidationService,
    ProjectNotFoundError,
)


router = APIRouter()

validation_service = ConfigurationValidationService()


@router.get(
    "/{project_id}/configuration/validation",
    response_model=ConfigurationValidationResponse,
)
def validate_project_configuration(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return validation_service.validate(
            db=db,
            user_id=current_user.id,
            project_id=project_id,
        )

    except ProjectNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )
    except LibraryNotReadyError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )