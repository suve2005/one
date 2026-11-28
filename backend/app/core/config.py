"""Configuration settings for the backend application."""

import os
from pathlib import Path
from typing import Optional

# Base paths
BASE_DIR = Path(__file__).resolve().parent.parent.parent
ROOT_DIR = BASE_DIR

# Server settings
HOST: str = "0.0.0.0"
PORT: int = 8000
DEBUG: bool = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")

# Database settings
DB_HOST: str = os.getenv("DB_HOST", "localhost")
DB_PORT: int = int(os.getenv("DB_PORT", "5432"))
DB_NAME: str = os.getenv("DB_NAME", "ai_workspace")
DB_USER: str = os.getenv("DB_USER", "postgres")
DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")

# GitHub OAuth settings
GITHUB_CLIENT_ID: str = os.getenv("GITHUB_CLIENT_ID", "")
GITHUB_CLIENT_SECRET: str = os.getenv("GITHUB_CLIENT_SECRET", "")
GITHUB_REDIRECT_URI: str = os.getenv(
    "GITHUB_REDIRECT_URI", "http://localhost:8000/auth/github/callback"
)

# VS Code settings
VSCODE_PATH: str = os.getenv(
    "VSCODE_PATH", "/Applications/Visual Studio Code.app/Contents/MacOS/code"
)

# Local project directory
PROJECTS_DIR: Path = BASE_DIR / "projects"

# Frontend settings
FRONTEND_URL: str = os.getenv(
    "FRONTEND_URL", "http://localhost:3000"
)


class Settings:
    """Pydantic-like settings class."""

    def __init__(self) -> None:
        self.host = HOST
        self.port = PORT
        self.debug = DEBUG
        self.db_host = DB_HOST
        self.db_port = DB_PORT
        self.db_name = DB_NAME
        self.db_user = DB_USER
        self.db_password = DB_PASSWORD
        self.github_client_id = GITHUB_CLIENT_ID
        self.github_client_secret = GITHUB_CLIENT_SECRET
        self.github_redirect_uri = GITHUB_REDIRECT_URI
        self.vscode_path = VSCODE_PATH
        self.projects_dir = PROJECTS_DIR
        self.frontend_url = FRONTEND_URL


# Default settings instance
settings = Settings()