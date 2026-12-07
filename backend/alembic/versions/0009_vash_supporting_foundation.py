"""Add the remaining Stage 1 Vash identity, resource and event foundations.

Revision ID: 0009_vash_foundation
Revises: 0008_vash_core

This migration adds the persistence structures needed before the Recorder is
implemented. It intentionally does not add the Recorder write path, event
triggers, hash construction, append-only permissions, quota forecasts,
Orchestrator decisions, or later evidence/profile projections.
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0009_vash_foundation"
down_revision: Union[str, Sequence[str], None] = "0008_vash_core"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Link versioned Vash records to the existing application catalogue and
    # engine-profile identities. These are provenance links; the Vash rows
    # remain the execution-time snapshots used by the Ledger.
    op.execute(
        "ALTER TABLE vash.agent_definitions "
        "ADD COLUMN source_agent_id UUID NULL "
        "REFERENCES public.agents(id) ON DELETE SET NULL"
    )
    op.execute(
        "CREATE INDEX ix_vash_agent_definitions_source_agent "
        "ON vash.agent_definitions(source_agent_id)"
    )
    op.execute(
        "ALTER TABLE vash.model_configurations "
        "ADD COLUMN source_engine_profile_id UUID NULL "
        "REFERENCES public.engine_profiles(id) ON DELETE SET NULL"
    )
    op.execute(
        "CREATE INDEX ix_vash_model_configurations_source_profile "
        "ON vash.model_configurations(source_engine_profile_id)"
    )

    op.execute(
        """
        CREATE TABLE vash.producer_registry (
            producer_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            profile_scope_id TEXT NOT NULL,
            producer_key TEXT NOT NULL,
            producer_kind TEXT NOT NULL,
            CONSTRAINT ck_vash_producer_registry_kind CHECK (producer_kind IN (
                'agent', 'runtime_adapter', 'provider_adapter',
                'verification_collector', 'orchestrator', 'supervisor',
                'profiler', 'human', 'system'
            )),
            authenticated_subject TEXT NOT NULL,
            authentication_method TEXT NOT NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_vash_producer_registry_scope_key
                UNIQUE(profile_scope_id, producer_key),
            CONSTRAINT uq_vash_producer_registry_scope_subject
                UNIQUE(profile_scope_id, authenticated_subject)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE vash.producer_event_permissions (
            producer_event_permission_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            producer_id UUID NOT NULL REFERENCES vash.producer_registry(producer_id)
                ON DELETE RESTRICT,
            event_type_prefix TEXT NOT NULL,
            trust_class TEXT NOT NULL,
            assurance_grade TEXT NOT NULL,
            requires_fencing BOOLEAN NOT NULL DEFAULT FALSE,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            CONSTRAINT uq_vash_producer_event_permissions_prefix
                UNIQUE(producer_id, event_type_prefix)
        )
        """
    )

    op.execute(
        """
        CREATE TABLE vash.resource_pools (
            resource_pool_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            profile_scope_id TEXT NOT NULL,
            pool_key TEXT NOT NULL,
            pool_kind TEXT NOT NULL,
            provider_account_key TEXT,
            window_kind TEXT,
            capacity_unit TEXT NOT NULL,
            capacity_limit NUMERIC(20,6),
            latest_observed_remaining NUMERIC(20,6),
            latest_observed_at TIMESTAMPTZ,
            reset_at TIMESTAMPTZ,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_vash_resource_pools_scope_key
                UNIQUE(profile_scope_id, pool_key),
            CONSTRAINT ck_vash_resource_pools_kind CHECK (pool_kind IN (
                'hosted_quota', 'provider_rate_limit', 'local_capacity'
            )),
            CONSTRAINT ck_vash_resource_pools_metadata_object
                CHECK (jsonb_typeof(metadata) = 'object')
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_vash_resource_pools_scope_kind "
        "ON vash.resource_pools(profile_scope_id, pool_kind)"
    )

    op.execute(
        """
        CREATE TABLE vash.model_resource_pools (
            model_configuration_id UUID NOT NULL
                REFERENCES vash.model_configurations(model_configuration_id)
                ON DELETE CASCADE,
            resource_pool_id UUID NOT NULL
                REFERENCES vash.resource_pools(resource_pool_id)
                ON DELETE CASCADE,
            resource_role TEXT NOT NULL DEFAULT 'consumes',
            valid_from TIMESTAMPTZ NOT NULL DEFAULT now(),
            valid_until TIMESTAMPTZ,
            PRIMARY KEY(model_configuration_id, resource_pool_id, valid_from),
            CONSTRAINT ck_vash_model_resource_pools_valid_window
                CHECK (valid_until IS NULL OR valid_until > valid_from)
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_vash_model_resource_pools_pool "
        "ON vash.model_resource_pools(resource_pool_id)"
    )

    op.execute(
        """
        CREATE TABLE vash.resource_reservations (
            reservation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            resource_pool_id UUID NOT NULL
                REFERENCES vash.resource_pools(resource_pool_id) ON DELETE RESTRICT,
            request_id UUID NOT NULL
                REFERENCES vash.work_requests(request_id) ON DELETE RESTRICT,
            work_item_id UUID
                REFERENCES vash.work_items(work_item_id) ON DELETE RESTRICT,
            agent_run_id UUID
                REFERENCES vash.agent_runs(agent_run_id) ON DELETE SET NULL,
            model_segment_id UUID
                REFERENCES vash.model_segments(model_segment_id) ON DELETE SET NULL,
            reserved_amount NUMERIC(20,6) NOT NULL,
            capacity_unit TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            reserved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            expires_at TIMESTAMPTZ,
            released_at TIMESTAMPTZ,
            actual_reconciled_amount NUMERIC(20,6),
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            CONSTRAINT ck_vash_resource_reservations_amount
                CHECK (reserved_amount >= 0),
            CONSTRAINT ck_vash_resource_reservations_status CHECK (status IN (
                'active', 'consumed', 'released', 'expired', 'reconciled'
            )),
            CONSTRAINT ck_vash_resource_reservations_expiry
                CHECK (expires_at IS NULL OR expires_at > reserved_at),
            CONSTRAINT ck_vash_resource_reservations_metadata_object
                CHECK (jsonb_typeof(metadata) = 'object')
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_vash_resource_reservations_active_pool "
        "ON vash.resource_reservations(resource_pool_id, expires_at) "
        "WHERE status = 'active'"
    )
    op.execute(
        "CREATE INDEX ix_vash_resource_reservations_request_time "
        "ON vash.resource_reservations(request_id, reserved_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE vash.event_stream_counters (
            stream_id TEXT PRIMARY KEY,
            last_committed_sequence BIGINT NOT NULL DEFAULT 0,
            last_event_hash BYTEA,
            CONSTRAINT ck_vash_event_stream_counters_sequence
                CHECK (last_committed_sequence >= 0)
        )
        """
    )

    # project_id is UUID-backed here because the existing application uses
    # public.projects.id as UUID. Other references are also tied to existing
    # Vash rows; historical records cannot disappear through cascade deletes.
    op.execute(
        """
        CREATE TABLE vash.ledger_events (
            stream_id TEXT NOT NULL,
            stream_seq BIGINT NOT NULL,
            producer_instance_key TEXT NOT NULL,
            producer_id UUID NOT NULL
                REFERENCES vash.producer_registry(producer_id) ON DELETE RESTRICT,
            event_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            event_type TEXT NOT NULL,
            schema_version INTEGER NOT NULL DEFAULT 1,
            source TEXT NOT NULL,
            trust_class TEXT NOT NULL,
            assurance_grade TEXT NOT NULL,
            requires_fencing BOOLEAN NOT NULL DEFAULT FALSE,
            previous_event_hash BYTEA,
            event_hash BYTEA NOT NULL,
            occurred_at TIMESTAMPTZ NOT NULL,
            received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            profile_scope_id TEXT,
            project_id UUID REFERENCES public.projects(id) ON DELETE RESTRICT,
            request_id UUID REFERENCES vash.work_requests(request_id) ON DELETE RESTRICT,
            work_item_id UUID REFERENCES vash.work_items(work_item_id) ON DELETE RESTRICT,
            task_revision_id UUID
                REFERENCES vash.task_revisions(task_revision_id) ON DELETE RESTRICT,
            cycle_id UUID REFERENCES vash.execution_cycles(cycle_id) ON DELETE RESTRICT,
            agent_run_id UUID REFERENCES vash.agent_runs(agent_run_id) ON DELETE RESTRICT,
            agent_definition_id UUID
                REFERENCES vash.agent_definitions(agent_definition_id) ON DELETE RESTRICT,
            model_configuration_id UUID
                REFERENCES vash.model_configurations(model_configuration_id) ON DELETE RESTRICT,
            model_segment_id UUID
                REFERENCES vash.model_segments(model_segment_id) ON DELETE RESTRICT,
            resource_pool_id UUID
                REFERENCES vash.resource_pools(resource_pool_id) ON DELETE RESTRICT,
            action_id UUID REFERENCES vash.actions(action_id) ON DELETE RESTRICT,
            attempt_id UUID
                REFERENCES vash.action_attempts(action_attempt_id) ON DELETE RESTRICT,
            fencing_token BIGINT,
            idempotency_key TEXT,
            correlation_id UUID,
            causation_event_id UUID
                REFERENCES vash.ledger_events(event_id) ON DELETE RESTRICT,
            payload JSONB NOT NULL DEFAULT '{}'::jsonb,
            CONSTRAINT uq_vash_ledger_events_stream_seq UNIQUE(stream_id, stream_seq),
            CONSTRAINT ck_vash_ledger_events_stream_seq_positive CHECK (stream_seq > 0),
            CONSTRAINT ck_vash_ledger_events_schema_version CHECK (schema_version > 0),
            CONSTRAINT ck_vash_ledger_events_trust_class CHECK (trust_class IN (
                'provider_observed', 'runtime_observed', 'system_observed',
                'test_verified', 'orchestrator_assessed', 'agent_reported',
                'human_assessed', 'inferred', 'derived', 'stale_rejected'
            )),
            CONSTRAINT ck_vash_ledger_events_assurance_grade CHECK (
                assurance_grade IN ('claimed', 'observed', 'derived', 'attested')
            ),
            CONSTRAINT ck_vash_ledger_events_hash_length
                CHECK (octet_length(event_hash) = 32),
            CONSTRAINT ck_vash_ledger_events_payload_object
                CHECK (jsonb_typeof(payload) = 'object')
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_vash_ledger_events_idempotency "
        "ON vash.ledger_events(stream_id, producer_id, producer_instance_key, idempotency_key) "
        "WHERE idempotency_key IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_stream_cursor "
        "ON vash.ledger_events(stream_id, stream_seq DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_request_cursor "
        "ON vash.ledger_events(request_id, stream_id, stream_seq DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_work_item_cursor "
        "ON vash.ledger_events(work_item_id, stream_id, stream_seq DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_segment_cursor "
        "ON vash.ledger_events(model_segment_id, stream_id, stream_seq DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_model_cursor "
        "ON vash.ledger_events(model_configuration_id, stream_id, stream_seq DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_type_time "
        "ON vash.ledger_events(event_type, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_profile_scope "
        "ON vash.ledger_events(profile_scope_id, event_type, stream_id, stream_seq DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_payload_gin "
        "ON vash.ledger_events USING GIN(payload jsonb_path_ops)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_producer_time "
        "ON vash.ledger_events(producer_id, received_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_vash_ledger_events_assurance "
        "ON vash.ledger_events(assurance_grade, event_type, received_at DESC)"
    )

    op.execute(
        """
        CREATE TABLE vash.model_tier_assessments (
            tier_assessment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            profile_scope_id TEXT NOT NULL,
            model_configuration_id UUID NOT NULL
                REFERENCES vash.model_configurations(model_configuration_id)
                ON DELETE RESTRICT,
            capability_axis TEXT NOT NULL,
            tier_level SMALLINT NOT NULL,
            evidence_basis TEXT NOT NULL,
            confidence NUMERIC(5,4),
            assessment_version TEXT NOT NULL,
            source_event_id UUID
                REFERENCES vash.ledger_events(event_id) ON DELETE RESTRICT,
            notes JSONB NOT NULL DEFAULT '{}'::jsonb,
            assessed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_vash_model_tier_assessments_axis CHECK (capability_axis IN (
                'reasoning_diagnosis', 'software_engineering',
                'tool_execution', 'context_instruction_reliability'
            )),
            CONSTRAINT ck_vash_model_tier_assessments_level CHECK (tier_level BETWEEN 0 AND 4),
            CONSTRAINT ck_vash_model_tier_assessments_evidence_basis CHECK (
                evidence_basis IN ('benchmark_prior', 'controlled', 'observed', 'human_assessed', 'mixed')
            ),
            CONSTRAINT ck_vash_model_tier_assessments_confidence
                CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
            CONSTRAINT ck_vash_model_tier_assessments_notes_object
                CHECK (jsonb_typeof(notes) = 'object')
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_vash_model_tier_assessments_lookup "
        "ON vash.model_tier_assessments(" 
        "profile_scope_id, model_configuration_id, capability_axis, assessed_at DESC)"
    )


def downgrade() -> None:
    # Reverse dependency order. No CASCADE: unexpected dependants must stop the
    # downgrade rather than being removed silently.
    op.execute("DROP TABLE vash.model_tier_assessments")
    op.execute("DROP TABLE vash.ledger_events")
    op.execute("DROP TABLE vash.event_stream_counters")
    op.execute("DROP TABLE vash.resource_reservations")
    op.execute("DROP TABLE vash.model_resource_pools")
    op.execute("DROP TABLE vash.resource_pools")
    op.execute("DROP TABLE vash.producer_event_permissions")
    op.execute("DROP TABLE vash.producer_registry")
    op.execute(
        "DROP INDEX ix_vash_model_configurations_source_profile"
    )
    op.execute(
        "ALTER TABLE vash.model_configurations "
        "DROP COLUMN source_engine_profile_id"
    )
    op.execute("DROP INDEX ix_vash_agent_definitions_source_agent")
    op.execute(
        "ALTER TABLE vash.agent_definitions DROP COLUMN source_agent_id"
    )
