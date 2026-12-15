"""Internal Action/Attempt lifecycle service for Vash Stage 3.

An Action is one logical operation.  An Attempt is one physical execution of
that operation, so retries create new Attempts under the same Action.  This
service owns the guarded transitions, the Action projection and the matching
immutable Ledger event in a single transaction.

Scope boundaries:

* O (the Orchestrator) remains the decision-maker.  This service records what a
  trusted backend caller reports; it does not retry, schedule, back off, choose
  models, run external tools or decide policy.
* Producer identity is trusted input.  ``ProducerContext`` is constructed by
  trusted backend code after authentication and is never derived from
  caller-supplied request data.
* Every lifecycle change is appended through the Stage 2 Recorder.  The
  projection update and its event commit atomically because this service owns
  the transaction and uses ``append_event_in_transaction()``.
* Worker-originated ``start_attempt`` and ``record_outcome`` calls for an
  Action bound to an Agent Run require a validated execution authority.  Lease
  and fencing mechanics live in ``app.services.vash_lease``; trusted control
  operations (reconciliation, abandonment and explicit control outcomes) are
  not blocked by an expired worker lease.  Runtime adapters and public APIs
  belong to later packages.

Lifecycle rules implemented here:

* No Attempt may be created while the latest Attempt is ``requested``,
  ``running`` or ``outcome_unknown``.
* A ``completed`` Action is never retried as the same logical operation; a
  genuinely new operation needs a new logical Action.
* Only an explicit caller request creates a retry.  There is no automatic
  retry, backoff schedule or retry policy.
* ``outcome_unknown`` is resolved only by ``reconcile_attempt()`` with explicit
  evidence.  It is never converted into ``failed`` automatically.
* An Action may be abandoned only when no Attempt is executing or unresolved.
* A crash or missing terminal event leaves the Attempt in its last committed
  state.  It never becomes a failed Attempt implicitly.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Iterator
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.models.vash import Action, ActionAttempt
from app.repositories.vash import VashRepository
from app.schemas.vash_events import EventSubmission
from app.services.vash_authority import (
    AuthorityValidationError,
    ExecutionAuthority,
    lock_valid_authority,
)
from app.services.vash_recorder import (
    ProducerContext,
    RecorderValidationService,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.models.vash import WorkRequest


# ---------------------------------------------------------------------------
# Typed event names.  These follow the Stage 2 dotted lowercase contract.
# ---------------------------------------------------------------------------
ACTION_CREATED = "action.created"
ACTION_ABANDONED = "action.abandoned"

ATTEMPT_REQUESTED = "action.attempt.requested"
ATTEMPT_STARTED = "action.attempt.started"
ATTEMPT_SUCCEEDED = "action.attempt.succeeded"
ATTEMPT_FAILED = "action.attempt.failed"
ATTEMPT_OUTCOME_UNKNOWN = "action.attempt.outcome_unknown"
ATTEMPT_CANCELLED_CONFIRMED = "action.attempt.cancelled_confirmed"
ATTEMPT_RECONCILED = "action.attempt.reconciled"

# ---------------------------------------------------------------------------
# Existing schema status values.
# ---------------------------------------------------------------------------
ACTION_KINDS = frozenset(
    {
        "model_call",
        "tool_call",
        "filesystem_write",
        "command",
        "test",
        "provider_request",
        "handoff",
        "other",
    }
)
EFFECT_TYPES = frozenset(
    {"none", "read", "write", "external_side_effect", "unknown"}
)
IDEMPOTENCY_SEMANTICS = frozenset(
    {"safe", "keyed", "reconcile_before_retry", "never_auto_retry", "unknown"}
)
USAGE_COMPLETENESS_VALUES = frozenset(
    {"complete", "partial", "unavailable", "unknown"}
)
EVIDENCE_KINDS = frozenset(
    {
        "provider_response",
        "runtime_observation",
        "human_confirmation",
        "reconciliation_check",
        "other",
    }
)

# Attempt status -> current Action summary.
ACTION_STATUS_BY_ATTEMPT_STATUS = {
    "requested": "pending",
    "running": "running",
    "succeeded": "completed",
    "failed": "failed",
    "outcome_unknown": "outcome_unknown",
    "cancelled_confirmed": "cancelled_confirmed",
}

_ATTEMPT_OUTCOME_EVENT_TYPES = {
    "succeeded": ATTEMPT_SUCCEEDED,
    "failed": ATTEMPT_FAILED,
    "outcome_unknown": ATTEMPT_OUTCOME_UNKNOWN,
    "cancelled_confirmed": ATTEMPT_CANCELLED_CONFIRMED,
}

# Statuses that block a new Attempt for the same Action.
_BLOCKING_ATTEMPT_STATUSES = frozenset(
    {"requested", "running", "outcome_unknown"}
)

# Statuses that may receive a confirmed outcome from the caller.
_OPEN_ATTEMPT_STATUSES = frozenset({"requested", "running"})

# Outcomes that reconciliation may resolve an unknown result into.
_RECONCILABLE_OUTCOMES = frozenset(
    {"succeeded", "failed", "cancelled_confirmed"}
)

# Action statuses that may be abandoned.
_ABANDONABLE_ACTION_STATUSES = frozenset(
    {"pending", "failed", "cancelled_confirmed"}
)

# Action statuses that set ``completed_at``.
_TERMINAL_ACTION_STATUSES = frozenset(
    {"completed", "failed", "cancelled_confirmed", "abandoned"}
)

# Action effect types that must never run under a non-write lease.
_WRITE_REQUIRED_EFFECT_TYPES = frozenset(
    {"write", "external_side_effect", "unknown"}
)

_ACTION_LOGICAL_KEY_UNIQUE_CONSTRAINT = "uq_vash_actions_request_logical_key"
_UNIQUE_VIOLATION_SQLSTATE = "23505"

_MAX_LOGICAL_KEY_LENGTH = 255
_MAX_TOOL_NAME_LENGTH = 200
_MAX_ERROR_CLASS_LENGTH = 200
_MAX_ERROR_CODE_LENGTH = 200
_MAX_ERROR_SUMMARY_LENGTH = 500
_MAX_REASON_LENGTH = 500
_MAX_EVIDENCE_REFERENCE_LENGTH = 500
_MAX_IDEMPOTENCY_KEY_LENGTH = 255


class ActionLifecycleError(ValueError):
    """A lifecycle request was rejected by a guard or failed validation."""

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


def _is_action_logical_key_violation(exc: IntegrityError) -> bool:
    """Return whether ``exc`` is the Action logical-key uniqueness failure.

    A concurrent duplicate Action creation is the only integrity failure this
    service recovers.  Every other failure, including Ledger stream-sequence
    conflicts, must be rolled back and re-raised unchanged.
    """

    orig = getattr(exc, "orig", None)
    if orig is None:
        return False

    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate != _UNIQUE_VIOLATION_SQLSTATE:
        return False

    diag = getattr(orig, "diag", None)
    if diag is None:
        return False
    return (
        getattr(diag, "constraint_name", None)
        == _ACTION_LOGICAL_KEY_UNIQUE_CONSTRAINT
    )


def _bounded_text(
    value: str | None,
    field: str,
    max_length: int,
    *,
    required: bool = False,
) -> str | None:
    if value is None:
        if required:
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                f"{field} is required",
                field=field,
            )
        return None
    if not isinstance(value, str):
        raise ActionLifecycleError(
            "invalid_lifecycle_argument",
            f"{field} must be a string",
            field=field,
        )
    normalized = value.strip()
    if not normalized:
        if required:
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                f"{field} may not be blank",
                field=field,
            )
        return None
    if len(normalized) > max_length:
        raise ActionLifecycleError(
            "invalid_lifecycle_argument",
            f"{field} exceeds the maximum length of {max_length} characters",
            field=field,
        )
    return normalized


def _require_enum(
    value: str,
    field: str,
    allowed: frozenset[str],
) -> str:
    if value not in allowed:
        options = ", ".join(sorted(allowed))
        raise ActionLifecycleError(
            "invalid_lifecycle_argument",
            f"{field} must be one of: {options}",
            field=field,
        )
    return value


class ActionLifecycleService:
    """Guarded Action/Attempt lifecycle transitions with atomic Ledger events.

    The service owns the transaction boundary for each public operation.  A
    caller must not have unrelated uncommitted work in the same session.
    """

    def __init__(self, db: "Session") -> None:
        self.db = db
        self.repository = VashRepository(db)
        self.recorder = RecorderValidationService(self.repository)

    @classmethod
    def from_session(cls, db: "Session") -> "ActionLifecycleService":
        return cls(db)

    # ------------------------------------------------------------------
    # Action creation and abandonment
    # ------------------------------------------------------------------
    def create_action(
        self,
        producer_context: ProducerContext,
        *,
        request_id: UUID,
        logical_key: str,
        action_kind: str,
        effect_type: str,
        idempotency_semantics: str,
        work_item_id: UUID | None = None,
        task_revision_id: UUID | None = None,
        agent_run_id: UUID | None = None,
        model_segment_id: UUID | None = None,
        action_metadata: dict[str, Any] | None = None,
    ) -> Action:
        """Create the logical Action, or return the existing one.

        ``(request_id, logical_key)`` is the logical identity.  A duplicate
        request returns the existing Action without writing another
        ``action.created`` event.  Reusing the key with different operation
        attributes is a conflict rather than a silent substitution.
        """

        logical_key = _bounded_text(
            logical_key,
            "logical_key",
            _MAX_LOGICAL_KEY_LENGTH,
            required=True,
        )
        assert logical_key is not None
        _require_enum(action_kind, "action_kind", ACTION_KINDS)
        _require_enum(effect_type, "effect_type", EFFECT_TYPES)
        _require_enum(
            idempotency_semantics,
            "idempotency_semantics",
            IDEMPOTENCY_SEMANTICS,
        )
        if action_metadata is not None and not isinstance(
            action_metadata, dict
        ):
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                "action_metadata must be a JSON object",
                field="action_metadata",
            )

        request = self._require_request(request_id)
        self._validate_action_references(
            request,
            work_item_id=work_item_id,
            task_revision_id=task_revision_id,
            agent_run_id=agent_run_id,
            model_segment_id=model_segment_id,
        )

        existing = self.repository.find_action_by_logical_key(
            request_id, logical_key
        )
        if existing is not None:
            self._require_equivalent_action(
                existing,
                action_kind=action_kind,
                effect_type=effect_type,
                idempotency_semantics=idempotency_semantics,
                work_item_id=work_item_id,
                task_revision_id=task_revision_id,
            )
            return existing

        try:
            action = Action(
                request_id=request_id,
                work_item_id=work_item_id,
                task_revision_id=task_revision_id,
                agent_run_id=agent_run_id,
                model_segment_id=model_segment_id,
                action_kind=action_kind,
                effect_type=effect_type,
                idempotency_semantics=idempotency_semantics,
                logical_key=logical_key,
                status="pending",
                action_metadata=action_metadata or {},
            )
            self.repository.add_action(action)
            self._append_lifecycle_event(
                producer_context,
                action=action,
                attempt=None,
                event_type=ACTION_CREATED,
                payload={
                    "action_id": str(action.action_id),
                    "logical_key": logical_key,
                    "action_kind": action_kind,
                    "effect_type": effect_type,
                    "idempotency_semantics": idempotency_semantics,
                    "status": "pending",
                },
                idempotency_key=f"action.created:{action.action_id}",
            )
            self.db.commit()
        except IntegrityError as exc:
            # A concurrent duplicate creation may commit after our pre-check.
            # Only the logical-key uniqueness failure is recoverable.
            self.db.rollback()
            if _is_action_logical_key_violation(exc):
                existing = self.repository.find_action_by_logical_key(
                    request_id, logical_key
                )
                if existing is not None:
                    self._require_equivalent_action(
                        existing,
                        action_kind=action_kind,
                        effect_type=effect_type,
                        idempotency_semantics=idempotency_semantics,
                        work_item_id=work_item_id,
                        task_revision_id=task_revision_id,
                    )
                    return existing
            raise
        except BaseException:
            self.db.rollback()
            raise

        self.db.refresh(action)
        return action

    def abandon_action(
        self,
        producer_context: ProducerContext,
        *,
        action_id: UUID,
        reason: str | None = None,
    ) -> Action:
        """Mark an Action abandoned when nothing is executing or unresolved.

        Repeating the request for an already-abandoned Action is a no-op so a
        retried caller does not append a second event.
        """

        reason = _bounded_text(reason, "reason", _MAX_REASON_LENGTH)

        with self._transaction():
            action = self._require_locked_action(action_id)
            if action.status == "abandoned":
                return action

            if action.status not in _ABANDONABLE_ACTION_STATUSES:
                raise ActionLifecycleError(
                    "action_not_abandonable",
                    f"action {action_id} cannot be abandoned from status "
                    f"{action.status!r}",
                    field="status",
                )

            latest = self.repository.get_latest_action_attempt(action_id)
            if (
                latest is not None
                and latest.attempt_status in _BLOCKING_ATTEMPT_STATUSES
            ):
                raise ActionLifecycleError(
                    "action_not_abandonable",
                    f"action {action_id} cannot be abandoned while attempt "
                    f"{latest.attempt_number} is {latest.attempt_status!r}",
                    field="status",
                )
            if latest is not None and latest.attempt_status == "succeeded":
                raise ActionLifecycleError(
                    "action_not_abandonable",
                    f"action {action_id} cannot be abandoned after a "
                    "confirmed success",
                    field="status",
                )

            previous_status = action.status
            action.status = "abandoned"
            action.completed_at = self._now()
            self._append_lifecycle_event(
                producer_context,
                action=action,
                attempt=latest,
                event_type=ACTION_ABANDONED,
                payload={
                    "action_id": str(action.action_id),
                    "previous_status": previous_status,
                    "reason": reason,
                },
                idempotency_key=f"action.abandoned:{action.action_id}",
            )

        self.db.refresh(action)
        return action

    # ------------------------------------------------------------------
    # Attempt lifecycle
    # ------------------------------------------------------------------
    def request_attempt(
        self,
        producer_context: ProducerContext,
        *,
        action_id: UUID,
        requested_model_configuration_id: UUID | None = None,
        tool_name: str | None = None,
        idempotency_key: str | None = None,
    ) -> ActionAttempt:
        """Create and durably record the next Attempt as ``requested``.

        The Action row lock serialises attempt-number allocation and guards
        against creating a second in-flight Attempt.
        """

        tool_name = _bounded_text(
            tool_name, "tool_name", _MAX_TOOL_NAME_LENGTH
        )
        idempotency_key = _bounded_text(
            idempotency_key,
            "idempotency_key",
            _MAX_IDEMPOTENCY_KEY_LENGTH,
        )

        if requested_model_configuration_id is not None and (
            self.repository.get_model_configuration(
                requested_model_configuration_id
            )
            is None
        ):
            raise ActionLifecycleError(
                "invalid_reference",
                "requested_model_configuration_id "
                f"{requested_model_configuration_id} does not exist",
                field="requested_model_configuration_id",
            )

        with self._transaction():
            action = self._require_locked_action(action_id)
            self._require_action_accepts_attempt(action)

            latest = self.repository.get_latest_action_attempt(action_id)
            attempt_number = (
                1 if latest is None else latest.attempt_number + 1
            )

            attempt = ActionAttempt(
                action_id=action.action_id,
                attempt_number=attempt_number,
                attempt_status="requested",
                requested_model_configuration_id=(
                    requested_model_configuration_id
                ),
                tool_name=tool_name,
                idempotency_key=idempotency_key,
                usage_completeness="unknown",
            )
            self.repository.add_action_attempt(attempt)

            action.status = "pending"
            action.completed_at = None

            payload: dict[str, Any] = {
                "action_id": str(action.action_id),
                "attempt_id": str(attempt.action_attempt_id),
                "attempt_number": attempt_number,
            }
            if latest is not None:
                payload["retry_of_attempt_id"] = str(
                    latest.action_attempt_id
                )
            if requested_model_configuration_id is not None:
                payload["requested_model_configuration_id"] = str(
                    requested_model_configuration_id
                )
            if tool_name is not None:
                payload["tool_name"] = tool_name

            self._append_lifecycle_event(
                producer_context,
                action=action,
                attempt=attempt,
                event_type=ATTEMPT_REQUESTED,
                payload=payload,
                idempotency_key=(
                    f"action.attempt.requested:{attempt.action_attempt_id}"
                ),
            )

        self.db.refresh(attempt)
        return attempt

    def start_attempt(
        self,
        producer_context: ProducerContext,
        *,
        attempt_id: UUID,
        execution_authority: ExecutionAuthority | None = None,
    ) -> ActionAttempt:
        """Record that external execution is about to begin.

        An Action bound to an Agent Run must supply a validated execution
        authority; a stale worker cannot start an Attempt after losing its
        lease.  Control-only Actions (no run) do not need one.
        """

        with self._transaction():
            action, attempt = self._lock_attempt_with_action(attempt_id)
            self._require_action_not_abandoned(action)
            authority = self._require_worker_authority(
                action, execution_authority
            )
            if attempt.attempt_status != "requested":
                raise ActionLifecycleError(
                    "invalid_transition",
                    f"attempt {attempt_id} cannot start from status "
                    f"{attempt.attempt_status!r}",
                    field="status",
                )

            attempt.attempt_status = "running"
            attempt.started_at = self._now()
            self._project_action(action, attempt)

            payload: dict[str, Any] = {
                "action_id": str(action.action_id),
                "attempt_id": str(attempt.action_attempt_id),
                "attempt_number": attempt.attempt_number,
            }

            self._append_lifecycle_event(
                producer_context,
                action=action,
                attempt=attempt,
                event_type=ATTEMPT_STARTED,
                payload=payload,
                idempotency_key=(
                    f"action.attempt.started:{attempt.action_attempt_id}"
                ),
                execution_authority=authority,
            )

        self.db.refresh(attempt)
        return attempt

    def record_outcome(
        self,
        producer_context: ProducerContext,
        *,
        attempt_id: UUID,
        status: str,
        execution_authority: ExecutionAuthority | None = None,
        control_override: bool = False,
        error_class: str | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
        retry_after: datetime | None = None,
        latency_ms: int | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        quota_units: Decimal | int | float | None = None,
        usage_completeness: str | None = None,
        reason: str | None = None,
    ) -> ActionAttempt:
        """Record a confirmed outcome or an unknown outcome.

        ``status`` is one of ``succeeded``, ``failed``, ``cancelled_confirmed``
        or ``outcome_unknown``.  A crash or timeout reported by the caller is
        recorded as ``outcome_unknown``; it is never inferred to be a failure.

        ``succeeded`` requires the Attempt to be ``running``.  Failure,
        cancellation and unknown outcomes may also be recorded directly from
        ``requested`` (for example a pre-execution abort).

        An Action bound to an Agent Run requires a validated execution
        authority, so a stale worker cannot assert success or failure after its
        lease ended.  Trusted O/system callers may pass ``control_override=True``
        to record an observed outcome without worker authority; reconciliation
        remains the path for unknown outcomes.
        """

        if not isinstance(control_override, bool):
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                "control_override must be a boolean",
                field="control_override",
            )
        if control_override and execution_authority is not None:
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                "execution_authority and control_override are mutually "
                "exclusive",
                field="execution_authority",
            )

        if status not in _ATTEMPT_OUTCOME_EVENT_TYPES:
            options = ", ".join(sorted(_ATTEMPT_OUTCOME_EVENT_TYPES))
            raise ActionLifecycleError(
                "invalid_attempt_outcome",
                f"attempt outcome must be one of: {options}",
                field="status",
            )

        error_class = _bounded_text(
            error_class, "error_class", _MAX_ERROR_CLASS_LENGTH
        )
        error_code = _bounded_text(
            error_code, "error_code", _MAX_ERROR_CODE_LENGTH
        )
        error_summary = _bounded_text(
            error_summary, "error_summary", _MAX_ERROR_SUMMARY_LENGTH
        )
        reason = _bounded_text(reason, "reason", _MAX_REASON_LENGTH)

        if retry_after is not None and (
            retry_after.tzinfo is None or retry_after.utcoffset() is None
        ):
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                "retry_after must be timezone-aware",
                field="retry_after",
            )

        self._require_nonnegative(latency_ms, "latency_ms")
        self._require_nonnegative(input_tokens, "input_tokens")
        self._require_nonnegative(output_tokens, "output_tokens")
        if quota_units is not None and quota_units < 0:
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                "quota_units must be non-negative",
                field="quota_units",
            )
        if usage_completeness is not None:
            _require_enum(
                usage_completeness,
                "usage_completeness",
                USAGE_COMPLETENESS_VALUES,
            )

        with self._transaction():
            action, attempt = self._lock_attempt_with_action(attempt_id)
            self._require_action_not_abandoned(action)
            if control_override:
                authority = None
            else:
                authority = self._require_worker_authority(
                    action, execution_authority
                )
            if attempt.attempt_status not in _OPEN_ATTEMPT_STATUSES:
                if attempt.attempt_status == "outcome_unknown":
                    raise ActionLifecycleError(
                        "attempt_unresolved",
                        f"attempt {attempt_id} has an unknown outcome; use "
                        "reconcile_attempt() with evidence",
                        field="status",
                    )
                raise ActionLifecycleError(
                    "invalid_transition",
                    f"attempt {attempt_id} is already terminal with status "
                    f"{attempt.attempt_status!r}",
                    field="status",
                )
            if status == "succeeded" and attempt.attempt_status != "running":
                # Success can only be reported for an execution that started.
                # Failure, cancellation and unknown outcomes remain recordable
                # from 'requested' (for example, a pre-execution abort).
                raise ActionLifecycleError(
                    "invalid_transition",
                    f"attempt {attempt_id} must be running before it can be "
                    "recorded as succeeded",
                    field="status",
                )

            attempt.attempt_status = status
            attempt.ended_at = self._now()
            if error_class is not None:
                attempt.error_class = error_class
            if error_code is not None:
                attempt.error_code = error_code
            if error_summary is not None:
                attempt.error_summary = error_summary
            if retry_after is not None:
                attempt.retry_after = retry_after
            if latency_ms is not None:
                attempt.latency_ms = latency_ms
            if input_tokens is not None:
                attempt.input_tokens = input_tokens
            if output_tokens is not None:
                attempt.output_tokens = output_tokens
            if quota_units is not None:
                attempt.quota_units = quota_units
            if usage_completeness is not None:
                attempt.usage_completeness = usage_completeness

            self._project_action(action, attempt)

            payload: dict[str, Any] = {
                "action_id": str(action.action_id),
                "attempt_id": str(attempt.action_attempt_id),
                "attempt_number": attempt.attempt_number,
            }
            if control_override:
                payload["actor"] = "control"
            if status == "failed":
                payload.update(
                    {
                        "error_class": error_class,
                        "error_code": error_code,
                        "error_summary": error_summary,
                    }
                )
            if status == "outcome_unknown":
                payload["reason"] = reason
            if status == "cancelled_confirmed":
                payload["reason"] = reason
            if latency_ms is not None:
                payload["latency_ms"] = latency_ms
            if input_tokens is not None:
                payload["input_tokens"] = input_tokens
            if output_tokens is not None:
                payload["output_tokens"] = output_tokens
            if quota_units is not None:
                # Canonical JSON has no Decimal type; store an exact plain
                # decimal string rather than a lossy binary float.
                payload["quota_units"] = format(
                    Decimal(str(quota_units)), "f"
                )
            if usage_completeness is not None:
                payload["usage_completeness"] = usage_completeness

            self._append_lifecycle_event(
                producer_context,
                action=action,
                attempt=attempt,
                event_type=_ATTEMPT_OUTCOME_EVENT_TYPES[status],
                payload={
                    key: value
                    for key, value in payload.items()
                    if value is not None
                },
                idempotency_key=(
                    f"{_ATTEMPT_OUTCOME_EVENT_TYPES[status]}:"
                    f"{attempt.action_attempt_id}"
                ),
                execution_authority=authority,
            )

        self.db.refresh(attempt)
        return attempt

    def reconcile_attempt(
        self,
        producer_context: ProducerContext,
        *,
        attempt_id: UUID,
        resolved_status: str,
        evidence_kind: str,
        evidence_reference: str | None = None,
        evidence_event_id: UUID | None = None,
        error_class: str | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
        reason: str | None = None,
    ) -> ActionAttempt:
        """Resolve an ``outcome_unknown`` Attempt with explicit evidence.

        The evidence descriptor is required.  ``evidence_event_id`` optionally
        links an already-recorded Ledger event; the Recorder verifies that the
        event belongs to the same project stream and records it as the
        causation event.
        """

        _require_enum(
            resolved_status,
            "resolved_status",
            _RECONCILABLE_OUTCOMES,
        )
        _require_enum(evidence_kind, "evidence_kind", EVIDENCE_KINDS)
        evidence_reference = _bounded_text(
            evidence_reference,
            "evidence_reference",
            _MAX_EVIDENCE_REFERENCE_LENGTH,
        )
        error_class = _bounded_text(
            error_class, "error_class", _MAX_ERROR_CLASS_LENGTH
        )
        error_code = _bounded_text(
            error_code, "error_code", _MAX_ERROR_CODE_LENGTH
        )
        error_summary = _bounded_text(
            error_summary, "error_summary", _MAX_ERROR_SUMMARY_LENGTH
        )
        reason = _bounded_text(reason, "reason", _MAX_REASON_LENGTH)

        with self._transaction():
            action, attempt = self._lock_attempt_with_action(attempt_id)
            self._require_action_not_abandoned(action)
            if attempt.attempt_status != "outcome_unknown":
                raise ActionLifecycleError(
                    "attempt_not_reconcilable",
                    f"attempt {attempt_id} has status "
                    f"{attempt.attempt_status!r}; only 'outcome_unknown' can "
                    "be reconciled",
                    field="status",
                )

            reconciliation_event = self._append_lifecycle_event(
                producer_context,
                action=action,
                attempt=attempt,
                event_type=ATTEMPT_RECONCILED,
                payload={
                    "action_id": str(action.action_id),
                    "attempt_id": str(attempt.action_attempt_id),
                    "attempt_number": attempt.attempt_number,
                    "resolved_status": resolved_status,
                    "evidence_kind": evidence_kind,
                    "evidence_reference": evidence_reference,
                    "reason": reason,
                },
                idempotency_key=(
                    f"action.attempt.reconciled:"
                    f"{attempt.action_attempt_id}"
                ),
                causation_event_id=evidence_event_id,
            )

            attempt.attempt_status = resolved_status
            if attempt.ended_at is None:
                attempt.ended_at = self._now()
            if error_class is not None:
                attempt.error_class = error_class
            if error_code is not None:
                attempt.error_code = error_code
            if error_summary is not None:
                attempt.error_summary = error_summary

            self._project_action(action, attempt)

            payload: dict[str, Any] = {
                "action_id": str(action.action_id),
                "attempt_id": str(attempt.action_attempt_id),
                "attempt_number": attempt.attempt_number,
                "resolution": "reconciled",
            }
            if resolved_status == "failed":
                payload.update(
                    {
                        "error_class": error_class,
                        "error_code": error_code,
                        "error_summary": error_summary,
                    }
                )

            self._append_lifecycle_event(
                producer_context,
                action=action,
                attempt=attempt,
                event_type=_ATTEMPT_OUTCOME_EVENT_TYPES[resolved_status],
                payload={
                    key: value
                    for key, value in payload.items()
                    if value is not None
                },
                idempotency_key=(
                    f"{_ATTEMPT_OUTCOME_EVENT_TYPES[resolved_status]}:"
                    f"{attempt.action_attempt_id}"
                ),
                causation_event_id=reconciliation_event.event_id,
            )

        self.db.refresh(attempt)
        return attempt

    # ------------------------------------------------------------------
    # Guards
    # ------------------------------------------------------------------
    def _require_action_accepts_attempt(self, action: Action) -> None:
        if action.status == "abandoned":
            raise ActionLifecycleError(
                "action_abandoned",
                f"action {action.action_id} is abandoned",
                field="status",
            )
        if action.status == "completed":
            raise ActionLifecycleError(
                "action_completed",
                f"action {action.action_id} is already completed; a new "
                "logical operation requires a new Action",
                field="status",
            )
        if action.status == "outcome_unknown":
            raise ActionLifecycleError(
                "attempt_unresolved",
                f"action {action.action_id} has an unresolved attempt; "
                "reconcile it before requesting another Attempt",
                field="status",
            )

        latest = self.repository.get_latest_action_attempt(action.action_id)
        if latest is None:
            return
        if latest.attempt_status in _BLOCKING_ATTEMPT_STATUSES:
            code = (
                "attempt_unresolved"
                if latest.attempt_status == "outcome_unknown"
                else "attempt_in_progress"
            )
            raise ActionLifecycleError(
                code,
                f"action {action.action_id} already has attempt "
                f"{latest.attempt_number} in status "
                f"{latest.attempt_status!r}",
                field="status",
            )
        if latest.attempt_status == "succeeded":
            # Defence in depth against a stale Action projection: the latest
            # Attempt is authoritative for the current summary.
            raise ActionLifecycleError(
                "action_completed",
                f"action {action.action_id} already has a successful attempt; "
                "a new logical operation requires a new Action",
                field="status",
            )

    @staticmethod
    def _require_action_not_abandoned(action: Action) -> None:
        if action.status == "abandoned":
            raise ActionLifecycleError(
                "action_abandoned",
                f"action {action.action_id} is abandoned",
                field="status",
            )

    def _require_locked_action(self, action_id: UUID) -> Action:
        action = self.repository.lock_action(action_id)
        if action is None:
            raise ActionLifecycleError(
                "action_not_found",
                f"action {action_id} does not exist",
                field="action_id",
            )
        return action

    def _lock_attempt_with_action(
        self, attempt_id: UUID
    ) -> tuple[Action, ActionAttempt]:
        """Lock the Action first, then the Attempt.

        Consistent lock ordering keeps attempt creation, start, outcome and
        reconciliation from deadlocking or observing stale projection state.
        """

        attempt = self.repository.get_action_attempt(attempt_id)
        if attempt is None:
            raise ActionLifecycleError(
                "attempt_not_found",
                f"attempt {attempt_id} does not exist",
                field="attempt_id",
            )

        action = self.repository.lock_action(attempt.action_id)
        if action is None:
            raise ActionLifecycleError(
                "action_not_found",
                f"action {attempt.action_id} does not exist",
                field="action_id",
            )

        locked_attempt = self.repository.lock_action_attempt(attempt_id)
        if locked_attempt is None:
            raise ActionLifecycleError(
                "attempt_not_found",
                f"attempt {attempt_id} does not exist",
                field="attempt_id",
            )
        return action, locked_attempt

    # ------------------------------------------------------------------
    # Projection and event helpers
    # ------------------------------------------------------------------
    def _project_action(self, action: Action, attempt: ActionAttempt) -> None:
        """Set the Action summary from its latest Attempt."""

        status = ACTION_STATUS_BY_ATTEMPT_STATUS[attempt.attempt_status]
        action.status = status
        if status in _TERMINAL_ACTION_STATUSES:
            if action.completed_at is None:
                action.completed_at = self._now()
        else:
            action.completed_at = None

    def _append_lifecycle_event(
        self,
        producer_context: ProducerContext,
        *,
        action: Action,
        attempt: ActionAttempt | None,
        event_type: str,
        payload: dict[str, Any],
        idempotency_key: str,
        causation_event_id: UUID | None = None,
        execution_authority: ExecutionAuthority | None = None,
    ):
        request = self.repository.get_work_request(action.request_id)
        if request is None:
            raise ActionLifecycleError(
                "request_not_found",
                f"work request {action.request_id} does not exist",
                field="request_id",
            )

        submission = EventSubmission(
            event_type=event_type,
            schema_version=1,
            occurred_at=self._now(),
            project_id=request.project_id,
            request_id=action.request_id,
            work_item_id=action.work_item_id,
            task_revision_id=action.task_revision_id,
            agent_run_id=action.agent_run_id,
            action_id=action.action_id,
            attempt_id=(
                None if attempt is None else attempt.action_attempt_id
            ),
            idempotency_key=idempotency_key,
            causation_event_id=causation_event_id,
            payload=payload,
        )
        validated = self.recorder.validate(
            submission,
            producer_context,
            execution_authority=execution_authority,
        )
        return self.recorder.append_event_in_transaction(validated)

    def _require_worker_authority(
        self,
        action: Action,
        authority: ExecutionAuthority | None,
    ) -> ExecutionAuthority | None:
        """Validate worker authority for an Action bound to an Agent Run.

        The persisted lease is re-read and locked, so ownership that expired or
        was released after the caller obtained its authority is rejected here,
        before any authoritative success or failure is recorded.  The Action's
        run is the authoritative binding; an authority for another run, work
        item or request is never accepted.
        """

        if action.agent_run_id is None:
            if authority is not None:
                raise ActionLifecycleError(
                    "execution_authority_mismatch",
                    f"action {action.action_id} is not bound to an Agent Run, "
                    "so it must not be recorded with worker execution authority",
                    field="execution_authority",
                )
            return None

        if authority is None:
            raise ActionLifecycleError(
                "execution_authority_required",
                f"action {action.action_id} is bound to Agent Run "
                f"{action.agent_run_id}; a validated execution authority is "
                "required for worker transitions",
                field="execution_authority",
            )

        mismatched: list[str] = []
        if authority.agent_run_id != action.agent_run_id:
            mismatched.append("agent_run_id")
        if authority.request_id != action.request_id:
            mismatched.append("request_id")
        if (
            action.work_item_id is not None
            and authority.work_item_id != action.work_item_id
        ):
            mismatched.append("work_item_id")
        if mismatched:
            raise ActionLifecycleError(
                "execution_authority_mismatch",
                "execution authority does not match the Action: "
                + ", ".join(mismatched),
                field=mismatched[0],
            )

        if (
            action.effect_type in _WRITE_REQUIRED_EFFECT_TYPES
            and authority.lease_mode != "write"
        ):
            raise ActionLifecycleError(
                "execution_authority_insufficient",
                f"action {action.action_id} has effect type "
                f"{action.effect_type!r}, but lease {authority.lease_id} "
                f"grants {authority.lease_mode!r} authority; a write lease is "
                "required",
                field="lease_mode",
            )

        try:
            lock_valid_authority(self.repository, authority)
        except AuthorityValidationError as exc:
            raise ActionLifecycleError(
                exc.code,
                str(exc),
                field=exc.field,
            ) from exc
        return authority

    # ------------------------------------------------------------------
    # Reference and argument validation
    # ------------------------------------------------------------------
    def _require_request(self, request_id: UUID) -> "WorkRequest":
        request = self.repository.get_work_request(request_id)
        if request is None:
            raise ActionLifecycleError(
                "request_not_found",
                f"work request {request_id} does not exist",
                field="request_id",
            )
        return request

    def _validate_action_references(
        self,
        request: "WorkRequest",
        *,
        work_item_id: UUID | None,
        task_revision_id: UUID | None,
        agent_run_id: UUID | None,
        model_segment_id: UUID | None,
    ) -> None:
        work_item = None
        if work_item_id is not None:
            work_item = self.repository.get_work_item(work_item_id)
            if work_item is None:
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"work_item_id {work_item_id} does not exist",
                    field="work_item_id",
                )
            if work_item.request_id != request.request_id:
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"work_item_id {work_item_id} belongs to a different "
                    "request",
                    field="work_item_id",
                )

        task_revision = None
        if task_revision_id is not None:
            task_revision = self.repository.get_task_revision(
                task_revision_id
            )
            if task_revision is None:
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"task_revision_id {task_revision_id} does not exist",
                    field="task_revision_id",
                )
            if (
                work_item is not None
                and task_revision.work_item_id != work_item.work_item_id
            ):
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"task_revision_id {task_revision_id} belongs to a "
                    "different work item",
                    field="task_revision_id",
                )
            if work_item is None:
                revision_work_item = self.repository.get_work_item(
                    task_revision.work_item_id
                )
                if (
                    revision_work_item is None
                    or revision_work_item.request_id
                    != request.request_id
                ):
                    raise ActionLifecycleError(
                        "invalid_reference",
                        f"task_revision_id {task_revision_id} belongs to a "
                        "different request",
                        field="task_revision_id",
                    )

        if agent_run_id is not None:
            agent_run = self.repository.get_agent_run(agent_run_id)
            if agent_run is None:
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"agent_run_id {agent_run_id} does not exist",
                    field="agent_run_id",
                )
            if agent_run.request_id != request.request_id:
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"agent_run_id {agent_run_id} belongs to a different "
                    "request",
                    field="agent_run_id",
                )
            if (
                work_item is not None
                and agent_run.work_item_id != work_item.work_item_id
            ):
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"agent_run_id {agent_run_id} belongs to a different "
                    "work item",
                    field="agent_run_id",
                )
            if (
                task_revision is not None
                and agent_run.task_revision_id
                != task_revision.task_revision_id
            ):
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"agent_run_id {agent_run_id} belongs to a different "
                    "task revision",
                    field="agent_run_id",
                )

        if model_segment_id is not None:
            segment = self.repository.get_model_segment(model_segment_id)
            if segment is None:
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"model_segment_id {model_segment_id} does not exist",
                    field="model_segment_id",
                )
            if segment.request_id != request.request_id:
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"model_segment_id {model_segment_id} belongs to a "
                    "different request",
                    field="model_segment_id",
                )
            if (
                work_item is not None
                and segment.work_item_id
                not in (None, work_item.work_item_id)
            ):
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"model_segment_id {model_segment_id} belongs to a "
                    "different work item",
                    field="model_segment_id",
                )
            if (
                task_revision is not None
                and segment.task_revision_id
                not in (None, task_revision.task_revision_id)
            ):
                raise ActionLifecycleError(
                    "invalid_reference",
                    f"model_segment_id {model_segment_id} belongs to a "
                    "different task revision",
                    field="model_segment_id",
                )

    @staticmethod
    def _require_equivalent_action(
        existing: Action,
        *,
        action_kind: str,
        effect_type: str,
        idempotency_semantics: str,
        work_item_id: UUID | None,
        task_revision_id: UUID | None,
    ) -> None:
        mismatched = [
            field
            for field, existing_value, requested_value in (
                ("action_kind", existing.action_kind, action_kind),
                ("effect_type", existing.effect_type, effect_type),
                (
                    "idempotency_semantics",
                    existing.idempotency_semantics,
                    idempotency_semantics,
                ),
                ("work_item_id", existing.work_item_id, work_item_id),
                (
                    "task_revision_id",
                    existing.task_revision_id,
                    task_revision_id,
                ),
            )
            if existing_value != requested_value
        ]
        if mismatched:
            joined = ", ".join(mismatched)
            raise ActionLifecycleError(
                "action_logical_key_conflict",
                "logical_key is already used by an Action with different "
                f"attributes: {joined}",
                field="logical_key",
            )

    @staticmethod
    def _require_nonnegative(value: int | None, field: str) -> None:
        if value is not None and value < 0:
            raise ActionLifecycleError(
                "invalid_lifecycle_argument",
                f"{field} must be non-negative",
                field=field,
            )

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """Commit the projection and its Ledger event together."""

        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()
