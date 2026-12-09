"""PostgreSQL checks for S2.4 append-only events, notifications and replay.

These tests run against the isolated ``ai_engineering_workspace_api_test``
database.  They verify database-level append-only enforcement, commit-time
notification delivery and authoritative recovery from the persisted event
stream when notifications are not consumed at all.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import psycopg
import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.exc import DBAPIError

from app.database.session import engine
from app.models.vash_foundation import (
    LedgerEvent,
    ProducerEventPermission,
    ProducerInstance,
    ProducerRegistry,
)
from app.repositories.vash import VashRepository
from app.schemas.vash_events import EventSubmission
from app.services.vash_event_stream import (
    LEDGER_EVENT_NOTIFICATION_CHANNEL,
    LedgerEventNotification,
    LedgerEventStream,
)
from app.services.vash_recorder import (
    ProducerContext,
    RecorderValidationService,
)


def _suffix() -> str:
    return uuid4().hex[:10]


def _create_producer(session) -> ProducerRegistry:
    token = _suffix()
    producer = ProducerRegistry(
        profile_scope_id=f"event-stream-profile-{token}",
        producer_key=f"event-stream-producer-{token}",
        producer_kind="runtime_adapter",
        authenticated_subject=f"event-stream-subject-{token}",
        authentication_method="test-auth",
    )
    session.add(producer)
    session.commit()
    session.refresh(producer)
    return producer


def _create_instance(
    session, producer: ProducerRegistry
) -> ProducerInstance:
    instance = ProducerInstance(
        producer_id=producer.producer_id,
        producer_instance_key=f"event-stream-instance-{_suffix()}",
        enabled=True,
    )
    session.add(instance)
    session.commit()
    session.refresh(instance)
    return instance


def _create_permission(
    session, producer: ProducerRegistry
) -> ProducerEventPermission:
    permission = ProducerEventPermission(
        producer_id=producer.producer_id,
        event_type_prefix="agent.report.",
        trust_class="agent_reported",
        assurance_grade="claimed",
        requires_fencing=False,
        enabled=True,
    )
    session.add(permission)
    session.commit()
    session.refresh(permission)
    return permission


def _setup_scope(session):
    producer = _create_producer(session)
    instance = _create_instance(session, producer)
    _create_permission(session, producer)
    return producer, instance


def _submission(project_id: UUID, **overrides) -> EventSubmission:
    values = {
        "event_type": "agent.report.completed",
        "schema_version": 1,
        "occurred_at": datetime.now(timezone.utc),
        "project_id": project_id,
        "payload": {"summary": "report complete"},
    }
    values.update(overrides)
    return EventSubmission(**values)


def _append(session, project_id, producer, instance, **overrides):
    service = RecorderValidationService(VashRepository(session))
    validated = service.validate(
        _submission(project_id, **overrides),
        ProducerContext(
            producer_id=producer.producer_id,
            producer_instance_key=instance.producer_instance_key,
            authenticated_subject=producer.authenticated_subject,
        ),
    )
    return service.append_event(validated)


def _listen() -> psycopg.Connection:
    url = engine.url
    connection = psycopg.connect(
        host=url.host,
        port=url.port,
        dbname=url.database,
        user=url.username,
        password=url.password,
        autocommit=True,
    )
    connection.execute(f'LISTEN "{LEDGER_EVENT_NOTIFICATION_CHANNEL}"')
    return connection


def _decode(notifications) -> list[LedgerEventNotification]:
    return [
        LedgerEventNotification.from_payload(notification.payload)
        for notification in notifications
    ]


def test_persisted_events_reject_update_and_delete(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    record = _append(pg_session, project.id, producer, instance)
    event_id = record.event_id
    stream_id = record.stream_id

    with pytest.raises(DBAPIError, match="append-only"):
        pg_session.execute(
            update(LedgerEvent)
            .where(LedgerEvent.event_id == event_id)
            .values(payload={"tampered": True})
        )
    pg_session.rollback()

    with pytest.raises(DBAPIError, match="append-only"):
        pg_session.execute(
            delete(LedgerEvent).where(LedgerEvent.event_id == event_id)
        )
    pg_session.rollback()

    events = VashRepository(pg_session).list_events_after(stream_id, 0)
    assert len(events) == 1
    assert events[0].event_id == event_id
    assert events[0].payload == {"summary": "report complete"}


def test_notification_is_only_observable_after_commit(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    listener = _listen()
    try:
        event_id = pg_session.execute(
            text(
                """
                INSERT INTO vash.ledger_events (
                    stream_id,
                    stream_seq,
                    producer_instance_key,
                    producer_id,
                    event_type,
                    schema_version,
                    source,
                    trust_class,
                    assurance_grade,
                    requires_fencing,
                    event_hash,
                    occurred_at,
                    payload
                ) VALUES (
                    :stream_id,
                    1,
                    :producer_instance_key,
                    :producer_id,
                    'agent.report.completed',
                    1,
                    'runtime_adapter',
                    'agent_reported',
                    'claimed',
                    FALSE,
                    :event_hash,
                    now(),
                    '{}'::jsonb
                )
                RETURNING event_id
                """
            ),
            {
                "stream_id": f"project:{project.id}",
                "producer_instance_key": instance.producer_instance_key,
                "producer_id": producer.producer_id,
                "event_hash": bytes(32),
            },
        ).scalar_one()

        # The insert is still uncommitted, so no committed-event notification
        # may be observable yet.
        assert list(listener.notifies(timeout=0.5)) == []

        pg_session.commit()
        notifications = _decode(
            listener.notifies(timeout=10, stop_after=1)
        )

        assert len(notifications) == 1
        assert notifications[0] == LedgerEventNotification(
            event_id=event_id,
            stream_id=f"project:{project.id}",
            stream_seq=1,
        )
    finally:
        listener.close()


def test_rolled_back_append_does_not_notify(
    pg_session, user_factory, project_factory, monkeypatch
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)
    stream_id = f"project:{project.id}"

    def append(index: int):
        validated = service.validate(
            _submission(project.id, payload={"index": index}),
            ProducerContext(
                producer_id=producer.producer_id,
                producer_instance_key=instance.producer_instance_key,
                authenticated_subject=producer.authenticated_subject,
            ),
        )
        return service.append_event(validated)

    listener = _listen()
    try:
        first = append(1)

        original_advance = repository.advance_stream_counter

        def fail_after_insert(counter, committed_sequence, event_hash):
            raise RuntimeError("simulated failure after event insertion")

        monkeypatch.setattr(
            repository, "advance_stream_counter", fail_after_insert
        )
        with pytest.raises(RuntimeError, match="simulated failure"):
            append(2)
        monkeypatch.setattr(
            repository, "advance_stream_counter", original_advance
        )

        second = append(2)

        notifications = _decode(listener.notifies(timeout=2))
        assert [
            (item.stream_id, item.stream_seq) for item in notifications
        ] == [
            (stream_id, first.stream_seq),
            (stream_id, second.stream_seq),
        ]
        assert first.stream_seq == 1
        assert second.stream_seq == 2
    finally:
        listener.close()

    events = VashRepository(pg_session).list_events_after(stream_id, 0)
    assert [event.stream_seq for event in events] == [1, 2]
    assert (
        VashRepository(pg_session)
        .get_stream_counter(stream_id)
        .last_committed_sequence
        == 2
    )


def test_consumer_recovers_events_after_known_position(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    stream_id = f"project:{project.id}"

    appended = [
        _append(pg_session, project.id, producer, instance, payload={"index": i})
        for i in range(1, 5)
    ]

    stream = LedgerEventStream(VashRepository(pg_session))
    assert stream.current_position(stream_id) == 4

    first_page = stream.read_after(stream_id, after_sequence=1, limit=2)
    assert [event.stream_seq for event in first_page] == [2, 3]
    assert [event.event_id for event in first_page] == [
        appended[1].event_id,
        appended[2].event_id,
    ]

    remainder = stream.read_after(stream_id, after_sequence=3)
    assert [event.stream_seq for event in remainder] == [4]

    assert stream.read_after(stream_id, after_sequence=4) == []
    assert stream.current_position("project:unknown") == 0
    assert stream.read_after("project:unknown", after_sequence=0) == []


def test_recovery_works_when_notifications_are_entirely_missed(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    stream_id = f"project:{project.id}"
    stream = LedgerEventStream(VashRepository(pg_session))

    # The consumer processed the first event, then went offline.  No
    # notification listener was ever attached; the later events are still
    # recoverable from the authoritative stream.
    _append(pg_session, project.id, producer, instance, payload={"index": 1})
    last_processed = 1
    _append(pg_session, project.id, producer, instance, payload={"index": 2})
    _append(pg_session, project.id, producer, instance, payload={"index": 3})

    recovered = stream.read_after(stream_id, after_sequence=last_processed)

    assert [event.stream_seq for event in recovered] == [2, 3]
    assert [event.payload["index"] for event in recovered] == [2, 3]
