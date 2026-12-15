"""Compatibility facade for the Vash core work and execution models.

The model classes now live in :mod:`app.models.vash_structure` (core
structure records) and :mod:`app.models.vash_execution` (execution and
lease records). This module re-exports them so existing import paths keep
working.

Model identity, table names, schemas, constraints and relationships are
unchanged; only the module layout changed.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.database.session import Base

from app.models.vash_execution import (
    Action,
    ActionAttempt,
    ExecutionLease,
    ExecutionLeaseDomain,
    WorkItemLease,
)
from app.models.vash_structure import (
    SCHEMA,
    JSON_ARRAY_DEFAULT,
    JSON_OBJECT_DEFAULT,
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
