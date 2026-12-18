from __future__ import annotations

import base64
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from change_harness.root import c0_approval
from change_harness.root.c0_approval import (
    C0Proof,
    FileNonceStore,
    InMemoryNonceStore,
    canonical_payload,
    verify_c0_approval,
)

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()


def _keypair(directory: Path, name: str) -> Path:
    private = directory / f"{name}.key"
    public = directory / f"{name}.pub"
    subprocess.run(
        ["openssl", "ecparam", "-genkey", "-name", "prime256v1", "-noout", "-out", str(private)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        ["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return public


def _sign(private: Path, payload: bytes) -> str:
    with tempfile.TemporaryDirectory() as raw:
        data = Path(raw) / "payload"
        sig = Path(raw) / "sig"
        data.write_bytes(payload)
        subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(private), "-out", str(sig), str(data)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return base64.b64encode(sig.read_bytes()).decode()


def _verify(payload: bytes, signature: str, public_key: Path) -> bool:
    with tempfile.TemporaryDirectory() as raw:
        data = Path(raw) / "payload"
        sig = Path(raw) / "sig"
        data.write_bytes(payload)
        sig.write_bytes(base64.b64decode(signature))
        result = subprocess.run(
            ["openssl", "dgst", "-sha256", "-verify", str(public_key), "-signature", str(sig), str(data)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return result.returncode == 0


class C0ApprovalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.private = {
            name: cls.dir / f"{name}.key"
            for name in ("root1", "root2", "seat1", "seat2")
        }
        cls.public = {name: _keypair(cls.dir, name) for name in cls.private}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def setUp(self) -> None:
        self.payload = self._payload()
        self.payload_bytes = canonical_payload(self.payload)
        self.proofs = [
            C0Proof("root", "root1", self.public["root1"], _sign(self.private["root1"], self.payload_bytes)),
            C0Proof("root", "root2", self.public["root2"], _sign(self.private["root2"], self.payload_bytes)),
            C0Proof("c0-seat", "seat1-key", self.public["seat1"], _sign(self.private["seat1"], self.payload_bytes), "seat1", "principal1"),
            C0Proof("c0-seat", "seat2-key", self.public["seat2"], _sign(self.private["seat2"], self.payload_bytes), "seat2", "principal2", "verified"),
        ]

    def _payload(self) -> dict:
        now = datetime.now(timezone.utc)
        return {
            "repo": "Agentic-Harness-Stack/change-harness",
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "candidate_tree": "c" * 40,
            "policy_digest": "sha256:" + "1" * 64,
            "epoch": 1,
            "c0_paths_digest": "sha256:" + "2" * 64,
            "evidence_collection_digest": "sha256:" + "3" * 64,
            "evidence_summary_digest": "sha256:" + "4" * 64,
            "verifier_provenance_digest": "sha256:" + "5" * 64,
            "seat_registry_digest": "sha256:" + "6" * 64,
            "seat_registry_version": 1,
            "seat_registry_epoch": 2,
            "nonce": "nonce-1",
            "issued_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=5)).isoformat(),
        }

    def test_valid_two_root_two_seat_proof(self) -> None:
        self.assertEqual(
            verify_c0_approval(self.payload, self.proofs, _verify, root_threshold=2, seat_threshold=2),
            [],
        )

    def test_root_only_and_one_seat_fail(self) -> None:
        errors = verify_c0_approval(self.payload, self.proofs[:1] + self.proofs[2:3], _verify)
        self.assertTrue(any("root threshold" in error for error in errors))
        self.assertTrue(any("seat threshold" in error for error in errors))

    def test_duplicate_seat_and_wrong_payload_fail(self) -> None:
        duplicate = self.proofs[:2] + [self.proofs[2], self.proofs[2]]
        errors = verify_c0_approval(self.payload, duplicate, _verify)
        self.assertTrue(any("distinct" in error for error in errors))
        wrong = dict(self.payload)
        wrong["head_sha"] = "d" * 40
        errors = verify_c0_approval(wrong, self.proofs, _verify)
        self.assertTrue(any("invalid signature" in error for error in errors))

    def test_requires_one_verified_independent_seat(self) -> None:
        unverified = [
            C0Proof(
                proof.role,
                proof.key_id,
                proof.public_key,
                proof.signature,
                proof.seat,
                proof.principal,
                "claimed",
            )
            for proof in self.proofs
        ]
        errors = verify_c0_approval(self.payload, unverified, _verify)
        self.assertIn(
            "C0 approval requires at least one verified independent/security seat",
            errors,
        )

    def test_expiry_and_nonce_replay_fail(self) -> None:
        old = dict(self.payload)
        old["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        errors = verify_c0_approval(old, self.proofs, _verify)
        self.assertTrue(any("expired" in error for error in errors))
        store = InMemoryNonceStore()
        self.assertEqual(verify_c0_approval(self.payload, self.proofs, _verify, nonce_store=store), [])
        errors = verify_c0_approval(self.payload, self.proofs, _verify, nonce_store=store)
        self.assertTrue(any("nonce" in error for error in errors))

    def _proofs_for(self, payload: dict) -> list[C0Proof]:
        data = canonical_payload(payload)
        return [
            C0Proof("root", "root1", self.public["root1"], _sign(self.private["root1"], data)),
            C0Proof("root", "root2", self.public["root2"], _sign(self.private["root2"], data)),
            C0Proof(
                "c0-seat",
                "seat1-key",
                self.public["seat1"],
                _sign(self.private["seat1"], data),
                "seat1",
                "principal1",
            ),
            C0Proof(
                "c0-seat",
                "seat2-key",
                self.public["seat2"],
                _sign(self.private["seat2"], data),
                "seat2",
                "principal2",
                "verified",
            ),
        ]

    def test_canonical_payload_is_compact_and_key_sorted(self) -> None:
        self.assertEqual(
            canonical_payload({"b": 1, "a": {"d": 2, "c": 3}}),
            b'{"a":{"c":3,"d":2},"b":1}',
        )

    def test_each_missing_payload_field_is_named(self) -> None:
        for field in (
            "repo",
            "base_sha",
            "head_sha",
            "candidate_tree",
            "policy_digest",
            "epoch",
            "c0_paths_digest",
            "evidence_collection_digest",
            "evidence_summary_digest",
            "verifier_provenance_digest",
            "seat_registry_digest",
            "nonce",
            "issued_at",
            "expires_at",
        ):
            payload = dict(self.payload)
            payload.pop(field)
            self.assertEqual(
                verify_c0_approval(payload, [], _verify),
                [f"missing payload field: {field}"],
            )

    def test_zulu_timestamps_are_accepted(self) -> None:
        now = datetime.now(timezone.utc)
        payload = dict(self.payload)
        payload["issued_at"] = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        payload["expires_at"] = (now + timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        self.assertEqual(
            verify_c0_approval(payload, self._proofs_for(payload), _verify, now=now),
            [],
        )

    def test_timestamp_parse_and_boundary_rules(self) -> None:
        invalid = dict(self.payload)
        invalid["issued_at"] = "not-a-date"
        self.assertEqual(
            verify_c0_approval(invalid, self.proofs, _verify),
            ["issued_at/expires_at are not ISO-8601"],
        )

        now = datetime.now(timezone.utc)
        expired = dict(self.payload)
        expired["issued_at"] = (now - timedelta(minutes=2)).isoformat()
        expired["expires_at"] = now.isoformat()
        self.assertEqual(
            verify_c0_approval(expired, self._proofs_for(expired), _verify, now=now),
            ["C0 approval is expired"],
        )

        equal_issued = dict(self.payload)
        equal_issued["issued_at"] = now.isoformat()
        equal_issued["expires_at"] = (now + timedelta(minutes=1)).isoformat()
        self.assertEqual(
            verify_c0_approval(
                equal_issued, self._proofs_for(equal_issued), _verify, now=now
            ),
            [],
        )

        equal_expiry = dict(self.payload)
        equal_expiry["issued_at"] = (now + timedelta(seconds=1)).isoformat()
        equal_expiry["expires_at"] = (now + timedelta(seconds=1)).isoformat()
        errors = verify_c0_approval(
            equal_expiry, self._proofs_for(equal_expiry), _verify, now=now
        )
        self.assertIn("C0 approval is not yet valid", errors)
        self.assertIn("expires_at must be after issued_at", errors)

    def test_unknown_role_and_threshold_errors_are_specific(self) -> None:
        unknown = [
            *self.proofs,
            C0Proof(
                "other",
                "other-key",
                self.public["root1"],
                self.proofs[0].signature,
            ),
        ]
        self.assertIn("unknown proof role", verify_c0_approval(self.payload, unknown, _verify))
        self.assertIn(
            "root threshold not met",
            verify_c0_approval(self.payload, self.proofs[:1] + self.proofs[2:], _verify),
        )
        self.assertIn(
            "C0 seat threshold not met",
            verify_c0_approval(self.payload, self.proofs[:2] + self.proofs[2:3], _verify),
        )

    def test_duplicate_identities_are_specific(self) -> None:
        one_root, second_root, first_seat, second_seat = self.proofs
        duplicate_root_key = C0Proof(
            "root", "root1", second_root.public_key, second_root.signature
        )
        self.assertIn(
            "root key ids are not distinct",
            verify_c0_approval(
                self.payload, [one_root, duplicate_root_key, first_seat, second_seat], _verify
            ),
        )
        duplicate_root_public = C0Proof(
            "root", "root2", one_root.public_key, second_root.signature
        )
        self.assertIn(
            "root public keys are not distinct",
            verify_c0_approval(
                self.payload, [one_root, duplicate_root_public, first_seat, second_seat], _verify
            ),
        )
        duplicate_seat_key = C0Proof(
            "c0-seat",
            "seat1-key",
            second_seat.public_key,
            second_seat.signature,
            "seat2",
            "principal2",
        )
        self.assertIn(
            "C0 seat key ids are not distinct",
            verify_c0_approval(
                self.payload, [one_root, second_root, first_seat, duplicate_seat_key], _verify
            ),
        )
        duplicate_seat_public = C0Proof(
            "c0-seat",
            "seat2-key",
            first_seat.public_key,
            second_seat.signature,
            "seat2",
            "principal2",
        )
        self.assertIn(
            "C0 seat public keys are not distinct",
            verify_c0_approval(
                self.payload, [one_root, second_root, first_seat, duplicate_seat_public], _verify
            ),
        )
        duplicate_seat_id = C0Proof(
            "c0-seat",
            "seat2-key",
            second_seat.public_key,
            second_seat.signature,
            "seat1",
            "principal2",
        )
        self.assertIn(
            "C0 seat ids are not distinct",
            verify_c0_approval(
                self.payload, [one_root, second_root, first_seat, duplicate_seat_id], _verify
            ),
        )
        duplicate_principal = C0Proof(
            "c0-seat",
            "seat2-key",
            second_seat.public_key,
            second_seat.signature,
            "seat2",
            "principal1",
        )
        self.assertIn(
            "C0 seat principals are not distinct",
            verify_c0_approval(
                self.payload, [one_root, second_root, first_seat, duplicate_principal], _verify
            ),
        )
        missing_seat = C0Proof(
            "c0-seat",
            "seat2-key",
            second_seat.public_key,
            second_seat.signature,
            None,
            "principal2",
        )
        self.assertIn(
            "C0 seat proof lacks seat/principal",
            verify_c0_approval(
                self.payload, [one_root, second_root, first_seat, missing_seat], _verify
            ),
        )

    def test_nonce_store_is_bound_to_the_payload_nonce(self) -> None:
        second = dict(self.payload)
        second["nonce"] = "nonce-2"
        second_proofs = self._proofs_for(second)
        store = InMemoryNonceStore()
        self.assertEqual(
            verify_c0_approval(self.payload, self.proofs, _verify, nonce_store=store), []
        )
        self.assertEqual(
            verify_c0_approval(second, second_proofs, _verify, nonce_store=store), []
        )
        errors = verify_c0_approval(second, second_proofs, _verify, nonce_store=store)
        self.assertEqual(errors, ["C0 approval nonce was already consumed"])


    def test_file_nonce_store_is_durable_and_atomic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = FileNonceStore(root)
            second = FileNonceStore(root)
            self.assertTrue(first.consume("nonce-1"))
            self.assertFalse(first.consume("nonce-1"))
            self.assertFalse(second.consume("nonce-1"))
            self.assertTrue(second.consume("../escape/nonce-2"))
            self.assertFalse(first.consume(""))
            entries = list(root.iterdir())
            self.assertEqual(len(entries), 2)
            self.assertTrue(all(len(entry.name) == 64 for entry in entries))
            self.assertFalse((root.parent / "escape").exists())
            for entry in entries:
                self.assertEqual(entry.read_text(encoding="utf-8"), "consumed\n")
                self.assertEqual(entry.stat().st_mode & 0o777, 0o600)

    def test_file_nonce_store_creates_nested_directory_and_fsyncs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "nested" / "nonces"
            with mock.patch.object(c0_approval.os, "fsync") as fsync:
                store = FileNonceStore(target)
                self.assertTrue(target.is_dir())
                self.assertTrue(store.consume("nonce-1"))
                fsync.assert_called_once()
            self.assertFalse(store.consume("nonce-1"))
    def test_seat_registry_fields_are_validated(self) -> None:
        for field, value, message in (
            ("seat_registry_version", 0, "seat_registry_version"),
            ("seat_registry_version", True, "seat_registry_version"),
            ("seat_registry_epoch", -1, "seat_registry_epoch"),
            ("seat_registry_epoch", "1", "seat_registry_epoch"),
        ):
            payload = dict(self.payload)
            payload[field] = value
            with self.subTest(field=field, value=value):
                self.assertTrue(
                    any(
                        message in error
                        for error in verify_c0_approval(payload, [], _verify)
                    )
                )

    def test_thresholds_cannot_be_lowered_below_two(self) -> None:
        for key in ("root_threshold", "seat_threshold"):
            for value in (1, 0, -1, True, "2"):
                with self.subTest(key=key, value=value):
                    errors = verify_c0_approval(
                        self.payload,
                        self.proofs,
                        _verify,
                        **{key: value},
                    )
                    self.assertTrue(
                        any("threshold must be at least 2" in error for error in errors),
                        errors,
                    )

    def test_root_key_cannot_double_as_a_c0_seat_key(self) -> None:
        duplicate = C0Proof(
            "c0-seat",
            "root1",
            self.public["root1"],
            self.proofs[0].signature,
            "seat-x",
            "principal-x",
            "verified",
        )
        proofs = self.proofs[:1] + self.proofs[2:3] + [duplicate]
        errors = verify_c0_approval(self.payload, proofs, _verify)
        self.assertTrue(
            any("root and C0 seat key ids must be distinct" in error for error in errors),
            errors,
        )
        same_public = C0Proof(
            "c0-seat",
            "seat-x",
            self.public["root1"],
            self.proofs[0].signature,
            "seat-x",
            "principal-x",
            "verified",
        )
        proofs = self.proofs[:1] + self.proofs[2:3] + [same_public]
        errors = verify_c0_approval(self.payload, proofs, _verify)
        self.assertTrue(
            any("root and C0 seat public keys must be distinct" in error for error in errors),
            errors,
        )

    def test_payload_field_formats_are_validated(self) -> None:
        cases = [
            ("base_sha", "xyz"),
            ("head_sha", "A" * 40),
            ("candidate_tree", "short"),
            ("policy_digest", "sha256:short"),
            ("c0_paths_digest", "md5:" + "1" * 64),
            ("evidence_collection_digest", "sha256:" + "G" * 64),
            ("evidence_summary_digest", "sha256:summary"),
            ("verifier_provenance_digest", "sha256:provenance"),
            ("seat_registry_digest", "sha256:registry"),
            ("epoch", -1),
            ("epoch", "1"),
        ]
        for field, value in cases:
            payload = dict(self.payload)
            payload[field] = value
            with self.subTest(field=field, value=value):
                errors = verify_c0_approval(payload, [], _verify)
                self.assertTrue(errors, errors)

    def test_seat_registry_membership_is_enforced_when_supplied(self) -> None:
        class Registry:
            signature_verified = True
            bindings = {
                (proof.seat, proof.principal): SimpleNamespace(
                    seat=proof.seat,
                    principal=proof.principal,
                    key_id=proof.key_id,
                )
                for proof in self.proofs[2:]
            }
        self.assertEqual(
            verify_c0_approval(
                self.payload, self.proofs, _verify, seat_registry=Registry()
            ),
            [],
        )
        class Unverified(Registry):
            signature_verified = False
        errors = verify_c0_approval(
            self.payload, self.proofs, _verify, seat_registry=Unverified()
        )
        self.assertIn("C0 seat registry is not verified", errors)
        class MissingSeat(Registry):
            bindings = {
                ("other", "principal"): SimpleNamespace(
                    seat="other", principal="principal", key_id="other-key"
                )
            }
        errors = verify_c0_approval(
            self.payload, self.proofs, _verify, seat_registry=MissingSeat()
        )
        self.assertTrue(
            any("not in the seat registry" in error for error in errors), errors
        )
        class WrongKey(Registry):
            bindings = {
                (proof.seat, proof.principal): SimpleNamespace(
                    seat=proof.seat,
                    principal=proof.principal,
                    key_id="wrong-key",
                )
                for proof in self.proofs[2:]
            }
        errors = verify_c0_approval(
            self.payload, self.proofs, _verify, seat_registry=WrongKey()
        )
        self.assertTrue(
            any("does not match the seat registry" in error for error in errors), errors
        )


    def test_exact_format_and_registry_validation_messages(self) -> None:
        cases = (
            ("base_sha", "xyz", "base_sha must be 40 hex characters"),
            ("head_sha", "A" * 40, "head_sha must be 40 hex characters"),
            ("candidate_tree", "short", "candidate_tree must be 40 hex characters"),
            ("policy_digest", "sha256:short", "policy_digest must be sha256:<64 hex>"),
            ("c0_paths_digest", "md5:" + "1" * 64, "c0_paths_digest must be sha256:<64 hex>"),
            ("evidence_collection_digest", "sha256:" + "G" * 64, "evidence_collection_digest must be sha256:<64 hex>"),
            ("evidence_summary_digest", "sha256:summary", "evidence_summary_digest must be sha256:<64 hex>"),
            ("verifier_provenance_digest", "sha256:provenance", "verifier_provenance_digest must be sha256:<64 hex>"),
            ("seat_registry_digest", "sha256:registry", "seat_registry_digest must be sha256:<64 hex>"),
            ("epoch", -1, "epoch must be a non-negative integer"),
            ("epoch", "1", "epoch must be a non-negative integer"),
            ("epoch", True, "epoch must be a non-negative integer"),
            ("nonce", "", "missing payload field: nonce"),
            ("nonce", "   ", "nonce must be a non-empty string"),
            ("nonce", 1, "nonce must be a non-empty string"),
            ("seat_registry_version", 0, "seat_registry_version must be a positive integer"),
            ("seat_registry_version", True, "seat_registry_version must be a positive integer"),
            ("seat_registry_epoch", -1, "seat_registry_epoch must be a non-negative integer"),
            ("seat_registry_epoch", "1", "seat_registry_epoch must be a non-negative integer"),
        )
        for field, value, message in cases:
            payload = dict(self.payload)
            payload[field] = value
            with self.subTest(field=field, value=value):
                self.assertEqual(verify_c0_approval(payload, [], _verify), [message])


if __name__ == "__main__":
    unittest.main()
