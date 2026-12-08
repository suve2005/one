"""Focused tests for the shared Stage 2.1 Vash event submission contract."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.vash_events import (
    MAX_EVENT_PAYLOAD_BYTES,
    RECORDER_CONTROLLED_FIELDS,
    EventOriginalSource,
    EventSubmission,
)


def _submission_data(**overrides):
    data = {
        "event_type": "agent.report.completed",
        "schema_version": 1,
        "occurred_at": datetime.now(timezone.utc),
        "project_id": uuid4(),
        "payload": {"summary": "report complete"},
    }
    data.update(overrides)
    return data


def test_valid_minimal_submission_is_accepted():
    submission = EventSubmission(**_submission_data())

    assert submission.event_type == "agent.report.completed"
    assert submission.schema_version == 1
    assert submission.payload == {"summary": "report complete"}
    assert submission.idempotency_key is None
    assert submission.original_source is None


def test_valid_full_submission_keeps_related_references():
    ids = {name: uuid4() for name in (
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
    )}

    submission = EventSubmission(
        **_submission_data(
            **ids,
            idempotency_key="agent-report-1",
            original_source=EventOriginalSource(
                kind="agent",
                identifier="architect",
            ),
            payload={"nested": {"ok": True}, "items": [1, 2, 3]},
        )
    )

    assert submission.idempotency_key == "agent-report-1"
    assert submission.original_source is not None
    assert submission.original_source.kind == "agent"
    assert submission.original_source.identifier == "architect"
    assert submission.request_id == ids["request_id"]
    assert submission.causation_event_id == ids["causation_event_id"]


@pytest.mark.parametrize(
    "missing_field",
    ["event_type", "schema_version", "occurred_at", "project_id"],
)
def test_missing_required_fields_are_rejected(missing_field):
    data = _submission_data()
    del data[missing_field]

    with pytest.raises(ValidationError):
        EventSubmission(**data)


@pytest.mark.parametrize("schema_version", [0, 2, 99])
def test_unsupported_schema_versions_are_rejected(schema_version):
    with pytest.raises(ValidationError, match="schema_version"):
        EventSubmission(**_submission_data(schema_version=schema_version))


@pytest.mark.parametrize(
    "payload",
    [["not", "an", "object"], "not an object", None, 42],
)
def test_payload_must_be_a_json_object(payload):
    with pytest.raises(ValidationError):
        EventSubmission(**_submission_data(payload=payload))


def test_payload_rejects_non_json_values():
    with pytest.raises(ValidationError, match="JSON-compatible"):
        EventSubmission(**_submission_data(payload={"bad": object()}))


def test_payload_rejects_non_finite_numbers():
    with pytest.raises(ValidationError, match="JSON-compatible"):
        EventSubmission(**_submission_data(payload={"bad": float("nan")}))


def test_oversized_payload_is_rejected():
    oversized = "x" * (MAX_EVENT_PAYLOAD_BYTES + 1)

    with pytest.raises(ValidationError, match="maximum size"):
        EventSubmission(**_submission_data(payload={"text": oversized}))


def test_payload_below_limit_is_accepted():
    submission = EventSubmission(
        **_submission_data(payload={"text": "x" * 1024})
    )

    assert len(submission.payload["text"]) == 1024


@pytest.mark.parametrize(
    "field",
    sorted(RECORDER_CONTROLLED_FIELDS),
)
def test_recorder_controlled_fields_are_rejected(field):
    values = {
        "producer_id": uuid4(),
        "producer_key": "forged-producer",
        "producer_kind": "agent",
        "producer_instance_key": "forged-instance",
        "stream_id": "project:forged",
        "stream_seq": 1,
        "source": "forged-source",
        "trust_class": "provider_observed",
        "assurance_grade": "attested",
        "requires_fencing": False,
        "fencing_token": 1,
        "received_at": datetime.now(timezone.utc),
        "event_id": uuid4(),
        "event_hash": "00" * 32,
        "previous_event_hash": "00" * 32,
        "payload_hash": "00" * 32,
        "profile_scope_id": "forged-scope",
    }

    with pytest.raises(ValidationError, match="recorder-controlled"):
        EventSubmission(**_submission_data(**{field: values[field]}))


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        EventSubmission(**_submission_data(unexpected_field="value"))


def test_occurred_at_must_be_timezone_aware():
    with pytest.raises(ValidationError, match="timezone"):
        EventSubmission(
            **_submission_data(
                occurred_at=datetime(2026, 1, 1, 12, 0, 0),
            )
        )


@pytest.mark.parametrize(
    "event_type",
    [
        "agent",
        "Agent.Report",
        "agent report",
        "agent..report",
        "agent.report.",
        "agent/report",
        "agent.report completed",
    ],
)
def test_invalid_event_types_are_rejected(event_type):
    with pytest.raises(ValidationError):
        EventSubmission(**_submission_data(event_type=event_type))


@pytest.mark.parametrize("idempotency_key", ["", "   "])
def test_blank_idempotency_keys_are_rejected(idempotency_key):
    with pytest.raises(ValidationError):
        EventSubmission(
            **_submission_data(idempotency_key=idempotency_key)
        )


def test_original_source_is_separate_from_producer_fields():
    submission = EventSubmission(
        **_submission_data(
            agent_definition_id=uuid4(),
            original_source=EventOriginalSource(
                kind="agent",
                identifier="architect",
            ),
        )
    )

    assert submission.original_source.kind == "agent"
    assert submission.original_source.identifier == "architect"
    assert not hasattr(submission, "producer_id")
    assert not hasattr(submission, "trust_class")
    assert not hasattr(submission, "assurance_grade")
