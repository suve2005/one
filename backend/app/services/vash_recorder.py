"""Trusted Recorder validation boundary for Stage 2 Vash event submissions.

The service resolves the authenticated producer against ``producer_registry``,
applies the producer's event permissions, validates project/reference
relationships and returns a trusted envelope for later persistence.

This module deliberately does not persist events, allocate stream sequences,
compute hashes, apply idempotency or emit notifications.  Those behaviours
belong to the next Recorder packages.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from app.schemas.vash_events import EventOriginalSource, EventSubmission

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.repositories.vash import VashRepository


_EVENT_TYPE_PREFIX_PATTERN = re.compile(
    r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$"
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


@dataclass(frozen=True, slots=True)
class ProducerContext:
    """Server-created identity of the authenticated event submitter.

    This object is constructed by trusted backend code.  It must never be
    deserialized from an event request body.  For in-process Python services
    the registered ``producer_id`` is sufficient; the optional authenticated
    subject can be supplied when a trusted adapter has already authenticated a
    subject and wants the Recorder to confirm the registry mapping.
    """

    producer_id: UUID
    authenticated_subject: str | None = None


@dataclass(frozen=True, slots=True)
class ValidatedEvent:
    """Trusted envelope produced after producer and reference validation."""

    submission: EventSubmission
    stream_id: str
    producer_id: UUID
    producer_key: str
    producer_kind: str
    profile_scope_id: str
    producer_event_permission_id: UUID
    trust_class: str
    assurance_grade: str
    requires_fencing: bool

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


class RecorderValidationService:
    """Validates event submissions for the trusted Recorder boundary."""

    def __init__(self, repository: "VashRepository") -> None:
        self.repository = repository

    @classmethod
    def from_session(cls, db: "Session") -> "RecorderValidationService":
        from app.repositories.vash import VashRepository

        return cls(VashRepository(db))

    def validate(
        self,
        submission: EventSubmission,
        producer_context: ProducerContext,
    ) -> ValidatedEvent:
        producer = self._resolve_producer(producer_context)
        permission = self._resolve_permission(producer, submission.event_type)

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
            producer_kind=producer.producer_kind,
            profile_scope_id=producer.profile_scope_id,
            producer_event_permission_id=(
                permission.producer_event_permission_id
            ),
            trust_class=permission.trust_class,
            assurance_grade=permission.assurance_grade,
            requires_fencing=bool(permission.requires_fencing),
        )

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
