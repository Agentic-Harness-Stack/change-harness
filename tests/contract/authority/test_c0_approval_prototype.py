from __future__ import annotations

import base64
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TOOL = REPO / "tests" / "contract" / "authority" / "c0_approval_prototype.py"


def _load():
    spec = importlib.util.spec_from_file_location("_c0_approval_prototype_test", TOOL)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {TOOL}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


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
    return private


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


def _payload(module) -> dict:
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


class C0ApprovalPrototypeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.module = _load()
        self.payload = _payload(self.module)
        self.payload_bytes = self.module.canonical_payload(self.payload)
        self.private = {name: _keypair(self.dir, name) for name in ("root1", "root2", "root3", "seat1", "seat2")}
        self.public = {name: self.dir / f"{name}.pub" for name in self.private}
        self.proofs = [
            self.module.Proof("root", "root1", self.public["root1"], _sign(self.private["root1"], self.payload_bytes)),
            self.module.Proof("root", "root2", self.public["root2"], _sign(self.private["root2"], self.payload_bytes)),
            self.module.Proof("c0-seat", "seat1-key", self.public["seat1"], _sign(self.private["seat1"], self.payload_bytes), "seat1", "principal1"),
            self.module.Proof("c0-seat", "seat2-key", self.public["seat2"], _sign(self.private["seat2"], self.payload_bytes), "seat2", "principal2"),
        ]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_valid_two_root_two_seat_proof(self) -> None:
        self.assertEqual(
            self.module.verify_c0_approval(self.payload, self.proofs, root_threshold=2, seat_threshold=2),
            [],
        )

    def test_root_only_and_one_seat_fail(self) -> None:
        errors = self.module.verify_c0_approval(
            self.payload, self.proofs[:1] + self.proofs[2:3], root_threshold=2, seat_threshold=2
        )
        self.assertTrue(any("root threshold" in error for error in errors))
        self.assertTrue(any("seat threshold" in error for error in errors))

    def test_duplicate_seat_and_wrong_payload_fail(self) -> None:
        duplicate = self.proofs[:2] + [self.proofs[2], self.proofs[2]]
        errors = self.module.verify_c0_approval(self.payload, duplicate, root_threshold=2, seat_threshold=2)
        self.assertTrue(any("distinct" in error for error in errors))
        wrong = dict(self.payload)
        wrong["head_sha"] = "d" * 40
        errors = self.module.verify_c0_approval(wrong, self.proofs, root_threshold=2, seat_threshold=2)
        self.assertTrue(any("invalid signature" in error for error in errors))

    def test_expiry_and_nonce_replay_fail(self) -> None:
        old = dict(self.payload)
        old["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        errors = self.module.verify_c0_approval(old, self.proofs, root_threshold=2, seat_threshold=2)
        self.assertTrue(any("expired" in error for error in errors))
        store = self.module.NonceStore()
        self.assertEqual(
            self.module.verify_c0_approval(self.payload, self.proofs, root_threshold=2, seat_threshold=2, nonce_store=store),
            [],
        )
        errors = self.module.verify_c0_approval(self.payload, self.proofs, root_threshold=2, seat_threshold=2, nonce_store=store)
        self.assertTrue(any("nonce" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
