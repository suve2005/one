"""API endpoints for the shared toolkit library."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.auth import get_current_user
from app.models.project import User
from app.services.library_service import (
    LibraryOperationError,
    LibraryService,
    get_library_service,
)


router = APIRouter()


@router.get("/status")
def get_library_status(
    current_user: User = Depends(get_current_user),
    library_service: LibraryService = Depends(get_library_service),
):
    """Get toolkit initialization and synchronization status."""

    return library_service.get_status()


@router.post("/initialize")
def initialize_library(
    current_user: User = Depends(get_current_user),
    library_service: LibraryService = Depends(get_library_service),
):
    """Clone the toolkit on first use without pulling an existing checkout."""

    try:
        return library_service.initialize()
    except LibraryOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Toolkit library initialization failed",
        )


@router.post("/sync")
def sync_library(
    current_user: User = Depends(get_current_user),
    library_service: LibraryService = Depends(get_library_service),
):
    """Explicitly update the local toolkit checkout."""

    try:
        return library_service.sync()
    except LibraryOperationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Toolkit library synchronization failed",
        )