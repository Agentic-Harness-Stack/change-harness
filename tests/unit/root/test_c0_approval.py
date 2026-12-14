from __future__ import annotations

import base64
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from change_harness.root.c0_approval import (
    C0Proof,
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
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.payload = self._payload()
        self.payload_bytes = canonical_payload(self.payload)
        self.private = {name: self.dir / f"{name}.key" for name in ("root1", "root2", "seat1", "seat2")}
        self.public = {name: _keypair(self.dir, name) for name in self.private}
        self.proofs = [
            C0Proof("root", "root1", self.public["root1"], _sign(self.private["root1"], self.payload_bytes)),
            C0Proof("root", "root2", self.public["root2"], _sign(self.private["root2"], self.payload_bytes)),
            C0Proof("c0-seat", "seat1-key", self.public["seat1"], _sign(self.private["seat1"], self.payload_bytes), "seat1", "principal1"),
            C0Proof("c0-seat", "seat2-key", self.public["seat2"], _sign(self.private["seat2"], self.payload_bytes), "seat2", "principal2"),
        ]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _payload(self) -> dict:
        now = datetime.now(timezone.utc)
        return {
            "repo": "Agentic-Harness-Stack/change-harness",
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "candidate_tree": "c" * 40,
            "policy_digest": "sha256:policy",
            "epoch": 1,
            "c0_paths_digest": "sha256:c0",
            "evidence_collection_digest": "sha256:evidence",
            "evidence_summary_digest": "sha256:summary",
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

    def test_expiry_and_nonce_replay_fail(self) -> None:
        old = dict(self.payload)
        old["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        errors = verify_c0_approval(old, self.proofs, _verify)
        self.assertTrue(any("expired" in error for error in errors))
        store = InMemoryNonceStore()
        self.assertEqual(verify_c0_approval(self.payload, self.proofs, _verify, nonce_store=store), [])
        errors = verify_c0_approval(self.payload, self.proofs, _verify, nonce_store=store)
        self.assertTrue(any("nonce" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
