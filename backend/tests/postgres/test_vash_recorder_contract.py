"""PostgreSQL checks for the producer-instance and original-source contract.

These tests exercise the isolated PostgreSQL test database created by the
existing WP8 runner.  They verify schema-level ownership, enabled state,
original-source null/pair semantics and the preserved idempotency scope.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import Text, inspect, text
from sqlalchemy.exc import IntegrityError

from app.models.vash_foundation import ProducerInstance, ProducerRegistry
from app.repositories.vash import VashRepository


def _suffix() -> str:
    return uuid4().hex[:10]


def _create_producer(pg_session, suffix: str | None = None) -> ProducerRegistry:
    token = suffix or _suffix()
    producer = ProducerRegistry(
        profile_scope_id=f"test-profile-scope-{token}",
        producer_key=f"test-producer-{token}",
        producer_kind="runtime_adapter",
        authenticated_subject=f"test-subject-{token}",
        authentication_method="test-auth",
    )
    pg_session.add(producer)
    pg_session.commit()
    pg_session.refresh(producer)
    return producer


def _create_instance(
    pg_session,
    producer: ProducerRegistry,
    key: str | None = None,
    *,
    enabled: bool | None = None,
) -> ProducerInstance:
    values = {
        "producer_id": producer.producer_id,
        "producer_instance_key": key or f"instance-{_suffix()}",
    }
    if enabled is not None:
        values["enabled"] = enabled
    instance = ProducerInstance(**values)
    pg_session.add(instance)
    pg_session.commit()
    pg_session.refresh(instance)
    return instance


INSERT_EVENT_SQL = text(
    """
    INSERT INTO vash.ledger_events (
        stream_id,
        stream_seq,
        producer_instance_key,
        producer_id,
        event_type,
        schema_version,
        source,
        original_source_kind,
        original_source_identifier,
        trust_class,
        assurance_grade,
        requires_fencing,
        event_hash,
        occurred_at,
        payload
    ) VALUES (
        :stream_id,
        :stream_seq,
        :producer_instance_key,
        :producer_id,
        :event_type,
        :schema_version,
        :source,
        :original_source_kind,
        :original_source_identifier,
        :trust_class,
        :assurance_grade,
        false,
        :event_hash,
        :occurred_at,
        CAST(:payload AS jsonb)
    )
    """
)


def _event_values(producer: ProducerRegistry, **overrides) -> dict:
    suffix = _suffix()
    values = {
        "stream_id": f"project:{uuid4()}",
        "stream_seq": 1,
        "producer_instance_key": f"instance-{suffix}",
        "producer_id": producer.producer_id,
        "event_type": "agent.report.completed",
        "schema_version": 1,
        "source": producer.producer_kind,
        "original_source_kind": None,
        "original_source_identifier": None,
        "trust_class": "agent_reported",
        "assurance_grade": "claimed",
        "event_hash": bytes(32),
        "occurred_at": datetime.now(timezone.utc),
        "payload": json.dumps({}),
    }
    values.update(overrides)
    return values


def test_producer_instance_table_owns_its_producer(pg_engine):
    inspector = inspect(pg_engine)
    assert "producer_instances" in inspector.get_table_names(schema="vash")

    foreign_keys = inspector.get_foreign_keys(
        "producer_instances", schema="vash"
    )
    assert any(
        fk["referred_schema"] in (None, "vash")
        and fk["referred_table"] == "producer_registry"
        and fk["constrained_columns"] == ["producer_id"]
        for fk in foreign_keys
    )


def test_instance_lookup_is_scoped_to_its_producer(pg_session):
    producer_a = _create_producer(pg_session)
    producer_b = _create_producer(pg_session)
    instance_a = _create_instance(
        pg_session, producer_a, key="shared-installation-key"
    )

    repository = VashRepository(pg_session)

    resolved = repository.get_producer_instance(
        producer_a.producer_id, "shared-installation-key"
    )
    assert resolved is not None
    assert resolved.producer_instance_id == instance_a.producer_instance_id

    # The same key must not resolve under a different producer.
    assert (
        repository.get_producer_instance(
            producer_b.producer_id, "shared-installation-key"
        )
        is None
    )

    # Different installations of the same producer can have distinct keys.
    second_instance = _create_instance(
        pg_session, producer_a, key="second-installation-key"
    )
    assert (
        repository.get_producer_instance(
            producer_a.producer_id, second_instance.producer_instance_key
        ).producer_instance_id
        == second_instance.producer_instance_id
    )


def test_same_instance_key_is_allowed_for_different_producers(pg_session):
    producer_a = _create_producer(pg_session)
    producer_b = _create_producer(pg_session)

    _create_instance(pg_session, producer_a, key="installation-key")
    duplicated = _create_instance(
        pg_session, producer_b, key="installation-key"
    )

    assert duplicated.producer_id == producer_b.producer_id


def test_duplicate_instance_key_for_same_producer_is_rejected(pg_session):
    producer = _create_producer(pg_session)
    _create_instance(pg_session, producer, key="installation-key")

    pg_session.add(
        ProducerInstance(
            producer_id=producer.producer_id,
            producer_instance_key="installation-key",
        )
    )
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_instance_requires_a_registered_producer(pg_session):
    pg_session.add(
        ProducerInstance(
            producer_id=uuid4(),
            producer_instance_key=f"orphan-{_suffix()}",
        )
    )
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_instance_enabled_default_and_disabled_state(pg_session):
    producer = _create_producer(pg_session)
    default_instance = _create_instance(pg_session, producer)

    assert default_instance.enabled is True

    disabled = _create_instance(
        pg_session, producer, key=f"disabled-{_suffix()}", enabled=False
    )
    pg_session.refresh(disabled)
    assert disabled.enabled is False


def test_blank_instance_key_is_rejected(pg_session):
    producer = _create_producer(pg_session)

    pg_session.add(
        ProducerInstance(
            producer_id=producer.producer_id,
            producer_instance_key="   ",
        )
    )
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_original_source_columns_are_nullable_text(pg_engine):
    inspector = inspect(pg_engine)
    columns = {
        column["name"]: column
        for column in inspector.get_columns("ledger_events", schema="vash")
    }

    assert columns["original_source_kind"]["nullable"] is True
    assert columns["original_source_identifier"]["nullable"] is True
    assert isinstance(columns["original_source_kind"]["type"], Text)
    assert isinstance(columns["original_source_identifier"]["type"], Text)


def test_original_source_null_pair_is_accepted(pg_session):
    producer = _create_producer(pg_session)
    values = _event_values(producer)

    pg_session.execute(INSERT_EVENT_SQL, values)
    pg_session.commit()

    row = pg_session.execute(
        text(
            "SELECT source, original_source_kind, original_source_identifier "
            "FROM vash.ledger_events WHERE stream_id = :stream_id"
        ),
        {"stream_id": values["stream_id"]},
    ).one()

    assert row.source == "runtime_adapter"
    assert row.original_source_kind is None
    assert row.original_source_identifier is None


def test_original_source_complete_pair_is_persisted(pg_session):
    producer = _create_producer(pg_session)
    values = _event_values(
        producer,
        original_source_kind="agent",
        original_source_identifier="architect",
    )

    pg_session.execute(INSERT_EVENT_SQL, values)
    pg_session.commit()

    row = pg_session.execute(
        text(
            "SELECT source, original_source_kind, original_source_identifier "
            "FROM vash.ledger_events WHERE stream_id = :stream_id"
        ),
        {"stream_id": values["stream_id"]},
    ).one()

    assert row.source == "runtime_adapter"
    assert row.original_source_kind == "agent"
    assert row.original_source_identifier == "architect"


@pytest.mark.parametrize(
    "overrides",
    [
        {"original_source_kind": "agent"},
        {"original_source_identifier": "architect"},
        {
            "original_source_kind": "not-a-source-kind",
            "original_source_identifier": "architect",
        },
        {
            "original_source_kind": "agent",
            "original_source_identifier": "",
        },
        {
            "original_source_kind": "agent",
            "original_source_identifier": "x" * 256,
        },
    ],
    ids=[
        "kind-without-identifier",
        "identifier-without-kind",
        "unknown-kind",
        "blank-identifier",
        "overlong-identifier",
    ],
)
def test_invalid_original_source_values_are_rejected(pg_session, overrides):
    producer = _create_producer(pg_session)

    with pytest.raises(IntegrityError):
        pg_session.execute(
            INSERT_EVENT_SQL, _event_values(producer, **overrides)
        )
        pg_session.commit()
    pg_session.rollback()


def test_idempotency_scope_is_preserved(pg_engine):
    with pg_engine.connect() as connection:
        index_definition = connection.execute(
            text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE schemaname = 'vash' "
                "AND indexname = 'uq_vash_ledger_events_idempotency'"
            )
        ).scalar_one()

    assert "UNIQUE" in index_definition
    assert "stream_id" in index_definition
    assert "producer_id" in index_definition
    assert "producer_instance_key" in index_definition
    assert "idempotency_key" in index_definition
    assert "WHERE (idempotency_key IS NOT NULL)" in index_definition
