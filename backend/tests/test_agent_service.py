"""Tests for AgentService and Agent Selection operations.

This test module verifies:
- Agent discovery from library
- Agent selection management (add, update, remove selections)
- Integration between AgentService and LibraryService
"""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4, UUID
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.database.session import Base
from app.models.project import Project, User
from app.models.selections import ProjectAgentSelection
from app.services.agent_service import AgentService
from app.services.library_service import LibraryService
from app.schemas.agents import (
    AgentBase,
    AgentDetail,
    AgentSelectionCreate,
    AgentSelectionUpdate,
)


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
def toolkit_repo_path(tmp_path):
    """Create a temporary toolkit repository for testing."""
    toolkit_path = tmp_path / "personal-agent-toolkit"

    agents_dir = toolkit_path / "agents"
    skills_dir = toolkit_path / "skills"
    agents_dir.mkdir(parents=True)
    skills_dir.mkdir(parents=True)

    # Create sample agents
    for agent_name in ["architect", "coder", "reviewer"]:
        agent_content = f"""# {agent_name.title()} Agent

## 1. Identity

**Name:** {agent_name.title()} Agent

**Role:** A test agent for {agent_name}

## Responsibilities

- Task one
- Task two

## Core Objectives

1. Objective one
2. Objective two

## Skills and Knowledge

- domain-modeling
- codebase-design
"""
        (agents_dir / f"{agent_name}.md").write_text(agent_content)

    # Initialize git repo
    import subprocess
    subprocess.run(["git", "init"], cwd=toolkit_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://github.com/suve2005/personal-agent-toolkit.git"],
        cwd=toolkit_path, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=toolkit_path, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=toolkit_path, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "add", "-A"],
        cwd=toolkit_path, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=toolkit_path, check=True, capture_output=True
    )

    return toolkit_path


@pytest.fixture
def library_service(db_session, toolkit_repo_path):
    """Create a LibraryService with a valid toolkit repository."""
    with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
        mock_get_path.return_value = str(toolkit_repo_path)
        return LibraryService(db_session)


@pytest.fixture
def agent_service(db_session, library_service):
    """Create an AgentService instance."""
    return AgentService(db_session, library_service)


# =============================================================================
# Tests for discover_agents
# =============================================================================

class TestDiscoverAgents:
    """Tests for the discover_agents method."""

    def test_discover_agents_returns_list_of_agent_base(
        self, agent_service, toolkit_repo_path
    ):
        """Should return list of AgentBase objects when library is available."""
        agents = agent_service.discover_agents()

        assert isinstance(agents, list)
        assert len(agents) == 3  # We created 3 test agents

        for agent in agents:
            assert isinstance(agent, AgentBase)
            assert isinstance(agent.id, str)
            assert isinstance(agent.name, str)

    def test_discover_agents_includes_correct_agent_ids(self, agent_service):
        """Should use filename (without .md) as agent IDs."""
        agents = agent_service.discover_agents()
        agent_ids = {agent.id for agent in agents}

        assert "architect" in agent_ids
        assert "coder" in agent_ids
        assert "reviewer" in agent_ids

    def test_discover_agents_returns_empty_when_library_unavailable(self, db_session):
        """Should return empty list when library is not available."""
        # Create agent service with mocked unavailable library
        with patch.object(LibraryService, "is_library_available", return_value=False):
            service = AgentService(db_session, MagicMock())
            agents = service.discover_agents()

            assert agents == []

    def test_discover_agents_extracts_description(self, agent_service):
        """Should extract description from agent file content."""
        agents = agent_service.discover_agents()

        architect = next((a for a in agents if a.id == "architect"), None)
        assert architect is not None
        assert architect.description is not None
        assert "Architect" in architect.description or "architect" in architect.description.lower()


# =============================================================================
# Tests for get_agent
# =============================================================================

class TestGetAgent:
    """Tests for the get_agent method."""

    def test_get_agent_returns_agent_detail(self, agent_service):
        """Should return AgentDetail for existing agent."""
        agent = agent_service.get_agent("architect")

        assert agent is not None
        assert isinstance(agent, AgentDetail)
        assert agent.id == "architect"

    def test_get_agent_extracts_identity_name(self, agent_service):
        """Should extract name from Identity section if present."""
        agent = agent_service.get_agent("architect")

        assert agent.name == "Architect Agent"

    def test_get_agent_extracts_responsibilities(self, agent_service):
        """Should extract responsibilities from agent file."""
        agent = agent_service.get_agent("architect")

        assert "Task one" in agent.responsibilities
        assert "Task two" in agent.responsibilities

    def test_get_agent_extracts_objectives(self, agent_service):
        """Should extract objectives from Core Objectives section."""
        agent = agent_service.get_agent("architect")

        assert "Objective one" in agent.objectives
        assert "Objective two" in agent.objectives

    def test_get_agent_extracts_skills(self, agent_service):
        """Should extract skills from Skills and Knowledge section."""
        agent = agent_service.get_agent("architect")

        assert "domain-modeling" in agent.skills

    def test_get_agent_returns_none_for_nonexistent_agent(
        self, agent_service, db_session
    ):
        """Should return None for agent not in library."""
        agent = agent_service.get_agent("nonexistent-agent")

        assert agent is None

    def test_get_agent_returns_none_when_library_unavailable(self, db_session):
        """Should return None when library is not available."""
        library_service = MagicMock()
        library_service.is_library_available.return_value = False
        service = AgentService(db_session, library_service)
        agent = service.get_agent("architect")

        assert agent is None


# =============================================================================
# Tests for add_agent_selection
# =============================================================================

class TestAddAgentSelection:
    """Tests for adding agent selections."""

    def test_add_agent_selection_creates_record(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should create a new ProjectAgentSelection record."""
        selection = AgentSelectionCreate(agent_id="architect")

        result = agent_service.add_agent_selection(
            str(test_project.id),
            selection,
        )

        assert result.project_id == test_project.id
        assert result.agent_id == "architect"
        assert result.sort_order == 0

        # Verify in database
        db_selection = (
            db_session.query(ProjectAgentSelection)
            .filter(
                ProjectAgentSelection.project_id == test_project.id,
                ProjectAgentSelection.agent_id == "architect",
            )
            .first()
        )
        assert db_selection is not None

    def test_add_agent_selection_fails_for_nonexistent_project(
        self, agent_service, test_user, db_session
    ):
        """Should raise 404 when project doesn't exist."""
        from fastapi import HTTPException

        selection = AgentSelectionCreate(agent_id="architect")
        nonexistent_project_id = uuid4()

        with pytest.raises(HTTPException) as exc_info:
            agent_service.add_agent_selection(
                str(nonexistent_project_id),
                selection,
            )

        assert exc_info.value.status_code == 404

    def test_add_agent_selection_fails_for_agent_not_in_library(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should raise 404 when agent not found in library."""
        from fastapi import HTTPException

        selection = AgentSelectionCreate(agent_id="nonexistent-agent")

        with pytest.raises(HTTPException) as exc_info:
            agent_service.add_agent_selection(
                str(test_project.id),
                selection,
            )

        assert exc_info.value.status_code == 404

    def test_add_agent_selection_rejects_duplicate(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should raise 409 when agent already selected for project."""
        from fastapi import HTTPException

        selection = AgentSelectionCreate(agent_id="architect")

        # Add first time - should succeed
        agent_service.add_agent_selection(str(test_project.id), selection)

        # Add again - should conflict
        with pytest.raises(HTTPException) as exc_info:
            agent_service.add_agent_selection(str(test_project.id), selection)

        assert exc_info.value.status_code == 409

    def test_add_agent_selection_accepts_uuid_string(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should accept project_id as UUID string."""
        selection = AgentSelectionCreate(agent_id="coder")

        result = agent_service.add_agent_selection(
            str(test_project.id),  # String UUID
            selection,
        )

        assert result.agent_id == "coder"


# =============================================================================
# Tests for update_agent_selection
# =============================================================================

class TestUpdateAgentSelection:
    """Tests for updating agent selections."""

    def test_update_agent_selection_sort_order(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should update sort_order of existing selection."""
        # First add a selection
        selection = AgentSelectionCreate(agent_id="architect")
        agent_service.add_agent_selection(str(test_project.id), selection)

        # Update sort_order
        update = AgentSelectionUpdate(sort_order=5)
        result = agent_service.update_agent_selection(
            str(test_project.id),
            "architect",
            update,
        )

        assert result.sort_order == 5

    def test_update_agent_selection_no_fields(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should succeed even when no update fields provided."""
        # First add a selection
        selection = AgentSelectionCreate(agent_id="architect")
        agent_service.add_agent_selection(str(test_project.id), selection)

        # Update with no fields
        update = AgentSelectionUpdate()
        result = agent_service.update_agent_selection(
            str(test_project.id),
            "architect",
            update,
        )

        # Should still return the selection
        assert result.agent_id == "architect"

    def test_update_agent_selection_fails_for_nonexistent_selection(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should raise 404 when selection doesn't exist."""
        from fastapi import HTTPException

        update = AgentSelectionUpdate(sort_order=5)

        with pytest.raises(HTTPException) as exc_info:
            agent_service.update_agent_selection(
                str(test_project.id),
                "nonexistent-agent",
                update,
            )

        assert exc_info.value.status_code == 404

    def test_update_agent_selection_only_updates_provided_fields(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should only update fields that are provided."""
        # First add a selection
        selection = AgentSelectionCreate(agent_id="architect")
        agent_service.add_agent_selection(str(test_project.id), selection)

        # Get initial state
        initial = agent_service.get_project_agent_selections(str(test_project.id))
        initial_sort_order = initial[0].sort_order

        # Update only sort_order
        update = AgentSelectionUpdate(sort_order=10)
        agent_service.update_agent_selection(
            str(test_project.id),
            "architect",
            update,
        )

        # Verify sort_order changed, sort_order is still as expected
        final = agent_service.get_project_agent_selections(str(test_project.id))
        assert final[0].sort_order == 10


# =============================================================================
# Tests for remove_agent_selection
# =============================================================================

class TestRemoveAgentSelection:
    """Tests for removing agent selections."""

    def test_remove_agent_selection_deletes_record(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should delete the selection record."""
        # Add selection first
        selection = AgentSelectionCreate(agent_id="architect")
        agent_service.add_agent_selection(str(test_project.id), selection)

        # Remove it
        agent_service.remove_agent_selection(str(test_project.id), "architect")

        # Verify deleted
        remaining = agent_service.get_project_agent_selections(str(test_project.id))
        assert len(remaining) == 0

    def test_remove_agent_selection_fails_for_nonexistent_selection(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should raise 404 when selection doesn't exist."""
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            agent_service.remove_agent_selection(
                str(test_project.id),
                "nonexistent-agent",
            )

        assert exc_info.value.status_code == 404

    def test_remove_agent_selection_fails_for_nonexistent_project(
        self, agent_service, test_user, db_session
    ):
        """Should raise 404 when project doesn't exist."""
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            agent_service.remove_agent_selection(
                str(uuid4()),
                "architect",
            )

        assert exc_info.value.status_code == 404


# =============================================================================
# Tests for clear_all_agent_selections
# =============================================================================

class TestClearAllAgentSelections:
    """Tests for clearing all agent selections."""

    def test_clear_all_agent_selections_removes_all(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should remove all selections for the project."""
        # Add multiple selections
        for agent_id in ["architect", "coder", "reviewer"]:
            selection = AgentSelectionCreate(agent_id=agent_id)
            agent_service.add_agent_selection(str(test_project.id), selection)

        # Clear all
        deleted_count = agent_service.clear_all_agent_selections(str(test_project.id))

        assert deleted_count == 3

        # Verify empty
        remaining = agent_service.get_project_agent_selections(str(test_project.id))
        assert len(remaining) == 0


# =============================================================================
# Tests for get_project_agent_selections
# =============================================================================

class TestGetProjectAgentSelections:
    """Tests for getting project agent selections."""

    def test_get_project_agent_selections_returns_list(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should return list of selections."""
        # Add some selections
        for agent_id in ["architect", "coder"]:
            selection = AgentSelectionCreate(agent_id=agent_id)
            agent_service.add_agent_selection(str(test_project.id), selection)

        result = agent_service.get_project_agent_selections(str(test_project.id))

        assert isinstance(result, list)
        assert len(result) == 2

    def test_get_project_agent_selections_respects_sort_order(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should return selections ordered by sort_order, then created_at."""
        # Add selections with specific order
        selection1 = AgentSelectionCreate(agent_id="architect")
        agent_service.add_agent_selection(str(test_project.id), selection1)

        selection2 = AgentSelectionCreate(agent_id="coder")
        agent_service.add_agent_selection(str(test_project.id), selection2)

        # Update sort orders
        from app.schemas.agents import AgentSelectionUpdate
        agent_service.update_agent_selection(str(test_project.id), "architect", AgentSelectionUpdate(sort_order=5))
        agent_service.update_agent_selection(str(test_project.id), "coder", AgentSelectionUpdate(sort_order=0))

        result = agent_service.get_project_agent_selections(str(test_project.id))

        # coder should come first due to lower sort_order
        assert result[0].agent_id == "coder"
        assert result[1].agent_id == "architect"


# =============================================================================
# Tests for select_all_agents
# =============================================================================

class TestSelectAllAgents:
    """Tests for select_all_agents method."""

    def test_select_all_agents_selects_all_discovered_agents(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should select all agents discovered from library."""
        result = agent_service.select_all_agents(str(test_project.id))

        assert "selected_count" in result
        assert result["selected_count"] == 3  # 3 test agents

        # Verify all are selected
        selections = agent_service.get_project_agent_selections(str(test_project.id))
        assert len(selections) == 3

    def test_select_all_agents_clears_existing_first(
        self, agent_service, test_project, test_user, db_session
    ):
        """Should clear existing selections before selecting all."""
        # Add an initial selection
        selection = AgentSelectionCreate(agent_id="architect")
        agent_service.add_agent_selection(str(test_project.id), selection)

        # Select all
        result = agent_service.select_all_agents(str(test_project.id))

        # Should have all agents
        assert result["selected_count"] == 3

        # Original "architect" should still be there (it's in discovered agents)
        selections = agent_service.get_project_agent_selections(str(test_project.id))
        agent_ids = {s.agent_id for s in selections}
        assert "architect" in agent_ids


# =============================================================================
# Tests for Schema Validation
# =============================================================================

class TestAgentSchemas:
    """Tests for Pydantic schemas."""

    def test_agent_selection_create_validation(self):
        """Should validate AgentSelectionCreate schema."""
        selection = AgentSelectionCreate(agent_id="test-agent")

        assert selection.agent_id == "test-agent"

    def test_agent_selection_update_validation(self):
        """Should validate AgentSelectionUpdate schema."""
        update = AgentSelectionUpdate(sort_order=10)

        assert update.sort_order == 10

    def test_agent_selection_update_optional_fields(self):
        """Should have None as default for optional fields."""
        update = AgentSelectionUpdate()

        assert update.sort_order is None

    def test_agent_detail_extraction(self, agent_service):
        """Should extract all detail fields from agent file."""
        agent = agent_service.get_agent("architect")

        assert agent.id == "architect"
        assert agent.name == "Architect Agent"
        assert agent.description is not None
        assert len(agent.responsibilities) > 0
        assert len(agent.objectives) > 0
        assert "domain-modeling" in agent.skills


# =============================================================================
# Integration Tests
# =============================================================================

class TestAgentServiceIntegration:
    """Integration tests for AgentService."""

    def test_full_selection_workflow(
        self, agent_service, test_project, test_user, db_session
    ):
        """Test complete workflow: add, get, update, remove selections."""
        # Add
        selection = AgentSelectionCreate(agent_id="architect")
        added = agent_service.add_agent_selection(str(test_project.id), selection)
        assert added.agent_id == "architect"

        # Get list
        selections = agent_service.get_project_agent_selections(str(test_project.id))
        assert len(selections) == 1
        assert selections[0].agent_id == "architect"

        # Update
        update = AgentSelectionUpdate(sort_order=5)
        updated = agent_service.update_agent_selection(
            str(test_project.id), "architect", update
        )
        assert updated.sort_order == 5

        # Remove
        agent_service.remove_agent_selection(str(test_project.id), "architect")

        # Verify empty
        selections = agent_service.get_project_agent_selections(str(test_project.id))
        assert len(selections) == 0

    def test_agent_service_integration_with_library_service(
        self, agent_service, library_service, db_session
    ):
        """Test that AgentService correctly uses LibraryService."""
        # AgentService should use LibraryService to check agent existence
        assert library_service.is_library_available()

        # Get agents from library
        agents = agent_service.discover_agents()
        assert len(agents) > 0

        # Verify agents are real from library
        for agent in agents:
            detail = agent_service.get_agent(agent.id)
            assert detail is not None
            assert detail.id == agent.id