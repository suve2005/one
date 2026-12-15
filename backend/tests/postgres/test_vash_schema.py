"""Focused PostgreSQL checks for the Stage 1A Vash schema."""

from uuid import uuid4

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.models.vash import (
    Action,
    ActionAttempt,
    AgentDefinition,
    AgentRun,
    ExecutionCycle,
    ModelConfiguration,
    ModelSegment,
    TaskDependency,
    TaskRevision,
    WorkItem,
    WorkItemLease,
    WorkRequest,
)
from app.database.session import Base


EXPECTED_TABLES = {
    "work_requests",
    "work_items",
    "task_revisions",
    "task_dependencies",
    "execution_cycles",
    "agent_definitions",
    "model_configurations",
    "agent_runs",
    "model_segments",
    "work_item_leases",
    "actions",
    "action_attempts",
    "producer_registry",
    "producer_instances",
    "producer_event_permissions",
    "resource_pools",
    "model_resource_pools",
    "resource_reservations",
    "event_stream_counters",
    "ledger_events",
    "model_tier_assessments",
    "execution_lease_domains",
    "execution_leases",
}


def _create_request(pg_session, user_factory, project_factory):
    user = user_factory()
    project = project_factory(user)
    request = WorkRequest(
        profile_scope_id="test-profile",
        project_id=project.id,
        user_id=user.id,
        title="Stage 1A test request",
        original_request="Implement the Vash core schema.",
        input_mode="outcome",
    )
    pg_session.add(request)
    pg_session.flush()
    return request, project


def _create_work_item(pg_session, request, project, stable_key="task-1"):
    work_item = WorkItem(
        request_id=request.request_id,
        project_id=project.id,
        stable_key=stable_key,
        title="Task one",
    )
    pg_session.add(work_item)
    pg_session.flush()
    return work_item


def _create_revision(pg_session, work_item, number=1):
    revision = TaskRevision(
        work_item_id=work_item.work_item_id,
        revision_number=number,
        plan_version=1,
        title_snapshot=work_item.title,
        category_snapshot="implementation",
        complexity_snapshot="M",
        risk_snapshot="low",
        scope_fingerprint=f"fingerprint-{uuid4().hex}",
        created_by="test",
    )
    pg_session.add(revision)
    pg_session.flush()
    return revision


def _create_agent_and_model(pg_session):
    agent = AgentDefinition(
        profile_scope_id="test-profile",
        role_key=f"implementer-{uuid4().hex[:8]}",
        definition_version="1",
        display_name="Implementer",
    )
    model = ModelConfiguration(
        profile_scope_id="test-profile",
        execution_kind="hosted",
        provider_key="test-provider",
        model_key="test-model",
        runtime_family="test-runtime",
        configuration_fingerprint=f"config-{uuid4().hex}",
    )
    pg_session.add_all([agent, model])
    pg_session.flush()
    return agent, model


def test_vash_schema_contains_all_stage_1a_tables_and_indexes(pg_engine):
    inspector = inspect(pg_engine)

    assert set(inspector.get_table_names(schema="vash")) == EXPECTED_TABLES
    assert {f"vash.{table}" for table in EXPECTED_TABLES} <= set(
        Base.metadata.tables
    )

    vash_indexes = {
        index["name"]
        for table in EXPECTED_TABLES
        for index in inspector.get_indexes(table, schema="vash")
    }
    expected_indexes = {
        "ix_vash_work_requests_project_status_updated",
        "ix_vash_work_requests_profile_created",
        "ix_vash_work_items_request_status",
        "ix_vash_work_items_project_category_complexity",
        "ix_vash_work_items_parent",
        "ix_vash_task_dependencies_successor",
        "ix_vash_execution_cycles_request_status",
        "ix_vash_agent_definitions_profile_enabled",
        "ix_vash_model_configurations_lookup",
        "ix_vash_agent_runs_request_status",
        "ix_vash_agent_runs_work_item_created",
        "ix_vash_agent_runs_agent_definition_created",
        "ix_vash_model_segments_request_started",
        "ix_vash_model_segments_model_started",
        "ix_vash_model_segments_work_item_created",
        "ix_vash_actions_work_item_created",
        "ix_vash_actions_model_segment_created",
        "ix_vash_action_attempts_status_created",
        "ix_vash_action_attempts_provider_request",
        "uq_vash_model_segments_agent_run_segment",
        "ix_vash_execution_leases_workspace_status",
        "ix_vash_execution_leases_request",
        "uq_vash_execution_leases_active_agent_run",
    }
    assert expected_indexes <= vash_indexes

    with pg_engine.connect() as connection:
        partial_index = connection.execute(
            text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE schemaname = 'vash' "
                "AND indexname = 'uq_vash_model_segments_agent_run_segment'"
            )
        ).scalar_one()
        provider_index = connection.execute(
            text(
                "SELECT indexdef FROM pg_indexes "
                "WHERE schemaname = 'vash' "
                "AND indexname = 'ix_vash_action_attempts_provider_request'"
            )
        ).scalar_one()
        uuid_type = connection.execute(
            text(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_schema = 'vash' AND table_name = 'work_requests' "
                "AND column_name = 'request_id'"
            )
        ).scalar_one()

    assert "WHERE (agent_run_id IS NOT NULL)" in partial_index
    assert "WHERE (provider_request_id IS NOT NULL)" in provider_index
    assert uuid_type == "uuid"


def test_work_request_uses_public_project_and_user_identity(
    pg_session, user_factory, project_factory
):
    request, project = _create_request(pg_session, user_factory, project_factory)
    pg_session.commit()

    assert request.project_id == project.id
    assert request.status == "created"
    assert request.current_plan_version == 1
    assert request.global_learning_policy == "pending"

    with pg_session.bind.connect() as connection:
        targets = dict(
            connection.execute(
                text(
                    "SELECT conname, confrelid::regclass::text "
                    "FROM pg_constraint "
                    "WHERE conrelid = 'vash.work_requests'::regclass "
                    "AND contype = 'f'"
                )
            ).all()
        )

    assert targets["fk_vash_work_requests_project"] == "projects"
    assert targets["fk_vash_work_requests_user"] == "users"


def test_work_item_revision_link_and_scope_contract(
    pg_session, user_factory, project_factory
):
    request, project = _create_request(pg_session, user_factory, project_factory)
    work_item = _create_work_item(pg_session, request, project)
    revision = _create_revision(pg_session, work_item)
    work_item.current_task_revision_id = revision.task_revision_id
    pg_session.commit()

    assert work_item.acceptance_criteria == []
    assert work_item.item_type == "task"
    assert revision.plan_version == 1

    duplicate = TaskRevision(
        work_item_id=work_item.work_item_id,
        revision_number=1,
        plan_version=2,
        title_snapshot="Duplicate",
        category_snapshot="implementation",
        complexity_snapshot="M",
        risk_snapshot="low",
        scope_fingerprint=f"other-{uuid4().hex}",
        created_by="test",
    )
    pg_session.add(duplicate)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_planning_budget_and_acceptance_criteria_checks(
    pg_session, user_factory, project_factory
):
    request, project = _create_request(pg_session, user_factory, project_factory)
    work_item = _create_work_item(pg_session, request, project)

    work_item.b_task_expected_tokens = 100
    work_item.b_task_planning_budget_tokens = 99
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    request, project = _create_request(pg_session, user_factory, project_factory)
    work_item = _create_work_item(pg_session, request, project)
    work_item.acceptance_criteria = {"not": "an array"}
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_dependency_rejects_self_reference(
    pg_session, user_factory, project_factory
):
    request, project = _create_request(pg_session, user_factory, project_factory)
    work_item = _create_work_item(pg_session, request, project)

    dependency = TaskDependency(
        request_id=request.request_id,
        predecessor_work_item_id=work_item.work_item_id,
        successor_work_item_id=work_item.work_item_id,
    )
    pg_session.add(dependency)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_execution_records_and_requested_vs_actual_model_configuration(
    pg_session, user_factory, project_factory
):
    request, project = _create_request(pg_session, user_factory, project_factory)
    work_item = _create_work_item(pg_session, request, project)
    revision = _create_revision(pg_session, work_item)
    work_item.current_task_revision_id = revision.task_revision_id
    agent, requested_model = _create_agent_and_model(pg_session)
    actual_model = ModelConfiguration(
        profile_scope_id="test-profile",
        execution_kind="local",
        provider_key="local-provider",
        model_key="local-model",
        runtime_family="llama.cpp",
        configuration_fingerprint=f"config-{uuid4().hex}",
    )
    cycle = ExecutionCycle(
        request_id=request.request_id,
        cycle_number=1,
        cycle_type="build",
    )
    pg_session.add_all([actual_model, cycle])
    pg_session.flush()

    run = AgentRun(
        request_id=request.request_id,
        work_item_id=work_item.work_item_id,
        task_revision_id=revision.task_revision_id,
        cycle_id=cycle.cycle_id,
        agent_definition_id=agent.agent_definition_id,
        run_number=1,
    )
    pg_session.add(run)
    pg_session.flush()

    segment = ModelSegment(
        request_id=request.request_id,
        work_item_id=work_item.work_item_id,
        task_revision_id=revision.task_revision_id,
        cycle_id=cycle.cycle_id,
        agent_run_id=run.agent_run_id,
        owner_type="agent",
        model_configuration_id=requested_model.model_configuration_id,
        actual_model_configuration_id=actual_model.model_configuration_id,
        segment_number=1,
        purpose="implementation",
    )
    lease = WorkItemLease(
        work_item_id=work_item.work_item_id,
        current_agent_run_id=run.agent_run_id,
        owner_key="worker-1",
    )
    action = Action(
        request_id=request.request_id,
        work_item_id=work_item.work_item_id,
        task_revision_id=revision.task_revision_id,
        agent_run_id=run.agent_run_id,
        action_kind="model_call",
        effect_type="read",
        idempotency_semantics="safe",
        logical_key="call-1",
    )
    pg_session.add_all([segment, lease, action])
    pg_session.flush()

    attempt = ActionAttempt(
        action_id=action.action_id,
        attempt_number=1,
        attempt_status="succeeded",
        requested_model_configuration_id=requested_model.model_configuration_id,
        actual_model_configuration_id=actual_model.model_configuration_id,
        usage_completeness="complete",
    )
    pg_session.add(attempt)
    pg_session.commit()

    assert segment.model_configuration_id == requested_model.model_configuration_id
    assert segment.actual_model_configuration_id == actual_model.model_configuration_id
    assert attempt.retry_after is None
    assert lease.fencing_token == 0


def test_agent_and_orchestrator_segment_ownership_checks(
    pg_session, user_factory, project_factory
):
    request, project = _create_request(pg_session, user_factory, project_factory)
    work_item = _create_work_item(pg_session, request, project)
    revision = _create_revision(pg_session, work_item)
    agent, model = _create_agent_and_model(pg_session)

    orchestrator_segment = ModelSegment(
        request_id=request.request_id,
        owner_type="orchestrator",
        model_configuration_id=model.model_configuration_id,
        segment_number=1,
        purpose="orchestration",
    )
    pg_session.add(orchestrator_segment)
    pg_session.flush()

    invalid_agent_segment = ModelSegment(
        request_id=request.request_id,
        owner_type="agent",
        model_configuration_id=model.model_configuration_id,
        segment_number=2,
        purpose="implementation",
    )
    pg_session.add(invalid_agent_segment)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    request, project = _create_request(pg_session, user_factory, project_factory)
    work_item = _create_work_item(pg_session, request, project)
    revision = _create_revision(pg_session, work_item)
    agent, model = _create_agent_and_model(pg_session)
    run = AgentRun(
        request_id=request.request_id,
        work_item_id=work_item.work_item_id,
        task_revision_id=revision.task_revision_id,
        agent_definition_id=agent.agent_definition_id,
    )
    pg_session.add(run)
    pg_session.flush()

    duplicate_segment = ModelSegment(
        request_id=request.request_id,
        agent_run_id=run.agent_run_id,
        task_revision_id=revision.task_revision_id,
        owner_type="agent",
        model_configuration_id=model.model_configuration_id,
        segment_number=1,
        purpose="implementation",
    )
    pg_session.add(duplicate_segment)
    pg_session.flush()
    duplicate_segment = ModelSegment(
        request_id=request.request_id,
        agent_run_id=run.agent_run_id,
        task_revision_id=revision.task_revision_id,
        owner_type="agent",
        model_configuration_id=model.model_configuration_id,
        segment_number=1,
        purpose="review",
    )
    pg_session.add(duplicate_segment)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_action_and_attempt_uniqueness(pg_session, user_factory, project_factory):
    request, project = _create_request(pg_session, user_factory, project_factory)

    first = Action(
        request_id=request.request_id,
        action_kind="command",
        effect_type="write",
        idempotency_semantics="keyed",
        logical_key="logical-1",
    )
    second = Action(
        request_id=request.request_id,
        action_kind="command",
        effect_type="write",
        idempotency_semantics="keyed",
        logical_key="logical-1",
    )
    pg_session.add_all([first, second])
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    request, project = _create_request(pg_session, user_factory, project_factory)
    action = Action(
        request_id=request.request_id,
        action_kind="command",
        effect_type="write",
        idempotency_semantics="keyed",
        logical_key="logical-2",
    )
    pg_session.add(action)
    pg_session.flush()
    pg_session.add_all(
        [
            ActionAttempt(
                action_id=action.action_id,
                attempt_number=1,
                attempt_status="failed",
            ),
            ActionAttempt(
                action_id=action.action_id,
                attempt_number=1,
                attempt_status="succeeded",
            ),
        ]
    )
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()
