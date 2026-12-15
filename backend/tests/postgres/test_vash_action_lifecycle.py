"""PostgreSQL integration tests for the Action/Attempt lifecycle service.

These tests exercise the real row locks, uniqueness constraints and
transaction rollback semantics of the isolated PostgreSQL test database.  They
are intentionally focused on the lifecycle invariants rather than every minor
argument permutation.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy.orm import sessionmaker

from app.models.vash import Action, ActionAttempt, WorkRequest
from app.models.vash_foundation import (
    LedgerEvent,
    ProducerEventPermission,
    ProducerInstance,
    ProducerRegistry,
)
from app.repositories.vash import VashRepository
from app.services.vash_action_lifecycle import (
    ActionLifecycleError,
    ActionLifecycleService,
)
from app.services.vash_recorder import ProducerContext


def _suffix() -> str:
    return uuid4().hex[:10]


def _session_factory(pg_engine):
    return sessionmaker(
        bind=pg_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def _setup_producer(session) -> ProducerContext:
    token = _suffix()
    producer = ProducerRegistry(
        profile_scope_id=f"lifecycle-profile-{token}",
        producer_key=f"lifecycle-producer-{token}",
        producer_kind="orchestrator",
        authenticated_subject=f"lifecycle-subject-{token}",
        authentication_method="test-auth",
    )
    session.add(producer)
    session.commit()
    session.refresh(producer)

    instance = ProducerInstance(
        producer_id=producer.producer_id,
        producer_instance_key=f"lifecycle-instance-{token}",
    )
    session.add(instance)
    session.commit()

    session.add(
        ProducerEventPermission(
            producer_id=producer.producer_id,
            event_type_prefix="action",
            trust_class="orchestrator_assessed",
            assurance_grade="claimed",
            requires_fencing=False,
            enabled=True,
        )
    )
    session.commit()

    return ProducerContext(
        producer_id=producer.producer_id,
        producer_instance_key=instance.producer_instance_key,
        authenticated_subject=producer.authenticated_subject,
    )


def _create_request(session, project, user) -> WorkRequest:
    token = _suffix()
    request = WorkRequest(
        profile_scope_id=f"lifecycle-scope-{token}",
        project_id=project.id,
        user_id=user.id,
        title=f"lifecycle request {token}",
        original_request="exercise the action/attempt lifecycle",
        input_mode="outcome",
    )
    session.add(request)
    session.commit()
    session.refresh(request)
    return request


def _create_action(
    service: ActionLifecycleService,
    context: ProducerContext,
    request: WorkRequest,
    *,
    logical_key: str = "logical-operation",
    action_kind: str = "tool_call",
    effect_type: str = "read",
    idempotency_semantics: str = "safe",
) -> Action:
    return service.create_action(
        context,
        request_id=request.request_id,
        logical_key=logical_key,
        action_kind=action_kind,
        effect_type=effect_type,
        idempotency_semantics=idempotency_semantics,
    )


def _events(session, project) -> list[LedgerEvent]:
    return (
        session.query(LedgerEvent)
        .filter(LedgerEvent.project_id == project.id)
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


def _scope(pg_session, user_factory, project_factory):
    user = user_factory()
    project = project_factory(user)
    context = _setup_producer(pg_session)
    request = _create_request(pg_session, project, user)
    return project, request, context


def test_lifecycle_happy_path_records_atomic_ordered_events(
    pg_session, user_factory, project_factory
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    service = ActionLifecycleService(pg_session)

    action = _create_action(service, context, request)
    assert action.status == "pending"
    assert action.completed_at is None

    attempt = service.request_attempt(
        context, action_id=action.action_id, tool_name="grep"
    )
    assert attempt.attempt_status == "requested"
    assert attempt.attempt_number == 1
    assert attempt.started_at is None

    pg_session.refresh(action)
    assert action.status == "pending"

    service.start_attempt(context, attempt_id=attempt.action_attempt_id)
    pg_session.refresh(attempt)
    pg_session.refresh(action)
    assert attempt.attempt_status == "running"
    assert attempt.started_at is not None
    assert action.status == "running"

    service.record_outcome(
        context,
        attempt_id=attempt.action_attempt_id,
        status="succeeded",
        latency_ms=42,
        input_tokens=10,
        output_tokens=5,
        usage_completeness="complete",
    )
    pg_session.refresh(attempt)
    pg_session.refresh(action)
    assert attempt.attempt_status == "succeeded"
    assert attempt.ended_at is not None
    assert action.status == "completed"
    assert action.completed_at is not None

    events = _events(pg_session, project)
    assert [event.event_type for event in events] == [
        "action.created",
        "action.attempt.requested",
        "action.attempt.started",
        "action.attempt.succeeded",
    ]
    assert [event.stream_seq for event in events] == [1, 2, 3, 4]
    assert {event.action_id for event in events} == {action.action_id}
    assert events[1].attempt_id == attempt.action_attempt_id
    assert events[3].payload["attempt_id"] == str(
        attempt.action_attempt_id
    )
    assert events[3].payload["latency_ms"] == 42
    for previous, current in zip(events, events[1:]):
        assert current.previous_event_hash == previous.event_hash


def test_retry_after_confirmed_failure_creates_a_new_attempt(
    pg_session, user_factory, project_factory
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    service = ActionLifecycleService(pg_session)
    action = _create_action(service, context, request)

    first = service.request_attempt(context, action_id=action.action_id)
    service.start_attempt(context, attempt_id=first.action_attempt_id)
    service.record_outcome(
        context,
        attempt_id=first.action_attempt_id,
        status="failed",
        error_class="provider_timeout",
        error_summary="provider did not answer before the deadline",
    )

    pg_session.refresh(action)
    assert action.status == "failed"
    assert action.completed_at is not None

    second = service.request_attempt(context, action_id=action.action_id)
    pg_session.refresh(action)
    assert second.attempt_number == 2
    assert second.attempt_status == "requested"
    assert second.action_id == action.action_id
    assert action.status == "pending"
    assert action.completed_at is None

    requested_event = (
        pg_session.query(LedgerEvent)
        .filter(
            LedgerEvent.project_id == project.id,
            LedgerEvent.event_type == "action.attempt.requested",
        )
        .order_by(LedgerEvent.stream_seq.desc())
        .first()
    )
    assert requested_event.payload["attempt_number"] == 2
    assert requested_event.payload["retry_of_attempt_id"] == str(
        first.action_attempt_id
    )
    assert (
        pg_session.query(Action)
        .filter(Action.action_id == action.action_id)
        .count()
        == 1
    )


def test_unknown_outcome_blocks_retry_until_reconciled(
    pg_session, user_factory, project_factory
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    service = ActionLifecycleService(pg_session)
    action = _create_action(service, context, request)

    attempt = service.request_attempt(context, action_id=action.action_id)
    service.start_attempt(context, attempt_id=attempt.action_attempt_id)
    service.record_outcome(
        context,
        attempt_id=attempt.action_attempt_id,
        status="outcome_unknown",
        reason="external timeout; the operation may already have taken effect",
    )

    pg_session.refresh(action)
    assert action.status == "outcome_unknown"
    assert action.completed_at is None

    with pytest.raises(ActionLifecycleError) as blocked:
        service.request_attempt(context, action_id=action.action_id)
    assert blocked.value.code == "attempt_unresolved"

    # An unknown outcome is never silently converted into a failure.
    with pytest.raises(ActionLifecycleError) as unresolved:
        service.record_outcome(
            context,
            attempt_id=attempt.action_attempt_id,
            status="failed",
        )
    assert unresolved.value.code == "attempt_unresolved"

    reconciled = service.reconcile_attempt(
        context,
        attempt_id=attempt.action_attempt_id,
        resolved_status="succeeded",
        evidence_kind="provider_response",
        evidence_reference="provider-request-123",
    )
    pg_session.refresh(action)
    assert reconciled.attempt_status == "succeeded"
    assert action.status == "completed"
    assert action.completed_at is not None

    events = _events(pg_session, project)
    assert [event.event_type for event in events] == [
        "action.created",
        "action.attempt.requested",
        "action.attempt.started",
        "action.attempt.outcome_unknown",
        "action.attempt.reconciled",
        "action.attempt.succeeded",
    ]
    reconciliation_event, terminal_event = events[-2:]
    assert reconciliation_event.payload["resolved_status"] == "succeeded"
    assert (
        reconciliation_event.payload["evidence_reference"]
        == "provider-request-123"
    )
    assert terminal_event.causation_event_id == reconciliation_event.event_id
    assert terminal_event.payload["resolution"] == "reconciled"

    # A completed Action is not retried as the same logical operation.
    with pytest.raises(ActionLifecycleError) as completed:
        service.request_attempt(context, action_id=action.action_id)
    assert completed.value.code == "action_completed"


def test_committed_requested_and_running_states_never_fail_automatically(
    pg_session, user_factory, project_factory
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    service = ActionLifecycleService(pg_session)
    action = _create_action(service, context, request)

    attempt = service.request_attempt(context, action_id=action.action_id)
    pg_session.refresh(attempt)
    pg_session.refresh(action)
    # A crash after ``requested`` was committed leaves the Attempt requested.
    assert attempt.attempt_status == "requested"
    assert action.status == "pending"
    with pytest.raises(ActionLifecycleError) as requested_block:
        service.request_attempt(context, action_id=action.action_id)
    assert requested_block.value.code == "attempt_in_progress"

    service.start_attempt(context, attempt_id=attempt.action_attempt_id)
    pg_session.refresh(attempt)
    pg_session.refresh(action)
    # A crash after ``running`` was committed leaves the Attempt running.
    assert attempt.attempt_status == "running"
    assert action.status == "running"
    with pytest.raises(ActionLifecycleError) as running_block:
        service.request_attempt(context, action_id=action.action_id)
    assert running_block.value.code == "attempt_in_progress"

    # No failure was inferred from the missing terminal event.
    assert (
        pg_session.query(LedgerEvent)
        .filter(LedgerEvent.event_type == "action.attempt.failed")
        .count()
        == 0
    )

    # The caller can explicitly resolve the attempt once it knows the truth.
    service.record_outcome(
        context,
        attempt_id=attempt.action_attempt_id,
        status="failed",
        error_class="pre_execution_aborted",
        error_summary="process terminated before external execution started",
    )
    pg_session.refresh(attempt)
    assert attempt.attempt_status == "failed"


def test_invalid_transitions_and_abandon_guard_are_rejected(
    pg_session, user_factory, project_factory
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    service = ActionLifecycleService(pg_session)
    action = _create_action(service, context, request)

    attempt = service.request_attempt(context, action_id=action.action_id)

    # An Action with a requested Attempt is not abandonable.
    with pytest.raises(ActionLifecycleError) as abandon_blocked:
        service.abandon_action(
            context, action_id=action.action_id, reason="give up"
        )
    assert abandon_blocked.value.code == "action_not_abandonable"

    service.start_attempt(context, attempt_id=attempt.action_attempt_id)
    with pytest.raises(ActionLifecycleError) as stale_start:
        service.start_attempt(context, attempt_id=attempt.action_attempt_id)
    assert stale_start.value.code == "invalid_transition"

    service.record_outcome(
        context, attempt_id=attempt.action_attempt_id, status="succeeded"
    )
    with pytest.raises(ActionLifecycleError) as terminal_mutation:
        service.record_outcome(
            context,
            attempt_id=attempt.action_attempt_id,
            status="failed",
            error_summary="late contradictory report",
        )
    assert terminal_mutation.value.code == "invalid_transition"

    with pytest.raises(ActionLifecycleError) as not_reconcilable:
        service.reconcile_attempt(
            context,
            attempt_id=attempt.action_attempt_id,
            resolved_status="failed",
            evidence_kind="human_confirmation",
        )
    assert not_reconcilable.value.code == "attempt_not_reconcilable"

    # A confirmed failure may be abandoned explicitly.
    failed_action = _create_action(
        service, context, request, logical_key="abandonable"
    )
    failed_attempt = service.request_attempt(
        context, action_id=failed_action.action_id
    )
    service.record_outcome(
        context, attempt_id=failed_attempt.action_attempt_id, status="failed"
    )
    abandoned = service.abandon_action(
        context, action_id=failed_action.action_id, reason="no retry planned"
    )
    assert abandoned.status == "abandoned"
    assert abandoned.completed_at is not None

    events = _events(pg_session, project)
    assert [event.event_type for event in events][-1] == "action.abandoned"
    assert events[-1].payload["reason"] == "no retry planned"


def test_concurrent_attempt_allocation_allows_only_one_in_flight_attempt(
    pg_engine, pg_session, user_factory, project_factory
):
    _, request, context = _scope(pg_session, user_factory, project_factory)
    service = ActionLifecycleService(pg_session)
    action = _create_action(service, context, request)

    first = service.request_attempt(context, action_id=action.action_id)
    service.record_outcome(
        context, attempt_id=first.action_attempt_id, status="failed"
    )

    factory = _session_factory(pg_engine)
    count = 2

    def worker(index: int, barrier: threading.Barrier):
        session = factory()
        try:
            worker_service = ActionLifecycleService(session)
            barrier.wait(timeout=15)
            try:
                attempt = worker_service.request_attempt(
                    context, action_id=action.action_id
                )
                return ("created", attempt.attempt_number)
            except ActionLifecycleError as exc:
                return ("rejected", exc.code)
        finally:
            session.close()

    results = _run_in_threads(count, worker)
    created = [number for outcome, number in results if outcome == "created"]
    rejected = [code for outcome, code in results if outcome == "rejected"]

    assert created == [2]
    assert rejected == ["attempt_in_progress"]

    check = factory()
    try:
        attempts = (
            check.query(ActionAttempt)
            .filter(ActionAttempt.action_id == action.action_id)
            .order_by(ActionAttempt.attempt_number)
            .all()
        )
        assert [attempt.attempt_number for attempt in attempts] == [1, 2]
        assert [attempt.attempt_status for attempt in attempts] == [
            "failed",
            "requested",
        ]
    finally:
        check.close()


def test_duplicate_logical_action_creation_is_idempotent_and_conflicts_on_change(
    pg_session, user_factory, project_factory
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    service = ActionLifecycleService(pg_session)

    first = _create_action(service, context, request, logical_key="same-key")
    second = _create_action(service, context, request, logical_key="same-key")

    assert second.action_id == first.action_id
    assert (
        pg_session.query(Action)
        .filter(
            Action.request_id == request.request_id,
            Action.logical_key == "same-key",
        )
        .count()
        == 1
    )
    assert [event.event_type for event in _events(pg_session, project)] == [
        "action.created"
    ]

    with pytest.raises(ActionLifecycleError) as conflict:
        _create_action(
            service,
            context,
            request,
            logical_key="same-key",
            effect_type="write",
        )
    assert conflict.value.code == "action_logical_key_conflict"


def test_concurrent_duplicate_action_creation_creates_one_action_and_event(
    pg_engine, pg_session, user_factory, project_factory
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    factory = _session_factory(pg_engine)
    count = 2

    def worker(index: int, barrier: threading.Barrier):
        session = factory()
        try:
            service = ActionLifecycleService(session)
            barrier.wait(timeout=15)
            action = _create_action(
                service, context, request, logical_key="concurrent-key"
            )
            return str(action.action_id)
        finally:
            session.close()

    action_ids = _run_in_threads(count, worker)
    assert len(set(action_ids)) == 1

    check = factory()
    try:
        actions = (
            check.query(Action)
            .filter(
                Action.request_id == request.request_id,
                Action.logical_key == "concurrent-key",
            )
            .all()
        )
        assert len(actions) == 1
        events = (
            check.query(LedgerEvent)
            .filter(
                LedgerEvent.project_id == project.id,
                LedgerEvent.event_type == "action.created",
            )
            .all()
        )
        assert len(events) == 1
        assert events[0].action_id == actions[0].action_id
    finally:
        check.close()


def test_event_failure_rolls_back_the_attempt_projection(
    pg_session, user_factory, project_factory, monkeypatch
):
    project, request, context = _scope(
        pg_session, user_factory, project_factory
    )
    service = ActionLifecycleService(pg_session)
    action = _create_action(service, context, request)

    first = service.request_attempt(context, action_id=action.action_id)
    service.record_outcome(
        context, attempt_id=first.action_attempt_id, status="failed"
    )
    events_before = len(_events(pg_session, project))

    def fail_counter_advance(*args, **kwargs):
        raise RuntimeError("simulated database failure during event append")

    monkeypatch.setattr(
        VashRepository, "advance_stream_counter", fail_counter_advance
    )

    with pytest.raises(RuntimeError, match="simulated database failure"):
        service.request_attempt(context, action_id=action.action_id)

    pg_session.expire_all()
    attempts = (
        pg_session.query(ActionAttempt)
        .filter(ActionAttempt.action_id == action.action_id)
        .order_by(ActionAttempt.attempt_number)
        .all()
    )
    assert [attempt.attempt_number for attempt in attempts] == [1]
    pg_session.refresh(action)
    assert action.status == "failed"
    assert len(_events(pg_session, project)) == events_before
