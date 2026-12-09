"""PostgreSQL checks for the Stage 1B Vash foundation tables.

These tests are provided with the work package but are intentionally not run
as part of this response, at the user's request to defer database checks.
"""

from datetime import datetime, timezone

import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from app.models.vash import ModelConfiguration, WorkRequest
from app.models.vash_foundation import (
    LedgerEvent,
    ModelResourcePool,
    ModelTierAssessment,
    ProducerEventPermission,
    ProducerRegistry,
    ResourcePool,
    ResourceReservation,
)


FOUNDATION_TABLES = {
    "producer_registry",
    "producer_instances",
    "producer_event_permissions",
    "resource_pools",
    "model_resource_pools",
    "resource_reservations",
    "event_stream_counters",
    "ledger_events",
    "model_tier_assessments",
}


def _create_request(pg_session, user_factory, project_factory):
    user = user_factory()
    project = project_factory(user)
    request = WorkRequest(
        profile_scope_id="test-profile-scope",
        project_id=project.id,
        user_id=user.id,
        title="Vash foundation test",
        original_request="Create a test work request.",
        input_mode="outcome",
    )
    pg_session.add(request)
    pg_session.flush()
    return request


def _create_model_configuration(pg_session):
    model = ModelConfiguration(
        profile_scope_id="test-profile-scope",
        execution_kind="hosted",
        provider_key="test-provider",
        model_key="test-model",
        runtime_family="test-runtime",
        configuration_fingerprint="test-fingerprint-1",
        configuration={},
    )
    pg_session.add(model)
    pg_session.flush()
    return model


def test_vash_foundation_tables_and_identity_foreign_keys(pg_engine):
    inspector = inspect(pg_engine)
    actual = set(inspector.get_table_names(schema="vash"))
    assert FOUNDATION_TABLES <= actual

    agent_fks = inspector.get_foreign_keys(
        "agent_definitions", schema="vash"
    )
    assert any(
        fk["referred_schema"] in (None, "public")
        and fk["referred_table"] == "agents"
        and fk["constrained_columns"] == ["source_agent_id"]
        for fk in agent_fks
    )

    model_fks = inspector.get_foreign_keys(
        "model_configurations", schema="vash"
    )
    assert any(
        fk["referred_schema"] in (None, "public")
        and fk["referred_table"] == "engine_profiles"
        and fk["constrained_columns"] == ["source_engine_profile_id"]
        for fk in model_fks
    )


def test_producer_registry_and_event_permissions(pg_session):
    producer = ProducerRegistry(
        profile_scope_id="test-profile-scope",
        producer_key="test-runtime",
        producer_kind="runtime_adapter",
        authenticated_subject="test-subject-1",
        authentication_method="test-auth",
    )
    pg_session.add(producer)
    pg_session.flush()

    permission = ProducerEventPermission(
        producer_id=producer.producer_id,
        event_type_prefix="runtime.",
        trust_class="runtime_observed",
        assurance_grade="observed",
        requires_fencing=False,
    )
    pg_session.add(permission)
    pg_session.flush()

    assert permission.producer_event_permission_id is not None


def test_producer_permission_rejects_unknown_trust_class(pg_session):
    producer = ProducerRegistry(
        profile_scope_id="test-profile-scope",
        producer_key="bad-trust-runtime",
        producer_kind="runtime_adapter",
        authenticated_subject="test-subject-2",
        authentication_method="test-auth",
    )
    pg_session.add(producer)
    pg_session.flush()

    pg_session.add(
        ProducerEventPermission(
            producer_id=producer.producer_id,
            event_type_prefix="runtime.",
            trust_class="self-asserted-trusted",
            assurance_grade="observed",
        )
    )
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_ledger_event_stream_sequence_is_unique(pg_session):
    producer = ProducerRegistry(
        profile_scope_id="test-profile-scope",
        producer_key="event-test-producer",
        producer_kind="system",
        authenticated_subject="event-test-subject",
        authentication_method="test-auth",
    )
    pg_session.add(producer)
    pg_session.flush()

    common = dict(
        stream_id="test-stream",
        stream_seq=1,
        producer_instance_key="test-instance",
        producer_id=producer.producer_id,
        event_type="test.created",
        schema_version=1,
        source="test",
        trust_class="system_observed",
        assurance_grade="observed",
        event_hash=bytes(32),
        occurred_at=datetime.now(timezone.utc),
        payload={},
    )
    pg_session.add(LedgerEvent(**common))
    pg_session.flush()
    pg_session.add(LedgerEvent(**common))
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_resource_pool_model_link_and_reservation(pg_session, user_factory, project_factory):
    request = _create_request(pg_session, user_factory, project_factory)
    model = _create_model_configuration(pg_session)
    pool = ResourcePool(
        profile_scope_id="test-profile-scope",
        pool_key="test-provider-account-window",
        pool_kind="hosted_quota",
        provider_account_key="test-account",
        window_kind="daily",
        capacity_unit="provider_units",
        capacity_limit=1000,
        metadata_json={},
    )
    pg_session.add(pool)
    pg_session.flush()

    mapping = ModelResourcePool(
        model_configuration_id=model.model_configuration_id,
        resource_pool_id=pool.resource_pool_id,
        resource_role="consumes",
        valid_from=datetime.now(timezone.utc),
    )
    reservation = ResourceReservation(
        resource_pool_id=pool.resource_pool_id,
        request_id=request.request_id,
        reserved_amount=50,
        capacity_unit="provider_units",
        metadata_json={},
    )
    pg_session.add_all([mapping, reservation])
    pg_session.flush()

    assert reservation.reservation_id is not None


def test_model_tier_assessment_is_versioned_and_axis_specific(pg_session):
    model = _create_model_configuration(pg_session)
    assessment = ModelTierAssessment(
        profile_scope_id="test-profile-scope",
        model_configuration_id=model.model_configuration_id,
        capability_axis="software_engineering",
        tier_level=2,
        evidence_basis="human_assessed",
        confidence=0.8,
        assessment_version="assessment-v1",
        notes={"review": "fixture"},
    )
    pg_session.add(assessment)
    pg_session.flush()
    assert assessment.tier_assessment_id is not None
