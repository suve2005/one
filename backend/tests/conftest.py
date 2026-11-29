"""Test configuration and fixtures for the AI Engineering Workspace backend tests."""

import asyncio
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator, Generator
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import sessionmaker, Session, declarative_base
from sqlalchemy.pool import StaticPool
from sqlalchemy.engine import Engine

# Create a local Base class for testing
Base = declarative_base()
# SQLite compatibility for PostgreSQL UUID server defaults in tests.
def _register_sqlite_gen_random_uuid(dbapi_connection, connection_record):
    if dbapi_connection.__class__.__module__.startswith('sqlite3'):
        dbapi_connection.create_function(
            'gen_random_uuid', 0, lambda: uuid.uuid4().hex
        )


event.listen(Engine, 'connect', _register_sqlite_gen_random_uuid)


def pytest_configure(config):
    """Configure pytest with necessary patches before test collection."""
    # Patch app.database.session to use SQLite before any test modules are imported
    from sqlalchemy import create_engine
    from sqlalchemy.orm import declarative_base, sessionmaker
    from sqlalchemy.pool import StaticPool

    # Create SQLite-based mock session module
    mock_base = declarative_base()
    engine = create_engine(
        "sqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )

    mock_session_module = MagicMock()
    mock_session_module.engine = engine
    mock_session_module.Base = mock_base
    mock_session_module.SessionLocal = sessionmaker(bind=engine)
    mock_session_module.get_db = lambda: mock_session_module.SessionLocal()

    # Install the mock before any tests run
    import sys
    sys.modules["app.database.session"] = mock_session_module


@pytest.fixture(scope="function")
def db_engine():
    """Create a fresh SQLite in-memory database for each test."""
    engine = create_engine(
        "sqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture(scope="function")
def db_session(db_engine) -> Generator:
    """Create a database session for each test."""
    SessionLocal = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
        session.rollback()
    finally:
        session.close()


@pytest.fixture(scope="function")
def mock_db():
    """Create a mock database session."""
    return MagicMock(spec=Session)


@pytest.fixture
def test_user(db_session) -> "User":
    """Create a test user in the database."""
    from uuid import uuid4

    user = User(
        id=uuid4(),
        display_name="Test User",
        email="test@example.com",
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def test_project(db_session, test_user) -> "Project":
    """Create a test project in the database."""
    from uuid import uuid4

    project = Project(
        id=uuid4(),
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
def test_project_id(test_user) -> str:
    """Return a UUID for a test project."""
    from uuid import uuid4
    return str(uuid4())


@pytest.fixture
def toolkit_repo_path(tmp_path) -> Path:
    """Create a temporary toolkit repository for testing DiscoveryService."""
    toolkit_path = tmp_path / "personal-agent-toolkit"

    # Create directory structure
    agents_dir = toolkit_path / "agents"
    skills_dir = toolkit_path / "skills"
    agents_dir.mkdir(parents=True)
    skills_dir.mkdir(parents=True)

    # Create a sample agent
    agent_content = """# Architect Agent

## 1. Identity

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
"""
    (agents_dir / "architect.md").write_text(agent_content)

    # Create another agent
    (agents_dir / "coder.md").write_text("# Coder Agent\n\nA coding assistant.\n")

    # Create skill domain and skill
    domain_dir = skills_dir / "01-requirements-planning"
    skill_dir = domain_dir / "test-skill"
    skill_dir.mkdir(parents=True)

    skill_content = """---
name: Test Skill
description: A test skill for unit testing
capabilities:
  - task-completion
dependencies: []
---

## Capabilities

- Executes tasks reliably
- Provides structured output
"""
    (skill_dir / "SKILL.md").write_text(skill_content)

    # Initialize git repo
    subprocess.run(["git", "init"], cwd=toolkit_path, check=True, capture_output=True)
    subprocess.run(
        ["git", "remote", "add", "origin", "https://github.com/suve2005/personal-agent-toolkit.git"],
        cwd=toolkit_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@test.com"],
        cwd=toolkit_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=toolkit_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "add", "-A"],
        cwd=toolkit_path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "-m", "Initial commit"],
        cwd=toolkit_path,
        check=True,
        capture_output=True,
    )

    return toolkit_path


@pytest.fixture
def library_service_with_toolkit(db_session, toolkit_repo_path):
    """Create a LibraryService with a valid toolkit repository."""
    from app.services.library_service import LibraryService

    # Patch the toolkit path
    with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
        mock_get_path.return_value = str(toolkit_repo_path)
        service = LibraryService(db_session)
        return service


@pytest.fixture
def discovery_service_with_toolkit(library_service_with_toolkit):
    """Create a DiscoveryService with a valid toolkit repository."""
    from app.services.discovery_service import DiscoveryService

    return DiscoveryService(library_service_with_toolkit)


@pytest.fixture
def selection_service(db_session, test_project, test_user):
    """Create a SelectionService with test data."""
    from app.services.selection_service import SelectionService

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

    return SelectionService(db_session)


@pytest.fixture
def agent_selection_data():
    """Sample agent selection data."""
    return {
        "agent_id": "test-agent",
        "sort_order": 0,
    }


@pytest.fixture
def skill_selection_data():
    """Sample skill selection data."""
    return {
        "skill_id": "requirements-planning/test-skill",
        "sort_order": 0,
    }


@pytest.fixture
def sample_project_integrations():
    """Sample project integration records."""
    return [
        MagicMock(
            id="550e8400-e29b-41d4-a716-446655440000",
            project_id="550e8400-e29b-41d4-a716-446655440001",
            source_toolkit_path="agents/architect.md",
            destination_project_path=".claude/agents/architect.md",
            integration_type="agent",
            content_hash="a" * 64,
            source_commit="abc123",
            status="installed",
        ),
        MagicMock(
            id="550e8400-e29b-41d4-a716-446655440002",
            project_id="550e8400-e29b-41d4-a716-446655440001",
            source_toolkit_path="skills/test-skill/SKILL.md",
            destination_project_path=".claude/skills/test-skill/SKILL.md",
            integration_type="skill",
            content_hash="b" * 64,
            source_commit="abc123",
            status="installed",
        ),
    ]


# =============================================================================
# Model definitions for testing (using local Base)
# =============================================================================

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,

    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship


# Define User model for testing
class User(Base):
    """Local application user for testing."""

    __tablename__ = "users"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    display_name = Column(String(100), nullable=True)
    email = Column(String(255), nullable=True)
    is_active = Column("is_active", Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# Define GitHubConnection model
class GitHubConnection(Base):
    """GitHub account linked to a local application user."""

    __tablename__ = "github_connections"
    __table_args__ = (
        UniqueConstraint(
            "github_user_id",
            name="github_connections_github_user_id_key",
        ),
        UniqueConstraint(
            "user_id",
            name="github_connections_user_id_key",
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    github_user_id = Column(BigInteger, nullable=False)
    github_username = Column(String(100), nullable=False)
    credential_ref = Column(String(255), nullable=False)
    connected_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# Define Project model
class Project(Base):
    """A GitHub repository registered in the local workspace."""

    __tablename__ = "projects"
    __table_args__ = (
        Index(
            "uq_projects_local_path",
            func.lower(text("local_path")),
            unique=True,
        ),
        Index("ix_projects_user_id", "user_id"),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    github_connection_id = Column(
        UUID(as_uuid=True),
        ForeignKey("github_connections.id", ondelete="SET NULL"),
        nullable=True,
    )
    github_repo_id = Column(BigInteger, nullable=False)
    repo_full_name = Column(String(511), nullable=False)
    repo_url = Column(Text, nullable=False)
    default_branch = Column(String(255), nullable=True)
    local_path = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# Define CloneJob model
class CloneJob(Base):
    """Status and progress for a repository clone operation."""

    __tablename__ = "clone_jobs"
    __table_args__ = (
        CheckConstraint(
            "progress >= 0 AND progress <= 100",
            name="clone_jobs_progress_check",
        ),
        CheckConstraint(
            "status IN ('pending', 'cloning', 'completed', 'failed', 'cancelled')",
            name="clone_jobs_status_check",
        ),
    )

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    status = Column(
        String(20),
        nullable=False,
        server_default=text("'pending'"),
    )
    progress = Column(SmallInteger, nullable=False, server_default=text("0"))
    current_step = Column(String(100), nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# Define LibrarySync model
class LibrarySync(Base):
    """Track the shared personal-agent-toolkit checkout."""

    __tablename__ = "library_sync"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    library_key = Column(String(100), nullable=False, unique=True)
    repository_url = Column(String(500), nullable=False)
    commit_hash = Column(String(40), nullable=True)
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# Define Agent model (simplified version)
class Agent(Base):
    """An agent definition from the toolkit library."""

    __tablename__ = "agents"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    name = Column(String(255), nullable=False)
    uuid = Column(UUID(as_uuid=True), nullable=False)
    description = Column(Text, nullable=True)
    file_path = Column(String(1024), nullable=False)
    author = Column(String(255), nullable=True)
    version = Column(String(100), nullable=True)
    tags = Column(Text, nullable=True)  # JSONB not supported in SQLite
    requirements = Column(Text, nullable=True)  # JSONB not supported in SQLite
    system_prompt = Column(Text, nullable=True)
    tools_schema = Column(Text, nullable=True)  # JSONB not supported in SQLite
    category = Column(String(100), nullable=True)
    is_active = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    updated_at = Column(DateTime(timezone=True), nullable=True)
    library_sync_id = Column(UUID(as_uuid=True), nullable=True)  # Simplified


# Define Skill model (simplified version)
class Skill(Base):
    """A skill definition from the toolkit library."""

    __tablename__ = "skills"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    name = Column(String(255), nullable=False)
    uuid = Column(UUID(as_uuid=True), nullable=False)
    description = Column(Text, nullable=True)
    file_path = Column(String(1024), nullable=False)
    author = Column(String(255), nullable=True)
    version = Column(String(100), nullable=True)
    tags = Column(Text, nullable=True)  # JSONB not supported in SQLite
    skill_type = Column(String(50), nullable=False)
    executable_path = Column(String(1024), nullable=True)
    dependencies = Column(Text, nullable=True)  # JSONB not supported in SQLite
    instruction_prompt = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False)
    category = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    updated_at = Column(DateTime(timezone=True), nullable=True)
    library_sync_id = Column(UUID(as_uuid=True), nullable=True)  # Simplified


# Define AgentSkillDependency model
class AgentSkillDependency(Base):
    """Tracks which agents require which skills."""

    __tablename__ = "agent_skill_dependencies"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    agent_id = Column(UUID(as_uuid=True), nullable=False)
    skill_id = Column(UUID(as_uuid=True), nullable=False)
    is_required = Column(Boolean, nullable=False)
    version_constraint = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


# Define UnresolvedDependency model
class UnresolvedDependency(Base):
    """Record of unresolved dependencies for reporting."""

    __tablename__ = "unresolved_dependencies"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    project_id = Column(UUID(as_uuid=True), nullable=True)
    dependency_type = Column(String(50), nullable=False)
    parent_id = Column(UUID(as_uuid=True), nullable=False)
    dependency_slug = Column(String(255), nullable=False)
    reason = Column(String(500), nullable=True)
    first_seen_at = Column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    last_seen_at = Column(DateTime(timezone=True), nullable=True)


# Define ProjectConfiguration model
class ProjectConfiguration(Base):
    """Project configuration with version tracking."""

    __tablename__ = "project_configurations"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    version = Column(Integer, nullable=False, server_default=text("1"))
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


# Define ProjectAgentSelection model
class ProjectAgentSelection(Base):
    """Agent selection for a project."""

    __tablename__ = "project_agent_selections"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    agent_id = Column(String(500), nullable=False)
    sort_order = Column(Integer, nullable=False, server_default=text("0"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


# Define ProjectSkillSelection model
class ProjectSkillSelection(Base):
    """Skill selection for a project."""

    __tablename__ = "project_skill_selections"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    skill_id = Column(String(500), nullable=False)
    sort_order = Column(Integer, nullable=False, server_default=text("0"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


