"""PostgreSQL checks for transactional Recorder persistence.

These tests exercise real row locking, database idempotency uniqueness and
transaction rollback against the isolated PostgreSQL test database.  They do
not use SQLite replacements for any concurrency or transaction guarantee.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.models.vash_foundation import (
    EventStreamCounter,
    LedgerEvent,
    ProducerEventPermission,
    ProducerInstance,
    ProducerRegistry,
)
from app.repositories.vash import VashRepository
from app.schemas.vash_events import EventOriginalSource, EventSubmission
from app.services.vash_event_hashing import (
    CanonicalLedgerEvent,
    compute_event_hash,
)
from app.services.vash_recorder import (
    ProducerContext,
    RecorderIdempotencyConflictError,
    RecorderValidationError,
    RecorderValidationService,
)


def _suffix() -> str:
    return uuid4().hex[:10]


def _session_factory(pg_engine):
    return sessionmaker(
        bind=pg_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def _create_producer(
    session, *, producer_kind: str = "runtime_adapter"
) -> ProducerRegistry:
    token = _suffix()
    producer = ProducerRegistry(
        profile_scope_id=f"recorder-profile-{token}",
        producer_key=f"recorder-producer-{token}",
        producer_kind=producer_kind,
        authenticated_subject=f"recorder-subject-{token}",
        authentication_method="test-auth",
    )
    session.add(producer)
    session.commit()
    session.refresh(producer)
    return producer


def _create_instance(
    session,
    producer: ProducerRegistry,
    *,
    key: str | None = None,
    enabled: bool = True,
) -> ProducerInstance:
    instance = ProducerInstance(
        producer_id=producer.producer_id,
        producer_instance_key=key or f"recorder-instance-{_suffix()}",
        enabled=enabled,
    )
    session.add(instance)
    session.commit()
    session.refresh(instance)
    return instance


def _create_permission(
    session,
    producer: ProducerRegistry,
    *,
    event_type_prefix: str = "agent.report.",
    requires_fencing: bool = False,
) -> ProducerEventPermission:
    permission = ProducerEventPermission(
        producer_id=producer.producer_id,
        event_type_prefix=event_type_prefix,
        trust_class="agent_reported",
        assurance_grade="claimed",
        requires_fencing=requires_fencing,
        enabled=True,
    )
    session.add(permission)
    session.commit()
    session.refresh(permission)
    return permission


def _context(
    producer: ProducerRegistry, instance: ProducerInstance
) -> ProducerContext:
    return ProducerContext(
        producer_id=producer.producer_id,
        producer_instance_key=instance.producer_instance_key,
        authenticated_subject=producer.authenticated_subject,
    )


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


def _setup_scope(session):
    producer = _create_producer(session)
    instance = _create_instance(session, producer)
    _create_permission(session, producer)
    return producer, instance


def _validate(service, project_id, producer, instance, submission):
    return service.validate(submission, _context(producer, instance))


def _stream_events(session, stream_id: str) -> list[LedgerEvent]:
    return (
        session.query(LedgerEvent)
        .filter(LedgerEvent.stream_id == stream_id)
        .order_by(LedgerEvent.stream_seq)
        .all()
    )


def _run_in_threads(count: int, worker):
    barrier = threading.Barrier(count)

    def run(index: int):
        return worker(index, barrier)

    with ThreadPoolExecutor(max_workers=count) as executor:
        futures = [executor.submit(run, index) for index in range(count)]
        return [future.result(timeout=60) for future in futures]


def test_successful_append_persists_event_and_counter(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)

    submission = _submission(
        project.id,
        original_source=EventOriginalSource(
            kind="agent", identifier="architect"
        ),
    )
    validated = _validate(service, project.id, producer, instance, submission)
    record = service.append_event(validated)

    assert record.event_id is not None
    assert record.stream_id == f"project:{project.id}"
    assert record.stream_seq == 1
    assert record.previous_event_hash is None
    assert len(record.event_hash) == 32
    assert record.source == "runtime_adapter"
    assert record.original_source_kind == "agent"
    assert record.original_source_identifier == "architect"
    assert record.requires_fencing is False
    assert record.fencing_token is None
    assert record.received_at is not None

    expected_hash = compute_event_hash(
        CanonicalLedgerEvent(
            stream_id=validated.stream_id,
            stream_seq=1,
            producer_id=validated.producer_id,
            producer_instance_key=validated.producer_instance_key,
            event_type=submission.event_type,
            schema_version=submission.schema_version,
            source=validated.source,
            original_source_kind="agent",
            original_source_identifier="architect",
            trust_class=validated.trust_class,
            assurance_grade=validated.assurance_grade,
            requires_fencing=False,
            occurred_at=submission.occurred_at,
            profile_scope_id=validated.profile_scope_id,
            project_id=submission.project_id,
            payload=submission.payload,
        ),
        None,
    )
    assert record.event_hash == expected_hash

    counter = repository.get_stream_counter(validated.stream_id)
    assert counter is not None
    assert counter.last_committed_sequence == 1
    assert counter.last_event_hash == expected_hash


def test_sequential_appends_continue_sequence_and_hash_chain(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)

    records = []
    for index in range(3):
        validated = _validate(
            service,
            project.id,
            producer,
            instance,
            _submission(project.id, payload={"index": index}),
        )
        records.append(service.append_event(validated))

    assert [record.stream_seq for record in records] == [1, 2, 3]
    assert records[0].previous_event_hash is None
    for previous, current in zip(records, records[1:]):
        assert current.previous_event_hash == previous.event_hash

    counter = repository.get_stream_counter(records[0].stream_id)
    assert counter.last_committed_sequence == 3
    assert counter.last_event_hash == records[-1].event_hash


def test_independent_streams_have_independent_sequences(
    pg_session, user_factory, project_factory
):
    project_a = project_factory(user_factory())
    project_b = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    service = RecorderValidationService(VashRepository(pg_session))

    first_a = service.append_event(
        _validate(
            service,
            project_a.id,
            producer,
            instance,
            _submission(project_a.id, payload={"stream": "a"}),
        )
    )
    second_a = service.append_event(
        _validate(
            service,
            project_a.id,
            producer,
            instance,
            _submission(project_a.id, payload={"stream": "a", "n": 2}),
        )
    )
    first_b = service.append_event(
        _validate(
            service,
            project_b.id,
            producer,
            instance,
            _submission(project_b.id, payload={"stream": "b"}),
        )
    )

    assert (first_a.stream_seq, second_a.stream_seq) == (1, 2)
    assert first_b.stream_seq == 1
    assert first_b.previous_event_hash is None
    assert second_a.previous_event_hash == first_a.event_hash


def test_concurrent_appends_to_same_stream_are_contiguous(
    pg_engine, pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    factory = _session_factory(pg_engine)
    stream_id = f"project:{project.id}"
    count = 5

    def worker(index: int, barrier: threading.Barrier) -> int:
        session = factory()
        try:
            service = RecorderValidationService(VashRepository(session))
            validated = _validate(
                service,
                project.id,
                producer,
                instance,
                _submission(
                    project.id,
                    payload={"worker": index},
                ),
            )
            barrier.wait(timeout=15)
            return service.append_event(validated).stream_seq
        finally:
            session.close()

    sequences = sorted(_run_in_threads(count, worker))
    assert sequences == list(range(1, count + 1))

    check = factory()
    try:
        events = _stream_events(check, stream_id)
        assert len(events) == count
        assert [event.stream_seq for event in events] == list(
            range(1, count + 1)
        )
        assert events[0].previous_event_hash is None
        for previous, current in zip(events, events[1:]):
            assert current.previous_event_hash == previous.event_hash

        counter = VashRepository(check).get_stream_counter(stream_id)
        assert counter.last_committed_sequence == count
        assert counter.last_event_hash == events[-1].event_hash
    finally:
        check.close()


def test_initial_counter_creation_is_safe_under_concurrency(
    pg_engine, pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    factory = _session_factory(pg_engine)
    stream_id = f"project:{project.id}"
    count = 4

    def worker(index: int, barrier: threading.Barrier) -> int:
        session = factory()
        try:
            service = RecorderValidationService(VashRepository(session))
            validated = _validate(
                service,
                project.id,
                producer,
                instance,
                _submission(project.id, payload={"first": index}),
            )
            barrier.wait(timeout=15)
            return service.append_event(validated).stream_seq
        finally:
            session.close()

    assert sorted(_run_in_threads(count, worker)) == list(
        range(1, count + 1)
    )

    check = factory()
    try:
        counters = (
            check.query(EventStreamCounter)
            .filter_by(stream_id=stream_id)
            .all()
        )
        assert len(counters) == 1
        assert counters[0].last_committed_sequence == count
    finally:
        check.close()


def test_concurrent_appends_to_different_streams_do_not_interfere(
    pg_engine, pg_session, user_factory, project_factory
):
    projects = [
        project_factory(user_factory()) for _ in range(4)
    ]
    producer, instance = _setup_scope(pg_session)
    factory = _session_factory(pg_engine)

    def worker(index: int, barrier: threading.Barrier):
        project = projects[index]
        session = factory()
        try:
            service = RecorderValidationService(VashRepository(session))
            validated = _validate(
                service,
                project.id,
                producer,
                instance,
                _submission(project.id, payload={"project": index}),
            )
            barrier.wait(timeout=15)
            record = service.append_event(validated)
            return (
                record.stream_id,
                record.stream_seq,
                record.previous_event_hash,
            )
        finally:
            session.close()

    results = _run_in_threads(len(projects), worker)

    assert len(results) == len(projects)
    assert {stream_id for stream_id, _, _ in results} == {
        f"project:{project.id}" for project in projects
    }
    assert all(sequence == 1 for _, sequence, _ in results)
    assert all(previous is None for _, _, previous in results)


def test_retry_with_same_identity_and_content_returns_existing_event(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)
    stream_id = f"project:{project.id}"
    submission = _submission(
        project.id,
        idempotency_key="same-key",
        occurred_at=datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=timezone.utc),
        payload={
            "summary": "report complete",
            "count": 3,
            "ratio": 1.5,
            "big": 1e20,
            "nested": {"z": 1, "a": [True, None, "x"]},
        },
    )

    first = service.append_event(
        _validate(service, project.id, producer, instance, submission)
    )
    retry = service.append_event(
        _validate(service, project.id, producer, instance, submission)
    )

    # Canonical key ordering is not part of submitted content equivalence.
    reordered = _submission(
        project.id,
        idempotency_key="same-key",
        occurred_at=datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=timezone.utc),
        payload={
            "nested": {"a": [True, None, "x"], "z": 1},
            "big": 1e20,
            "ratio": 1.5,
            "count": 3,
            "summary": "report complete",
        },
    )
    reordered_retry = service.append_event(
        _validate(service, project.id, producer, instance, reordered)
    )

    assert retry.event_id == first.event_id
    assert reordered_retry.event_id == first.event_id
    assert retry.stream_seq == first.stream_seq == 1
    assert len(_stream_events(pg_session, stream_id)) == 1
    counter = repository.get_stream_counter(stream_id)
    assert counter.last_committed_sequence == 1
    assert counter.last_event_hash == first.event_hash


def test_same_identity_with_different_content_conflicts(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    service = RecorderValidationService(VashRepository(pg_session))
    stream_id = f"project:{project.id}"

    first = service.append_event(
        _validate(
            service,
            project.id,
            producer,
            instance,
            _submission(
                project.id,
                idempotency_key="conflict-key",
                payload={"summary": "first"},
            ),
        )
    )

    with pytest.raises(RecorderIdempotencyConflictError) as exc_info:
        service.append_event(
            _validate(
                service,
                project.id,
                producer,
                instance,
                _submission(
                    project.id,
                    idempotency_key="conflict-key",
                    payload={"summary": "second"},
                ),
            )
        )

    assert exc_info.value.code == "idempotency_conflict"
    assert exc_info.value.existing_event_id == first.event_id
    assert len(_stream_events(pg_session, stream_id)) == 1
    assert (
        VashRepository(pg_session)
        .get_stream_counter(stream_id)
        .last_committed_sequence
        == 1
    )


def test_original_source_difference_conflicts_for_same_identity(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    service = RecorderValidationService(VashRepository(pg_session))
    stream_id = f"project:{project.id}"

    service.append_event(
        _validate(
            service,
            project.id,
            producer,
            instance,
            _submission(
                project.id,
                idempotency_key="source-key",
                original_source=EventOriginalSource(
                    kind="agent", identifier="architect"
                ),
            ),
        )
    )

    with pytest.raises(RecorderIdempotencyConflictError):
        service.append_event(
            _validate(
                service,
                project.id,
                producer,
                instance,
                _submission(
                    project.id,
                    idempotency_key="source-key",
                    original_source=EventOriginalSource(
                        kind="agent", identifier="reviewer"
                    ),
                ),
            )
        )

    assert len(_stream_events(pg_session, stream_id)) == 1


def test_concurrent_duplicate_submissions_create_one_event(
    pg_engine, pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    factory = _session_factory(pg_engine)
    stream_id = f"project:{project.id}"
    submission = _submission(
        project.id,
        idempotency_key="concurrent-key",
        occurred_at=datetime(2026, 2, 3, 4, 5, 6, 789000, tzinfo=timezone.utc),
    )
    count = 5

    def worker(index: int, barrier: threading.Barrier):
        session = factory()
        try:
            service = RecorderValidationService(VashRepository(session))
            validated = _validate(
                service, project.id, producer, instance, submission
            )
            barrier.wait(timeout=15)
            record = service.append_event(validated)
            return (str(record.event_id), record.stream_seq)
        finally:
            session.close()

    results = _run_in_threads(count, worker)

    assert {event_id for event_id, _ in results} == {results[0][0]}
    assert all(sequence == 1 for _, sequence in results)

    check = factory()
    try:
        events = _stream_events(check, stream_id)
        assert len(events) == 1
        assert events[0].stream_seq == 1
        counter = VashRepository(check).get_stream_counter(stream_id)
        assert counter.last_committed_sequence == 1
    finally:
        check.close()


def test_database_uniqueness_recovers_a_missed_duplicate(
    pg_session, user_factory, project_factory, monkeypatch
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)
    stream_id = f"project:{project.id}"
    submission = _submission(
        project.id,
        idempotency_key="database-authority-key",
        occurred_at=datetime(2026, 3, 4, 5, 6, 7, 890000, tzinfo=timezone.utc),
    )

    first = service.append_event(
        _validate(service, project.id, producer, instance, submission)
    )

    original_lookup = repository.find_event_by_idempotency
    calls = {"count": 0}

    def miss_first_lookup(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return original_lookup(*args, **kwargs)

    monkeypatch.setattr(
        repository, "find_event_by_idempotency", miss_first_lookup
    )

    retry = service.append_event(
        _validate(service, project.id, producer, instance, submission)
    )

    assert calls["count"] >= 2
    assert retry.event_id == first.event_id
    assert retry.stream_seq == first.stream_seq == 1
    assert len(_stream_events(pg_session, stream_id)) == 1
    assert (
        repository.get_stream_counter(stream_id).last_committed_sequence == 1
    )


def test_unrelated_integrity_violation_is_not_recovered_as_duplicate(
    pg_session, user_factory, project_factory, monkeypatch
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)
    stream_id = f"project:{project.id}"
    submission = _submission(
        project.id,
        idempotency_key="unrelated-integrity-key",
        occurred_at=datetime(2026, 4, 5, 6, 7, 8, 901000, tzinfo=timezone.utc),
    )

    first = service.append_event(
        _validate(service, project.id, producer, instance, submission)
    )
    first_hash = first.event_hash

    original_lookup = repository.find_event_by_idempotency
    calls = {"count": 0}

    def miss_first_lookup(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            return None
        return original_lookup(*args, **kwargs)

    monkeypatch.setattr(
        repository, "find_event_by_idempotency", miss_first_lookup
    )

    def add_conflicting_event(record):
        # Force the stream-sequence unique constraint.  This is a genuine
        # integrity failure, not an idempotency duplicate.
        pg_session.add(
            LedgerEvent(
                stream_id=stream_id,
                stream_seq=first.stream_seq,
                producer_instance_key=first.producer_instance_key,
                producer_id=first.producer_id,
                event_type=first.event_type,
                schema_version=first.schema_version,
                source=first.source,
                trust_class=first.trust_class,
                assurance_grade=first.assurance_grade,
                requires_fencing=first.requires_fencing,
                event_hash=first_hash,
                occurred_at=first.occurred_at,
                payload=first.payload,
            )
        )
        pg_session.flush()

    monkeypatch.setattr(repository, "add_event", add_conflicting_event)

    with pytest.raises(IntegrityError) as exc_info:
        service.append_event(
            _validate(service, project.id, producer, instance, submission)
        )

    # The unrelated violation must be re-raised, not recovered.  The recovery
    # lookup is deliberately made available (it would return the matching
    # existing event), but it must never be reached.
    assert "uq_vash_ledger_events_stream_seq" in str(exc_info.value)
    assert calls["count"] == 1
    assert len(_stream_events(pg_session, stream_id)) == 1
    counter = repository.get_stream_counter(stream_id)
    assert counter.last_committed_sequence == 1
    assert counter.last_event_hash == first_hash


def test_failed_persistence_rolls_back_and_chain_continues(
    pg_session, user_factory, project_factory, monkeypatch
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)
    stream_id = f"project:{project.id}"

    first = service.append_event(
        _validate(
            service,
            project.id,
            producer,
            instance,
            _submission(project.id, payload={"index": 1}),
        )
    )

    original_advance = repository.advance_stream_counter

    def fail_after_event_insert(counter, committed_sequence, event_hash):
        raise RuntimeError("simulated failure after event insertion")

    monkeypatch.setattr(
        repository, "advance_stream_counter", fail_after_event_insert
    )

    with pytest.raises(RuntimeError, match="simulated failure"):
        service.append_event(
            _validate(
                service,
                project.id,
                producer,
                instance,
                _submission(project.id, payload={"index": 2}),
            )
        )

    assert len(_stream_events(pg_session, stream_id)) == 1
    counter = repository.get_stream_counter(stream_id)
    assert counter.last_committed_sequence == 1
    assert counter.last_event_hash == first.event_hash

    monkeypatch.setattr(
        repository, "advance_stream_counter", original_advance
    )

    second = service.append_event(
        _validate(
            service,
            project.id,
            producer,
            instance,
            _submission(project.id, payload={"index": 2}),
        )
    )

    assert second.stream_seq == 2
    assert second.previous_event_hash == first.event_hash
    counter = repository.get_stream_counter(stream_id)
    assert counter.last_committed_sequence == 2
    assert counter.last_event_hash == second.event_hash


def test_fencing_required_is_rejected_without_persisting(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer = _create_producer(pg_session)
    instance = _create_instance(pg_session, producer)
    _create_permission(pg_session, producer, requires_fencing=True)
    service = RecorderValidationService(VashRepository(pg_session))
    stream_id = f"project:{project.id}"

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project.id), _context(producer, instance)
        )

    assert exc_info.value.code == "fencing_required_unavailable"
    assert _stream_events(pg_session, stream_id) == []
    assert VashRepository(pg_session).get_stream_counter(stream_id) is None


def test_append_guard_rejects_a_forced_fencing_requirement(
    pg_session, user_factory, project_factory
):
    project = project_factory(user_factory())
    producer, instance = _setup_scope(pg_session)
    repository = VashRepository(pg_session)
    service = RecorderValidationService(repository)
    stream_id = f"project:{project.id}"

    validated = _validate(
        service,
        project.id,
        producer,
        instance,
        _submission(project.id),
    )
    forced = replace(validated, requires_fencing=True, fencing_token=None)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.append_event(forced)

    assert exc_info.value.code == "fencing_required_unavailable"
    assert _stream_events(pg_session, stream_id) == []
    assert repository.get_stream_counter(stream_id) is None


@pytest.mark.parametrize(
    "scenario, expected_code",
    [
        ("disabled_instance", "producer_instance_disabled"),
        ("other_producer_instance", "producer_instance_not_found"),
    ],
)
def test_producer_instance_validation_prevents_persistence(
    pg_session,
    user_factory,
    project_factory,
    scenario,
    expected_code,
):
    project = project_factory(user_factory())
    producer = _create_producer(pg_session)
    instance = _create_instance(
        pg_session,
        producer,
        enabled=(scenario != "disabled_instance"),
    )
    _create_permission(pg_session, producer)
    service = RecorderValidationService(VashRepository(pg_session))
    stream_id = f"project:{project.id}"

    if scenario == "other_producer_instance":
        other_producer = _create_producer(pg_session)
        other_instance = _create_instance(pg_session, other_producer)
        context = _context(producer, other_instance)
    else:
        context = _context(producer, instance)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(_submission(project.id), context)

    assert exc_info.value.code == expected_code
    assert _stream_events(pg_session, stream_id) == []
    assert VashRepository(pg_session).get_stream_counter(stream_id) is None
