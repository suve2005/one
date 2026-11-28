"""Clone service for Git operations and clone job tracking."""

import base64
import os
import re
import subprocess
import shutil

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database.session import get_db, SessionLocal
from app.models.project import Project, CloneJob, User
from app.schemas.clone import CloneTriggerRequest
from app.services.credential_store import get_github_token


class CloneService:
    """Service for handling Git clone operations and progress tracking."""

    def __init__(self, db: Session):
        self.db = db

    def create_clone(
        self,
        request: CloneTriggerRequest,
        user: User,
    ) -> tuple[Project, CloneJob]:
        """Create the project and pending clone job."""

        connection = user.github_connection

        if not connection:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Connect a GitHub account before cloning repositories",
            )

        try:
            get_github_token(connection.credential_ref)
        except (LookupError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="GitHub credential unavailable. Reconnect your account.",
            )

        repo_full_name = request.repository_full_name.strip()

        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo_full_name):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid GitHub repository name",
            )

        if request.repository_id <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid GitHub repository ID",
            )

        folder_name = request.folder_name.strip()

        if (
            not folder_name
            or folder_name in (".", "..")
            or "/" in folder_name
            or "\\" in folder_name
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid destination folder name",
            )

        if not request.destination.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A clone destination is required",
            )

        target_path = (
            Path(request.destination).expanduser().resolve() / folder_name
        ).resolve()

        if target_path.exists():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The clone destination already exists",
            )

        existing_path = (
            self.db.query(Project)
            .filter(
                func.lower(Project.local_path) == str(target_path).lower()
            )
            .first()
        )

        if existing_path:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A project is already registered at this destination",
            )

        project = (
            self.db.query(Project)
            .filter(
                Project.user_id == user.id,
                Project.github_repo_id == request.repository_id,
            )
            .first()
        )

        if project:
            active_job = (
                self.db.query(CloneJob)
                .filter(
                    CloneJob.project_id == project.id,
                    CloneJob.status.in_(["pending", "cloning"]),
                )
                .first()
            )

            if active_job:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A clone operation is already active for this repository",
                )

            project.local_path = str(target_path)
            project.repo_full_name = repo_full_name
            project.repo_url = f"https://github.com/{repo_full_name}.git"
            project.github_connection_id = connection.id

        else:
            project = Project(
                user_id=user.id,
                github_connection_id=connection.id,
                github_repo_id=request.repository_id,
                repo_full_name=repo_full_name,
                repo_url=f"https://github.com/{repo_full_name}.git",
                local_path=str(target_path),
            )
            self.db.add(project)
            self.db.flush()

        job = CloneJob(
            project_id=project.id,
            status="pending",
            progress=0,
            current_step="Waiting to start",
        )

        self.db.add(job)

        try:
            self.db.commit()
            self.db.refresh(project)
            self.db.refresh(job)
        except Exception:
            self.db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Could not register the clone operation",
            )

        return project, job

    def get_clone_job(
        self,
        job_id: UUID,
        user_id: UUID,
    ) -> CloneJob | None:
        """Get a clone job belonging to the specified user."""

        return (
            self.db.query(CloneJob)
            .join(Project)
            .filter(
                CloneJob.id == job_id,
                Project.user_id == user_id,
            )
            .first()
        )

    def get_job_by_project(
        self,
        project_id: UUID,
        user_id: UUID,
    ) -> CloneJob | None:
        """Get the latest clone job belonging to the specified user."""

        return (
            self.db.query(CloneJob)
            .join(Project)
            .filter(
                CloneJob.project_id == project_id,
                Project.user_id == user_id,
            )
            .order_by(CloneJob.created_at.desc())
            .first()
        )


def run_clone_job(job_id: UUID) -> None:
    """Execute a clone job using its own database session."""

    db = SessionLocal()
    access_token = None

    target_path = None
    clone_started = False
    clone_succeeded = False

    try:
        job = db.query(CloneJob).filter(CloneJob.id == job_id).first()

        if not job:
            return

        project = job.project

        if not project.github_connection:
            raise LookupError("GitHub connection is no longer available")

        access_token = get_github_token(
            project.github_connection.credential_ref
        )

        target_path = Path(project.local_path)

        target_path.parent.mkdir(parents=True, exist_ok=True)

        if target_path.exists():
            raise FileExistsError(
                "The clone destination already exists"
            )
        
        clone_started = True
        job.status = "cloning"
        job.progress = 5
        job.current_step = "Cloning repository"
        job.started_at = datetime.now(timezone.utc)
        db.commit()

        env = os.environ.copy()
        auth_header = base64.b64encode(
            f"x-access-token:{access_token}".encode()
        ).decode()

        env["GIT_CONFIG_COUNT"] = "1"
        env["GIT_CONFIG_KEY_0"] = "http.extraheader"
        env["GIT_CONFIG_VALUE_0"] = (
            f"AUTHORIZATION: basic {auth_header}"
        )
        env["GIT_TERMINAL_PROMPT"] = "0"

        result = subprocess.run(
            [
                "git",
                "clone",
                "--progress",
                project.repo_url,
                str(target_path),
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=3600,
            check=False,
        )

        if result.returncode == 0:
            clone_succeeded = True

            job.status = "completed"
            job.progress = 100
            job.current_step = "Clone completed"
            job.completed_at = datetime.now(timezone.utc)
            job.error_message = None
        else:
            error_output = (
                result.stderr or result.stdout or "Git clone failed"
            )

            if access_token:
                error_output = error_output.replace(
                    access_token,
                    "[REDACTED]",
                )

            job.status = "failed"
            job.progress = 0
            job.current_step = "Clone failed"
            job.error_message = error_output[:2000]
            job.completed_at = datetime.now(timezone.utc)

        if clone_started and not clone_succeeded and target_path.exists():
            shutil.rmtree(target_path, ignore_errors=True)
        db.commit()

    except Exception as exc:
        db.rollback()

        if clone_started and not clone_succeeded and target_path is not None:
            shutil.rmtree(target_path, ignore_errors=True)

        job = db.query(CloneJob).filter(CloneJob.id == job_id).first()

        if job:
            error_message = str(exc)

            if access_token:
                error_message = error_message.replace(
                    access_token,
                    "[REDACTED]",
                )

            job.status = "failed"
            job.progress = 0
            job.current_step = "Clone failed"
            job.error_message = error_message[:2000]
            job.completed_at = datetime.now(timezone.utc)

            db.commit()

    finally:
        db.close()


def get_clone_service(
    db: Session = Depends(get_db),
) -> CloneService:
    """Dependency provider for CloneService."""

    return CloneService(db)