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
# and PostgreSQL check expressions.  Registering those tables against the
# SQLite in-memory metadata used by the legacy unit suite would break that
# suite's ``create_all`` calls, so registration is limited to PostgreSQL.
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
    ]
