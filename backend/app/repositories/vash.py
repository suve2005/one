"""Persistence-only repository access for the Vash Ledger.

These methods do not commit transactions and do not make workflow, scheduling,
allocation, retry, trust, or verification decisions. The caller owns the
transaction boundary. Event writes are exposed only through the narrow
primitives the trusted Recorder service needs; they do not assign sequences or
hashes themselves.
"""

from __future__ import annotations

from datetime import datetime
from typing import TypeVar
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.vash import (
    Action,
    ActionAttempt,
    AgentDefinition,
    AgentRun,
    ExecutionCycle,
    ExecutionLease,
    ExecutionLeaseDomain,
    ModelConfiguration,
    ModelSegment,
    TaskDependency,
    TaskRevision,
    WorkItem,
    WorkRequest,
)
from app.models.vash_foundation import (
    EventStreamCounter,
    LedgerEvent,
    ModelResourcePool,
    ModelTierAssessment,
    ProducerEventPermission,
    ProducerInstance,
    ProducerRegistry,
    ResourcePool,
    ResourceReservation,
)

T = TypeVar("T")


class VashRepository:
    """Thin SQLAlchemy repository for persisted Vash records.

    `add_*` methods flush so generated identifiers are available to the caller,
    but deliberately never commit. The surrounding application service or API
    owns commit/rollback.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def _add(self, record: T) -> T:
        self.db.add(record)
        self.db.flush()
        return record

    # Work structure
    def get_project(self, project_id: UUID) -> Project | None:
        return self.db.get(Project, project_id)

    def add_work_request(self, record: WorkRequest) -> WorkRequest:
        return self._add(record)

    def get_work_request(self, request_id: UUID) -> WorkRequest | None:
        return self.db.get(WorkRequest, request_id)

    def list_work_requests(self, project_id: UUID) -> list[WorkRequest]:
        return (
            self.db.query(WorkRequest)
            .filter(WorkRequest.project_id == project_id)
            .order_by(WorkRequest.created_at.desc())
            .all()
        )

    def add_work_item(self, record: WorkItem) -> WorkItem:
        return self._add(record)

    def get_work_item(self, work_item_id: UUID) -> WorkItem | None:
        return self.db.get(WorkItem, work_item_id)

    def list_work_items(self, request_id: UUID) -> list[WorkItem]:
        return (
            self.db.query(WorkItem)
            .filter(WorkItem.request_id == request_id)
            .order_by(WorkItem.created_at, WorkItem.work_item_id)
            .all()
        )

    def add_task_revision(self, record: TaskRevision) -> TaskRevision:
        return self._add(record)

    def get_task_revision(self, task_revision_id: UUID) -> TaskRevision | None:
        return self.db.get(TaskRevision, task_revision_id)

    def list_task_revisions(self, work_item_id: UUID) -> list[TaskRevision]:
        return (
            self.db.query(TaskRevision)
            .filter(TaskRevision.work_item_id == work_item_id)
            .order_by(TaskRevision.revision_number)
            .all()
        )

    def add_task_dependency(self, record: TaskDependency) -> TaskDependency:
        return self._add(record)

    def list_task_dependencies(self, request_id: UUID) -> list[TaskDependency]:
        return (
            self.db.query(TaskDependency)
            .filter(TaskDependency.request_id == request_id)
            .order_by(TaskDependency.created_at, TaskDependency.dependency_id)
            .all()
        )

    def add_execution_cycle(self, record: ExecutionCycle) -> ExecutionCycle:
        return self._add(record)

    def get_execution_cycle(self, cycle_id: UUID) -> ExecutionCycle | None:
        return self.db.get(ExecutionCycle, cycle_id)

    def list_execution_cycles(self, request_id: UUID) -> list[ExecutionCycle]:
        return (
            self.db.query(ExecutionCycle)
            .filter(ExecutionCycle.request_id == request_id)
            .order_by(ExecutionCycle.cycle_number)
            .all()
        )

    # Versioned agent/model identity. These are records, not allocation logic.
    def add_agent_definition(self, record: AgentDefinition) -> AgentDefinition:
        return self._add(record)

    def get_agent_definition(self, agent_definition_id: UUID) -> AgentDefinition | None:
        return self.db.get(AgentDefinition, agent_definition_id)

    def find_agent_definition(
        self, profile_scope_id: str, role_key: str, definition_version: str
    ) -> AgentDefinition | None:
        return (
            self.db.query(AgentDefinition)
            .filter(
                AgentDefinition.profile_scope_id == profile_scope_id,
                AgentDefinition.role_key == role_key,
                AgentDefinition.definition_version == definition_version,
            )
            .one_or_none()
        )

    def add_model_configuration(self, record: ModelConfiguration) -> ModelConfiguration:
        return self._add(record)

    def get_model_configuration(
        self, model_configuration_id: UUID
    ) -> ModelConfiguration | None:
        return self.db.get(ModelConfiguration, model_configuration_id)

    def find_model_configuration(
        self, profile_scope_id: str, configuration_fingerprint: str
    ) -> ModelConfiguration | None:
        return (
            self.db.query(ModelConfiguration)
            .filter(
                ModelConfiguration.profile_scope_id == profile_scope_id,
                ModelConfiguration.configuration_fingerprint == configuration_fingerprint,
            )
            .one_or_none()
        )

    # Execution records. Lease/fencing policy lives in the Stage 3B lease
    # service; these helpers provide the row locks and counters it needs.
    def add_agent_run(self, record: AgentRun) -> AgentRun:
        return self._add(record)

    def get_agent_run(self, agent_run_id: UUID) -> AgentRun | None:
        return self.db.get(AgentRun, agent_run_id)

    def lock_agent_run(self, agent_run_id: UUID) -> AgentRun | None:
        """Return the Agent Run while holding its row lock.

        Acquisition, renewal, release and authority validation all lock the
        run before its lease.  Consistent ordering keeps the snapshot fields on
        the run from racing with the authoritative lease row.
        """

        return (
            self.db.query(AgentRun)
            .filter(AgentRun.agent_run_id == agent_run_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    def list_agent_runs(self, work_item_id: UUID) -> list[AgentRun]:
        return (
            self.db.query(AgentRun)
            .filter(AgentRun.work_item_id == work_item_id)
            .order_by(AgentRun.created_at, AgentRun.agent_run_id)
            .all()
        )

    def add_model_segment(self, record: ModelSegment) -> ModelSegment:
        return self._add(record)

    def get_model_segment(self, model_segment_id: UUID) -> ModelSegment | None:
        return self.db.get(ModelSegment, model_segment_id)

    def list_model_segments(self, agent_run_id: UUID) -> list[ModelSegment]:
        return (
            self.db.query(ModelSegment)
            .filter(ModelSegment.agent_run_id == agent_run_id)
            .order_by(ModelSegment.segment_number)
            .all()
        )

    def add_action(self, record: Action) -> Action:
        return self._add(record)

    def get_action(self, action_id: UUID) -> Action | None:
        return self.db.get(Action, action_id)

    def find_action_by_logical_key(
        self, request_id: UUID, logical_key: str
    ) -> Action | None:
        """Resolve the logical action identity within one request.

        ``(request_id, logical_key)`` is the database uniqueness scope for
        logical Actions.  Duplicate creation uses this lookup before inserting
        and again after a concurrent unique violation.
        """

        return (
            self.db.query(Action)
            .filter(
                Action.request_id == request_id,
                Action.logical_key == logical_key,
            )
            .one_or_none()
        )

    def lock_action(self, action_id: UUID) -> Action | None:
        """Return the action while holding its row lock.

        The Action row is the serialisation point for attempt allocation and
        lifecycle transitions.  Callers must lock it before reading or changing
        attempt state so concurrent transitions observe committed state.
        """

        return (
            self.db.query(Action)
            .filter(Action.action_id == action_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    def add_action_attempt(self, record: ActionAttempt) -> ActionAttempt:
        return self._add(record)

    def get_action_attempt(
        self, action_attempt_id: UUID
    ) -> ActionAttempt | None:
        return self.db.get(ActionAttempt, action_attempt_id)

    def lock_action_attempt(
        self, action_attempt_id: UUID
    ) -> ActionAttempt | None:
        """Return the attempt while holding its row lock."""

        return (
            self.db.query(ActionAttempt)
            .filter(ActionAttempt.action_attempt_id == action_attempt_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    def list_action_attempts(self, action_id: UUID) -> list[ActionAttempt]:
        return (
            self.db.query(ActionAttempt)
            .filter(ActionAttempt.action_id == action_id)
            .order_by(ActionAttempt.attempt_number)
            .all()
        )

    def get_latest_action_attempt(
        self, action_id: UUID
    ) -> ActionAttempt | None:
        return (
            self.db.query(ActionAttempt)
            .filter(ActionAttempt.action_id == action_id)
            .order_by(ActionAttempt.attempt_number.desc())
            .first()
        )

    # Execution leases. The lease service owns the transaction and policy;
    # these helpers only lock, read and persist rows.
    def database_now(self) -> "datetime":
        """Return PostgreSQL's clock for expiry decisions."""

        return self.db.execute(select(func.now())).scalar_one()

    def ensure_lease_domain(self, workspace_key: str) -> None:
        """Create the workspace fencing counter at zero if absent.

        ``ON CONFLICT DO NOTHING`` makes first creation race-safe; the caller
        still needs :meth:`lock_lease_domain` before allocating a token.
        """

        statement = (
            postgresql_insert(ExecutionLeaseDomain)
            .values(workspace_key=workspace_key, last_fencing_token=0)
            .on_conflict_do_nothing(
                index_elements=[ExecutionLeaseDomain.workspace_key]
            )
        )
        self.db.execute(statement)

    def lock_lease_domain(
        self, workspace_key: str
    ) -> ExecutionLeaseDomain | None:
        """Return the workspace counter while holding its row lock."""

        return (
            self.db.query(ExecutionLeaseDomain)
            .filter(ExecutionLeaseDomain.workspace_key == workspace_key)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    def add_execution_lease(self, record: ExecutionLease) -> ExecutionLease:
        return self._add(record)

    def get_execution_lease(
        self, lease_id: UUID
    ) -> ExecutionLease | None:
        return self.db.get(ExecutionLease, lease_id)

    def lock_execution_lease(
        self, lease_id: UUID
    ) -> ExecutionLease | None:
        """Return the lease while holding its row lock."""

        return (
            self.db.query(ExecutionLease)
            .filter(ExecutionLease.lease_id == lease_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    def lock_valid_execution_lease(
        self, lease_id: UUID
    ) -> ExecutionLease | None:
        """Lock a lease only if it is active and unexpired by database time."""

        return (
            self.db.query(ExecutionLease)
            .filter(
                ExecutionLease.lease_id == lease_id,
                ExecutionLease.status == "active",
                ExecutionLease.expires_at > func.now(),
            )
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    def find_active_execution_lease_for_run(
        self, agent_run_id: UUID
    ) -> ExecutionLease | None:
        """Return the run's active lease row, including an expired one.

        The caller holds the Agent Run row lock and decides whether the row is
        still valid using database time.
        """

        return (
            self.db.query(ExecutionLease)
            .filter(
                ExecutionLease.agent_run_id == agent_run_id,
                ExecutionLease.status == "active",
            )
            .populate_existing()
            .one_or_none()
        )

    def list_unexpired_execution_leases(
        self, workspace_key: str
    ) -> list[ExecutionLease]:
        """Return active leases in a workspace that have not expired."""

        return (
            self.db.query(ExecutionLease)
            .filter(
                ExecutionLease.workspace_key == workspace_key,
                ExecutionLease.status == "active",
                ExecutionLease.expires_at > func.now(),
            )
            .order_by(ExecutionLease.fencing_token)
            .all()
        )

    def list_expired_active_execution_leases(
        self, workspace_key: str
    ) -> list[ExecutionLease]:
        """Return active rows whose expiry has passed, for lazy supersession."""

        return (
            self.db.query(ExecutionLease)
            .filter(
                ExecutionLease.workspace_key == workspace_key,
                ExecutionLease.status == "active",
                ExecutionLease.expires_at <= func.now(),
            )
            .order_by(ExecutionLease.fencing_token)
            .all()
        )

    # Resource and producer records. No forecasting or trust assignment here.
    def add_resource_pool(self, record: ResourcePool) -> ResourcePool:
        return self._add(record)

    def get_resource_pool(self, resource_pool_id: UUID) -> ResourcePool | None:
        return self.db.get(ResourcePool, resource_pool_id)

    def list_resource_pools(self, profile_scope_id: str) -> list[ResourcePool]:
        return (
            self.db.query(ResourcePool)
            .filter(ResourcePool.profile_scope_id == profile_scope_id)
            .order_by(ResourcePool.pool_key)
            .all()
        )

    def add_model_resource_pool(self, record: ModelResourcePool) -> ModelResourcePool:
        return self._add(record)

    def add_resource_reservation(self, record: ResourceReservation) -> ResourceReservation:
        return self._add(record)

    def add_producer(self, record: ProducerRegistry) -> ProducerRegistry:
        return self._add(record)

    def get_producer(self, producer_id: UUID) -> ProducerRegistry | None:
        return self.db.get(ProducerRegistry, producer_id)

    def add_producer_instance(
        self, record: ProducerInstance
    ) -> ProducerInstance:
        return self._add(record)

    def get_producer_instance(
        self,
        producer_id: UUID,
        producer_instance_key: str,
    ) -> ProducerInstance | None:
        """Resolve an instance within its registered producer only.

        Scoping the lookup by ``producer_id`` prevents a caller from selecting
        another producer's installation merely by knowing its instance key.
        """

        return (
            self.db.query(ProducerInstance)
            .filter(
                ProducerInstance.producer_id == producer_id,
                ProducerInstance.producer_instance_key
                == producer_instance_key,
            )
            .one_or_none()
        )

    def add_producer_permission(
        self, record: ProducerEventPermission
    ) -> ProducerEventPermission:
        return self._add(record)

    def list_producer_permissions(
        self, producer_id: UUID
    ) -> list[ProducerEventPermission]:
        return (
            self.db.query(ProducerEventPermission)
            .filter(ProducerEventPermission.producer_id == producer_id)
            .order_by(ProducerEventPermission.event_type_prefix)
            .all()
        )

    def add_model_tier_assessment(
        self, record: ModelTierAssessment
    ) -> ModelTierAssessment:
        return self._add(record)

    # Event writes. All callers must be the trusted Recorder; the repository
    # does not allocate sequences, compute hashes or decide idempotency.
    def get_event(self, event_id: UUID) -> LedgerEvent | None:
        return self.db.get(LedgerEvent, event_id)

    def find_event_by_idempotency(
        self,
        stream_id: str,
        producer_id: UUID,
        producer_instance_key: str,
        idempotency_key: str,
    ) -> LedgerEvent | None:
        """Resolve an event by the database idempotency uniqueness scope."""

        return (
            self.db.query(LedgerEvent)
            .filter(
                LedgerEvent.stream_id == stream_id,
                LedgerEvent.producer_id == producer_id,
                LedgerEvent.producer_instance_key == producer_instance_key,
                LedgerEvent.idempotency_key == idempotency_key,
            )
            .one_or_none()
        )

    def add_event(self, record: LedgerEvent) -> LedgerEvent:
        return self._add(record)

    def list_events_after(
        self,
        stream_id: str,
        after_sequence: int,
        limit: int = 500,
    ) -> list[LedgerEvent]:
        """Return committed events after a stream position, in sequence order.

        ``stream_seq`` is the authoritative event-stream position defined by the
        existing schema.  Consumers resume forward from the last sequence they
        processed rather than relying on notification order or delivery.
        """

        return (
            self.db.query(LedgerEvent)
            .filter(
                LedgerEvent.stream_id == stream_id,
                LedgerEvent.stream_seq > after_sequence,
            )
            .order_by(LedgerEvent.stream_seq)
            .limit(limit)
            .all()
        )

    def get_stream_counter(self, stream_id: str) -> EventStreamCounter | None:
        return self.db.get(EventStreamCounter, stream_id)

    def ensure_stream_counter(self, stream_id: str) -> None:
        """Create the stream counter at sequence zero if it does not exist.

        ``ON CONFLICT DO NOTHING`` makes first counter creation safe when
        multiple appends race on a new stream.  The caller still needs the
        row lock from :meth:`lock_stream_counter` before allocating a sequence.
        """

        statement = (
            postgresql_insert(EventStreamCounter)
            .values(
                stream_id=stream_id,
                last_committed_sequence=0,
                last_event_hash=None,
            )
            .on_conflict_do_nothing(
                index_elements=[EventStreamCounter.stream_id]
            )
        )
        self.db.execute(statement)

    def lock_stream_counter(
        self, stream_id: str
    ) -> EventStreamCounter | None:
        """Return the stream counter while holding its row lock.

        The ``FOR UPDATE`` lock serialises sequence allocation within one
        stream and, because PostgreSQL waits on the lock instead of failing,
        makes a concurrent allocator read the latest committed sequence and
        hash after the previous append commits.  Different streams use
        different rows and therefore do not block one another.
        """

        return (
            self.db.query(EventStreamCounter)
            .filter(EventStreamCounter.stream_id == stream_id)
            .populate_existing()
            .with_for_update()
            .one_or_none()
        )

    def advance_stream_counter(
        self,
        counter: EventStreamCounter,
        committed_sequence: int,
        event_hash: bytes,
    ) -> EventStreamCounter:
        counter.last_committed_sequence = committed_sequence
        counter.last_event_hash = event_hash
        self.db.flush()
        return counter
