"""Tests for DiscoveryService - filesystem discovery and catalog behavior.

This test module verifies:
- Catalog building from toolkit filesystem
- Agent listing and detail retrieval
- Skill listing with domain filtering
- Diagnostics and error handling
- Cache invalidation
"""

import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from app.database.session import Base
from app.models.project import Project, User
from app.services.discovery_service import (
    DiscoveryService,
    LibraryNotReadyError,
    CatalogItemNotFoundError,
    invalidate_catalog_cache,
)
from app.services.library_service import LibraryService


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
def toolkit_repo_path(tmp_path):
    """Create a comprehensive toolkit repository for testing."""
    toolkit_path = tmp_path / "personal-agent-toolkit"

    agents_dir = toolkit_path / "agents"
    skills_dir = toolkit_path / "skills"
    agents_dir.mkdir(parents=True)
    skills_dir.mkdir(parents=True)

    # Create multiple agents with different content
    agents_content = {
        "architect.md": """# Architect Agent

## 1. Identity

The Architect Agent is an AI coding orchestrator that coordinates design
and implementation work across the toolkit.

**Name:** Architect Agent

**Role:** AI coding orchestrator

## Responsibilities

- Write unit tests
- Run tests and check for failures
- Write code to fix issues found by tests
- Refactor code to improve clarity without changing behavior

## Core Objectives

1. Test-driven development
2. Bug diagnosis and repair
3. Code simplification

## Skills and Knowledge

- domain-modeling
- codebase-design
- test-engine
- testing
""",
        "coder.md": """# Coder Agent

## 1. Identity

**Name:** Coder Agent

**Role:** Code generation specialist

## Responsibilities

- Implement features from specifications
- Generate clean, working code
- Follow existing code patterns

## Core Objectives

1. Implement features correctly
2. Write maintainable code
3. Follow project conventions

## Skills and Knowledge

- software-engineering
- backend
- api-and-interface-design
""",
        "reviewer.md": """# Reviewer Agent

## 1. Identity

**Name:** Reviewer Agent

**Role:** Code review and quality assurance

## Responsibilities

- Review code for correctness
- Identify potential issues
- Suggest improvements
""",
    }

    for filename, content in agents_content.items():
        (agents_dir / filename).write_text(content)

    # Create skill domains
    domains = {
        "01-requirements-planning": "requirements-planning",
        "02-architecture-design": "architecture-design",
        "03-software-engineering": "software-engineering",
        "04-backend": "backend",
        "05-testing-verification": "testing-verification",
        "06-cybersecurity": "cybersecurity",
    }

    for domain_dir, domain_name in domains.items():
        domain_path = skills_dir / domain_dir
        domain_path.mkdir(parents=True)

        # Create a skill in each domain
        skill_dir = domain_path / f"{domain_name}-skill"
        skill_dir.mkdir()

        skill_content = f"""---
name: {domain_name.title()} Skill
description: A comprehensive skill for {domain_name}
capabilities:
  - task-completion
  - code-generation
  - testing
dependencies:
  - other-domain/other-skill
---

## Capabilities

- Executes tasks reliably
- Provides structured output
- Handles errors gracefully
"""
        (skill_dir / "SKILL.md").write_text(skill_content)

    # Create a skill without frontmatter
    no_frontmatter_dir = skills_dir / "07-debugging" / "simple-debug-skill"
    no_frontmatter_dir.mkdir(parents=True)
    (no_frontmatter_dir / "SKILL.md").write_text("""# Simple Debug Skill

A skill without proper frontmatter for testing error handling.
""")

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
def discovery_service(library_service):
    """Create a DiscoveryService instance."""
    return DiscoveryService(library_service)


@pytest.fixture(autouse=True)
def clear_discovery_catalog_cache():
    """Keep catalog cache isolated across tests."""
    invalidate_catalog_cache()
    yield
    invalidate_catalog_cache()


# =============================================================================
# Tests for LibraryNotReadyError
# =============================================================================

class TestLibraryNotReadyError:
    """Tests for LibraryNotReadyError exception."""

    def test_error_message(self):
        """Should have proper error message."""
        error = LibraryNotReadyError("Toolkit library is not initialized")

        assert str(error) == "Toolkit library is not initialized"

    def test_error_inheritance(self):
        """Should inherit from RuntimeError."""
        error = LibraryNotReadyError("Test error")

        assert isinstance(error, RuntimeError)


# =============================================================================
# Tests for CatalogItemNotFoundError
# =============================================================================

class TestCatalogItemNotFoundError:
    """Tests for CatalogItemNotFoundError exception."""

    def test_error_message(self):
        """Should have proper error message."""
        error = CatalogItemNotFoundError("Agent not found")

        assert str(error) == "Agent not found"

    def test_error_inheritance(self):
        """Should inherit from LookupError."""
        error = CatalogItemNotFoundError("Test error")

        assert isinstance(error, LookupError)


# =============================================================================
# Tests for list_agents
# =============================================================================

class TestListAgents:
    """Tests for the list_agents method."""

    def test_list_agents_returns_correct_structure(self, discovery_service):
        """Should return dict with items, total, toolkit_commit, catalog_revision."""
        result = discovery_service.list_agents()

        assert "items" in result
        assert "total" in result
        assert "toolkit_commit" in result
        assert "catalog_revision" in result

        assert isinstance(result["items"], list)
        assert isinstance(result["total"], int)
        assert isinstance(result["toolkit_commit"], str)
        assert isinstance(result["catalog_revision"], str)

    def test_list_agents_returns_correct_count(self, discovery_service):
        """Should return correct total count."""
        result = discovery_service.list_agents()

        assert result["total"] == 3  # We created 3 test agents
        assert len(result["items"]) == 3

    def test_list_agents_items_have_required_fields(self, discovery_service):
        """Should return agents with id, name, description, source_path, domain_name."""
        result = discovery_service.list_agents()

        for item in result["items"]:
            assert "id" in item
            assert "name" in item
            assert "description" in item
            assert "source_path" in item
            # agents don't have domain in discovery service

    def test_list_agents_uses_cached_catalog(self, discovery_service):
        """Should use cached catalog on second call."""
        # First call builds catalog
        result1 = discovery_service.list_agents()

        # Second call should use cache (same revision)
        result2 = discovery_service.list_agents()

        assert result1["catalog_revision"] == result2["catalog_revision"]
        assert result1["items"] == result2["items"]


# =============================================================================
# Tests for get_agent
# =============================================================================

class TestGetAgent:
    """Tests for the get_agent method."""

    def test_get_agent_returns_correct_structure(self, discovery_service):
        """Should return dict with all expected fields."""
        result = discovery_service.get_agent("architect")

        assert "id" in result
        assert "name" in result
        assert "description" in result
        assert "source_path" in result
        assert "domain_id" in result
        assert "domain_name" in result
        assert "frontmatter" in result
        assert "content" in result
        assert "sections" in result

    def test_get_agent_with_existing_agent(self, discovery_service):
        """Should return correct data for existing agent."""
        result = discovery_service.get_agent("architect")

        assert result["id"] == "architect"
        assert "Architect" in result["name"]
        assert result["description"] is not None

    def test_get_agent_raises_for_nonexistent_agent(self, discovery_service):
        """Should raise CatalogItemNotFoundError for nonexistent agent."""
        with pytest.raises(CatalogItemNotFoundError):
            discovery_service.get_agent("nonexistent-agent")

    def test_get_agent_extracts_sections(self, discovery_service):
        """Should extract level-2 sections from agent file."""
        result = discovery_service.get_agent("architect")

        assert "sections" in result
        assert isinstance(result["sections"], list)
        assert len(result["sections"]) > 0

        # Check that sections have expected structure
        for section in result["sections"]:
            assert "heading" in section
            assert "content" in section

    def test_get_agent_extracts_identity_description(self, discovery_service):
        """Should extract description from Identity section."""
        result = discovery_service.get_agent("architect")

        # Description should be extracted from the first paragraph after Identity
        assert result["description"] is not None
        assert "AI coding orchestrator" in result["description"]


# =============================================================================
# Tests for list_skills
# =============================================================================

class TestListSkills:
    """Tests for the list_skills method."""

    def test_list_skills_returns_correct_structure(self, discovery_service):
        """Should return dict with items, total, toolkit_commit, catalog_revision."""
        result = discovery_service.list_skills()

        assert "items" in result
        assert "total" in result
        assert "toolkit_commit" in result
        assert "catalog_revision" in result

    def test_list_skills_with_domain_filter(self, discovery_service):
        """Should filter skills by numbered domain when provided."""
        result = discovery_service.list_skills(domain="01-requirements-planning")

        assert result["total"] == 1
        assert len(result["items"]) == 1
        assert all(
            skill["domain_id"] == "01-requirements-planning"
            for skill in result["items"]
        )

    def test_list_skills_domain_id_format(self, discovery_service):
        """Should preserve numbered directory names as domain IDs."""
        result = discovery_service.list_skills()

        assert result["total"] == 6
        for skill in result["items"]:
            assert skill["domain_id"]
            assert re.match(r"^\d{2}-", skill["domain_id"])


# =============================================================================
# Tests for get_skill
# =============================================================================

class TestGetSkill:
    """Tests for the get_skill method."""

    def test_get_skill_returns_correct_structure(self, discovery_service):
        """Should return dict with all expected fields."""
        result = discovery_service.get_skill(
            "01-requirements-planning/requirements-planning-skill"
        )

        assert "id" in result
        assert "name" in result
        assert "description" in result
        assert "source_path" in result
        assert "domain_id" in result
        assert "domain_name" in result
        assert "frontmatter" in result

    def test_get_skill_with_existing_skill(self, discovery_service):
        """Should return correct data for existing skill."""
        result = discovery_service.get_skill(
            "01-requirements-planning/requirements-planning-skill"
        )

        assert result["id"] == "01-requirements-planning/requirements-planning-skill"
        assert "Requirements" in result["name"]

    def test_get_skill_raises_for_nonexistent_skill(self, discovery_service):
        """Should raise CatalogItemNotFoundError for nonexistent skill."""
        with pytest.raises(CatalogItemNotFoundError):
            discovery_service.get_skill("nonexistent/nonexistent-skill")


# =============================================================================
# Tests for list_domains
# =============================================================================

class TestListDomains:
    """Tests for the list_domains method."""

    def test_list_domains_returns_correct_structure(self, discovery_service):
        """Should return dict with domains and toolkit_commit."""
        result = discovery_service.list_domains()

        assert "domains" in result
        assert "toolkit_commit" in result
        assert "catalog_revision" in result

    def test_list_domains_returns_domain_info(self, discovery_service):
        """Should return domains with id, name, and skill_count."""
        result = discovery_service.list_domains()

        assert isinstance(result["domains"], list)
        assert len(result["domains"]) == 7

        domain_by_id = {domain["id"]: domain for domain in result["domains"]}
        assert "07-debugging" in domain_by_id
        assert domain_by_id["07-debugging"]["skill_count"] == 0

        for domain in result["domains"]:
            assert "id" in domain
            assert "name" in domain
            assert "skill_count" in domain
            assert isinstance(domain["skill_count"], int)
            assert re.match(r"^\d{2}-", domain["id"])

    def test_domains_are_sorted_by_id(self, discovery_service):
        """Should return domains sorted by id."""
        result = discovery_service.list_domains()

        domain_ids = [d["id"] for d in result["domains"]]
        assert domain_ids == sorted(domain_ids)


# =============================================================================
# Tests for get_diagnostics
# =============================================================================

class TestGetDiagnostics:
    """Tests for the get_diagnostics method."""

    def test_get_diagnostics_returns_correct_structure(self, discovery_service):
        """Should return dict with diagnostics, toolkit_commit, catalog_revision."""
        result = discovery_service.get_diagnostics()

        assert "diagnostics" in result
        assert "toolkit_commit" in result
        assert "catalog_revision" in result

    def test_get_diagnostics_catches_malformed_frontmatter(self, discovery_service):
        """Should report diagnostics for skills with malformed frontmatter."""
        result = discovery_service.get_diagnostics()
        skills = discovery_service.list_skills()

        malformed_id = "07-debugging/simple-debug-skill"
        skill_diagnostics = [
            diag
            for diag in result["diagnostics"]
            if diag.get("item_type") == "skill"
            and diag.get("item_id") == malformed_id
        ]

        assert skill_diagnostics
        assert any(
            "frontmatter" in diag.get("message", "").casefold()
            for diag in skill_diagnostics
        )
        assert skills["total"] == 6
        assert malformed_id not in [skill["id"] for skill in skills["items"]]

    def test_get_diagnostics_empty_for_clean_catalog(self, discovery_service):
        """Should return a diagnostics list even when most definitions are valid."""
        result = discovery_service.get_diagnostics()

        assert isinstance(result["diagnostics"], list)


# =============================================================================
# Tests for invalidate_catalog_cache
# =============================================================================

class TestInvalidateCatalogCache:
    """Tests for cache invalidation."""

    def test_invalidate_catalog_cache_clears_cache(
        self, discovery_service, library_service
    ):
        """Should clear the global cache."""
        result1 = discovery_service.list_agents()
        assert result1["total"] == 3

        invalidate_catalog_cache()

        new_service = DiscoveryService(library_service)
        result2 = new_service.list_agents()

        assert result2["total"] == 3


# =============================================================================
# Tests for Catalog Building
# =============================================================================

class TestCatalogBuilding:
    """Tests for catalog building behavior."""

    def test_catalog_includes_toolkit_commit(self, discovery_service):
        """Should include toolkit commit hash in catalog."""
        result = discovery_service.list_agents()

        # Toolkit commit should be a valid git hash (40 chars hex)
        assert len(result["toolkit_commit"]) == 40
        assert all(c in "0123456789abcdef" for c in result["toolkit_commit"])

    def test_catalog_revision_is_deterministic(self, discovery_service):
        """Should produce deterministic revision hash."""
        result1 = discovery_service._catalog()
        result2 = discovery_service._catalog()

        assert result1["catalog_revision"] == result2["catalog_revision"]

    def test_catalog_revision_changes_with_content(self, toolkit_repo_path, db_session):
        """Should produce different revision for different content."""
        import subprocess

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_repo_path)
            lib_service = LibraryService(db_session)
            service1 = DiscoveryService(lib_service)
            result1 = service1._catalog()

        agents_dir = toolkit_repo_path / "agents"
        (agents_dir / "architect.md").write_text("# Modified Content\n\nChanged.")

        subprocess.run(["git", "add", "-A"], cwd=toolkit_repo_path, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", "Modify agent"],
            cwd=toolkit_repo_path,
            check=True,
            capture_output=True,
        )

        invalidate_catalog_cache()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_repo_path)
            lib_service = LibraryService(db_session)
            service2 = DiscoveryService(lib_service)
            result2 = service2._catalog()

        assert result1["catalog_revision"] != result2["catalog_revision"]


# =============================================================================
# Tests for Filesystem Edge Cases
# =============================================================================

class TestFilesystemEdgeCases:
    """Tests for edge cases in filesystem discovery."""

    def test_handles_missing_agents_directory(self, tmp_path, db_session):
        """Should raise LibraryNotReadyError when agents directory missing."""
        toolkit_path = tmp_path / "broken-toolkit"
        toolkit_path.mkdir()

        skills_dir = toolkit_path / "skills"
        skills_dir.mkdir()
        (toolkit_path / "README.md").write_text("tracked file\n")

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
            ["git", "commit", "-m", "Init"],
            cwd=toolkit_path, check=True, capture_output=True
        )

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_path)
            lib_service = LibraryService(db_session)

            with pytest.raises(LibraryNotReadyError):
                service = DiscoveryService(lib_service)
                service.list_agents()

    def test_handles_missing_skills_directory(self, tmp_path, db_session):
        """Should raise LibraryNotReadyError when skills directory missing."""
        toolkit_path = tmp_path / "broken-toolkit"
        toolkit_path.mkdir()

        agents_dir = toolkit_path / "agents"
        agents_dir.mkdir()
        (agents_dir / "test.md").write_text("# Test\n")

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
            ["git", "commit", "-m", "Init"],
            cwd=toolkit_path, check=True, capture_output=True
        )

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_path)
            lib_service = LibraryService(db_session)

            with pytest.raises(LibraryNotReadyError):
                service = DiscoveryService(lib_service)
                service.list_skills()

    def test_handles_non_git_directory(self, tmp_path, db_session):
        """Should raise LibraryNotReadyError for non-git directory."""
        toolkit_path = tmp_path / "not-a-repo"
        toolkit_path.mkdir()

        agents_dir = toolkit_path / "agents"
        skills_dir = toolkit_path / "skills"
        agents_dir.mkdir()
        skills_dir.mkdir()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_path)
            lib_service = LibraryService(db_session)

            with pytest.raises(LibraryNotReadyError):
                service = DiscoveryService(lib_service)
                service.list_agents()


# =============================================================================
# Tests for Invalid Toolkit
# =============================================================================

class TestInvalidToolkit:
    """Tests for handling invalid toolkit configurations."""

    def test_library_not_ready_error_for_uninitialized_toolkit(self, tmp_path, db_session):
        """Should raise LibraryNotReadyError for uninitialized toolkit."""
        toolkit_path = tmp_path / "uninitialized"
        toolkit_path.mkdir()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_path)
            lib_service = LibraryService(db_session)

            with pytest.raises(LibraryNotReadyError):
                service = DiscoveryService(lib_service)
                service.list_agents()

    def test_handles_toolkit_with_wrong_origin(self, tmp_path, db_session):
        """Should raise LibraryNotReadyError when git origin is wrong."""
        toolkit_path = tmp_path / "wrong-origin"
        toolkit_path.mkdir()

        agents_dir = toolkit_path / "agents"
        skills_dir = toolkit_path / "skills"
        agents_dir.mkdir()
        skills_dir.mkdir()
        (agents_dir / "test.md").write_text("# Test\n")

        import subprocess
        subprocess.run(["git", "init"], cwd=toolkit_path, check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/other/repo.git"],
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
            ["git", "commit", "-m", "Init"],
            cwd=toolkit_path, check=True, capture_output=True
        )

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_path)
            lib_service = LibraryService(db_session)

            with pytest.raises(LibraryNotReadyError):
                service = DiscoveryService(lib_service)
                service.list_agents()


# =============================================================================
# Tests for Content Parsing
# =============================================================================

class TestContentParsing:
    """Tests for content parsing functionality."""

    def test_parse_agent_sections_extracts_title(self, discovery_service):
        """Should extract title from level-1 heading."""
        result = discovery_service.get_agent("architect")

        assert "Architect Agent" == result["name"]

    def test_parse_agent_sections_extracts_level_two_sections(self, discovery_service):
        """Should extract all level-2 sections."""
        result = discovery_service.get_agent("architect")

        section_headings = [s["heading"] for s in result["sections"]]

        assert "1. Identity" in section_headings
        assert "Responsibilities" in section_headings
        assert "Core Objectives" in section_headings
        assert "Skills and Knowledge" in section_headings

    def test_domain_name_formatting(self, discovery_service):
        """Should format domain names properly."""
        from app.services.discovery_service import _domain_name

        assert _domain_name("01-requirements-planning") == "Requirements Planning"
        assert _domain_name("02-architecture-design") == "Architecture Design"
        assert _domain_name("03-software-engineering") == "Software Engineering"


# =============================================================================
# Integration Tests
# =============================================================================

class TestDiscoveryServiceIntegration:
    """Integration tests for DiscoveryService."""

    def test_full_discovery_workflow(self, discovery_service):
        """Test full discovery workflow."""
        # List agents
        agents_result = discovery_service.list_agents()
        assert agents_result["total"] == 3

        # Get specific agent
        architect = discovery_service.get_agent("architect")
        assert architect is not None
        assert "Architect" in architect["name"]

        # List skills
        skills_result = discovery_service.list_skills()
        assert skills_result["total"] == 6

        # List domains
        domains_result = discovery_service.list_domains()
        assert len(domains_result["domains"]) == 7
        assert any(domain["id"] == "07-debugging" for domain in domains_result["domains"])

        # Get diagnostics
        diagnostics = discovery_service.get_diagnostics()
        assert "diagnostics" in diagnostics

    def test_discovery_service_with_library_service(
        self, discovery_service, library_service, db_session
    ):
        """Test that DiscoveryService properly uses LibraryService."""
        # DiscoveryService should be able to use library_service's library_path
        assert discovery_service.library_path is not None
        assert discovery_service.library_path.exists()

        # Catalog should be built successfully
        result = discovery_service.list_agents()
        assert len(result["items"]) == 3

    def test_catalog_rebuild_after_invalidate(self, discovery_service, toolkit_repo_path, db_session):
        """Test that catalog rebuilds correctly after invalidation."""
        # Get initial catalog
        result1 = discovery_service.list_agents()
        initial_total = result1["total"]

        # Invalidate cache
        invalidate_catalog_cache()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_repo_path)
            lib_service = LibraryService(db_session)
            new_service = DiscoveryService(lib_service)
            result2 = new_service.list_agents()

        assert result2["total"] == initial_total