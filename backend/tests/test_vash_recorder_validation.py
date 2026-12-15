"""Focused tests for the Stage 2.1 Vash Recorder validation service.

The fake repository keeps these tests independent of PostgreSQL.  The service
only reads records through repository methods, so duck-typed records exercise
the same validation logic that the real repository will supply.
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.schemas.vash_events import EventOriginalSource, EventSubmission
from app.services.vash_recorder import (
    ProducerContext,
    RecorderValidationError,
    RecorderValidationService,
    event_type_prefix_matches,
    project_stream_id,
)


DEFAULT_PRODUCER_INSTANCE_KEY = "runtime-adapter-a:worker-1"


class FakeVashRepository:
    def __init__(self) -> None:
        self.producers = {}
        self.producer_instances = {}
        self.permissions = {}
        self.projects = {}
        self.requests = {}
        self.work_items = {}
        self.task_revisions = {}
        self.cycles = {}
        self.agent_runs = {}
        self.agent_definitions = {}
        self.model_configurations = {}
        self.model_segments = {}
        self.resource_pools = {}
        self.actions = {}
        self.action_attempts = {}
        self.events = {}

    def get_producer(self, producer_id):
        return self.producers.get(producer_id)

    def get_producer_instance(self, producer_id, producer_instance_key):
        return self.producer_instances.get(
            (producer_id, producer_instance_key)
        )

    def list_producer_permissions(self, producer_id):
        return list(self.permissions.get(producer_id, []))

    def get_project(self, project_id):
        return self.projects.get(project_id)

    def get_work_request(self, request_id):
        return self.requests.get(request_id)

    def get_work_item(self, work_item_id):
        return self.work_items.get(work_item_id)

    def get_task_revision(self, task_revision_id):
        return self.task_revisions.get(task_revision_id)

    def get_execution_cycle(self, cycle_id):
        return self.cycles.get(cycle_id)

    def get_agent_run(self, agent_run_id):
        return self.agent_runs.get(agent_run_id)

    def get_agent_definition(self, agent_definition_id):
        return self.agent_definitions.get(agent_definition_id)

    def get_model_configuration(self, model_configuration_id):
        return self.model_configurations.get(model_configuration_id)

    def get_model_segment(self, model_segment_id):
        return self.model_segments.get(model_segment_id)

    def get_resource_pool(self, resource_pool_id):
        return self.resource_pools.get(resource_pool_id)

    def get_action(self, action_id):
        return self.actions.get(action_id)

    def get_action_attempt(self, action_attempt_id):
        return self.action_attempts.get(action_attempt_id)

    def get_event(self, event_id):
        return self.events.get(event_id)


@pytest.fixture
def repository():
    return FakeVashRepository()


@pytest.fixture
def service(repository):
    return RecorderValidationService(repository)


@pytest.fixture
def project(repository):
    project = SimpleNamespace(id=uuid4())
    repository.projects[project.id] = project
    return project


@pytest.fixture
def producer(repository):
    producer = SimpleNamespace(
        producer_id=uuid4(),
        profile_scope_id="profile-scope-1",
        producer_key="runtime-adapter-a",
        producer_kind="runtime_adapter",
        authenticated_subject="runtime-adapter-a-subject",
        enabled=True,
    )
    repository.producers[producer.producer_id] = producer

    instance = SimpleNamespace(
        producer_instance_id=uuid4(),
        producer_id=producer.producer_id,
        producer_instance_key=DEFAULT_PRODUCER_INSTANCE_KEY,
        enabled=True,
    )
    repository.producer_instances[
        (producer.producer_id, instance.producer_instance_key)
    ] = instance
    return producer


@pytest.fixture
def producer_instance(repository, producer):
    return repository.producer_instances[
        (producer.producer_id, DEFAULT_PRODUCER_INSTANCE_KEY)
    ]


@pytest.fixture
def permission(repository, producer):
    permission = SimpleNamespace(
        producer_event_permission_id=uuid4(),
        producer_id=producer.producer_id,
        event_type_prefix="agent.report.",
        trust_class="agent_reported",
        assurance_grade="claimed",
        requires_fencing=False,
        enabled=True,
    )
    repository.permissions.setdefault(producer.producer_id, []).append(permission)
    return permission


def _submission(project, **overrides):
    data = {
        "event_type": "agent.report.completed",
        "schema_version": 1,
        "occurred_at": datetime.now(timezone.utc),
        "project_id": project.id,
        "payload": {"summary": "report complete"},
    }
    data.update(overrides)
    return EventSubmission(**data)


def _add_project(repository):
    project = SimpleNamespace(id=uuid4())
    repository.projects[project.id] = project
    return project


def _add_request(repository, project, request_id=None):
    request = SimpleNamespace(
        request_id=request_id or uuid4(),
        project_id=project.id,
    )
    repository.requests[request.request_id] = request
    return request


def _add_work_item(repository, project, request, work_item_id=None):
    work_item = SimpleNamespace(
        work_item_id=work_item_id or uuid4(),
        request_id=request.request_id,
        project_id=project.id,
    )
    repository.work_items[work_item.work_item_id] = work_item
    return work_item


def _add_task_revision(repository, work_item, task_revision_id=None):
    task_revision = SimpleNamespace(
        task_revision_id=task_revision_id or uuid4(),
        work_item_id=work_item.work_item_id,
    )
    repository.task_revisions[task_revision.task_revision_id] = task_revision
    return task_revision


def _add_cycle(repository, request, cycle_id=None):
    cycle = SimpleNamespace(
        cycle_id=cycle_id or uuid4(),
        request_id=request.request_id,
    )
    repository.cycles[cycle.cycle_id] = cycle
    return cycle


def _add_agent_run(
    repository,
    request,
    work_item,
    task_revision,
    cycle=None,
    agent_run_id=None,
):
    agent_run = SimpleNamespace(
        agent_run_id=agent_run_id or uuid4(),
        request_id=request.request_id,
        work_item_id=work_item.work_item_id,
        task_revision_id=task_revision.task_revision_id,
        cycle_id=cycle.cycle_id if cycle is not None else None,
    )
    repository.agent_runs[agent_run.agent_run_id] = agent_run
    return agent_run


def _add_agent_definition(repository, agent_definition_id=None):
    agent_definition = SimpleNamespace(
        agent_definition_id=agent_definition_id or uuid4(),
    )
    repository.agent_definitions[agent_definition.agent_definition_id] = (
        agent_definition
    )
    return agent_definition


def _add_model_configuration(repository, model_configuration_id=None):
    configuration = SimpleNamespace(
        model_configuration_id=model_configuration_id or uuid4(),
    )
    repository.model_configurations[
        configuration.model_configuration_id
    ] = configuration
    return configuration


def _add_resource_pool(repository, resource_pool_id=None):
    resource_pool = SimpleNamespace(
        resource_pool_id=resource_pool_id or uuid4(),
    )
    repository.resource_pools[resource_pool.resource_pool_id] = resource_pool
    return resource_pool


def _add_model_segment(
    repository,
    request,
    model_configuration,
    work_item=None,
    task_revision=None,
    agent_run=None,
    cycle=None,
    model_segment_id=None,
):
    model_segment = SimpleNamespace(
        model_segment_id=model_segment_id or uuid4(),
        request_id=request.request_id,
        work_item_id=(
            work_item.work_item_id if work_item is not None else None
        ),
        task_revision_id=(
            task_revision.task_revision_id
            if task_revision is not None
            else None
        ),
        agent_run_id=(
            agent_run.agent_run_id if agent_run is not None else None
        ),
        cycle_id=cycle.cycle_id if cycle is not None else None,
        model_configuration_id=model_configuration.model_configuration_id,
    )
    repository.model_segments[model_segment.model_segment_id] = model_segment
    return model_segment


def _add_action(
    repository,
    request,
    work_item=None,
    task_revision=None,
    agent_run=None,
    model_segment=None,
    action_id=None,
):
    action = SimpleNamespace(
        action_id=action_id or uuid4(),
        request_id=request.request_id,
        work_item_id=(
            work_item.work_item_id if work_item is not None else None
        ),
        task_revision_id=(
            task_revision.task_revision_id
            if task_revision is not None
            else None
        ),
        agent_run_id=(
            agent_run.agent_run_id if agent_run is not None else None
        ),
        model_segment_id=(
            model_segment.model_segment_id
            if model_segment is not None
            else None
        ),
    )
    repository.actions[action.action_id] = action
    return action


def _add_attempt(repository, action, action_attempt_id=None):
    attempt = SimpleNamespace(
        action_attempt_id=action_attempt_id or uuid4(),
        action_id=action.action_id,
    )
    repository.action_attempts[attempt.action_attempt_id] = attempt
    return attempt


def _add_event(repository, project, event_id=None, stream_id=None):
    event = SimpleNamespace(
        event_id=event_id or uuid4(),
        project_id=project.id,
        stream_id=stream_id or project_stream_id(project.id),
    )
    repository.events[event.event_id] = event
    return event


def _context(producer, subject=None, instance_key=DEFAULT_PRODUCER_INSTANCE_KEY):
    return ProducerContext(
        producer_id=producer.producer_id,
        producer_instance_key=instance_key,
        authenticated_subject=subject,
    )


def _assert_code(exc_info, code):
    assert exc_info.value.code == code
    assert isinstance(exc_info.value, RecorderValidationError)


def test_valid_submission_resolves_trusted_envelope(
    service, project, producer, producer_instance, permission
):
    validated = service.validate(
        _submission(project),
        _context(producer, producer.authenticated_subject),
    )

    assert validated.stream_id == f"project:{project.id}"
    assert validated.producer_id == producer.producer_id
    assert validated.producer_key == producer.producer_key
    assert (
        validated.producer_instance_key
        == producer_instance.producer_instance_key
    )
    assert validated.producer_kind == producer.producer_kind
    assert validated.source == producer.producer_kind
    assert validated.profile_scope_id == producer.profile_scope_id
    assert (
        validated.producer_event_permission_id
        == permission.producer_event_permission_id
    )
    assert validated.trust_class == "agent_reported"
    assert validated.assurance_grade == "claimed"
    assert validated.requires_fencing is False
    assert validated.fencing_token is None
    assert validated.original_source_kind is None
    assert validated.original_source_identifier is None


def test_unknown_producer_is_rejected(service, project):
    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project),
            ProducerContext(
                producer_id=uuid4(),
                producer_instance_key="unknown-instance",
            ),
        )

    _assert_code(exc_info, "producer_not_found")


def test_disabled_producer_is_rejected(
    service, project, producer, producer_instance, permission
):
    producer.enabled = False

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(_submission(project), _context(producer))

    _assert_code(exc_info, "producer_disabled")


def test_unknown_producer_instance_is_rejected(
    service, project, producer, permission
):
    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project),
            _context(producer, instance_key="unregistered-instance"),
        )

    _assert_code(exc_info, "producer_instance_not_found")
    assert exc_info.value.field == "producer_instance_key"


def test_disabled_producer_instance_is_rejected(
    service, project, producer, producer_instance, permission
):
    producer_instance.enabled = False

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(_submission(project), _context(producer))

    _assert_code(exc_info, "producer_instance_disabled")
    assert exc_info.value.field == "producer_instance_key"


def test_instance_key_cannot_select_another_producers_instance(
    service, repository, project, producer, permission
):
    other_producer = SimpleNamespace(
        producer_id=uuid4(),
        profile_scope_id="profile-scope-2",
        producer_key="runtime-adapter-b",
        producer_kind="runtime_adapter",
        authenticated_subject="runtime-adapter-b-subject",
        enabled=True,
    )
    repository.producers[other_producer.producer_id] = other_producer
    repository.producer_instances[
        (other_producer.producer_id, "shared-instance-key")
    ] = SimpleNamespace(
        producer_instance_id=uuid4(),
        producer_id=other_producer.producer_id,
        producer_instance_key="shared-instance-key",
        enabled=True,
    )

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project),
            _context(producer, instance_key="shared-instance-key"),
        )

    _assert_code(exc_info, "producer_instance_not_found")


def test_repository_owner_mismatch_is_rejected(
    service, repository, project, producer, permission
):
    other_producer_id = uuid4()
    repository.get_producer_instance = lambda producer_id, key: SimpleNamespace(
        producer_instance_id=uuid4(),
        producer_id=other_producer_id,
        producer_instance_key=key,
        enabled=True,
    )

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(_submission(project), _context(producer))

    _assert_code(exc_info, "producer_instance_owner_mismatch")


def test_producer_context_rejects_blank_instance_key(producer):
    for blank_key in ("", "   "):
        with pytest.raises(ValueError, match="producer_instance_key"):
            ProducerContext(
                producer_id=producer.producer_id,
                producer_instance_key=blank_key,
            )


def test_authenticated_subject_must_match_registry(
    service, project, producer, permission
):
    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project),
            _context(producer, "different-subject"),
        )

    _assert_code(exc_info, "producer_identity_mismatch")


def test_missing_permission_is_rejected(service, project, producer):
    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(_submission(project), _context(producer))

    _assert_code(exc_info, "permission_denied")


def test_disabled_permission_is_rejected(
    service, project, producer, permission
):
    permission.enabled = False

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(_submission(project), _context(producer))

    _assert_code(exc_info, "permission_disabled")


def test_permission_prefix_does_not_match_shared_initial_characters(
    service, project, producer, permission
):
    permission.event_type_prefix = "run."

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project, event_type="runtime.started"),
            _context(producer),
        )

    _assert_code(exc_info, "permission_denied")


def test_permission_prefix_must_match_whole_segment(
    service, project, producer, permission
):
    permission.event_type_prefix = "agent.report"

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project, event_type="agent.reporter.completed"),
            _context(producer),
        )

    _assert_code(exc_info, "permission_denied")


def test_most_specific_permission_wins(
    service, repository, project, producer, permission
):
    broad = SimpleNamespace(
        producer_event_permission_id=uuid4(),
        producer_id=producer.producer_id,
        event_type_prefix="agent.",
        trust_class="inferred",
        assurance_grade="derived",
        requires_fencing=False,
        enabled=True,
    )
    repository.permissions[producer.producer_id].append(broad)

    validated = service.validate(_submission(project), _context(producer))

    assert (
        validated.producer_event_permission_id
        == permission.producer_event_permission_id
    )
    assert validated.trust_class == "agent_reported"
    assert validated.assurance_grade == "claimed"


def test_required_fencing_event_is_rejected_without_internal_authority(
    service, project, producer, permission
):
    permission.requires_fencing = True

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(_submission(project), _context(producer))

    _assert_code(exc_info, "fencing_authority_required")
    assert exc_info.value.field == "fencing_token"


def test_non_fenced_event_has_null_fencing_token(
    service, project, producer, permission
):
    permission.requires_fencing = False

    validated = service.validate(_submission(project), _context(producer))

    assert validated.requires_fencing is False
    assert validated.fencing_token is None


def test_project_must_exist(service, producer, permission):
    missing_project = SimpleNamespace(id=uuid4())

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(missing_project),
            _context(producer),
        )

    _assert_code(exc_info, "project_not_found")


def test_request_must_belong_to_project(
    service, repository, project, producer, permission
):
    other_project = _add_project(repository)
    request = _add_request(repository, other_project)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project, request_id=request.request_id),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_work_item_must_belong_to_project(
    service, repository, project, producer, permission
):
    other_project = _add_project(repository)
    request = _add_request(repository, other_project)
    work_item = _add_work_item(repository, other_project, request)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project, work_item_id=work_item.work_item_id),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_work_item_must_belong_to_supplied_request(
    service, repository, project, producer, permission
):
    request_a = _add_request(repository, project)
    request_b = _add_request(repository, project)
    work_item = _add_work_item(repository, project, request_b)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(
                project,
                request_id=request_a.request_id,
                work_item_id=work_item.work_item_id,
            ),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_task_revision_must_belong_to_supplied_work_item(
    service, repository, project, producer, permission
):
    request = _add_request(repository, project)
    work_item_a = _add_work_item(repository, project, request)
    work_item_b = _add_work_item(repository, project, request)
    task_revision = _add_task_revision(repository, work_item_b)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(
                project,
                work_item_id=work_item_a.work_item_id,
                task_revision_id=task_revision.task_revision_id,
            ),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_agent_run_must_belong_to_supplied_request(
    service, repository, project, producer, permission
):
    request_a = _add_request(repository, project)
    request_b = _add_request(repository, project)
    work_item = _add_work_item(repository, project, request_b)
    task_revision = _add_task_revision(repository, work_item)
    agent_run = _add_agent_run(
        repository, request_b, work_item, task_revision
    )

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(
                project,
                request_id=request_a.request_id,
                agent_run_id=agent_run.agent_run_id,
            ),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_missing_agent_definition_is_rejected(
    service, project, producer, permission
):
    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(project, agent_definition_id=uuid4()),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")
    assert exc_info.value.field == "agent_definition_id"


def test_model_segment_must_belong_to_supplied_agent_run(
    service, repository, project, producer, permission
):
    request = _add_request(repository, project)
    work_item = _add_work_item(repository, project, request)
    task_revision = _add_task_revision(repository, work_item)
    agent_run_a = _add_agent_run(
        repository, request, work_item, task_revision
    )
    agent_run_b = _add_agent_run(
        repository, request, work_item, task_revision
    )
    configuration = _add_model_configuration(repository)
    model_segment = _add_model_segment(
        repository,
        request,
        configuration,
        work_item=work_item,
        task_revision=task_revision,
        agent_run=agent_run_b,
    )

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(
                project,
                agent_run_id=agent_run_a.agent_run_id,
                model_segment_id=model_segment.model_segment_id,
            ),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_action_must_belong_to_supplied_request(
    service, repository, project, producer, permission
):
    request_a = _add_request(repository, project)
    request_b = _add_request(repository, project)
    action = _add_action(repository, request_b)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(
                project,
                request_id=request_a.request_id,
                action_id=action.action_id,
            ),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_attempt_must_belong_to_supplied_action(
    service, repository, project, producer, permission
):
    request = _add_request(repository, project)
    action_a = _add_action(repository, request)
    action_b = _add_action(repository, request)
    attempt = _add_attempt(repository, action_b)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(
                project,
                action_id=action_a.action_id,
                attempt_id=attempt.action_attempt_id,
            ),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_causation_event_must_belong_to_project_stream(
    service, repository, project, producer, permission
):
    other_project = _add_project(repository)
    causation_event = _add_event(repository, other_project)

    with pytest.raises(RecorderValidationError) as exc_info:
        service.validate(
            _submission(
                project, causation_event_id=causation_event.event_id
            ),
            _context(producer),
        )

    _assert_code(exc_info, "invalid_reference")


def test_full_related_record_hierarchy_is_accepted(
    service, repository, project, producer, permission
):
    request = _add_request(repository, project)
    work_item = _add_work_item(repository, project, request)
    task_revision = _add_task_revision(repository, work_item)
    cycle = _add_cycle(repository, request)
    agent_run = _add_agent_run(
        repository, request, work_item, task_revision, cycle
    )
    agent_definition = _add_agent_definition(repository)
    configuration = _add_model_configuration(repository)
    resource_pool = _add_resource_pool(repository)
    model_segment = _add_model_segment(
        repository,
        request,
        configuration,
        work_item=work_item,
        task_revision=task_revision,
        agent_run=agent_run,
        cycle=cycle,
    )
    action = _add_action(
        repository,
        request,
        work_item=work_item,
        task_revision=task_revision,
        agent_run=agent_run,
        model_segment=model_segment,
    )
    attempt = _add_attempt(repository, action)
    causation_event = _add_event(repository, project)

    submission = _submission(
        project,
        request_id=request.request_id,
        work_item_id=work_item.work_item_id,
        task_revision_id=task_revision.task_revision_id,
        cycle_id=cycle.cycle_id,
        agent_run_id=agent_run.agent_run_id,
        agent_definition_id=agent_definition.agent_definition_id,
        model_configuration_id=configuration.model_configuration_id,
        model_segment_id=model_segment.model_segment_id,
        resource_pool_id=resource_pool.resource_pool_id,
        action_id=action.action_id,
        attempt_id=attempt.action_attempt_id,
        causation_event_id=causation_event.event_id,
        correlation_id=uuid4(),
    )

    validated = service.validate(submission, _context(producer))

    assert validated.project_id == project.id
    assert validated.stream_id == project_stream_id(project.id)


def test_authenticated_producer_stays_separate_from_original_source(
    service, repository, project, producer, permission
):
    agent_definition = _add_agent_definition(repository)

    validated = service.validate(
        _submission(
            project,
            agent_definition_id=agent_definition.agent_definition_id,
            original_source=EventOriginalSource(
                kind="agent",
                identifier="architect",
            ),
        ),
        _context(producer),
    )

    assert validated.producer_id == producer.producer_id
    assert validated.producer_kind == "runtime_adapter"
    assert validated.source == "runtime_adapter"
    assert (
        validated.submission.agent_definition_id
        == agent_definition.agent_definition_id
    )
    assert validated.original_source is not None
    assert validated.original_source.kind == "agent"
    assert validated.original_source.identifier == "architect"
    assert validated.original_source_kind == "agent"
    assert validated.original_source_identifier == "architect"


def test_source_is_the_registry_producer_kind_snapshot(
    service, project, producer, permission
):
    producer.producer_key = "runtime-adapter-a"
    producer.producer_kind = "provider_adapter"

    validated = service.validate(
        _submission(
            project,
            original_source=EventOriginalSource(
                kind="agent",
                identifier="architect",
            ),
        ),
        _context(producer),
    )

    # `source` follows the trusted registry kind, not producer_key and not the
    # producer-supplied original-source kind.
    assert validated.source == "provider_adapter"
    assert validated.producer_key == "runtime-adapter-a"
    assert validated.original_source_kind == "agent"


def test_absent_original_source_has_deterministic_null_fields(
    service, project, producer, permission
):
    validated = service.validate(_submission(project), _context(producer))

    assert validated.original_source is None
    assert validated.original_source_kind is None
    assert validated.original_source_identifier is None


def test_event_type_prefix_boundary_helper():
    assert event_type_prefix_matches("runtime.", "runtime.started")
    assert event_type_prefix_matches("runtime", "runtime.started")
    assert event_type_prefix_matches("runtime", "runtime")
    assert not event_type_prefix_matches("runtime", "runtime_observer.started")
    assert not event_type_prefix_matches("run", "runtime.started")
    assert not event_type_prefix_matches(".", "runtime.started")
    assert not event_type_prefix_matches("runtime..", "runtime.started")
    assert not event_type_prefix_matches("Runtime", "runtime.started")
