"""Tests for SelectionService - adding, removing, replacing selections and optimistic locking.

This test module verifies:
- Adding selections for agents and skills
- Replacing selections atomically
- Optimistic locking behavior with version conflicts
- Configuration version management
"""

from datetime import datetime, timezone
from uuid import uuid4, UUID
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.database.session import Base
from app.models.project import Project, User
from app.models.selections import (
    ProjectConfiguration,
    ProjectAgentSelection,
    ProjectSkillSelection,
)
from app.services.selection_service import (
    SelectionService,
    SelectionVersionConflict,
    get_selection_service,
)
from app.schemas.selections import SelectionReplaceRequest


# Use in-memory SQLite for unit tests
TEST_DATABASE_URL = "sqlite:///:memory:"


@pytest.fixture
def db_engine():
    """Create a fresh SQLite in-memory database for each test."""
    engine = create_engine(TEST_DATABASE_URL)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db_session(db_engine):
    """Create a database session for each test."""
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
        session.rollback()
    finally:
        session.close()


@pytest.fixture
def test_user(db_session):
    """Create a test user in the database."""
    user = User(
        display_name="Test User",
        email="test@example.com",
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_project(db_session, test_user):
    """Create a test project in the database."""
    project = Project(
        user_id=test_user.id,
        github_repo_id=123456789,
        repo_full_name="test-owner/test-repo",
        repo_url="https://github.com/test-owner/test-repo.git",
        local_path="/tmp/test-project",
        default_branch="main",
    )
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)
    return project


@pytest.fixture
def selection_service(db_session, test_project, test_user):
    """Create a SelectionService with test data."""
    service = SelectionService(db_session)

    # Create project configuration
    config = ProjectConfiguration(project_id=test_project.id)
    db_session.add(config)
    db_session.commit()
    db_session.refresh(config)

    # Add some initial selections
    agent_selection = ProjectAgentSelection(
        project_id=test_project.id,
        agent_id="architect",
        sort_order=0,
    )
    db_session.add(agent_selection)
    db_session.commit()

    skill_selection = ProjectSkillSelection(
        project_id=test_project.id,
        skill_id="requirements-planning/test-skill",
        sort_order=0,
    )
    db_session.add(skill_selection)
    db_session.commit()

    return service


@pytest.fixture
def selection_service_no_config(db_session, test_project, test_user):
    """Create a SelectionService without pre-existing configuration."""
    return SelectionService(db_session)


# =============================================================================
# Tests for get_selections
# =============================================================================

class TestGetSelections:
    """Tests for the get_selections method."""

    def test_get_agent_selections_returns_correct_format(
        self, selection_service, test_project, test_user
    ):
        """Should return correct format with item_ids, version, and updated_at."""
        result = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )

        assert "item_ids" in result
        assert "version" in result
        assert "updated_at" in result
        assert isinstance(result["item_ids"], list)
        assert isinstance(result["version"], int)
        assert isinstance(result["updated_at"], datetime)

    def test_get_agent_selections_returns_initial_selection(
        self, selection_service, test_project, test_user
    ):
        """Should return the initial agent selection."""
        result = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )

        assert result["item_ids"] == ["architect"]
        assert result["version"] == 1

    def test_get_skill_selections_returns_initial_selection(
        self, selection_service, test_project, test_user
    ):
        """Should return the initial skill selection."""
        result = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "skills",
        )

        assert result["item_ids"] == ["requirements-planning/test-skill"]

    def test_get_selections_returns_empty_list_for_no_selections(
        self, selection_service_no_config, test_project, test_user
    ):
        """Should return empty item_ids list when no selections exist."""
        result = selection_service_no_config.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )

        assert result["item_ids"] == []
        assert result["version"] == 1  # Initial version from config

    def test_get_selections_raises_for_invalid_selection_type(
        self, selection_service, test_project, test_user
    ):
        """Should raise ValueError for invalid selection type."""
        with pytest.raises(ValueError) as exc_info:
            selection_service.get_selections(
                test_project.id,
                test_user.id,
                "invalid_type",
            )

        assert "Invalid selection type" in str(exc_info.value)

    def test_get_selections_raises_for_wrong_user(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should raise HTTPException when user doesn't own the project."""
        from fastapi import HTTPException

        other_user = User(
            display_name="Other User",
            email="other@example.com",
            is_active=True,
        )
        db_session.add(other_user)
        db_session.commit()

        with pytest.raises(HTTPException) as exc_info:
            selection_service.get_selections(
                test_project.id,
                other_user.id,
                "agents",
            )

        assert exc_info.value.status_code == 404

    def test_get_selections_raises_for_nonexistent_project(
        self, selection_service, test_user, db_session
    ):
        """Should raise HTTPException when project doesn't exist."""
        from fastapi import HTTPException

        nonexistent_project_id = uuid4()

        with pytest.raises(HTTPException) as exc_info:
            selection_service.get_selections(
                nonexistent_project_id,
                test_user.id,
                "agents",
            )

        assert exc_info.value.status_code == 404


# =============================================================================
# Tests for replace_selections
# =============================================================================

class TestReplaceSelections:
    """Tests for replacing selections atomically."""

    def test_replace_selections_updates_agent_selections(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should replace all agent selections with new list."""
        new_agents = ["code-analyzer", "debug-agent", "reviewer"]

        result = selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            new_agents,
            expected_version=1,
        )

        assert result["item_ids"] == new_agents
        assert result["version"] == 2  # Version should increment

        # Verify database state
        selections = (
            db_session.query(ProjectAgentSelection)
            .filter(ProjectAgentSelection.project_id == test_project.id)
            .all()
        )
        assert len(selections) == 3

        # Check sort orders
        for i, sel in enumerate(sorted(selections, key=lambda x: x.sort_order)):
            assert sel.agent_id == new_agents[i]

    def test_replace_selections_updates_skill_selections(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should replace all skill selections with new list."""
        new_skills = [
            "testing-verification/pytest-skill",
            "coding-assistant/code-review",
        ]

        result = selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "skills",
            new_skills,
            expected_version=1,
        )

        assert result["item_ids"] == new_skills

        # Verify database state
        selections = (
            db_session.query(ProjectSkillSelection)
            .filter(ProjectSkillSelection.project_id == test_project.id)
            .all()
        )
        assert len(selections) == 2

    def test_replace_selections_increments_version(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should increment configuration version on each successful replace."""
        config = (
            db_session.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == test_project.id)
            .one()
        )

        initial_version = config.version

        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["new-agent"],
            expected_version=initial_version,
        )

        updated_config = (
            db_session.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == test_project.id)
            .one()
        )

        assert updated_config.version == initial_version + 1

    def test_replace_selections_with_empty_list(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should allow clearing all selections with empty list."""
        result = selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            [],
            expected_version=1,
        )

        assert result["item_ids"] == []

        # Verify database state
        selections = (
            db_session.query(ProjectAgentSelection)
            .filter(ProjectAgentSelection.project_id == test_project.id)
            .all()
        )
        assert len(selections) == 0

    def test_replace_selections_preserves_order(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should preserve the order of items in the new selection list."""
        new_agents = ["first-agent", "second-agent", "third-agent"]

        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            new_agents,
            expected_version=1,
        )

        selections = (
            db_session.query(ProjectAgentSelection)
            .filter(ProjectAgentSelection.project_id == test_project.id)
            .order_by(ProjectAgentSelection.sort_order)
            .all()
        )

        for i, sel in enumerate(selections):
            assert sel.agent_id == new_agents[i]

    def test_replace_selections_clears_old_selections(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should remove old selections when replacing with new list."""
        # First replace with one set
        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["agent-a", "agent-b"],
            expected_version=1,
        )

        # Then replace with different set
        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["agent-c"],
            expected_version=2,
        )

        # Verify only new selection exists
        selections = (
            db_session.query(ProjectAgentSelection)
            .filter(ProjectAgentSelection.project_id == test_project.id)
            .all()
        )

        assert len(selections) == 1
        assert selections[0].agent_id == "agent-c"


# =============================================================================
# Tests for Optimistic Locking
# =============================================================================

class TestOptimisticLocking:
    """Tests for version conflict detection and handling."""

    def test_rejects_stale_version(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should raise SelectionVersionConflict when expected version is stale."""
        # Get current version
        result = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )
        stale_version = result["version"]

        # Make a change to increment the version
        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["new-agent"],
            expected_version=stale_version,
        )

        # Try to use stale version
        with pytest.raises(SelectionVersionConflict) as exc_info:
            selection_service.replace_selections(
                test_project.id,
                test_user.id,
                "agents",
                ["another-agent"],
                expected_version=stale_version,
            )

        assert exc_info.value.current_version > stale_version

    def test_version_conflict_exception_contains_current_version(
        self, selection_service, test_project, test_user, db_session
    ):
        """SelectionVersionConflict should contain the current version."""
        # Capture the version before the first update.
        initial = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )
        stale_version = initial["version"]

        # Make a change, advancing the shared project configuration version.
        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["agent-1"],
            expected_version=stale_version,
        )

        # Reusing the earlier version must now be rejected.
        with pytest.raises(SelectionVersionConflict) as exc_info:
            selection_service.replace_selections(
                test_project.id,
                test_user.id,
                "agents",
                ["agent-2"],
                expected_version=stale_version,
            )

        # Current version should be higher than stale.
        assert exc_info.value.current_version > stale_version

    def test_concurrent_updates_detected(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should detect when concurrent updates occur."""
        # First update
        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["first-update"],
            expected_version=1,
        )

        # Try second update with same version (simulating concurrent access)
        with pytest.raises(SelectionVersionConflict):
            selection_service.replace_selections(
                test_project.id,
                test_user.id,
                "agents",
                ["second-update"],
                expected_version=1,  # Stale version
            )

    def test_successful_update_after_version_check(
        self, selection_service, test_project, test_user, db_session
    ):
        """Should allow update with correct version after version check."""
        # Get current version
        result = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )

        # Should succeed with correct version
        update_result = selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["updated-agent"],
            expected_version=result["version"],
        )

        assert update_result["version"] == result["version"] + 1


# =============================================================================
# Tests for Configuration Management
# =============================================================================

class TestConfigurationManagement:
    """Tests for ProjectConfiguration handling."""

    def test_ensure_configuration_creates_record(
        self, selection_service_no_config, test_project, test_user
    ):
        """Should create ProjectConfiguration if it doesn't exist."""
        from app.models.selections import ProjectConfiguration

        # Verify no configuration exists
        config_exists = (
            selection_service_no_config.db.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == test_project.id)
            .first()
        )
        assert config_exists is None

        # Call a method that ensures configuration
        selection_service_no_config.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )

        # Now configuration should exist
        config = (
            selection_service_no_config.db.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == test_project.id)
            .one()
        )
        assert config is not None

    def test_configuration_default_version_is_one(
        self, selection_service, test_project, test_user
    ):
        """Should have default version of 1 for new configurations."""
        config = (
            selection_service.db.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == test_project.id)
            .one()
        )

        assert config.version == 1

    def test_configuration_updated_at_is_set_on_replace(
        self, selection_service, test_project, test_user, db_session
        ):
            """Should update updated_at timestamp on configuration."""
            initial_config = (
                db_session.query(ProjectConfiguration)
                .filter(ProjectConfiguration.project_id == test_project.id)
                .one()
            )

            initial_updated_at = initial_config.updated_at

            # Small delay to ensure different timestamp
            import time
            time.sleep(0.01)

            selection_service.replace_selections(
                test_project.id,
                test_user.id,
                "agents",
                ["new-agent"],
                expected_version=1,
            )

            updated_config = (
                db_session.query(ProjectConfiguration)
                .filter(ProjectConfiguration.project_id == test_project.id)
                .one()
            )

            assert updated_config.updated_at >= initial_updated_at

    def test_multiple_replaces_sequentially_succeed(
        self, selection_service, test_project, test_user, db_session
    ):
        """Sequential replaces should succeed with proper version handling."""
        # First replace
        result1 = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )

        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["agent-v1"],
            expected_version=result1["version"],
        )

        # Second replace
        result2 = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )

        selection_service.replace_selections(
            test_project.id,
            test_user.id,
            "agents",
            ["agent-v2"],
            expected_version=result2["version"],
        )

        # Verify final state
        result3 = selection_service.get_selections(
            test_project.id,
            test_user.id,
            "agents",
        )
        assert result3["item_ids"] == ["agent-v2"]


# =============================================================================
# Tests for Error Handling
# =============================================================================

class TestSelectionServiceErrors:
    """Tests for error handling in SelectionService."""

    def test_rejects_nonexistent_project(
        self, db_session, test_user
    ):
        """Should raise 404 for nonexistent project."""
        from fastapi import HTTPException

        service = SelectionService(db_session)
        nonexistent_project_id = uuid4()

        with pytest.raises(HTTPException) as exc_info:
            service.get_selections(
                nonexistent_project_id,
                test_user.id,
                "agents",
            )

        assert exc_info.value.status_code == 404

    def test_rejects_wrong_user(
        self, db_session, test_project, test_user
    ):
        """Should raise 404 when user doesn't own the project."""
        from fastapi import HTTPException

        # Create another user
        other_user = User(
            display_name="Other",
            email="other@example.com",
            is_active=True,
        )
        db_session.add(other_user)
        db_session.commit()

        # Create config for project
        config = ProjectConfiguration(project_id=test_project.id)
        db_session.add(config)
        db_session.commit()

        service = SelectionService(db_session)

        with pytest.raises(HTTPException) as exc_info:
            service.get_selections(
                test_project.id,
                other_user.id,
                "agents",
            )

        assert exc_info.value.status_code == 404


# =============================================================================
# Tests for Selection Schema Validation
# =============================================================================

class TestSelectionSchemaValidation:
    """Tests for input validation in selection operations."""

    def test_rejects_duplicate_item_ids(self):
        """Should reject duplicate item IDs in replace request."""
        from app.schemas.selections import SelectionReplaceRequest
        from pydantic import ValidationError

        with pytest.raises(ValidationError) as exc_info:
            SelectionReplaceRequest(
                item_ids=["agent1", "agent2", "agent1"],  # Duplicate
                expected_version=1,
            )

        assert "duplicate" in str(exc_info.value).lower()

    def test_rejects_empty_item_id(self):
        """Should reject empty item IDs."""
        from app.schemas.selections import SelectionReplaceRequest
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            SelectionReplaceRequest(
                item_ids=["valid", "", "also-valid"],  # Empty string
                expected_version=1,
            )

    def test_rejects_item_id_too_long(self):
        """Should reject item IDs over 500 characters."""
        from app.schemas.selections import SelectionReplaceRequest
        from pydantic import ValidationError

        long_id = "a" * 501

        with pytest.raises(ValidationError):
            SelectionReplaceRequest(
                item_ids=[long_id],
                expected_version=1,
            )

    def test_rejects_version_zero(self):
        """Should reject expected_version of 0 (starts at 1)."""
        from app.schemas.selections import SelectionReplaceRequest
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            SelectionReplaceRequest(
                item_ids=["agent1"],
                expected_version=0,  # Invalid - must be >= 1
            )

    def test_rejects_version_negative(self):
        """Should reject negative expected_version."""
        from app.schemas.selections import SelectionReplaceRequest
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            SelectionReplaceRequest(
                item_ids=["agent1"],
                expected_version=-1,  # Invalid
            )


# =============================================================================
# Integration Tests with Dependency
# =============================================================================

class TestSelectionServiceDependency:
    """Tests for the dependency provider."""

    def test_get_selection_service_returns_instance(self, db_session):
        """Should return a SelectionService instance."""
        service = get_selection_service(db_session)

        assert isinstance(service, SelectionService)
        assert service.db == db_session


class TestIntegration:
    """Integration tests for SelectionService with full workflow."""

    def test_get_replace_roundtrip(
        self, db_engine, test_project, test_user
    ):
        """Test get -> replace -> get roundtrip workflow."""
        SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)
        db_session = SessionLocal()

        try:
            # Create initial state
            config = ProjectConfiguration(project_id=test_project.id)
            db_session.add(config)
            db_session.commit()

            agent_sel = ProjectAgentSelection(
                project_id=test_project.id,
                agent_id="initial-agent",
                sort_order=0,
            )
            db_session.add(agent_sel)
            db_session.commit()

            service = SelectionService(db_session)

            # Get initial state
            result1 = service.get_selections(
                test_project.id,
                test_user.id,
                "agents",
            )
            assert result1["item_ids"] == ["initial-agent"]
            initial_version = result1["version"]

            # Replace
            new_agents = ["agent-a", "agent-b"]
            result2 = service.replace_selections(
                test_project.id,
                test_user.id,
                "agents",
                new_agents,
                expected_version=initial_version,
            )
            assert result2["version"] == initial_version + 1

            # Get again
            result3 = service.get_selections(
                test_project.id,
                test_user.id,
                "agents",
            )
            assert result3["item_ids"] == new_agents
            assert result3["version"] == initial_version + 1

        finally:
            db_session.close()