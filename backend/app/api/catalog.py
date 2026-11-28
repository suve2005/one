"""Read-only agent and skill catalog endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.auth import get_current_user
from app.models.project import User
from app.schemas.catalog import (
    CatalogListResponse,
    CatalogItemDetail,
    SkillDomainResponse,
    CatalogDiagnosticsResponse,
)
from app.services.discovery_service import (
    DiscoveryService,
    LibraryNotReadyError,
    CatalogItemNotFoundError,
)


router = APIRouter()


def _handle_library_error(exc: Exception):
    if isinstance(exc, CatalogItemNotFoundError):
        raise HTTPException(status_code=404, detail=str(exc))

    if isinstance(exc, LibraryNotReadyError):
        raise HTTPException(status_code=409, detail=str(exc))

    raise HTTPException(
        status_code=500,
        detail="Toolkit catalog operation failed",
    )


@router.get("/agents", response_model=CatalogListResponse)
def list_agents(
    current_user: User = Depends(get_current_user),
):
    """List canonical toolkit agents."""

    try:
        return DiscoveryService().list_agents()
    except (LibraryNotReadyError, CatalogItemNotFoundError) as exc:
        _handle_library_error(exc)


@router.get("/agents/{agent_id:path}", response_model=CatalogItemDetail)
def get_agent(
    agent_id: str,
    current_user: User = Depends(get_current_user),
):
    """Get an agent definition and its extracted Markdown sections."""

    try:
        return DiscoveryService().get_agent(agent_id)
    except (LibraryNotReadyError, CatalogItemNotFoundError) as exc:
        _handle_library_error(exc)


@router.get("/skills", response_model=CatalogListResponse)
def list_skills(
    domain: str | None = Query(None),
    current_user: User = Depends(get_current_user),
):
    """List canonical toolkit skills, optionally filtered by domain."""

    try:
        return DiscoveryService().list_skills(domain)
    except (LibraryNotReadyError, CatalogItemNotFoundError) as exc:
        _handle_library_error(exc)


@router.get("/skills/domains", response_model=SkillDomainResponse)
def list_skill_domains(
    current_user: User = Depends(get_current_user),
):
    """List toolkit skill domains, including currently empty domains."""

    try:
        return DiscoveryService().list_domains()
    except (LibraryNotReadyError, CatalogItemNotFoundError) as exc:
        _handle_library_error(exc)


@router.get("/skills/{skill_id:path}", response_model=CatalogItemDetail)
def get_skill(
    skill_id: str,
    current_user: User = Depends(get_current_user),
):
    """Get skill metadata and Markdown instructions."""

    try:
        return DiscoveryService().get_skill(skill_id)
    except (LibraryNotReadyError, CatalogItemNotFoundError) as exc:
        _handle_library_error(exc)


@router.get("/catalog/diagnostics", response_model=CatalogDiagnosticsResponse)
def get_catalog_diagnostics(
    current_user: User = Depends(get_current_user),
):
    """Return diagnostics for malformed or unreadable catalog definitions."""

    try:
        return DiscoveryService().get_diagnostics()
    except (LibraryNotReadyError, CatalogItemNotFoundError) as exc:
        _handle_library_error(exc)