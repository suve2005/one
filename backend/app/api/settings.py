"""API endpoints for toolkit path configuration and settings."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.config import settings
from app.services.library_service import get_library_service
from app.config.toolkit_config import (
    get_toolkit_path,
    set_toolkit_path,
    reset_toolkit_path,
    get_library_path_from_config,
)


router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("/toolkit-location", response_model=str)
def get_toolkit_location(
    db: Session = Depends(get_db),
):
    """Get the configured toolkit path.

    Returns the currently configured toolkit checkout path.
    If no path is explicitly configured, the platform default is returned.

    Returns:
        Absolute path string to the toolkit checkout.
    """
    path = get_toolkit_path()
    return path


@router.post("/toolkit-location", response_model=dict)
def set_toolkit_location(
    new_path: str,
    db: Session = Depends(get_db),
):
    """Set a new toolkit path with validation.

    Validates that the new path:
    - Exists as a directory
    - Contains a valid git repository
    - Has the expected origin (personal-agent-toolkit)

    On success, the path is persisted in the local configuration file.

    Args:
        new_path: Absolute path to the toolkit checkout.

    Returns:
        Dictionary with success status and message.
    """
    success = set_toolkit_path(new_path)
    if not success:
        raise HTTPException(
            status_code=400,
            detail="Invalid toolkit path. Must be a valid directory with the expected git origin.",
        )

    # Return updated status
    current_path = get_toolkit_path()
    library_service = get_library_service(db)
    status = library_service.get_status()

    return {
        "success": True,
        "message": "Toolkit path set successfully",
        "toolkit_path": current_path,
        "library_status": status,
    }


@router.post("/toolkit-location/reset", response_model=dict)
def reset_toolkit_location(
    db: Session = Depends(get_db),
):
    """Reset the toolkit path to the platform default.

    Removes the configuration file so the default path will be used
    on next lookup.

    Returns:
        Dictionary with success status and message.
    """
    reset_toolkit_path()

    # Return to default path
    default_path = get_toolkit_path()
    library_service = get_library_service(db)
    status = library_service.get_status()

    return {
        "success": True,
        "message": "Toolkit path reset to platform default",
        "toolkit_path": default_path,
        "library_status": status,
    }