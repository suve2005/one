"""Focused regression tests for strict canonical payload validation.

S2.1 must accept exactly the payload values that the S2.2 canonicalizer can
serialize and that PostgreSQL JSONB can persist.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.schemas.vash_events import MAX_EVENT_PAYLOAD_BYTES, EventSubmission
from app.services.vash_event_hashing import (
    CanonicalLedgerEvent,
    canonical_event_bytes,
    canonicalize_json,
)

PROJECT_ID = UUID("11111111-1111-4111-8111-111111111111")
PRODUCER_ID = UUID("22222222-2222-4222-8222-222222222222")
OCCURRED_AT = datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=timezone.utc)


def _submission_data(**overrides):
    data = {
        "event_type": "agent.report.completed",
        "schema_version": 1,
        "occurred_at": OCCURRED_AT,
        "project_id": PROJECT_ID,
        "payload": {"summary": "report complete"},
    }
    data.update(overrides)
    return data


def _canonical_event(payload):
    return CanonicalLedgerEvent(
        stream_id=f"project:{PROJECT_ID}",
        stream_seq=1,
        producer_id=PRODUCER_ID,
        producer_instance_key="runtime-adapter-a:worker-1",
        event_type="agent.report.completed",
        schema_version=1,
        source="runtime_adapter",
        trust_class="agent_reported",
        assurance_grade="claimed",
        requires_fencing=False,
        occurred_at=OCCURRED_AT,
        profile_scope_id="profile-scope-1",
        project_id=PROJECT_ID,
        payload=payload,
    )


def test_tuple_values_are_rejected():
    with pytest.raises(ValidationError, match="tuple"):
        EventSubmission(**_submission_data(payload={"value": (1, 2)}))


def test_nested_tuple_values_are_rejected():
    with pytest.raises(ValidationError, match="tuple"):
        EventSubmission(
            **_submission_data(payload={"outer": {"value": (1, 2)}})
        )


@pytest.mark.parametrize(
    "payload",
    [
        {1: "value"},
        {True: "value"},
        {(1, 2): "value"},
        {"outer": {1: "value"}},
    ],
    ids=["int-key", "bool-key", "tuple-key", "nested-int-key"],
)
def test_non_string_dictionary_keys_are_rejected_without_coercion(payload):
    with pytest.raises(ValidationError, match="keys must be strings"):
        EventSubmission(**_submission_data(payload=payload))


def test_list_of_pairs_is_not_coerced_into_a_payload_object():
    with pytest.raises(ValidationError, match="payload must be a JSON object"):
        EventSubmission(**_submission_data(payload=[("a", 1)]))


@pytest.mark.parametrize(
    "payload",
    [
        {"value": "before\u0000after"},
        {"before\u0000after": "value"},
    ],
    ids=["value", "key"],
)
def test_nul_characters_are_rejected(payload):
    with pytest.raises(ValidationError, match="U\\+0000"):
        EventSubmission(**_submission_data(payload=payload))


def test_unpaired_surrogates_are_rejected():
    with pytest.raises(ValidationError, match="surrogate"):
        EventSubmission(**_submission_data(payload={"value": "\ud800"}))


@pytest.mark.parametrize(
    "value",
    [float("nan"), float("inf"), float("-inf")],
    ids=["nan", "inf", "-inf"],
)
def test_nan_and_infinities_are_rejected(value):
    with pytest.raises(ValidationError, match="NaN and infinite"):
        EventSubmission(**_submission_data(payload={"value": value}))


def test_negative_zero_is_rejected():
    with pytest.raises(ValidationError, match="negative zero"):
        EventSubmission(**_submission_data(payload={"value": -0.0}))


@pytest.mark.parametrize(
    "value",
    [
        Decimal("1.5"),
        datetime(2026, 1, 1, tzinfo=timezone.utc),
        uuid4(),
        {1, 2},
        frozenset({1, 2}),
        b"bytes",
        bytearray(b"bytes"),
        object(),
        complex(1, 2),
    ],
    ids=[
        "decimal",
        "datetime",
        "uuid",
        "set",
        "frozenset",
        "bytes",
        "bytearray",
        "object",
        "complex",
    ],
)
def test_unsupported_values_and_containers_are_rejected(value):
    with pytest.raises(ValidationError, match="JSON-compatible"):
        EventSubmission(**_submission_data(payload={"value": value}))


def test_nested_unsupported_values_are_rejected():
    with pytest.raises(ValidationError, match="JSON-compatible"):
        EventSubmission(
            **_submission_data(
                payload={"outer": {"bad": Decimal("1.5")}}
            )
        )


def test_valid_nested_objects_and_arrays_are_accepted():
    payload = {
        "nested": {
            "ok": True,
            "items": [1, 2.5, None, "café", {"deep": [False]}],
        },
        "unicode": "🚀 你好",
    }

    submission = EventSubmission(**_submission_data(payload=payload))

    assert submission.payload == payload
    assert isinstance(canonicalize_json(submission.payload), bytes)


def test_valid_null_boolean_integer_float_and_unicode_are_accepted():
    payload = {
        "null": None,
        "true": True,
        "false": False,
        "integer": 42,
        "float": 1.5,
        "unicode": "café 🚀 你好",
    }

    submission = EventSubmission(**_submission_data(payload=payload))

    assert submission.payload == payload
    assert isinstance(canonicalize_json(submission.payload), bytes)


def test_exponent_floats_are_accepted_and_canonicalized():
    payload = {"big": 1e20, "small": 1.5e-7}

    submission = EventSubmission(**_submission_data(payload=payload))

    assert canonicalize_json(submission.payload) == (
        b'{"big":100000000000000000000,"small":0.00000015}'
    )


def test_payload_size_limit_uses_canonical_utf8_bytes():
    # Each ``1e20`` is five characters in ordinary compact JSON (``1e+20``)
    # but twenty-one characters in the canonical numeric form.  This payload
    # therefore passes the old ``json.dumps`` size check while exceeding the
    # canonical UTF-8 limit.
    payload = {"values": [1e20] * 4000}

    ordinary_json = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    canonical_json = canonicalize_json(payload)

    assert len(ordinary_json) <= MAX_EVENT_PAYLOAD_BYTES
    assert len(canonical_json) > MAX_EVENT_PAYLOAD_BYTES

    with pytest.raises(ValidationError, match="maximum size"):
        EventSubmission(**_submission_data(payload=payload))


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"a": 1},
        {"a": [1, 2.5, None, True, False, "café"]},
        {"nested": {"x": {"y": [1e20, 1.5e-7]}}},
    ],
    ids=["empty", "flat", "nested", "exponent"],
)
def test_every_accepted_payload_is_canonicalizable(payload):
    submission = EventSubmission(**_submission_data(payload=payload))

    encoded = canonicalize_json(submission.payload)

    assert isinstance(encoded, bytes)
    assert canonical_event_bytes(_canonical_event(submission.payload))
