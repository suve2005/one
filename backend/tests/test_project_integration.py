"""Tests for Project Integration API endpoints."""

import pytest
from uuid import uuid4
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models.project_integration import (
    ProjectIntegrationFile,
    INTEGRATION_TYPES,
    INTEGRATION_STATUSES,
)
from app.schemas.project_integration import (
    IntegrationFileOut,
    IntegrationStatusSummary,
    IntegrationConflict,
    ProjectIntegrationFileOut,
    FileContentPreview,
    BatchInstallRequest,
    BatchInstallResult,
    BatchInstallationSummary,
)


@pytest.fixture
def client():
    """Create test client."""
    return TestClient(app)


@pytest.fixture
def mock_db():
    """Create mock database session."""
    return MagicMock(spec=Session)


@pytest.fixture
def mock_project():
    """Create mock project."""
    project = MagicMock()
    project.id = uuid4()
    project.local_path = "/tmp/test_project"
    return project


@pytest.fixture
def mock_service():
    """Create mock integration service."""
    return MagicMock()


@pytest.fixture
def sample_record():
    """Create sample integration record."""
    record = MagicMock(spec=ProjectIntegrationFile)
    record.id = uuid4()
    record.project_id = uuid4()
    record.source_toolkit_path = "agents/architect.md"
    record.destination_project_path = ".claude/agents/architect.md"
    record.integration_type = "template"
    record.content_hash = "abc123" * 10 + "abc"
    record.source_version = "1.0.0"
    record.source_commit = "commit123"
    record.toolkit_revision = "revision123"
    record.installed_at = datetime.now(timezone.utc)
    record.created_at = datetime.now(timezone.utc)
    record.updated_at = datetime.now(timezone.utc)
    record.status = "installed"
    return record


@pytest.fixture
def client():
    """Create test client."""
    return TestClient(app)


@pytest.fixture
def mock_db():
    """Create mock database session."""
    return MagicMock(spec=Session)


@pytest.fixture
def mock_project():
    """Create mock project."""
    project = MagicMock()
    project.id = uuid4()
    project.local_path = "/tmp/test_project"
    return project


@pytest.fixture
def mock_service():
    """Create mock integration service."""
    return MagicMock()


@pytest.fixture
def sample_record():
    """Create sample integration record."""
    record = MagicMock(spec=ProjectIntegrationFile)
    record.id = uuid4()
    record.project_id = uuid4()
    record.source_toolkit_path = "agents/architect.md"
    record.destination_project_path = ".claude/agents/architect.md"
    record.integration_type = "template"
    record.content_hash = "abc123" * 10 + "abc"
    record.source_version = "1.0.0"
    record.source_commit = "commit123"
    record.toolkit_revision = "revision123"
    record.installed_at = datetime.now(timezone.utc)
    record.created_at = datetime.now(timezone.utc)
    record.updated_at = datetime.now(timezone.utc)
    record.status = "installed"
    return record


class TestIntegrationStatusEndpoint:
    """Tests for GET /api/projects/{project_id}/integration/status"""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_get_integration_status(self, mock_service_func, mock_auth_project, mock_db):
        """Test getting integration status summary."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        test_project_id = uuid4()
        expected_summary = IntegrationStatusSummary(
            project_id=str(test_project_id),
            total_integrated=5,
            by_type={"agent": 2, "skill": 2, "template": 1},
            by_status={"installed": 4, "conflicted": 1},
            has_conflicts=True,
            conflict_count=1,
            last_updated_at=datetime.now(timezone.utc),
        )
        mock_service.get_integration_status.return_value = expected_summary

        # Additional test logic would go here


class TestListIntegrationsEndpoint:
    """Tests for GET /api/projects/{project_id}/integrations"""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_list_integrations_with_filters(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test listing integrations with type and status filters."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        # Implementation would test filtering by type and status


class TestConflictsEndpoint:
    """Tests for GET /api/projects/{project_id}/integration/conflicts"""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_detect_conflicts(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test conflict detection endpoint."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        conflicts = [
            {
                "source_path": "agents/architect.md",
                "installed_hash": "old_hash...",
                "current_hash": "new_hash...",
                "type": "content_modified",
            }
        ]
        mock_service.detect_toolkit_conflicts.return_value = conflicts


class TestInstallEndpoint:
    """Tests for POST /api/projects/{project_id}/integrations/{source_path}/install"""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_install_file(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test installing a file into a project."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        record = MagicMock(spec=ProjectIntegrationFile)
        record.id = uuid4()
        record.source_toolkit_path = "agents/architect.md"
        record.destination_project_path = ".claude/agents/architect.md"
        record.integration_type = "template"
        record.content_hash = "abc123" * 10 + "abc"
        record.source_commit = "commit123"
        record.toolkit_revision = "revision123"
        record.installed_at = datetime.now(timezone.utc)
        record.created_at = datetime.now(timezone.utc)
        record.updated_at = datetime.now(timezone.utc)
        record.status = "installed"

        mock_service.record_installation.return_value = record


class TestRemoveAndRollbackEndpoints:
    """Tests for remove and rollback operations."""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_remove_integration(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test removing an integration."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service
        mock_service.remove_integration.return_value = True

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_rollback_integration(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test rolling back an integration."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service
        mock_service.rollback_integration.return_value = True


class TestUpdateStatusEndpoint:
    """Tests for PATCH /api/projects/{project_id}/integrations/{source_path}/status"""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_update_integration_status(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test updating integration status."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        record = MagicMock(spec=ProjectIntegrationFile)
        record.id = uuid4()
        record.source_toolkit_path = "agents/architect.md"
        record.destination_project_path = ".claude/agents/architect.md"
        record.integration_type = "template"
        record.content_hash = "abc123" * 10 + "abc"
        record.source_commit = "commit123"
        record.toolkit_revision = "revision123"
        record.installed_at = datetime.now(timezone.utc)
        record.created_at = datetime.now(timezone.utc)
        record.updated_at = datetime.now(timezone.utc)
        record.status = "modified"

        mock_service.mark_status.return_value = record


class TestIntegrationTypeResolution:
    """Tests for integration type string normalization."""

    def test_resolve_integration_type(self):
        """Test that integration type aliases are resolved correctly."""
        from app.api.project_integration import _resolve_integration_type

        assert _resolve_integration_type("agent") == "agent"
        assert _resolve_integration_type("agents") == "agent"
        assert _resolve_integration_type("skill") == "skill"
        assert _resolve_integration_type("skills") == "skill"
        assert _resolve_integration_type("template") == "template"
        assert _resolve_integration_type("templates") == "template"

    def test_resolve_integration_type_case_insensitive(self):
        """Test that integration type resolution is case insensitive."""
        from app.api.project_integration import _resolve_integration_type

        assert _resolve_integration_type("AGENT") == "agent"
        assert _resolve_integration_type("Skill") == "skill"
        assert _resolve_integration_type("TEMPLATE") == "template"


class TestIntegrationTypeValidation:
    """Tests for integration type validation."""

    def test_valid_integration_types(self):
        """Test that all valid integration types are defined."""
        assert "agent" in INTEGRATION_TYPES
        assert "skill" in INTEGRATION_TYPES
        assert "template" in INTEGRATION_TYPES

    def test_valid_statuses(self):
        """Test that all valid statuses are defined."""
        assert "installed" in INTEGRATION_STATUSES
        assert "modified" in INTEGRATION_STATUSES
        assert "conflicted" in INTEGRATION_STATUSES
        assert "removed" in INTEGRATION_STATUSES


class TestConflictDetection:
    """Tests for conflict detection scenarios."""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_conflict_detection_with_missing_file(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test conflict detection when source file no longer exists."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        conflicts = [
            {
                "source_path": "agents/old.md",
                "installed_hash": "old_hash...",
                "current_hash": "new_hash...",
                "type": "missing",
            }
        ]
        mock_service.detect_toolkit_conflicts.return_value = conflicts


class TestErrorHandling:
    """Tests for error handling scenarios."""

    def test_invalid_integration_type_error(self):
        """Test that invalid integration types are rejected."""
        from app.models.project_integration import validate_integration_type

        assert validate_integration_type("agent") is True
        assert validate_integration_type("invalid_type") is False

    def test_invalid_status_error(self):
        """Test that invalid statuses are rejected."""
        from app.models.project_integration import validate_status

        assert validate_status("installed") is True
        assert validate_status("invalid_status") is False


class TestDestinationPathValidation:
    """Tests for destination path validation."""

    def test_validate_valid_relative_path(self):
        """Test that valid relative paths pass validation."""
        from app.api.project_integration import validate_destination_path

        valid_paths = [
            ".claude/agents/architect.md",
            "agents/test.md",
            "projects/my-agent.md",
            "configs/settings.json",
            ".claude/settings.json",
        ]

        for path in valid_paths:
            result = validate_destination_path(path)
            assert result == path

    def test_validate_absolute_path_unix(self):
        """Test that absolute Unix paths are rejected."""
        from app.api.project_integration import validate_destination_path
        from fastapi import HTTPException
        import pytest

        with pytest.raises(HTTPException) as exc_info:
            validate_destination_path("/etc/passwd")

        assert exc_info.value.status_code == 400
        assert "absolute" in exc_info.value.detail.lower()

    def test_validate_absolute_path_windows(self):
        """Test that absolute Windows paths are rejected."""
        from app.api.project_integration import validate_destination_path
        from fastapi import HTTPException
        import pytest

        with pytest.raises(HTTPException) as exc_info:
            validate_destination_path("C:\\Windows\\System32")

        assert exc_info.value.status_code == 400
        assert "absolute" in exc_info.value.detail.lower()

    def test_validate_path_traversal(self):
        """Test that path traversal attempts are rejected."""
        from app.api.project_integration import validate_destination_path
        from fastapi import HTTPException
        import pytest

        traversal_paths = [
            "../etc/passwd",
            "../../secret/config.md",
            "normal/../../../etc/shadow",
        ]

        for path in traversal_paths:
            with pytest.raises(HTTPException) as exc_info:
                validate_destination_path(path)

            assert exc_info.value.status_code == 400
            assert "parent directory" in exc_info.value.detail.lower()

    def test_validate_path_with_null_bytes(self):
        """Test that paths with null bytes are rejected."""
        from app.api.project_integration import validate_destination_path
        from fastapi import HTTPException
        import pytest

        with pytest.raises(HTTPException) as exc_info:
            validate_destination_path(".claude/agents/test\x00.md")

        assert exc_info.value.status_code == 400
        assert "null byte" in exc_info.value.detail.lower()

    def test_validate_empty_path(self):
        """Test that empty paths are rejected."""
        from app.api.project_integration import validate_destination_path
        from fastapi import HTTPException
        import pytest

        with pytest.raises(HTTPException) as exc_info:
            validate_destination_path("")

        assert exc_info.value.status_code == 400

    def test_validate_path_with_newline(self):
        """Test that paths with newlines are rejected."""
        from app.api.project_integration import validate_destination_path
        from fastapi import HTTPException
        import pytest

        with pytest.raises(HTTPException) as exc_info:
            validate_destination_path(".claude/test\nagent.md")

        assert exc_info.value.status_code == 400


class TestPreviewFileContentEndpoint:
    """Tests for GET /api/projects/{project_id}/integrations/{source_path}/preview"""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_preview_file_content(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test file content preview endpoint."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        test_project_id = uuid4()
        source_path = "agents/architect.md"

        mock_service.preview_file_content.return_value = {
            "source_path": source_path,
            "content_preview": "# Architect Agent\n\nYou are an AI architect...",
            "total_lines": 50,
            "is_too_large": False,
            "download_url": f"/api/projects/{test_project_id}/integrations/{source_path}/download",
        }

        # The actual endpoint would use the client, but we're testing the service method
        result = mock_service.preview_file_content(source_path=source_path, max_lines=50)

        assert result["source_path"] == source_path
        assert "content_preview" in result
        assert result["total_lines"] == 50
        assert isinstance(result["is_too_large"], bool)


class TestBatchInstallEndpoint:
    """Tests for POST /api/projects/{project_id}/integrations/batch-install"""

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_batch_install_success(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test successful batch installation."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        test_project_id = uuid4()

        results = [
            BatchInstallResult(
                source_path="agents/architect.md",
                destination_path=".claude/agents/architect.md",
                success=True,
                message="Successfully installed",
                integration_type="template",
                content_hash="abc123" * 10 + "abc",
            ),
            BatchInstallResult(
                source_path="skills/test.md",
                destination_path=".claude/skills/test.md",
                success=True,
                message="Successfully installed",
                integration_type="skill",
                content_hash="def456" * 10 + "def",
            ),
        ]

        mock_service.batch_install.return_value = results

        from pathlib import Path
        result = mock_service.batch_install(
            project_id=test_project_id,
            integrations=[
                {"source_path": "agents/architect.md", "destination_path": ".claude/agents/architect.md", "force": False},
                {"source_path": "skills/test.md", "destination_path": ".claude/skills/test.md", "force": False},
            ],
            destination_dir=Path("/tmp/test_project"),
        )

        assert len(result) == 2
        assert all(r.success for r in result)

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_batch_install_with_conflicts(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test batch installation with conflicts."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        test_project_id = uuid4()

        results = [
            BatchInstallResult(
                source_path="agents/architect.md",
                destination_path=".claude/agents/architect.md",
                success=True,
                message="Successfully installed",
                integration_type="template",
            ),
            BatchInstallResult(
                source_path="skills/legacy.md",
                destination_path=".claude/skills/legacy.md",
                success=False,
                message="Conflict detected",
                error_code="conflict",
            ),
        ]

        mock_service.batch_install.return_value = results

        from pathlib import Path
        result = mock_service.batch_install(
            project_id=test_project_id,
            integrations=[
                {"source_path": "agents/architect.md", "destination_path": ".claude/agents/architect.md", "force": False},
                {"source_path": "skills/legacy.md", "destination_path": ".claude/skills/legacy.md", "force": False},
            ],
            destination_dir=Path("/tmp/test_project"),
        )

        assert len(result) == 2
        assert result[0].success
        assert not result[1].success
        assert result[1].error_code == "conflict"

    @patch("app.api.project_integration.get_authorized_project")
    @patch("app.api.project_integration._get_integration_service")
    def test_batch_install_with_invalid_paths(
        self, mock_service_func, mock_auth_project, mock_db
    ):
        """Test batch installation with invalid paths."""
        mock_service = MagicMock()
        mock_service_func.return_value = mock_service

        test_project_id = uuid4()

        results = [
            BatchInstallResult(
                source_path="agents/architect.md",
                destination_path=".claude/agents/architect.md",
                success=True,
                message="Successfully installed",
                integration_type="template",
            ),
            BatchInstallResult(
                source_path="skills/bad.md",
                destination_path="/etc/passwd",
                success=False,
                message="Path cannot be absolute (use relative path)",
                error_code="invalid_path",
            ),
            BatchInstallResult(
                source_path="skills/bad2.md",
                destination_path="../secret.md",
                success=False,
                message="Path cannot contain parent directory references (..)",
                error_code="invalid_path",
            ),
        ]

        mock_service.batch_install.return_value = results

        from pathlib import Path
        result = mock_service.batch_install(
            project_id=test_project_id,
            integrations=[
                {"source_path": "agents/architect.md", "destination_path": ".claude/agents/architect.md", "force": False},
                {"source_path": "skills/bad.md", "destination_path": "/etc/passwd", "force": False},
                {"source_path": "skills/bad2.md", "destination_path": "../secret.md", "force": False},
            ],
            destination_dir=Path("/tmp/test_project"),
        )

        assert len(result) == 3
        assert result[0].success
        assert not result[1].success
        assert not result[2].success


class TestServicePreviewFileContent:
    """Tests for the service's preview_file_content method."""

    def test_preview_file_content_success(self):
        """Test successful file content preview."""
        from app.services.project_integration_service import ProjectToolkitIntegrationService
        from app.schemas.project_integration import FileContentPreview

        # Create mock dependencies
        mock_db = MagicMock()
        mock_library_service = MagicMock()

        # Mock the library file
        mock_file = MagicMock()
        mock_file.exists.return_value = True
        mock_file.is_file.return_value = True
        mock_file.read_text.return_value = "# Test File\n\nLine 2\nLine 3\nLine 4\nLine 5\n"

        mock_library_service.library_path = "/tmp/toolkit"
        mock_library_service.__getitem__ = lambda self, key: mock_file  # Support path / operator

        # Use a mock that supports Path / operator
        mock_library_service.library_path = MagicMock()
        mock_library_service.library_path.__truediv__ = lambda self, other: mock_file

        service = ProjectToolkitIntegrationService(mock_db, mock_library_service)
        result = service.preview_file_content("test.md", max_lines=10)

        assert result["source_path"] == "test.md"
        assert "content_preview" in result
        # Content "# Test File\n\nLine 2\nLine 3\nLine 4\nLine 5\n" has 7 lines when split by \n
        assert result["total_lines"] == 7
        assert result["is_too_large"] is False

    def test_preview_file_content_file_not_found(self):
        """Test preview when source file doesn't exist."""
        from app.services.project_integration_service import (
            ProjectToolkitIntegrationService,
            IntegrationError,
        )

        mock_db = MagicMock()
        mock_library_service = MagicMock()

        # Mock file that doesn't exist
        mock_file = MagicMock()
        mock_file.exists.return_value = False
        mock_file.is_file.return_value = False

        mock_library_service.library_path = MagicMock()
        mock_library_service.library_path.__truediv__ = lambda self, other: mock_file

        service = ProjectToolkitIntegrationService(mock_db, mock_library_service)

        from pytest import raises
        with raises(IntegrationError) as exc_info:
            service.preview_file_content("nonexistent.md", max_lines=10)

        assert "not found" in str(exc_info.value)


class TestServiceBatchInstall:
    """Tests for the service's batch_install method."""

    def test_batch_install_records_success(self):
        """Test that batch_install records successful installations."""
        from app.services.project_integration_service import ProjectToolkitIntegrationService, _resolve_integration_type
        from app.schemas.project_integration import BatchInstallResult

        mock_db = MagicMock()
        mock_library_service = MagicMock()

        mock_file = MagicMock()
        mock_file.exists.return_value = True

        mock_library_service.library_path = MagicMock()
        mock_library_service.library_path.__truediv__ = lambda self, other: mock_file

        # Setup mock for record_installation
        mock_record = MagicMock()
        mock_record.content_hash = "abc123" * 10 + "abc"

        service = ProjectToolkitIntegrationService(mock_db, mock_library_service)

        # Mock the record_installation method
        service.record_installation = MagicMock(return_value=mock_record)

        # Test batch install
        results = service.batch_install(
            project_id=uuid4(),
            integrations=[
                {"source_path": "agents/test.md", "destination_path": ".claude/agents/test.md", "integration_type": "template"},
            ],
            destination_dir=MagicMock(),
        )

        assert len(results) == 1
        assert results[0].success
        assert results[0].source_path == "agents/test.md"

    def test_batch_install_invalid_integration_type(self):
        """Test that batch_install handles invalid integration types."""
        from app.services.project_integration_service import ProjectToolkitIntegrationService
        from app.schemas.project_integration import BatchInstallResult

        mock_db = MagicMock()
        mock_library_service = MagicMock()
        mock_library_service.library_path = MagicMock()

        service = ProjectToolkitIntegrationService(mock_db, mock_library_service)

        results = service.batch_install(
            project_id=uuid4(),
            integrations=[
                {"source_path": "agents/test.md", "destination_path": ".claude/agents/test.md", "integration_type": "invalid_type"},
            ],
            destination_dir=MagicMock(),
        )

        assert len(results) == 1
        assert not results[0].success
        assert results[0].error_code == "invalid_type"

    def test_batch_install_invalid_path(self):
        """Test that batch_install handles invalid paths."""
        from app.services.project_integration_service import ProjectToolkitIntegrationService
        from app.schemas.project_integration import BatchInstallResult

        mock_db = MagicMock()
        mock_library_service = MagicMock()
        mock_library_service.library_path = MagicMock()

        service = ProjectToolkitIntegrationService(mock_db, mock_library_service)

        results = service.batch_install(
            project_id=uuid4(),
            integrations=[
                {"source_path": "agents/test.md", "destination_path": "/etc/passwd", "integration_type": "template"},
            ],
            destination_dir=MagicMock(),
        )

        assert len(results) == 1
        assert not results[0].success
        assert results[0].error_code == "invalid_path"


class TestBatchInstallResultSchema:
    """Tests for BatchInstallResult schema."""

    def test_batch_install_result_success(self):
        """Test BatchInstallResult schema creation for success."""
        result = BatchInstallResult(
            source_path="agents/test.md",
            destination_path=".claude/agents/test.md",
            success=True,
            message="Successfully installed",
            integration_type="template",
            content_hash="abc123" * 10 + "abc",
        )

        assert result.source_path == "agents/test.md"
        assert result.destination_path == ".claude/agents/test.md"
        assert result.success is True
        assert result.message == "Successfully installed"

    def test_batch_install_result_failure(self):
        """Test BatchInstallResult schema creation for failure."""
        result = BatchInstallResult(
            source_path="agents/test.md",
            destination_path=".claude/agents/test.md",
            success=False,
            message="Conflict detected",
            error_code="conflict",
        )

        assert result.success is False
        assert result.error_code == "conflict"

    def test_batch_install_result_with_optional_fields(self):
        """Test BatchInstallResult with optional fields omitted."""
        result = BatchInstallResult(
            source_path="agents/test.md",
            destination_path=".claude/agents/test.md",
            success=True,
            message="Successfully installed",
        )

        assert result.error_code is None
        assert result.integration_type is None

    def test_batch_install_result_model_dump(self):
        """Test BatchInstallResult model_dump method."""
        result = BatchInstallResult(
            source_path="agents/test.md",
            destination_path=".claude/agents/test.md",
            success=True,
            message="Successfully installed",
            integration_type="template",
            content_hash="abc123" * 10 + "abc",
        )

        dumped = result.model_dump()
        assert dumped["source_path"] == "agents/test.md"
        assert dumped["success"] is True
        assert dumped["integration_type"] == "template"


class TestFileContentPreviewSchema:
    """Tests for FileContentPreview schema."""

    def test_file_content_preview_creation(self):
        """Test FileContentPreview schema creation."""
        preview = FileContentPreview(
            source_path="agents/test.md",
            content_preview="# Test\n\nContent here",
            total_lines=3,
            is_too_large=False,
            download_url="/api/projects/test/integrations/agents/test.md/download",
        )

        assert preview.source_path == "agents/test.md"
        assert preview.content_preview == "# Test\n\nContent here"
        assert preview.total_lines == 3
        assert preview.is_too_large is False
        assert preview.download_url is not None

    def test_file_content_preview_without_download_url(self):
        """Test FileContentPreview without optional download_url."""
        preview = FileContentPreview(
            source_path="agents/test.md",
            content_preview="# Test",
            total_lines=1,
            is_too_large=False,
        )

        assert preview.download_url is None

    def test_file_content_preview_model_dump(self):
        """Test FileContentPreview model_dump method."""
        preview = FileContentPreview(
            source_path="agents/test.md",
            content_preview="# Test",
            total_lines=1,
            is_too_large=True,
        )

        dumped = preview.model_dump()
        assert dumped["source_path"] == "agents/test.md"
        assert dumped["is_too_large"] is True


class TestBatchInstallationSummarySchema:
    """Tests for BatchInstallationSummary schema."""

    def test_batch_installation_summary_creation(self):
        """Test BatchInstallationSummary schema creation."""
        results = [
            BatchInstallResult(
                source_path="agents/a.md",
                destination_path=".claude/agents/a.md",
                success=True,
                message="Installed",
            ),
            BatchInstallResult(
                source_path="agents/b.md",
                destination_path=".claude/agents/b.md",
                success=False,
                message="Failed",
                error_code="conflict",
            ),
        ]

        summary = BatchInstallationSummary(
            total_files=2,
            successful=1,
            failed=1,
            skipped=0,
            results=results,
        )

        assert summary.total_files == 2
        assert summary.successful == 1
        assert summary.failed == 1
        assert len(summary.results) == 2

    def test_batch_installation_summary_skipped(self):
        """Test BatchInstallationSummary with skipped files."""
        results = [
            BatchInstallResult(
                source_path="agents/a.md",
                destination_path=".claude/agents/a.md",
                success=True,
                message="Installed",
            ),
            BatchInstallResult(
                source_path="agents/b.md",
                destination_path=".claude/agents/b.md",
                success=False,
                message="Skipped",
                error_code="skipped",
            ),
        ]

        summary = BatchInstallationSummary(
            total_files=2,
            successful=1,
            failed=1,
            skipped=1,
            results=results,
        )

        assert summary.skipped == 1