"""Trusted execution authority for fenced Vash worker operations.

An :class:`ExecutionAuthority` is created only by trusted backend code after the
lease service has validated persisted ownership.  It binds a worker operation
to a specific Agent Run, work item/request, workspace, write scope, lease and
fencing token.

The object is passed in-process; it is never deserialized from an event
submission or an API request.  The Recorder and the Action/Attempt lifecycle
re-validate it against the persisted lease row (using database time and a row
lock) before accepting an authoritative worker write, so an expired, released
or superseded lease cannot authorize a stale operation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.services.vash_workspace_scope import parse_write_scope

if TYPE_CHECKING:
    from app.models.vash import ExecutionLease
    from app.repositories.vash import VashRepository


@dataclass(frozen=True, slots=True)
class ExecutionAuthority:
    """Server-created proof of current execution ownership.

    ``scope_paths`` is ``None`` for workspace-wide authority and a sorted tuple
    of normalized repo-relative paths otherwise.
    """

    lease_id: UUID
    agent_run_id: UUID
    work_item_id: UUID
    request_id: UUID
    workspace_key: str
    lease_mode: str
    fencing_token: int
    scope_paths: tuple[str, ...] | None = None

    @property
    def is_workspace_wide(self) -> bool:
        return self.scope_paths is None


class AuthorityValidationError(ValueError):
    """A supplied execution authority no longer matches persisted lease state."""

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


def authority_mismatch_fields(
    lease: "ExecutionLease",
    authority: ExecutionAuthority,
) -> tuple[str, ...]:
    """Return the authority fields that do not match the lease row."""

    mismatched: list[str] = []

    if lease.agent_run_id != authority.agent_run_id:
        mismatched.append("agent_run_id")
    if lease.work_item_id != authority.work_item_id:
        mismatched.append("work_item_id")
    if lease.request_id != authority.request_id:
        mismatched.append("request_id")
    if lease.workspace_key != authority.workspace_key:
        mismatched.append("workspace_key")
    if lease.lease_mode != authority.lease_mode:
        mismatched.append("lease_mode")
    if lease.fencing_token != authority.fencing_token:
        mismatched.append("fencing_token")
    if parse_write_scope(lease.write_scope).paths != authority.scope_paths:
        mismatched.append("write_scope")

    return tuple(mismatched)


def lock_valid_authority(
    repository: "VashRepository",
    authority: ExecutionAuthority,
) -> "ExecutionLease":
    """Lock and validate the persisted lease behind ``authority``.

    Lock order is Agent Run first, then lease.  The lease query filters on
    ``status = 'active' AND expires_at > now()`` under a row lock, so expiry is
    decided by database time and a concurrent release cannot slip between the
    check and the caller's write.

    Raises :class:`AuthorityValidationError` if the lease is missing, expired,
    released or does not match the authority.
    """

    run = repository.lock_agent_run(authority.agent_run_id)
    if run is None:
        raise AuthorityValidationError(
            "execution_authority_unknown_run",
            f"agent run {authority.agent_run_id} does not exist",
            field="agent_run_id",
        )

    lease = repository.lock_valid_execution_lease(authority.lease_id)
    if lease is None:
        raise AuthorityValidationError(
            "stale_execution_authority",
            f"lease {authority.lease_id} is not an active, unexpired lease",
            field="lease_id",
        )

    mismatched = authority_mismatch_fields(lease, authority)
    if mismatched:
        joined = ", ".join(mismatched)
        raise AuthorityValidationError(
            "execution_authority_mismatch",
            "execution authority does not match the persisted lease: "
            f"{joined}",
            field=mismatched[0],
        )

    return lease
