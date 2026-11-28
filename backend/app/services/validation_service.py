from uuid import UUID

from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.selections import (
    ProjectAgentSelection,
    ProjectConfiguration,
    ProjectSkillSelection,
)
from app.schemas.validation import (
    ConfigurationValidationIssue,
    ConfigurationValidationResponse,
)
from app.services.discovery_service import DiscoveryService


class ProjectNotFoundError(Exception):
    pass


def _get_field(item, field, default=None):
    if isinstance(item, dict):
        return item.get(field, default)

    return getattr(item, field, default)


def _get_catalog_items(response):
    if isinstance(response, list):
        return response

    if isinstance(response, dict):
        return response.get("items", [])

    return getattr(response, "items", []) or []


def _get_catalog_revision(response):
    if isinstance(response, dict):
        return response.get("catalog_revision")

    return getattr(response, "catalog_revision", None)


def _declared_ids(value):
    """
    Read only explicit catalog item IDs.

    Supported formats:
      - A single string ID
      - A list of string IDs

    Other metadata formats are deliberately ignored.
    """
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, list):
        values = value
    else:
        return []

    return [
        item.strip()
        for item in values
        if isinstance(item, str) and item.strip()
    ]


class ConfigurationValidationService:
    def __init__(self):
        self.discovery = DiscoveryService()

    def validate(
        self,
        db: Session,
        user_id: UUID,
        project_id: UUID,
    ) -> ConfigurationValidationResponse:
        project = (
            db.query(Project)
            .filter(
                Project.id == project_id,
                Project.user_id == user_id,
            )
            .first()
        )

        if project is None:
            raise ProjectNotFoundError()

        configuration = (
            db.query(ProjectConfiguration)
            .filter(ProjectConfiguration.project_id == project_id)
            .first()
        )

        agent_selections = (
            db.query(ProjectAgentSelection)
            .filter(ProjectAgentSelection.project_id == project_id)
            .order_by(
                ProjectAgentSelection.sort_order,
                ProjectAgentSelection.id,
            )
            .all()
        )

        skill_selections = (
            db.query(ProjectSkillSelection)
            .filter(ProjectSkillSelection.project_id == project_id)
            .order_by(
                ProjectSkillSelection.sort_order,
                ProjectSkillSelection.id,
            )
            .all()
        )

        selected_agents = [row.agent_id for row in agent_selections]
        selected_skills = [row.skill_id for row in skill_selections]

        selected_ids = set(selected_agents + selected_skills)

        agent_response = self.discovery.list_agents()
        skill_response = self.discovery.list_skills()

        agent_items = _get_catalog_items(agent_response)
        skill_items = _get_catalog_items(skill_response)

        available_agents = {
            _get_field(item, "id"): item
            for item in agent_items
            if _get_field(item, "id")
        }

        available_skills = {
            _get_field(item, "id"): item
            for item in skill_items
            if _get_field(item, "id")
        }

        available_items = {
            **available_agents,
            **available_skills,
        }

        issues = []
        issue_keys = set()

        def add_issue(
            code,
            severity,
            item_type,
            item_id,
            related_item_id,
            message,
        ):
            key = (
                code,
                item_type,
                item_id,
                related_item_id,
            )

            if key in issue_keys:
                return

            issue_keys.add(key)

            issues.append(
                ConfigurationValidationIssue(
                    code=code,
                    severity=severity,
                    item_type=item_type,
                    item_id=item_id,
                    related_item_id=related_item_id,
                    message=message,
                )
            )

        # Check whether every saved agent still exists.
        for agent_id in selected_agents:
            if agent_id not in available_agents:
                add_issue(
                    code="selected_agent_unavailable",
                    severity="error",
                    item_type="agent",
                    item_id=agent_id,
                    related_item_id=None,
                    message=(
                        f"Selected agent '{agent_id}' is not present "
                        "in the current toolkit catalog."
                    ),
                )

        # Check whether every saved skill still exists.
        for skill_id in selected_skills:
            if skill_id not in available_skills:
                add_issue(
                    code="selected_skill_unavailable",
                    severity="error",
                    item_type="skill",
                    item_id=skill_id,
                    related_item_id=None,
                    message=(
                        f"Selected skill '{skill_id}' is not present "
                        "in the current toolkit catalog."
                    ),
                )

        # Validate metadata declarations for selected items only.
        selected_items = [
            ("agent", item_id)
            for item_id in selected_agents
            if item_id in available_agents
        ] + [
            ("skill", item_id)
            for item_id in selected_skills
            if item_id in available_skills
        ]

        for item_type, item_id in selected_items:
            item = available_items[item_id]
            frontmatter = _get_field(item, "frontmatter", {})

            if not isinstance(frontmatter, dict):
                continue

            # "requires" must contain IDs of other catalog items.
            for dependency_id in _declared_ids(
                frontmatter.get("requires")
            ):
                if dependency_id not in available_items:
                    add_issue(
                        code="declared_dependency_unavailable",
                        severity="error",
                        item_type=item_type,
                        item_id=item_id,
                        related_item_id=dependency_id,
                        message=(
                            f"'{item_id}' declares a requirement "
                            f"'{dependency_id}', but that item is "
                            "not present in the current catalog."
                        ),
                    )

                elif dependency_id not in selected_ids:
                    add_issue(
                        code="required_item_not_selected",
                        severity="error",
                        item_type=item_type,
                        item_id=item_id,
                        related_item_id=dependency_id,
                        message=(
                            f"'{item_id}' requires '{dependency_id}', "
                            "but it is not selected for this project."
                        ),
                    )

            # "incompatible_with" must contain IDs of other catalog items.
            for incompatible_id in _declared_ids(
                frontmatter.get("incompatible_with")
            ):
                if incompatible_id not in available_items:
                    add_issue(
                        code="compatibility_target_unavailable",
                        severity="warning",
                        item_type=item_type,
                        item_id=item_id,
                        related_item_id=incompatible_id,
                        message=(
                            f"'{item_id}' declares a compatibility "
                            f"restriction involving '{incompatible_id}', "
                            "but that item is not present in the catalog."
                        ),
                    )

                elif (
                    incompatible_id in selected_ids
                    and incompatible_id != item_id
                ):
                    add_issue(
                        code="declared_incompatibility",
                        severity="error",
                        item_type=item_type,
                        item_id=item_id,
                        related_item_id=incompatible_id,
                        message=(
                            f"'{item_id}' declares that it is incompatible "
                            f"with '{incompatible_id}', and both are selected."
                        ),
                    )

        agent_revision = _get_catalog_revision(agent_response)
        skill_revision = _get_catalog_revision(skill_response)

        catalog_revision = agent_revision or skill_revision

        valid = not any(
            issue.severity == "error"
            for issue in issues
        )

        return ConfigurationValidationResponse(
            project_id=project_id,
            valid=valid,
            catalog_revision=catalog_revision,
            configuration_version=(
                configuration.version if configuration else 0
            ),
            selected_agents=len(selected_agents),
            selected_skills=len(selected_skills),
            issues=issues,
        )