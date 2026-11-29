"""Toolkit path configuration persisted in local application settings.

This module stores and manages the path to the personal-agent-toolkit
checkout location. The path is persisted in a local configuration file
(not PostgreSQL, not .env as user-editable) and is used by LibraryService
to locate the toolkit repository.

Default search order:
  1. Config file: backend/.toolkit_config.json (repo-local) or ~/.ai-workspace/settings.json
  2. Environment variable: TOOLKIT_PATH
  3. Platform default: ~/.ai-workspace/library/personal-agent-toolkit/

The toolkit_path is the absolute path to the toolkit checkout, which
defaults to ~/.ai-workspace/library/personal-agent-toolkit/ on all platforms.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional


# Default paths per platform
# The toolkit_path IS the library path (path to the personal-agent-toolkit checkout)
_DEFAULTS = {
    "linux": str(Path.home() / ".ai-workspace" / "library" / "personal-agent-toolkit"),
    "darwin": str(Path.home() / ".ai-workspace" / "library" / "personal-agent-toolkit"),
    "win32": str(Path.home() / ".ai-workspace" / "library" / "personal-agent-toolkit"),
}


def _get_config_path() -> Path:
    """Get the path to the toolkit configuration file.

    The config file is placed alongside the application's data directory,
    or in the repository root if no data directory is configured.
    """
    # Try repository-local config first (for development)
    repo_config = Path(__file__).parent.parent / ".toolkit_config.json"
    if repo_config.exists():
        return repo_config

    # Try user-level config in home directory
    home_config = Path.home() / ".ai-workspace" / "settings.json"
    if home_config.exists():
        return home_config

    # Fall back to repo-local
    return repo_config


def _default_path() -> str:
    """Return the platform-appropriate default toolkit path."""
    platform_key = sys.platform
    if platform_key in _DEFAULTS:
        return _DEFAULTS[platform_key]
    # Fallback to Linux/macOS default
    return _DEFAULTS["linux"]


def get_toolkit_path() -> str:
    """Get the configured toolkit path.

    Priority:
    1. Config file setting (if valid and exists)
    2. TOOLKIT_PATH environment variable
    3. Platform default

    Returns:
        Absolute path to the toolkit checkout.
    """
    # Check config file first
    config_path = _get_config_path()
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                config_data = json.load(f)
            stored_path = config_data.get("toolkit_path")
            if stored_path and Path(stored_path).is_dir():
                return stored_path
        except (json.JSONDecodeError, OSError):
            # Corrupt config file; fall through to env/default
            pass

    # Check environment variable
    env_path = os.getenv("TOOLKIT_PATH")
    if env_path and Path(env_path).is_dir():
        # Persist the env path to config for future runs
        try:
            config_path = _get_config_path()
            config_path.parent.mkdir(parents=True, exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as f:
                json.dump({"toolkit_path": env_path}, f, indent=2)
        except OSError:
            pass
        return env_path

    # Use platform default
    return _default_path()


def set_toolkit_path(path: str) -> bool:
    """Validate and persist a new toolkit path.

    Validation checks:
    - Path must exist and be a directory
    - Path must contain a valid git repository with expected origin

    Args:
        path: Absolute path to the toolkit checkout.

    Returns:
        True if the path was successfully validated and persisted.
        False if validation failed.
    """
    path_obj = Path(path)

    # Check path exists and is a directory
    if not path_obj.is_dir():
        return False

    # Check for valid git repository with expected origin
    git_dir = path_obj / ".git"
    if not git_dir.is_dir():
        return False

    # Check remote origin
    try:
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=path_obj,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            return False
        origin = result.stdout.strip()
        expected = "https://github.com/suve2005/personal-agent-toolkit.git"
        if origin != expected:
            return False
    except (subprocess.TimeoutExpired, OSError):
        return False

    # Persist to config file
    config_path = _get_config_path()
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump({"toolkit_path": path}, f, indent=2)
        return True
    except OSError:
        return False


def reset_toolkit_path() -> bool:
    """Reset the toolkit path to platform default.

    Removes the config file so the default path will be used on next lookup.

    Returns:
        True if the config was removed or already didn't exist.
    """
    config_path = _get_config_path()
    try:
        if config_path.exists():
            config_path.unlink()
        return True
    except OSError:
        return False


# Module-level cached path for efficiency
_cached_path: Optional[str] = None


def get_cached_toolkit_path() -> str:
    """Get the toolkit path using module-level caching.

    Returns:
        Cached absolute path to the toolkit checkout.
    """
    global _cached_path
    if _cached_path is None:
        _cached_path = get_toolkit_path()
    return _cached_path


def refresh_toolkit_path() -> str:
    """Refresh (clear cache and re-read) the toolkit path.

    Returns:
        Fresh absolute path to the toolkit checkout.
    """
    global _cached_path
    _cached_path = None
    return get_toolkit_path()


# Backward compatibility: expose LIBRARY_PATH as configured toolkit path
def get_library_path_from_config() -> str:
    """Get the library path from configuration.

    This is provided for backward compatibility with code that references
    LIBRARY_PATH directly. The toolkit_path IS the library path.

    Returns:
        The library path string (toolkit_path).
    """
    return get_toolkit_path()