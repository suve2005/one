"""Clone service for Git operations and clone job tracking."""

import subprocess
import os
import signal
import json
import time
from datetime import datetime, timezone
from typing import Optional, Dict, Any
from pathlib import Path

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.models.project import Project, CloneJob
from app.schemas.github import CloneRequest, CloneResponse

from app.schemas.clone import (
    CloneJobStatus,
    CloneJobCreate,
    CloneJobUpdate,
    CloneProgressResponse,
    CloneTriggerResponse,
)
from app.database.session import get_db


class CloneService:
    """Service for handling Git clone operations and progress tracking."""

    def __init__(self, db: Session):
        self.db = db

    def validate_repo(self, request: CloneRequest) -> bool:
        """
        Validate that the repository details are correct.

        Args:
            request: CloneRequest with repository information

        Returns:
            True if valid, raises HTTPException if not
        """
        # Validate basic repo info
        if not request.repo_owner or not request.repo_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Repository owner and name are required",
            )

        if not request.clone_url:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Clone URL is required",
            )

        # Validate local path
        local_path = Path(request.local_path)
        if local_path.exists() and local_path.is_dir():
            # Check if it's already a git repo
            if (local_path / ".git").exists():
                # It's already a git repo, check if it matches
                pass  # Could add validation logic here

        return True

    def check_existing_project(self, request: CloneRequest) -> Optional[Project]:
        """
        Check if a project with the same local path already exists.

        Args:
            request: CloneRequest

        Returns:
            Existing Project if found, None otherwise
        """
        return self.db.query(Project).filter(
            Project.local_path == request.local_path,
            Project.deleted_at.is_(None)
        ).first()

    def start_clone_job(
        self, project_id: int, branch: str = "main"
    ) -> CloneJob:
        """Create a new clone job record."""
        db_job = CloneJob(
            project_id=project_id,
            branch=branch,
            status="pending",
            progress=0,
        )

        self.db.add(db_job)
        self.db.commit()
        self.db.refresh(db_job)

        return db_job

    def update_clone_job(
        self,
        job_id: int,
        status: str,
        progress: int,
        error_message: Optional[str] = None,
        completed_at: Optional[datetime] = None,
    ) -> CloneJob:
        """Update clone job status and progress."""
        job = self.db.query(CloneJob).filter(CloneJob.id == job_id).first()
        if not job:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Clone job not found",
            )

        job.status = status
        job.progress = progress
        if error_message:
            job.error_message = error_message
        if completed_at:
            job.completed_at = completed_at
        job.updated_at = datetime.now(timezone.utc)

        self.db.commit()
        self.db.refresh(job)

        return job

    def get_clone_job(self, job_id: int) -> Optional[CloneJob]:
        """Get a clone job by ID."""
        return self.db.query(CloneJob).filter(CloneJob.id == job_id).first()

    def get_job_by_project(self, project_id: int) -> Optional[CloneJob]:
        """Get clone job associated with a project."""
        return (
            self.db.query(CloneJob)
            .filter(CloneJob.project_id == project_id)
            .order_by(CloneJob.created_at.desc())
            .first()
        )

    async def execute_clone(
        self,
        request: CloneRequest,
        progress_callback: Optional = None,
    ) -> Dict[str, Any]:
        """
        Execute a Git clone operation.

        Args:
            request: CloneRequest with clone details
            progress_callback: Optional callback for progress updates

        Returns:
            Dictionary with clone result
        """
        job = None
        existing_project = None
        project_id = None

        try:
            # Check if project already exists
            existing_project = self.check_existing_project(request)
            if existing_project:
                # Project already exists, mark it as being cloned
                existing_project.clone_in_progress = True
                self.db.commit()
                project_id = existing_project.id
            else:
                # Create a new project record first (in pending state)
                # This is needed before we can create a clone job
                new_project = Project(
                    owner=request.repo_owner,
                    name=request.repo_name,
                    full_name=f"{request.repo_owner}/{request.repo_name}",
                    description=None,
                    private=False,
                    local_path=request.local_path,  # Will be updated after clone
                    is_cloned=False,
                    default_branch=request.default_branch,
                    github_repo_id=None,
                    clone_in_progress=True,
                )
                self.db.add(new_project)
                self.db.commit()
                self.db.refresh(new_project)
                project_id = new_project.id

            # Create clone job after project is ensured to exist
            job = self.start_clone_job(project_id, request.default_branch)
            project_id = job.project_id

            # Determine the target directory
            local_path = Path(request.local_path).resolve()
            target_dir = local_path.parent / f"{request.repo_owner}_{request.repo_name}"
            # Actually use the exact path if directory structure allows

            # Ensure parent directory exists
            local_path.parent.mkdir(parents=True, exist_ok=True)

            # Clean target if exists
            if target_dir.exists():
                import shutil
                shutil.rmtree(target_dir)

            # Execute git clone
            env = os.environ.copy()
            # Set up GitHub token if available
            # Note: In production, handle token securely

            # Clone the repository
            cmd = [
                "git",
                "clone",
                request.clone_url,
                str(target_dir),
            ]

            import httpx

            # Add token to URL if available
            if request.clone_url.startswith("https://"):
                # In production, inject a PAT here
                pass

            # Run clone with progress monitoring
            process = await self._run_git_clone(cmd, env)

            # Wait for clone to complete and monitor progress
            # ... progress tracking logic

            # Update job status
            if process.returncode == 0:
                # Clone successful
                self.update_clone_job(
                    job.id,
                    status="completed",
                    progress=100,
                    completed_at=datetime.now(timezone.utc),
                )

                # Update project
                if existing_project:
                    self.db.query(Project).filter(Project.id == existing_project.id).update(
                        {
                            "is_cloned": True,
                            "local_path": str(target_dir),
                            "clone_in_progress": False,
                            "cloned_at": datetime.utcnow(),
                            "default_branch": request.default_branch,
                        }
                    )
                else:
                    # Update the project we already created earlier
                    self.db.query(Project).filter(Project.id == project_id).update(
                        {
                            "is_cloned": True,
                            "local_path": str(target_dir),
                            "clone_in_progress": False,
                            "cloned_at": datetime.utcnow(),
                            "default_branch": request.default_branch,
                        }
                    )

                self.db.commit()

                return {
                    "success": True,
                    "message": "Repository cloned successfully",
                    "project_id": project_id,
                    "local_path": str(target_dir),
                }
            else:
                # Clone failed
                error_output = process.stderr.decode() if process.stderr else "Unknown error"
                self.update_clone_job(
                    job.id,
                    status="failed",
                    progress=0,
                    error_message=error_output[:500] if error_output else "Unknown error",
                    completed_at=datetime.now(timezone.utc),
                )

                # Reset project clone_in_progress flag and set clone_error
                self.db.query(Project).filter(Project.id == project_id).update(
                    {"clone_in_progress": False, "clone_error": error_output[:500]}
                )

                self.db.commit()

                return {
                    "success": False,
                    "message": f"Clone failed: {error_output[:200]}",
                    "project_id": project_id,
                }

        except HTTPException:
            raise
        except Exception as e:
            # Handle unexpected errors
            import traceback
            traceback.print_exc()

            # Try to update job status to failed if we have a job
            if project_id:
                try:
                    # Update the job if it was created
                    if job is not None:
                        self.update_clone_job(
                            job.id,
                            status="failed",
                            progress=0,
                            error_message=str(e)[:500],
                            completed_at=datetime.now(timezone.utc),
                        )
                    else:
                        # If no job exists, create one with the project_id
                        new_job = self.start_clone_job(project_id)
                        self.update_clone_job(
                            new_job.id,
                            status="failed",
                            progress=0,
                            error_message=str(e)[:500],
                            completed_at=datetime.now(timezone.utc),
                        )
                except:
                    pass

                # Reset project clone_in_progress flag on error
                try:
                    self.db.query(Project).filter(
                        Project.id == project_id
                    ).update({"clone_in_progress": False})
                except:
                    pass

            return {
                "success": False,
                "message": f"Clone failed with unexpected error: {str(e)[:200]}",
                "project_id": project_id,
            }

    async def _run_git_clone(
        self, cmd: list, env: dict
    ) -> subprocess.Popen:
        """Run git clone command and return process."""
        return subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )


def get_clone_service(db: Session = Depends(get_db)) -> CloneService:
    """Dependency provider for CloneService."""
    return CloneService(db)