"""Skill Discovery & Selection API Endpoints."""

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user, get_authorized_project
from app.schemas.skills import (
    SkillBase,
    SkillListResponse,
    SkillDetail,
    SkillSelectionCreate,
    SkillSelectionUpdate,
    SkillSelectionOut,
    ProjectSkillConfig,
    ValidationResult,
    DomainListResponse,
)
from app.schemas.validation import (
    ConfigurationValidationRequest,
    ValidationIssue,
)
from app.services.skill_service import SkillService, get_skill_service
from app.services.library_service import LibraryService


router = APIRouter(prefix="/api/skills", tags=["skills"])


@router.get("/", response_model=SkillListResponse)
async def list_skills(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    domain: Optional[str] = Query(None, description="Filter by domain"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all available skills from the centralized library. Requires authentication."""
    service = SkillService(db=db, library_service=LibraryService(db))
    skills = service.discover_skills(domain=domain)
    total = len(skills)

    return SkillListResponse(
        skills=skills,
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/domains", response_model=DomainListResponse)
async def list_skill_domains(
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List available skill domains. Requires authentication."""
    service = SkillService(db=db, library_service=LibraryService(db))
    domains = service.get_domains()

    return DomainListResponse(domains=sorted(domains))


@router.get("/{skill_id}", response_model=SkillDetail)
async def get_skill(
    skill_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get detailed information for a specific skill. Requires authentication."""
    service = SkillService(db=db, library_service=LibraryService(db))
    skill = service.get_skill(skill_id)

    if not skill:
        raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")

    return skill


@router.get("/check-library", status_code=200)
async def check_skill_library_status(
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Check the status of the centralized library for skills. Requires authentication."""
    library_service = LibraryService(db)
    status = library_service.get_status()
    return status


def _get_authorized_project_for_skill(
    project_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Dependency that validates project ownership for skill endpoints."""
    return get_authorized_project(project_id=project_id, current_user=current_user, db=db)


@router.post("/select", response_model=SkillSelectionOut)
async def select_skill(
    project_id: str,
    selection: SkillSelectionCreate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Select a skill for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = SkillService(db=db, library_service=LibraryService(db))
    return service.add_skill_selection(project_id, selection)


@router.post("/select/all/{project_id}", status_code=200)
async def select_all_skills(
    project_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Select all available skills for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = SkillService(db=db, library_service=LibraryService(db))
    result = service.select_all_skills(project_id)
    return {"selected_count": result["selected_count"]}


@router.post("/update", response_model=SkillSelectionOut)
async def update_skill_selection(
    project_id: str,
    skill_id: str,
    update: SkillSelectionUpdate,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update a skill selection for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = SkillService(db=db, library_service=LibraryService(db))
    return service.update_skill_selection(project_id, skill_id, update)


@router.delete("/{skill_id}", status_code=204)
async def remove_skill_selection(
    project_id: str,
    skill_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove a skill selection from a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = SkillService(db=db, library_service=LibraryService(db))
    service.remove_skill_selection(project_id, skill_id)


@router.get("/project/{project_id}", response_model=ProjectSkillConfig)
async def get_project_skill_config(
    project_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get skill configuration for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=project_id, current_user=current_user, db=db)
    service = SkillService(db=db, library_service=LibraryService(db))
    selected = service.get_project_skill_selections(project_id)
    all_skills = service.discover_skills()

    selected_outs = [
        SkillSelectionOut(
            id=s.id,
            project_id=s.project_id,
            skill_id=s.skill_id,
            priority=s.priority,
            notes=s.notes,
            created_at=s.created_at,
        )
        for s in selected
    ]

    return ProjectSkillConfig(
        project_id=project_id,
        selected_skills=selected_outs,
        available_skills=all_skills,
    )


@router.post("/validate", response_model=ValidationResult)
async def validate_skill_configuration(
    request: ConfigurationValidationRequest,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Validate skill selections for a project. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=request.project_id, current_user=current_user, db=db)
    service = SkillService(db=db, library_service=LibraryService(db))

    # Get current selections
    selections = service.get_project_skill_selections(request.project_id)
    selected_ids = [s.skill_id for s in selections]
    available_skills = service.discover_skills()

    issues = []
    missing_deps = []

    # Check that all selected skills exist in library
    for skill_id in selected_ids:
        skill = next((s for s in available_skills if s.id == skill_id), None)
        if not skill:
            missing_deps.append(skill_id)
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="SKILL_NOT_FOUND",
                    message=f"Skill '{skill_id}' not found in library",
                    suggestion="Skill may have been removed from the library",
                )
            )

    # Check for unresolved dependencies
    dep_results = service.check_dependencies(selected_ids)
    for skill_id, missing in dep_results.items():
        if missing:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="UNRESOLVED_DEPENDENCY",
                    message=f"Missing dependencies for skill '{skill_id}': {', '.join(missing)}",
                    suggestion="Install missing dependencies or select alternative skills",
                )
            )
            missing_deps.append(skill_id)

    return ValidationResult(
        is_valid=len(issues) == 0,
        issues=issues,
        missing_dependencies=missing_deps,
    )


@router.post("/dependencies/check", response_model=ValidationResult)
async def check_skill_dependencies(
    request: ConfigurationValidationRequest,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Check dependencies for skill selections. Requires authentication and project ownership."""
    project = get_authorized_project(project_id=request.project_id, current_user=current_user, db=db)
    service = SkillService(db=db, library_service=LibraryService(db))

    # Get current selections
    selections = service.get_project_skill_selections(request.project_id)
    selected_ids = [s.skill_id for s in selections]

    issues = []
    missing_deps = []

    dep_results = service.check_dependencies(selected_ids)
    for skill_id, missing in dep_results.items():
        if missing:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="UNRESOLVED_DEPENDENCY",
                    message=f"Missing dependencies for skill '{skill_id}': {', '.join(missing)}",
                    suggestion="Install missing dependencies or select alternative skills",
                )
            )
            missing_deps.append(skill_id)

    return ValidationResult(
        is_valid=len(issues) == 0,
        issues=issues,
        missing_dependencies=missing_deps,
    )