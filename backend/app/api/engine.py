
"""AI engine catalogue, credentials, profiles and project configuration API."""

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.api.auth import get_current_user
from app.models.project import User
from app.models.engine import ProviderCredential
from app.schemas.engine import (
    CredentialCreate,
    CredentialUpdate,
    CredentialRead,
    ProfileCreate,
    ProfileRead,
    EngineConfigUpdate,
    EngineConfigRead,
    ConnectionTestRequest,
)
from app.services.engine_providers import (
    get_provider,
    list_models,
    list_providers,
)
from app.services.engine_service import (
    EngineServiceError,
    owned_project,
    create_credential,
    get_owned_credential,
    delete_credential,
    create_profile,
    list_profiles,
    get_profile,
    delete_profile,
    update_config,
    read_config,
    profile_secret,
)
from app.services.engine_credentials import (
    store_provider_secret,
    get_provider_secret,
    delete_provider_secret,
    CredentialStoreError,
)
from app.services.engine_connection import test_provider_connection


router = APIRouter()


def handle_error(exc: EngineServiceError):
    raise HTTPException(
        status_code=exc.status_code,
        detail=exc.message,
    )


# ---------------------------------------------------------
# Provider catalogue
# ---------------------------------------------------------

@router.get("/engine/providers")
def providers():
    return {"providers": list_providers()}


@router.get("/engine/providers/{provider_id}")
def provider_detail(provider_id: str):
    item = get_provider(provider_id)

    if item is None:
        raise HTTPException(404, "AI provider not found.")

    return item


@router.get("/engine/providers/{provider_id}/models")
def provider_models(provider_id: str):
    models = list_models(provider_id)

    if models is None:
        raise HTTPException(404, "AI provider not found.")

    return {
        "provider_id": provider_id.strip().lower(),
        "models": models,
    }


# ---------------------------------------------------------
# Provider credentials
# ---------------------------------------------------------

@router.post(
    "/engine/credentials",
    response_model=CredentialRead,
    status_code=status.HTTP_201_CREATED,
)
def add_credential(
    payload: CredentialCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return create_credential(
            db,
            user.id,
            payload.provider_id,
            payload.label,
            payload.api_key,
        )
    except EngineServiceError as exc:
        handle_error(exc)


@router.get(
    "/engine/credentials",
    response_model=list[CredentialRead],
)
def credentials(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list(
        db.scalars(
            select(ProviderCredential)
            .where(ProviderCredential.user_id == user.id)
            .order_by(ProviderCredential.created_at.desc())
        )
    )


@router.get(
    "/engine/credentials/{credential_id}",
    response_model=CredentialRead,
)
def credential_detail(
    credential_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return get_owned_credential(db, credential_id, user.id)
    except EngineServiceError as exc:
        handle_error(exc)


@router.put(
    "/engine/credentials/{credential_id}",
    response_model=CredentialRead,
)
def update_credential(
    credential_id: UUID,
    payload: CredentialUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        item = get_owned_credential(db, credential_id, user.id)

        old_ref = item.credential_ref
        new_ref = None

        # Store a replacement secret under a new reference.
        # The original secret remains available until the database
        # update succeeds.
        if payload.api_key is not None:
            new_secret_id = uuid4()

            new_ref = store_provider_secret(
                str(user.id),
                str(new_secret_id),
                payload.api_key,
            )

        if payload.label is not None:
            item.label = payload.label.strip()

        if new_ref is not None:
            item.credential_ref = new_ref
            item.secret_last_four = payload.api_key[-4:]

        try:
            db.commit()
            db.refresh(item)

        except IntegrityError as exc:
            db.rollback()

            if new_ref:
                try:
                    delete_provider_secret(new_ref)
                except CredentialStoreError:
                    pass

            raise HTTPException(
                status_code=409,
                detail=(
                    "A credential with this label already exists "
                    "for this provider."
                ),
            ) from exc

        except Exception:
            db.rollback()

            if new_ref:
                try:
                    delete_provider_secret(new_ref)
                except CredentialStoreError:
                    pass

            raise

        # Delete the old secret only after the database update succeeds.
        if new_ref:
            try:
                delete_provider_secret(old_ref)
            except CredentialStoreError:
                pass

        return item

    except EngineServiceError as exc:
        handle_error(exc)

    except CredentialStoreError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc


@router.delete(
    "/engine/credentials/{credential_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_credential(
    credential_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        item = get_owned_credential(db, credential_id, user.id)
        delete_credential(db, item)

        return Response(status_code=status.HTTP_204_NO_CONTENT)

    except EngineServiceError as exc:
        handle_error(exc)


@router.post("/engine/credentials/{credential_id}/test")
async def test_saved_credential(
    credential_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        item = get_owned_credential(db, credential_id, user.id)
        secret = get_provider_secret(item.credential_ref)

        if not secret:
            raise HTTPException(
                503,
                "The saved credential is unavailable in secure storage.",
            )

        return await test_provider_connection(
            item.provider_id,
            secret,
        )

    except EngineServiceError as exc:
        handle_error(exc)

    except CredentialStoreError as exc:
        raise HTTPException(
            503,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# Engine profiles
# ---------------------------------------------------------

@router.post(
    "/projects/{project_id}/engine/profiles",
    response_model=ProfileRead,
    status_code=status.HTTP_201_CREATED,
)
def add_profile(
    project_id: UUID,
    payload: ProfileCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return create_profile(
            db,
            project_id,
            user.id,
            payload,
        )
    except EngineServiceError as exc:
        handle_error(exc)


@router.get(
    "/projects/{project_id}/engine/profiles",
    response_model=list[ProfileRead],
)
def profiles(
    project_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return list_profiles(
            db,
            project_id,
            user.id,
        )
    except EngineServiceError as exc:
        handle_error(exc)


@router.get(
    "/projects/{project_id}/engine/profiles/{profile_id}",
    response_model=ProfileRead,
)
def profile_detail(
    project_id: UUID,
    profile_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return get_profile(
            db,
            project_id,
            user.id,
            profile_id,
        )
    except EngineServiceError as exc:
        handle_error(exc)


@router.delete(
    "/projects/{project_id}/engine/profiles/{profile_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_profile(
    project_id: UUID,
    profile_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        delete_profile(
            db,
            project_id,
            user.id,
            profile_id,
        )

        return Response(status_code=status.HTTP_204_NO_CONTENT)

    except EngineServiceError as exc:
        handle_error(exc)


# ---------------------------------------------------------
# Project engine configuration
# ---------------------------------------------------------

@router.get(
    "/projects/{project_id}/engine",
    response_model=EngineConfigRead,
)
def project_engine_config(
    project_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return read_config(
            db,
            project_id,
            user.id,
        )
    except EngineServiceError as exc:
        handle_error(exc)


@router.put(
    "/projects/{project_id}/engine",
    response_model=EngineConfigRead,
)
def save_project_engine_config(
    project_id: UUID,
    payload: EngineConfigUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        update_config(
            db,
            project_id,
            user.id,
            payload,
        )

        return read_config(
            db,
            project_id,
            user.id,
        )

    except EngineServiceError as exc:
        handle_error(exc)


# ---------------------------------------------------------
# Connection testing
# ---------------------------------------------------------

@router.post("/projects/{project_id}/engine/test")
async def test_project_profile(
    project_id: UUID,
    payload: ConnectionTestRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        owned_project(db, project_id, user.id)

        if payload.profile_id:
            profile = get_profile(
                db,
                project_id,
                user.id,
                payload.profile_id,
            )

            credential = profile_secret(
                db,
                profile,
                user.id,
            )

            return await test_provider_connection(
                profile.provider_id,
                credential,
                profile.base_url,
            )

        if not payload.provider_id:
            raise HTTPException(
                422,
                "Provide profile_id or provider_id.",
            )

        provider_id = payload.provider_id.strip().lower()
        provider = get_provider(provider_id)

        if not provider:
            raise HTTPException(422, "Unsupported provider.")

        if payload.base_url and not provider["supports_base_url"]:
            raise HTTPException(
                422,
                "This provider does not allow a custom base URL.",
            )

        api_key = payload.api_key

        if payload.credential_id:
            item = get_owned_credential(
                db,
                payload.credential_id,
                user.id,
            )

            if item.provider_id != provider_id:
                raise HTTPException(
                    422,
                    "Credential provider mismatch.",
                )

            api_key = get_provider_secret(item.credential_ref)

            if not api_key:
                raise HTTPException(
                    503,
                    "The saved credential is unavailable in secure storage.",
                )

        return await test_provider_connection(
            provider_id,
            api_key,
            payload.base_url,
        )

    except EngineServiceError as exc:
        handle_error(exc)

    except CredentialStoreError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc
