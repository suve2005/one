"""Focused tests for deterministic Vash event serialization and hashing."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.services.vash_event_hashing import (
    EVENT_HASH_BYTES,
    EVENT_HASH_HEX_LENGTH,
    GENESIS_PREVIOUS_HASH,
    HASHED_EVENT_FIELDS,
    CanonicalLedgerEvent,
    CanonicalizationError,
    InvalidHashFormatError,
    canonical_event_bytes,
    canonical_event_document,
    canonical_timestamp,
    canonicalize_json,
    compute_event_hash,
    hash_to_bytes,
    hash_to_hex,
    verify_event_hash,
)

PROJECT_ID = UUID("11111111-1111-4111-8111-111111111111")
PRODUCER_ID = UUID("22222222-2222-4222-8222-222222222222")
OCCURRED_AT = datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=timezone.utc)


def _event(**overrides) -> CanonicalLedgerEvent:
    values = {
        "stream_id": f"project:{PROJECT_ID}",
        "stream_seq": 1,
        "producer_id": PRODUCER_ID,
        "producer_instance_key": "runtime-adapter-a:worker-1",
        "event_type": "agent.report.completed",
        "schema_version": 1,
        "source": "runtime_adapter",
        "trust_class": "agent_reported",
        "assurance_grade": "claimed",
        "requires_fencing": False,
        "occurred_at": OCCURRED_AT,
        "profile_scope_id": "profile-scope-1",
        "project_id": PROJECT_ID,
        "payload": {"summary": "report complete"},
    }
    values.update(overrides)
    return CanonicalLedgerEvent(**values)


# Canonical serialization


def test_identical_input_produces_identical_serialization():
    first = _event(payload={"b": 2, "a": 1})
    second = _event(payload={"b": 2, "a": 1})

    assert canonical_event_bytes(first) == canonical_event_bytes(second)


def test_identical_input_produces_identical_hashes():
    first = _event(payload={"b": 2, "a": 1})
    second = _event(payload={"b": 2, "a": 1})

    assert compute_event_hash(first, None) == compute_event_hash(second, None)


def test_top_level_object_key_order_does_not_affect_hash():
    first = _event(payload={"z": 1, "a": 2})
    second = _event(payload={"a": 2, "z": 1})

    assert canonical_event_bytes(first) == canonical_event_bytes(second)
    assert compute_event_hash(first, None) == compute_event_hash(second, None)


def test_nested_object_key_order_does_not_affect_hash():
    first = _event(
        payload={"outer": {"b": {"y": 2, "x": 1}, "a": [1, 2]}}
    )
    second = _event(
        payload={"outer": {"a": [1, 2], "b": {"x": 1, "y": 2}}}
    )

    assert canonical_event_bytes(first) == canonical_event_bytes(second)
    assert compute_event_hash(first, None) == compute_event_hash(second, None)


def test_canonical_object_keys_are_sorted_by_code_point():
    payload = {"\u00e9": 2, "z": 3, "a": 1, "\U0001f600": 4}

    encoded = canonicalize_json(payload)

    assert encoded == (
        '{"a":1,"z":3,"\u00e9":2,"\U0001f600":4}'.encode("utf-8")
    )


def test_arrays_are_not_sorted():
    first = _event(payload={"items": [2, 1, 3]})
    second = _event(payload={"items": [1, 2, 3]})

    assert canonical_event_bytes(first) != canonical_event_bytes(second)
    assert compute_event_hash(first, None) != compute_event_hash(second, None)


def test_array_order_is_preserved_in_serialization():
    assert canonicalize_json([3, 1, 2]) == b"[3,1,2]"


def test_serialization_is_compact_utf8_without_ascii_escaping():
    encoded = canonicalize_json({"text": "caf\u00e9 \U0001f600", "n": None})

    assert b'": ' not in encoded
    assert b", " not in encoded
    assert "caf\u00e9".encode("utf-8") in encoded
    assert b"\\u00e9" not in encoded
    assert encoded == '{"n":null,"text":"caf\u00e9 \U0001f600"}'.encode("utf-8")


def test_string_escaping_is_explicit_and_deterministic():
    encoded = canonicalize_json({"text": 'quote" backslash\\ newline\n tab\t'})

    assert encoded == (
        b'{"text":"quote\\" backslash\\\\ newline\\u000a tab\\u0009"}'
    )
    assert b"\n" not in encoded
    assert b"\t" not in encoded


def test_null_values_are_serialized_and_distinct_from_absent_keys():
    with_null = _event(payload={"value": None})
    without_key = _event(payload={})

    assert canonicalize_json({"value": None}) == b'{"value":null}'
    assert canonical_event_bytes(with_null) != canonical_event_bytes(
        without_key
    )


def test_boolean_is_not_treated_as_integer():
    assert canonicalize_json(True) == b"true"
    assert canonicalize_json(False) == b"false"
    assert canonicalize_json(1) == b"1"


def test_integers_and_floats_have_distinct_representations():
    integer_event = _event(payload={"value": 1})
    float_event = _event(payload={"value": 1.0})

    assert canonicalize_json(1) == b"1"
    assert canonicalize_json(1.0) == b"1.0"
    assert canonical_event_bytes(integer_event) != canonical_event_bytes(
        float_event
    )
    assert compute_event_hash(integer_event, None) != compute_event_hash(
        float_event, None
    )


def test_float_rendering_matches_postgresql_jsonb_numeric_text():
    assert canonicalize_json(1e20) == b"100000000000000000000"
    assert canonicalize_json(1.5e-7) == b"0.00000015"
    assert canonicalize_json(1.0) == b"1.0"
    assert canonicalize_json(100.0) == b"100.0"
    assert canonicalize_json(-1.25) == b"-1.25"


def test_exponent_floats_remain_verifiable_after_jsonb_numeric_round_trip():
    before_round_trip = _event(payload={"big": 1e20, "small": 1.5e-7})
    after_round_trip = _event(payload={"big": int(1e20), "small": 1.5e-7})

    assert canonical_event_bytes(before_round_trip) == canonical_event_bytes(
        after_round_trip
    )
    assert compute_event_hash(before_round_trip, None) == compute_event_hash(
        after_round_trip, None
    )


@pytest.mark.parametrize(
    "unsupported",
    [
        b"bytes",
        bytearray(b"bytes"),
        Decimal("1.5"),
        datetime(2026, 1, 1, tzinfo=timezone.utc),
        uuid4(),
        {1, 2},
        (1, 2),
        object(),
        float("nan"),
        float("inf"),
        float("-inf"),
        -0.0,
    ],
)
def test_unsupported_values_are_rejected_not_coerced(unsupported):
    with pytest.raises(CanonicalizationError):
        canonicalize_json({"value": unsupported})


def test_non_string_object_keys_are_rejected():
    with pytest.raises(CanonicalizationError, match="keys must be strings"):
        canonicalize_json({1: "value"})


def test_unpaired_surrogates_are_rejected():
    with pytest.raises(CanonicalizationError, match="surrogate"):
        canonicalize_json({"value": "\ud800"})


def test_nul_characters_are_rejected_because_jsonb_cannot_store_them():
    with pytest.raises(CanonicalizationError, match="U\\+0000"):
        canonicalize_json({"value": "before\u0000after"})


def test_payload_must_be_an_object():
    with pytest.raises(CanonicalizationError, match="payload"):
        canonical_event_bytes(_event(payload=["not", "an", "object"]))


# Timestamps and Unicode


def test_timezone_offsets_representing_the_same_instant_hash_identically():
    utc_event = _event(occurred_at=OCCURRED_AT)
    offset_event = _event(
        occurred_at=OCCURRED_AT.astimezone(timezone(timedelta(hours=5, minutes=30)))
    )

    assert canonical_event_bytes(utc_event) == canonical_event_bytes(
        offset_event
    )
    assert compute_event_hash(utc_event, None) == compute_event_hash(
        offset_event, None
    )


def test_timestamp_format_is_fixed_precision_utc():
    assert canonical_timestamp(OCCURRED_AT) == "2026-01-02T03:04:05.123456Z"
    assert (
        canonical_timestamp(datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc))
        == "2026-01-02T03:04:05.000000Z"
    )


def test_naive_timestamps_are_rejected():
    with pytest.raises(CanonicalizationError, match="timezone-aware"):
        canonical_timestamp(datetime(2026, 1, 2, 3, 4, 5))


def test_unicode_is_not_normalized():
    composed = _event(payload={"text": "caf\u00e9"})
    decomposed = _event(payload={"text": "cafe\u0301"})

    assert canonical_event_bytes(composed) != canonical_event_bytes(decomposed)
    assert compute_event_hash(composed, None) != compute_event_hash(
        decomposed, None
    )


def test_equivalent_unicode_literals_serialize_identically():
    literal = _event(payload={"text": "café"})
    escaped = _event(payload={"text": "caf\u00e9"})

    assert canonical_event_bytes(literal) == canonical_event_bytes(escaped)


def test_unicode_hashes_are_stable_across_calls():
    event = _event(payload={"text": "na\u00efve \U0001f680 \u4f60\u597d"})
    hashes = {compute_event_hash(event, None) for _ in range(20)}

    assert len(hashes) == 1


# Hash calculation


def test_sha256_hash_is_32_bytes_and_lowercase_hex():
    digest = compute_event_hash(_event(), None)

    assert isinstance(digest, bytes)
    assert len(digest) == EVENT_HASH_BYTES
    assert hash_to_hex(digest) == digest.hex()
    assert len(hash_to_hex(digest)) == EVENT_HASH_HEX_LENGTH
    assert hash_to_hex(digest) == hash_to_hex(digest).lower()


def test_different_payloads_produce_different_hashes():
    first = _event(payload={"summary": "one"})
    second = _event(payload={"summary": "two"})

    assert compute_event_hash(first, None) != compute_event_hash(second, None)


def test_different_previous_hashes_produce_different_hashes():
    event = _event()
    first_previous = bytes.fromhex("11" * 32)
    second_previous = bytes.fromhex("22" * 32)

    first = compute_event_hash(event, first_previous)
    second = compute_event_hash(event, second_previous)

    assert first != second
    assert first != compute_event_hash(event, None)


def test_previous_hash_accepts_lowercase_hex_and_bytes_equally():
    event = _event()
    previous = bytes.fromhex("ab" * 32)

    assert compute_event_hash(event, previous) == compute_event_hash(
        event, previous.hex()
    )


@pytest.mark.parametrize(
    "field, value",
    [
        ("stream_id", "project:33333333-3333-4333-8333-333333333333"),
        ("stream_seq", 2),
        ("producer_id", UUID("44444444-4444-4444-8444-444444444444")),
        ("producer_instance_key", "runtime-adapter-a:worker-2"),
        ("event_type", "agent.report.failed"),
        ("schema_version", 2),
        ("source", "provider_adapter"),
        ("original_source_kind", "agent"),
        ("original_source_identifier", "architect"),
        ("trust_class", "provider_observed"),
        ("assurance_grade", "observed"),
        ("requires_fencing", True),
        ("profile_scope_id", "profile-scope-2"),
        ("project_id", UUID("55555555-5555-4555-8555-555555555555")),
        ("fencing_token", 7),
        ("idempotency_key", "idem-1"),
        ("correlation_id", UUID("66666666-6666-4666-8666-666666666666")),
        ("causation_event_id", UUID("77777777-7777-4777-8777-777777777777")),
    ],
)
def test_each_hashed_metadata_field_changes_the_hash(field, value):
    baseline = _event()
    modified = replace(baseline, **{field: value})

    assert compute_event_hash(baseline, None) != compute_event_hash(
        modified, None
    )


def test_genesis_event_hashing_works():
    event = _event(stream_seq=1)

    digest = compute_event_hash(event, GENESIS_PREVIOUS_HASH)

    assert GENESIS_PREVIOUS_HASH is None
    assert len(digest) == EVENT_HASH_BYTES
    assert digest == compute_event_hash(event, None)
    assert digest != compute_event_hash(event, bytes(32))


def test_genesis_and_zero_hash_predecessor_are_distinct():
    event = _event()

    assert compute_event_hash(event, None) != compute_event_hash(
        event, bytes.fromhex("00" * 32)
    )


def test_hash_contract_lists_exactly_the_serialized_event_fields():
    document = canonical_event_document(_event())

    assert set(document) == {"canonical_version", "event"}
    assert set(document["event"]) == HASHED_EVENT_FIELDS
    assert document["canonical_version"] == 1
    assert "event_id" not in document["event"]
    assert "received_at" not in document["event"]
    assert "previous_event_hash" not in document["event"]
    assert "event_hash" not in document["event"]
    assert "payload_hash" not in document["event"]
    assert "original_source" not in document["event"]
    assert document["event"]["original_source_kind"] is None
    assert document["event"]["original_source_identifier"] is None


def test_original_source_values_are_hashed_fields():
    with_source = _event(
        original_source_kind="agent",
        original_source_identifier="architect",
    )
    without_source = _event()

    document = canonical_event_document(with_source)
    assert document["event"]["original_source_kind"] == "agent"
    assert document["event"]["original_source_identifier"] == "architect"

    assert canonical_event_bytes(with_source) != canonical_event_bytes(
        without_source
    )
    assert compute_event_hash(with_source, None) != compute_event_hash(
        without_source, None
    )


def test_absent_original_source_is_the_same_as_explicit_none():
    implicit = _event()
    explicit = _event(
        original_source_kind=None,
        original_source_identifier=None,
    )

    assert canonical_event_bytes(implicit) == canonical_event_bytes(explicit)
    assert compute_event_hash(implicit, None) == compute_event_hash(
        explicit, None
    )


def test_original_source_kind_and_identifier_are_independently_covered():
    base = _event(
        original_source_kind="agent",
        original_source_identifier="architect",
    )
    other_kind = replace(base, original_source_kind="orchestrator")
    other_identifier = replace(base, original_source_identifier="reviewer")

    assert compute_event_hash(base, None) != compute_event_hash(
        other_kind, None
    )
    assert compute_event_hash(base, None) != compute_event_hash(
        other_identifier, None
    )


# Hash verification


def test_verification_accepts_a_correct_hash_in_bytes_or_hex():
    event = _event()
    previous = bytes.fromhex("01" * 32)
    digest = compute_event_hash(event, previous)

    assert verify_event_hash(event, previous, digest) is True
    assert verify_event_hash(event, previous, digest.hex()) is True


def test_tampered_payload_fails_verification():
    original = _event(payload={"summary": "report complete"})
    tampered = replace(original, payload={"summary": "report altered"})
    digest = compute_event_hash(original, None)

    assert verify_event_hash(tampered, None, digest) is False


@pytest.mark.parametrize(
    "field, value",
    [
        ("event_type", "agent.report.failed"),
        ("occurred_at", OCCURRED_AT + timedelta(seconds=1)),
        ("trust_class", "provider_observed"),
        ("assurance_grade", "attested"),
        ("producer_id", UUID("88888888-8888-4888-8888-888888888888")),
        ("stream_seq", 99),
        ("source", "provider_adapter"),
        ("original_source_kind", "agent"),
        ("original_source_identifier", "architect"),
        ("fencing_token", 42),
    ],
)
def test_tampered_metadata_fails_verification(field, value):
    original = _event()
    digest = compute_event_hash(original, None)
    tampered = replace(original, **{field: value})

    assert verify_event_hash(tampered, None, digest) is False


def test_incorrect_previous_hash_fails_verification():
    event = _event()
    real_previous = bytes.fromhex("aa" * 32)
    wrong_previous = bytes.fromhex("bb" * 32)
    digest = compute_event_hash(event, real_previous)

    assert verify_event_hash(event, real_previous, digest) is True
    assert verify_event_hash(event, wrong_previous, digest) is False
    assert verify_event_hash(event, None, digest) is False


@pytest.mark.parametrize(
    "invalid_hash",
    [
        None,
        b"",
        b"a" * 31,
        b"a" * 33,
        "a" * 63,
        "a" * 65,
        "A" * 64,
        "g" * 64,
        "0x" + "a" * 62,
        123,
        ["a" * 64],
    ],
)
def test_invalid_stored_hash_formats_are_rejected(invalid_hash):
    with pytest.raises(InvalidHashFormatError):
        verify_event_hash(_event(), None, invalid_hash)


@pytest.mark.parametrize(
    "invalid_previous_hash",
    [
        b"",
        b"a" * 31,
        "A" * 64,
        "not-a-hash",
        123,
    ],
)
def test_invalid_previous_hash_formats_are_rejected(invalid_previous_hash):
    with pytest.raises(InvalidHashFormatError):
        compute_event_hash(_event(), invalid_previous_hash)


def test_hash_to_bytes_rejects_non_lowercase_hex():
    with pytest.raises(InvalidHashFormatError):
        hash_to_bytes("AB" * 32)


# Frozen regression vector


def _golden_event() -> CanonicalLedgerEvent:
    return CanonicalLedgerEvent(
        stream_id="project:11111111-1111-4111-8111-111111111111",
        stream_seq=7,
        producer_id=PRODUCER_ID,
        producer_instance_key="runtime-adapter-a:worker-1",
        event_type="agent.report.completed",
        schema_version=1,
        source="runtime_adapter",
        trust_class="agent_reported",
        assurance_grade="claimed",
        requires_fencing=False,
        occurred_at=datetime(
            2026, 1, 2, 3, 4, 5, 123456, tzinfo=timezone.utc
        ),
        profile_scope_id="profile-scope-1",
        project_id=PROJECT_ID,
        request_id=UUID("99999999-9999-4999-8999-999999999999"),
        original_source_kind="agent",
        original_source_identifier="architect",
        payload={"z": 1, "a": {"text": "café", "ok": True}},
    )


def test_frozen_canonical_document_vector():
    assert canonical_event_bytes(_golden_event()) == (
        b'{"canonical_version":1,"event":{"action_id":null,"agent_definition_id":null,'
        b'"agent_run_id":null,"assurance_grade":"claimed","attempt_id":null,'
        b'"causation_event_id":null,"correlation_id":null,"cycle_id":null,'
        b'"event_type":"agent.report.completed","fencing_token":null,'
        b'"idempotency_key":null,"model_configuration_id":null,"model_segment_id":null,'
        b'"occurred_at":"2026-01-02T03:04:05.123456Z",'
        b'"original_source_identifier":"architect","original_source_kind":"agent",'
        b'"payload":{"a":{"ok":true,"text":"caf\xc3\xa9"},"z":1},'
        b'"producer_id":"22222222-2222-4222-8222-222222222222",'
        b'"producer_instance_key":"runtime-adapter-a:worker-1","profile_scope_id":'
        b'"profile-scope-1","project_id":"11111111-1111-4111-8111-111111111111",'
        b'"request_id":"99999999-9999-4999-8999-999999999999","requires_fencing":false,'
        b'"resource_pool_id":null,"schema_version":1,"source":"runtime_adapter",'
        b'"stream_id":"project:11111111-1111-4111-8111-111111111111","stream_seq":7,'
        b'"task_revision_id":null,"trust_class":"agent_reported","work_item_id":null}}'
    )


def test_frozen_genesis_hash_vector():
    assert hash_to_hex(compute_event_hash(_golden_event(), None)) == (
        "83e3aa84f646d2b0c372c8351024b06f92b3f5fdd4387fecd533c168d8a762b6"
    )


def test_frozen_chained_hash_vector():
    previous = bytes.fromhex("cd" * 32)

    assert hash_to_hex(compute_event_hash(_golden_event(), previous)) == (
        "a2d9c72d240b4062390066c43baa70a14ca2ab1bd7629b37c4bca102e555b787"
    )
