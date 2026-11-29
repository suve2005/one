"""VS Code service for opening projects across macOS, Windows, and Linux."""

import logging
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


def _is_vscode_executable(path: Path) -> bool:
    """
    Validate that a found file is actually a working VS Code executable.

    Finding a file does not automatically mean it is a working VS Code executable.
    We verify this by checking the executable can run --version successfully.
    """
    if not path.exists():
        return False
    if not os.access(path, os.X_OK):
        return False
    try:
        result = subprocess.run(
            [str(path), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return False


def _get_darwin_vscode_path(custom_path: Optional[str] = None) -> Optional[Path]:
    """Get VS Code path on macOS with multiple detection strategies."""
    # First, check custom path
    if custom_path:
        path = Path(custom_path)
        if _is_vscode_executable(path):
            return path

    # Common macOS installation paths
    common_paths = [
        "/Applications/Visual Studio Code.app/Contents/MacOS/code",
        "/Applications/VSCode.app/Contents/MacOS/code",
        "/usr/local/bin/code",
        "/opt/homebrew/bin/code",
    ]

    for path_str in common_paths:
        path = Path(path_str)
        if _is_vscode_executable(path):
            return path

    # Fallback: use `open` command to launch VS Code
    try:
        subprocess.run(
            ["open", "-a", "Visual Studio Code"],
            capture_output=True,
            timeout=3,
        )
        logger.info("VS Code launched via open command fallback")
        return None
    except (subprocess.TimeoutExpired, OSError) as e:
        logger.debug(f"open command fallback failed: {e}")
        return None


def _get_windows_vscode_path(custom_path: Optional[str] = None) -> Optional[Path]:
    """Get VS Code path on Windows with multiple detection strategies."""
    # First, check custom path
    if custom_path:
        path = Path(custom_path)
        if _is_vscode_executable(path):
            return path

    # Common Windows installation paths
    common_paths = [
        r"C:\Program Files\Microsoft VS Code\Code.exe",
        r"C:\Program Files (x86)\Microsoft VS Code\Code.exe",
        r"%APPDATA%\Code\bin\code.exe",
    ]

    for path_str in common_paths:
        # Resolve environment variables in path
        # Expand Windows %VARIABLE% references before validating the path.
        resolved = Path(os.path.expandvars(path_str)).expanduser()
        if _is_vscode_executable(resolved):
            return resolved

    # Fallback: use shutil.which to find code in PATH
    which_result = shutil.which("code.exe")
    if which_result:
        return Path(which_result)

    # Fallback: check VS Code in common AppData/local paths
    local_appdata = os.getenv("LOCALAPPDATA")
    if local_appdata:
        alt_path = Path(local_appdata) / "Code" / "bin" / "code.exe"
        if _is_vscode_executable(alt_path):
            return alt_path

    return None


def _get_linux_vscode_path(custom_path: Optional[str] = None) -> Optional[Path]:
    """Get VS Code path on Linux with multiple detection strategies."""
    # First, check custom path
    if custom_path:
        path = Path(custom_path)
        if _is_vscode_executable(path):
            return path

    # Common Linux installation paths
    common_paths = [
        "/usr/bin/code",
        "/usr/local/bin/code",
        "/snap/bin/code",
        "/usr/lib/code/code",
        "/usr/local/lib/code/code",
    ]

    for path_str in common_paths:
        path = Path(path_str)
        if _is_vscode_executable(path):
            return path

    # Fallback: use shutil.which to find code in PATH
    which_result = shutil.which("code")
    if which_result:
        return Path(which_result)

    return None


class VSCodeService:
    """Service for VS Code integration across macOS, Windows, and Linux."""

    def __init__(self, vscode_path: Optional[str] = None):
        """
        Initialize VSCodeService.

        Args:
            vscode_path: Optional custom path to VS Code executable.
                If not provided, the service will auto-detect using OS-specific
                strategies, prioritizing shutil.which().
        """
        self.vscode_path = vscode_path

    def get_vscode_path(self) -> Path:
        """
        Get the path to the VS Code executable.

        Detection priority:
        1. Custom vscode_path setting (if provided and valid)
        2. shutil.which("code") on all platforms
        3. OS-specific common installation paths
        4. macOS: fallback to `open` command
        5. Windows: fallback to PATH search for code.exe
        6. Linux: fallback to PATH search for code

        Returns:
            Path to the VS Code executable

        Raises:
            FileNotFoundError: If VS Code executable cannot be found or validated
        """
        # Step 1: Check custom path first if provided
        if self.vscode_path:
            path = Path(self.vscode_path)
            if path.exists() and _is_vscode_executable(path):
                logger.info(f"Using custom VS Code path: {path}")
                return path
            elif path.exists():
                logger.warning(
                    f"Custom VS Code path exists but is not a valid executable: {path}"
                )

        system = platform.system()

        # Step 2: Try shutil.which first (cross-platform PATH search)
        which_result = shutil.which("code" if system != "Windows" else "code.exe")
        if which_result:
            path = Path(which_result)
            if _is_vscode_executable(path):
                logger.info(f"Found VS Code via shutil.which: {path}")
                return path
            else:
                logger.warning(
                    f"Found 'code' in PATH but it is not a valid VS Code executable: {path}"
                )

        # Step 3: OS-specific common installation paths
        if system == "Darwin":
            result = _get_darwin_vscode_path(self.vscode_path)
            if result:
                return result
            # macOS fallback: if CLI not found, using open command is handled
            # by the caller (open_folder) - just raise if not found
            raise FileNotFoundError(
                "VS Code executable not found on macOS. "
                "Please install VS Code or set VSCODE_PATH environment variable."
            )
        elif system == "Windows":
            result = _get_windows_vscode_path(self.vscode_path)
            if result:
                return result
            raise FileNotFoundError(
                "VS Code executable not found on Windows. "
                "Please install VS Code or set VSCODE_PATH environment variable."
            )
        else:  # Linux
            result = _get_linux_vscode_path(self.vscode_path)
            if result:
                return result
            raise FileNotFoundError(
                "VS Code executable not found on Linux. "
                "Please install VS Code or set VSCODE_PATH environment variable."
            )

    def open_folder(self, folder_path: str) -> bool:
        """
        Open a folder in VS Code.

        Detection priority for VS Code executable:
        1. Custom vscode_path setting (if provided and valid)
        2. shutil.which("code") / shutil.which("code.exe") on all platforms
        3. OS-specific common installation paths
        4. macOS: fallback to `open` command if CLI not found

        Args:
            folder_path: Path to the folder to open

        Returns:
            True if successful

        Raises:
            FileNotFoundError: If VS Code is not found or folder doesn't exist
            NotADirectoryError: If folder doesn't exist or is not a directory
            RuntimeError: If launching VS Code fails
        """
        folder = Path(folder_path).resolve()

        if not folder.exists():
            raise NotADirectoryError(f"Folder does not exist: {folder}")

        if not folder.is_dir():
            raise NotADirectoryError(f"Path is not a directory: {folder}")

        try:
            vscode_path = self.get_vscode_path()
            use_open_fallback = False
        except FileNotFoundError:
            # On macOS, try fallback using open command
            if platform.system() == "Darwin":
                use_open_fallback = True
            else:
                raise FileNotFoundError(
                    "VS Code is not installed. Please install VS Code to open projects."
                )

        # Execute VS Code with the folder
        try:
            if use_open_fallback:
                # On macOS, use 'open' command to launch VS Code with the folder
                cmd = ["open", "-a", "Visual Studio Code", str(folder)]
            else:
                cmd = [str(vscode_path), str(folder)]

            process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
            )
            # Wait briefly to check if process starts successfully
            time.sleep(0.1)
            if process.poll() is not None:
                # Process exited immediately, likely launch failed
                raise RuntimeError("Failed to launch VS Code: process exited immediately")
            return True
        except (subprocess.SubprocessError, OSError) as e:
            logger.error(f"Failed to launch VS Code: {str(e)}")
            raise RuntimeError(f"Failed to launch VS Code: {str(e)}")

    def is_installed(self) -> bool:
        """Check if VS Code is installed."""
        try:
            self.get_vscode_path()
            return True
        except FileNotFoundError:
            return False

    def get_version(self) -> Optional[str]:
        """
        Get VS Code version if installed.

        Returns version string or None if VS Code is not installed or version
        cannot be retrieved. Handles detection and execution failures gracefully.
        """
        try:
            vscode_path = self.get_vscode_path()
            result = subprocess.run(
                [str(vscode_path), "--version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                return result.stdout.strip()
            else:
                logger.warning(
                    f"VS Code --version returned non-zero exit code: {result.returncode}"
                )
                return None
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as e:
            logger.debug(f"Could not get VS Code version: {str(e)}")
            return None


def get_vscode_service() -> VSCodeService:
    """Dependency provider for VSCodeService."""
    return VSCodeService()