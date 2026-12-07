"""Create the Vash core work, identity and execution schema.

Revision ID: 0008_vash_core
Revises: 47aa06c51e04

Stage 1A creates the ``vash`` schema and its twelve core ledger tables.  The
tables store work structure, agent/model identity, execution records and
logical actions.  No runtime, scheduler, event-ingestion or lifecycle logic is
part of this migration.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0008_vash_core"
down_revision: Union[str, Sequence[str], None] = "47aa06c51e04"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "vash"

JSON_ARRAY_DEFAULT = sa.text("'[]'::jsonb")
JSON_OBJECT_DEFAULT = sa.text("'{}'::jsonb")


def upgrade() -> None:
    op.execute("CREATE SCHEMA vash")

    # ------------------------------------------------------------------
    # 1. Work requests
    # ------------------------------------------------------------------
    op.create_table(
        "work_requests",
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("profile_scope_id", sa.Text(), nullable=False),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("original_request", sa.Text(), nullable=False),
        sa.Column("input_mode", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'created'"),
        ),
        sa.Column(
            "current_plan_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "global_learning_policy",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["public.projects.id"],
            name="fk_vash_work_requests_project",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["public.users.id"],
            name="fk_vash_work_requests_user",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "input_mode IN ('provided_plan', 'outcome', 'hybrid')",
            name="ck_vash_work_requests_input_mode",
        ),
        sa.CheckConstraint(
            "current_plan_version > 0",
            name="ck_vash_work_requests_plan_version",
        ),
        sa.CheckConstraint(
            "global_learning_policy IN ('pending', 'allowed', 'excluded')",
            name="ck_vash_work_requests_learning_policy",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_work_requests_project_status_updated",
        "work_requests",
        ["project_id", "status", "updated_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_work_requests_profile_created",
        "work_requests",
        ["profile_scope_id", "created_at"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 2. Work items (current_task_revision_id is added after task_revisions)
    # ------------------------------------------------------------------
    op.create_table(
        "work_items",
        sa.Column(
            "work_item_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "parent_work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("stable_key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "description",
            sa.Text(),
            nullable=False,
            server_default=sa.text("''"),
        ),
        sa.Column(
            "item_type",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'task'"),
        ),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'planned'"),
        ),
        sa.Column(
            "category",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'unclassified'"),
        ),
        sa.Column(
            "complexity_band",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'unknown'"),
        ),
        sa.Column(
            "risk_level",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'unknown'"),
        ),
        sa.Column(
            "uncertainty_level",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'unknown'"),
        ),
        sa.Column(
            "acceptance_criteria",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_ARRAY_DEFAULT,
        ),
        sa.Column(
            "current_plan_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("b_task_expected_tokens", sa.BigInteger(), nullable=True),
        sa.Column(
            "b_task_safety_margin_tokens",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "b_task_planning_budget_tokens",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column("b_budget_policy_version", sa.Text(), nullable=True),
        sa.Column("b_token_convention", sa.Text(), nullable=True),
        sa.Column("b_prediction_version", sa.Text(), nullable=True),
        sa.Column("w_estimate", sa.Numeric(14, 4), nullable=True),
        sa.Column("w_unit", sa.Text(), nullable=True),
        sa.Column("w_method", sa.Text(), nullable=True),
        sa.Column("w_confidence", sa.Numeric(5, 4), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["vash.work_requests.request_id"],
            name="fk_vash_work_items_request",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["public.projects.id"],
            name="fk_vash_work_items_project",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parent_work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_work_items_parent",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "request_id",
            "stable_key",
            name="uq_vash_work_items_request_stable_key",
        ),
        sa.CheckConstraint(
            "item_type IN ('task', 'subtask', 'milestone')",
            name="ck_vash_work_items_item_type",
        ),
        sa.CheckConstraint(
            "current_plan_version > 0",
            name="ck_vash_work_items_plan_version",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(acceptance_criteria) = 'array'",
            name="ck_vash_work_items_acceptance_array",
        ),
        sa.CheckConstraint(
            "b_task_expected_tokens IS NULL "
            "OR b_task_expected_tokens >= 0",
            name="ck_vash_work_items_expected_tokens",
        ),
        sa.CheckConstraint(
            "b_task_safety_margin_tokens IS NULL "
            "OR b_task_safety_margin_tokens >= 0",
            name="ck_vash_work_items_safety_margin_tokens",
        ),
        sa.CheckConstraint(
            "b_task_planning_budget_tokens IS NULL "
            "OR b_task_planning_budget_tokens >= 0",
            name="ck_vash_work_items_planning_budget_tokens",
        ),
        sa.CheckConstraint(
            "b_task_planning_budget_tokens IS NULL "
            "OR b_task_expected_tokens IS NULL "
            "OR b_task_planning_budget_tokens >= b_task_expected_tokens",
            name="ck_vash_work_items_budget_expected",
        ),
        sa.CheckConstraint(
            "w_confidence IS NULL "
            "OR (w_confidence >= 0 AND w_confidence <= 1)",
            name="ck_vash_work_items_w_confidence",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_work_items_request_status",
        "work_items",
        ["request_id", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_work_items_project_category_complexity",
        "work_items",
        ["project_id", "category", "complexity_band"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_work_items_parent",
        "work_items",
        ["parent_work_item_id"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 3. Task revisions
    # ------------------------------------------------------------------
    op.create_table(
        "task_revisions",
        sa.Column(
            "task_revision_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("plan_version", sa.Integer(), nullable=False),
        sa.Column("title_snapshot", sa.Text(), nullable=False),
        sa.Column(
            "description_snapshot",
            sa.Text(),
            nullable=False,
            server_default=sa.text("''"),
        ),
        sa.Column(
            "acceptance_criteria_snapshot",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_ARRAY_DEFAULT,
        ),
        sa.Column("category_snapshot", sa.Text(), nullable=False),
        sa.Column("complexity_snapshot", sa.Text(), nullable=False),
        sa.Column("risk_snapshot", sa.Text(), nullable=False),
        sa.Column(
            "task_difficulty_snapshot",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.Column("scope_fingerprint", sa.Text(), nullable=False),
        sa.Column("change_reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_task_revisions_work_item",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "work_item_id",
            "revision_number",
            name="uq_vash_task_revisions_work_item_revision",
        ),
        sa.UniqueConstraint(
            "work_item_id",
            "scope_fingerprint",
            name="uq_vash_task_revisions_work_item_fingerprint",
        ),
        sa.CheckConstraint(
            "revision_number > 0",
            name="ck_vash_task_revisions_revision_number",
        ),
        sa.CheckConstraint(
            "plan_version > 0",
            name="ck_vash_task_revisions_plan_version",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(acceptance_criteria_snapshot) = 'array'",
            name="ck_vash_task_revisions_acceptance_array",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(task_difficulty_snapshot) = 'object'",
            name="ck_vash_task_revisions_difficulty_object",
        ),
        schema=SCHEMA,
    )

    op.add_column(
        "work_items",
        sa.Column(
            "current_task_revision_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        schema=SCHEMA,
    )
    op.create_foreign_key(
        "fk_vash_work_items_current_task_revision",
        "work_items",
        "task_revisions",
        ["current_task_revision_id"],
        ["task_revision_id"],
        source_schema=SCHEMA,
        referent_schema=SCHEMA,
        ondelete="RESTRICT",
    )

    # ------------------------------------------------------------------
    # 4. Task dependencies
    # ------------------------------------------------------------------
    op.create_table(
        "task_dependencies",
        sa.Column(
            "dependency_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "predecessor_work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "successor_work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "dependency_type",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'blocks'"),
        ),
        sa.Column("required_output", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["vash.work_requests.request_id"],
            name="fk_vash_task_dependencies_request",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["predecessor_work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_task_dependencies_predecessor",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["successor_work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_task_dependencies_successor",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "predecessor_work_item_id",
            "successor_work_item_id",
            name="uq_vash_task_dependencies_predecessor_successor",
        ),
        sa.CheckConstraint(
            "predecessor_work_item_id <> successor_work_item_id",
            name="ck_vash_task_dependencies_no_self",
        ),
        sa.CheckConstraint(
            "dependency_type IN ('blocks', 'soft', 'interface_required')",
            name="ck_vash_task_dependencies_type",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_task_dependencies_successor",
        "task_dependencies",
        ["successor_work_item_id"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 5. Execution cycles
    # ------------------------------------------------------------------
    op.create_table(
        "execution_cycles",
        sa.Column(
            "cycle_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("cycle_number", sa.Integer(), nullable=False),
        sa.Column("cycle_type", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'planned'"),
        ),
        sa.Column(
            "plan_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column("purpose", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["vash.work_requests.request_id"],
            name="fk_vash_execution_cycles_request",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "request_id",
            "cycle_number",
            name="uq_vash_execution_cycles_request_cycle",
        ),
        sa.CheckConstraint(
            "cycle_number > 0",
            name="ck_vash_execution_cycles_cycle_number",
        ),
        sa.CheckConstraint(
            "cycle_type IN ('plan', 'build', 'test', 'fix', 'review', "
            "'integration', 'add', 'release', 'other')",
            name="ck_vash_execution_cycles_type",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_execution_cycles_request_status",
        "execution_cycles",
        ["request_id", "status"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 6. Agent definitions
    # ------------------------------------------------------------------
    op.create_table(
        "agent_definitions",
        sa.Column(
            "agent_definition_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("profile_scope_id", sa.Text(), nullable=False),
        sa.Column("role_key", sa.Text(), nullable=False),
        sa.Column("definition_version", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "eligible_model_rules",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.Column(
            "tool_policy",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.Column("instruction_reference", sa.Text(), nullable=True),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "profile_scope_id",
            "role_key",
            "definition_version",
            name="uq_vash_agent_definitions_scope_role_version",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(eligible_model_rules) = 'object'",
            name="ck_vash_agent_definitions_eligible_object",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(tool_policy) = 'object'",
            name="ck_vash_agent_definitions_tool_policy_object",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_agent_definitions_profile_enabled",
        "agent_definitions",
        ["profile_scope_id", "enabled"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 7. Model configurations
    # ------------------------------------------------------------------
    op.create_table(
        "model_configurations",
        sa.Column(
            "model_configuration_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("profile_scope_id", sa.Text(), nullable=False),
        sa.Column("execution_kind", sa.Text(), nullable=False),
        sa.Column("provider_key", sa.Text(), nullable=False),
        sa.Column("provider_account_key", sa.Text(), nullable=True),
        sa.Column("model_key", sa.Text(), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=True),
        sa.Column("runtime_family", sa.Text(), nullable=False),
        sa.Column("runtime_version", sa.Text(), nullable=True),
        sa.Column("adapter_version", sa.Text(), nullable=True),
        sa.Column("quantization", sa.Text(), nullable=True),
        sa.Column(
            "configuration_fingerprint",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "configuration",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.Column(
            "advertised_context_tokens",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column("hardware_fingerprint", sa.Text(), nullable=True),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "profile_scope_id",
            "configuration_fingerprint",
            name="uq_vash_model_configurations_scope_fingerprint",
        ),
        sa.CheckConstraint(
            "execution_kind IN ('hosted', 'local')",
            name="ck_vash_model_configurations_kind",
        ),
        sa.CheckConstraint(
            "advertised_context_tokens IS NULL "
            "OR advertised_context_tokens > 0",
            name="ck_vash_model_configurations_context_tokens",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(configuration) = 'object'",
            name="ck_vash_model_configurations_config_object",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_model_configurations_lookup",
        "model_configurations",
        [
            "profile_scope_id",
            "execution_kind",
            "provider_key",
            "model_key",
            "model_version",
        ],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 8. Agent runs
    # ------------------------------------------------------------------
    op.create_table(
        "agent_runs",
        sa.Column(
            "agent_run_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "task_revision_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "cycle_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "agent_definition_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "run_number",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'created'"),
        ),
        sa.Column(
            "participation_mode",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'write'"),
        ),
        sa.Column("workspace_reference", sa.Text(), nullable=True),
        sa.Column(
            "concurrency_group_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "write_scope",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.Column(
            "fencing_token",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("lease_owner_key", sa.Text(), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["vash.work_requests.request_id"],
            name="fk_vash_agent_runs_request",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_agent_runs_work_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_revision_id"],
            ["vash.task_revisions.task_revision_id"],
            name="fk_vash_agent_runs_task_revision",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cycle_id"],
            ["vash.execution_cycles.cycle_id"],
            name="fk_vash_agent_runs_cycle",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["agent_definition_id"],
            ["vash.agent_definitions.agent_definition_id"],
            name="fk_vash_agent_runs_agent_definition",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "work_item_id",
            "agent_definition_id",
            "run_number",
            name="uq_vash_agent_runs_work_item_agent_run",
        ),
        sa.CheckConstraint(
            "run_number > 0",
            name="ck_vash_agent_runs_run_number",
        ),
        sa.CheckConstraint(
            "participation_mode IN ('write', 'read_only', 'verification', "
            "'support')",
            name="ck_vash_agent_runs_participation_mode",
        ),
        sa.CheckConstraint(
            "fencing_token >= 0",
            name="ck_vash_agent_runs_fencing_token",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(write_scope) = 'object'",
            name="ck_vash_agent_runs_write_scope_object",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_agent_runs_request_status",
        "agent_runs",
        ["request_id", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_agent_runs_work_item_created",
        "agent_runs",
        ["work_item_id", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_agent_runs_agent_definition_created",
        "agent_runs",
        ["agent_definition_id", "created_at"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 9. Model segments
    # ------------------------------------------------------------------
    op.create_table(
        "model_segments",
        sa.Column(
            "model_segment_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "task_revision_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "cycle_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "agent_run_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("owner_type", sa.Text(), nullable=False),
        sa.Column(
            "model_configuration_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "actual_model_configuration_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("segment_number", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.Text(), nullable=False),
        sa.Column(
            "execution_mode",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'sequential'"),
        ),
        sa.Column(
            "concurrency_group_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'created'"),
        ),
        sa.Column(
            "b_segment_expected_tokens",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "b_segment_safety_margin_tokens",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "b_segment_planning_budget_tokens",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column("b_budget_policy_version", sa.Text(), nullable=True),
        sa.Column("l_token_convention", sa.Text(), nullable=True),
        sa.Column("l_test_reference", sa.Text(), nullable=True),
        sa.Column(
            "l_effective_tokens_snapshot",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "l_evidence_event_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("z_input_tokens", sa.BigInteger(), nullable=True),
        sa.Column("z_output_tokens", sa.BigInteger(), nullable=True),
        sa.Column("z_total_tokens", sa.BigInteger(), nullable=True),
        sa.Column("z_reasoning_tokens", sa.BigInteger(), nullable=True),
        sa.Column("z_cached_tokens", sa.BigInteger(), nullable=True),
        sa.Column("token_counting_convention", sa.Text(), nullable=True),
        sa.Column(
            "context_tokens_observed",
            sa.BigInteger(),
            nullable=True,
        ),
        sa.Column(
            "provider_usage_metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result_summary", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["vash.work_requests.request_id"],
            name="fk_vash_model_segments_request",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_model_segments_work_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_revision_id"],
            ["vash.task_revisions.task_revision_id"],
            name="fk_vash_model_segments_task_revision",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cycle_id"],
            ["vash.execution_cycles.cycle_id"],
            name="fk_vash_model_segments_cycle",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["vash.agent_runs.agent_run_id"],
            name="fk_vash_model_segments_agent_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_configuration_id"],
            ["vash.model_configurations.model_configuration_id"],
            name="fk_vash_model_segments_model_configuration",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actual_model_configuration_id"],
            ["vash.model_configurations.model_configuration_id"],
            name="fk_vash_model_segments_actual_model_configuration",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "segment_number > 0",
            name="ck_vash_model_segments_segment_number",
        ),
        sa.CheckConstraint(
            "owner_type IN ('agent', 'orchestrator')",
            name="ck_vash_model_segments_owner_type",
        ),
        sa.CheckConstraint(
            "(owner_type = 'agent' AND agent_run_id IS NOT NULL "
            "AND task_revision_id IS NOT NULL) "
            "OR (owner_type = 'orchestrator' AND agent_run_id IS NULL)",
            name="ck_vash_model_segments_owner_fields",
        ),
        sa.CheckConstraint(
            "purpose IN ('planning', 'implementation', 'review', 'debugging', "
            "'testing', 'verification', 'handoff_prep', 'orchestration', "
            "'other')",
            name="ck_vash_model_segments_purpose",
        ),
        sa.CheckConstraint(
            "execution_mode IN ('sequential', 'concurrent_read_only', "
            "'concurrent_isolated_write')",
            name="ck_vash_model_segments_execution_mode",
        ),
        sa.CheckConstraint(
            "b_segment_expected_tokens IS NULL "
            "OR b_segment_expected_tokens >= 0",
            name="ck_vash_model_segments_expected_tokens",
        ),
        sa.CheckConstraint(
            "b_segment_safety_margin_tokens IS NULL "
            "OR b_segment_safety_margin_tokens >= 0",
            name="ck_vash_model_segments_safety_margin_tokens",
        ),
        sa.CheckConstraint(
            "b_segment_planning_budget_tokens IS NULL "
            "OR b_segment_planning_budget_tokens >= 0",
            name="ck_vash_model_segments_planning_budget_tokens",
        ),
        sa.CheckConstraint(
            "b_segment_planning_budget_tokens IS NULL "
            "OR b_segment_expected_tokens IS NULL "
            "OR b_segment_planning_budget_tokens "
            ">= b_segment_expected_tokens",
            name="ck_vash_model_segments_budget_expected",
        ),
        sa.CheckConstraint(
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
        sa.CheckConstraint(
            "jsonb_typeof(provider_usage_metadata) = 'object'",
            name="ck_vash_model_segments_usage_object",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "uq_vash_model_segments_agent_run_segment",
        "model_segments",
        ["agent_run_id", "segment_number"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("agent_run_id IS NOT NULL"),
    )
    op.create_index(
        "ix_vash_model_segments_request_started",
        "model_segments",
        ["request_id", "started_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_model_segments_model_started",
        "model_segments",
        ["model_configuration_id", "started_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_model_segments_work_item_created",
        "model_segments",
        ["work_item_id", "created_at"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 10. Work item leases
    # ------------------------------------------------------------------
    op.create_table(
        "work_item_leases",
        sa.Column(
            "work_item_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "current_agent_run_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("owner_key", sa.Text(), nullable=True),
        sa.Column(
            "fencing_token",
            sa.BigInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_work_item_leases_work_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["current_agent_run_id"],
            ["vash.agent_runs.agent_run_id"],
            name="fk_vash_work_item_leases_current_agent_run",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "fencing_token >= 0",
            name="ck_vash_work_item_leases_fencing_token",
        ),
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 11. Actions
    # ------------------------------------------------------------------
    op.create_table(
        "actions",
        sa.Column(
            "action_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "request_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "work_item_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "task_revision_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "agent_run_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "model_segment_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("action_kind", sa.Text(), nullable=False),
        sa.Column("effect_type", sa.Text(), nullable=False),
        sa.Column("idempotency_semantics", sa.Text(), nullable=False),
        sa.Column("logical_key", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(),
            nullable=False,
            server_default=JSON_OBJECT_DEFAULT,
        ),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["vash.work_requests.request_id"],
            name="fk_vash_actions_request",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["work_item_id"],
            ["vash.work_items.work_item_id"],
            name="fk_vash_actions_work_item",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["task_revision_id"],
            ["vash.task_revisions.task_revision_id"],
            name="fk_vash_actions_task_revision",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["agent_run_id"],
            ["vash.agent_runs.agent_run_id"],
            name="fk_vash_actions_agent_run",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["model_segment_id"],
            ["vash.model_segments.model_segment_id"],
            name="fk_vash_actions_model_segment",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "request_id",
            "logical_key",
            name="uq_vash_actions_request_logical_key",
        ),
        sa.CheckConstraint(
            "action_kind IN ('model_call', 'tool_call', 'filesystem_write', "
            "'command', 'test', 'provider_request', 'handoff', 'other')",
            name="ck_vash_actions_kind",
        ),
        sa.CheckConstraint(
            "effect_type IN ('none', 'read', 'write', "
            "'external_side_effect', 'unknown')",
            name="ck_vash_actions_effect_type",
        ),
        sa.CheckConstraint(
            "idempotency_semantics IN ('safe', 'keyed', "
            "'reconcile_before_retry', 'never_auto_retry', 'unknown')",
            name="ck_vash_actions_idempotency_semantics",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'completed', 'failed', "
            "'outcome_unknown', 'cancelled_confirmed', 'abandoned')",
            name="ck_vash_actions_status",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name="ck_vash_actions_metadata_object",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_actions_work_item_created",
        "actions",
        ["work_item_id", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_actions_model_segment_created",
        "actions",
        ["model_segment_id", "created_at"],
        schema=SCHEMA,
    )

    # ------------------------------------------------------------------
    # 12. Action attempts
    # ------------------------------------------------------------------
    op.create_table(
        "action_attempts",
        sa.Column(
            "action_attempt_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "action_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("attempt_status", sa.Text(), nullable=False),
        sa.Column(
            "requested_model_configuration_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "actual_model_configuration_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column("provider_request_id", sa.Text(), nullable=True),
        sa.Column("tool_name", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=True),
        sa.Column("fencing_token", sa.BigInteger(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latency_ms", sa.BigInteger(), nullable=True),
        sa.Column("input_tokens", sa.BigInteger(), nullable=True),
        sa.Column("output_tokens", sa.BigInteger(), nullable=True),
        sa.Column("quota_units", sa.Numeric(20, 6), nullable=True),
        sa.Column(
            "usage_completeness",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'unknown'"),
        ),
        sa.Column("error_class", sa.Text(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("retry_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["vash.actions.action_id"],
            name="fk_vash_action_attempts_action",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_model_configuration_id"],
            ["vash.model_configurations.model_configuration_id"],
            name="fk_vash_action_attempts_requested_model_configuration",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actual_model_configuration_id"],
            ["vash.model_configurations.model_configuration_id"],
            name="fk_vash_action_attempts_actual_model_configuration",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "action_id",
            "attempt_number",
            name="uq_vash_action_attempts_action_attempt",
        ),
        sa.CheckConstraint(
            "attempt_number > 0",
            name="ck_vash_action_attempts_attempt_number",
        ),
        sa.CheckConstraint(
            "attempt_status IN ('requested', 'running', 'succeeded', 'failed', "
            "'outcome_unknown', 'cancelled_confirmed')",
            name="ck_vash_action_attempts_status",
        ),
        sa.CheckConstraint(
            "(latency_ms IS NULL OR latency_ms >= 0) "
            "AND (input_tokens IS NULL OR input_tokens >= 0) "
            "AND (output_tokens IS NULL OR output_tokens >= 0)",
            name="ck_vash_action_attempts_token_nonnegative",
        ),
        sa.CheckConstraint(
            "quota_units IS NULL OR quota_units >= 0",
            name="ck_vash_action_attempts_quota_nonnegative",
        ),
        sa.CheckConstraint(
            "usage_completeness IN ('complete', 'partial', 'unavailable', "
            "'unknown')",
            name="ck_vash_action_attempts_usage_completeness",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_action_attempts_status_created",
        "action_attempts",
        ["attempt_status", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_vash_action_attempts_provider_request",
        "action_attempts",
        ["provider_request_id"],
        schema=SCHEMA,
        postgresql_where=sa.text("provider_request_id IS NOT NULL"),
    )


def downgrade() -> None:
    # Drop only the objects created by this package.  No CASCADE is used so an
    # unexpected Stage 1B object in the schema makes the downgrade fail loudly
    # instead of being removed silently.
    op.drop_index(
        "ix_vash_action_attempts_provider_request",
        table_name="action_attempts",
        schema=SCHEMA,
    )
    op.drop_table("action_attempts", schema=SCHEMA)
    op.drop_table("actions", schema=SCHEMA)
    op.drop_table("work_item_leases", schema=SCHEMA)
    op.drop_table("model_segments", schema=SCHEMA)
    op.drop_table("agent_runs", schema=SCHEMA)
    op.drop_table("model_configurations", schema=SCHEMA)
    op.drop_table("agent_definitions", schema=SCHEMA)
    op.drop_table("execution_cycles", schema=SCHEMA)
    op.drop_table("task_dependencies", schema=SCHEMA)

    op.drop_constraint(
        "fk_vash_work_items_current_task_revision",
        "work_items",
        schema=SCHEMA,
        type_="foreignkey",
    )
    op.drop_column("work_items", "current_task_revision_id", schema=SCHEMA)
    op.drop_table("task_revisions", schema=SCHEMA)
    op.drop_table("work_items", schema=SCHEMA)
    op.drop_table("work_requests", schema=SCHEMA)

    op.execute("DROP SCHEMA vash")
