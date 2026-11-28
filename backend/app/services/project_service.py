"""Project service for managing local projects."""

from typing import List, Optional
from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project
from app.schemas.projects import ProjectCreate, ProjectUpdate, ProjectOut
from app.database.session import get_db


class ProjectService:
    """Service for project management operations."""

    def __init__(self, db: Session):
        self.db = db

    def get_project(self, project_id: int) -> Optional[Project]:
        """Get a project by ID."""
        return self.db.query(Project).filter(Project.id == project_id).first()

    def get_project_by_uuid(self, uuid: str) -> Optional[Project]:
        """Get a project by UUID."""
        return (
            self.db.query(Project)
            .filter(Project.uuid == uuid, Project.deleted_at.is_(None))
            .first()
        )

    def get_project_by_github_id(self, github_repo_id: int) -> Optional[Project]:
        """Get a project by GitHub repository ID."""
        return (
            self.db.query(Project)
            .filter(Project.github_repo_id == github_repo_id, Project.deleted_at.is_(None))
            .first()
        )

    def get_project_by_local_path(self, local_path: str) -> Optional[Project]:
        """Get a project by local filesystem path."""
        return (
            self.db.query(Project)
            .filter(Project.local_path == local_path, Project.deleted_at.is_(None))
            .first()
        )

    def get_projects(
        self, skip: int = 0, limit: int = 100, only_cloned: Optional[bool] = None
    ) -> List[Project]:
        """
        Get list of projects with pagination.

        Args:
            skip: Number of records to skip
            limit: Maximum number of records to return
            only_cloned: Filter by clone status
        """
        query = self.db.query(Project).filter(Project.deleted_at.is_(None))

        if only_cloned is not None:
            query = query.filter(Project.is_cloned == only_cloned)

        return query.offset(skip).limit(limit).all()

    def count_projects(self, only_cloned: Optional[bool] = None) -> int:
        """Count total projects, optionally filtered by clone status."""
        query = self.db.query(Project).filter(Project.deleted_at.is_(None))

        if only_cloned is not None:
            query = query.filter(Project.is_cloned == only_cloned)

        return query.count()

    def create_project(self, project_in: ProjectCreate) -> Project:
        """
        Create a new project record.

        This is typically called when cloning a repository, or to register
        an existing project.
        """
        # Check if project already exists
        existing = self.get_project_by_local_path(project_in.local_path)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Project with this local path already exists",
            )

        existing = self.get_project_by_github_id(project_in.github_repo_id)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Project for this GitHub repository already exists",
            )

        db_project = Project(
            owner=project_in.owner,
            name=project_in.name,
            full_name=project_in.full_name,
            description=project_in.description,
            private=project_in.private,
            local_path=project_in.local_path,
            is_cloned=False,
            default_branch=project_in.default_branch,
            github_repo_id=project_in.github_repo_id,
            clone_in_progress=False,
        )

        self.db.add(db_project)
        self.db.commit()
        self.db.refresh(db_project)

        return db_project

    def update_project(self, project_id: int, project_in: ProjectUpdate) -> Project:
        """Update a project."""
        db_project = self.get_project(project_id)
        if not db_project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        for field, value in project_in.model_dump(exclude_unset=True).items():
            setattr(db_project, field, value)

        self.db.commit()
        self.db.refresh(db_project)

        return db_project

    def mark_project_as_cloned(
        self, project_id: int, cloned_at=None, clone_error: Optional[str] = None
    ) -> Project:
        """Mark a project as successfully or unsuccessfully cloned."""
        db_project = self.get_project(project_id)
        if not db_project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        db_project.is_cloned = clone_error is None
        db_project.cloned_at = cloned_at
        db_project.clone_error = clone_error
        db_project.clone_in_progress = False

        self.db.commit()
        self.db.refresh(db_project)

        return db_project

    def start_clone_job(self, project_id: int) -> Project:
        """Mark a project's clone job as in progress."""
        db_project = self.get_project(project_id)
        if not db_project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        if db_project.is_cloned and not db_project.clone_error:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Project is already cloned successfully",
            )

        if db_project.clone_in_progress:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Clone is already in progress",
            )

        db_project.clone_in_progress = True
        self.db.commit()
        self.db.refresh(db_project)

        return db_project

    def delete_project(self, project_id: int) -> None:
        """Soft delete a project."""
        db_project = self.get_project(project_id)
        if not db_project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        db_project.deleted_at = datetime.utcnow()
        self.db.commit()

    def project_exists(self, local_path: str) -> bool:
        """Check if a project with the given local path already exists."""
        return self.get_project_by_local_path(local_path) is not None


# Import datetime at module level for soft delete
from datetime import datetime


def get_project_service(db: Session = Depends(get_db)) -> ProjectService:
    """Dependency provider for ProjectService."""
    return ProjectService(db)