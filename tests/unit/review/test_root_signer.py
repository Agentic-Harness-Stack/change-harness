from __future__ import annotations

import base64
import hashlib
import unittest

from change_harness.custody.registry import sign_registry, verify_registry
from change_harness.root import root_custody
from change_harness.review.r3_seats import (
    CustodyRootSigner,
    FixtureRootSigner,
    RootSigner,
    RootSignerError,
)

SECRET = b"fixture-root-key"
PRIVATE_MARKER = "-----BEGIN " + "PRIVATE KEY-----"
PUBLIC_KEY = b"-----BEGIN PUBLIC KEY-----\nRklYVFVSRQ==\n-----END PUBLIC KEY-----\n"
SEAT_BINDING = {
    "seat": "primary_reviewer",
    "principal": "agent:alpha",
    "vendor": "vendor-a",
    "model_family": "model-a",
    "framework": "framework-a",
    "context": "ctx-a",
    "key_id": "key-alpha",
}


def signer(payload: bytes) -> str:
    return base64.b64encode(
        hashlib.sha256(SECRET + payload).digest()
    ).decode("ascii")


def verifier(payload: bytes, signature: str) -> bool:
    try:
        raw = base64.b64decode(signature, validate=True)
    except ValueError:
        return False
    return raw == hashlib.sha256(SECRET + payload).digest()


def make_signer(**overrides: object) -> FixtureRootSigner:
    values: dict[str, object] = {
        "key_id": "root-fixture",
        "public_key": PUBLIC_KEY,
        "signer": signer,
    }
    values.update(overrides)
    return FixtureRootSigner(**values)  # type: ignore[arg-type]


class RootSignerTests(unittest.TestCase):
    def test_fixture_signer_satisfies_the_port(self) -> None:
        self.assertIsInstance(make_signer(), RootSigner)

    def test_key_id_and_public_key_are_exposed(self) -> None:
        root = make_signer()
        self.assertEqual(root.key_id(), "root-fixture")
        self.assertEqual(root.public_key(), PUBLIC_KEY)

    def test_sign_is_detached_and_exact(self) -> None:
        seen: list[bytes] = []

        def recording_sign(payload: bytes) -> str:
            seen.append(payload)
            return signer(payload)

        root = make_signer(signer=recording_sign)
        payload = b'{"payload":true}'
        signature = root.sign(payload)
        self.assertEqual(seen, [payload])
        self.assertEqual(signature, signer(payload))

    def test_registry_roundtrip_uses_the_existing_path(self) -> None:
        root = make_signer()
        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 1,
            "bindings": [SEAT_BINDING],
        }
        signed = sign_registry(document, key_id=root.key_id(), signer=root)
        loaded = verify_registry(signed, verifier)
        self.assertTrue(loaded.signature_verified)
        self.assertEqual(loaded.signature_key_id, "root-fixture")
        self.assertEqual(loaded.version, 1)
        self.assertEqual(loaded.epoch, 1)

    def test_private_key_bytes_are_refused(self) -> None:
        with self.assertRaises(RootSignerError):
            make_signer(public_key=PRIVATE_MARKER.encode("ascii") + b"\nAAAA\n")

    def test_private_key_marker_in_key_id_is_refused(self) -> None:
        with self.assertRaises(RootSignerError):
            make_signer(key_id=PRIVATE_MARKER)

    def test_private_key_signature_is_refused(self) -> None:
        root = make_signer(signer=lambda _payload: PRIVATE_MARKER)
        with self.assertRaises(RootSignerError):
            root.sign(b"payload")

    def test_empty_signature_is_refused(self) -> None:
        root = make_signer(signer=lambda _payload: "   ")
        with self.assertRaises(RootSignerError):
            root.sign(b"payload")

    def test_repr_does_not_include_public_key_bytes(self) -> None:
        root = make_signer()
        self.assertNotIn(PUBLIC_KEY.decode("ascii"), repr(root))
        self.assertIn("root-fixture", repr(root))

    def test_non_bytes_payload_is_refused(self) -> None:
        root = make_signer()
        with self.assertRaises(RootSignerError):
            root.sign("not-bytes")  # type: ignore[arg-type]


class CustodyRootSignerTests(unittest.TestCase):
    def test_custody_store_signs_and_exposes_only_public_material(self) -> None:
        key = root_custody.generate_root_key()

        class Store:
            def load(self):
                return key

        signer_impl = CustodyRootSigner(Store())
        payload = b'{"root":true}'
        signature = signer_impl.sign(payload)
        self.assertEqual(signer_impl.key_id(), key.key_id)
        self.assertTrue(
            root_custody.verify_payload(
                signer_impl.public_key().decode("ascii"), payload, signature
            )
        )
        self.assertNotIn(b"PRIVATE", signer_impl.public_key())


if __name__ == "__main__":
    unittest.main()
