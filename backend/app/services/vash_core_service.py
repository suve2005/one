"""Thin application service for Stage 1 Vash persistence queries.

This service exposes persisted state to backend callers. It does not plan,
allocate, schedule, assign models, run agents, ingest events or implement any
owner-defined deterministic algorithm.
"""

from uuid import UUID

from sqlalchemy.orm import Session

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
    WorkRequest,
)
from app.models.vash_foundation import (
    ModelResourcePool,
    ModelTierAssessment,
    ProducerEventPermission,
    ProducerRegistry,
    ResourcePool,
    ResourceReservation,
)
from app.repositories.vash import VashRepository


class VashCoreService:
    def __init__(self, db: Session) -> None:
        self.repository = VashRepository(db)


    # Persistence operations only. The caller controls transaction commit or
    # rollback; these methods do not add workflow semantics.
    def create_request(self, record: WorkRequest) -> WorkRequest:
        return self.repository.add_work_request(record)

    def create_work_item(self, record: WorkItem) -> WorkItem:
        return self.repository.add_work_item(record)

    def create_task_revision(self, record: TaskRevision) -> TaskRevision:
        return self.repository.add_task_revision(record)

    def create_task_dependency(self, record: TaskDependency) -> TaskDependency:
        return self.repository.add_task_dependency(record)

    def create_execution_cycle(self, record: ExecutionCycle) -> ExecutionCycle:
        return self.repository.add_execution_cycle(record)

    def create_agent_definition(self, record: AgentDefinition) -> AgentDefinition:
        return self.repository.add_agent_definition(record)

    def create_model_configuration(self, record: ModelConfiguration) -> ModelConfiguration:
        return self.repository.add_model_configuration(record)

    def create_agent_run(self, record: AgentRun) -> AgentRun:
        return self.repository.add_agent_run(record)

    def create_model_segment(self, record: ModelSegment) -> ModelSegment:
        return self.repository.add_model_segment(record)

    def create_action(self, record: Action) -> Action:
        return self.repository.add_action(record)

    def create_action_attempt(self, record: ActionAttempt) -> ActionAttempt:
        return self.repository.add_action_attempt(record)

    def create_resource_pool(self, record: ResourcePool) -> ResourcePool:
        return self.repository.add_resource_pool(record)

    def create_model_resource_pool(self, record: ModelResourcePool) -> ModelResourcePool:
        return self.repository.add_model_resource_pool(record)

    def create_resource_reservation(self, record: ResourceReservation) -> ResourceReservation:
        return self.repository.add_resource_reservation(record)

    def create_producer(self, record: ProducerRegistry) -> ProducerRegistry:
        return self.repository.add_producer(record)

    def create_producer_permission(
        self, record: ProducerEventPermission
    ) -> ProducerEventPermission:
        return self.repository.add_producer_permission(record)

    def create_model_tier_assessment(
        self, record: ModelTierAssessment
    ) -> ModelTierAssessment:
        return self.repository.add_model_tier_assessment(record)

    def get_request(self, request_id: UUID) -> WorkRequest | None:
        return self.repository.get_work_request(request_id)

    def list_project_requests(self, project_id: UUID) -> list[WorkRequest]:
        return self.repository.list_work_requests(project_id)

    def get_work_item(self, work_item_id: UUID) -> WorkItem | None:
        return self.repository.get_work_item(work_item_id)

    def list_request_work_items(self, request_id: UUID) -> list[WorkItem]:
        return self.repository.list_work_items(request_id)

    def get_task_revision(self, task_revision_id: UUID) -> TaskRevision | None:
        return self.repository.get_task_revision(task_revision_id)

    def get_agent_definition(self, agent_definition_id: UUID) -> AgentDefinition | None:
        return self.repository.get_agent_definition(agent_definition_id)

    def get_model_configuration(
        self, model_configuration_id: UUID
    ) -> ModelConfiguration | None:
        return self.repository.get_model_configuration(model_configuration_id)

    def list_agent_runs(self, work_item_id: UUID) -> list[AgentRun]:
        return self.repository.list_agent_runs(work_item_id)

    def list_resource_pools(self, profile_scope_id: str) -> list[ResourcePool]:
        return self.repository.list_resource_pools(profile_scope_id)
