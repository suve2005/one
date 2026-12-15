"""V1 repo-relative write-scope representation for Vash execution authority.

A run's ``agent_runs.write_scope`` is a JSON object.  No richer scope language
existed before Stage 3B, so this module defines the small V1 shape used by the
lease service:

``{"paths": ["src/api", "docs/handbook.md"]}``
    The run may write only inside those repo-relative paths.

Anything else (missing object, missing/blank ``paths``, a non-list value, an
empty list) is deliberately interpreted as **workspace-wide** authority.  A
malformed or absent scope is never treated as proof of disjointness.

Paths are normalized deterministically:

* backslashes become ``/``;
* duplicate separators and ``.`` segments are removed;
* the value is compared case-insensitively;
* a path and its ancestor or descendant overlap (``src`` overlaps
  ``src/api``; ``src`` does not overlap ``srcx``).

Absolute paths, Windows drive-qualified paths and any path containing ``..``
are rejected rather than normalized, because accepting them would let a
declared scope escape the workspace.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

MAX_SCOPE_PATHS = 64
MAX_SCOPE_PATH_LENGTH = 256

_WINDOWS_DRIVE_PATTERN = re.compile(r"^[A-Za-z]:")


class WriteScopeError(ValueError):
    """A declared write scope contained an unsafe path."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        field: str = "write_scope",
    ) -> None:
        super().__init__(message)
        self.code = code
        self.field = field


@dataclass(frozen=True, slots=True)
class WorkspaceScope:
    """A normalized write scope.

    ``paths is None`` means workspace-wide authority.  An empty tuple is never
    produced; an empty declaration is workspace-wide.
    """

    paths: tuple[str, ...] | None = None

    @property
    def is_workspace_wide(self) -> bool:
        return self.paths is None

    def to_json(self) -> dict[str, Any]:
        """Return the persisted V1 JSON shape."""

        if self.paths is None:
            return {"mode": "workspace"}
        return {"mode": "paths", "paths": list(self.paths)}

    def overlaps(self, other: "WorkspaceScope") -> bool:
        """Return whether two scopes could write the same path.

        Workspace-wide authority overlaps everything.  Otherwise scopes
        overlap when one normalized path is equal to, an ancestor of, or a
        descendant of the other.
        """

        if self.paths is None or other.paths is None:
            return True
        for left in self.paths:
            for right in other.paths:
                if _path_overlaps(left, right):
                    return True
        return False


def _normalize_path(raw: Any) -> str:
    if not isinstance(raw, str):
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope paths must be strings",
        )

    value = raw.strip().replace("\\", "/")
    if not value:
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope contains a blank path",
        )
    if len(value) > MAX_SCOPE_PATH_LENGTH:
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope path exceeds the maximum length of "
            f"{MAX_SCOPE_PATH_LENGTH} characters",
        )
    if value.startswith("/"):
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope paths must be repo-relative, not absolute",
        )
    if _WINDOWS_DRIVE_PATTERN.match(value):
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope paths must not be drive-qualified",
        )

    segments = [
        segment for segment in value.split("/") if segment not in ("", ".")
    ]
    if any(segment == ".." for segment in segments):
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope paths must not contain '..' segments",
        )
    if not segments:
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope path resolves to the workspace root",
        )
    return "/".join(segments).casefold()


def parse_write_scope(value: Any) -> WorkspaceScope:
    """Interpret a declared scope, conservatively.

    Recognized ``paths`` declarations are normalized.  Missing, empty or
    unrecognized shapes are workspace-wide.  Only an unsafe declared path is
    rejected.
    """

    if not isinstance(value, Mapping):
        return WorkspaceScope()

    raw_paths = value.get("paths")
    if raw_paths is None:
        return WorkspaceScope()
    if not isinstance(raw_paths, (list, tuple)):
        return WorkspaceScope()
    if len(raw_paths) == 0:
        return WorkspaceScope()
    if len(raw_paths) > MAX_SCOPE_PATHS:
        raise WriteScopeError(
            "invalid_write_scope",
            "write_scope declares too many paths; maximum is "
            f"{MAX_SCOPE_PATHS}",
        )

    normalized = sorted({_normalize_path(item) for item in raw_paths})
    if not normalized:
        return WorkspaceScope()
    return WorkspaceScope(paths=tuple(normalized))


def _path_overlaps(left: str, right: str) -> bool:
    if left == right:
        return True
    return left.startswith(right + "/") or right.startswith(left + "/")
