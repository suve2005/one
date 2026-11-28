"""Initialize and synchronize the shared personal-agent-toolkit library."""

import shutil
import subprocess
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.library import LibrarySync


LIBRARY_KEY = "personal-agent-toolkit"
LIBRARY_REPOSITORY = (
    "https://github.com/suve2005/personal-agent-toolkit.git"
)
LIBRARY_PATH = (
    Path.home()
    / ".ai-workspace"
    / "library"
    / "personal-agent-toolkit"
)

_operation_lock = threading.Lock()


class LibraryOperationError(RuntimeError):
    """Raised when a library operation cannot be completed."""


class LibraryService:
    """Manage the user's shared local toolkit checkout."""

    def __init__(self, db: Session):
        self.db = db

    def _git(self, args: list[str], cwd: Path | None = None) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )

        if result.returncode != 0:
            message = result.stderr.strip() or "Git operation failed"
            raise LibraryOperationError(message[:1000])

        return result.stdout.strip()

    def _inspect_checkout(self, path: Path) -> str:
        """Verify that a checkout is a Git repository with the expected origin."""

        if not path.is_dir():
            raise LibraryOperationError("Toolkit library directory is missing")

        is_repository = self._git(
            ["rev-parse", "--is-inside-work-tree"],
            cwd=path,
        )

        if is_repository != "true":
            raise LibraryOperationError("Toolkit directory is not a Git repository")

        origin = self._git(
            ["remote", "get-url", "origin"],
            cwd=path,
        )

        normalize = lambda value: value.rstrip("/").removesuffix(".git").casefold()

        if normalize(origin) != normalize(LIBRARY_REPOSITORY):
            raise LibraryOperationError(
                "Toolkit checkout has an unexpected Git origin"
            )

        return self._git(["rev-parse", "HEAD"], cwd=path)

    def _clone_temporary(self, parent: Path) -> tuple[Path, Path, str]:
        """Clone the remote repository into a temporary sibling directory."""

        temp_root = Path(
            tempfile.mkdtemp(
                prefix=".personal-agent-toolkit-",
                dir=parent,
            )
        )
        checkout = temp_root / "checkout"

        try:
            self._git(
                [
                    "clone",
                    "--depth",
                    "1",
                    LIBRARY_REPOSITORY,
                    str(checkout),
                ]
            )
            commit_hash = self._inspect_checkout(checkout)
            return temp_root, checkout, commit_hash
        except Exception:
            shutil.rmtree(temp_root, ignore_errors=True)
            raise

    def _save_record(
        self,
        commit_hash: str,
        *,
        mark_synced: bool,
    ) -> LibrarySync:
        record = (
            self.db.query(LibrarySync)
            .filter(LibrarySync.library_key == LIBRARY_KEY)
            .first()
        )

        if record is None:
            record = LibrarySync(
                library_key=LIBRARY_KEY,
                repository_url=LIBRARY_REPOSITORY,
            )
            self.db.add(record)

        record.repository_url = LIBRARY_REPOSITORY
        record.commit_hash = commit_hash

        if mark_synced:
            record.last_synced_at = datetime.now(timezone.utc)

        try:
            self.db.commit()
            self.db.refresh(record)
        except Exception:
            self.db.rollback()
            raise

        return record

    def get_status(self) -> dict:
        """Return library state without exposing its local filesystem path."""

        record = (
            self.db.query(LibrarySync)
            .filter(LibrarySync.library_key == LIBRARY_KEY)
            .first()
        )

        initialized = LIBRARY_PATH.exists()
        valid = False
        current_commit = None
        error = None

        if initialized:
            try:
                current_commit = self._inspect_checkout(LIBRARY_PATH)
                valid = True
            except Exception as exc:
                error = str(exc)
        else:
            error = "Toolkit library has not been initialized"

        return {
            "initialized": initialized,
            "valid": valid,
            "current_commit": current_commit,
            "last_synced_at": record.last_synced_at if record else None,
            "sync_in_progress": _operation_lock.locked(),
            "error": error,
        }

    def initialize(self) -> dict:
        """Clone on first use; reuse an existing valid checkout without pulling."""

        if not _operation_lock.acquire(blocking=False):
            raise LibraryOperationError("A library operation is already in progress")

        temp_root = None

        try:
            if LIBRARY_PATH.exists():
                commit_hash = self._inspect_checkout(LIBRARY_PATH)
                self._save_record(commit_hash, mark_synced=False)
            else:
                LIBRARY_PATH.parent.mkdir(parents=True, exist_ok=True)
                temp_root, checkout, commit_hash = self._clone_temporary(
                    LIBRARY_PATH.parent
                )

                checkout.rename(LIBRARY_PATH)

                try:
                    self._save_record(commit_hash, mark_synced=True)
                    from app.services.discovery_service import invalidate_catalog_cache
                    invalidate_catalog_cache()  
                except Exception:
                    shutil.rmtree(LIBRARY_PATH, ignore_errors=True)
                    raise

        finally:
            if temp_root:
                shutil.rmtree(temp_root, ignore_errors=True)
            _operation_lock.release()

        return self.get_status()

    def sync(self) -> dict:
        """Explicitly fetch a fresh checkout and replace the current one safely."""

        if not _operation_lock.acquire(blocking=False):
            raise LibraryOperationError("A library operation is already in progress")

        temp_root = None
        backup_path = None
        moved_old_checkout = False
        moved_new_checkout = False

        try:
            if not LIBRARY_PATH.exists():
                raise LibraryOperationError(
                    "Initialize the toolkit library before synchronizing it"
                )

            self._inspect_checkout(LIBRARY_PATH)

            working_tree = self._git(
                ["status", "--porcelain", "--untracked-files=all"],
                cwd=LIBRARY_PATH,
            )

            if working_tree:
                raise LibraryOperationError(
                    "Toolkit library contains local changes. "
                    "Commit or back them up before synchronizing."
                )

            temp_root, checkout, commit_hash = self._clone_temporary(
                LIBRARY_PATH.parent
            )

            backup_path = (
                LIBRARY_PATH.parent
                / f".personal-agent-toolkit-backup-{uuid4().hex}"
            )

            LIBRARY_PATH.rename(backup_path)
            moved_old_checkout = True

            checkout.rename(LIBRARY_PATH)
            moved_new_checkout = True

            try:
                self._save_record(commit_hash, mark_synced=True)
                from app.services.discovery_service import invalidate_catalog_cache
                invalidate_catalog_cache()
            except Exception:
                shutil.rmtree(LIBRARY_PATH, ignore_errors=True)
                moved_new_checkout = False
                backup_path.rename(LIBRARY_PATH)
                moved_old_checkout = False
                raise

            shutil.rmtree(backup_path, ignore_errors=True)
            moved_old_checkout = False

        except Exception:
            self.db.rollback()

            if moved_new_checkout and LIBRARY_PATH.exists():
                shutil.rmtree(LIBRARY_PATH, ignore_errors=True)

            if (
                moved_old_checkout
                and backup_path
                and backup_path.exists()
                and not LIBRARY_PATH.exists()
            ):
                backup_path.rename(LIBRARY_PATH)

            raise

        finally:
            if temp_root:
                shutil.rmtree(temp_root, ignore_errors=True)
            _operation_lock.release()

        return self.get_status()


def get_library_service(
    db: Session = Depends(get_db),
) -> LibraryService:
    """Dependency provider for LibraryService."""

    return LibraryService(db)