"""Tests for SkillService and Skill Selection operations.

This test module verifies:
- Skill discovery from library
- Skill selection management (add, update, remove selections)
- Skill dependency checking and validation
- Domain filtering for skills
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
from app.models.selections import ProjectSkillSelection
from app.services.skill_service import SkillService
from app.services.library_service import LibraryService
from app.schemas.skills import (
    SkillBase,
    SkillDetail,
    SkillSelectionCreate,
    SkillSelectionUpdate,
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
    """Create a temporary toolkit repository with skills."""
    toolkit_path = tmp_path / "personal-agent-toolkit"

    agents_dir = toolkit_path / "agents"
    skills_dir = toolkit_path / "skills"
    agents_dir.mkdir(parents=True)
    skills_dir.mkdir(parents=True)

    # Create sample agents
    for agent_name in ["architect", "coder"]:
        agent_content = f"""# {agent_name.title()} Agent

## 1. Identity

**Name:** {agent_name.title()} Agent
"""
        (agents_dir / f"{agent_name}.md").write_text(agent_content)

    # Create skill domains
    domains = {
        "01-requirements-planning": "requirements-planning",
        "02-architecture-design": "architecture-design",
        "03-software-engineering": "software-engineering",
        "04-backend": "backend",
        "05-testing-verification": "testing-verification",
    }

    for domain_dir, domain_name in domains.items():
        domain_path = skills_dir / domain_dir
        domain_path.mkdir(parents=True)

        # Create a skill in each domain
        skill_dir = domain_path / f"{domain_name}-skill"
        skill_dir.mkdir()

        skill_content = f"""---
name: {domain_name.title()} Skill
description: A skill for {domain_name}
capabilities:
  - task-completion
  - code-generation
dependencies:
  - {domains.get("01-requirements-planning", "other-domain")}/requirements-planning-skill
---

## Capabilities

- Executes tasks reliably
- Provides structured output
"""
        (skill_dir / "SKILL.md").write_text(skill_content)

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
def skill_service(db_session, library_service):
    """Create a SkillService instance."""
    return SkillService(db_session, library_service)


# =============================================================================
# Tests for discover_skills
# =============================================================================

class TestDiscoverSkills:
    """Tests for the discover_skills method."""

    def test_discover_skills_returns_list_of_skill_base(
        self, skill_service, toolkit_repo_path
    ):
        """Should return list of SkillBase objects when library is available."""
        skills = skill_service.discover_skills()

        assert isinstance(skills, list)
        assert len(skills) == 5  # We created 5 test skills

        for skill in skills:
            assert isinstance(skill, SkillBase)
            assert isinstance(skill.id, str)
            assert isinstance(skill.name, str)

    def test_discover_skills_with_domain_filter(self, skill_service):
        """Should filter skills by domain when provided."""
        # Discover all skills
        all_skills = skill_service.discover_skills()
        all_domains = {s.domain for s in all_skills if s.domain}

        # Discover skills from a specific domain
        req_planning_skills = skill_service.discover_skills(domain="requirements-planning")

        for skill in req_planning_skills:
            assert skill.domain == "requirements-planning"

    def test_discover_skills_returns_empty_when_library_unavailable(self, db_session):
        """Should return empty list when library is not available."""
        with patch.object(LibraryService, "is_library_available", return_value=False):
            service = SkillService(db_session, MagicMock())
            skills = service.discover_skills()

            assert skills == []

    def test_discover_skills_includes_domain_info(self, skill_service):
        """Should include domain information in discovered skills."""
        skills = skill_service.discover_skills()

        skills_with_domain = [s for s in skills if s.domain]
        assert len(skills_with_domain) > 0

        for skill in skills_with_domain:
            assert skill.domain is not None


# =============================================================================
# Tests for get_skill
# =============================================================================

class TestGetSkill:
    """Tests for the get_skill method."""

    def test_get_skill_returns_skill_detail(self, skill_service):
        """Should return SkillDetail for existing skill."""
        skill = skill_service.get_skill("requirements-planning/requirements-planning-skill")

        assert skill is not None
        assert isinstance(skill, SkillDetail)
        assert skill.id == "requirements-planning/requirements-planning-skill"

    def test_get_skill_extracts_capabilities(self, skill_service):
        """Should extract capabilities from skill file."""
        skill = skill_service.get_skill("requirements-planning/requirements-planning-skill")

        assert skill is not None
        assert len(skill.capabilities) > 0
        assert "task-completion" in skill.capabilities

    def test_get_skill_extracts_dependencies(self, skill_service):
        """Should extract dependencies from skill file."""
        skill = skill_service.get_skill("architecture-design/architecture-design-skill")

        assert skill is not None
        # Dependencies are parsed from frontmatter
        assert skill.dependencies is not None

    def test_get_skill_returns_none_for_nonexistent_skill(
        self, skill_service, db_session
    ):
        """Should return None for skill not in library."""
        skill = skill_service.get_skill("nonexistent/nonexistent-skill")

        assert skill is None

    def test_get_skill_returns_none_when_library_unavailable(self, db_session):
        """Should return None when library is not available."""
        with patch.object(LibraryService, "is_library_available", return_value=False):
            service = SkillService(db_session, MagicMock())
            skill = service.get_skill("requirements-planning/requirements-planning-skill")

            assert skill is None


# =============================================================================
# Tests for get_domains
# =============================================================================

class TestGetDomains:
    """Tests for the get_domains method."""

    def test_get_domains_returns_list_of_domain_names(self, skill_service):
        """Should return list of domain names."""
        domains = skill_service.get_domains()

        assert isinstance(domains, list)
        assert len(domains) == 5  # We created 5 test domains

    def test_get_domains_are_sorted(self, skill_service):
        """Should return domains in sorted order."""
        domains = skill_service.get_domains()

        # Check sorting (domain names should be sorted)
        assert domains == sorted(domains)

    def test_get_domains_returns_empty_when_library_unavailable(self, db_session):
        """Should return empty list when library is not available."""
        with patch.object(LibraryService, "is_library_available", return_value=False):
            service = SkillService(db_session, MagicMock())
            domains = service.get_domains()

            assert domains == []


# =============================================================================
# Tests for check_dependencies
# =============================================================================

class TestCheckDependencies:
    """Tests for the check_dependencies method."""

    def test_check_dependencies_returns_empty_for_skills_with_no_deps(
        self, skill_service, db_session, toolkit_repo_path
    ):
        """Should return empty dict for skills without dependencies."""
        # Create a skill file without dependencies
        skills_dir = toolkit_repo_path / "skills"
        test_domain = skills_dir / "06-testing-verification"
        test_domain.mkdir(parents=True, exist_ok=True)
        test_skill = test_domain / "test-no-deps-skill"
        test_skill.mkdir(parents=True, exist_ok=True)

        skill_content = """---
name: No Deps Skill
description: A skill without dependencies
---

## Capabilities
- Standalone skill
"""
        (test_skill / "SKILL.md").write_text(skill_content)

        # Create a mock DB query result
        mock_skills = [
            MagicMock(id="testing-verification/test-no-deps-skill"),
        ]

        with patch.object(skill_service, "discover_skills", return_value=mock_skills):
            with patch.object(skill_service, "get_skill") as mock_get_skill:
                mock_get_skill.return_value = MagicMock(
                    dependencies=[],
                )
                result = skill_service.check_dependencies(["testing-verification/test-no-deps-skill"])

                assert result == {}

    def test_check_dependencies_detects_missing_deps(self, skill_service):
        """Should detect and report missing dependencies."""
        # We need skills that have dependencies that don't exist in our mock
        mock_skills = [
            MagicMock(id="architect/architect-skill"),
        ]

        with patch.object(skill_service, "discover_skills", return_value=mock_skills):
            with patch.object(skill_service, "get_skill") as mock_get_skill:
                # Return a skill with a missing dependency
                mock_get_skill.return_value = MagicMock(
                    dependencies=["nonexistent/skill"],
                )
                result = skill_service.check_dependencies(["architect/architect-skill"])

                assert "architect/architect-skill" in result
                assert "nonexistent/skill" in result["architect/architect-skill"]


# =============================================================================
# Tests for add_skill_selection
# =============================================================================

class TestAddSkillSelection:
    """Tests for adding skill selections."""

    def test_add_skill_selection_creates_record(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should create a new ProjectSkillSelection record."""
        selection = SkillSelectionCreate(
            skill_id="requirements-planning/requirements-planning-skill"
        )

        result = skill_service.add_skill_selection(str(test_project.id), selection)

        assert result.project_id == test_project.id
        assert result.skill_id == "requirements-planning/requirements-planning-skill"
        assert result.sort_order == 0

    def test_add_skill_selection_fails_for_nonexistent_project(
        self, skill_service, test_user, db_session
    ):
        """Should raise 404 when project doesn't exist."""
        from fastapi import HTTPException

        selection = SkillSelectionCreate(
            skill_id="requirements-planning/requirements-planning-skill"
        )

        with pytest.raises(HTTPException) as exc_info:
            skill_service.add_skill_selection(str(uuid4()), selection)

        assert exc_info.value.status_code == 404

    def test_add_skill_selection_fails_for_skill_not_in_library(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should raise 404 when skill not found in library."""
        from fastapi import HTTPException

        selection = SkillSelectionCreate(skill_id="nonexistent/skill")

        with pytest.raises(HTTPException) as exc_info:
            skill_service.add_skill_selection(str(test_project.id), selection)

        assert exc_info.value.status_code == 404

    def test_add_skill_selection_rejects_duplicate(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should raise 409 when skill already selected for project."""
        from fastapi import HTTPException, IntegrityError

        # First create the selection directly to avoid library check
        db_selection = ProjectSkillSelection(
            project_id=test_project.id,
            skill_id="requirements-planning/requirements-planning-skill",
            sort_order=0,
        )
        db_session.add(db_selection)
        db_session.commit()

        # Try to add again - should get IntegrityError
        with pytest.raises(HTTPException) as exc_info:
            selection = SkillSelectionCreate(
                skill_id="requirements-planning/requirements-planning-skill"
            )
            skill_service.add_skill_selection(str(test_project.id), selection)

        assert exc_info.value.status_code == 409


# =============================================================================
# Tests for update_skill_selection
# =============================================================================

class TestUpdateSkillSelection:
    """Tests for updating skill selections."""

    def test_update_skill_selection_sort_order(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should update sort_order of existing selection."""
        # Create selection directly
        db_selection = ProjectSkillSelection(
            project_id=test_project.id,
            skill_id="requirements-planning/requirements-planning-skill",
            sort_order=0,
        )
        db_session.add(db_selection)
        db_session.commit()

        # Update sort_order
        update = SkillSelectionUpdate(sort_order=5)
        result = skill_service.update_skill_selection(
            str(test_project.id),
            "requirements-planning/requirements-planning-skill",
            update,
        )

        assert result.sort_order == 5

    def test_update_skill_selection_fails_for_nonexistent_selection(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should raise 404 when selection doesn't exist."""
        from fastapi import HTTPException

        update = SkillSelectionUpdate(sort_order=5)

        with pytest.raises(HTTPException) as exc_info:
            skill_service.update_skill_selection(
                str(test_project.id),
                "nonexistent/skill",
                update,
            )

        assert exc_info.value.status_code == 404


# =============================================================================
# Tests for remove_skill_selection
# =============================================================================

class TestRemoveSkillSelection:
    """Tests for removing skill selections."""

    def test_remove_skill_selection_deletes_record(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should delete the selection record."""
        # Create selection directly
        db_selection = ProjectSkillSelection(
            project_id=test_project.id,
            skill_id="requirements-planning/requirements-planning-skill",
            sort_order=0,
        )
        db_session.add(db_selection)
        db_session.commit()

        # Remove it
        skill_service.remove_skill_selection(
            str(test_project.id), "requirements-planning/requirements-planning-skill"
        )

        # Verify deleted
        remaining = (
            db_session.query(ProjectSkillSelection)
            .filter(ProjectSkillSelection.project_id == test_project.id)
            .all()
        )
        assert len(remaining) == 0

    def test_remove_skill_selection_fails_for_nonexistent_selection(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should raise 404 when selection doesn't exist."""
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            skill_service.remove_skill_selection(str(test_project.id), "nonexistent/skill")

        assert exc_info.value.status_code == 404


# =============================================================================
# Tests for clear_all_skill_selections
# =============================================================================

class TestClearAllSkillSelections:
    """Tests for clearing all skill selections."""

    def test_clear_all_skill_selections_removes_all(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should remove all selections for the project."""
        # Create multiple selections
        for skill_id in [
            "requirements-planning/requirements-planning-skill",
            "architecture-design/architecture-design-skill",
        ]:
            db_selection = ProjectSkillSelection(
                project_id=test_project.id,
                skill_id=skill_id,
                sort_order=0,
            )
            db_session.add(db_selection)
        db_session.commit()

        # Clear all
        deleted_count = skill_service.clear_all_skill_selections(str(test_project.id))

        assert deleted_count == 2

        # Verify empty
        remaining = (
            db_session.query(ProjectSkillSelection)
            .filter(ProjectSkillSelection.project_id == test_project.id)
            .all()
        )
        assert len(remaining) == 0


# =============================================================================
# Tests for get_project_skill_selections
# =============================================================================

class TestGetProjectSkillSelections:
    """Tests for getting project skill selections."""

    def test_get_project_skill_selections_returns_list(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should return list of selections."""
        # Create selections
        for skill_id in [
            "requirements-planning/requirements-planning-skill",
            "architecture-design/architecture-design-skill",
        ]:
            db_selection = ProjectSkillSelection(
                project_id=test_project.id,
                skill_id=skill_id,
                sort_order=0,
            )
            db_session.add(db_selection)
        db_session.commit()

        result = skill_service.get_project_skill_selections(str(test_project.id))

        assert isinstance(result, list)
        assert len(result) == 2

    def test_get_project_skill_selections_respects_sort_order(
        self, skill_service, test_project, test_user, db_session
    ):
        """Should return selections ordered by sort_order, then created_at."""
        # Create selections
        for i, skill_id in enumerate([
            "requirements-planning/requirements-planning-skill",
            "architecture-design/architecture-design-skill",
        ]):
            db_selection = ProjectSkillSelection(
                project_id=test_project.id,
                skill_id=skill_id,
                sort_order=i,
            )
            db_session.add(db_selection)
        db_session.commit()

        result = skill_service.get_project_skill_selections(str(test_project.id))

        assert len(result) == 2
        assert result[0].sort_order <= result[1].sort_order


# =============================================================================
# Tests for select_all_skills
# =============================================================================

class TestSelectAllSkills:
    """Tests for select_all_skills method."""

    def test_select_all_skills_selects_all_discovered_skills(
        self, skill_service, test_project, test_user, db_session, toolkit_repo_path
    ):
        """Should select all skills discovered from library."""
        result = skill_service.select_all_skills(str(test_project.id))

        assert "selected_count" in result
        assert result["selected_count"] == 5  # 5 test skills

        # Verify all are selected
        selections = skill_service.get_project_skill_selections(str(test_project.id))
        assert len(selections) == 5


# =============================================================================
# Tests for Domain Mapping
# =============================================================================

class TestDomainMapping:
    """Tests for domain name mapping."""

    def test_domain_name_extraction(self, skill_service):
        """Should correctly map directory names to domain names."""
        # Test the _get_domain_name method
        assert skill_service._get_domain_name("01-requirements-planning") == "requirements-planning"
        assert skill_service._get_domain_name("02-architecture-design") == "architecture-design"
        assert skill_service._get_domain_name("nonexistent") == "nonexistent"

    def test_discover_skills_maps_domains_correctly(self, skill_service):
        """Should include correctly mapped domain names in discovered skills."""
        skills = skill_service.discover_skills()

        skills_with_domains = [s for s in skills if s.domain]
        for skill in skills_with_domains:
            # Domain should not contain directory prefix like "01-"
            assert not skill.domain.startswith("0")


# =============================================================================
# Tests for Schema Validation
# =============================================================================

class TestSkillSchemas:
    """Tests for Pydantic schemas."""

    def test_skill_selection_create_validation(self):
        """Should validate SkillSelectionCreate schema."""
        selection = SkillSelectionCreate(
            skill_id="requirements-planning/test-skill"
        )

        assert selection.skill_id == "requirements-planning/test-skill"

    def test_skill_selection_update_validation(self):
        """Should validate SkillSelectionUpdate schema."""
        update = SkillSelectionUpdate(sort_order=10)

        assert update.sort_order == 10

    def test_skill_selection_update_optional_fields(self):
        """Should have None as default for optional fields."""
        update = SkillSelectionUpdate()

        assert update.sort_order is None

    def test_skill_base_validation(self):
        """Should validate SkillBase schema."""
        skill = SkillBase(
            id="testing/test-skill",
            name="Test Skill",
            description="A test skill",
            domain="testing",
        )

        assert skill.id == "testing/test-skill"
        assert skill.name == "Test Skill"
        assert skill.description == "A test skill"
        assert skill.domain == "testing"


# =============================================================================
# Integration Tests
# =============================================================================

class TestSkillServiceIntegration:
    """Integration tests for SkillService."""

    def test_full_workflow(
        self, skill_service, test_project, test_user, db_session, toolkit_repo_path
    ):
        """Test complete workflow: discover, select, update, remove skills."""
        # Discover skills
        all_skills = skill_service.discover_skills()
        assert len(all_skills) > 0

        # Select a skill
        skill_to_select = all_skills[0].id
        selection = SkillSelectionCreate(skill_id=skill_to_select)
        added = skill_service.add_skill_selection(str(test_project.id), selection)

        # Get selected skills
        selected = skill_service.get_project_skill_selections(str(test_project.id))
        assert len(selected) == 1
        assert selected[0].skill_id == skill_to_select

        # Update sort_order
        update = SkillSelectionUpdate(sort_order=5)
        updated = skill_service.update_skill_selection(
            str(test_project.id), skill_to_select, update
        )
        assert updated.sort_order == 5

        # Remove
        skill_service.remove_skill_selection(str(test_project.id), skill_to_select)

        # Verify empty
        remaining = skill_service.get_project_skill_selections(str(test_project.id))
        assert len(remaining) == 0

    def test_skill_service_uses_library_service(
        self, skill_service, library_service, db_session
    ):
        """Test that SkillService correctly uses LibraryService."""
        # SkillService should use LibraryService to check availability
        assert library_service.is_library_available()

        # Get skills from library
        skills = skill_service.discover_skills()
        assert len(skills) > 0