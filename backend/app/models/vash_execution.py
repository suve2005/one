"""SQLAlchemy models for the Vash execution and lease records.

These models mirror the Stage 1 ``vash`` schema plus the Stage 3 execution
lease tables.  They describe persisted records only; lifecycle behaviour
lives in the Vash services.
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


SCHEMA = "vash"
JSON_ARRAY_DEFAULT = text("'[]'::jsonb")
JSON_OBJECT_DEFAULT = text("'{}'::jsonb")

class WorkItemLease(Base):
    """Legacy one-row-per-work-item lease placeholder.

    Stage 3B's execution leases live in :class:`ExecutionLease`; this table
    keeps its Stage 1 shape and is not used by the lease service.
    """

    __tablename__ = "work_item_leases"
    __table_args__ = (
        CheckConstraint(
            "fencing_token >= 0",
            name="ck_vash_work_item_leases_fencing_token",
        ),
        {"schema": SCHEMA},
    )

    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_work_item_leases_work_item",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )
    current_agent_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.agent_runs.agent_run_id",
            name="fk_vash_work_item_leases_current_agent_run",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    owner_key = Column(Text, nullable=True)
    fencing_token = Column(
        BigInteger,
        nullable=False,
        server_default=text("0"),
    )
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ExecutionLeaseDomain(Base):
    """Monotonic fencing-token counter for one workspace.

    One row per normalized workspace.  Acquisition locks the row before
    allocating a token, which serialises competing acquisitions inside that
    workspace without a global lock across unrelated workspaces.
    """

    __tablename__ = "execution_lease_domains"
    __table_args__ = (
        CheckConstraint(
            "last_fencing_token >= 0",
            name="ck_vash_execution_lease_domains_token",
        ),
        {"schema": SCHEMA},
    )

    workspace_key = Column(Text, primary_key=True)
    last_fencing_token = Column(
        BigInteger,
        nullable=False,
        server_default=text("0"),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ExecutionLease(Base):
    """Temporary execution authority granted to one Agent Run.

    A lease records which run may perform work in which workspace and write
    scope.  ``status = 'active'`` plus ``expires_at > now()`` is the only
    condition that authorizes writes.  Released and expired rows are kept as
    history; a takeover inserts a new row with a higher fencing token.
    """

    __tablename__ = "execution_leases"
    __table_args__ = (
        CheckConstraint(
            "lease_mode IN ('write', 'read', 'verification')",
            name="ck_vash_execution_leases_mode",
        ),
        CheckConstraint(
            "status IN ('active', 'released')",
            name="ck_vash_execution_leases_status",
        ),
        CheckConstraint(
            "fencing_token >= 0",
            name="ck_vash_execution_leases_fencing_token",
        ),
        CheckConstraint(
            "jsonb_typeof(write_scope) = 'object'",
            name="ck_vash_execution_leases_write_scope_object",
        ),
        Index(
            "ix_vash_execution_leases_workspace_status",
            "workspace_key",
            "status",
        ),
        Index(
            "ix_vash_execution_leases_request",
            "request_id",
        ),
        Index(
            "uq_vash_execution_leases_active_agent_run",
            "agent_run_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        {"schema": SCHEMA},
    )

    lease_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    workspace_key = Column(
        Text,
        ForeignKey(
            "vash.execution_lease_domains.workspace_key",
            name="fk_vash_execution_leases_domain",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    agent_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.agent_runs.agent_run_id",
            name="fk_vash_execution_leases_agent_run",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_execution_leases_work_item",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_requests.request_id",
            name="fk_vash_execution_leases_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    lease_mode = Column(Text, nullable=False)
    write_scope = Column(
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )
    fencing_token = Column(BigInteger, nullable=False)
    status = Column(Text, nullable=False, server_default=text("'active'"))
    acquired_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at = Column(DateTime(timezone=True), nullable=False)
    released_at = Column(DateTime(timezone=True), nullable=True)
    release_reason = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class Action(Base):
    """A logical operation whose retries are separate action attempts."""

    __tablename__ = "actions"
    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "logical_key",
            name="uq_vash_actions_request_logical_key",
        ),
        CheckConstraint(
            "action_kind IN ('model_call', 'tool_call', 'filesystem_write', "
            "'command', 'test', 'provider_request', 'handoff', 'other')",
            name="ck_vash_actions_kind",
        ),
        CheckConstraint(
            "effect_type IN ('none', 'read', 'write', "
            "'external_side_effect', 'unknown')",
            name="ck_vash_actions_effect_type",
        ),
        CheckConstraint(
            "idempotency_semantics IN ('safe', 'keyed', "
            "'reconcile_before_retry', 'never_auto_retry', 'unknown')",
            name="ck_vash_actions_idempotency_semantics",
        ),
        CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', "
            "'outcome_unknown', 'cancelled_confirmed', 'abandoned')",
            name="ck_vash_actions_status",
        ),
        CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name="ck_vash_actions_metadata_object",
        ),
        Index(
            "ix_vash_actions_work_item_created",
            "work_item_id",
            "created_at",
        ),
        Index(
            "ix_vash_actions_model_segment_created",
            "model_segment_id",
            "created_at",
        ),
        {"schema": SCHEMA},
    )

    action_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_requests.request_id",
            name="fk_vash_actions_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_actions_work_item",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    task_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.task_revisions.task_revision_id",
            name="fk_vash_actions_task_revision",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    agent_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.agent_runs.agent_run_id",
            name="fk_vash_actions_agent_run",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    model_segment_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.model_segments.model_segment_id",
            name="fk_vash_actions_model_segment",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    action_kind = Column(Text, nullable=False)
    effect_type = Column(Text, nullable=False)
    idempotency_semantics = Column(Text, nullable=False)
    logical_key = Column(Text, nullable=False)
    status = Column(Text, nullable=False, server_default=text("'pending'"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    completed_at = Column(DateTime(timezone=True), nullable=True)
    action_metadata = Column(
        "metadata",
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )


class ActionAttempt(Base):
    """One physical execution attempt of a logical action."""

    __tablename__ = "action_attempts"
    __table_args__ = (
        UniqueConstraint(
            "action_id",
            "attempt_number",
            name="uq_vash_action_attempts_action_attempt",
        ),
        CheckConstraint(
            "attempt_number > 0",
            name="ck_vash_action_attempts_attempt_number",
        ),
        CheckConstraint(
            "attempt_status IN ('requested', 'running', 'succeeded', 'failed', "
            "'outcome_unknown', 'cancelled_confirmed')",
            name="ck_vash_action_attempts_status",
        ),
        CheckConstraint(
            "(latency_ms IS NULL OR latency_ms >= 0) "
            "AND (input_tokens IS NULL OR input_tokens >= 0) "
            "AND (output_tokens IS NULL OR output_tokens >= 0)",
            name="ck_vash_action_attempts_token_nonnegative",
        ),
        CheckConstraint(
            "quota_units IS NULL OR quota_units >= 0",
            name="ck_vash_action_attempts_quota_nonnegative",
        ),
        CheckConstraint(
            "usage_completeness IN ('complete', 'partial', 'unavailable', "
            "'unknown')",
            name="ck_vash_action_attempts_usage_completeness",
        ),
        Index(
            "ix_vash_action_attempts_status_created",
            "attempt_status",
            "created_at",
        ),
        Index(
            "ix_vash_action_attempts_provider_request",
            "provider_request_id",
            postgresql_where=text("provider_request_id IS NOT NULL"),
        ),
        {"schema": SCHEMA},
    )

    action_attempt_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    action_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.actions.action_id",
            name="fk_vash_action_attempts_action",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    attempt_number = Column(Integer, nullable=False)
    attempt_status = Column(Text, nullable=False)
    requested_model_configuration_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.model_configurations.model_configuration_id",
            name="fk_vash_action_attempts_requested_model_configuration",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    actual_model_configuration_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.model_configurations.model_configuration_id",
            name="fk_vash_action_attempts_actual_model_configuration",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    provider_request_id = Column(Text, nullable=True)
    tool_name = Column(Text, nullable=True)
    idempotency_key = Column(Text, nullable=True)
    fencing_token = Column(BigInteger, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    latency_ms = Column(BigInteger, nullable=True)
    input_tokens = Column(BigInteger, nullable=True)
    output_tokens = Column(BigInteger, nullable=True)
    quota_units = Column(Numeric(20, 6), nullable=True)
    usage_completeness = Column(
        Text,
        nullable=False,
        server_default=text("'unknown'"),
    )
    error_class = Column(Text, nullable=True)
    error_code = Column(Text, nullable=True)
    error_summary = Column(Text, nullable=True)
    retry_after = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
