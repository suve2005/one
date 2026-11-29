"""Agent Discovery & Selection API Endpoints."""

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user, get_authorized_project
from app.schemas.agents import (
    AgentBase,
    AgentListResponse,
    AgentDetail,
    AgentSelectionCreate,
    AgentSelectionUpdate,
    AgentSelectionOut,
    ProjectAgentConfig,
    ValidationResult,
    ValidationIssue,
)
from app.schemas.validation import (
    ConfigurationValidationRequest,
)
from app.services.agent_service import AgentService, get_agent_service
from app.services.library_service import LibraryService


router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get("/", response_model=AgentListResponse)
async def list_agents(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all available agents from the centralized library. Requires authentication."""
    service = AgentService(db=db, library_service=LibraryService(db))
    agents = service.discover_agents()
    total = len(agents)

    return AgentListResponse(
        agents=agents,
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/{agent_id}", response_model=AgentDetail)
async def get_agent(
    agent_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get detailed information for a specific agent. Requires authentication."""
    service = AgentService(db=db, library_service=LibraryService(db))
    agent = service.get_agent(agent_id)

    if not agent:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")

    return agent


@router.get("/check-library", status_code=200)
async def check_library_status(
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Check the status of the centralized library. Requires authentication."""
    library_service = LibraryService(db)
    status = library_service.get_status()
    return status


def _get_authorized_project_for_agent(
    project_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Dependency that validates project ownership for agent endpoints."""
    return get_authorized_project(project_id=project_id, current_user=current_user, db=db)


@router.post("/select", response_model=AgentSelectionOut)
async def select_agent(
    project_id: str,
    selection: AgentSelectionCreate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Select an agent for a project. Requires authentication and project ownership."""
    # Verify project access
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = AgentService(db=db, library_service=LibraryService(db))
    return service.add_agent_selection(project_id, selection)


@router.post("/select/all/{project_id}", status_code=200)
async def select_all_agents(
    project_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Select all available agents for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = AgentService(db=db, library_service=LibraryService(db))
    result = service.select_all_agents(project_id)
    return {"selected_count": result["selected_count"]}


@router.post("/update", response_model=AgentSelectionOut)
async def update_agent_selection(
    project_id: str,
    agent_id: str,
    update: AgentSelectionUpdate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update an agent selection for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = AgentService(db=db, library_service=LibraryService(db))
    return service.update_agent_selection(project_id, agent_id, update)


@router.delete("/{agent_id}", status_code=204)
async def remove_agent_selection(
    project_id: str,
    agent_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove an agent selection from a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = AgentService(db=db, library_service=LibraryService(db))
    service.remove_agent_selection(project_id, agent_id)


@router.get("/project/{project_id}", response_model=ProjectAgentConfig)
async def get_project_agent_config(
    project_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get agent configuration for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = AgentService(db=db, library_service=LibraryService(db))
    selected = service.get_project_agent_selections(project_id)
    all_agents = service.discover_agents()

    selected_outs = [
        AgentSelectionOut(
            id=s.id,
            project_id=s.project_id,
            agent_id=s.agent_id,
            sort_order=s.sort_order,
            created_at=s.created_at,
        )
        for s in selected
    ]

    return ProjectAgentConfig(
        project_id=project_id,
        selected_agents=selected_outs,
        available_agents=all_agents,
    )


@router.post("/validate", response_model=ValidationResult)
async def validate_agent_configuration(
    request: ConfigurationValidationRequest,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Validate agent selections for a project. Requires authentication and project ownership."""
    # Verify project access
    project = get_authorized_project(project_id=request.project_id, current_user=current_user, db=db)
    service = AgentService(db=db, library_service=LibraryService(db))

    # Get current selections
    selections = service.get_project_agent_selections(request.project_id)
    selected_ids = [s.agent_id for s in selections]
    available_agents = service.discover_agents()

    issues = []
    missing_deps = []

    # Check for duplicate selections
    if len(selected_ids) != len(set(selected_ids)):
        issues.append(
            ValidationIssue(
                severity="error",
                code="DUPLICATE_SELECTION",
                message="Duplicate agent selections detected",
                suggestion="Ensure each agent is selected only once",
            )
        )

    # Check that all selected agents exist in library
    for agent_id in selected_ids:
        agent = next((a for a in available_agents if a.id == agent_id), None)
        if not agent:
            missing_deps.append(agent_id)
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="AGENT_NOT_FOUND",
                    message=f"Agent '{agent_id}' not found in library",
                    suggestion="Agent may have been removed from the library",
                )
            )

    # Report unresolved dependencies (simple check)
    for agent_id in selected_ids:
        agent = next((a for a in available_agents if a.id == agent_id), None)
        if agent and agent.objectives:
            issues.append(
                ValidationIssue(
                    severity="info",
                    code="SELECTION_MADE",
                    message=f"Agent '{agent_id}' selected - review objectives for context",
                    suggestion="Consider adding agent objectives to project requirements",
                )
            )

    return ValidationResult(
        is_valid=len(issues) == 0,
        issues=issues,
        missing_dependencies=missing_deps,
    )


@router.post("/dependencies/check", response_model=ValidationResult)
async def check_dependencies(
    request: ConfigurationValidationRequest,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Check dependencies for agent selections. Requires authentication and project ownership."""
    # Verify project access
    project = get_authorized_project(project_id=request.project_id, current_user=current_user, db=db)
    service = AgentService(db=db, library_service=LibraryService(db))

    # Get current selections
    selections = service.get_project_agent_selections(request.project_id)
    selected_ids = [s.agent_id for s in selections]
    available_agents = service.discover_agents()

    issues = []
    missing_deps = []

    # Check that all selected agents exist in library
    for agent_id in selected_ids:
        agent = next((a for a in available_agents if a.id == agent_id), None)
        if not agent:
            missing_deps.append(agent_id)
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="AGENT_NOT_FOUND",
                    message=f"Agent '{agent_id}' not found in library",
                    suggestion="Agent may have been removed from the library",
                )
            )

    return ValidationResult(
        is_valid=len(issues) == 0,
        issues=issues,
        missing_dependencies=missing_deps,
    )