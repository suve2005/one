"""SQLAlchemy models for the Vash core work and execution ledger.

These models mirror the Stage 1A ``vash`` schema.  They describe persisted
records only; lease, scheduling, event-ingestion and lifecycle behaviour live
outside this module.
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


class WorkRequest(Base):
    """A goal or work request that owns a Vash ledger."""

    __tablename__ = "work_requests"
    __table_args__ = (
        CheckConstraint(
            "input_mode IN ('provided_plan', 'outcome', 'hybrid')",
            name="ck_vash_work_requests_input_mode",
        ),
        CheckConstraint(
            "current_plan_version > 0",
            name="ck_vash_work_requests_plan_version",
        ),
        CheckConstraint(
            "global_learning_policy IN ('pending', 'allowed', 'excluded')",
            name="ck_vash_work_requests_learning_policy",
        ),
        Index(
            "ix_vash_work_requests_project_status_updated",
            "project_id",
            "status",
            "updated_at",
        ),
        Index(
            "ix_vash_work_requests_profile_created",
            "profile_scope_id",
            "created_at",
        ),
        {"schema": SCHEMA},
    )

    request_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    profile_scope_id = Column(Text, nullable=False)
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "projects.id",
            name="fk_vash_work_requests_project",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    user_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "users.id",
            name="fk_vash_work_requests_user",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    title = Column(Text, nullable=False)
    original_request = Column(Text, nullable=False)
    input_mode = Column(Text, nullable=False)
    status = Column(Text, nullable=False, server_default=text("'created'"))
    current_plan_version = Column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    global_learning_policy = Column(
        Text,
        nullable=False,
        server_default=text("'pending'"),
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    completed_at = Column(DateTime(timezone=True), nullable=True)


class WorkItem(Base):
    """A task, subtask or milestone within a work request."""

    __tablename__ = "work_items"
    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "stable_key",
            name="uq_vash_work_items_request_stable_key",
        ),
        CheckConstraint(
            "item_type IN ('task', 'subtask', 'milestone')",
            name="ck_vash_work_items_item_type",
        ),
        CheckConstraint(
            "current_plan_version > 0",
            name="ck_vash_work_items_plan_version",
        ),
        CheckConstraint(
            "jsonb_typeof(acceptance_criteria) = 'array'",
            name="ck_vash_work_items_acceptance_array",
        ),
        CheckConstraint(
            "b_task_expected_tokens IS NULL OR b_task_expected_tokens >= 0",
            name="ck_vash_work_items_expected_tokens",
        ),
        CheckConstraint(
            "b_task_safety_margin_tokens IS NULL "
            "OR b_task_safety_margin_tokens >= 0",
            name="ck_vash_work_items_safety_margin_tokens",
        ),
        CheckConstraint(
            "b_task_planning_budget_tokens IS NULL "
            "OR b_task_planning_budget_tokens >= 0",
            name="ck_vash_work_items_planning_budget_tokens",
        ),
        CheckConstraint(
            "b_task_planning_budget_tokens IS NULL "
            "OR b_task_expected_tokens IS NULL "
            "OR b_task_planning_budget_tokens >= b_task_expected_tokens",
            name="ck_vash_work_items_budget_expected",
        ),
        CheckConstraint(
            "w_confidence IS NULL "
            "OR (w_confidence >= 0 AND w_confidence <= 1)",
            name="ck_vash_work_items_w_confidence",
        ),
        Index(
            "ix_vash_work_items_request_status",
            "request_id",
            "status",
        ),
        Index(
            "ix_vash_work_items_project_category_complexity",
            "project_id",
            "category",
            "complexity_band",
        ),
        Index(
            "ix_vash_work_items_parent",
            "parent_work_item_id",
        ),
        {"schema": SCHEMA},
    )

    work_item_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_requests.request_id",
            name="fk_vash_work_items_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    project_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "projects.id",
            name="fk_vash_work_items_project",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    parent_work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_work_items_parent",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    stable_key = Column(Text, nullable=False)
    title = Column(Text, nullable=False)
    description = Column(Text, nullable=False, server_default=text("''"))
    item_type = Column(
        Text,
        nullable=False,
        server_default=text("'task'"),
    )
    status = Column(Text, nullable=False, server_default=text("'planned'"))
    category = Column(
        Text,
        nullable=False,
        server_default=text("'unclassified'"),
    )
    complexity_band = Column(
        Text,
        nullable=False,
        server_default=text("'unknown'"),
    )
    risk_level = Column(
        Text,
        nullable=False,
        server_default=text("'unknown'"),
    )
    uncertainty_level = Column(
        Text,
        nullable=False,
        server_default=text("'unknown'"),
    )
    acceptance_criteria = Column(
        JSONB,
        nullable=False,
        server_default=JSON_ARRAY_DEFAULT,
    )
    current_plan_version = Column(
        Integer,
        nullable=False,
        server_default=text("1"),
    )
    b_task_expected_tokens = Column(BigInteger, nullable=True)
    b_task_safety_margin_tokens = Column(BigInteger, nullable=True)
    b_task_planning_budget_tokens = Column(BigInteger, nullable=True)
    b_budget_policy_version = Column(Text, nullable=True)
    b_token_convention = Column(Text, nullable=True)
    b_prediction_version = Column(Text, nullable=True)
    w_estimate = Column(Numeric(14, 4), nullable=True)
    w_unit = Column(Text, nullable=True)
    w_method = Column(Text, nullable=True)
    w_confidence = Column(Numeric(5, 4), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    current_task_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.task_revisions.task_revision_id",
            name="fk_vash_work_items_current_task_revision",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
    )


class TaskRevision(Base):
    """An immutable snapshot of a work item's scope and acceptance contract."""

    __tablename__ = "task_revisions"
    __table_args__ = (
        UniqueConstraint(
            "work_item_id",
            "revision_number",
            name="uq_vash_task_revisions_work_item_revision",
        ),
        UniqueConstraint(
            "work_item_id",
            "scope_fingerprint",
            name="uq_vash_task_revisions_work_item_fingerprint",
        ),
        CheckConstraint(
            "revision_number > 0",
            name="ck_vash_task_revisions_revision_number",
        ),
        CheckConstraint(
            "plan_version > 0",
            name="ck_vash_task_revisions_plan_version",
        ),
        CheckConstraint(
            "jsonb_typeof(acceptance_criteria_snapshot) = 'array'",
            name="ck_vash_task_revisions_acceptance_array",
        ),
        CheckConstraint(
            "jsonb_typeof(task_difficulty_snapshot) = 'object'",
            name="ck_vash_task_revisions_difficulty_object",
        ),
        {"schema": SCHEMA},
    )

    task_revision_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_task_revisions_work_item",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    revision_number = Column(Integer, nullable=False)
    plan_version = Column(Integer, nullable=False)
    title_snapshot = Column(Text, nullable=False)
    description_snapshot = Column(
        Text,
        nullable=False,
        server_default=text("''"),
    )
    acceptance_criteria_snapshot = Column(
        JSONB,
        nullable=False,
        server_default=JSON_ARRAY_DEFAULT,
    )
    category_snapshot = Column(Text, nullable=False)
    complexity_snapshot = Column(Text, nullable=False)
    risk_snapshot = Column(Text, nullable=False)
    task_difficulty_snapshot = Column(
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )
    scope_fingerprint = Column(Text, nullable=False)
    change_reason = Column(Text, nullable=True)
    created_by = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class TaskDependency(Base):
    """A directed dependency between two work items."""

    __tablename__ = "task_dependencies"
    __table_args__ = (
        UniqueConstraint(
            "predecessor_work_item_id",
            "successor_work_item_id",
            name="uq_vash_task_dependencies_predecessor_successor",
        ),
        CheckConstraint(
            "predecessor_work_item_id <> successor_work_item_id",
            name="ck_vash_task_dependencies_no_self",
        ),
        CheckConstraint(
            "dependency_type IN ('blocks', 'soft', 'interface_required')",
            name="ck_vash_task_dependencies_type",
        ),
        Index(
            "ix_vash_task_dependencies_successor",
            "successor_work_item_id",
        ),
        {"schema": SCHEMA},
    )

    dependency_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_requests.request_id",
            name="fk_vash_task_dependencies_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    predecessor_work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_task_dependencies_predecessor",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    successor_work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_task_dependencies_successor",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    dependency_type = Column(
        Text,
        nullable=False,
        server_default=text("'blocks'"),
    )
    required_output = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ExecutionCycle(Base):
    """A bounded execution pass within a work request."""

    __tablename__ = "execution_cycles"
    __table_args__ = (
        UniqueConstraint(
            "request_id",
            "cycle_number",
            name="uq_vash_execution_cycles_request_cycle",
        ),
        CheckConstraint(
            "cycle_number > 0",
            name="ck_vash_execution_cycles_cycle_number",
        ),
        CheckConstraint(
            "cycle_type IN ('plan', 'build', 'test', 'fix', 'review', "
            "'integration', 'add', 'release', 'other')",
            name="ck_vash_execution_cycles_type",
        ),
        Index(
            "ix_vash_execution_cycles_request_status",
            "request_id",
            "status",
        ),
        {"schema": SCHEMA},
    )

    cycle_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_requests.request_id",
            name="fk_vash_execution_cycles_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    cycle_number = Column(Integer, nullable=False)
    cycle_type = Column(Text, nullable=False)
    status = Column(Text, nullable=False, server_default=text("'planned'"))
    plan_version = Column(Integer, nullable=False, server_default=text("1"))
    purpose = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class AgentDefinition(Base):
    """A versioned agent identity used by Vash execution records."""

    __tablename__ = "agent_definitions"
    __table_args__ = (
        UniqueConstraint(
            "profile_scope_id",
            "role_key",
            "definition_version",
            name="uq_vash_agent_definitions_scope_role_version",
        ),
        CheckConstraint(
            "jsonb_typeof(eligible_model_rules) = 'object'",
            name="ck_vash_agent_definitions_eligible_object",
        ),
        CheckConstraint(
            "jsonb_typeof(tool_policy) = 'object'",
            name="ck_vash_agent_definitions_tool_policy_object",
        ),
        Index(
            "ix_vash_agent_definitions_profile_enabled",
            "profile_scope_id",
            "enabled",
        ),
        Index(
            "ix_vash_agent_definitions_source_agent",
            "source_agent_id",
        ),
        {"schema": SCHEMA},
    )

    agent_definition_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    profile_scope_id = Column(Text, nullable=False)
    role_key = Column(Text, nullable=False)
    definition_version = Column(Text, nullable=False)
    display_name = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    source_agent_id = Column(
        UUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="SET NULL"),
        nullable=True,
    )
    eligible_model_rules = Column(
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )
    tool_policy = Column(
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )
    instruction_reference = Column(Text, nullable=True)
    enabled = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ModelConfiguration(Base):
    """The precise model/runtime configuration used for a contribution.

    This is a ledger identity, not a credential store.  Credentials remain in
    the existing provider-credential subsystem.
    """

    __tablename__ = "model_configurations"
    __table_args__ = (
        UniqueConstraint(
            "profile_scope_id",
            "configuration_fingerprint",
            name="uq_vash_model_configurations_scope_fingerprint",
        ),
        CheckConstraint(
            "execution_kind IN ('hosted', 'local')",
            name="ck_vash_model_configurations_kind",
        ),
        CheckConstraint(
            "advertised_context_tokens IS NULL "
            "OR advertised_context_tokens > 0",
            name="ck_vash_model_configurations_context_tokens",
        ),
        CheckConstraint(
            "jsonb_typeof(configuration) = 'object'",
            name="ck_vash_model_configurations_config_object",
        ),
        Index(
            "ix_vash_model_configurations_lookup",
            "profile_scope_id",
            "execution_kind",
            "provider_key",
            "model_key",
            "model_version",
        ),
        Index(
            "ix_vash_model_configurations_source_profile",
            "source_engine_profile_id",
        ),
        {"schema": SCHEMA},
    )

    model_configuration_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    profile_scope_id = Column(Text, nullable=False)
    execution_kind = Column(Text, nullable=False)
    provider_key = Column(Text, nullable=False)
    provider_account_key = Column(Text, nullable=True)
    model_key = Column(Text, nullable=False)
    model_version = Column(Text, nullable=True)
    runtime_family = Column(Text, nullable=False)
    runtime_version = Column(Text, nullable=True)
    adapter_version = Column(Text, nullable=True)
    quantization = Column(Text, nullable=True)
    configuration_fingerprint = Column(Text, nullable=False)
    source_engine_profile_id = Column(
        UUID(as_uuid=True),
        ForeignKey("engine_profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    configuration = Column(
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )
    advertised_context_tokens = Column(BigInteger, nullable=True)
    hardware_fingerprint = Column(Text, nullable=True)
    enabled = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class AgentRun(Base):
    """One specialist execution within a work item revision."""

    __tablename__ = "agent_runs"
    __table_args__ = (
        UniqueConstraint(
            "work_item_id",
            "agent_definition_id",
            "run_number",
            name="uq_vash_agent_runs_work_item_agent_run",
        ),
        CheckConstraint(
            "run_number > 0",
            name="ck_vash_agent_runs_run_number",
        ),
        CheckConstraint(
            "participation_mode IN ('write', 'read_only', 'verification', "
            "'support')",
            name="ck_vash_agent_runs_participation_mode",
        ),
        CheckConstraint(
            "fencing_token >= 0",
            name="ck_vash_agent_runs_fencing_token",
        ),
        CheckConstraint(
            "jsonb_typeof(write_scope) = 'object'",
            name="ck_vash_agent_runs_write_scope_object",
        ),
        Index(
            "ix_vash_agent_runs_request_status",
            "request_id",
            "status",
        ),
        Index(
            "ix_vash_agent_runs_work_item_created",
            "work_item_id",
            "created_at",
        ),
        Index(
            "ix_vash_agent_runs_agent_definition_created",
            "agent_definition_id",
            "created_at",
        ),
        {"schema": SCHEMA},
    )

    agent_run_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_requests.request_id",
            name="fk_vash_agent_runs_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_agent_runs_work_item",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    task_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.task_revisions.task_revision_id",
            name="fk_vash_agent_runs_task_revision",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    cycle_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.execution_cycles.cycle_id",
            name="fk_vash_agent_runs_cycle",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    agent_definition_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.agent_definitions.agent_definition_id",
            name="fk_vash_agent_runs_agent_definition",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    run_number = Column(Integer, nullable=False, server_default=text("1"))
    status = Column(Text, nullable=False, server_default=text("'created'"))
    participation_mode = Column(
        Text,
        nullable=False,
        server_default=text("'write'"),
    )
    workspace_reference = Column(Text, nullable=True)
    concurrency_group_id = Column(UUID(as_uuid=True), nullable=True)
    write_scope = Column(
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )
    fencing_token = Column(
        BigInteger,
        nullable=False,
        server_default=text("0"),
    )
    lease_owner_key = Column(Text, nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ModelSegment(Base):
    """A record of one model configuration contributing during a period."""

    __tablename__ = "model_segments"
    __table_args__ = (
        CheckConstraint(
            "segment_number > 0",
            name="ck_vash_model_segments_segment_number",
        ),
        CheckConstraint(
            "owner_type IN ('agent', 'orchestrator')",
            name="ck_vash_model_segments_owner_type",
        ),
        CheckConstraint(
            "(owner_type = 'agent' AND agent_run_id IS NOT NULL "
            "AND task_revision_id IS NOT NULL) "
            "OR (owner_type = 'orchestrator' AND agent_run_id IS NULL)",
            name="ck_vash_model_segments_owner_fields",
        ),
        CheckConstraint(
            "purpose IN ('planning', 'implementation', 'review', 'debugging', "
            "'testing', 'verification', 'handoff_prep', 'orchestration', "
            "'other')",
            name="ck_vash_model_segments_purpose",
        ),
        CheckConstraint(
            "execution_mode IN ('sequential', 'concurrent_read_only', "
            "'concurrent_isolated_write')",
            name="ck_vash_model_segments_execution_mode",
        ),
        CheckConstraint(
            "b_segment_expected_tokens IS NULL "
            "OR b_segment_expected_tokens >= 0",
            name="ck_vash_model_segments_expected_tokens",
        ),
        CheckConstraint(
            "b_segment_safety_margin_tokens IS NULL "
            "OR b_segment_safety_margin_tokens >= 0",
            name="ck_vash_model_segments_safety_margin_tokens",
        ),
        CheckConstraint(
            "b_segment_planning_budget_tokens IS NULL "
            "OR b_segment_planning_budget_tokens >= 0",
            name="ck_vash_model_segments_planning_budget_tokens",
        ),
        CheckConstraint(
            "b_segment_planning_budget_tokens IS NULL "
            "OR b_segment_expected_tokens IS NULL "
            "OR b_segment_planning_budget_tokens "
            ">= b_segment_expected_tokens",
            name="ck_vash_model_segments_budget_expected",
        ),
        CheckConstraint(
            "(l_effective_tokens_snapshot IS NULL "
            "OR l_effective_tokens_snapshot >= 0) "
            "AND (z_input_tokens IS NULL OR z_input_tokens >= 0) "
            "AND (z_output_tokens IS NULL OR z_output_tokens >= 0) "
            "AND (z_total_tokens IS NULL OR z_total_tokens >= 0) "
            "AND (z_reasoning_tokens IS NULL OR z_reasoning_tokens >= 0) "
            "AND (z_cached_tokens IS NULL OR z_cached_tokens >= 0) "
            "AND (context_tokens_observed IS NULL "
            "OR context_tokens_observed >= 0)",
            name="ck_vash_model_segments_token_nonnegative",
        ),
        CheckConstraint(
            "jsonb_typeof(provider_usage_metadata) = 'object'",
            name="ck_vash_model_segments_usage_object",
        ),
        Index(
            "uq_vash_model_segments_agent_run_segment",
            "agent_run_id",
            "segment_number",
            unique=True,
            postgresql_where=text("agent_run_id IS NOT NULL"),
        ),
        Index(
            "ix_vash_model_segments_request_started",
            "request_id",
            "started_at",
        ),
        Index(
            "ix_vash_model_segments_model_started",
            "model_configuration_id",
            "started_at",
        ),
        Index(
            "ix_vash_model_segments_work_item_created",
            "work_item_id",
            "created_at",
        ),
        {"schema": SCHEMA},
    )

    model_segment_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_requests.request_id",
            name="fk_vash_model_segments_request",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.work_items.work_item_id",
            name="fk_vash_model_segments_work_item",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    task_revision_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.task_revisions.task_revision_id",
            name="fk_vash_model_segments_task_revision",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    cycle_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.execution_cycles.cycle_id",
            name="fk_vash_model_segments_cycle",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    agent_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.agent_runs.agent_run_id",
            name="fk_vash_model_segments_agent_run",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    owner_type = Column(Text, nullable=False)
    model_configuration_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.model_configurations.model_configuration_id",
            name="fk_vash_model_segments_model_configuration",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    actual_model_configuration_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.model_configurations.model_configuration_id",
            name="fk_vash_model_segments_actual_model_configuration",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    segment_number = Column(Integer, nullable=False)
    purpose = Column(Text, nullable=False)
    execution_mode = Column(
        Text,
        nullable=False,
        server_default=text("'sequential'"),
    )
    concurrency_group_id = Column(UUID(as_uuid=True), nullable=True)
    status = Column(Text, nullable=False, server_default=text("'created'"))
    b_segment_expected_tokens = Column(BigInteger, nullable=True)
    b_segment_safety_margin_tokens = Column(BigInteger, nullable=True)
    b_segment_planning_budget_tokens = Column(BigInteger, nullable=True)
    b_budget_policy_version = Column(Text, nullable=True)
    l_token_convention = Column(Text, nullable=True)
    l_test_reference = Column(Text, nullable=True)
    l_effective_tokens_snapshot = Column(BigInteger, nullable=True)
    l_evidence_event_id = Column(UUID(as_uuid=True), nullable=True)
    z_input_tokens = Column(BigInteger, nullable=True)
    z_output_tokens = Column(BigInteger, nullable=True)
    z_total_tokens = Column(BigInteger, nullable=True)
    z_reasoning_tokens = Column(BigInteger, nullable=True)
    z_cached_tokens = Column(BigInteger, nullable=True)
    token_counting_convention = Column(Text, nullable=True)
    context_tokens_observed = Column(BigInteger, nullable=True)
    provider_usage_metadata = Column(
        JSONB,
        nullable=False,
        server_default=JSON_OBJECT_DEFAULT,
    )
    started_at = Column(DateTime(timezone=True), nullable=True)
    ended_at = Column(DateTime(timezone=True), nullable=True)
    result_summary = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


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
