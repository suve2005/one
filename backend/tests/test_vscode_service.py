"""Tests for VSCodeService - testing executable detection across platforms."""

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Import vscode_service module directly by loading the file without going through
# the services __init__.py which has database session dependencies
# that require psycopg which may not be installed in test environment

# Load the service relative to this test file, not a developer-specific path.
import importlib.util
mock_config = MagicMock()
mock_config.settings.vscode_path = None
_config_was_loaded = "app.core.config" in sys.modules
_previous_config = sys.modules.get("app.core.config")
sys.modules["app.core.config"] = mock_config
try:
    vscode_service_path = Path(__file__).resolve().parents[1] / "app" / "services" / "vscode_service.py"
    vscode_spec = importlib.util.spec_from_file_location("vscode_service", str(vscode_service_path))
    if vscode_spec is None or vscode_spec.loader is None:
        raise ImportError("Could not load VS Code service module from repository path")
    vscode_module = importlib.util.module_from_spec(vscode_spec)
    vscode_spec.loader.exec_module(vscode_module)
finally:
    if _config_was_loaded:
        sys.modules["app.core.config"] = _previous_config
    else:
        sys.modules.pop("app.core.config", None)
VSCodeService = vscode_module.VSCodeService
_is_vscode_executable = vscode_module._is_vscode_executable
_get_darwin_vscode_path = vscode_module._get_darwin_vscode_path
_get_linux_vscode_path = vscode_module._get_linux_vscode_path
_get_windows_vscode_path = vscode_module._get_windows_vscode_path
get_vscode_service = vscode_module.get_vscode_service


class TestIsVscodeExecutable:
    """Tests for the _is_vscode_executable helper function."""

    def test_returns_false_for_nonexistent_path(self):
        """Should return False for a path that doesn't exist."""
        path = Path("/nonexistent/path/to/code")
        assert _is_vscode_executable(path) is False

    def test_returns_false_for_non_executable_file(self, tmp_path):
        """Should return False for a file that exists but is not executable."""
        # Create a regular file (not executable)
        fake_exe = tmp_path / "code"
        fake_exe.write_text("not an executable")
        assert _is_vscode_executable(fake_exe) is False

    def test_returns_true_for_valid_executable(self, tmp_path):
        """Should return True when --version succeeds."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("#!/bin/sh\necho '1.50.0'")
        os.chmod(fake_exe, 0o755)

        with patch.object(subprocess, 'run') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="1.50.0\n")
            assert _is_vscode_executable(fake_exe) is True

    def test_returns_false_when_version_check_fails(self, tmp_path):
        """Should return False when --version returns non-zero exit code."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("#!/bin/sh\nexit 1")
        os.chmod(fake_exe, 0o755)

        with patch.object(subprocess, 'run') as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="error")
            assert _is_vscode_executable(fake_exe) is False

    def test_returns_false_on_timeout(self, tmp_path):
        """Should return False when --version times out."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("#!/bin/sh\nsleep 10")
        os.chmod(fake_exe, 0o755)

        with patch.object(subprocess, 'run') as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired("code", timeout=5)
            assert _is_vscode_executable(fake_exe) is False


class TestGetDarwinVscodePath:
    """Tests for macOS VS Code path detection."""

    def test_returns_custom_path_if_valid(self, tmp_path):
        """Test that custom path is returned if valid."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("#!/bin/sh\necho '1.0.0'")
        os.chmod(fake_exe, 0o755)

        with patch.object(subprocess, 'run') as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="1.0.0\n")
            result = _get_darwin_vscode_path(str(fake_exe))
            assert result == fake_exe

    def test_fallback_to_open_command(self):
        """Test that macOS falls back to open command when CLI not found."""
        # Mock shutil.which to return None (code not in PATH)
        # Mock all common paths to return None
        with patch("shutil.which", return_value=None):
            with patch("pathlib.Path.exists", return_value=False):
                with patch.object(subprocess, 'run') as mock_run:
                    mock_run.return_value = MagicMock(returncode=0)
                    result = _get_darwin_vscode_path()
                    # Should return None (open command fallback doesn't return a path)
                    assert result is None


class TestGetWindowsVscodePath:
    """Tests for Windows VS Code path detection."""

    def test_fallback_to_code_exe_in_path(self, tmp_path):
        """Test that code.exe is found via shutil.which on Windows."""
        fake_exe = tmp_path / "code.exe"
        fake_exe.write_text("#!/bin/sh\necho '1.0.0'")
        os.chmod(fake_exe, 0o755)

        with patch("shutil.which", return_value=str(fake_exe)):
            with patch("pathlib.Path.exists", return_value=True):
                with patch.object(subprocess, 'run') as mock_run:
                    mock_run.return_value = MagicMock(returncode=0, stdout="1.0.0\n")
                    # Create a patched Path that works properly
                    with patch(
                        "app.services.vscode_service.Path", Path
                    ):
                        result = _get_windows_vscode_path()
                        assert result is not None


class TestGetLinuxVscodePath:
    """Tests for Linux VS Code path detection."""

    def test_fallback_to_code_in_path(self, tmp_path):
        """Test that code is found via shutil.which on Linux."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("#!/bin/sh\necho '1.0.0'")
        os.chmod(fake_exe, 0o755)

        with patch("shutil.which", return_value=str(fake_exe)):
            with patch("pathlib.Path.exists", return_value=True):
                with patch.object(subprocess, 'run') as mock_run:
                    mock_run.return_value = MagicMock(returncode=0, stdout="1.0.0\n")
                    result = _get_linux_vscode_path()
                    assert result == fake_exe


class TestVSCodeService:
    """Tests for the VSCodeService class."""

    def test_init_with_custom_path(self):
        """Test initialization with custom vscode_path."""
        service = VSCodeService(vscode_path="/custom/path/to/code")
        assert service.vscode_path == "/custom/path/to/code"

    def test_init_without_custom_path(self):
        """Test initialization without custom vscode_path."""
        service = VSCodeService()
        assert service.vscode_path is None

    def test_get_vscode_path_raises_when_not_found(self):
        """Test that get_vscode_path raises FileNotFoundError when VS Code not found."""
        with patch("platform.system", return_value="Linux"):
            with patch("shutil.which", return_value=None):
                service = VSCodeService()
                with pytest.raises(FileNotFoundError) as exc_info:
                    service.get_vscode_path()
                assert "VS Code executable not found" in str(exc_info.value)

    def test_get_vscode_path_uses_shutil_which_first(self):
        """Test that shutil.which is called first on macOS."""
        with patch("platform.system", return_value="Darwin"):
            with tempfile.TemporaryDirectory() as tmp:
                fake_exe = Path(tmp) / "code"
                fake_exe.write_text("#!/bin/sh")
                os.chmod(fake_exe, 0o755)
                with patch("shutil.which", return_value=str(fake_exe)) as which_mock:
                    with patch.object(subprocess, 'run') as run_mock:
                        run_mock.return_value = MagicMock(returncode=0, stdout="1.0.0\n")
                        service = VSCodeService()
                        result = service.get_vscode_path()
                        # shutil.which should be called first
                        which_mock.assert_called_once_with("code")

    def test_get_vscode_path_windows_fallback(self):
        """Test Windows fallback paths are used correctly."""
        with patch("platform.system", return_value="Windows"):
            with patch("shutil.which", return_value=None):
                with patch("pathlib.Path.exists", return_value=False):
                    service = VSCodeService()
                    with pytest.raises(FileNotFoundError):
                        service.get_vscode_path()

    def test_get_vscode_path_linux_fallback(self):
        """Test Linux fallback paths are used correctly."""
        with patch("platform.system", return_value="Linux"):
            with patch("shutil.which", return_value="/usr/bin/code"):
                with patch.object(subprocess, 'run') as run_mock:
                    run_mock.return_value = MagicMock(returncode=0, stdout="1.0.0\n")
                    service = VSCodeService()
                    result = service.get_vscode_path()
                    # Compare Path objects: string separators follow the host OS.
                    assert result == Path("/usr/bin/code")

    def test_is_installed_returns_true_when_vscode_found(self):
        """Test is_installed returns True when VS Code is found."""
        service = VSCodeService()
        with patch.object(subprocess, 'run') as run_mock:
            run_mock.return_value = MagicMock(returncode=0, stdout="1.0.0\n")
            with patch.object(service, "get_vscode_path", return_value=Path("/usr/bin/code")):
                assert service.is_installed() is True

    def test_is_installed_returns_false_when_vscode_not_found(self):
        """Test is_installed returns False when VS Code is not found."""
        service = VSCodeService()
        with patch.object(service, "get_vscode_path", side_effect=FileNotFoundError):
            assert service.is_installed() is False

    def test_get_version_returns_version_on_success(self):
        """Test get_version returns version string on success."""
        with patch.object(subprocess, 'run') as run_mock:
            run_mock.return_value = MagicMock(
                returncode=0, stdout="1.50.0\n661626d\n"
            )
            service = VSCodeService()
            with patch.object(service, "get_vscode_path", return_value=Path("/usr/bin/code")):
                # The service intentionally strips trailing whitespace.
                assert service.get_version() == "1.50.0\n661626d"

    def test_get_version_returns_none_on_failure(self):
        """Test get_version returns None when version check fails."""
        service = VSCodeService()
        with patch.object(service, "get_vscode_path", side_effect=FileNotFoundError):
            assert service.get_version() is None

    def test_get_version_handles_timeout_gracefully(self):
        """Test get_version handles timeout gracefully."""
        with patch.object(subprocess, 'run') as run_mock:
            run_mock.side_effect = subprocess.TimeoutExpired("code", timeout=5)
            service = VSCodeService()
            with patch.object(service, "get_vscode_path", return_value=Path("/usr/bin/code")):
                assert service.get_version() is None


class TestOpenFolder:
    """Tests for the open_folder method."""

    def test_raises_notadirectoryerror_for_nonexistent_folder(self):
        """Test open_folder raises NotADirectoryError for nonexistent folder."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            service = VSCodeService()
            # Use a path that doesn't exist
            nonexistent = tmp_path / "nonexistent"
            with pytest.raises(NotADirectoryError) as exc_info:
                service.open_folder(str(nonexistent))
            assert "Folder does not exist" in str(exc_info.value)

    def test_raises_notadirectoryerror_for_file_not_folder(self):
        """Test open_folder raises NotADirectoryError for a file path."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            file_path = tmp_path / "file.txt"
            file_path.write_text("test")

            service = VSCodeService()
            with pytest.raises(NotADirectoryError) as exc_info:
                service.open_folder(str(file_path))
            assert "Path is not a directory" in str(exc_info.value)

    def test_raises_filenotfounderror_when_vscode_not_installed(self):
        """Test open_folder raises FileNotFoundError when VS Code not installed."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            folder_path = tmp_path / "some_folder"
            folder_path.mkdir()

            service = VSCodeService()
            with patch.object(service, "get_vscode_path", side_effect=FileNotFoundError):
                with patch("platform.system", return_value="Linux"):
                    with pytest.raises(FileNotFoundError) as exc_info:
                        service.open_folder(str(folder_path))
                    assert "VS Code is not installed" in str(exc_info.value)

    def test_macos_fallback_to_open_command(self):
        """Test macOS fallback to the open command when the CLI is not found."""
        with tempfile.TemporaryDirectory() as tmp:
            folder_path = Path(tmp) / "some_folder"
            folder_path.mkdir()

            service = VSCodeService()
            with patch("platform.system", return_value="Darwin"):
                with patch.object(service, "get_vscode_path", side_effect=FileNotFoundError):
                    with patch.object(subprocess, "Popen") as popen_mock:
                        process = MagicMock()
                        process.poll.return_value = None
                        popen_mock.return_value = process
                        with patch("time.sleep"):
                            result = service.open_folder(str(folder_path))

            assert result is True
            command = popen_mock.call_args.args[0]
            assert command[:3] == ["open", "-a", "Visual Studio Code"]
            assert command[3] == str(folder_path.resolve())

    def test_succeeds_when_vscode_found_and_executed(self):
        """Test open_folder succeeds when VS Code is found and launched."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            folder_path = tmp_path / "some_folder"
            folder_path.mkdir()

            service = VSCodeService()
            with patch.object(subprocess, 'Popen') as popen_mock:
                mock_process = MagicMock()
                mock_process.poll.return_value = None  # Process is running
                popen_mock.return_value = mock_process

                with patch.object(service, "get_vscode_path", return_value=Path("/usr/bin/code")):
                    with patch("time.sleep"):  # Mock sleep
                        result = service.open_folder(str(folder_path))
                        assert result is True


class TestMissingVscodeInstallation:
    """Tests for missing VS Code installation scenarios."""

    def test_handles_missing_vscode_gracefully_macos(self):
        """Report a launch failure when the macOS open command is unavailable."""
        service = VSCodeService()
        with tempfile.TemporaryDirectory() as tmp:
            folder_path = Path(tmp) / "some_folder"
            folder_path.mkdir()

            with patch("platform.system", return_value="Darwin"):
                with patch.object(service, "get_vscode_path", side_effect=FileNotFoundError):
                    with patch.object(subprocess, "Popen", side_effect=FileNotFoundError("open not found")):
                        with pytest.raises(RuntimeError, match="Failed to launch VS Code"):
                            service.open_folder(str(folder_path))

    def test_handles_missing_vscode_gracefully_windows(self):
        """Test missing VS Code handling on Windows without hiding the test folder."""
        service = VSCodeService()
        with tempfile.TemporaryDirectory() as tmp:
            folder_path = Path(tmp) / "some_folder"
            folder_path.mkdir()

            with patch("platform.system", return_value="Windows"):
                with patch("shutil.which", return_value=None):
                    with patch.object(vscode_module, "_is_vscode_executable", return_value=False):
                        with pytest.raises(FileNotFoundError):
                            service.open_folder(str(folder_path))

    def test_handles_missing_vscode_gracefully_linux(self):
        """Test missing VS Code handling on Linux without hiding the test folder."""
        service = VSCodeService()
        with tempfile.TemporaryDirectory() as tmp:
            folder_path = Path(tmp) / "some_folder"
            folder_path.mkdir()

            with patch("platform.system", return_value="Linux"):
                with patch("shutil.which", return_value=None):
                    with patch.object(vscode_module, "_is_vscode_executable", return_value=False):
                        with pytest.raises(FileNotFoundError):
                            service.open_folder(str(folder_path))


class TestOpenProjectOnSupportedOS:
    """Tests for opening a project folder on each supported OS."""

    def test_open_project_on_macos(self):
        """Test opening project folder on macOS."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            folder_path = tmp_path / "test_project"
            folder_path.mkdir()

            with patch("platform.system", return_value="Darwin"):
                with patch.object(subprocess, 'Popen') as popen_mock:
                    mock_process = MagicMock()
                    mock_process.poll.return_value = None
                    popen_mock.return_value = mock_process

                    service = VSCodeService()
                    with patch.object(service, "get_vscode_path", return_value=Path("/usr/local/bin/code")):
                        with patch("time.sleep"):
                            result = service.open_folder(str(folder_path))
                            assert result is True

    def test_open_project_on_windows(self):
        """Test opening project folder on Windows."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            folder_path = tmp_path / "test_project"
            folder_path.mkdir()

            with patch("platform.system", return_value="Windows"):
                with patch.object(subprocess, 'Popen') as popen_mock:
                    mock_process = MagicMock()
                    mock_process.poll.return_value = None
                    popen_mock.return_value = mock_process

                    service = VSCodeService()
                    with patch.object(service, "get_vscode_path", return_value=Path("C:\\Program Files\\Microsoft VS Code\\Code.exe")):
                        with patch("time.sleep"):
                            result = service.open_folder(str(folder_path))
                            assert result is True

    def test_open_project_on_linux(self):
        """Test opening project folder on Linux."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            folder_path = tmp_path / "test_project"
            folder_path.mkdir()

            with patch("platform.system", return_value="Linux"):
                with patch.object(subprocess, 'Popen') as popen_mock:
                    mock_process = MagicMock()
                    mock_process.poll.return_value = None
                    popen_mock.return_value = mock_process

                    service = VSCodeService()
                    with patch.object(service, "get_vscode_path", return_value=Path("/usr/bin/code")):
                        with patch("time.sleep"):
                            result = service.open_folder(str(folder_path))
                            assert result is True


class TestExecutableValidation:
    """Tests for improved executable validation."""

    def test_executable_validation_checks_file_existence(self):
        """Test that validation first checks file existence."""
        nonexistent = Path("/nonexistent/exe")
        assert _is_vscode_executable(nonexistent) is False

    def test_executable_validation_checks_execute_permission(self, tmp_path):
        """Test that validation checks execute permission."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("#!/bin/sh\necho '1.0'")
        # Not making it executable
        assert _is_vscode_executable(fake_exe) is False

    def test_executable_validation_runs_version_check(self, tmp_path):
        """Test that validation runs --version check on executable."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("#!/bin/sh\necho '1.0.0'")
        os.chmod(fake_exe, 0o755)

        with patch.object(subprocess, 'run') as mock_run:
            # Simulate a broken executable that doesn't return 0
            mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="error")
            assert _is_vscode_executable(fake_exe) is False

            # Simulate a working executable
            mock_run.return_value = MagicMock(returncode=0, stdout="1.0.0\n")
            assert _is_vscode_executable(fake_exe) is True

    def test_invalid_vscode_cli_is_not_returned(self, tmp_path):
        """Test that an invalid VS Code CLI is not returned as valid."""
        fake_exe = tmp_path / "code"
        fake_exe.write_text("not a code executable")
        os.chmod(fake_exe, 0o755)

        with patch.object(subprocess, 'run') as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stdout="")
            # Should not be returned as valid
            assert _is_vscode_executable(fake_exe) is False


class TestGetVscodeService:
    """Tests for the dependency provider function."""

    def test_returns_vscode_service_instance(self):
        """Test that get_vscode_service returns a VSCodeService instance."""
        service = get_vscode_service()
        assert isinstance(service, VSCodeService)
        assert service.vscode_path is None  # Default is None (uses settings)

    def test_returns_service_with_settings_path(self):
        """Test that service uses settings.vscode_path when no override provided."""
        with patch.object(vscode_module.settings, 'vscode_path', "/custom/vscode/path"):
            service = get_vscode_service()
            # Service stores None initially, but get_vscode_path uses settings
            assert service.vscode_path is None


class TestCloseAllWindowsRemoved:
    """Tests to verify close_all_windows has been removed."""

    def test_close_all_windows_not_in_class(self):
        """Test that close_all_windows method does not exist."""
        assert not hasattr(VSCodeService, 'close_all_windows'), \
            "close_all_windows should be removed from VSCodeService"


class TestBroadExceptionHandling:
    """Tests to verify exception handling is specific."""

    def test_is_installed_catches_filnotfounderror_only(self):
        """Test that is_installed only catches FileNotFoundError."""
        service = VSCodeService()
        with patch.object(service, 'get_vscode_path', side_effect=FileNotFoundError):
            result = service.is_installed()
            assert result is False

    def test_get_version_handles_multiple_exception_types(self):
        """Test that get_version handles FileNotFoundError, TimeoutExpired, OSError."""
        service = VSCodeService()

        # Test FileNotFoundError
        with patch.object(service, 'get_vscode_path', side_effect=FileNotFoundError):
            result = service.get_version()
            assert result is None

        # Test TimeoutExpired
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('code', 5)):
            with patch.object(service, 'get_vscode_path', return_value=Path('/usr/bin/code')):
                result = service.get_version()
                assert result is None

        # Test OSError
        with patch.object(subprocess, 'run', side_effect=OSError("error")):
            with patch.object(service, 'get_vscode_path', return_value=Path('/usr/bin/code')):
                result = service.get_version()
                assert result is None

    def test_get_version_handles_nonzero_exit_code(self):
        """Test that get_version returns None when --version exits with non-zero."""
        service = VSCodeService()
        with patch.object(subprocess, 'run') as run_mock:
            run_mock.return_value = MagicMock(returncode=1, stdout="", stderr="error")
            with patch.object(service, 'get_vscode_path', return_value=Path('/usr/bin/code')):
                result = service.get_version()
                assert result is None


class TestNonexistentFolderHandling:
    """Tests for nonexistent folder path handling."""

    def test_nonexistent_folder_raises_notadirectoryerror(self):
        """Test that open_folder raises NotADirectoryError for nonexistent paths."""
        service = VSCodeService()
        with pytest.raises(NotADirectoryError) as exc_info:
            service.open_folder("/nonexistent/folder/path")
        assert "does not exist" in str(exc_info.value)

    def test_file_path_raises_notadirectoryerror(self):
        """Test that open_folder raises NotADirectoryError when given a file path."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            file_path = tmp_path / "file.txt"
            file_path.write_text("test content")

            service = VSCodeService()
            with pytest.raises(NotADirectoryError) as exc_info:
                service.open_folder(str(file_path))
            assert "not a directory" in str(exc_info.value)

    def test_relative_path_works_when_valid(self):
        """Test that relative paths work correctly with valid directories."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            folder_path = tmp_path / "test_project"
            folder_path.mkdir()

            service = VSCodeService()
            with patch.object(subprocess, 'Popen') as popen_mock:
                mock_process = MagicMock()
                mock_process.poll.return_value = None
                popen_mock.return_value = mock_process

                with patch.object(service, "get_vscode_path", return_value=Path("/usr/bin/code")):
                    with patch("time.sleep"):
                        result = service.open_folder(str(folder_path))
                        assert result is True


class TestMacOSFallbackHandling:
    """Tests for macOS fallback open command handling."""

    def test_macos_fallback_uses_visual_studio_code_app_name(self):
        """Test that macOS fallback launches the correct app with the folder."""
        with tempfile.TemporaryDirectory() as tmp:
            folder_path = Path(tmp) / "some_folder"
            folder_path.mkdir()

            service = VSCodeService()
            with patch("platform.system", return_value="Darwin"):
                with patch.object(service, "get_vscode_path", side_effect=FileNotFoundError):
                    with patch.object(subprocess, "Popen") as popen_mock:
                        process = MagicMock()
                        process.poll.return_value = None
                        popen_mock.return_value = process
                        with patch("time.sleep"):
                            result = service.open_folder(str(folder_path))

            assert result is True
            popen_mock.assert_called_once()
            command = popen_mock.call_args.args[0]
            assert command[0:3] == ["open", "-a", "Visual Studio Code"]
            assert command[3] == str(folder_path.resolve())


class TestWindowsPathDetection:
    """Tests for Windows-specific path detection."""

    def test_windows_expands_environment_variables(self, tmp_path):
        """Test that %APPDATA% in a Windows executable path is expanded."""
        appdata = tmp_path / "AppData" / "Roaming"
        expected_exe = appdata / "Code" / "bin" / "code.exe"

        with patch.dict(os.environ, {"APPDATA": str(appdata), "LOCALAPPDATA": str(tmp_path)}):
            with patch("shutil.which", return_value=None):
                def is_expected_executable(path):
                    return Path(path) == expected_exe

                with patch.object(vscode_module, "_is_vscode_executable", side_effect=is_expected_executable):
                    result = _get_windows_vscode_path()

        assert result == expected_exe

