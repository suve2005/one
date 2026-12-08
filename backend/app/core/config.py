"""Application settings loaded from the repository-root .env file."""

import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT = BACKEND_DIR.parent
# Keep legacy path names available to existing imports.
BASE_DIR = BACKEND_DIR
ROOT_DIR = REPO_ROOT
load_dotenv(REPO_ROOT / ".env", override=False)

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
DEBUG = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "ai_engineering_workspace")
DB_USER = os.getenv("DB_USER", "workspace_app")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")

GITHUB_CLIENT_ID = os.getenv("GITHUB_CLIENT_ID", "")
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET", "")
GITHUB_REDIRECT_URI = os.getenv(
    "GITHUB_REDIRECT_URI", "http://localhost:8000/api/auth/github/callback"
)

VSCODE_PATH = os.getenv(
    "VSCODE_PATH", "/Applications/Visual Studio Code.app/Contents/MacOS/code"
)
PROJECTS_DIR = Path(os.getenv("PROJECTS_DIR", str(BACKEND_DIR / "projects")))
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
SESSION_SECRET_KEY = os.getenv("SESSION_SECRET_KEY", "")


def get_gemini_api_key() -> str | None:
    """Read GEMINI_API_KEY from the process environment (loaded from root .env).

    Returns the trimmed key if present and non-blank, otherwise None.
    Reads os.environ dynamically without caching the secret in module globals
    or Settings.__dict__.
    """
    raw = os.getenv("GEMINI_API_KEY")
    if not raw:
        return None
    cleaned = raw.strip()
    return cleaned or None


class Settings:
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
        self.session_secret_key = SESSION_SECRET_KEY

    @property
    def gemini_api_key(self) -> str | None:
        return get_gemini_api_key()


settings = Settings()
