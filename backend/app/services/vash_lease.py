"""Internal execution-lease service for Vash Stage 3B.

A lease is a temporary grant that allows one Agent Run to perform authorised
work in a defined workspace and write scope.  This service implements the
ownership mechanics only:

* acquisition, renewal, release, lazy expiry and takeover
* a per-workspace monotonic fencing token
* validation of a supplied :class:`~app.services.vash_authority.ExecutionAuthority`

O remains the decision-maker.  This module does not schedule runs, assign work,
retry, run tools or read/write the workspace.

Safety model
------------
* Ownership is keyed by the normalized ``agent_runs.workspace_reference``, not
  by ``work_item_id``.  Two runs on different Work Items that share a workspace
  still conflict when their scopes overlap.
* ``agent_runs.write_scope`` V1 uses ``{"paths": [...]}`` (see
  :mod:`app.services.vash_workspace_scope`).  Missing, empty or unrecognized
  scopes are workspace-wide.  Unsafe paths are rejected.
* ``write`` leases conflict with other write leases only when their scopes
  overlap.  ``verification`` is conservative: it conflicts with every write or
  verification lease in the same workspace, because Stage 5 snapshots do not
  exist yet.  ``read`` leases do not block writers.
* Acquisition locks the Agent Run row, then the workspace token row, then any
  superseded lease rows.  All lease mutations use the same run-before-lease
  order so competing requests serialise instead of racing.
* Expiry is evaluated with PostgreSQL's clock.  A stale lease is never revived
  by renewal and never silently fails an Action or Attempt.
* Lease state changes and their Ledger events commit in one transaction.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Iterator
from uuid import UUID

from app.models.vash import ExecutionLease
from app.repositories.vash import VashRepository
from app.schemas.vash_events import EventSubmission
from app.services.vash_authority import (
    ExecutionAuthority,
    authority_mismatch_fields,
    lock_valid_authority,
)
from app.services.vash_recorder import (
    ProducerContext,
    RecorderValidationService,
)
from app.services.vash_workspace_scope import (
    WorkspaceScope,
    WriteScopeError,
    parse_write_scope,
)

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from app.models.vash import AgentRun, WorkItem, WorkRequest


LEASE_ACQUIRED = "lease.acquired"
LEASE_RELEASED = "lease.released"

# Participation mode -> the authority the run may hold.  ``support`` and
# ``read_only`` never receive write authority; ``verification`` is separate so
# it can conflict conservatively with writers while snapshots are unavailable.
LEASE_MODE_BY_PARTICIPATION = {
    "write": "write",
    "read_only": "read",
    "support": "read",
    "verification": "verification",
}

DEFAULT_LEASE_TTL_SECONDS = 300
MIN_LEASE_TTL_SECONDS = 5
MAX_LEASE_TTL_SECONDS = 86_400

_MAX_WORKSPACE_KEY_LENGTH = 512
_MAX_REASON_LENGTH = 500


class LeaseError(ValueError):
    """A lease request was rejected by a guard or failed validation."""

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
class LeaseGrant:
    """The persisted lease facts plus its trusted execution authority."""

    lease_id: UUID
    fencing_token: int
    lease_mode: str
    workspace_key: str
    expires_at: datetime
    scope_paths: tuple[str, ...] | None
    authority: ExecutionAuthority


def _bounded_text(
    value: str | None,
    field: str,
    max_length: int,
    *,
    required: bool = False,
) -> str | None:
    if value is None:
        if required:
            raise LeaseError(
                "invalid_lease_argument",
                f"{field} is required",
                field=field,
            )
        return None
    if not isinstance(value, str):
        raise LeaseError(
            "invalid_lease_argument",
            f"{field} must be a string",
            field=field,
        )
    normalized = value.strip()
    if not normalized:
        if required:
            raise LeaseError(
                "invalid_lease_argument",
                f"{field} may not be blank",
                field=field,
            )
        return None
    if len(normalized) > max_length:
        raise LeaseError(
            "invalid_lease_argument",
            f"{field} exceeds the maximum length of {max_length} characters",
            field=field,
        )
    return normalized


class LeaseService:
    """Guarded execution-lease operations with atomic Ledger events.

    The service owns the transaction boundary for each public operation.  A
    caller must not have unrelated uncommitted work in the same session.
    """

    def __init__(self, db: "Session") -> None:
        self.db = db
        self.repository = VashRepository(db)
        self.recorder = RecorderValidationService(self.repository)

    @classmethod
    def from_session(cls, db: "Session") -> "LeaseService":
        return cls(db)

    # ------------------------------------------------------------------
    # Acquisition
    # ------------------------------------------------------------------
    def acquire(
        self,
        producer_context: ProducerContext,
        *,
        agent_run_id: UUID,
        work_item_id: UUID,
        request_id: UUID,
        ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
    ) -> LeaseGrant:
        """Grant or return the run's current authority for its workspace.

        A valid existing lease for the same run, workspace, mode and scope is
        returned without another event.  A run cannot hold two authorities at
        once.  Competing acquisitions in the same workspace serialise on the
        workspace token row.
        """

        ttl_seconds = self._require_ttl(ttl_seconds)
        request = self._require_request(request_id)
        work_item = self._require_work_item(work_item_id, request)
        run = self._require_run(agent_run_id, work_item, request)

        # Validate the pre-lock snapshot so obvious invalid input fails early.
        self._mode_for(run)
        self._workspace_key_for(run)
        self._scope_for(run)

        with self._transaction():
            locked_run = self.repository.lock_agent_run(agent_run_id)
            if locked_run is None:
                raise LeaseError(
                    "agent_run_not_found",
                    f"agent run {agent_run_id} does not exist",
                    field="agent_run_id",
                )

            mode = self._mode_for(locked_run)
            workspace_key = self._workspace_key_for(locked_run)
            scope = self._scope_for(locked_run)
            db_now = self.repository.database_now()

            existing = self.repository.find_active_execution_lease_for_run(
                agent_run_id
            )
            if existing is not None and existing.expires_at > db_now:
                existing_scope = parse_write_scope(existing.write_scope)
                if (
                    existing.workspace_key == workspace_key
                    and existing.lease_mode == mode
                    and existing_scope.paths == scope.paths
                ):
                    return self._grant_for(existing)
                raise LeaseError(
                    "run_already_leased",
                    f"agent run {agent_run_id} already holds an active lease "
                    f"{existing.lease_id} in workspace "
                    f"{existing.workspace_key!r}",
                    field="agent_run_id",
                )
            if existing is not None:
                # Lazy expiry: the row stays as history but stops authorizing.
                existing.status = "released"
                existing.released_at = db_now
                existing.release_reason = "expired"

            self.repository.ensure_lease_domain(workspace_key)
            domain = self.repository.lock_lease_domain(workspace_key)
            if domain is None:
                raise RuntimeError(
                    f"lease domain {workspace_key!r} disappeared after "
                    "initialisation"
                )

            unexpired = self.repository.list_unexpired_execution_leases(
                workspace_key
            )
            conflicts = [
                lease
                for lease in unexpired
                if self._conflicts(mode, scope, lease)
            ]
            if conflicts:
                blocker = conflicts[0]
                raise LeaseError(
                    "workspace_conflict",
                    f"workspace {workspace_key!r} already has conflicting "
                    f"{blocker.lease_mode} lease {blocker.lease_id} with "
                    f"fencing token {blocker.fencing_token}",
                    field="workspace_key",
                )

            expired = self.repository.list_expired_active_execution_leases(
                workspace_key
            )
            previous = None
            for stale in expired:
                if previous is None or (
                    stale.fencing_token > previous.fencing_token
                ):
                    previous = stale
                stale.status = "released"
                stale.released_at = db_now
                stale.release_reason = "expired"

            # Allocate above both the persisted counter and every token still
            # visible in this workspace.  A domain row that somehow lagged its
            # lease history must never hand out a token that an old owner
            # already used.
            observed = [domain.last_fencing_token]
            observed.extend(lease.fencing_token for lease in unexpired)
            observed.extend(lease.fencing_token for lease in expired)
            fencing_token = max(observed) + 1
            domain.last_fencing_token = fencing_token
            expires_at = db_now + timedelta(seconds=ttl_seconds)

            lease = ExecutionLease(
                workspace_key=workspace_key,
                agent_run_id=agent_run_id,
                work_item_id=work_item_id,
                request_id=request_id,
                lease_mode=mode,
                write_scope=scope.to_json(),
                fencing_token=fencing_token,
                status="active",
                acquired_at=db_now,
                expires_at=expires_at,
            )
            # Flush the supersession UPDATEs before the INSERT.  The partial
            # unique index on an active run would otherwise briefly see both
            # the expired row and its replacement.
            self.db.flush()
            self.repository.add_execution_lease(lease)

            locked_run.fencing_token = fencing_token
            locked_run.lease_owner_key = self._owner_key(agent_run_id)
            locked_run.lease_expires_at = expires_at

            payload: dict[str, Any] = {
                "lease_id": str(lease.lease_id),
                "agent_run_id": str(agent_run_id),
                "work_item_id": str(work_item_id),
                "workspace_key": workspace_key,
                "lease_mode": mode,
                "fencing_token": fencing_token,
                "expires_at": self._isoformat(expires_at),
                "scope": scope.to_json(),
            }
            if previous is not None:
                payload["previous_lease_id"] = str(previous.lease_id)
                payload["previous_fencing_token"] = previous.fencing_token

            self._append_lease_event(
                producer_context,
                lease=lease,
                event_type=LEASE_ACQUIRED,
                payload=payload,
                idempotency_key=f"lease.acquired:{lease.lease_id}",
            )

        self.db.refresh(lease)
        return self._grant_for(lease)

    # ------------------------------------------------------------------
    # Renewal and release
    # ------------------------------------------------------------------
    def renew(
        self,
        *,
        execution_authority: ExecutionAuthority,
        ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
    ) -> LeaseGrant:
        """Extend a current lease without changing its owner or token.

        An already-expired lease is never revived; the caller must acquire a
        new lease (which issues a newer fencing token).
        """

        ttl_seconds = self._require_ttl(ttl_seconds)

        with self._transaction():
            probe = self.repository.get_execution_lease(
                execution_authority.lease_id
            )
            if probe is None:
                raise LeaseError(
                    "lease_not_found",
                    f"lease {execution_authority.lease_id} does not exist",
                    field="lease_id",
                )
            run = self.repository.lock_agent_run(probe.agent_run_id)
            if run is None:
                raise LeaseError(
                    "agent_run_not_found",
                    f"agent run {probe.agent_run_id} does not exist",
                    field="agent_run_id",
                )

            lease = self.repository.lock_valid_execution_lease(
                execution_authority.lease_id
            )
            if lease is None:
                raise LeaseError(
                    "stale_execution_authority",
                    f"lease {execution_authority.lease_id} is not active and "
                    "unexpired",
                    field="lease_id",
                )
            self._require_matching_authority(lease, execution_authority)

            db_now = self.repository.database_now()
            lease.expires_at = db_now + timedelta(seconds=ttl_seconds)
            run.lease_expires_at = lease.expires_at

        self.db.refresh(lease)
        return self._grant_for(lease)

    def release(
        self,
        producer_context: ProducerContext,
        *,
        execution_authority: ExecutionAuthority,
        reason: str | None = None,
    ) -> ExecutionLease:
        """Release the caller's lease.  Repeating the release is a no-op."""

        reason = _bounded_text(reason, "reason", _MAX_REASON_LENGTH)

        with self._transaction():
            probe = self.repository.get_execution_lease(
                execution_authority.lease_id
            )
            if probe is None:
                raise LeaseError(
                    "lease_not_found",
                    f"lease {execution_authority.lease_id} does not exist",
                    field="lease_id",
                )
            run = self.repository.lock_agent_run(probe.agent_run_id)
            if run is None:
                raise LeaseError(
                    "agent_run_not_found",
                    f"agent run {probe.agent_run_id} does not exist",
                    field="agent_run_id",
                )

            lease = self.repository.lock_execution_lease(
                execution_authority.lease_id
            )
            if lease is None:
                raise LeaseError(
                    "lease_not_found",
                    f"lease {execution_authority.lease_id} does not exist",
                    field="lease_id",
                )
            self._require_matching_authority(lease, execution_authority)

            if lease.status == "released":
                return lease

            lease.status = "released"
            lease.released_at = self.repository.database_now()
            lease.release_reason = reason or "released"
            if run.fencing_token == lease.fencing_token:
                run.lease_owner_key = None
                run.lease_expires_at = None

            self._append_lease_event(
                producer_context,
                lease=lease,
                event_type=LEASE_RELEASED,
                payload={
                    "lease_id": str(lease.lease_id),
                    "agent_run_id": str(lease.agent_run_id),
                    "workspace_key": lease.workspace_key,
                    "lease_mode": lease.lease_mode,
                    "fencing_token": lease.fencing_token,
                    "reason": lease.release_reason,
                },
                idempotency_key=f"lease.released:{lease.lease_id}",
            )

        self.db.refresh(lease)
        return lease

    # ------------------------------------------------------------------
    # Authority validation
    # ------------------------------------------------------------------
    def validate_authority(
        self, execution_authority: ExecutionAuthority
    ) -> ExecutionLease:
        """Lock and return the lease if the authority is still current."""

        return lock_valid_authority(self.repository, execution_authority)

    # ------------------------------------------------------------------
    # Guards and helpers
    # ------------------------------------------------------------------
    def _require_request(self, request_id: UUID) -> "WorkRequest":
        request = self.repository.get_work_request(request_id)
        if request is None:
            raise LeaseError(
                "request_not_found",
                f"work request {request_id} does not exist",
                field="request_id",
            )
        return request

    def _require_work_item(
        self, work_item_id: UUID, request: "WorkRequest"
    ) -> "WorkItem":
        work_item = self.repository.get_work_item(work_item_id)
        if work_item is None:
            raise LeaseError(
                "work_item_not_found",
                f"work item {work_item_id} does not exist",
                field="work_item_id",
            )
        if work_item.request_id != request.request_id:
            raise LeaseError(
                "run_hierarchy_mismatch",
                f"work item {work_item_id} belongs to a different request",
                field="work_item_id",
            )
        return work_item

    def _require_run(
        self,
        agent_run_id: UUID,
        work_item: "WorkItem",
        request: "WorkRequest",
    ) -> "AgentRun":
        run = self.repository.get_agent_run(agent_run_id)
        if run is None:
            raise LeaseError(
                "agent_run_not_found",
                f"agent run {agent_run_id} does not exist",
                field="agent_run_id",
            )
        if (
            run.work_item_id != work_item.work_item_id
            or run.request_id != request.request_id
        ):
            raise LeaseError(
                "run_hierarchy_mismatch",
                f"agent run {agent_run_id} does not belong to work item "
                f"{work_item.work_item_id} and request {request.request_id}",
                field="agent_run_id",
            )
        return run

    @staticmethod
    def _mode_for(run: "AgentRun") -> str:
        mode = LEASE_MODE_BY_PARTICIPATION.get(run.participation_mode)
        if mode is None:
            raise LeaseError(
                "unsupported_participation_mode",
                f"agent run {run.agent_run_id} has unsupported participation "
                f"mode {run.participation_mode!r}",
                field="participation_mode",
            )
        return mode

    @staticmethod
    def _workspace_key_for(run: "AgentRun") -> str:
        reference = (run.workspace_reference or "").strip()
        if not reference:
            raise LeaseError(
                "workspace_reference_required",
                f"agent run {run.agent_run_id} has no workspace reference; "
                "execution authority cannot be granted for an unknown "
                "workspace",
                field="workspace_reference",
            )
        if len(reference) > _MAX_WORKSPACE_KEY_LENGTH:
            raise LeaseError(
                "invalid_workspace_reference",
                "workspace reference exceeds the maximum length of "
                f"{_MAX_WORKSPACE_KEY_LENGTH} characters",
                field="workspace_reference",
            )
        normalized = reference.replace("\\", "/").rstrip("/")
        if not normalized:
            raise LeaseError(
                "invalid_workspace_reference",
                "workspace reference resolves to the filesystem root",
                field="workspace_reference",
            )
        return normalized.casefold()

    @staticmethod
    def _scope_for(run: "AgentRun") -> WorkspaceScope:
        try:
            return parse_write_scope(run.write_scope)
        except WriteScopeError as exc:
            raise LeaseError(exc.code, str(exc), field=exc.field) from exc

    @staticmethod
    def _conflicts(
        mode: str,
        scope: WorkspaceScope,
        existing: ExecutionLease,
    ) -> bool:
        existing_mode = existing.lease_mode
        if mode == "read" or existing_mode == "read":
            return False
        if mode == "verification" or existing_mode == "verification":
            # Without Stage 5 snapshots, verification must not share a mutable
            # workspace with a writer, and a writer must not invalidate a
            # running verification.  Treat it as workspace-wide.
            return True
        return scope.overlaps(parse_write_scope(existing.write_scope))

    @staticmethod
    def _require_matching_authority(
        lease: ExecutionLease, authority: ExecutionAuthority
    ) -> None:
        mismatched = authority_mismatch_fields(lease, authority)
        if mismatched:
            joined = ", ".join(mismatched)
            raise LeaseError(
                "execution_authority_mismatch",
                "execution authority does not match the persisted lease: "
                f"{joined}",
                field=mismatched[0],
            )

    @staticmethod
    def _owner_key(agent_run_id: UUID) -> str:
        return f"agent_run:{agent_run_id}"

    @staticmethod
    def _require_ttl(ttl_seconds: int) -> int:
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool):
            raise LeaseError(
                "invalid_lease_argument",
                "ttl_seconds must be an integer",
                field="ttl_seconds",
            )
        if not (
            MIN_LEASE_TTL_SECONDS
            <= ttl_seconds
            <= MAX_LEASE_TTL_SECONDS
        ):
            raise LeaseError(
                "invalid_lease_argument",
                "ttl_seconds must be between "
                f"{MIN_LEASE_TTL_SECONDS} and {MAX_LEASE_TTL_SECONDS}",
                field="ttl_seconds",
            )
        return ttl_seconds

    @staticmethod
    def _isoformat(value: datetime) -> str:
        return value.astimezone(timezone.utc).isoformat()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _grant_for(self, lease: ExecutionLease) -> LeaseGrant:
        scope = parse_write_scope(lease.write_scope)
        authority = ExecutionAuthority(
            lease_id=lease.lease_id,
            agent_run_id=lease.agent_run_id,
            work_item_id=lease.work_item_id,
            request_id=lease.request_id,
            workspace_key=lease.workspace_key,
            lease_mode=lease.lease_mode,
            fencing_token=lease.fencing_token,
            scope_paths=scope.paths,
        )
        return LeaseGrant(
            lease_id=lease.lease_id,
            fencing_token=lease.fencing_token,
            lease_mode=lease.lease_mode,
            workspace_key=lease.workspace_key,
            expires_at=lease.expires_at,
            scope_paths=scope.paths,
            authority=authority,
        )

    def _append_lease_event(
        self,
        producer_context: ProducerContext,
        *,
        lease: ExecutionLease,
        event_type: str,
        payload: dict[str, Any],
        idempotency_key: str,
    ):
        request = self.repository.get_work_request(lease.request_id)
        if request is None:
            raise LeaseError(
                "request_not_found",
                f"work request {lease.request_id} does not exist",
                field="request_id",
            )

        submission = EventSubmission(
            event_type=event_type,
            schema_version=1,
            occurred_at=self._now(),
            project_id=request.project_id,
            request_id=lease.request_id,
            work_item_id=lease.work_item_id,
            agent_run_id=lease.agent_run_id,
            idempotency_key=idempotency_key,
            payload=payload,
        )
        validated = self.recorder.validate(submission, producer_context)
        return self.recorder.append_event_in_transaction(validated)

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        """Commit the lease change and its Ledger event together."""

        try:
            yield
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()
