"""Persist project agent and skill selections independently."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.project import Project
from app.models.selections import (
    ProjectConfiguration,
    ProjectAgentSelection,
    ProjectSkillSelection,
)
from app.models.project import User


class SelectionVersionConflict(Exception):
    """Raised when a selection update uses a stale configuration version."""

    def __init__(self, current_version: int):
        self.current_version = current_version
        super().__init__("Project configuration has changed")


class SelectionService:
    """Read and replace a project's agent or skill selections."""

    def __init__(self, db: Session):
        self.db = db

    def _require_project(self, project_id: UUID, user_id: UUID) -> Project:
        project = (
            self.db.query(Project)
            .filter(
                Project.id == project_id,
                Project.user_id == user_id,
            )
            .first()
        )

        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        return project

    def _selection_model(self, selection_type: str):
        if selection_type == "agents":
            return ProjectAgentSelection, "agent_id"

        if selection_type == "skills":
            return ProjectSkillSelection, "skill_id"

        raise ValueError("Invalid selection type")

    def _ensure_configuration(self, project_id: UUID) -> ProjectConfiguration:
        """Create the version record once, handling concurrent first access."""

        statement = (
            pg_insert(ProjectConfiguration)
            .values(project_id=project_id)
            .on_conflict_do_nothing(
                index_elements=[ProjectConfiguration.project_id]
            )
        )

        self.db.execute(statement)
        self.db.commit()

        return (
            self.db.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == project_id)
            .one()
        )

    def get_selections(
        self,
        project_id: UUID,
        user_id: UUID,
        selection_type: str,
    ) -> dict:
        """Return one selection set and its shared configuration version."""

        self._require_project(project_id, user_id)
        config = self._ensure_configuration(project_id)
        model, item_field = self._selection_model(selection_type)

        rows = (
            self.db.query(model)
            .filter(model.project_id == project_id)
            .order_by(model.sort_order, getattr(model, item_field))
            .all()
        )

        return {
            "item_ids": [getattr(row, item_field) for row in rows],
            "version": config.version,
            "updated_at": config.updated_at,
        }

    def replace_selections(
        self,
        project_id: UUID,
        user_id: UUID,
        selection_type: str,
        item_ids: list[str],
        expected_version: int,
    ) -> dict:
        """Atomically replace only the requested selection type."""

        self._require_project(project_id, user_id)
        self._ensure_configuration(project_id)

        model, item_field = self._selection_model(selection_type)

        config = (
            self.db.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == project_id)
            .with_for_update()
            .one()
        )

        if config.version != expected_version:
            current_version = config.version
            self.db.rollback()
            raise SelectionVersionConflict(current_version)

        self.db.query(model).filter(
            model.project_id == project_id
        ).delete(synchronize_session=False)

        for sort_order, item_id in enumerate(item_ids):
            self.db.add(
                model(
                    project_id=project_id,
                    **{
                        item_field: item_id,
                    },
                    sort_order=sort_order,
                )
            )

        config.version += 1
        config.updated_at = datetime.now(timezone.utc)

        try:
            self.db.commit()
            self.db.refresh(config)
        except Exception:
            self.db.rollback()
            raise

        return {
            "item_ids": item_ids,
            "version": config.version,
            "updated_at": config.updated_at,
        }


def get_selection_service(
    db: Session = Depends(get_db),
) -> SelectionService:
    """Dependency provider for SelectionService."""

    return SelectionService(db)