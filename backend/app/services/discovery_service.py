"""Read-only discovery of canonical toolkit agents and skills."""

import hashlib
import re
import threading
from pathlib import Path
from typing import Any

import yaml

from app.services.library_service import LibraryOperationError, LibraryService


_CACHE: dict[str, dict[str, Any]] = {}
_CACHE_LOCK = threading.Lock()


class LibraryNotReadyError(RuntimeError):
    """Raised when the local toolkit library is unavailable."""


class CatalogItemNotFoundError(LookupError):
    """Raised when a requested catalog item does not exist."""


def invalidate_catalog_cache() -> None:
    """Clear the in-memory catalog after a successful library update."""

    with _CACHE_LOCK:
        _CACHE.clear()


def _domain_name(domain_id: str) -> str:
    return re.sub(r"^\d+-", "", domain_id).replace("-", " ").title()


def _parse_agent_sections(content: str) -> tuple[str, list[dict[str, str]], str | None]:
    """Extract an agent title and level-two Markdown sections."""

    lines = content.splitlines()
    title = ""
    headings = []

    for index, line in enumerate(lines):
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)

        if not match:
            continue

        level = len(match.group(1))
        heading = match.group(2).strip()

        if level == 1 and not title:
            title = heading

        if level == 2:
            headings.append((index, heading))

    sections = []

    for position, (start, heading) in enumerate(headings):
        end = (
            headings[position + 1][0]
            if position + 1 < len(headings)
            else len(lines)
        )

        section_content = "\n".join(lines[start + 1:end]).strip()

        sections.append({
            "heading": heading,
            "content": section_content,
        })

    identity = next(
        (
            section["content"]
            for section in sections
            if re.sub(r"^\d+\.\s*", "", section["heading"]).casefold()
            == "identity"
        ),
        "",
    )

    description = None

    for paragraph in re.split(r"\n\s*\n", identity):
        paragraph = paragraph.strip()

        if not paragraph or paragraph.startswith(("#", "-", "*")):
            continue

        description = paragraph
        break

    return title, sections, description


def _parse_skill_frontmatter(
    content: str,
    source_path: str,
) -> tuple[dict[str, Any], str, list[dict[str, Any]]]:
    """Parse YAML frontmatter without assuming optional metadata fields."""

    diagnostics = []
    match = re.match(
        r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)",
        content,
        flags=re.DOTALL,
    )

    if not match:
        diagnostics.append({
            "item_type": "skill",
            "source_path": source_path,
            "message": "Missing or malformed YAML frontmatter",
        })
        return {}, content, diagnostics

    try:
        metadata = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        diagnostics.append({
            "item_type": "skill",
            "source_path": source_path,
            "message": f"Invalid YAML frontmatter: {exc}",
        })
        return {}, content, diagnostics

    if not isinstance(metadata, dict):
        diagnostics.append({
            "item_type": "skill",
            "source_path": source_path,
            "message": "YAML frontmatter must be a mapping",
        })
        return {}, content, diagnostics

    body = content[match.end():]

    return metadata, body, diagnostics


class DiscoveryService:
    """Build and query an in-memory catalog from the local toolkit."""

    def __init__(self, library_service: LibraryService | None = None):
        self._library_service = library_service

        if library_service is not None:
            self.library_path = library_service.library_path
        else:
            from app.config.toolkit_config import get_toolkit_path

            self.library_path = Path(get_toolkit_path())

    def _cache_key(self) -> str:
        return str(Path(self.library_path).resolve(strict=False))

    def _inspect_library(self) -> str:
        """Validate the toolkit with LibraryService Git and origin checks."""

        inspector = self._library_service or LibraryService.__new__(LibraryService)

        try:
            return inspector._inspect_checkout(Path(self.library_path))
        except LibraryOperationError as exc:
            raise LibraryNotReadyError(
                str(exc) or "Toolkit library is not initialized. Initialize it first."
            ) from exc

    def _build_catalog(self) -> dict[str, Any]:
        """Read canonical files and build a deterministic catalog."""

        toolkit_commit = self._inspect_library()

        agents_root = self.library_path / "agents"
        skills_root = self.library_path / "skills"

        if not agents_root.is_dir() or not skills_root.is_dir():
            raise LibraryNotReadyError(
                "Toolkit checkout is missing its canonical agents or skills directory"
            )

        agents = []
        agent_details = {}
        skills = []
        skill_details = {}
        domains = []
        diagnostics = []
        revision_hash = hashlib.sha256()

        canonical_files = []

        canonical_files.extend(
            path
            for path in agents_root.glob("*.md")
            if path.is_file() and not path.is_symlink()
        )

        skills_root_resolved = skills_root.resolve()

        for path in skills_root.rglob("SKILL.md"):
            if path.is_symlink() or not path.is_file():
                continue

            if not path.resolve().is_relative_to(skills_root_resolved):
                continue

            canonical_files.append(path)

        canonical_files.sort(
            key=lambda path: path.relative_to(self.library_path).as_posix()
        )

        for path in canonical_files:
            source_path = path.relative_to(self.library_path).as_posix()

            try:
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                diagnostics.append({
                    "item_type": (
                        "agent" if path.parent == agents_root else "skill"
                    ),
                    "source_path": source_path,
                    "message": f"Unable to read definition: {exc}",
                })
                revision_hash.update(source_path.encode("utf-8"))
                continue

            revision_hash.update(source_path.encode("utf-8"))
            revision_hash.update(b"\0")
            revision_hash.update(content.encode("utf-8"))
            revision_hash.update(b"\0")

            if path.parent == agents_root:
                item_id = path.stem
                title, sections, description = _parse_agent_sections(content)

                if not title:
                    title = path.stem.replace("-", " ").title()
                    diagnostics.append({
                        "item_type": "agent",
                        "item_id": item_id,
                        "source_path": source_path,
                        "message": "Agent definition has no level-one Markdown title",
                    })

                item = {
                    "id": item_id,
                    "name": title,
                    "description": description,
                    "source_path": source_path,
                    "domain_id": None,
                    "domain_name": None,
                    "frontmatter": {},
                }

                agents.append(item)
                agent_details[item_id] = {
                    **item,
                    "content": content,
                    "sections": sections,
                }

            else:
                relative_parent = path.parent.relative_to(skills_root)
                item_id = relative_parent.as_posix()
                domain_id = relative_parent.parts[0]
                fallback_name = path.parent.name.replace("-", " ").title()

                metadata, body, parse_diagnostics = _parse_skill_frontmatter(
                    content,
                    source_path,
                )

                for diagnostic in parse_diagnostics:
                    diagnostic["item_id"] = item_id
                    diagnostics.append(diagnostic)

                if parse_diagnostics:
                    continue

                name = metadata.get("name")
                description = metadata.get("description")

                if not isinstance(name, str) or not name.strip():
                    name = fallback_name
                    diagnostics.append({
                        "item_type": "skill",
                        "item_id": item_id,
                        "source_path": source_path,
                        "message": "Skill metadata has no valid name; using its directory name",
                    })

                if description is not None and not isinstance(description, str):
                    diagnostics.append({
                        "item_type": "skill",
                        "item_id": item_id,
                        "source_path": source_path,
                        "message": "Skill description is not a string",
                    })
                    description = None

                if not isinstance(description, str):
                    description = None

                item = {
                    "id": item_id,
                    "name": name.strip(),
                    "description": description,
                    "source_path": source_path,
                    "domain_id": domain_id,
                    "domain_name": _domain_name(domain_id),
                    "frontmatter": metadata,
                }

                skills.append(item)
                skill_details[item_id] = {
                    **item,
                    "content": body,
                    "sections": [],
                }

        skill_counts = {}

        for skill in skills:
            domain_id = skill["domain_id"]
            skill_counts[domain_id] = skill_counts.get(domain_id, 0) + 1

        domain_dirs = sorted(
            (
                path
                for path in skills_root.iterdir()
                if path.is_dir()
                and not path.is_symlink()
                and re.match(r"^\d{2}-", path.name)
            ),
            key=lambda path: path.name,
        )

        for path in domain_dirs:
            domains.append({
                "id": path.name,
                "name": _domain_name(path.name),
                "skill_count": skill_counts.get(path.name, 0),
            })

        return {
            "toolkit_commit": toolkit_commit,
            "catalog_revision": revision_hash.hexdigest(),
            "agents": agents,
            "agent_details": agent_details,
            "skills": skills,
            "skill_details": skill_details,
            "domains": domains,
            "diagnostics": diagnostics,
        }

    def _catalog(self) -> dict[str, Any]:
        """Return the cached catalog, building it when necessary."""

        cache_key = self._cache_key()

        with _CACHE_LOCK:
            cached = _CACHE.get(cache_key)

            if cached is None:
                cached = self._build_catalog()
                _CACHE[cache_key] = cached

            return cached

    def list_agents(self) -> dict[str, Any]:
        catalog = self._catalog()

        return {
            "items": catalog["agents"],
            "total": len(catalog["agents"]),
            "toolkit_commit": catalog["toolkit_commit"],
            "catalog_revision": catalog["catalog_revision"],
        }

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        catalog = self._catalog()
        item = catalog["agent_details"].get(agent_id)

        if item is None:
            raise CatalogItemNotFoundError("Agent not found")

        return item

    def list_skills(self, domain: str | None = None) -> dict[str, Any]:
        catalog = self._catalog()
        items = catalog["skills"]

        if domain:
            items = [
                item for item in items
                if item["domain_id"] == domain
            ]

        return {
            "items": items,
            "total": len(items),
            "toolkit_commit": catalog["toolkit_commit"],
            "catalog_revision": catalog["catalog_revision"],
        }

    def get_skill(self, skill_id: str) -> dict[str, Any]:
        catalog = self._catalog()
        item = catalog["skill_details"].get(skill_id)

        if item is None:
            raise CatalogItemNotFoundError("Skill not found")

        return item

    def list_domains(self) -> dict[str, Any]:
        catalog = self._catalog()

        return {
            "domains": catalog["domains"],
            "toolkit_commit": catalog["toolkit_commit"],
            "catalog_revision": catalog["catalog_revision"],
        }

    def get_diagnostics(self) -> dict[str, Any]:
        catalog = self._catalog()

        return {
            "diagnostics": catalog["diagnostics"],
            "toolkit_commit": catalog["toolkit_commit"],
            "catalog_revision": catalog["catalog_revision"],
        }