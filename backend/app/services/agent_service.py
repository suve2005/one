"""Service for Agent Discovery and Selection."""

import os
import re
from pathlib import Path
from typing import List, Optional, Dict, Any

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import Depends, HTTPException

from uuid import UUID

from app.models.selections import ProjectAgentSelection
from app.models.project import Project
from app.database.session import get_db
from app.services.library_service import LibraryService
from app.schemas.agents import (
    AgentBase,
    AgentDetail,
    AgentSelectionCreate,
    AgentSelectionUpdate,
)


class AgentService:
    """Service for agent discovery and project-level selection management."""

    def __init__(self, db: Session, library_service: LibraryService):
        self.db = db
        self.library_service = library_service

    def discover_agents(self) -> List[AgentBase]:
        """
        Discover all available agents from the centralized library.

        Returns:
            List of AgentBase objects with basic metadata.
        """
        if not self.library_service.is_library_available():
            return []

        agents_path = self.library_service.agents_path()
        agents = []

        try:
            for agent_file in agents_path.glob("*.md"):
                agent_data = self._parse_agent_file(agent_file)
                if agent_data:
                    agents.append(AgentBase(
                        id=agent_data.get("id", agent_file.stem),
                        name=agent_data.get("name", agent_file.stem.title()),
                        description=agent_data.get("description"),
                        file_path=str(agent_file)
                    ))
        except Exception:
            # If we can't read the library, return empty list
            return []

        return agents

    def get_agent(self, agent_id: str) -> Optional[AgentDetail]:
        """
        Get detailed information for a specific agent.

        Args:
            agent_id: The agent identifier (filename without .md extension)

        Returns:
            AgentDetail if found, None otherwise.
        """
        if not self.library_service.is_library_available():
            return None

        agents_path = self.library_service.agents_path()
        agent_file = agents_path / f"{agent_id}.md"

        if not agent_file.exists():
            return None

        agent_data = self._parse_agent_file(agent_file)
        if not agent_data:
            return None

        return AgentDetail(
            id=agent_data.get("id", agent_id),
            name=agent_data.get("name", agent_id.title()),
            description=agent_data.get("description"),
            responsibilities=agent_data.get("responsibilities", []),
            objectives=agent_data.get("objectives", []),
            skills=agent_data.get("skills", []),
            domains=agent_data.get("domains", []),
            system_prompt=agent_data.get("system_prompt"),
            tools_schema=agent_data.get("tools_schema", {}),
            category=agent_data.get("category"),
        )

    def _parse_agent_file(self, agent_file: Path) -> Optional[Dict[str, Any]]:
        """
        Parse an agent specification markdown file.

        Args:
            agent_file: Path to the agent markdown file

        Returns:
            Dictionary with parsed agent metadata, or None if parsing fails.
        """
        try:
            with open(agent_file, "r", encoding="utf-8") as f:
                content = f.read()
        except (IOError, UnicodeDecodeError):
            return None

        result = {
            "id": agent_file.stem,
            "name": agent_file.stem.title(),
            "description": self._extract_description(content),
            "responsibilities": self._extract_section(content, "Responsibilities"),
            "objectives": self._extract_numbered_section(content, "Core Objectives"),
            "skills": self._extract_skills_section(content),
            "domains": self._extract_domains_section(content),
            "system_prompt": None,  # Will be populated if present
            "tools_schema": {},
            "category": None,
        }

        # Extract name from Identity section if present
        identity_name = self._extract_identity_name(content)
        if identity_name:
            result["name"] = identity_name

        return result

    def _extract_description(self, content: str) -> Optional[str]:
        """Extract description from the first paragraph or Identity section."""
        # Try to get from Identity section first
        identity_match = re.search(r"##\s+1\.\s*Identity\n\n(#{1,6})?\s*(.+?)(?:\n\n|\n##|$)", content, re.DOTALL)
        if identity_match:
            # Get the first paragraph after Identity heading
            text = identity_match.group(2)
            first_para = text.split("\n")[0].strip()
            if first_para:
                return first_para

        # Fall back to first heading or first paragraph
        lines = content.strip().split("\n")
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#"):
                return line
        return None

    def _extract_identity_name(self, content: str) -> Optional[str]:
        """Extract the agent name from the Identity section."""
        match = re.search(r"##\s*1\.\s*Identity\s*\n\n.+?\*\s*Name:\s*\*\s*(.+?)(?:\n|$)", content, re.DOTALL)
        if match:
            return match.group(1).strip().strip("*").strip()
        return None

    def _extract_section(self, content: str, section_name: str) -> List[str]:
        """Extract bullet points from a section."""
        section_pattern = rf"##\s*{section_name}[^#]*"
        match = re.search(section_pattern, content, re.DOTALL | re.IGNORECASE)

        if not match:
            return []

        section_text = match.group(0)
        # Find the next section heading
        next_section = re.search(r"\n##\s+", section_text[100:])  # Skip first 100 chars
        if next_section:
            section_text = section_text[:100 + next_section.start()]

        # Extract bullet points
        bullets = re.findall(
            r"^[ \t]*[-*][ \t]+(.+?)(?=^[ \t]*[-*][ \t]+|^##[ \t]+|\Z)",
            section_text,
            re.MULTILINE | re.DOTALL,
        )
        return [b.strip() for b in bullets if b.strip()]

    def _extract_numbered_section(self, content: str, section_name: str) -> List[str]:
        """Extract items from a numbered section."""
        section_pattern = rf"##\s*{section_name}[^#]*"
        match = re.search(section_pattern, content, re.DOTALL | re.IGNORECASE)

        if not match:
            return []

        section_text = match.group(0)
        # Find the next section heading
        next_section = re.search(r"\n##\s+", section_text[100:])
        if next_section:
            section_text = section_text[:100 + next_section.start()]

        # Extract numbered items
        items = re.findall(
            r"^[ \t]*[0-9]+\.[ \t]+(.+?)(?=^[ \t]*[0-9]+\.[ \t]+|^##[ \t]+|\Z)",
            section_text,
            re.MULTILINE | re.DOTALL,
        )
        return [i.strip() for i in items if i.strip()]

    def _extract_skills_section(self, content: str) -> List[str]:
        """Extract skills from the Skills and Knowledge section."""
        return self._extract_section(content, "Skills and Knowledge")

    def _extract_domains_section(self, content: str) -> List[str]:
        """Extract domains from the Skills and Knowledge section."""
        # Look for domain-specific skills
        skills = self._extract_skills_section(content)
        domains = []
        for skill in skills:
            # Check if it's a domain skill
            if "domain" in skill.lower() or skill in ["domain-modeling", "api-and-interface-design", "codebase-design"]:
                domains.append(skill)
        return domains

    def get_project_agent_selections(self, project_id: str) -> List:
        """
        Get all agent selections for a project.

        Args:
            project_id: Project ID (UUID string)

        Returns:
            List of ProjectAgentSelection records
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id
        return (
            self.db.query(ProjectAgentSelection)
            .filter(ProjectAgentSelection.project_id == pid)
            .order_by(ProjectAgentSelection.sort_order, ProjectAgentSelection.created_at)
            .all()
        )

    def add_agent_selection(self, project_id: str, selection: AgentSelectionCreate) -> ProjectAgentSelection:
        """
        Add an agent to the project's selection.

        Args:
            project_id: Project ID (UUID string)
            selection: Selection details

        Returns:
            The created ProjectAgentSelection

        Raises:
            HTTPException: If project not found or selection already exists
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        # Verify project exists
        project = self.db.query(Project).filter(Project.id == pid).first()
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        # Verify agent exists in library
        if not self.get_agent(selection.agent_id):
            raise HTTPException(status_code=404, detail="Agent not found in library")

        # Create selection
        db_selection = ProjectAgentSelection(
            project_id=pid,
            agent_id=selection.agent_id,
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
                detail="Agent already selected for this project"
            )

    def update_agent_selection(self, project_id: str, agent_id: str, update: AgentSelectionUpdate) -> ProjectAgentSelection:
        """
        Update an existing agent selection.

        Args:
            project_id: Project ID (UUID string)
            agent_id: Agent identifier
            update: Update data

        Returns:
            Updated ProjectAgentSelection

        Raises:
            HTTPException: If selection not found
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        selection = (
            self.db.query(ProjectAgentSelection)
            .filter(
                ProjectAgentSelection.project_id == pid,
                ProjectAgentSelection.agent_id == agent_id
            )
            .first()
        )

        if not selection:
            raise HTTPException(status_code=404, detail="Agent selection not found")

        if update.sort_order is not None:
            selection.sort_order = update.sort_order

        self.db.commit()
        self.db.refresh(selection)
        return selection

    def remove_agent_selection(self, project_id: str, agent_id: str) -> None:
        """
        Remove an agent selection from a project.

        Args:
            project_id: Project ID (UUID string)
            agent_id: Agent identifier

        Raises:
            HTTPException: If selection not found
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        selection = (
            self.db.query(ProjectAgentSelection)
            .filter(
                ProjectAgentSelection.project_id == pid,
                ProjectAgentSelection.agent_id == agent_id
            )
            .first()
        )

        if not selection:
            raise HTTPException(status_code=404, detail="Agent selection not found")

        self.db.delete(selection)
        self.db.commit()

    def clear_all_agent_selections(self, project_id: str) -> int:
        """
        Clear all agent selections for a project.

        Args:
            project_id: Project ID (UUID string)

        Returns:
            Number of selections deleted
        """
        # Convert str to UUID if needed
        pid = UUID(project_id) if isinstance(project_id, str) else project_id

        deleted = (
            self.db.query(ProjectAgentSelection)
            .filter(ProjectAgentSelection.project_id == pid)
            .delete()
        )
        self.db.commit()
        return deleted

    def select_all_agents(self, project_id: str) -> dict:
        """
        Select all available agents for a project.

        Args:
            project_id: Project ID (UUID string)

        Returns:
            Dictionary with count of selected agents
        """
        # Get all available agents
        all_agents = self.discover_agents()

        # Clear existing selections
        self.clear_all_agent_selections(project_id)

        # Add all agents
        for idx, agent in enumerate(all_agents):
            selection = AgentSelectionCreate(agent_id=agent.id)
            db_selection = self.add_agent_selection(project_id, selection)
            # Update sort_order to the index
            db_selection.sort_order = idx
            self.db.commit()

        return {"selected_count": len(all_agents)}


def get_agent_service(db: Session = Depends(get_db)) -> AgentService:
    """Dependency provider for AgentService."""
    library_service = LibraryService(db)
    return AgentService(db, library_service)