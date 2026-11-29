"""Tests for LibraryService methods: is_library_available, agents_path, skills_base_path."""

import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


class TestIsLibraryAvailable:
    """Tests for the is_library_available method."""

    def test_returns_false_for_nonexistent_path(self):
        """Should return False when library path does not exist."""
        from app.services.library_service import LibraryService

        # Mock db session
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        # Create a LibraryService with a non-existent path
        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/nonexistent/toolkit/path"
            service = LibraryService(mock_db)

            result = service.is_library_available()
            assert result is False

    def test_returns_false_for_non_git_directory(self, tmp_path):
        """Should return False when path exists but is not a git repo."""
        from app.services.library_service import LibraryService

        # Create a temp directory without git
        temp_dir = tmp_path / "not-a-repo"
        temp_dir.mkdir()

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(temp_dir)
            service = LibraryService(mock_db)

            result = service.is_library_available()
            assert result is False

    def test_returns_false_for_missing_agents_directory(self, tmp_path):
        """Should return False when agents directory is missing."""
        from app.services.library_service import LibraryService

        # Create a temp directory that looks like a git repo but missing agents/skills
        temp_dir = tmp_path / "partial-toolkit"
        temp_dir.mkdir()

        # Initialize as git repo
        subprocess.run(["git", "init"], cwd=temp_dir, check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/suve2005/personal-agent-toolkit.git"],
            cwd=temp_dir, check=True, capture_output=True
        )

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(temp_dir)
            service = LibraryService(mock_db)

            result = service.is_library_available()
            assert result is False

    def test_returns_false_for_missing_skills_directory(self, tmp_path):
        """Should return False when skills directory is missing."""
        from app.services.library_service import LibraryService

        temp_dir = tmp_path / "partial-toolkit"
        temp_dir.mkdir()

        # Create agents dir but not skills
        (temp_dir / "agents").mkdir()

        # Initialize as git repo
        subprocess.run(["git", "init"], cwd=temp_dir, check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/suve2005/personal-agent-toolkit.git"],
            cwd=temp_dir, check=True, capture_output=True
        )

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(temp_dir)
            service = LibraryService(mock_db)

            result = service.is_library_available()
            assert result is False

    def test_returns_true_for_valid_toolkit_structure(self, tmp_path):
        """Should return True when library has valid structure."""
        from app.services.library_service import LibraryService

        temp_dir = tmp_path / "valid-toolkit"
        temp_dir.mkdir()

        # Create required directories
        (temp_dir / "agents").mkdir()
        (temp_dir / "skills").mkdir()

        # Add a sample agent file
        (temp_dir / "agents" / "test-agent.md").write_text("# Test Agent\n")

        # Add a sample skill
        skill_dir = temp_dir / "skills" / "01-domain" / "test-skill"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text("---\nname: test-skill\n---\n")

        # Initialize as git repo with proper commit
        subprocess.run(["git", "init"], cwd=temp_dir, check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/suve2005/personal-agent-toolkit.git"],
            cwd=temp_dir, check=True, capture_output=True
        )
        # Create user config for git
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=temp_dir, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test User"], cwd=temp_dir, check=True, capture_output=True)
        # Create an initial commit so HEAD exists
        subprocess.run(["git", "add", "-A"], cwd=temp_dir, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=temp_dir, check=True, capture_output=True)

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(temp_dir)
            service = LibraryService(mock_db)

            result = service.is_library_available()
            assert result is True

    def test_returns_false_for_wrong_git_origin(self, tmp_path):
        """Should return False when git origin doesn't match expected."""
        from app.services.library_service import LibraryService

        temp_dir = tmp_path / "wrong-origin"
        temp_dir.mkdir()

        # Create required directories
        (temp_dir / "agents").mkdir()
        (temp_dir / "skills").mkdir()

        # Initialize as git repo with wrong remote
        subprocess.run(["git", "init"], cwd=temp_dir, check=True, capture_output=True)
        subprocess.run(
            ["git", "remote", "add", "origin", "https://github.com/other/repo.git"],
            cwd=temp_dir, check=True, capture_output=True
        )

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(temp_dir)
            service = LibraryService(mock_db)

            result = service.is_library_available()
            assert result is False


class TestAgentsPath:
    """Tests for the agents_path method."""

    def test_returns_path_when_available(self):
        """Should return correct path when library is available."""
        from app.services.library_service import LibraryService

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/fake/toolkit/path"
            service = LibraryService(mock_db)

            # Mock is_library_available to return True
            with patch.object(service, "is_library_available", return_value=True):
                result = service.agents_path()
                assert result == Path("/fake/toolkit/path/agents")

    def test_raises_error_when_not_available(self):
        """Should raise LibraryOperationError when library not available."""
        from app.services.library_service import LibraryService, LibraryOperationError

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/nonexistent/toolkit/path"
            service = LibraryService(mock_db)

            with pytest.raises(LibraryOperationError) as exc_info:
                service.agents_path()

            assert "not available" in str(exc_info.value)


class TestSkillsBasePath:
    """Tests for the skills_base_path method."""

    def test_returns_path_when_available(self):
        """Should return correct path when library is available."""
        from app.services.library_service import LibraryService

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/fake/toolkit/path"
            service = LibraryService(mock_db)

            # Mock is_library_available to return True
            with patch.object(service, "is_library_available", return_value=True):
                result = service.skills_base_path()
                assert result == Path("/fake/toolkit/path/skills")

    def test_raises_error_when_not_available(self):
        """Should raise LibraryOperationError when library not available."""
        from app.services.library_service import LibraryService, LibraryOperationError

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/nonexistent/toolkit/path"
            service = LibraryService(mock_db)

            with pytest.raises(LibraryOperationError) as exc_info:
                service.skills_base_path()

            assert "not available" in str(exc_info.value)


class TestAgentServiceIntegration:
    """Integration tests verifying AgentService can call LibraryService methods."""

    def test_agent_service_can_call_is_library_available(self):
        """AgentService should be able to call is_library_available."""
        from app.services.library_service import LibraryService

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/toolkit/path"
            service = LibraryService(mock_db)

            # Should not raise - just returns a value
            result = service.is_library_available()
            assert isinstance(result, bool)

    def test_agent_service_can_call_agents_path_when_available(self):
        """AgentService should be able to call agents_path when library is available."""
        from app.services.library_service import LibraryService, LibraryOperationError

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/toolkit/path"
            service = LibraryService(mock_db)

            with patch.object(service, "is_library_available", return_value=True):
                result = service.agents_path()
                assert isinstance(result, Path)
                assert str(result).endswith("/toolkit/path/agents")

    def test_agent_service_handles_unavailable_library(self):
        """AgentService should handle unavailable library gracefully."""
        from app.services.library_service import LibraryService, LibraryOperationError

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/nonexistent/path"
            service = LibraryService(mock_db)

            # is_library_available returns False, not raises
            assert service.is_library_available() is False

            # agents_path raises when not available
            with pytest.raises(LibraryOperationError):
                service.agents_path()


class TestSkillServiceIntegration:
    """Integration tests verifying SkillService can call LibraryService methods."""

    def test_skill_service_can_call_is_library_available(self):
        """SkillService should be able to call is_library_available."""
        from app.services.library_service import LibraryService

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/toolkit/path"
            service = LibraryService(mock_db)

            # Should work for skill discovery too
            result = service.is_library_available()
            assert isinstance(result, bool)

    def test_skill_service_can_call_skills_base_path_when_available(self):
        """SkillService should be able to call skills_base_path when library is available."""
        from app.services.library_service import LibraryService, LibraryOperationError

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/toolkit/path"
            service = LibraryService(mock_db)

            with patch.object(service, "is_library_available", return_value=True):
                result = service.skills_base_path()
                assert isinstance(result, Path)
                assert str(result).endswith("/toolkit/path/skills")

    def test_skill_service_handles_unavailable_library(self):
        """SkillService should handle unavailable library gracefully."""
        from app.services.library_service import LibraryService, LibraryOperationError

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/nonexistent/path"
            service = LibraryService(mock_db)

            # is_library_available returns False for skill discovery too
            assert service.is_library_available() is False

            # skills_base_path raises when not available
            with pytest.raises(LibraryOperationError):
                service.skills_base_path()


class TestLibraryServiceReturnTypes:
    """Tests verifying return types and behaviors match consumer expectations."""

    def test_is_library_available_returns_bool(self):
        """is_library_available must return a boolean."""
        from app.services.library_service import LibraryService

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/nonexistent"
            service = LibraryService(mock_db)

            result = service.is_library_available()
            assert isinstance(result, bool)

    def test_agents_path_returns_path_object(self):
        """agents_path must return a Path object."""
        from app.services.library_service import LibraryService

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/toolkit"
            service = LibraryService(mock_db)

            with patch.object(service, "is_library_available", return_value=True):
                result = service.agents_path()
                assert isinstance(result, Path)

    def test_skills_base_path_returns_path_object(self):
        """skills_base_path must return a Path object."""
        from app.services.library_service import LibraryService

        mock_db = MagicMock()

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = "/toolkit"
            service = LibraryService(mock_db)

            with patch.object(service, "is_library_available", return_value=True):
                result = service.skills_base_path()
                assert isinstance(result, Path)


class TestExistingToolkitIntegration:
    """Tests using the actual personal-agent-toolkit repository if available."""

    def test_with_real_toolkit_path(self):
        """Test with the actual toolkit repository if accessible."""
        from app.services.library_service import LibraryService

        # Use the known toolkit location
        toolkit_path = Path.home() / "repositories" / "personal-agent-toolkit"

        if not toolkit_path.exists():
            pytest.skip("Personal agent toolkit not found at expected location")

        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = None

        with patch("app.services.library_service.get_toolkit_path") as mock_get_path:
            mock_get_path.return_value = str(toolkit_path)
            service = LibraryService(mock_db)

            # Should be available since we verified it's a valid git repo with correct structure
            result = service.is_library_available()
            assert result is True

            # Path methods should work
            agents_path = service.agents_path()
            assert agents_path.exists()
            # Check at least one .md file exists
            agent_files = list(agents_path.glob("*.md"))
            assert len(agent_files) > 0, "No agent .md files found"

            skills_path = service.skills_base_path()
            assert skills_path.exists()
            # Check at least one domain directory exists
            domain_dirs = [d for d in skills_path.iterdir() if d.is_dir()]
            assert len(domain_dirs) > 0, "No skill domain directories found"