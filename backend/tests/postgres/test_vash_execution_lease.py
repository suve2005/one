"""PostgreSQL integration tests for Stage 3B execution leases and fencing.

These tests exercise the real lease rows, row locks, partial unique indexes and
database clock of the isolated PostgreSQL test database.  They deliberately
cover the ownership invariants rather than every argument permutation:

* acquisition, renewal, release and monotonic fencing tokens
* serialised competing acquisition inside one workspace
* independent workspaces, disjoint scopes and conflicting scopes
* cross-work-item protection of the same workspace
* expiry, takeover and stale-owner rejection
* fenced Recorder success and stale-worker failure
* control operations that survive the worker's lease ending
* atomic rollback of a projection that cannot record its fenced event
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.models.vash import (
    Action,
    AgentDefinition,
    AgentRun,
    ExecutionLease,
    ExecutionLeaseDomain,
    TaskRevision,
    WorkItem,
    WorkRequest,
)
from app.models.vash_foundation import (
    LedgerEvent,
    ProducerEventPermission,
    ProducerInstance,
    ProducerRegistry,
)
from app.repositories.vash import VashRepository
from app.schemas.vash_events import EventSubmission
from app.services.vash_action_lifecycle import (
    ActionLifecycleError,
    ActionLifecycleService,
)
from app.services.vash_authority import AuthorityValidationError
from app.services.vash_lease import LeaseError, LeaseService
from app.services.vash_recorder import (
    ProducerContext,
    RecorderValidationError,
    RecorderValidationService,
)

WORKER_PREFIXES = {
    "action.created": False,
    "action.abandoned": False,
    "action.attempt.requested": False,
    "action.attempt.reconciled": False,
    "lease": False,
    "action.attempt.started": True,
    "action.attempt.succeeded": True,
    "action.attempt.failed": True,
    "action.attempt.outcome_unknown": True,
    "action.attempt.cancelled_confirmed": True,
}

CONTROL_PREFIXES = {"action": False, "lease": False}


def _suffix() -> str:
    return uuid4().hex[:10]


def _session_factory(pg_engine):
    return sessionmaker(
        bind=pg_engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def _setup_producer(session, prefixes: dict[str, bool]) -> ProducerContext:
    token = _suffix()
    producer = ProducerRegistry(
        profile_scope_id=f"lease-profile-{token}",
        producer_key=f"lease-producer-{token}",
        producer_kind="orchestrator",
        authenticated_subject=f"lease-subject-{token}",
        authentication_method="test-auth",
    )
    session.add(producer)
    session.commit()
    session.refresh(producer)

    instance = ProducerInstance(
        producer_id=producer.producer_id,
        producer_instance_key=f"lease-instance-{token}",
    )
    session.add(instance)
    session.commit()

    for prefix, requires_fencing in prefixes.items():
        session.add(
            ProducerEventPermission(
                producer_id=producer.producer_id,
                event_type_prefix=prefix,
                trust_class="orchestrator_assessed",
                assurance_grade="claimed",
                requires_fencing=requires_fencing,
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
        profile_scope_id=f"lease-scope-{token}",
        project_id=project.id,
        user_id=user.id,
        title=f"lease request {token}",
        original_request="exercise execution leases",
        input_mode="outcome",
    )
    session.add(request)
    session.commit()
    session.refresh(request)
    return request


def _create_run(
    session,
    request: WorkRequest,
    project,
    *,
    participation_mode: str = "write",
    workspace_reference: str,
    write_scope: dict | None = None,
) -> AgentRun:
    token = _suffix()
    work_item = WorkItem(
        request_id=request.request_id,
        project_id=project.id,
        stable_key=f"task-{token}",
        title=f"task {token}",
    )
    session.add(work_item)
    session.flush()

    revision = TaskRevision(
        work_item_id=work_item.work_item_id,
        revision_number=1,
        plan_version=1,
        title_snapshot=work_item.title,
        category_snapshot="implementation",
        complexity_snapshot="M",
        risk_snapshot="low",
        scope_fingerprint=f"fingerprint-{token}",
        created_by="test",
    )
    session.add(revision)
    session.flush()

    agent = AgentDefinition(
        profile_scope_id=f"lease-profile-{token}",
        role_key=f"implementer-{token}",
        definition_version="1",
        display_name="Implementer",
    )
    session.add(agent)
    session.flush()

    run = AgentRun(
        request_id=request.request_id,
        work_item_id=work_item.work_item_id,
        task_revision_id=revision.task_revision_id,
        agent_definition_id=agent.agent_definition_id,
        run_number=1,
        participation_mode=participation_mode,
        workspace_reference=workspace_reference,
        write_scope=write_scope or {},
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def _scope(pg_session, user_factory, project_factory):
    user = user_factory()
    project = project_factory(user)
    worker_context = _setup_producer(pg_session, WORKER_PREFIXES)
    control_context = _setup_producer(pg_session, CONTROL_PREFIXES)
    request = _create_request(pg_session, project, user)
    return project, request, worker_context, control_context


def _acquire(
    service: LeaseService,
    context: ProducerContext,
    run: AgentRun,
    *,
    ttl_seconds: int = 120,
):
    return service.acquire(
        context,
        agent_run_id=run.agent_run_id,
        work_item_id=run.work_item_id,
        request_id=run.request_id,
        ttl_seconds=ttl_seconds,
    )


def _fenced_submission(project, run: AgentRun, event_type: str) -> EventSubmission:
    return EventSubmission(
        event_type=event_type,
        schema_version=1,
        occurred_at=datetime.now(timezone.utc),
        project_id=project.id,
        request_id=run.request_id,
        work_item_id=run.work_item_id,
        agent_run_id=run.agent_run_id,
        payload={},
    )


def _create_run_action(
    lifecycle: ActionLifecycleService,
    context: ProducerContext,
    request: WorkRequest,
    run: AgentRun,
) -> Action:
    return lifecycle.create_action(
        context,
        request_id=request.request_id,
        logical_key=f"operation-{uuid4().hex[:8]}",
        action_kind="tool_call",
        effect_type="read",
        idempotency_semantics="safe",
        work_item_id=run.work_item_id,
        agent_run_id=run.agent_run_id,
    )


def _expire(session, grant) -> None:
    session.execute(
        text(
            "UPDATE vash.execution_leases "
            "SET expires_at = now() - interval '1 minute' "
            "WHERE lease_id = :lease_id"
        ),
        {"lease_id": grant.lease_id},
    )
    session.commit()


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


def test_lease_happy_path_renew_release_and_monotonic_tokens(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-happy")
    service = LeaseService(pg_session)

    grant = _acquire(service, context, run)
    assert grant.lease_mode == "write"
    assert grant.fencing_token == 1
    assert grant.scope_paths is None

    pg_session.refresh(run)
    assert run.fencing_token == 1
    assert run.lease_expires_at is not None
    assert run.lease_owner_key == f"agent_run:{run.agent_run_id}"

    # Re-acquiring an equivalent authority returns the same lease without a
    # second acquisition event or a new fencing token.
    again = _acquire(service, context, run)
    assert again.lease_id == grant.lease_id
    assert again.fencing_token == grant.fencing_token

    renewed = service.renew(
        execution_authority=grant.authority, ttl_seconds=240
    )
    assert renewed.lease_id == grant.lease_id
    assert renewed.fencing_token == grant.fencing_token
    assert renewed.expires_at > grant.expires_at

    released = service.release(
        context, execution_authority=grant.authority, reason="finished"
    )
    assert released.status == "released"
    pg_session.refresh(run)
    assert run.lease_owner_key is None
    assert run.lease_expires_at is None

    # Repeating the release is a predictable no-op.
    released_again = service.release(
        context, execution_authority=grant.authority
    )
    assert released_again.status == "released"

    second = _acquire(service, context, run)
    assert second.fencing_token == grant.fencing_token + 1

    event_types = [event.event_type for event in _events(pg_session, project)]
    assert event_types.count("lease.acquired") == 2
    assert event_types.count("lease.released") == 1


def test_competing_acquisitions_serialise_inside_one_workspace(
    pg_session, pg_engine, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    first = _create_run(pg_session, request, project, workspace_reference="ws-race")
    second = _create_run(
        pg_session, request, project, workspace_reference="ws-race"
    )
    factory = _session_factory(pg_engine)
    runs = [first, second]

    def worker(index: int, barrier):
        session = factory()
        try:
            barrier.wait(timeout=30)
            grant = LeaseService(session).acquire(
                context,
                agent_run_id=runs[index].agent_run_id,
                work_item_id=runs[index].work_item_id,
                request_id=request.request_id,
            )
            return ("granted", grant.fencing_token)
        except LeaseError as exc:
            return ("rejected", exc.code)
        finally:
            session.rollback()
            session.close()

    results = _run_in_threads(2, worker)
    assert sorted(kind for kind, _value in results) == ["granted", "rejected"]
    assert [value for kind, value in results if kind == "rejected"] == [
        "workspace_conflict"
    ]

    active = (
        pg_session.query(ExecutionLease)
        .filter_by(workspace_key="ws-race", status="active")
        .all()
    )
    assert len(active) == 1
    assert active[0].fencing_token == 1


def test_independent_workspaces_do_not_conflict(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    left = _create_run(pg_session, request, project, workspace_reference="ws-left")
    right = _create_run(
        pg_session, request, project, workspace_reference="ws-right"
    )
    service = LeaseService(pg_session)

    left_grant = _acquire(service, context, left)
    right_grant = _acquire(service, context, right)

    # Tokens are monotonic per workspace domain, not globally.
    assert left_grant.fencing_token == 1
    assert right_grant.fencing_token == 1


def test_disjoint_scopes_coexist_in_one_workspace(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    api = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-scopes",
        write_scope={"paths": ["src/api"]},
    )
    docs = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-scopes",
        write_scope={"paths": ["docs"]},
    )
    service = LeaseService(pg_session)

    api_grant = _acquire(service, context, api)
    docs_grant = _acquire(service, context, docs)

    assert api_grant.scope_paths == ("src/api",)
    assert docs_grant.scope_paths == ("docs",)
    assert docs_grant.fencing_token > api_grant.fencing_token


def test_overlapping_or_ancestor_scopes_conflict(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    owner = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-overlap",
        write_scope={"paths": ["src"]},
    )
    descendant = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-overlap",
        write_scope={"paths": ["src/api/v2"]},
    )
    sibling_prefix = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-overlap",
        write_scope={"paths": ["srcx"]},
    )
    service = LeaseService(pg_session)

    _acquire(service, context, owner)

    with pytest.raises(LeaseError) as conflict:
        _acquire(service, context, descendant)
    assert conflict.value.code == "workspace_conflict"

    # A prefix that is not a path boundary does not overlap.
    sibling_grant = _acquire(service, context, sibling_prefix)
    assert sibling_grant.scope_paths == ("srcx",)


def test_unsafe_declared_scope_is_rejected(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    escaping = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-unsafe",
        write_scope={"paths": ["../outside"]},
    )
    service = LeaseService(pg_session)

    with pytest.raises(LeaseError) as exc_info:
        _acquire(service, context, escaping)
    assert exc_info.value.code == "invalid_write_scope"
    assert (
        pg_session.query(LedgerEvent)
        .filter(LedgerEvent.event_type == "lease.acquired")
        .count()
        == 0
    )


def test_same_workspace_conflicts_across_work_items(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    first = _create_run(pg_session, request, project, workspace_reference="ws-shared")
    second = _create_run(
        pg_session, request, project, workspace_reference="ws-shared"
    )
    assert first.work_item_id != second.work_item_id
    service = LeaseService(pg_session)

    _acquire(service, context, first)
    with pytest.raises(LeaseError) as conflict:
        _acquire(service, context, second)
    assert conflict.value.code == "workspace_conflict"


def test_expired_lease_cannot_authorize_renew_or_record(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-expiry")
    service = LeaseService(pg_session)
    grant = _acquire(service, context, run, ttl_seconds=60)
    _expire(pg_session, grant)

    # Renewal must not revive an expired lease.
    with pytest.raises(LeaseError) as renew_error:
        service.renew(execution_authority=grant.authority)
    assert renew_error.value.code == "stale_execution_authority"

    # The Recorder re-validates the persisted lease and refuses the stale token.
    recorder = RecorderValidationService(VashRepository(pg_session))
    with pytest.raises(RecorderValidationError) as recorder_error:
        recorder.validate(
            _fenced_submission(project, run, "action.attempt.started"),
            context,
            execution_authority=grant.authority,
        )
    assert recorder_error.value.code == "stale_execution_authority"

    lifecycle = ActionLifecycleService(pg_session)
    action = _create_run_action(lifecycle, context, request, run)
    attempt = lifecycle.request_attempt(
        context, action_id=action.action_id, tool_name="grep"
    )
    with pytest.raises(ActionLifecycleError) as lifecycle_error:
        lifecycle.start_attempt(
            context,
            attempt_id=attempt.action_attempt_id,
            execution_authority=grant.authority,
        )
    assert lifecycle_error.value.code == "stale_execution_authority"
    pg_session.refresh(attempt)
    assert attempt.attempt_status == "requested"


def test_takeover_issues_a_newer_token_and_invalidates_the_old_owner(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    original = _create_run(
        pg_session, request, project, workspace_reference="ws-takeover"
    )
    successor = _create_run(
        pg_session, request, project, workspace_reference="ws-takeover"
    )
    service = LeaseService(pg_session)

    first = _acquire(service, context, original, ttl_seconds=60)
    _expire(pg_session, first)

    second = _acquire(service, context, successor)
    assert second.fencing_token > first.fencing_token

    previous_row = pg_session.get(ExecutionLease, first.lease_id)
    assert previous_row.status == "released"
    assert previous_row.release_reason == "expired"

    with pytest.raises(AuthorityValidationError):
        service.validate_authority(first.authority)

    recorder = RecorderValidationService(VashRepository(pg_session))
    with pytest.raises(RecorderValidationError):
        recorder.validate(
            _fenced_submission(project, original, "action.attempt.started"),
            context,
            execution_authority=first.authority,
        )


def test_expired_lease_can_be_reacquired_by_the_same_run(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-reacquire")
    service = LeaseService(pg_session)

    first = _acquire(service, context, run, ttl_seconds=60)
    _expire(pg_session, first)

    second = _acquire(service, context, run)
    assert second.lease_id != first.lease_id
    assert second.fencing_token > first.fencing_token

    previous_row = pg_session.get(ExecutionLease, first.lease_id)
    assert previous_row.status == "released"
    assert previous_row.release_reason == "expired"


def test_released_lease_immediately_loses_authority(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-release")
    service = LeaseService(pg_session)
    grant = _acquire(service, context, run)
    service.release(context, execution_authority=grant.authority)

    recorder = RecorderValidationService(VashRepository(pg_session))
    with pytest.raises(RecorderValidationError) as error:
        recorder.validate(
            _fenced_submission(project, run, "action.attempt.succeeded"),
            context,
            execution_authority=grant.authority,
        )
    assert error.value.code == "stale_execution_authority"


def test_read_only_lease_does_not_block_writers(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    writer = _create_run(
        pg_session, request, project, workspace_reference="ws-readonly"
    )
    reader = _create_run(
        pg_session,
        request,
        project,
        participation_mode="read_only",
        workspace_reference="ws-readonly",
    )
    second_writer = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-readonly",
        write_scope={"paths": ["src"]},
    )
    service = LeaseService(pg_session)

    writer_grant = _acquire(service, context, writer)
    reader_grant = _acquire(service, context, reader)
    assert reader_grant.lease_mode == "read"

    with pytest.raises(LeaseError):
        _acquire(service, context, second_writer)

    service.release(context, execution_authority=writer_grant.authority)
    accepted = _acquire(service, context, second_writer)
    assert accepted.lease_mode == "write"


def test_verification_lease_is_conservative_about_mutable_workspaces(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    writer = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-verify",
        write_scope={"paths": ["src"]},
    )
    verifier = _create_run(
        pg_session,
        request,
        project,
        participation_mode="verification",
        workspace_reference="ws-verify",
    )
    service = LeaseService(pg_session)

    writer_grant = _acquire(service, context, writer)
    with pytest.raises(LeaseError) as blocked:
        _acquire(service, context, verifier)
    assert blocked.value.code == "workspace_conflict"

    service.release(context, execution_authority=writer_grant.authority)
    verification_grant = _acquire(service, context, verifier)
    assert verification_grant.lease_mode == "verification"

    later_writer = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-verify",
        write_scope={"paths": ["docs"]},
    )
    with pytest.raises(LeaseError):
        _acquire(service, context, later_writer)


def test_fenced_recorder_injects_the_authoritative_token(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-fenced")
    service = LeaseService(pg_session)
    grant = _acquire(service, context, run)

    lifecycle = ActionLifecycleService(pg_session)
    action = _create_run_action(lifecycle, context, request, run)
    attempt = lifecycle.request_attempt(
        context, action_id=action.action_id, tool_name="grep"
    )
    lifecycle.start_attempt(
        context,
        attempt_id=attempt.action_attempt_id,
        execution_authority=grant.authority,
    )

    started = (
        pg_session.query(LedgerEvent)
        .filter(LedgerEvent.event_type == "action.attempt.started")
        .one()
    )
    assert started.requires_fencing is True
    assert started.fencing_token == grant.fencing_token
    assert started.agent_run_id == run.agent_run_id


def test_stale_worker_outcome_rolls_back_atomically(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-stale")
    service = LeaseService(pg_session)
    grant = _acquire(service, context, run, ttl_seconds=60)

    lifecycle = ActionLifecycleService(pg_session)
    action = _create_run_action(lifecycle, context, request, run)
    attempt = lifecycle.request_attempt(
        context, action_id=action.action_id, tool_name="grep"
    )
    lifecycle.start_attempt(
        context,
        attempt_id=attempt.action_attempt_id,
        execution_authority=grant.authority,
    )

    _expire(pg_session, grant)

    with pytest.raises(ActionLifecycleError) as error:
        lifecycle.record_outcome(
            context,
            attempt_id=attempt.action_attempt_id,
            status="succeeded",
            execution_authority=grant.authority,
        )
    assert error.value.code == "stale_execution_authority"

    pg_session.refresh(attempt)
    pg_session.refresh(action)
    assert attempt.attempt_status == "running"
    assert action.status == "running"
    assert (
        pg_session.query(LedgerEvent)
        .filter(LedgerEvent.event_type == "action.attempt.succeeded")
        .count()
        == 0
    )


def test_authority_for_another_run_is_rejected(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    owner = _create_run(pg_session, request, project, workspace_reference="ws-borrow")
    other = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-borrow-other",
    )
    service = LeaseService(pg_session)
    owner_grant = _acquire(service, context, owner)

    lifecycle = ActionLifecycleService(pg_session)
    other_action = _create_run_action(lifecycle, context, request, other)
    other_attempt = lifecycle.request_attempt(
        context, action_id=other_action.action_id, tool_name="grep"
    )

    with pytest.raises(ActionLifecycleError) as error:
        lifecycle.start_attempt(
            context,
            attempt_id=other_attempt.action_attempt_id,
            execution_authority=owner_grant.authority,
        )
    assert error.value.code == "execution_authority_mismatch"

    # Borrowing the authority in the Recorder is rejected as well.
    recorder = RecorderValidationService(VashRepository(pg_session))
    with pytest.raises(RecorderValidationError) as recorder_error:
        recorder.validate(
            _fenced_submission(project, other, "action.attempt.started"),
            context,
            execution_authority=owner_grant.authority,
        )
    assert recorder_error.value.code == "execution_authority_mismatch"


def test_control_outcome_survives_worker_lease_expiry(
    pg_session, user_factory, project_factory
):
    project, request, _context, control_context = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-control")
    service = LeaseService(pg_session)
    grant = _acquire(service, control_context, run, ttl_seconds=60)

    lifecycle = ActionLifecycleService(pg_session)
    action = _create_run_action(lifecycle, control_context, request, run)
    attempt = lifecycle.request_attempt(
        control_context, action_id=action.action_id, tool_name="grep"
    )
    lifecycle.start_attempt(
        control_context,
        attempt_id=attempt.action_attempt_id,
        execution_authority=grant.authority,
    )

    _expire(pg_session, grant)

    unknown = lifecycle.record_outcome(
        control_context,
        attempt_id=attempt.action_attempt_id,
        status="outcome_unknown",
        control_override=True,
        reason="post-expiry observation",
    )
    assert unknown.attempt_status == "outcome_unknown"

    resolved = lifecycle.reconcile_attempt(
        control_context,
        attempt_id=attempt.action_attempt_id,
        resolved_status="failed",
        evidence_kind="runtime_observation",
        evidence_reference="scorecard:1",
    )
    assert resolved.attempt_status == "failed"


def test_non_fenced_event_stays_unfenced_and_rejects_caller_tokens(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-plain")
    recorder = RecorderValidationService(VashRepository(pg_session))

    validated = recorder.validate(
        _fenced_submission(project, run, "action.created"), context
    )
    assert validated.requires_fencing is False
    assert validated.fencing_token is None

    with pytest.raises(Exception):
        EventSubmission(
            event_type="action.created",
            schema_version=1,
            occurred_at=validated.submission.occurred_at,
            project_id=project.id,
            fencing_token=1,
        )

    # A stale injected token on a non-fenced event is still rejected.
    forced = replace(validated, fencing_token=7)
    with pytest.raises(RecorderValidationError) as error:
        recorder.append_event_in_transaction(forced)
    assert error.value.code == "unexpected_fencing_token"


def test_agent_run_without_workspace_cannot_receive_authority(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(
        pg_session, request, project, workspace_reference="temporary-root"
    )
    run.workspace_reference = None
    pg_session.commit()
    service = LeaseService(pg_session)

    with pytest.raises(LeaseError) as error:
        _acquire(service, context, run)
    assert error.value.code == "workspace_reference_required"


def test_read_only_authority_cannot_start_a_write_action(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    reader = _create_run(
        pg_session,
        request,
        project,
        participation_mode="read_only",
        workspace_reference="ws-read-action",
    )
    service = LeaseService(pg_session)
    grant = _acquire(service, context, reader)
    assert grant.lease_mode == "read"

    lifecycle = ActionLifecycleService(pg_session)
    action = lifecycle.create_action(
        context,
        request_id=request.request_id,
        logical_key=f"write-operation-{uuid4().hex[:8]}",
        action_kind="filesystem_write",
        effect_type="write",
        idempotency_semantics="keyed",
        work_item_id=reader.work_item_id,
        agent_run_id=reader.agent_run_id,
    )
    attempt = lifecycle.request_attempt(
        context, action_id=action.action_id, tool_name="write"
    )

    with pytest.raises(ActionLifecycleError) as error:
        lifecycle.start_attempt(
            context,
            attempt_id=attempt.action_attempt_id,
            execution_authority=grant.authority,
        )
    assert error.value.code == "execution_authority_insufficient"

    pg_session.refresh(attempt)
    assert attempt.attempt_status == "requested"


def test_concurrent_disjoint_scopes_in_one_workspace_both_win(
    pg_session, pg_engine, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    left = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-race-disjoint",
        write_scope={"paths": ["src/api"]},
    )
    right = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-race-disjoint",
        write_scope={"paths": ["docs"]},
    )
    factory = _session_factory(pg_engine)
    runs = [left, right]

    def worker(index: int, barrier):
        session = factory()
        try:
            barrier.wait(timeout=30)
            grant = LeaseService(session).acquire(
                context,
                agent_run_id=runs[index].agent_run_id,
                work_item_id=runs[index].work_item_id,
                request_id=request.request_id,
            )
            return ("granted", grant.fencing_token)
        except LeaseError as exc:
            return ("rejected", exc.code)
        finally:
            session.rollback()
            session.close()

    results = _run_in_threads(2, worker)
    assert sorted(kind for kind, _value in results) == ["granted", "granted"]
    tokens = sorted(value for kind, value in results if kind == "granted")
    assert tokens[0] < tokens[1]

    active = (
        pg_session.query(ExecutionLease)
        .filter_by(workspace_key="ws-race-disjoint", status="active")
        .order_by(ExecutionLease.fencing_token)
        .all()
    )
    assert len(active) == 2


def test_concurrent_overlapping_scopes_in_one_workspace_only_one_wins(
    pg_session, pg_engine, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    first = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-race-overlap",
        write_scope={"paths": ["src"]},
    )
    second = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-race-overlap",
        write_scope={"paths": ["src/api"]},
    )
    factory = _session_factory(pg_engine)
    runs = [first, second]

    def worker(index: int, barrier):
        session = factory()
        try:
            barrier.wait(timeout=30)
            grant = LeaseService(session).acquire(
                context,
                agent_run_id=runs[index].agent_run_id,
                work_item_id=runs[index].work_item_id,
                request_id=request.request_id,
            )
            return ("granted", grant.fencing_token)
        except LeaseError as exc:
            return ("rejected", exc.code)
        finally:
            session.rollback()
            session.close()

    results = _run_in_threads(2, worker)
    assert sorted(kind for kind, _value in results) == ["granted", "rejected"]
    assert [value for kind, value in results if kind == "rejected"] == [
        "workspace_conflict"
    ]

    active = (
        pg_session.query(ExecutionLease)
        .filter_by(workspace_key="ws-race-overlap", status="active")
        .all()
    )
    assert len(active) == 1


def test_concurrent_acquisition_for_one_run_returns_one_lease(
    pg_session, pg_engine, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    run = _create_run(pg_session, request, project, workspace_reference="ws-idem")
    factory = _session_factory(pg_engine)

    def worker(index: int, barrier):
        session = factory()
        try:
            barrier.wait(timeout=30)
            grant = LeaseService(session).acquire(
                context,
                agent_run_id=run.agent_run_id,
                work_item_id=run.work_item_id,
                request_id=request.request_id,
            )
            return ("granted", str(grant.lease_id), grant.fencing_token)
        except LeaseError as exc:
            return ("rejected", exc.code, None)
        finally:
            session.rollback()
            session.close()

    results = _run_in_threads(2, worker)
    assert [kind for kind, _lease_id, _token in results] == [
        "granted",
        "granted",
    ]
    assert results[0][1] == results[1][1]
    assert results[0][2] == results[1][2]

    assert pg_session.query(ExecutionLease).count() == 1
    acquired = [
        event
        for event in _events(pg_session, project)
        if event.event_type == "lease.acquired"
    ]
    assert len(acquired) == 1


def test_lease_row_is_not_persisted_when_its_ledger_event_fails(
    pg_session, user_factory, project_factory
):
    project, request, _worker_context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    bad_context = _setup_producer(pg_session, {"action": False})
    run = _create_run(pg_session, request, project, workspace_reference="ws-atomic")
    service = LeaseService(pg_session)

    with pytest.raises(RecorderValidationError) as error:
        _acquire(service, bad_context, run)
    assert error.value.code == "permission_denied"

    assert pg_session.query(ExecutionLease).count() == 0
    assert pg_session.query(ExecutionLeaseDomain).count() == 0
    assert [
        event
        for event in _events(pg_session, project)
        if event.event_type == "lease.acquired"
    ] == []
    pg_session.refresh(run)
    assert run.lease_owner_key is None


def test_release_is_not_persisted_when_its_ledger_event_fails(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    bad_context = _setup_producer(pg_session, {"action": False})
    run = _create_run(
        pg_session, request, project, workspace_reference="ws-atomic-release"
    )
    service = LeaseService(pg_session)
    grant = _acquire(service, context, run)

    with pytest.raises(RecorderValidationError) as error:
        service.release(bad_context, execution_authority=grant.authority)
    assert error.value.code == "permission_denied"

    lease = pg_session.get(ExecutionLease, grant.lease_id)
    assert lease is not None
    assert lease.status == "active"
    assert lease.released_at is None
    assert [
        event
        for event in _events(pg_session, project)
        if event.event_type == "lease.released"
    ] == []


def test_concurrent_isolated_workspaces_both_win(
    pg_session, pg_engine, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    left = _create_run(
        pg_session, request, project, workspace_reference="ws-isolated-left"
    )
    right = _create_run(
        pg_session, request, project, workspace_reference="ws-isolated-right"
    )
    factory = _session_factory(pg_engine)
    runs = [left, right]

    def worker(index: int, barrier):
        session = factory()
        try:
            barrier.wait(timeout=30)
            grant = LeaseService(session).acquire(
                context,
                agent_run_id=runs[index].agent_run_id,
                work_item_id=runs[index].work_item_id,
                request_id=request.request_id,
            )
            return ("granted", grant.fencing_token)
        except LeaseError as exc:
            return ("rejected", exc.code)
        finally:
            session.rollback()
            session.close()

    results = _run_in_threads(2, worker)
    assert sorted(kind for kind, _value in results) == ["granted", "granted"]


def test_ambiguous_scope_is_conservatively_workspace_wide(
    pg_session, user_factory, project_factory
):
    project, request, context, _control = _scope(
        pg_session, user_factory, project_factory
    )
    scoped = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-ambiguous",
        write_scope={"paths": ["src"]},
    )
    ambiguous = _create_run(
        pg_session, request, project, workspace_reference="ws-ambiguous"
    )
    service = LeaseService(pg_session)

    _acquire(service, context, scoped)
    with pytest.raises(LeaseError) as conflict:
        _acquire(service, context, ambiguous)
    assert conflict.value.code == "workspace_conflict"

    other = _create_run(
        pg_session,
        request,
        project,
        workspace_reference="ws-ambiguous",
        write_scope={"paths": ["docs"]},
    )
    other_grant = _acquire(service, context, other)
    assert other_grant.scope_paths == ("docs",)
