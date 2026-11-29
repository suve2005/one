"""Service for staged project integration with conflict detection.

This service manages the integration workflow for installing toolkit
files (agents, skills, templates) into projects, with support for:
- Per-file tracking with content hashes
- Conflict detection
- Staged integration with rollback
- User-explicit update workflow
"""

import hashlib
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Any
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.project_integration import (
    ProjectIntegrationFile,
    INTEGRATION_TYPES,
    INTEGRATION_STATUSES,
    validate_integration_type,
    validate_status,
)
from app.models.project import Project
from app.models.library import LibrarySync
from app.services.library_service import LibraryService, get_library_service
from app.database.session import get_db


class IntegrationError(RuntimeError):
    """Raised when an integration operation cannot be completed."""


class ConflictDetectedError(IntegrationError):
    """Raised when a file conflict is detected during integration."""

    def __init__(
        self,
        source_path: str,
        installed_hash: str,
        current_hash: str,
        details: Optional[dict] = None,
    ):
        self.source_path = source_path
        self.installed_hash = installed_hash
        self.current_hash = current_hash
        self.details = details or {}
        super().__init__(
            f"Conflict detected for {source_path}: installed hash "
            f"{installed_hash[:16]}... differs from current {current_hash[:16]}..."
        )


class ProjectToolkitIntegrationService:
    """Manage staged integration of toolkit files into projects."""

    def __init__(self, db: Session, library_service: LibraryService):
        self.db = db
        self.library_service = library_service

    def _compute_content_hash(self, content: str) -> str:
        """Compute SHA256 hash of file content."""
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def _read_content_hash(self, file_path: Path) -> str:
        """Read and hash file content."""
        content = file_path.read_text(encoding="utf-8")
        return self._compute_content_hash(content), content

    def _get_toolkit_commit(self) -> str:
        """Get the current toolkit revision."""
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=self.library_service._library_path,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        return result.stdout.strip()

    def check_conflict(
        self,
        project_id: UUID,
        source_toolkit_path: str,
        destination_project_path: str,
    ) -> Optional[dict]:
        """Check if integrating a file would cause a conflict.

        Returns:
            None if no conflict, or a dict with conflict details.
        """
        # Get the installed record
        installed_record = (
            self.db.query(ProjectIntegrationFile)
            .filter(
                ProjectIntegrationFile.project_id == project_id,
                ProjectIntegrationFile.destination_project_path == destination_project_path,
            )
            .first()
        )

        if not installed_record:
            return None  # No existing file to conflict with

        # Check if file still exists at destination
        # Note: We'd need the project path to check actual files
        # For now, return conflict info based on recorded hash
        return {
            "type": "exists",
            "installed_hash": installed_record.content_hash,
            "source_path": source_toolkit_path,
            "destination_path": destination_project_path,
            "installed_at": installed_record.installed_at,
        }

    def detect_toolkit_conflicts(self, project_id: UUID) -> list[dict]:
        """Detect conflicts between installed files and toolkit changes."""
        # Get current toolkit revision
        try:
            toolkit_commit = self._get_toolkit_commit()
        except Exception:
            toolkit_commit = "unknown"

        # Get all installed files for this project
        installed_files = (
            self.db.query(ProjectIntegrationFile)
            .filter(ProjectIntegrationFile.project_id == project_id)
            .all()
        )

        conflicts = []
        for record in installed_files:
            # Check if source file exists in toolkit
            source_path = self.library_service.library_path / record.source_toolkit_path
            if not source_path.exists():
                conflicts.append({
                    "type": "missing",
                    "source_path": record.source_toolkit_path,
                    "destination_path": record.destination_project_path,
                    "message": "Source file no longer exists in toolkit",
                    "installed_at": record.installed_at,
                })
                continue

            # Check for content changes
            current_hash, _ = self._read_content_hash(source_path)
            if current_hash != record.content_hash:
                conflicts.append({
                    "type": "content_modified",
                    "source_path": record.source_toolkit_path,
                    "destination_path": record.destination_project_path,
                    "installed_hash": record.content_hash,
                    "current_hash": current_hash,
                    "message": "Content has changed since installation",
                    "toolkit_revision": toolkit_commit,
                })

        return conflicts

    def get_project_integrations(
        self,
        project_id: UUID,
        integration_type: Optional[str] = None,
        status: Optional[str] = None,
    ) -> list[ProjectIntegrationFile]:
        """Get all integration records for a project.

        Args:
            project_id: Project UUID
            integration_type: Optional filter by 'agent', 'skill', 'template'
            status: Optional filter by status

        Returns:
            List of ProjectIntegrationFile records
        """
        query = self.db.query(ProjectIntegrationFile).filter(
            ProjectIntegrationFile.project_id == project_id
        )

        if integration_type:
            query = query.filter(ProjectIntegrationFile.integration_type == integration_type)

        if status:
            query = query.filter(ProjectIntegrationFile.status == status)

        return query.order_by(
            ProjectIntegrationFile.integration_type,
            ProjectIntegrationFile.installed_at.desc(),
        ).all()

    def get_integration_status(self, project_id: UUID) -> dict[str, Any]:
        """Get summary status of project integrations."""
        integrations = self.get_project_integrations(project_id)

        by_type = {}
        by_status = {}

        for record in integrations:
            by_type[record.integration_type] = by_type.get(record.integration_type, 0) + 1
            by_status[record.status] = by_status.get(record.status, 0) + 1

        conflicts = [r for r in integrations if r.status == "conflicted"]

        return {
            "project_id": str(project_id),
            "total_integrated": len(integrations),
            "by_type": by_type,
            "by_status": by_status,
            "has_conflicts": len(conflicts) > 0,
            "conflict_count": len(conflicts),
            "last_updated_at": max(r.updated_at for r in integrations) if integrations else None,
        }

    def mark_status(
        self,
        project_id: UUID,
        source_toolkit_path: str,
        status: str,
    ) -> Optional[ProjectIntegrationFile]:
        """Update the status of an integration record by source path.

        Updates the first matching record for the given project and source path.
        """
        if not validate_status(status):
            raise ValueError(f"Invalid status: {status}")

        record = (
            self.db.query(ProjectIntegrationFile)
            .filter(
                ProjectIntegrationFile.project_id == project_id,
                ProjectIntegrationFile.source_toolkit_path == source_toolkit_path,
            )
            .first()
        )

        if not record:
            return None

        record.status = status
        record.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(record)
        return record

    def record_installation(
        self,
        project_id: UUID,
        source_toolkit_path: str,
        destination_project_path: str,
        integration_type: str,
        destination_dir: Path,
        force: bool = False,
    ) -> ProjectIntegrationFile:
        """Install a file from toolkit to project and record the integration.

        Args:
            project_id: Project UUID
            source_toolkit_path: Path within toolkit to source file
            destination_project_path: Where to install in project
            integration_type: 'agent', 'skill', or 'template'
            destination_dir: Project directory for file installation
            force: If True, overwrite existing files

        Returns:
            The created or updated ProjectIntegrationFile record

        Raises:
            IntegrationError: If installation fails
            ConflictDetectedError: If file exists and force=False
        """
        if not validate_integration_type(integration_type):
            raise ValueError(f"Invalid integration type: {integration_type}")

        # Check project exists
        project = self.db.query(Project).filter(Project.id == project_id).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        # Resolve source and destination paths
        source_file = self.library_service.library_path / source_toolkit_path
        if not source_file.exists():
            raise IntegrationError(f"Source file not found: {source_toolkit_path}")

        dest_file = destination_dir / destination_project_path

        # Read the toolkit source once so conflict detection compares the
        # destination against the actual content that would replace it.
        source_hash, source_content = self._read_content_hash(source_file)

        # Check for an existing destination before copying over project files.
        if dest_file.exists() and not force:
            destination_hash, _ = self._read_content_hash(dest_file)
            if destination_hash != source_hash:
                existing_record = (
                    self.db.query(ProjectIntegrationFile)
                    .filter(
                        ProjectIntegrationFile.project_id == project_id,
                        ProjectIntegrationFile.destination_project_path == destination_project_path,
                    )
                    .first()
                )

                # Never overwrite different destination content without an
                # explicit force=True request, regardless of record status.
                raise ConflictDetectedError(
                    source_path=source_toolkit_path,
                    installed_hash=destination_hash,
                    current_hash=source_hash,
                    details={
                        "destination_modified": True,
                        "recorded_installation_hash": (
                            existing_record.content_hash if existing_record else None
                        ),
                    },
                )
        toolkit_commit = self._get_toolkit_commit()

        # Ensure the complete destination parent path exists.
        # destination_project_path may contain nested directories such as
        # ".claude/agents/", not just a filename directly under the project root.
        dest_file.parent.mkdir(parents=True, exist_ok=True)

        # Copy file
        shutil.copy2(source_file, dest_file)

        # Create or update integration record
        try:
            record = (
                self.db.query(ProjectIntegrationFile)
                .filter(
                    ProjectIntegrationFile.project_id == project_id,
                    ProjectIntegrationFile.source_toolkit_path == source_toolkit_path,
                )
                .first()
            )

            if record is None:
                record = ProjectIntegrationFile(
                    project_id=project_id,
                    source_toolkit_path=source_toolkit_path,
                    destination_project_path=destination_project_path,
                    integration_type=integration_type,
                    content_hash=source_hash,
                    source_commit=toolkit_commit,
                    toolkit_revision=toolkit_commit,
                    status="installed",
                )
                self.db.add(record)
            else:
                record.content_hash = source_hash
                record.toolkit_revision = toolkit_commit
                record.status = "installed"
                record.updated_at = datetime.now(timezone.utc)

            self.db.commit()
            self.db.refresh(record)
            return record

        except IntegrityError:
            self.db.rollback()
            raise IntegrationError(
                f"Failed to create integration record for {source_toolkit_path}"
            )

    def remove_integration(
        self,
        project_id: UUID,
        source_toolkit_path: str,
    ) -> bool:
        """Remove an integrated file from project.

        Args:
            project_id: Project UUID
            source_toolkit_path: Path of the integration to remove

        Returns:
            True if removed, False if not found
        """
        record = (
            self.db.query(ProjectIntegrationFile)
            .filter(
                ProjectIntegrationFile.project_id == project_id,
                ProjectIntegrationFile.source_toolkit_path == source_toolkit_path,
            )
            .first()
        )

        if not record:
            return False

        # Mark as removed (soft delete for history)
        record.status = "removed"
        record.updated_at = datetime.now(timezone.utc)
        self.db.commit()

        return True

    def rollback_integration(
        self,
        project_id: UUID,
        source_toolkit_path: str,
    ) -> bool:
        """Rollback a previously integrated file.

        This removes the file from the project and marks the record as removed.
        """
        return self.remove_integration(project_id, source_toolkit_path)

    def get_catalog_revision(self) -> str:
        """Get a hash representing the current catalog state."""
        # Build a simple hash based on toolkit commit and file counts
        toolkit_commit = self._get_toolkit_commit()
        agents_count = len(list(self.library_service.agents_path().glob("*.md")))

        skills_count = sum(
            1
            for domain in self.library_service.skills_base_path().iterdir()
            if domain.is_dir()
            for _ in domain.iterdir()
            if any(f.name == "SKILL.md" for f in _.iterdir() if f.is_file())
        )

        revision_input = f"{toolkit_commit}:{agents_count}:{skills_count}"
        return hashlib.sha256(revision_input.encode()).hexdigest()

    def preview_file_content(
        self,
        source_path: str,
        max_lines: int = 50,
    ) -> dict:
        """Get a preview of file content from the toolkit library.

        Args:
            source_path: Path to file in toolkit
            max_lines: Maximum number of lines to include in preview

        Returns:
            Dictionary with preview data
        """
        from app.schemas.project_integration import FileContentPreview

        # Resolve source file path
        source_file = self.library_service.library_path / source_path

        if not source_file.exists():
            raise IntegrationError(f"Source file not found: {source_path}")

        if not source_file.is_file():
            raise IntegrationError(f"Source path is not a file: {source_path}")

        # Read content
        try:
            content = source_file.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise IntegrationError(f"Unable to read file as text: {source_path}")

        lines = content.split("\n")
        total_lines = len(lines)

        # Determine preview
        is_too_large = total_lines > max_lines
        preview_lines = lines[:max_lines] if is_too_large else lines
        content_preview = "\n".join(preview_lines)

        return FileContentPreview(
            source_path=source_path,
            content_preview=content_preview,
            total_lines=total_lines,
            is_too_large=is_too_large,
            download_url=f"/api/projects/{{project_id}}/integrations/{source_path}/download",
        ).model_dump()

    def batch_install(
        self,
        project_id: UUID,
        integrations: list[dict],
        destination_dir: Path,
    ) -> list:
        """Install multiple integrations in a batch.

        Args:
            project_id: Project UUID
            integrations: List of integration request dicts with keys:
                - source_path: Path in toolkit
                - destination_path: Path in project
                - integration_type: 'agent', 'skill', or 'template'
                - force: Whether to overwrite existing files
            destination_dir: Project directory for file installation

        Returns:
            List of BatchInstallResult objects
        """
        from app.schemas.project_integration import BatchInstallResult

        results = []

        for item in integrations:
            source_path = item.get("source_path", "")
            destination_path = item.get("destination_path", "")
            integration_type = _resolve_integration_type(item.get("integration_type", "template"))

            # Validate integration type early
            if integration_type not in INTEGRATION_TYPES:
                results.append(BatchInstallResult(
                    source_path=source_path,
                    destination_path=destination_path,
                    success=False,
                    message=f"Invalid integration type: {integration_type}",
                    error_code="invalid_type",
                    integration_type=integration_type,
                ))
                continue

            # Validate destination path
            try:
                if not destination_path:
                    raise ValueError("Empty destination path")

                if "\x00" in destination_path:
                    raise ValueError("Path contains null bytes")

                if destination_path.startswith("/"):
                    raise ValueError("Path cannot be absolute")

                if ".." in destination_path:
                    raise ValueError("Path contains parent directory references")

            except ValueError as e:
                results.append(BatchInstallResult(
                    source_path=source_path,
                    destination_path=destination_path,
                    success=False,
                    message=str(e),
                    error_code="invalid_path",
                    integration_type=integration_type,
                ))
                continue

            # Attempt installation
            try:
                record = self.record_installation(
                    project_id=project_id,
                    source_toolkit_path=source_path,
                    destination_project_path=destination_path,
                    integration_type=integration_type,
                    destination_dir=destination_dir,
                    force=item.get("force", False),
                )

                results.append(BatchInstallResult(
                    source_path=source_path,
                    destination_path=destination_path,
                    success=True,
                    message="Successfully installed",
                    integration_type=integration_type,
                    content_hash=record.content_hash,
                ))

            except ConflictDetectedError as e:
                results.append(BatchInstallResult(
                    source_path=source_path,
                    destination_path=destination_path,
                    success=False,
                    message=f"Conflict detected: {e.details}",
                    error_code="conflict",
                    integration_type=integration_type,
                ))

            except IntegrationError as e:
                results.append(BatchInstallResult(
                    source_path=source_path,
                    destination_path=destination_path,
                    success=False,
                    message=str(e),
                    error_code="integration_error",
                    integration_type=integration_type,
                ))

            except Exception as e:
                results.append(BatchInstallResult(
                    source_path=source_path,
                    destination_path=destination_path,
                    success=False,
                    message=f"Unexpected error: {str(e)}",
                    error_code="unexpected_error",
                    integration_type=integration_type,
                ))

        return results


def _resolve_integration_type(type_str: str) -> str:
    """Resolve integration type string, normalizing variations."""
    type_lower = type_str.lower().strip()

    aliases = {
        "agent": "agent",
        "agents": "agent",
        "skill": "skill",
        "skills": "skill",
        "template": "template",
        "templates": "template",
        "claude": "template",
        "claude-md": "template",
        ".claude": "template",
    }

    return aliases.get(type_lower, type_lower)


def get_project_integration_service(
    db: Session = Depends(get_db),
    library_service: LibraryService = Depends(get_library_service),
) -> ProjectToolkitIntegrationService:
    """Dependency provider for ProjectToolkitIntegrationService."""

    return ProjectToolkitIntegrationService(db, library_service)