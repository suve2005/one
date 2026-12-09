"""Best-effort notifications and authoritative replay for ledger events.

The PostgreSQL ``vash_ledger_events`` channel is a wake-up signal emitted after
an event insert commits.  It is deliberately not treated as durable or
guaranteed: notifications can be missed, duplicated or arrive after a consumer
reconnects.

The authoritative recovery source is the persisted ``vash.ledger_events``
table.  A consumer resumes from its last processed stream position
(``stream_id`` plus ``stream_seq``) and reads forward in sequence order.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.models.vash_foundation import LedgerEvent
from app.repositories.vash import VashRepository

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


LEDGER_EVENT_NOTIFICATION_CHANNEL = "vash_ledger_events"


@dataclass(frozen=True, slots=True)
class LedgerEventNotification:
    """Decoded wake-up payload for one committed ledger event.

    The payload is informational only.  Consumers must not apply it as if it
    were the event record; they read the event from the authoritative stream.
    """

    event_id: UUID
    stream_id: str
    stream_seq: int

    @classmethod
    def from_payload(cls, payload: str) -> "LedgerEventNotification":
        """Decode and validate a ``vash_ledger_events`` notification payload."""

        try:
            document = json.loads(payload)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "ledger event notification payload is not valid JSON"
            ) from exc

        if not isinstance(document, dict):
            raise ValueError(
                "ledger event notification payload must be a JSON object"
            )

        try:
            event_id = UUID(document["event_id"])
            stream_id = document["stream_id"]
            stream_seq = document["stream_seq"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                "ledger event notification payload is incomplete"
            ) from exc

        if not isinstance(stream_id, str) or not stream_id.strip():
            raise ValueError(
                "ledger event notification stream_id must be a non-blank string"
            )
        if (
            not isinstance(stream_seq, int)
            or isinstance(stream_seq, bool)
            or stream_seq <= 0
        ):
            raise ValueError(
                "ledger event notification stream_seq must be a positive integer"
            )

        return cls(
            event_id=event_id,
            stream_id=stream_id,
            stream_seq=stream_seq,
        )


class LedgerEventStream:
    """Authoritative forward reads from the persisted event stream."""

    def __init__(self, repository: VashRepository) -> None:
        self.repository = repository

    @classmethod
    def from_session(cls, db: "Session") -> "LedgerEventStream":
        return cls(VashRepository(db))

    def current_position(self, stream_id: str) -> int:
        """Return the last committed sequence for ``stream_id`` (0 if empty).

        This reads the persisted stream counter, so it remains correct when a
        consumer has received no notification at all.
        """

        counter = self.repository.get_stream_counter(stream_id)
        if counter is None:
            return 0
        return counter.last_committed_sequence

    def read_after(
        self,
        stream_id: str,
        after_sequence: int = 0,
        limit: int = 500,
    ) -> list[LedgerEvent]:
        """Read committed events after a known stream position.

        Events are returned in ascending authoritative ``stream_seq`` order.
        ``after_sequence`` is the last sequence the consumer has processed, so
        a missed notification does not skip any intervening event.
        """

        if after_sequence < 0:
            raise ValueError("after_sequence must be non-negative")
        if limit <= 0:
            raise ValueError("limit must be positive")
        return self.repository.list_events_after(
            stream_id,
            after_sequence,
            limit,
        )
