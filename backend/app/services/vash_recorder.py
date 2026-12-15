"""Trusted Recorder validation boundary for Stage 2 Vash event submissions.

The service resolves the authenticated producer against ``producer_registry``,
resolves the submitted producer installation against ``producer_instances``,
applies the producer's event permissions, validates project/reference
relationships and returns a trusted envelope for later persistence.

Producer identity and producer-instance identity are both server-side
decisions.  ``ProducerContext`` is constructed by trusted backend code after the
caller's authentication boundary has established which producer is acting; it
is never deserialized from an event request body.  The instance lookup is scoped
to the resolved producer, so an installation key can never select another
producer's instance.

The same module also owns transactional event persistence: it allocates the
per-stream sequence and previous hash under a row lock on
``event_stream_counters``, computes the approved event hash and inserts the
event in the same transaction.  Database-backed idempotency uses the existing
partial unique index as the authoritative concurrency guarantee.
``append_event()`` owns its commit for standalone Stage 2 callers, while
``append_event_in_transaction()`` lets a trusted service such as the
Action/Attempt lifecycle commit a projection change and its Ledger event
atomically.  Notifications and any broader ingestion/authentication boundary
remain out of scope.

V1 limitations
--------------
``profile_scope_id`` is preserved from the trusted producer registry as the
producer's assigned scope.  It is not a project/profile relationship proof, and
this package does not enforce project-to-profile consistency.  Fenced events
require an internal ``ExecutionAuthority`` created by the Stage 3B lease
service; the Recorder re-validates that authority against the persisted lease
row (active, unexpired by database time, matching owner/token/workspace/scope)
and injects the trusted token itself.  A producer submission can never supply a
fencing token.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.models.vash_foundation import LedgerEvent
from app.schemas.vash_events import EventOriginalSource, EventSubmission
from app.services.vash_authority import (
    AuthorityValidationError,
    ExecutionAuthority,
    lock_valid_authority,
)
from app.services.vash_event_hashing import (
    CanonicalLedgerEvent,
    canonical_timestamp,
    canonicalize_json,
    compute_event_hash,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.repositories.vash import VashRepository


_EVENT_TYPE_PREFIX_PATTERN = re.compile(
    r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$"
)

# PostgreSQL raises SQLSTATE 23505 for unique violations.  The constraint name
# distinguishes the idempotency index from the stream-sequence unique
# constraint and every other integrity constraint on the event table.
_UNIQUE_VIOLATION_SQLSTATE = "23505"
_IDEMPOTENCY_UNIQUE_INDEX = "uq_vash_ledger_events_idempotency"

# Producer-submitted fields that define equivalent content for a retry using
# the same idempotency identity.  Server-assigned values (stream sequence,
# predecessor hash, event hash, event id, received_at and the trusted
# provenance fields resolved from the producer registry) are deliberately
# excluded.
_SUBMISSION_CONTENT_FIELDS = (
    "event_type",
    "schema_version",
    "occurred_at",
    "project_id",
    "request_id",
    "work_item_id",
    "task_revision_id",
    "cycle_id",
    "agent_run_id",
    "agent_definition_id",
    "model_configuration_id",
    "model_segment_id",
    "resource_pool_id",
    "action_id",
    "attempt_id",
    "correlation_id",
    "causation_event_id",
    "idempotency_key",
    "original_source_kind",
    "original_source_identifier",
)


class RecorderValidationError(ValueError):
    """A submission was rejected by the trusted Recorder boundary."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        field: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.field = field


class RecorderIdempotencyConflictError(RecorderValidationError):
    """An idempotency identity was reused with different submitted content."""

    def __init__(
        self,
        *,
        stream_id: str,
        idempotency_key: str,
        existing_event_id: UUID,
    ) -> None:
        super().__init__(
            "idempotency_conflict",
            f"idempotency_key {idempotency_key!r} in stream {stream_id!r} was "
            "already used by an event with different content",
            field="idempotency_key",
        )
        self.existing_event_id = existing_event_id


@dataclass(frozen=True, slots=True)
class ProducerContext:
    """Server-created identity of the authenticated event submitter.

    This object is constructed by trusted backend code.  It must never be
    deserialized from an event request body.  For in-process Python services
    the registered ``producer_id`` identifies the producer; the optional
    authenticated subject can be supplied when a trusted adapter has already
    authenticated a subject and wants the Recorder to confirm the registry
    mapping.

    ``producer_instance_key`` identifies the registered installation acting on
    behalf of that producer.  The Recorder verifies the instance belongs to the
    producer and is enabled.  Different installations of the same producer use
    different instance keys, and the same installation keeps its key across
    process restarts.
    """

    producer_id: UUID
    producer_instance_key: str
    authenticated_subject: str | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.producer_instance_key, str)
            or not self.producer_instance_key.strip()
        ):
            raise ValueError(
                "producer_instance_key must be a non-blank registered "
                "producer instance key"
            )


@dataclass(frozen=True, slots=True)
class ValidatedEvent:
    """Trusted envelope produced after producer and reference validation."""

    submission: EventSubmission
    stream_id: str
    producer_id: UUID
    producer_key: str
    producer_instance_key: str
    producer_kind: str
    profile_scope_id: str
    producer_event_permission_id: UUID
    trust_class: str
    assurance_grade: str
    requires_fencing: bool
    fencing_token: int | None = None

    @property
    def source(self) -> str:
        """Return the persisted ``source`` snapshot.

        V1 defines this as the trusted ``producer_registry.producer_kind`` of
        the producer resolved by the Recorder.  It is independent of the
        producer key and of the producer-supplied original-source descriptor.
        """

        return self.producer_kind

    @property
    def event_type(self) -> str:
        return self.submission.event_type

    @property
    def schema_version(self) -> int:
        return self.submission.schema_version

    @property
    def occurred_at(self) -> datetime:
        return self.submission.occurred_at

    @property
    def project_id(self) -> UUID:
        return self.submission.project_id

    @property
    def idempotency_key(self) -> str | None:
        return self.submission.idempotency_key

    @property
    def original_source(self) -> EventOriginalSource | None:
        return self.submission.original_source

    @property
    def original_source_kind(self) -> str | None:
        """Return the persisted original-source kind, or ``None`` if absent."""

        if self.submission.original_source is None:
            return None
        return self.submission.original_source.kind

    @property
    def original_source_identifier(self) -> str | None:
        """Return the persisted original-source identifier, or ``None``."""

        if self.submission.original_source is None:
            return None
        return self.submission.original_source.identifier

    @property
    def payload(self) -> dict[str, Any]:
        return self.submission.payload


def project_stream_id(project_id: UUID) -> str:
    """Return the agreed V1 one-stream-per-project identity."""

    return f"project:{project_id}"


def normalize_event_type_prefix(prefix: str) -> str:
    """Remove one optional trailing dot without broadening the prefix."""

    return prefix[:-1] if prefix.endswith(".") else prefix


def event_type_prefix_matches(prefix: str, event_type: str) -> bool:
    """Match an event type at a complete dot-delimited prefix boundary.

    A permission prefix of ``runtime`` matches ``runtime.started`` and
    ``runtime`` itself, but never ``runtime_observer.started`` or
    ``runtimex.started``.  A single trailing dot is accepted for readability;
    malformed prefixes never match.
    """

    normalized = normalize_event_type_prefix(prefix)
    if not normalized or not _EVENT_TYPE_PREFIX_PATTERN.fullmatch(normalized):
        return False
    return event_type == normalized or event_type.startswith(normalized + ".")


def _is_idempotency_unique_violation(exc: IntegrityError) -> bool:
    """Return whether ``exc`` is the ledger-event idempotency duplicate.

    Duplicate recovery is only safe for the partial unique index that defines
    the idempotency identity.  Other integrity failures, including the
    stream-sequence unique constraint, must not be reclassified as a
    successful retry.  The check uses the PostgreSQL SQLSTATE and the
    constraint/index name reported by the driver; if that information is not
    available, the error is treated as unrelated.
    """

    orig = getattr(exc, "orig", None)
    if orig is None:
        return False

    sqlstate = getattr(orig, "sqlstate", None) or getattr(
        orig, "pgcode", None
    )
    if sqlstate != _UNIQUE_VIOLATION_SQLSTATE:
        return False

    diag = getattr(orig, "diag", None)
    if diag is None:
        return False
    return getattr(diag, "constraint_name", None) == _IDEMPOTENCY_UNIQUE_INDEX


class RecorderValidationService:
    """Validates event submissions for the trusted Recorder boundary."""

    # --- Construction ---
    def __init__(self, repository: "VashRepository") -> None:
        self.repository = repository

    @classmethod
    def from_session(cls, db: "Session") -> "RecorderValidationService":
        from app.repositories.vash import VashRepository

        return cls(VashRepository(db))

    # --- Validation ---
    def validate(
        self,
        submission: EventSubmission,
        producer_context: ProducerContext,
        *,
        execution_authority: ExecutionAuthority | None = None,
    ) -> ValidatedEvent:
        producer = self._resolve_producer(producer_context)
        producer_instance = self._resolve_producer_instance(
            producer, producer_context
        )
        permission = self._resolve_permission(producer, submission.event_type)

        if permission.requires_fencing and execution_authority is None:
            raise RecorderValidationError(
                "fencing_authority_required",
                "event type requires fencing, and no validated internal "
                "execution authority was supplied",
                field="fencing_token",
            )

        fencing_token: int | None = None
        if execution_authority is not None:
            self._validate_execution_authority(
                submission, execution_authority
            )
            if permission.requires_fencing:
                fencing_token = execution_authority.fencing_token

        if self.repository.get_project(submission.project_id) is None:
            raise RecorderValidationError(
                "project_not_found",
                f"project {submission.project_id} does not exist",
                field="project_id",
            )
        self._validate_references(submission)

        return ValidatedEvent(
            submission=submission,
            stream_id=project_stream_id(submission.project_id),
            producer_id=producer.producer_id,
            producer_key=producer.producer_key,
            producer_instance_key=producer_instance.producer_instance_key,
            producer_kind=producer.producer_kind,
            profile_scope_id=producer.profile_scope_id,
            producer_event_permission_id=(
                permission.producer_event_permission_id
            ),
            trust_class=permission.trust_class,
            assurance_grade=permission.assurance_grade,
            requires_fencing=bool(permission.requires_fencing),
            fencing_token=fencing_token,
        )

    def _validate_execution_authority(
        self,
        submission: EventSubmission,
        authority: ExecutionAuthority,
    ) -> None:
        """Re-validate trusted authority against persisted lease state.

        The lease row is locked and checked using database time, so an expired,
        released or superseded lease cannot authorize this event.  The token is
        injected by the caller from ``authority``; it is never read from the
        submission.
        """

        if submission.agent_run_id is None:
            raise RecorderValidationError(
                "execution_authority_mismatch",
                "an event carrying execution authority must identify its "
                "agent_run_id",
                field="agent_run_id",
            )
        if submission.agent_run_id != authority.agent_run_id:
            raise RecorderValidationError(
                "execution_authority_mismatch",
                "submitted agent_run_id does not match the execution authority",
                field="agent_run_id",
            )
        if (
            submission.work_item_id is not None
            and submission.work_item_id != authority.work_item_id
        ):
            raise RecorderValidationError(
                "execution_authority_mismatch",
                "submitted work_item_id does not match the execution authority",
                field="work_item_id",
            )
        if (
            submission.request_id is not None
            and submission.request_id != authority.request_id
        ):
            raise RecorderValidationError(
                "execution_authority_mismatch",
                "submitted request_id does not match the execution authority",
                field="request_id",
            )

        try:
            lock_valid_authority(self.repository, authority)
        except AuthorityValidationError as exc:
            raise RecorderValidationError(
                exc.code,
                str(exc),
                field=exc.field,
            ) from exc

    def _resolve_producer(self, producer_context: ProducerContext) -> Any:
        producer = self.repository.get_producer(producer_context.producer_id)
        if producer is None:
            raise RecorderValidationError(
                "producer_not_found",
                f"producer {producer_context.producer_id} is not registered",
                field="producer_id",
            )

        if not producer.enabled:
            raise RecorderValidationError(
                "producer_disabled",
                f"producer {producer.producer_id} is disabled",
                field="producer_id",
            )

        if (
            producer_context.authenticated_subject is not None
            and producer_context.authenticated_subject
            != producer.authenticated_subject
        ):
            raise RecorderValidationError(
                "producer_identity_mismatch",
                "the authenticated subject does not match the registered "
                "producer identity",
                field="producer_id",
            )

        return producer

    def _resolve_producer_instance(
        self,
        producer: Any,
        producer_context: ProducerContext,
    ) -> Any:
        producer_instance = self.repository.get_producer_instance(
            producer.producer_id,
            producer_context.producer_instance_key,
        )
        if producer_instance is None:
            raise RecorderValidationError(
                "producer_instance_not_found",
                "producer instance "
                f"{producer_context.producer_instance_key!r} is not registered "
                f"for producer {producer.producer_id}",
                field="producer_instance_key",
            )

        # Defence in depth: the repository scopes the lookup by producer, but a
        # mismatched record must never be accepted if that contract changes.
        if producer_instance.producer_id != producer.producer_id:
            raise RecorderValidationError(
                "producer_instance_owner_mismatch",
                "the resolved producer instance belongs to a different "
                "producer",
                field="producer_instance_key",
            )

        if not producer_instance.enabled:
            raise RecorderValidationError(
                "producer_instance_disabled",
                f"producer instance {producer_instance.producer_instance_id} "
                "is disabled",
                field="producer_instance_key",
            )

        return producer_instance

    def _resolve_permission(self, producer: Any, event_type: str) -> Any:
        permissions = list(
            self.repository.list_producer_permissions(producer.producer_id)
        )
        matching = [
            permission
            for permission in permissions
            if event_type_prefix_matches(
                permission.event_type_prefix, event_type
            )
        ]

        if not matching:
            raise RecorderValidationError(
                "permission_denied",
                f"producer {producer.producer_id} has no permission covering "
                f"event type {event_type!r}",
                field="event_type",
            )

        enabled = [permission for permission in matching if permission.enabled]
        if not enabled:
            raise RecorderValidationError(
                "permission_disabled",
                f"producer {producer.producer_id} has only disabled "
                f"permissions covering event type {event_type!r}",
                field="event_type",
            )

        enabled.sort(
            key=lambda permission: (
                -len(normalize_event_type_prefix(permission.event_type_prefix)),
                str(permission.producer_event_permission_id),
            )
        )
        return enabled[0]

    def _validate_references(self, submission: EventSubmission) -> None:
        project_id = submission.project_id

        request = None
        if submission.request_id is not None:
            request = self._require(
                self.repository.get_work_request(submission.request_id),
                "request_id",
                submission.request_id,
            )
            if request.project_id != project_id:
                self._mismatch(
                    "request_id",
                    submission.request_id,
                    "belongs to a different project",
                )

        work_item = None
        if submission.work_item_id is not None:
            work_item = self._require(
                self.repository.get_work_item(submission.work_item_id),
                "work_item_id",
                submission.work_item_id,
            )
            if work_item.project_id != project_id:
                self._mismatch(
                    "work_item_id",
                    submission.work_item_id,
                    "belongs to a different project",
                )
            if request is not None and work_item.request_id != request.request_id:
                self._mismatch(
                    "work_item_id",
                    submission.work_item_id,
                    "belongs to a different request",
                )
            if request is None:
                self._require_request_for_project(
                    work_item.request_id, project_id, "work_item_id"
                )

        resolved_request_id = (
            request.request_id
            if request is not None
            else (work_item.request_id if work_item is not None else None)
        )

        task_revision = None
        if submission.task_revision_id is not None:
            task_revision = self._require(
                self.repository.get_task_revision(submission.task_revision_id),
                "task_revision_id",
                submission.task_revision_id,
            )
            if work_item is not None:
                if task_revision.work_item_id != work_item.work_item_id:
                    self._mismatch(
                        "task_revision_id",
                        submission.task_revision_id,
                        "belongs to a different work item",
                    )
            else:
                revision_work_item = self._require(
                    self.repository.get_work_item(task_revision.work_item_id),
                    "task_revision_id",
                    submission.task_revision_id,
                )
                if revision_work_item.project_id != project_id:
                    self._mismatch(
                        "task_revision_id",
                        submission.task_revision_id,
                        "belongs to a different project",
                    )
                if (
                    resolved_request_id is not None
                    and revision_work_item.request_id != resolved_request_id
                ):
                    self._mismatch(
                        "task_revision_id",
                        submission.task_revision_id,
                        "belongs to a different request",
                    )
                if request is None:
                    self._require_request_for_project(
                        revision_work_item.request_id,
                        project_id,
                        "task_revision_id",
                    )

        cycle = None
        if submission.cycle_id is not None:
            cycle = self._require(
                self.repository.get_execution_cycle(submission.cycle_id),
                "cycle_id",
                submission.cycle_id,
            )
            if (
                resolved_request_id is not None
                and cycle.request_id != resolved_request_id
            ):
                self._mismatch(
                    "cycle_id",
                    submission.cycle_id,
                    "belongs to a different request",
                )
            self._require_request_for_project(
                cycle.request_id, project_id, "cycle_id"
            )

        agent_run = None
        if submission.agent_run_id is not None:
            agent_run = self._require(
                self.repository.get_agent_run(submission.agent_run_id),
                "agent_run_id",
                submission.agent_run_id,
            )
            if (
                resolved_request_id is not None
                and agent_run.request_id != resolved_request_id
            ):
                self._mismatch(
                    "agent_run_id",
                    submission.agent_run_id,
                    "belongs to a different request",
                )
            if (
                work_item is not None
                and agent_run.work_item_id != work_item.work_item_id
            ):
                self._mismatch(
                    "agent_run_id",
                    submission.agent_run_id,
                    "belongs to a different work item",
                )
            if (
                task_revision is not None
                and agent_run.task_revision_id
                != task_revision.task_revision_id
            ):
                self._mismatch(
                    "agent_run_id",
                    submission.agent_run_id,
                    "belongs to a different task revision",
                )
            if cycle is not None and agent_run.cycle_id != cycle.cycle_id:
                self._mismatch(
                    "agent_run_id",
                    submission.agent_run_id,
                    "belongs to a different execution cycle",
                )
            if work_item is None:
                run_work_item = self._require(
                    self.repository.get_work_item(agent_run.work_item_id),
                    "agent_run_id",
                    submission.agent_run_id,
                )
                if run_work_item.project_id != project_id:
                    self._mismatch(
                        "agent_run_id",
                        submission.agent_run_id,
                        "belongs to a different project",
                    )
                if (
                    resolved_request_id is not None
                    and run_work_item.request_id != resolved_request_id
                ):
                    self._mismatch(
                        "agent_run_id",
                        submission.agent_run_id,
                        "belongs to a different request",
                    )
            self._require_request_for_project(
                agent_run.request_id, project_id, "agent_run_id"
            )

        if submission.agent_definition_id is not None:
            self._require(
                self.repository.get_agent_definition(
                    submission.agent_definition_id
                ),
                "agent_definition_id",
                submission.agent_definition_id,
            )

        if submission.model_configuration_id is not None:
            self._require(
                self.repository.get_model_configuration(
                    submission.model_configuration_id
                ),
                "model_configuration_id",
                submission.model_configuration_id,
            )

        if submission.resource_pool_id is not None:
            self._require(
                self.repository.get_resource_pool(submission.resource_pool_id),
                "resource_pool_id",
                submission.resource_pool_id,
            )

        model_segment = None
        if submission.model_segment_id is not None:
            model_segment = self._require(
                self.repository.get_model_segment(submission.model_segment_id),
                "model_segment_id",
                submission.model_segment_id,
            )
            if (
                resolved_request_id is not None
                and model_segment.request_id != resolved_request_id
            ):
                self._mismatch(
                    "model_segment_id",
                    submission.model_segment_id,
                    "belongs to a different request",
                )
            if (
                work_item is not None
                and model_segment.work_item_id not in (
                    None,
                    work_item.work_item_id,
                )
            ):
                self._mismatch(
                    "model_segment_id",
                    submission.model_segment_id,
                    "belongs to a different work item",
                )
            if (
                task_revision is not None
                and model_segment.task_revision_id not in (
                    None,
                    task_revision.task_revision_id,
                )
            ):
                self._mismatch(
                    "model_segment_id",
                    submission.model_segment_id,
                    "belongs to a different task revision",
                )
            if (
                agent_run is not None
                and model_segment.agent_run_id
                not in (None, agent_run.agent_run_id)
            ):
                self._mismatch(
                    "model_segment_id",
                    submission.model_segment_id,
                    "belongs to a different agent run",
                )
            if (
                cycle is not None
                and model_segment.cycle_id not in (None, cycle.cycle_id)
            ):
                self._mismatch(
                    "model_segment_id",
                    submission.model_segment_id,
                    "belongs to a different execution cycle",
                )
            if (
                submission.model_configuration_id is not None
                and model_segment.model_configuration_id
                != submission.model_configuration_id
            ):
                self._mismatch(
                    "model_segment_id",
                    submission.model_segment_id,
                    "uses a different model configuration",
                )
            if model_segment.work_item_id is not None and work_item is None:
                segment_work_item = self._require(
                    self.repository.get_work_item(
                        model_segment.work_item_id
                    ),
                    "model_segment_id",
                    submission.model_segment_id,
                )
                if segment_work_item.project_id != project_id:
                    self._mismatch(
                        "model_segment_id",
                        submission.model_segment_id,
                        "belongs to a different project",
                    )
            self._require_request_for_project(
                model_segment.request_id, project_id, "model_segment_id"
            )

        action = None
        if submission.action_id is not None:
            action = self._require(
                self.repository.get_action(submission.action_id),
                "action_id",
                submission.action_id,
            )
            if (
                resolved_request_id is not None
                and action.request_id != resolved_request_id
            ):
                self._mismatch(
                    "action_id",
                    submission.action_id,
                    "belongs to a different request",
                )
            if (
                work_item is not None
                and action.work_item_id not in (None, work_item.work_item_id)
            ):
                self._mismatch(
                    "action_id",
                    submission.action_id,
                    "belongs to a different work item",
                )
            if (
                task_revision is not None
                and action.task_revision_id
                not in (None, task_revision.task_revision_id)
            ):
                self._mismatch(
                    "action_id",
                    submission.action_id,
                    "belongs to a different task revision",
                )
            if (
                agent_run is not None
                and action.agent_run_id not in (None, agent_run.agent_run_id)
            ):
                self._mismatch(
                    "action_id",
                    submission.action_id,
                    "belongs to a different agent run",
                )
            if (
                model_segment is not None
                and action.model_segment_id
                not in (None, model_segment.model_segment_id)
            ):
                self._mismatch(
                    "action_id",
                    submission.action_id,
                    "belongs to a different model segment",
                )
            if action.work_item_id is not None and work_item is None:
                action_work_item = self._require(
                    self.repository.get_work_item(action.work_item_id),
                    "action_id",
                    submission.action_id,
                )
                if action_work_item.project_id != project_id:
                    self._mismatch(
                        "action_id",
                        submission.action_id,
                        "belongs to a different project",
                    )
            self._require_request_for_project(
                action.request_id, project_id, "action_id"
            )

        if submission.attempt_id is not None:
            attempt = self._require(
                self.repository.get_action_attempt(submission.attempt_id),
                "attempt_id",
                submission.attempt_id,
            )
            if action is not None and attempt.action_id != action.action_id:
                self._mismatch(
                    "attempt_id",
                    submission.attempt_id,
                    "belongs to a different action",
                )
            attempt_action = action
            if attempt_action is None:
                attempt_action = self._require(
                    self.repository.get_action(attempt.action_id),
                    "attempt_id",
                    submission.attempt_id,
                )
                if (
                    resolved_request_id is not None
                    and attempt_action.request_id != resolved_request_id
                ):
                    self._mismatch(
                        "attempt_id",
                        submission.attempt_id,
                        "belongs to a different request",
                    )
                if (
                    work_item is not None
                    and attempt_action.work_item_id
                    not in (None, work_item.work_item_id)
                ):
                    self._mismatch(
                        "attempt_id",
                        submission.attempt_id,
                        "belongs to a different work item",
                    )
                if (
                    task_revision is not None
                    and attempt_action.task_revision_id
                    not in (None, task_revision.task_revision_id)
                ):
                    self._mismatch(
                        "attempt_id",
                        submission.attempt_id,
                        "belongs to a different task revision",
                    )
                if (
                    agent_run is not None
                    and attempt_action.agent_run_id
                    not in (None, agent_run.agent_run_id)
                ):
                    self._mismatch(
                        "attempt_id",
                        submission.attempt_id,
                        "belongs to a different agent run",
                    )
                if (
                    model_segment is not None
                    and attempt_action.model_segment_id
                    not in (None, model_segment.model_segment_id)
                ):
                    self._mismatch(
                        "attempt_id",
                        submission.attempt_id,
                        "belongs to a different model segment",
                    )
                self._require_request_for_project(
                    attempt_action.request_id, project_id, "attempt_id"
                )

        if submission.causation_event_id is not None:
            causation_event = self._require(
                self.repository.get_event(submission.causation_event_id),
                "causation_event_id",
                submission.causation_event_id,
            )
            if causation_event.project_id != project_id:
                self._mismatch(
                    "causation_event_id",
                    submission.causation_event_id,
                    "belongs to a different project",
                )
            if causation_event.stream_id != project_stream_id(project_id):
                self._mismatch(
                    "causation_event_id",
                    submission.causation_event_id,
                    "belongs to a different project stream",
                )

    def _require_request_for_project(
        self,
        request_id: UUID,
        project_id: UUID,
        field: str,
    ) -> Any:
        request = self._require(
            self.repository.get_work_request(request_id),
            field,
            request_id,
        )
        if request.project_id != project_id:
            self._mismatch(
                field,
                request_id,
                "belongs to a different project",
            )
        return request

    def _require(self, record: Any, field: str, identifier: UUID) -> Any:
        if record is None:
            raise RecorderValidationError(
                "invalid_reference",
                f"{field} {identifier} does not exist",
                field=field,
            )
        return record

    def _mismatch(
        self,
        field: str,
        identifier: UUID,
        detail: str,
    ) -> None:
        raise RecorderValidationError(
            "invalid_reference",
            f"{field} {identifier} {detail}",
            field=field,
        )

    @staticmethod
    def _require_persistable(event: ValidatedEvent) -> None:
        if event.requires_fencing and event.fencing_token is None:
            raise RecorderValidationError(
                "fencing_token_required",
                "a fencing-required event must carry an injected, validated "
                "fencing token",
                field="fencing_token",
            )
        if not event.requires_fencing and event.fencing_token is not None:
            raise RecorderValidationError(
                "unexpected_fencing_token",
                "a non-fenced event must not carry a fencing token",
                field="fencing_token",
            )

    # --- Persistence ---
    def append_event(self, event: ValidatedEvent) -> LedgerEvent:
        """Persist a validated event transactionally and return the record.

        The method owns the transaction boundary: the event row and the
        stream-counter advance are committed together, and any failure rolls
        the whole append back.  A retry with the same idempotency identity and
        equivalent submitted content returns the existing event without
        allocating another sequence.  The partial unique index on
        ``ledger_events`` remains the authoritative duplicate guard when
        retries race.

        Callers that must commit other projection changes in the same
        transaction use :meth:`append_event_in_transaction` instead.
        """

        self._require_persistable(event)

        db = self.repository.db
        idempotency_key = event.idempotency_key

        try:
            existing = self._find_idempotent_event(event)
            if existing is not None:
                self._require_equivalent(existing, event)
                return existing

            record = self._insert_event(event)
            db.commit()
            db.refresh(record)
            return record
        except IntegrityError as exc:
            # The idempotency unique index is the concurrency authority.  A
            # concurrent duplicate may commit after our pre-check; rolling
            # back here also discards the sequence we tentatively allocated.
            # Only that specific violation may be recovered as a duplicate.
            db.rollback()
            if (
                idempotency_key is not None
                and _is_idempotency_unique_violation(exc)
            ):
                existing = self._find_idempotent_event(event)
                if existing is not None:
                    self._require_equivalent(existing, event)
                    return existing
            raise
        except BaseException:
            db.rollback()
            raise

    def append_event_in_transaction(self, event: ValidatedEvent) -> LedgerEvent:
        """Persist a validated event without committing or rolling back.

        The caller owns the transaction boundary so a projection update and
        its Ledger event commit atomically.  This path deliberately does not
        attempt duplicate recovery: recovering a unique violation would
        require rolling back the caller's transaction, including projection
        changes the caller may already have made.  An ``IntegrityError`` is
        propagated and the caller must roll back.

        An equivalent existing event with the same idempotency identity is
        returned without inserting another row.
        """

        self._require_persistable(event)

        existing = self._find_idempotent_event(event)
        if existing is not None:
            self._require_equivalent(existing, event)
            return existing

        return self._insert_event(event)

    def _insert_event(self, event: ValidatedEvent) -> LedgerEvent:
        """Allocate sequence/hash and insert the event on the caller's session.

        The caller is responsible for the transaction boundary.  Sequence
        allocation is serialised by the stream-counter row lock.
        """

        # First creation is race-safe; the row lock below serialises
        # allocation within this stream only.
        self.repository.ensure_stream_counter(event.stream_id)
        counter = self.repository.lock_stream_counter(event.stream_id)
        if counter is None:
            raise RuntimeError(
                f"stream counter {event.stream_id!r} disappeared after "
                "initialisation"
            )

        stream_seq = counter.last_committed_sequence + 1
        previous_event_hash = counter.last_event_hash
        event_hash = compute_event_hash(
            self._canonical_event(event, stream_seq),
            previous_event_hash,
        )

        record = LedgerEvent(
            stream_id=event.stream_id,
            stream_seq=stream_seq,
            producer_instance_key=event.producer_instance_key,
            producer_id=event.producer_id,
            event_type=event.event_type,
            schema_version=event.schema_version,
            source=event.source,
            original_source_kind=event.original_source_kind,
            original_source_identifier=(
                event.original_source_identifier
            ),
            trust_class=event.trust_class,
            assurance_grade=event.assurance_grade,
            requires_fencing=event.requires_fencing,
            previous_event_hash=previous_event_hash,
            event_hash=event_hash,
            occurred_at=event.occurred_at,
            profile_scope_id=event.profile_scope_id,
            project_id=event.project_id,
            request_id=event.submission.request_id,
            work_item_id=event.submission.work_item_id,
            task_revision_id=event.submission.task_revision_id,
            cycle_id=event.submission.cycle_id,
            agent_run_id=event.submission.agent_run_id,
            agent_definition_id=(
                event.submission.agent_definition_id
            ),
            model_configuration_id=(
                event.submission.model_configuration_id
            ),
            model_segment_id=event.submission.model_segment_id,
            resource_pool_id=event.submission.resource_pool_id,
            action_id=event.submission.action_id,
            attempt_id=event.submission.attempt_id,
            fencing_token=event.fencing_token,
            idempotency_key=event.idempotency_key,
            correlation_id=event.submission.correlation_id,
            causation_event_id=event.submission.causation_event_id,
            payload=event.payload,
        )
        self.repository.add_event(record)
        self.repository.advance_stream_counter(
            counter,
            stream_seq,
            event_hash,
        )
        return record

    def _find_idempotent_event(
        self, event: ValidatedEvent
    ) -> LedgerEvent | None:
        idempotency_key = event.idempotency_key
        if idempotency_key is None:
            return None
        return self.repository.find_event_by_idempotency(
            event.stream_id,
            event.producer_id,
            event.producer_instance_key,
            idempotency_key,
        )

    def _require_equivalent(
        self, existing: LedgerEvent, event: ValidatedEvent
    ) -> None:
        if not self._content_matches(existing, event):
            raise RecorderIdempotencyConflictError(
                stream_id=event.stream_id,
                idempotency_key=event.idempotency_key or "",
                existing_event_id=existing.event_id,
            )

    @staticmethod
    def _content_matches(
        existing: LedgerEvent, event: ValidatedEvent
    ) -> bool:
        submission = event.submission
        for field_name in _SUBMISSION_CONTENT_FIELDS:
            if field_name == "occurred_at":
                submission_value = canonical_timestamp(
                    submission.occurred_at
                )
                existing_value = canonical_timestamp(existing.occurred_at)
            elif field_name == "original_source_kind":
                submission_value = event.original_source_kind
                existing_value = existing.original_source_kind
            elif field_name == "original_source_identifier":
                submission_value = event.original_source_identifier
                existing_value = existing.original_source_identifier
            else:
                submission_value = getattr(submission, field_name)
                existing_value = getattr(existing, field_name)
            if submission_value != existing_value:
                return False

        return canonicalize_json(existing.payload) == canonicalize_json(
            submission.payload
        )

    @staticmethod
    def _canonical_event(
        event: ValidatedEvent, stream_seq: int
    ) -> CanonicalLedgerEvent:
        submission = event.submission
        return CanonicalLedgerEvent(
            stream_id=event.stream_id,
            stream_seq=stream_seq,
            producer_id=event.producer_id,
            producer_instance_key=event.producer_instance_key,
            event_type=submission.event_type,
            schema_version=submission.schema_version,
            source=event.source,
            original_source_kind=event.original_source_kind,
            original_source_identifier=event.original_source_identifier,
            trust_class=event.trust_class,
            assurance_grade=event.assurance_grade,
            requires_fencing=event.requires_fencing,
            occurred_at=submission.occurred_at,
            profile_scope_id=event.profile_scope_id,
            project_id=submission.project_id,
            request_id=submission.request_id,
            work_item_id=submission.work_item_id,
            task_revision_id=submission.task_revision_id,
            cycle_id=submission.cycle_id,
            agent_run_id=submission.agent_run_id,
            agent_definition_id=submission.agent_definition_id,
            model_configuration_id=submission.model_configuration_id,
            model_segment_id=submission.model_segment_id,
            resource_pool_id=submission.resource_pool_id,
            action_id=submission.action_id,
            attempt_id=submission.attempt_id,
            fencing_token=event.fencing_token,
            idempotency_key=submission.idempotency_key,
            correlation_id=submission.correlation_id,
            causation_event_id=submission.causation_event_id,
            payload=submission.payload,
        )
