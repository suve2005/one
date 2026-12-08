"""Shared, versioned Vash event submission contract.

This module defines the untrusted producer-facing shape of an event.  It does
not persist events, allocate stream sequences, assign hashes, resolve producer
identity or apply producer permissions; those responsibilities belong to the
trusted Recorder boundary in ``app.services.vash_recorder``.

Producer-controlled submissions are deliberately limited to descriptive event
data.  Trusted fields such as the producer identity, stream identity, trust
class, assurance grade and received timestamp are assigned by backend code.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.vash_event_hashing import CanonicalizationError, canonicalize_json

# Version of the submission contract itself.  ``schema_version`` on an event
# selects the event-type payload contract and is validated against the set of
# versions the Recorder currently accepts.
EVENT_CONTRACT_VERSION: Final[int] = 1
SUPPORTED_SCHEMA_VERSIONS: Final[frozenset[int]] = frozenset({1})

MAX_EVENT_TYPE_LENGTH: Final[int] = 255
MAX_EVENT_PAYLOAD_BYTES: Final[int] = 64 * 1024
MAX_IDEMPOTENCY_KEY_LENGTH: Final[int] = 255
MAX_ORIGINAL_SOURCE_IDENTIFIER_LENGTH: Final[int] = 255

# Top-level fields that only trusted backend code may assign.  Rejecting these
# explicitly gives a clearer error than a generic "extra field" failure.
RECORDER_CONTROLLED_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "producer_id",
        "producer_key",
        "producer_kind",
        "producer_instance_key",
        "stream_id",
        "stream_seq",
        "source",
        "trust_class",
        "assurance_grade",
        "requires_fencing",
        "fencing_token",
        "received_at",
        "event_id",
        "event_hash",
        "previous_event_hash",
        "payload_hash",
        "profile_scope_id",
    }
)

_EVENT_TYPE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$"
)

OriginalSourceKind = Literal[
    "agent",
    "runtime_adapter",
    "provider_adapter",
    "verification_collector",
    "orchestrator",
    "supervisor",
    "profiler",
    "human",
    "system",
]


class EventOriginalSource(BaseModel):
    """Descriptive origin of the information carried by an event.

    This is intentionally separate from the authenticated producer identity.
    A runtime adapter that forwards an agent report remains the authenticated
    producer, while the agent described here can remain the original source.
    This descriptor is producer-supplied metadata and must never be used to
    assign trust.
    """

    model_config = ConfigDict(extra="forbid")

    kind: OriginalSourceKind = Field(
        ...,
        description="The kind of original information source.",
    )
    identifier: str = Field(
        ...,
        min_length=1,
        max_length=MAX_ORIGINAL_SOURCE_IDENTIFIER_LENGTH,
        description="A bounded identifier for the original information source.",
    )


class EventSubmission(BaseModel):
    """The shared event submission contract accepted by the Recorder.

    The model rejects recorder-controlled fields and unknown fields.  It does
    not resolve producer identity or permissions; those checks happen inside
    the trusted Recorder service after this contract has been validated.
    """

    model_config = ConfigDict(extra="forbid")

    event_type: str = Field(
        ...,
        min_length=3,
        max_length=MAX_EVENT_TYPE_LENGTH,
        description=(
            "Dotted, lowercase event type such as 'agent.report.completed'. "
            "Producer permissions match this value by complete dot-delimited "
            "prefix segments."
        ),
    )
    schema_version: int = Field(
        ...,
        ge=1,
        description="Version of the event contract used by this submission.",
    )
    occurred_at: datetime = Field(
        ...,
        description="Timezone-aware time at which the event occurred.",
    )
    project_id: UUID = Field(
        ...,
        description="Project that owns the V1 event stream.",
    )

    # Related Vash records.  Supplying an identifier does not grant trust; the
    # Recorder verifies that the record exists and belongs to the submitted
    # project/request hierarchy before accepting the event.
    request_id: UUID | None = None
    work_item_id: UUID | None = None
    task_revision_id: UUID | None = None
    cycle_id: UUID | None = None
    agent_run_id: UUID | None = None
    agent_definition_id: UUID | None = None
    model_configuration_id: UUID | None = None
    model_segment_id: UUID | None = None
    resource_pool_id: UUID | None = None
    action_id: UUID | None = None
    attempt_id: UUID | None = None
    correlation_id: UUID | None = None
    causation_event_id: UUID | None = None

    idempotency_key: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_IDEMPOTENCY_KEY_LENGTH,
        description="Optional bounded producer idempotency key.",
    )
    original_source: EventOriginalSource | None = Field(
        default=None,
        description=(
            "Optional descriptive origin of the reported information, kept "
            "separate from the authenticated producer."
        ),
    )
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Structured JSON object carried by the event. Limited to "
            f"{MAX_EVENT_PAYLOAD_BYTES} canonical UTF-8 bytes and values "
            "supported by the Ledger canonical JSON representation."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_recorder_controlled_fields(cls, value: Any) -> Any:
        if isinstance(value, Mapping):
            supplied = sorted(RECORDER_CONTROLLED_FIELDS.intersection(value))
            if supplied:
                joined = ", ".join(supplied)
                raise ValueError(
                    "recorder-controlled fields may not be supplied by a "
                    f"producer: {joined}"
                )
        return value

    @field_validator("event_type")
    @classmethod
    def _validate_event_type(cls, value: str) -> str:
        if not _EVENT_TYPE_PATTERN.fullmatch(value):
            raise ValueError(
                "event_type must be a dotted lowercase identifier with at "
                "least two segments, for example 'agent.report.completed'"
            )
        return value

    @field_validator("occurred_at")
    @classmethod
    def _require_timezone_aware_occurrence(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must include timezone information")
        return value

    @field_validator("idempotency_key")
    @classmethod
    def _reject_blank_idempotency_key(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("idempotency_key may not be blank")
        return value

    @field_validator("payload", mode="before")
    @classmethod
    def _validate_payload_is_canonical_json(cls, value: Any) -> Any:
        # Validate the raw value before Pydantic's ``dict[str, Any]`` coercion
        # can convert a list of pairs, non-string keys or other ambiguous input
        # into a different representation.
        if not isinstance(value, Mapping):
            raise ValueError("payload must be a JSON object")

        try:
            encoded = canonicalize_json(value)
        except CanonicalizationError as exc:
            raise ValueError(
                "payload must contain only JSON-compatible values that can "
                f"be canonically serialized: {exc}"
            ) from exc

        if len(encoded) > MAX_EVENT_PAYLOAD_BYTES:
            raise ValueError(
                "payload exceeds the maximum size of "
                f"{MAX_EVENT_PAYLOAD_BYTES} canonical UTF-8 bytes"
            )
        return value

    @model_validator(mode="after")
    def _require_supported_schema_version(self) -> "EventSubmission":
        if self.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            supported = ", ".join(str(item) for item in sorted(SUPPORTED_SCHEMA_VERSIONS))
            raise ValueError(
                f"unsupported schema_version {self.schema_version}; "
                f"supported versions: {supported}"
            )
        return self
