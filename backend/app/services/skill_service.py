"""Service for Skill Discovery and Selection."""

import os
import re
import yaml
from pathlib import Path
from typing import List, Optional, Dict, Any, Set

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import Depends, HTTPException

from uuid import UUID

from app.models.selections import ProjectSkillSelection, UnresolvedDependency
from app.models.project import Project
from app.database.session import get_db
from app.services.library_service import LibraryService
from app.schemas.skills import (
    SkillBase,
    SkillDetail,
    SkillSelectionCreate,
    SkillSelectionUpdate,
)


class SkillService:
    """Service for skill discovery and project-level selection management."""

    # Domain mapping from directory names to display names
    DOMAIN_MAP = {
        "01-requirements-planning": "requirements-planning",
        "02-architecture-design": "architecture-design",
        "03-software-engineering": "software-engineering",
        "04-backend": "backend",
        "05-frontend": "frontend",
        "06-testing-verification": "testing-verification",
        "07-debugging": "debugging",
        "08-ai-ml": "ai-ml",
        "09-neuromorphic-computing": "neuromorphic-computing",
        "10-robotics-autonomy": "robotics-autonomy",
        "11-embedded-systems": "embedded-systems",
        "12-digital-hardware": "digital-hardware",
        "13-computer-architecture": "computer-architecture",
        "14-systems-programming": "systems-programming",
        "15-cybersecurity": "cybersecurity",
        "16-devops-infrastructure": "devops-infrastructure",
        "17-research-documentation": "research-documentation",
        "18-engineering-tools": "engineering-tools",
    }

    def __init__(self, db: Session, library_service: LibraryService):
        self.db = db
        self.library_service = library_service

    def discover_skills(self, domain: Optional[str] = None) -> List[SkillBase]:
        """
        Discover all available skills from the centralized library.

        Args:
            domain: Optional domain filter

        Returns:
            List of SkillBase objects with basic metadata.
        """
        if not self.library_service.is_library_available():
            return []

        skills_path = self.library_service.skills_base_path()
        skills = []

        try:
            for domain_dir in skills_path.iterdir():
                if not domain_dir.is_dir():
                    continue

                domain_name = self._get_domain_name(domain_dir.name)
                if domain and domain_name != domain:
                    continue

                for skill_dir in domain_dir.iterdir():
                    if not skill_dir.is_dir():
                        continue

                    skill_manifest = skill_dir / "SKILL.md"
                    if skill_manifest.exists():
                        skill_data = self._parse_skill_manifest(skill_manifest)
                        if skill_data:
                            skill_id = f"{domain_name}/{skill_data.get('id', skill_dir.name)}"
                            skills.append(SkillBase(
                                id=skill_id,
                                name=skill_data.get("name", skill_dir.name),
                                description=skill_data.get("description"),
                                domain=domain_name,
                                file_path=str(skill_manifest)
                            ))
        except Exception:
            return []

        return skills

    def get_skill(self, skill_id: str) -> Optional[SkillDetail]:
        """
        Get detailed information for a specific skill.

        Args:
            skill_id: The skill identifier (format: "domain/skill-name")

        Returns:
            SkillDetail if found, None otherwise.
        """
        if not self.library_service.is_library_available():
            return None

        skills_path = self.library_service.skills_base_path()

        # Parse skill_id to get domain and skill name
        parts = skill_id.split("/", 1)
        if len(parts) != 2:
            return None

        domain_name, skill_name = parts

        # Find the skill directory
        for domain_dir in skills_path.iterdir():
            if domain_dir.is_dir() and self._get_domain_name(domain_dir.name) == domain_name:
                skill_dir = domain_dir / skill_name
                if skill_dir.exists():
                    skill_manifest = skill_dir / "SKILL.md"
                    if skill_manifest.exists():
                        skill_data = self._parse_skill_manifest(skill_manifest)
                        if skill_data:
                            return SkillDetail(
                                id=skill_id,
                                name=skill_data.get("name", skill_name),
                                description=skill_data.get("description"),
                                domain=domain_name,
                                capabilities=skill_data.get("capabilities", []),
                                dependencies=skill_data.get("dependencies", []),
                                compatibility=skill_data.get("compatibility", []),
                                instruction_prompt=skill_data.get("instruction_prompt"),
                                skill_type=skill_data.get("skill_type"),
                            )
                break

        return None

    def get_domains(self) -> List[str]:
        """
        Get list of available skill domains.

        Returns:
            List of domain names.
        """
        if not self.library_service.is_library_available():
            return []

        skills_path = self.library_service.skills_base_path()
        domains = []

        try:
            for domain_dir in skills_path.iterdir():
                if domain_dir.is_dir():
                    domain_name = self._get_domain_name(domain_dir.name)
                    if domain_name:
                        domains.append(domain_name)
        except Exception:
            return []

        return sorted(domains)

    def _get_domain_name(self, dir_name: str) -> Optional[str]:
        """Extract domain name from directory name."""
        # Handle format like "03-software-engineering"
        match = re.match(r"^\d+-(.+)$", dir_name)
        if match:
            return match.group(1).lower()

        # Check if it's in our domain map
        if dir_name.lower() in self.DOMAIN_MAP:
            return self.DOMAIN_MAP[dir_name.lower()]

        return dir_name.lower()

    def _parse_skill_manifest(self, manifest_path: Path) -> Optional[Dict[str, Any]]:
        """
        Parse a skill's SKILL.md manifest file.

        Args:
            manifest_path: Path to the SKILL.md file

        Returns:
            Dictionary with parsed skill metadata.
        """
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                content = f.read()
        except (IOError, UnicodeDecodeError):
            return None

        result = {
            "id": manifest_path.parent.name,
            "name": manifest_path.parent.name,
            "description": None,
            "capabilities": [],
            "dependencies": [],
            "compatibility": [],
            "instruction_prompt": None,
            "skill_type": "unknown",
        }

        # Parse YAML frontmatter
        frontmatter = {}
        if content.startswith("---"):
            try:
                end_marker = content.find("\n---", 3)
                if end_marker != -1:
                    frontmatter_str = content[3:end_marker]
                    frontmatter = yaml.safe_load(frontmatter_str) or {}
            except yaml.YAMLError:
                pass

        # Extract name from frontmatter or content
        if frontmatter.get("name"):
            result["name"] = frontmatter["name"]

        # Extract description from frontmatter or content
        if frontmatter.get("description"):
            result["description"] = frontmatter["description"]
        else:
            result["description"] = self._extract_first_paragraph(content)

        # Determine skill type from presence of certain sections
        if "tools" in content.lower():
            result["skill_type"] = "tool"
        elif "workflow" in content.lower() or "instructions" in content.lower():
            result["skill_type"] = "workflow"
        else:
            result["skill_type"] = "prompt"

        # Prefer explicitly declared YAML capabilities; fall back to Markdown.
        manifest_capabilities = frontmatter.get("capabilities")
        if isinstance(manifest_capabilities, list):
            result["capabilities"] = [
                capability.strip()
                for capability in manifest_capabilities
                if isinstance(capability, str) and capability.strip()
            ]
        elif isinstance(manifest_capabilities, str):
            result["capabilities"] = [
                capability.strip()
                for capability in manifest_capabilities.split(",")
                if capability.strip()
            ]
        else:
            result["capabilities"] = self._extract_capabilities(content)

        # Dependencies are only parsed if explicitly declared
        if frontmatter.get("depends_on"):
            deps = frontmatter["depends_on"]
            if isinstance(deps, str):
                result["dependencies"] = [d.strip() for d in deps.split(",")]
            elif isinstance(deps, list):
                result["dependencies"] = deps
        elif "dependencies" in content.lower():
            # Try to extract from content
            result["dependencies"] = self._extract_dependencies_from_content(content)

        return result

    def _extract_first_paragraph(self, content: str) -> Optional[str]:
        """Extract the first non-empty paragraph from content."""
        lines = content.strip().split("\n")
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and line != "---":
                return line
        return None

    def _extract_capabilities(self, content: str) -> List[str]:
        """Extract capability bullet points from content."""
        capabilities = []
        # Look for common patterns
        patterns = [
            r"##\s*Capabilities?\s*\n",
            r"##\s*What\s*this\s*skill\s*provides\s*\n",
            r"##\s*Overview\s*\n",
        ]

        for pattern in patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                # Extract bullet points after this section
                remaining = content[match.end():]
                next_section = re.search(r"\n##\s+", remaining)
                if next_section:
                    section_text = remaining[:next_section.start()]
                else:
                    section_text = remaining

                bullets = re.findall(r"[-*]\s*(.+?)(?:\n[-*]|\n##|$)", section_text, re.DOTALL)
                capabilities = [b.strip() for b in bullets if b.strip()]
                break

        return capabilities

    def _extract_dependencies_from_content(self, content: str) -> List[str]:
        """Extract dependencies mentioned in content if any."""
        # Look for dependency mentions
        dep_patterns = [
            r"requires?\s+(?:the\s+)?skill[:\s]+([a-zA-Z0-9_\-\s,]+)",
            r"depends? on[:\s]+([a-zA-Z0-9_\-\s,]+)",
        ]

        for pattern in dep_patterns:
            match = re.search(pattern, content, re.IGNORECASE)
            if match:
                deps_str = match.group(1)
                return [d.strip() for d in deps_str.replace(",", " ").split() if d.strip()]

        return []

    def get_project_skill_selections(self, project_id: str) -> List:
        """
        Get all skill selections for a project.

        Args:
            project_id: Project ID (UUID string)

        Returns:
            List of ProjectSkillSelection records
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id
        return (
            self.db.query(ProjectSkillSelection)
            .filter(ProjectSkillSelection.project_id == pid)
            .order_by(ProjectSkillSelection.sort_order, ProjectSkillSelection.created_at)
            .all()
        )

    def add_skill_selection(self, project_id: str, selection: SkillSelectionCreate) -> ProjectSkillSelection:
        """
        Add a skill to the project's selection.

        Args:
            project_id: Project ID (UUID string)
            selection: Selection details

        Returns:
            The created ProjectSkillSelection

        Raises:
            HTTPException: If project not found or selection already exists
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        # Verify project exists
        project = self.db.query(Project).filter(Project.id == pid).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        # Verify skill exists in library
        if not self.get_skill(selection.skill_id):
            raise HTTPException(status_code=404, detail="Skill not found in library")

        # Create selection
        db_selection = ProjectSkillSelection(
            project_id=pid,
            skill_id=selection.skill_id,
            sort_order=0,
        )

        try:
            self.db.add(db_selection)
            self.db.commit()
            self.db.refresh(db_selection)
            return db_selection
        except IntegrityError:
            self.db.rollback()
            raise HTTPException(
                status_code=409,
                detail="Skill already selected for this project"
            )

    def update_skill_selection(self, project_id: str, skill_id: str, update: SkillSelectionUpdate) -> ProjectSkillSelection:
        """
        Update an existing skill selection.

        Args:
            project_id: Project ID (UUID string)
            skill_id: Skill identifier
            update: Update data

        Returns:
            Updated ProjectSkillSelection

        Raises:
            HTTPException: If selection not found
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        selection = (
            self.db.query(ProjectSkillSelection)
            .filter(
                ProjectSkillSelection.project_id == pid,
                ProjectSkillSelection.skill_id == skill_id
            )
            .first()
        )

        if not selection:
            raise HTTPException(status_code=404, detail="Skill selection not found")

        if update.sort_order is not None:
            selection.sort_order = update.sort_order

        self.db.commit()
        self.db.refresh(selection)
        return selection

    def remove_skill_selection(self, project_id: str, skill_id: str) -> None:
        """
        Remove a skill selection from a project.

        Args:
            project_id: Project ID (UUID string)
            skill_id: Skill identifier

        Raises:
            HTTPException: If selection not found
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        selection = (
            self.db.query(ProjectSkillSelection)
            .filter(
                ProjectSkillSelection.project_id == pid,
                ProjectSkillSelection.skill_id == skill_id
            )
            .first()
        )

        if not selection:
            raise HTTPException(status_code=404, detail="Skill selection not found")

        self.db.delete(selection)
        self.db.commit()

    def clear_all_skill_selections(self, project_id: str) -> int:
        """
        Clear all skill selections for a project.

        Args:
            project_id: Project ID (UUID string)

        Returns:
            Number of selections deleted
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        deleted = (
            self.db.query(ProjectSkillSelection)
            .filter(ProjectSkillSelection.project_id == pid)
            .delete()
        )
        self.db.commit()
        return deleted

    def select_all_skills(self, project_id: str) -> dict:
        """
        Select all available skills for a project.

        Args:
            project_id: Project ID (UUID string)

        Returns:
            Dictionary with count of selected skills
        """
        # Get all available skills
        all_skills = self.discover_skills()

        # Clear existing selections
        self.clear_all_skill_selections(project_id)

        # Add all skills
        for idx, skill in enumerate(all_skills):
            selection = SkillSelectionCreate(skill_id=skill.id)
            db_selection = self.add_skill_selection(project_id, selection)
            # Update sort_order to the index
            db_selection.sort_order = idx
            self.db.commit()

        return {"selected_count": len(all_skills)}

    def check_dependencies(self, skill_ids: List[str]) -> Dict[str, List[str]]:
        """
        Check if skills have unresolved dependencies.

        Args:
            skill_ids: List of skill identifiers to check

        Returns:
            Dictionary mapping skill_id to list of missing dependencies
        """
        missing = {}
        available_skill_ids = {s.id for s in self.discover_skills()}

        for skill_id in skill_ids:
            skill = self.get_skill(skill_id)
            if skill and skill.dependencies:
                missing_deps = []
                for dep in skill.dependencies:
                    # Check if dependency exists (simplified check)
                    dep_found = any(dep.lower() in sid.lower() for sid in available_skill_ids)
                    if not dep_found:
                        missing_deps.append(dep)

                if missing_deps:
                    missing[skill_id] = missing_deps

        return missing


def get_skill_service(db: Session = Depends(get_db)) -> SkillService:
    """Dependency provider for SkillService."""
    library_service = LibraryService(db)
    return SkillService(db, library_service)