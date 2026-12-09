"""SQLAlchemy models for the Stage 1 Vash supporting foundation.

These models represent persisted records only. Recorder behavior, event hashing,
producer authentication, resource forecasting and workflow decisions belong to
later stages and are deliberately not implemented here.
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
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import BYTEA, JSONB, UUID

from app.database.session import Base

SCHEMA = "vash"
JSON_OBJECT_DEFAULT = text("'{}'::jsonb")


class ProducerRegistry(Base):
    """Authenticated event-source identity resolved by the trusted API."""

    __tablename__ = "producer_registry"
    __table_args__ = (
        UniqueConstraint(
            "profile_scope_id",
            "producer_key",
            name="uq_vash_producer_registry_scope_key",
        ),
        UniqueConstraint(
            "profile_scope_id",
            "authenticated_subject",
            name="uq_vash_producer_registry_scope_subject",
        ),
        CheckConstraint(
            "producer_kind IN ('agent', 'runtime_adapter', 'provider_adapter', "
            "'verification_collector', 'orchestrator', 'supervisor', 'profiler', "
            "'human', 'system')",
            name="ck_vash_producer_registry_kind",
        ),
        {"schema": SCHEMA},
    )

    producer_id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    profile_scope_id = Column(Text, nullable=False)
    producer_key = Column(Text, nullable=False)
    producer_kind = Column(Text, nullable=False)
    authenticated_subject = Column(Text, nullable=False)
    authentication_method = Column(Text, nullable=False)
    enabled = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ProducerInstance(Base):
    """A registered installation/instance of an authenticated event producer.

    The instance key is a stable identity chosen when the installation is
    registered.  It is deliberately separate from ``ProducerRegistry`` identity
    and is never supplied by an event submission.  Trusted server-side code
    resolves it and the Recorder verifies that the instance belongs to the
    authenticated producer before accepting an event.
    """

    __tablename__ = "producer_instances"
    __table_args__ = (
        UniqueConstraint(
            "producer_id",
            "producer_instance_key",
            name="uq_vash_producer_instances_producer_key",
        ),
        CheckConstraint(
            "length(btrim(producer_instance_key)) > 0",
            name="ck_vash_producer_instances_key_not_blank",
        ),
        Index(
            "ix_vash_producer_instances_producer_enabled",
            "producer_id",
            "enabled",
        ),
        {"schema": SCHEMA},
    )

    producer_instance_id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )
    producer_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.producer_registry.producer_id",
            name="fk_vash_producer_instances_producer",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    producer_instance_key = Column(Text, nullable=False)
    enabled = Column(Boolean, nullable=False, server_default=text("true"))
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ProducerEventPermission(Base):
    """Server-assigned provenance and assurance permissions for an event source."""

    __tablename__ = "producer_event_permissions"
    __table_args__ = (
        UniqueConstraint(
            "producer_id",
            "event_type_prefix",
            name="uq_vash_producer_event_permissions_prefix",
        ),
        CheckConstraint(
            "trust_class IN ('provider_observed', 'runtime_observed', 'system_observed', "
            "'test_verified', 'orchestrator_assessed', 'agent_reported', "
            "'human_assessed', 'inferred', 'derived', 'stale_rejected')",
            name="ck_vash_producer_event_permissions_trust",
        ),
        CheckConstraint(
            "assurance_grade IN ('claimed', 'observed', 'derived', 'attested')",
            name="ck_vash_producer_event_permissions_assurance",
        ),
        {"schema": SCHEMA},
    )

    producer_event_permission_id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    producer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.producer_registry.producer_id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type_prefix = Column(Text, nullable=False)
    trust_class = Column(Text, nullable=False)
    assurance_grade = Column(Text, nullable=False)
    requires_fencing = Column(Boolean, nullable=False, server_default=text("false"))
    enabled = Column(Boolean, nullable=False, server_default=text("true"))


class ResourcePool(Base):
    """A shared hosted quota, provider rate-limit or local-capacity pool."""

    __tablename__ = "resource_pools"
    __table_args__ = (
        UniqueConstraint(
            "profile_scope_id", "pool_key", name="uq_vash_resource_pools_scope_key"
        ),
        CheckConstraint(
            "pool_kind IN ('hosted_quota', 'provider_rate_limit', 'local_capacity')",
            name="ck_vash_resource_pools_kind",
        ),
        CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name="ck_vash_resource_pools_metadata_object",
        ),
        Index(
            "ix_vash_resource_pools_scope_kind", "profile_scope_id", "pool_kind"
        ),
        {"schema": SCHEMA},
    )

    resource_pool_id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    profile_scope_id = Column(Text, nullable=False)
    pool_key = Column(Text, nullable=False)
    pool_kind = Column(Text, nullable=False)
    provider_account_key = Column(Text, nullable=True)
    window_kind = Column(Text, nullable=True)
    capacity_unit = Column(Text, nullable=False)
    capacity_limit = Column(Numeric(20, 6), nullable=True)
    latest_observed_remaining = Column(Numeric(20, 6), nullable=True)
    latest_observed_at = Column(DateTime(timezone=True), nullable=True)
    reset_at = Column(DateTime(timezone=True), nullable=True)
    metadata_json = Column("metadata", JSONB, nullable=False, server_default=JSON_OBJECT_DEFAULT)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ModelResourcePool(Base):
    """Time-bounded association between model configurations and shared pools."""

    __tablename__ = "model_resource_pools"
    __table_args__ = (
        CheckConstraint(
            "valid_until IS NULL OR valid_until > valid_from",
            name="ck_vash_model_resource_pools_valid_window",
        ),
        Index("ix_vash_model_resource_pools_pool", "resource_pool_id"),
        {"schema": SCHEMA},
    )

    model_configuration_id = Column(
        UUID(as_uuid=True),
        ForeignKey(
            "vash.model_configurations.model_configuration_id", ondelete="CASCADE"
        ),
        primary_key=True,
    )
    resource_pool_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.resource_pools.resource_pool_id", ondelete="CASCADE"),
        primary_key=True,
    )
    resource_role = Column(Text, nullable=False, server_default=text("'consumes'"))
    valid_from = Column(DateTime(timezone=True), primary_key=True, nullable=False, server_default=func.now())
    valid_until = Column(DateTime(timezone=True), nullable=True)


class ResourceReservation(Base):
    """Internal capacity hold; it is not proof of provider-side quota debit."""

    __tablename__ = "resource_reservations"
    __table_args__ = (
        CheckConstraint("reserved_amount >= 0", name="ck_vash_resource_reservations_amount"),
        CheckConstraint(
            "status IN ('active', 'consumed', 'released', 'expired', 'reconciled')",
            name="ck_vash_resource_reservations_status",
        ),
        CheckConstraint(
            "expires_at IS NULL OR expires_at > reserved_at",
            name="ck_vash_resource_reservations_expiry",
        ),
        CheckConstraint(
            "jsonb_typeof(metadata) = 'object'",
            name="ck_vash_resource_reservations_metadata_object",
        ),
        Index(
            "ix_vash_resource_reservations_active_pool",
            "resource_pool_id",
            "expires_at",
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "ix_vash_resource_reservations_request_time",
            "request_id",
            "reserved_at",
        ),
        {"schema": SCHEMA},
    )

    reservation_id = Column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    resource_pool_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.resource_pools.resource_pool_id", ondelete="RESTRICT"),
        nullable=False,
    )
    request_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.work_requests.request_id", ondelete="RESTRICT"),
        nullable=False,
    )
    work_item_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.work_items.work_item_id", ondelete="RESTRICT"),
        nullable=True,
    )
    agent_run_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.agent_runs.agent_run_id", ondelete="SET NULL"),
        nullable=True,
    )
    model_segment_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.model_segments.model_segment_id", ondelete="SET NULL"),
        nullable=True,
    )
    reserved_amount = Column(Numeric(20, 6), nullable=False)
    capacity_unit = Column(Text, nullable=False)
    status = Column(Text, nullable=False, server_default=text("'active'"))
    reserved_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=True)
    released_at = Column(DateTime(timezone=True), nullable=True)
    actual_reconciled_amount = Column(Numeric(20, 6), nullable=True)
    metadata_json = Column("metadata", JSONB, nullable=False, server_default=JSON_OBJECT_DEFAULT)


class EventStreamCounter(Base):
    """Durable per-stream committed cursor and latest hash projection."""

    __tablename__ = "event_stream_counters"
    __table_args__ = (
        CheckConstraint(
            "last_committed_sequence >= 0",
            name="ck_vash_event_stream_counters_sequence",
        ),
        {"schema": SCHEMA},
    )

    stream_id = Column(Text, primary_key=True)
    last_committed_sequence = Column(BigInteger, nullable=False, server_default=text("0"))
    last_event_hash = Column(BYTEA, nullable=True)


class LedgerEvent(Base):
    """Typed event record. Event ingestion and hash creation are Stage 2 work.

    Persisted rows are append-only at the database level: UPDATE and DELETE are
    rejected by a trigger.  Committed inserts emit a best-effort notification on
    the ``vash_ledger_events`` channel; that notification is a wake-up signal,
    not the authoritative event source.

    ``source`` is a snapshot of the trusted producer's registered
    ``producer_kind``; it is not derived from the producer key or from the
    producer-supplied original-source descriptor.  ``original_source_kind`` and
    ``original_source_identifier`` are the optional descriptive origin of the
    reported information and are distinct from producer identity and source
    category.  Both original-source columns are NULL when no descriptor was
    supplied.
    """

    __tablename__ = "ledger_events"
    __table_args__ = (
        UniqueConstraint("stream_id", "stream_seq", name="uq_vash_ledger_events_stream_seq"),
        CheckConstraint("stream_seq > 0", name="ck_vash_ledger_events_stream_seq_positive"),
        CheckConstraint("schema_version > 0", name="ck_vash_ledger_events_schema_version"),
        CheckConstraint(
            "trust_class IN ('provider_observed', 'runtime_observed', 'system_observed', "
            "'test_verified', 'orchestrator_assessed', 'agent_reported', "
            "'human_assessed', 'inferred', 'derived', 'stale_rejected')",
            name="ck_vash_ledger_events_trust_class",
        ),
        CheckConstraint(
            "assurance_grade IN ('claimed', 'observed', 'derived', 'attested')",
            name="ck_vash_ledger_events_assurance_grade",
        ),
        CheckConstraint(
            "octet_length(event_hash) = 32",
            name="ck_vash_ledger_events_hash_length",
        ),
        CheckConstraint(
            "jsonb_typeof(payload) = 'object'",
            name="ck_vash_ledger_events_payload_object",
        ),
        CheckConstraint(
            "original_source_kind IS NULL OR original_source_kind IN ("
            "'agent', 'runtime_adapter', 'provider_adapter', "
            "'verification_collector', 'orchestrator', 'supervisor', "
            "'profiler', 'human', 'system')",
            name="ck_vash_ledger_events_original_source_kind",
        ),
        CheckConstraint(
            "(original_source_kind IS NULL "
            "AND original_source_identifier IS NULL) "
            "OR (original_source_kind IS NOT NULL "
            "AND original_source_identifier IS NOT NULL)",
            name="ck_vash_ledger_events_original_source_pair",
        ),
        CheckConstraint(
            "original_source_identifier IS NULL "
            "OR char_length(original_source_identifier) BETWEEN 1 AND 255",
            name="ck_vash_ledger_events_original_source_identifier_length",
        ),
        Index("ix_vash_ledger_events_stream_cursor", "stream_id", text("stream_seq DESC")),
        Index("ix_vash_ledger_events_request_cursor", "request_id", "stream_id", text("stream_seq DESC")),
        Index("ix_vash_ledger_events_work_item_cursor", "work_item_id", "stream_id", text("stream_seq DESC")),
        Index("ix_vash_ledger_events_segment_cursor", "model_segment_id", "stream_id", text("stream_seq DESC")),
        Index("ix_vash_ledger_events_model_cursor", "model_configuration_id", "stream_id", text("stream_seq DESC")),
        Index("ix_vash_ledger_events_type_time", "event_type", text("occurred_at DESC")),
        Index("ix_vash_ledger_events_profile_scope", "profile_scope_id", "event_type", "stream_id", text("stream_seq DESC")),
        Index("ix_vash_ledger_events_payload_gin", "payload", postgresql_using="gin", postgresql_ops={"payload": "jsonb_path_ops"}),
        Index("ix_vash_ledger_events_producer_time", "producer_id", text("received_at DESC")),
        Index("ix_vash_ledger_events_assurance", "assurance_grade", "event_type", text("received_at DESC")),
        Index(
            "uq_vash_ledger_events_idempotency",
            "stream_id",
            "producer_id",
            "producer_instance_key",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        {"schema": SCHEMA},
    )

    event_id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    stream_id = Column(Text, nullable=False)
    stream_seq = Column(BigInteger, nullable=False)
    producer_instance_key = Column(Text, nullable=False)
    producer_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.producer_registry.producer_id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type = Column(Text, nullable=False)
    schema_version = Column(Integer, nullable=False, server_default=text("1"))
    source = Column(Text, nullable=False)
    original_source_kind = Column(Text, nullable=True)
    original_source_identifier = Column(Text, nullable=True)
    trust_class = Column(Text, nullable=False)
    assurance_grade = Column(Text, nullable=False)
    requires_fencing = Column(Boolean, nullable=False, server_default=text("false"))
    previous_event_hash = Column(BYTEA, nullable=True)
    event_hash = Column(BYTEA, nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False)
    received_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    profile_scope_id = Column(Text, nullable=True)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT"), nullable=True)
    request_id = Column(UUID(as_uuid=True), ForeignKey("vash.work_requests.request_id", ondelete="RESTRICT"), nullable=True)
    work_item_id = Column(UUID(as_uuid=True), ForeignKey("vash.work_items.work_item_id", ondelete="RESTRICT"), nullable=True)
    task_revision_id = Column(UUID(as_uuid=True), ForeignKey("vash.task_revisions.task_revision_id", ondelete="RESTRICT"), nullable=True)
    cycle_id = Column(UUID(as_uuid=True), ForeignKey("vash.execution_cycles.cycle_id", ondelete="RESTRICT"), nullable=True)
    agent_run_id = Column(UUID(as_uuid=True), ForeignKey("vash.agent_runs.agent_run_id", ondelete="RESTRICT"), nullable=True)
    agent_definition_id = Column(UUID(as_uuid=True), ForeignKey("vash.agent_definitions.agent_definition_id", ondelete="RESTRICT"), nullable=True)
    model_configuration_id = Column(UUID(as_uuid=True), ForeignKey("vash.model_configurations.model_configuration_id", ondelete="RESTRICT"), nullable=True)
    model_segment_id = Column(UUID(as_uuid=True), ForeignKey("vash.model_segments.model_segment_id", ondelete="RESTRICT"), nullable=True)
    resource_pool_id = Column(UUID(as_uuid=True), ForeignKey("vash.resource_pools.resource_pool_id", ondelete="RESTRICT"), nullable=True)
    action_id = Column(UUID(as_uuid=True), ForeignKey("vash.actions.action_id", ondelete="RESTRICT"), nullable=True)
    attempt_id = Column(UUID(as_uuid=True), ForeignKey("vash.action_attempts.action_attempt_id", ondelete="RESTRICT"), nullable=True)
    fencing_token = Column(BigInteger, nullable=True)
    idempotency_key = Column(Text, nullable=True)
    correlation_id = Column(UUID(as_uuid=True), nullable=True)
    causation_event_id = Column(UUID(as_uuid=True), ForeignKey("vash.ledger_events.event_id", ondelete="RESTRICT"), nullable=True)
    payload = Column(JSONB, nullable=False, server_default=JSON_OBJECT_DEFAULT)


class ModelTierAssessment(Base):
    """Versioned, axis-specific model capability assessment."""

    __tablename__ = "model_tier_assessments"
    __table_args__ = (
        CheckConstraint(
            "capability_axis IN ('reasoning_diagnosis', 'software_engineering', "
            "'tool_execution', 'context_instruction_reliability')",
            name="ck_vash_model_tier_assessments_axis",
        ),
        CheckConstraint("tier_level BETWEEN 0 AND 4", name="ck_vash_model_tier_assessments_level"),
        CheckConstraint(
            "evidence_basis IN ('benchmark_prior', 'controlled', 'observed', 'human_assessed', 'mixed')",
            name="ck_vash_model_tier_assessments_evidence_basis",
        ),
        CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0 AND 1",
            name="ck_vash_model_tier_assessments_confidence",
        ),
        CheckConstraint(
            "jsonb_typeof(notes) = 'object'",
            name="ck_vash_model_tier_assessments_notes_object",
        ),
        Index(
            "ix_vash_model_tier_assessments_lookup",
            "profile_scope_id",
            "model_configuration_id",
            "capability_axis",
            text("assessed_at DESC"),
        ),
        {"schema": SCHEMA},
    )

    tier_assessment_id = Column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    profile_scope_id = Column(Text, nullable=False)
    model_configuration_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.model_configurations.model_configuration_id", ondelete="RESTRICT"),
        nullable=False,
    )
    capability_axis = Column(Text, nullable=False)
    tier_level = Column(SmallInteger, nullable=False)
    evidence_basis = Column(Text, nullable=False)
    confidence = Column(Numeric(5, 4), nullable=True)
    assessment_version = Column(Text, nullable=False)
    source_event_id = Column(
        UUID(as_uuid=True),
        ForeignKey("vash.ledger_events.event_id", ondelete="RESTRICT"),
        nullable=True,
    )
    notes = Column(JSONB, nullable=False, server_default=JSON_OBJECT_DEFAULT)
    assessed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
