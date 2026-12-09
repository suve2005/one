"""Database models package."""

from app.database import session as _database_session
from app.models.engine import (
    AgentEngineAssignment,
    EngineProfile,
    ProjectEngineConfig,
    ProviderCredential,
)
from app.models.library import LibrarySync
from app.models.project import (
    CloneJob,
    GitHubConnection,
    Project,
    User,
)
from app.models.selections import (
    ProjectAgentSelection,
    ProjectConfiguration,
    ProjectSkillSelection,
)

__all__ = [
    "User",
    "GitHubConnection",
    "Project",
    "CloneJob",
    "LibrarySync",
    "ProjectConfiguration",
    "ProjectAgentSelection",
    "ProjectSkillSelection",
    "ProviderCredential",
    "EngineProfile",
    "ProjectEngineConfig",
    "AgentEngineAssignment",
]

# The Vash ledger is PostgreSQL-only: it relies on a dedicated schema, JSONB,
# UUID-backed references and PostgreSQL check/index expressions. Register its
# models only when the active application engine is PostgreSQL so the legacy
# SQLite unit suite can continue importing the normal application models.
if _database_session.engine.url.get_backend_name() == "postgresql":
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

    __all__ += [
        "WorkRequest",
        "WorkItem",
        "TaskRevision",
        "TaskDependency",
        "ExecutionCycle",
        "AgentDefinition",
        "ModelConfiguration",
        "AgentRun",
        "ModelSegment",
        "WorkItemLease",
        "Action",
        "ActionAttempt",
        "ProducerRegistry",
        "ProducerInstance",
        "ProducerEventPermission",
        "ResourcePool",
        "ModelResourcePool",
        "ResourceReservation",
        "EventStreamCounter",
        "LedgerEvent",
        "ModelTierAssessment",
    ]
