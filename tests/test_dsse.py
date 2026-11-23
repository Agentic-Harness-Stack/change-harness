from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
import unittest
from typing import Any

from change_harness.dsse import (
    PAYLOAD_TYPE,
    create_envelope,
    envelope_digest,
    envelope_statement,
    verify_envelope,
)

SHA256_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")

STATEMENT: dict[str, Any] = {
    "_type": "https://in-toto.io/Statement/v1",
    "subject": [{"name": "repo@1", "digest": {"sha256": "a" * 64}}],
    "predicateType": "https://changeharness.dev/evidence/v0.1",
    "predicate": {"z": 1, "a": [2, 3], "label": "caf\u00e9"},
}


def canonical_bytes(statement: dict[str, Any]) -> bytes:
    return json.dumps(
        statement,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def make_signer(
    keyid: str = "key-1",
    sig: str = "signature-1",
    calls: list[bytes] | None = None,
):
    def signer(payload: bytes) -> tuple[str, str]:
        if calls is not None:
            calls.append(payload)
        return keyid, sig

    return signer


def make_verifier(keyid: str = "key-1", sig: str = "signature-1"):
    def verifier(payload: bytes, actual_keyid: str, actual_sig: str) -> bool:
        return actual_keyid == keyid and actual_sig == sig

    return verifier


def envelope_with_payload(payload: bytes) -> dict[str, Any]:
    return {
        "payloadType": PAYLOAD_TYPE,
        "payload": base64.b64encode(payload).decode("ascii"),
        "signatures": [{"keyid": "key-1", "sig": "signature-1"}],
    }


class EnvelopeRoundTripTests(unittest.TestCase):
    def test_create_and_extract_round_trip(self) -> None:
        envelope = create_envelope(STATEMENT, make_signer())

        self.assertEqual(set(envelope), {"payloadType", "payload", "signatures"})
        self.assertEqual(envelope["payloadType"], PAYLOAD_TYPE)
        self.assertEqual(
            envelope["signatures"],
            [{"keyid": "key-1", "sig": "signature-1"}],
        )
        self.assertEqual(envelope_statement(envelope), STATEMENT)

    def test_payload_is_canonical_statement_bytes(self) -> None:
        calls: list[bytes] = []
        envelope = create_envelope(STATEMENT, make_signer(calls=calls))
        payload = base64.b64decode(envelope["payload"], validate=True)

        self.assertEqual(calls, [payload])
        self.assertEqual(payload, canonical_bytes(STATEMENT))
        self.assertEqual(payload.decode("utf-8"), canonical_bytes(STATEMENT).decode("utf-8"))

    def test_envelope_statement_returns_a_new_object(self) -> None:
        envelope = create_envelope(STATEMENT, make_signer())
        statement = envelope_statement(envelope)

        self.assertIsNot(statement, STATEMENT)
        self.assertEqual(statement, STATEMENT)

    def test_payload_is_deterministic(self) -> None:
        first = create_envelope(STATEMENT, make_signer())
        second = create_envelope(copy.deepcopy(STATEMENT), make_signer())

        self.assertEqual(first, second)
        self.assertEqual(first["payload"], second["payload"])
        self.assertEqual(envelope_digest(first), envelope_digest(second))

    def test_key_order_does_not_change_payload(self) -> None:
        reordered = copy.deepcopy(STATEMENT)
        reordered = dict(reversed(list(reordered.items())))
        reordered["subject"] = [dict(reversed(list(reordered["subject"][0].items())))]
        reordered["predicate"] = dict(reversed(list(reordered["predicate"].items())))

        baseline = create_envelope(STATEMENT, make_signer())
        shuffled = create_envelope(reordered, make_signer())

        self.assertEqual(shuffled["payload"], baseline["payload"])
        self.assertEqual(envelope_digest(shuffled), envelope_digest(baseline))

    def test_create_envelope_does_not_mutate_statement(self) -> None:
        statement = copy.deepcopy(STATEMENT)
        snapshot = copy.deepcopy(statement)

        create_envelope(statement, make_signer())

        self.assertEqual(statement, snapshot)

    def test_validation_and_digest_do_not_mutate_envelope(self) -> None:
        envelope = create_envelope(STATEMENT, make_signer())
        snapshot = copy.deepcopy(envelope)

        envelope_statement(envelope)
        envelope_digest(envelope)
        verify_envelope(envelope, make_verifier())

        self.assertEqual(envelope, snapshot)


class EnvelopeValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.envelope = create_envelope(STATEMENT, make_signer())

    def test_rejects_non_object_statement(self) -> None:
        with self.assertRaises(ValueError):
            create_envelope([], make_signer())  # type: ignore[arg-type]

    def test_rejects_non_callable_signer(self) -> None:
        with self.assertRaises(TypeError):
            create_envelope(STATEMENT, None)  # type: ignore[arg-type]

    def test_rejects_malformed_payload_type(self) -> None:
        for payload_type in ("application/json", "", 7):
            malformed = dict(self.envelope, payloadType=payload_type)
            with self.subTest(payload_type=payload_type):
                with self.assertRaises(ValueError):
                    envelope_statement(malformed)

    def test_rejects_missing_or_extra_envelope_fields(self) -> None:
        missing = dict(self.envelope)
        del missing["signatures"]
        with self.assertRaises(ValueError):
            envelope_statement(missing)

        extra = dict(self.envelope, extra="value")
        with self.assertRaises(ValueError):
            envelope_statement(extra)

    def test_rejects_invalid_base64(self) -> None:
        for payload in ("not base64!", "e30", "====="):
            malformed = dict(self.envelope, payload=payload)
            with self.subTest(payload=payload):
                with self.assertRaises(ValueError):
                    envelope_statement(malformed)

    def test_rejects_payload_that_is_not_a_json_object(self) -> None:
        for value in ([1, 2], "text", 5, None, True):
            malformed = envelope_with_payload(json.dumps(value).encode("utf-8"))
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    envelope_statement(malformed)

    def test_rejects_invalid_utf8_payload(self) -> None:
        with self.assertRaises(ValueError):
            envelope_statement(envelope_with_payload(b"\xff\xfe"))

    def test_rejects_duplicate_json_keys(self) -> None:
        malformed = envelope_with_payload(b'{"a":1,"a":2}')
        with self.assertRaises(ValueError):
            envelope_statement(malformed)

    def test_rejects_empty_signature_from_signer(self) -> None:
        for keyid, sig in (("", "signature-1"), ("key-1", ""), (" ", " ")):
            with self.subTest(keyid=keyid, sig=sig):
                with self.assertRaises(ValueError):
                    create_envelope(STATEMENT, make_signer(keyid=keyid, sig=sig))

    def test_rejects_malformed_signer_result(self) -> None:
        for result in (("key-1",), "key-1", ["key-1", "signature-1"]):
            with self.subTest(result=result):
                with self.assertRaises(ValueError):
                    create_envelope(
                        STATEMENT,
                        lambda payload, result=result: result,  # type: ignore[return-value]
                    )

    def test_rejects_empty_signatures_in_envelope(self) -> None:
        malformed = dict(self.envelope, signatures=[])
        with self.assertRaises(ValueError):
            envelope_statement(malformed)
        with self.assertRaises(ValueError):
            envelope_digest(malformed)
        self.assertFalse(verify_envelope(malformed, make_verifier()))

    def test_rejects_empty_keyid_or_sig_in_envelope(self) -> None:
        for keyid, sig in (("", "signature-1"), ("key-1", ""), (" ", " ")):
            malformed = dict(
                self.envelope,
                signatures=[{"keyid": keyid, "sig": sig}],
            )
            with self.subTest(keyid=keyid, sig=sig):
                with self.assertRaises(ValueError):
                    envelope_statement(malformed)
                self.assertFalse(verify_envelope(malformed, make_verifier()))

    def test_rejects_signature_with_extra_fields(self) -> None:
        malformed = dict(
            self.envelope,
            signatures=[{"keyid": "key-1", "sig": "signature-1", "alg": "ed25519"}],
        )
        with self.assertRaises(ValueError):
            envelope_statement(malformed)


class EnvelopeVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.envelope = create_envelope(STATEMENT, make_signer())

    def test_true_verifier_accepts(self) -> None:
        self.assertTrue(verify_envelope(self.envelope, make_verifier()))

    def test_false_verifier_rejects(self) -> None:
        self.assertFalse(verify_envelope(self.envelope, lambda *_: False))

    def test_non_true_truthy_result_rejects(self) -> None:
        for result in (1, "yes", None):
            with self.subTest(result=result):
                self.assertFalse(
                    verify_envelope(self.envelope, lambda *_, result=result: result)
                )

    def test_verifier_exception_rejects(self) -> None:
        def verifier(payload: bytes, keyid: str, sig: str) -> bool:
            raise RuntimeError("verification backend failed")

        self.assertFalse(verify_envelope(self.envelope, verifier))

    def test_verifier_receives_decoded_payload_and_signature_fields(self) -> None:
        seen: list[tuple[bytes, str, str]] = []

        def verifier(payload: bytes, keyid: str, sig: str) -> bool:
            seen.append((payload, keyid, sig))
            return True

        self.assertTrue(verify_envelope(self.envelope, verifier))
        self.assertEqual(
            seen,
            [(canonical_bytes(STATEMENT), "key-1", "signature-1")],
        )

    def test_malformed_envelope_rejects(self) -> None:
        malformed = dict(self.envelope, payloadType="application/json")
        self.assertFalse(verify_envelope(malformed, make_verifier()))
        self.assertFalse(verify_envelope({}, make_verifier()))  # type: ignore[arg-type]

    def test_non_callable_verifier_raises(self) -> None:
        with self.assertRaises(TypeError):
            verify_envelope(self.envelope, None)  # type: ignore[arg-type]

    def test_every_signature_must_verify(self) -> None:
        two_signatures = dict(
            self.envelope,
            signatures=[
                {"keyid": "key-1", "sig": "signature-1"},
                {"keyid": "key-2", "sig": "signature-2"},
            ],
        )

        def accepts_key_one(payload: bytes, keyid: str, sig: str) -> bool:
            return keyid == "key-1" and sig == "signature-1"

        def accepts_both(payload: bytes, keyid: str, sig: str) -> bool:
            return (keyid, sig) in {
                ("key-1", "signature-1"),
                ("key-2", "signature-2"),
            }

        self.assertFalse(verify_envelope(two_signatures, accepts_key_one))
        self.assertTrue(verify_envelope(two_signatures, accepts_both))


class EnvelopeDigestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.envelope = create_envelope(STATEMENT, make_signer())

    def test_digest_is_canonical_sha256(self) -> None:
        expected = hashlib.sha256(
            json.dumps(
                self.envelope,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()

        digest = envelope_digest(self.envelope)

        self.assertIsNotNone(SHA256_DIGEST.fullmatch(digest))
        self.assertEqual(digest, "sha256:" + expected)

    def test_digest_ignores_envelope_key_order(self) -> None:
        reordered = dict(reversed(list(self.envelope.items())))
        self.assertEqual(envelope_digest(reordered), envelope_digest(self.envelope))

    def test_digest_binds_payload_and_signatures(self) -> None:
        changed_signature = dict(
            self.envelope,
            signatures=[{"keyid": "key-1", "sig": "signature-2"}],
        )
        changed_payload = envelope_with_payload(b"{}")

        self.assertNotEqual(envelope_digest(changed_signature), envelope_digest(self.envelope))
        self.assertNotEqual(envelope_digest(changed_payload), envelope_digest(self.envelope))

    def test_digest_rejects_malformed_envelope(self) -> None:
        with self.assertRaises(ValueError):
            envelope_digest({"payloadType": PAYLOAD_TYPE})


if __name__ == "__main__":
    unittest.main()