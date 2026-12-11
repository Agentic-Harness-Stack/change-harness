"""Property invariants for permit canonicalization and pure ledger checks.

The permit and ledger modules expose pure entry points whose whole point is that
their answer does not depend on incidental representation: mapping insertion
order must not change a digest, the permit TTL window must be exact and bounded,
and malformed ledger text must never pass. These tests pin those invariants for
arbitrary inputs without touching the filesystem, trusted keys, or subprocesses.
"""

from __future__ import annotations

import hashlib
import json
import sys
import unittest
from datetime import UTC, datetime, timedelta

try:
    from hypothesis import given, settings, strategies as st
except ImportError:  # base installs without the test extra
    hypothesis = False

    def settings(*_args: object, **_kwargs: object):
        def decorator(func: object) -> object:
            return func

        return decorator

    def given(*_args: object, **_kwargs: object):
        def decorator(func: object) -> object:
            return func

        return decorator

    class _MissingStrategies:
        def __getattr__(self, _name: str) -> "_MissingStrategies":
            return self

        def __call__(self, *_args: object, **_kwargs: object) -> "_MissingStrategies":
            return self

        def __or__(self, _other: object) -> "_MissingStrategies":
            return self

        def __ror__(self, _other: object) -> "_MissingStrategies":
            return self

    st = _MissingStrategies()
else:
    hypothesis = True

from change_harness.evidence.canonical import canonical_bytes, digest
from change_harness.verification.ledger import (
    CHECKPOINT_SCHEMA,
    EVENT_TYPES,
    SIGNATURE_ALGORITHMS,
    _canonical_record_bytes,
    _split_exact_lines,
    check_ledger_text,
    parse_events,
    signature_shape_errors,
)
from change_harness.verification.permit import build_permit

try:
    from tests.paths import TESTS_ROOT
except ImportError:
    from paths import TESTS_ROOT

sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle  # noqa: E402

NOW = datetime(2026, 11, 22, tzinfo=UTC)
PERMIT_RANDOM_FIELDS = frozenset({"permit_id", "nonce", "consumption_slot"})


def _json_values():
    return st.recursive(
        st.none()
        | st.booleans()
        | st.integers()
        | st.floats(allow_nan=False, allow_infinity=False)
        | st.text(max_size=12),
        lambda children: st.lists(children, max_size=3)
        | st.dictionaries(st.text(max_size=8), children, max_size=3),
        max_leaves=10,
    )


def _reverse_keys(value: object) -> object:
    if isinstance(value, dict):
        return {key: _reverse_keys(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [_reverse_keys(item) for item in value]
    return value


def _event_line(index: int, prior_text: str, ending: str, **fields: object) -> str:
    event = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": index,
        "prev": "sha256:" + hashlib.sha256(prior_text.encode("utf-8")).hexdigest(),
        "type": "CONSUMED",
        "permit_id": f"permit-{index}",
    }
    event.update(fields)
    return json.dumps(event, separators=(",", ":")) + ending


def _consumed_ledger(count: int, ending: str = "\n") -> str:
    text = ""
    for index in range(1, count + 1):
        text += _event_line(index, text, ending)
    return text


def _sequence_ledger(sequences: list[int]) -> str:
    text = ""
    for index, seq in enumerate(sequences, start=1):
        text += _event_line(index, text, "\n", seq=seq)
    return text


def _checkpoint(records: list[object]) -> dict[str, object]:
    return {
        "schema": CHECKPOINT_SCHEMA,
        "seq": len(records),
        "records_digest": digest(records),
        "issued_at": "2026-11-22T00:00:00Z",
        "expires_at": "2026-11-22T01:00:00Z",
    }


@unittest.skipUnless(hypothesis, "hypothesis is installed by the test extra")
class CanonicalBytesPropertyTests(unittest.TestCase):
    @settings(max_examples=40, deadline=None, database=None)
    @given(value=_json_values())
    def test_canonical_bytes_are_stable_and_key_order_independent(self, value: object) -> None:
        first = canonical_bytes(value)
        self.assertEqual(first, canonical_bytes(value))
        self.assertEqual(first, canonical_bytes(_reverse_keys(value)))

    @settings(max_examples=40, deadline=None, database=None)
    @given(value=_json_values())
    def test_digest_is_the_sha256_of_the_canonical_bytes(self, value: object) -> None:
        encoded = canonical_bytes(value)
        self.assertEqual(digest(value), "sha256:" + hashlib.sha256(encoded).hexdigest())
        self.assertRegex(digest(value), r"^sha256:[0-9a-f]{64}$")

    @settings(max_examples=40, deadline=None, database=None)
    @given(value=_json_values())
    def test_json_round_trip_preserves_canonical_digest(self, value: object) -> None:
        encoded = canonical_bytes(value)
        self.assertEqual(canonical_bytes(json.loads(encoded)), encoded)


@unittest.skipUnless(hypothesis, "hypothesis is installed by the test extra")
class PermitCanonicalizationPropertyTests(unittest.TestCase):
    @settings(max_examples=25, deadline=None, database=None)
    @given(ttl=st.integers(min_value=1, max_value=600))
    def test_permit_digest_is_stable_and_key_order_independent(self, ttl: int) -> None:
        permit = build_permit(
            make_bundle(), now=NOW, ttl_seconds=ttl, max_ttl_seconds=600
        )
        expected = digest(permit)
        self.assertEqual(digest(permit), expected)
        self.assertEqual(digest(_reverse_keys(permit)), expected)
        self.assertEqual(digest(json.loads(json.dumps(permit))), expected)

    @settings(max_examples=20, deadline=None, database=None)
    @given(ttl=st.integers(min_value=1, max_value=600))
    def test_bundle_digest_binding_is_key_order_independent(self, ttl: int) -> None:
        bundle = make_bundle()
        first = build_permit(bundle, now=NOW, ttl_seconds=ttl, max_ttl_seconds=600)
        second = build_permit(
            _reverse_keys(bundle), now=NOW, ttl_seconds=ttl, max_ttl_seconds=600
        )
        self.assertEqual(first["evidence_bundle_digest"], second["evidence_bundle_digest"])
        first_document = {
            key: value
            for key, value in first.items()
            if key not in PERMIT_RANDOM_FIELDS
        }
        second_document = {
            key: value
            for key, value in second.items()
            if key not in PERMIT_RANDOM_FIELDS
        }
        self.assertEqual(digest(first_document), digest(second_document))

    @settings(max_examples=30, deadline=None, database=None)
    @given(
        ttl=st.integers(min_value=1, max_value=600),
        max_ttl=st.integers(min_value=1, max_value=600),
    )
    def test_ttl_bounds_are_inclusive_and_expiry_is_exact(
        self, ttl: int, max_ttl: int
    ) -> None:
        bundle = make_bundle()
        if ttl > max_ttl:
            with self.assertRaisesRegex(ValueError, "ttl_seconds must be in"):
                build_permit(
                    bundle, now=NOW, ttl_seconds=ttl, max_ttl_seconds=max_ttl
                )
            return
        permit = build_permit(
            bundle, now=NOW, ttl_seconds=ttl, max_ttl_seconds=max_ttl
        )
        issued = datetime.fromisoformat(permit["issued_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(permit["expires_at"].replace("Z", "+00:00"))
        self.assertEqual(issued, NOW)
        self.assertEqual(expires - issued, timedelta(seconds=ttl))
        self.assertGreater(expires, issued)

    @settings(max_examples=20, deadline=None, database=None)
    @given(ttl=st.one_of(st.integers(max_value=0), st.booleans()))
    def test_invalid_ttl_fails_closed(self, ttl: int) -> None:
        with self.assertRaises(ValueError):
            build_permit(make_bundle(), now=NOW, ttl_seconds=ttl, max_ttl_seconds=600)


@unittest.skipUnless(hypothesis, "hypothesis is installed by the test extra")
class LedgerRecordCanonicalPropertyTests(unittest.TestCase):
    @settings(max_examples=40, deadline=None, database=None)
    @given(
        record=st.dictionaries(st.text(max_size=8), _json_values(), max_size=6),
        signature=_json_values(),
    )
    def test_record_canonical_bytes_exclude_signature_and_key_order(
        self, record: dict[str, object], signature: object
    ) -> None:
        unsigned = dict(record)
        unsigned.pop("signature", None)
        signed = dict(unsigned)
        signed["signature"] = signature
        expected = canonical_bytes(unsigned)
        self.assertEqual(_canonical_record_bytes(signed), expected)
        self.assertEqual(_canonical_record_bytes(_reverse_keys(signed)), expected)
        self.assertEqual(json.loads(expected), unsigned)

    @settings(max_examples=30, deadline=None, database=None)
    @given(records=st.lists(st.integers(), min_size=1, max_size=5))
    def test_checkpoint_sequence_and_digest_detect_truncated_records(
        self, records: list[int]
    ) -> None:
        checkpoint = _checkpoint(records)
        truncated = records[:-1]
        self.assertEqual(checkpoint["seq"], len(records))
        self.assertNotEqual(checkpoint["seq"], len(truncated))
        self.assertNotEqual(checkpoint["records_digest"], digest(truncated))

    @settings(max_examples=30, deadline=None, database=None)
    @given(records=st.lists(st.integers(), min_size=2, max_size=5))
    def test_checkpoint_records_digest_is_order_sensitive(self, records: list[int]) -> None:
        reversed_records = list(reversed(records))
        if reversed_records == records:
            return
        self.assertNotEqual(digest(records), digest(reversed_records))

    @settings(max_examples=30, deadline=None, database=None)
    @given(records=st.lists(st.integers(), max_size=5))
    def test_checkpoint_payload_is_canonical_and_carries_its_sequence(
        self, records: list[int]
    ) -> None:
        checkpoint = _checkpoint(records)
        payload = _canonical_record_bytes(checkpoint)
        self.assertEqual(payload, canonical_bytes(checkpoint))
        self.assertEqual(payload, _canonical_record_bytes(_reverse_keys(checkpoint)))
        self.assertEqual(json.loads(payload)["seq"], len(records))


@unittest.skipUnless(hypothesis, "hypothesis is installed by the test extra")
class LedgerChainPropertyTests(unittest.TestCase):
    @settings(max_examples=30, deadline=None, database=None)
    @given(
        count=st.integers(min_value=1, max_value=6),
        ending=st.sampled_from(["\n", "\r\n"]),
    )
    def test_well_formed_chain_passes_and_keeps_exact_lines(
        self, count: int, ending: str
    ) -> None:
        text = _consumed_ledger(count, ending)
        self.assertEqual(check_ledger_text(text), ([], 0))
        parsed = parse_events(text)
        self.assertEqual(
            [index for index, _event, _line in parsed], list(range(1, count + 1))
        )
        self.assertEqual("".join(line for _index, _event, line in parsed), text)

    @settings(max_examples=40, deadline=None, database=None)
    @given(sequences=st.lists(st.integers(min_value=0, max_value=9), min_size=1, max_size=5))
    def test_sequence_must_match_the_line_number(self, sequences: list[int]) -> None:
        errors, _legacy = check_ledger_text(_sequence_ledger(sequences))
        expected = [
            f"line {index} has seq {seq!r}, expected {index}"
            for index, seq in enumerate(sequences, start=1)
            if seq != index
        ]
        if not expected:
            self.assertEqual(errors, [])
            return
        for message in expected:
            self.assertIn(message, errors)

    @settings(max_examples=30, deadline=None, database=None)
    @given(
        count=st.integers(min_value=1, max_value=5),
        position=st.integers(min_value=0, max_value=4),
    )
    def test_tampered_prev_is_rejected(self, count: int, position: int) -> None:
        target = position % count
        lines = _split_exact_lines(_consumed_ledger(count))
        event = json.loads(lines[target])
        event["prev"] = "sha256:" + "0" * 64
        lines[target] = json.dumps(event, separators=(",", ":")) + "\n"
        errors, _legacy = check_ledger_text("".join(lines))
        self.assertTrue(
            any(f"line {target + 1} prev does not match" in error for error in errors),
            errors,
        )

    @settings(max_examples=30, deadline=None, database=None)
    @given(
        count=st.integers(min_value=2, max_value=5),
        position=st.integers(min_value=0, max_value=4),
    )
    def test_dropping_a_line_is_detected_except_for_a_tail_truncation(
        self, count: int, position: int
    ) -> None:
        target = position % count
        lines = _split_exact_lines(_consumed_ledger(count))
        del lines[target]
        errors, _legacy = check_ledger_text("".join(lines))
        if target == count - 1:
            self.assertEqual(errors, [])
            return
        self.assertTrue(errors)
        self.assertTrue(any("expected" in error for error in errors), errors)


@unittest.skipUnless(hypothesis, "hypothesis is installed by the test extra")
class LedgerFailClosedPropertyTests(unittest.TestCase):
    @settings(max_examples=50, deadline=None, database=None)
    @given(text=st.text(max_size=80))
    def test_unparseable_text_never_passes_or_raises(self, text: str) -> None:
        errors, legacy = check_ledger_text(text)
        self.assertIsInstance(errors, list)
        self.assertTrue(all(isinstance(error, str) for error in errors))
        self.assertIsInstance(legacy, int)
        if not parse_events(text):
            self.assertTrue(errors, f"no event parsed but no error: {text!r}")

    @settings(max_examples=40, deadline=None, database=None)
    @given(
        value=st.one_of(
            st.none(),
            st.booleans(),
            st.integers(),
            st.floats(allow_nan=False, allow_infinity=False),
            st.text(max_size=20),
            st.lists(st.integers(), max_size=3),
        )
    )
    def test_non_object_event_lines_are_rejected(self, value: object) -> None:
        errors, _legacy = check_ledger_text(json.dumps(value) + "\n")
        self.assertTrue(
            any("not a JSON object" in error for error in errors), errors
        )

    @settings(max_examples=30, deadline=None, database=None)
    @given(
        key=st.text(alphabet="abc", min_size=1, max_size=5),
        first=st.integers(),
        second=st.integers(),
    )
    def test_duplicate_json_keys_are_rejected(
        self, key: str, first: int, second: int
    ) -> None:
        line = '{"%s": %d, "%s": %d}\n' % (key, first, key, second)
        errors, _legacy = check_ledger_text(line)
        self.assertTrue(any("duplicate key" in error for error in errors), errors)

    @settings(max_examples=40, deadline=None, database=None)
    @given(signature=_json_values())
    def test_signature_shape_errors_never_raise_on_arbitrary_values(
        self, signature: object
    ) -> None:
        errors = signature_shape_errors(signature)
        self.assertIsInstance(errors, list)
        self.assertTrue(all(isinstance(error, str) for error in errors))

    @settings(max_examples=40, deadline=None, database=None)
    @given(
        key_id=st.text(max_size=8),
        alg=st.text(max_size=12),
        sig=st.text(max_size=8),
    )
    def test_signature_shape_accepts_only_complete_allowed_blocks(
        self, key_id: str, alg: str, sig: str
    ) -> None:
        errors = signature_shape_errors({"key_id": key_id, "alg": alg, "sig": sig})
        complete = bool(key_id) and bool(sig) and alg in SIGNATURE_ALGORITHMS
        self.assertEqual(errors == [], complete)

    @settings(max_examples=40, deadline=None, database=None)
    @given(text=st.text(max_size=80))
    def test_accepted_text_contains_only_well_formed_events(self, text: str) -> None:
        errors, _legacy = check_ledger_text(text)
        if errors:
            return
        events = parse_events(text)
        self.assertTrue(events)
        for index, event, _line in events:
            self.assertEqual(event.get("schema"), "change-harness/ledger-event/v0.1")
            self.assertIs(type(event.get("seq")), int)
            self.assertEqual(event["seq"], index)
            self.assertIn(event.get("type"), EVENT_TYPES)
            self.assertIsInstance(event.get("permit_id"), str)
            self.assertTrue(event["permit_id"])

    @settings(max_examples=40, deadline=None, database=None)
    @given(text=st.text(max_size=80))
    def test_exact_line_splitter_round_trips_any_text(self, text: str) -> None:
        self.assertEqual("".join(_split_exact_lines(text)), text)

    @settings(max_examples=40, deadline=None, database=None)
    @given(text=st.text(max_size=60))
    def test_parse_events_line_numbers_track_the_exact_text(self, text: str) -> None:
        lines = _split_exact_lines(text)
        for index, event, line in parse_events(text):
            self.assertEqual(lines[index - 1], line)
            self.assertEqual(json.loads(line), event)


if __name__ == "__main__":
    unittest.main()
