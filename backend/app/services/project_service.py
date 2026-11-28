"""Project service for managing local projects."""

from typing import List, Optional
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project, CloneJob, User
from app.schemas.projects import ProjectCreate, ProjectUpdate
from app.database.session import get_db


class ProjectService:
    """Service for project management operations."""

    def __init__(self, db: Session):
        self.db = db

    def get_project(self, project_id: UUID, user_id: UUID) -> Optional[Project]:
        """Get a project belonging to the specified user."""
        return (
            self.db.query(Project)
            .filter(Project.id == project_id, Project.user_id == user_id)
            .first()
        )

    def get_project_by_github_id(
        self, github_repo_id: int, user_id: UUID
    ) -> Optional[Project]:
        """Get a user's project by GitHub repository ID."""
        return (
            self.db.query(Project)
            .filter(
                Project.github_repo_id == github_repo_id,
                Project.user_id == user_id,
            )
            .first()
        )

    def get_project_by_local_path(
        self, local_path: str, user_id: UUID
    ) -> Optional[Project]:
        """Get a user's project by local filesystem path."""
        return (
            self.db.query(Project)
            .filter(
                Project.local_path == local_path,
                Project.user_id == user_id,
            )
            .first()
        )

    def get_projects(
        self,
        user_id: UUID,
        skip: int = 0,
        limit: int = 100,
        only_cloned: Optional[bool] = None,
    ) -> List[Project]:
        """Get a user's projects with pagination."""

        query = self.db.query(Project).filter(Project.user_id == user_id)

        if only_cloned is True:
            query = query.filter(
                Project.clone_jobs.any(CloneJob.status == "completed")
            )
        elif only_cloned is False:
            query = query.filter(
                ~Project.clone_jobs.any(CloneJob.status == "completed")
            )

        return query.order_by(Project.created_at.desc()).offset(skip).limit(limit).all()

    def count_projects(
        self,
        user_id: UUID,
        only_cloned: Optional[bool] = None,
    ) -> int:
        """Count a user's projects."""

        query = self.db.query(Project).filter(Project.user_id == user_id)

        if only_cloned is True:
            query = query.filter(
                Project.clone_jobs.any(CloneJob.status == "completed")
            )
        elif only_cloned is False:
            query = query.filter(
                ~Project.clone_jobs.any(CloneJob.status == "completed")
            )

        return query.count()

    def create_project(self, project_in: ProjectCreate, user: User) -> Project:
        """Create a project belonging to the authenticated user."""

        existing_path = (
            self.db.query(Project)
            .filter(Project.local_path == project_in.local_path)
            .first()
        )
        if existing_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Project with this local path already exists",
            )

        if self.get_project_by_github_id(project_in.github_repo_id, user.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Project for this GitHub repository already exists",
            )

        connection = user.github_connection
        if not connection:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Connect a GitHub account before adding a project",
            )

        db_project = Project(
            user_id=user.id,
            github_connection_id=connection.id,
            github_repo_id=project_in.github_repo_id,
            repo_full_name=project_in.repo_full_name,
            repo_url=project_in.repo_url,
            default_branch=project_in.default_branch,
            local_path=project_in.local_path,
        )

        self.db.add(db_project)
        self.db.commit()
        self.db.refresh(db_project)

        return db_project

    def update_project(
        self,
        project_id: UUID,
        project_in: ProjectUpdate,
        user_id: UUID,
    ) -> Project:
        """Update a project belonging to the specified user."""

        db_project = self.get_project(project_id, user_id)
        if not db_project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        changes = project_in.model_dump(exclude_unset=True)

        if "local_path" in changes and changes["local_path"] != db_project.local_path:
            existing = (
                self.db.query(Project)
                .filter(Project.local_path == changes["local_path"])
                .first()
            )
            if existing:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Project with this local path already exists",
                )

        for field, value in changes.items():
            setattr(db_project, field, value)

        self.db.commit()
        self.db.refresh(db_project)

        return db_project

    def delete_project(self, project_id: UUID, user_id: UUID) -> None:
        """Delete a project record belonging to the specified user."""

        db_project = self.get_project(project_id, user_id)
        if not db_project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found",
            )

        self.db.delete(db_project)
        self.db.commit()


def get_project_service(db: Session = Depends(get_db)) -> ProjectService:
    """Dependency provider for ProjectService."""
    return ProjectService(db)