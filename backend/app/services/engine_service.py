
"""Ownership-aware operations for project engine settings."""

from uuid import UUID, uuid4

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.engine import (
    ProviderCredential,
    EngineProfile,
    ProjectEngineConfig,
    AgentEngineAssignment,
)
from app.services.engine_providers import get_provider
from app.schemas.engine import ProfileCreate, EngineConfigUpdate
from app.services.engine_credentials import (
    store_provider_secret,
    get_provider_secret,
    delete_provider_secret,
    CredentialStoreError,
)


class EngineServiceError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def owned_project(db: Session, project_id: UUID, user_id: UUID) -> Project:
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.user_id == user_id,
        )
    )

    if not project:
        raise EngineServiceError(404, "Project not found.")

    return project


# ---------------------------------------------------------
# Provider credentials
# ---------------------------------------------------------

def create_credential(
    db: Session,
    user_id: UUID,
    provider_id: str,
    label: str,
    api_key: str,
):
    provider = get_provider(provider_id)

    if not provider or not provider["requires_api_key"]:
        raise EngineServiceError(400, "Unsupported API-key provider.")

    credential_id = uuid4()

    try:
        ref = store_provider_secret(
            str(user_id),
            str(credential_id),
            api_key,
        )
    except CredentialStoreError as exc:
        raise EngineServiceError(503, str(exc)) from exc

    item = ProviderCredential(
        id=credential_id,
        user_id=user_id,
        provider_id=provider_id,
        label=label.strip(),
        credential_ref=ref,
        secret_last_four=api_key[-4:],
    )

    db.add(item)

    try:
        db.commit()
        db.refresh(item)

    except IntegrityError as exc:
        db.rollback()

        try:
            delete_provider_secret(ref)
        except Exception:
            pass

        raise EngineServiceError(
            409,
            "A credential with this label already exists for this provider.",
        ) from exc

    except Exception:
        db.rollback()

        try:
            delete_provider_secret(ref)
        except Exception:
            pass

        raise

    return item


def get_owned_credential(
    db: Session,
    credential_id: UUID,
    user_id: UUID,
):
    item = db.scalar(
        select(ProviderCredential).where(
            ProviderCredential.id == credential_id,
            ProviderCredential.user_id == user_id,
        )
    )

    if not item:
        raise EngineServiceError(404, "Credential not found.")

    return item


def delete_credential(db: Session, item: ProviderCredential):
    in_use = db.scalar(
        select(EngineProfile.id)
        .where(EngineProfile.credential_id == item.id)
        .limit(1)
    )

    if in_use:
        raise EngineServiceError(
            409,
            "This credential is used by an engine profile. "
            "Remove or update those profiles before deleting it.",
        )

    ref = item.credential_ref

    db.delete(item)
    db.commit()

    try:
        delete_provider_secret(ref)
    except CredentialStoreError:
        pass


# ---------------------------------------------------------
# Engine profiles
# ---------------------------------------------------------

def validate_profile_payload(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    payload: ProfileCreate,
):
    try:
        payload.validate_model()
    except ValueError as exc:
        raise EngineServiceError(422, str(exc)) from exc

    if payload.credential_id:
        credential = get_owned_credential(
            db,
            payload.credential_id,
            user_id,
        )

        if credential.provider_id != payload.provider_id:
            raise EngineServiceError(
                422,
                "Credential provider does not match profile provider.",
            )

    return True


def create_profile(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    payload: ProfileCreate,
):
    owned_project(db, project_id, user_id)

    validate_profile_payload(
        db,
        project_id,
        user_id,
        payload,
    )

    profile_project_id = (
        project_id if payload.scope == "project" else None
    )

    item = EngineProfile(
        project_id=profile_project_id,
        user_id=user_id,
        scope=payload.scope,
        name=payload.name,
        provider_id=payload.provider_id,
        model_id=payload.model_id,
        credential_id=payload.credential_id,
        base_url=payload.base_url,
        temperature=payload.temperature,
        top_p=payload.top_p,
        max_tokens=payload.max_tokens,
    )

    db.add(item)

    try:
        db.commit()
        db.refresh(item)

    except IntegrityError as exc:
        db.rollback()

        raise EngineServiceError(
            409,
            "An engine profile with this name already exists in this scope.",
        ) from exc

    except Exception:
        db.rollback()
        raise

    return item


def list_profiles(
    db: Session,
    project_id: UUID,
    user_id: UUID,
):
    owned_project(db, project_id, user_id)

    return list(
        db.scalars(
            select(EngineProfile)
            .where(
                EngineProfile.user_id == user_id,
                or_(
                    EngineProfile.project_id == project_id,
                    EngineProfile.scope == "user",
                ),
            )
            .order_by(EngineProfile.created_at)
        )
    )


def get_profile(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    profile_id: UUID,
):
    owned_project(db, project_id, user_id)

    item = db.scalar(
        select(EngineProfile).where(
            EngineProfile.id == profile_id,
            EngineProfile.user_id == user_id,
            or_(
                (
                    (EngineProfile.scope == "project")
                    & (EngineProfile.project_id == project_id)
                ),
                (
                    (EngineProfile.scope == "user")
                    & (EngineProfile.project_id.is_(None))
                ),
            ),
        )
    )

    if not item:
        raise EngineServiceError(404, "Engine profile not found.")

    return item


def delete_profile(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    profile_id: UUID,
):
    item = get_profile(
        db,
        project_id,
        user_id,
        profile_id,
    )

    shared_usage = db.scalar(
        select(ProjectEngineConfig.id)
        .where(ProjectEngineConfig.shared_profile_id == item.id)
        .limit(1)
    )

    assignment_usage = db.scalar(
        select(AgentEngineAssignment.id)
        .where(AgentEngineAssignment.engine_profile_id == item.id)
        .limit(1)
    )

    if shared_usage or assignment_usage:
        raise EngineServiceError(
            409,
            "This engine profile is currently assigned to a project. "
            "Remove its assignments before deleting it.",
        )

    db.delete(item)
    db.commit()


# ---------------------------------------------------------
# Project engine configuration
# ---------------------------------------------------------

def update_config(
    db: Session,
    project_id: UUID,
    user_id: UUID,
    payload: EngineConfigUpdate,
):
    owned_project(db, project_id, user_id)

    config = db.scalar(
        select(ProjectEngineConfig).where(
            ProjectEngineConfig.project_id == project_id
        )
    )

    shared_profile_was_supplied = (
        "shared_profile_id" in payload.model_fields_set
    )

    assignments_were_supplied = (
        "assignments" in payload.model_fields_set
    )

    if shared_profile_was_supplied and payload.shared_profile_id:
        get_profile(
            db,
            project_id,
            user_id,
            payload.shared_profile_id,
        )

    if shared_profile_was_supplied:
        next_shared_profile_id = payload.shared_profile_id
    elif config:
        next_shared_profile_id = config.shared_profile_id
    else:
        next_shared_profile_id = None

    if payload.mode == "shared":
        if not next_shared_profile_id:
            raise EngineServiceError(
                422,
                "A shared engine profile is required in shared mode.",
            )

        get_profile(
            db,
            project_id,
            user_id,
            next_shared_profile_id,
        )

        # Shared mode must not accept assignment changes,
        # even when the supplied assignment list is empty.
        if assignments_were_supplied:
            raise EngineServiceError(
                422,
                "Agent assignments cannot be changed in shared mode.",
            )

    if payload.mode == "individual" and assignments_were_supplied:
        seen_agents = set()

        for assignment in payload.assignments or []:
            if assignment.agent_id in seen_agents:
                raise EngineServiceError(
                    422,
                    "Duplicate agent assignment.",
                )

            seen_agents.add(assignment.agent_id)

            get_profile(
                db,
                project_id,
                user_id,
                assignment.engine_profile_id,
            )

    if not config:
        config = ProjectEngineConfig(
            project_id=project_id,
            mode=payload.mode,
            version=1,
            shared_profile_id=next_shared_profile_id,
        )
        db.add(config)
    else:
        config.mode = payload.mode
        config.shared_profile_id = next_shared_profile_id
        config.version += 1

    # Preserve existing assignments unless explicitly updated
    # while the project is in individual mode.
    if payload.mode == "individual" and assignments_were_supplied:
        db.query(AgentEngineAssignment).filter(
            AgentEngineAssignment.project_id == project_id
        ).delete(synchronize_session=False)

        for assignment in payload.assignments or []:
            db.add(
                AgentEngineAssignment(
                    project_id=project_id,
                    agent_id=assignment.agent_id,
                    engine_profile_id=assignment.engine_profile_id,
                )
            )

    try:
        db.commit()
        db.refresh(config)

    except Exception:
        db.rollback()
        raise

    return config


def read_config(
    db: Session,
    project_id: UUID,
    user_id: UUID,
):
    owned_project(db, project_id, user_id)

    config = db.scalar(
        select(ProjectEngineConfig).where(
            ProjectEngineConfig.project_id == project_id
        )
    )

    assignments = list(
        db.scalars(
            select(AgentEngineAssignment)
            .where(
                AgentEngineAssignment.project_id == project_id
            )
            .order_by(AgentEngineAssignment.agent_id)
        )
    )

    if not config:
        return {
            "project_id": project_id,
            "mode": "shared",
            "shared_profile_id": None,
            "version": 0,
            "assignments": [
                {
                    "agent_id": assignment.agent_id,
                    "engine_profile_id": assignment.engine_profile_id,
                }
                for assignment in assignments
            ],
        }

    return {
        "project_id": project_id,
        "mode": config.mode,
        "shared_profile_id": config.shared_profile_id,
        "version": config.version,
        "assignments": [
            {
                "agent_id": assignment.agent_id,
                "engine_profile_id": assignment.engine_profile_id,
            }
            for assignment in assignments
        ],
    }


# ---------------------------------------------------------
# Profile credential access
# ---------------------------------------------------------

def profile_secret(
    db: Session,
    profile: EngineProfile,
    user_id: UUID,
):
    if not profile.credential_id:
        return None

    credential = get_owned_credential(
        db,
        profile.credential_id,
        user_id,
    )

    try:
        secret = get_provider_secret(credential.credential_ref)
    except CredentialStoreError as exc:
        raise EngineServiceError(503, str(exc)) from exc

    if not secret:
        raise EngineServiceError(
            503,
            "The saved provider credential is unavailable in secure storage.",
        )

    return secret
