from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import unittest

from change_harness.root.c0_approval import C0Proof, InMemoryNonceStore
from change_harness.verification.verify import _c0_per_change_errors


def _payload() -> dict:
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


def _proofs() -> list[C0Proof]:
    return [
        C0Proof("root", "root-a", Path("a.pub"), "sig-a"),
        C0Proof("root", "root-b", Path("b.pub"), "sig-b"),
        C0Proof("c0-seat", "seat-a", Path("sa.pub"), "sig-sa", "seat-a", "principal-a"),
        C0Proof("c0-seat", "seat-b", Path("sb.pub"), "sig-sb", "seat-b", "principal-b"),
    ]


class C0PerChangeTests(unittest.TestCase):
    def _verify(self, *, proofs=None, binding=True, policy=None):
        live = {}
        if binding:
            live["c0_approval"] = {
                "payload": _payload(),
                "proofs": proofs if proofs is not None else _proofs(),
                "verify_signature": lambda payload, sig, key: True,
                "nonce_store": InMemoryNonceStore(),
            }
        return _c0_per_change_errors(
            policy if policy is not None else {"c0_approval": {"root_threshold": 2, "seat_threshold": 2}},
            live,
            now=datetime.now(timezone.utc),
            permit={},
        )

    def test_valid_per_change_approval(self) -> None:
        self.assertEqual(self._verify(), [])

    def test_missing_binding_fails_closed(self) -> None:
        errors = self._verify(binding=False)
        self.assertTrue(any("live binding" in error for error in errors))

    def test_one_seat_or_one_root_fails(self) -> None:
        proofs = _proofs()
        self.assertTrue(any("root threshold" in e for e in self._verify(proofs=proofs[1:])))
        self.assertTrue(any("seat threshold" in e for e in self._verify(proofs=proofs[:3])))

    def test_signature_failure_fails(self) -> None:
        live = {
            "c0_approval": {
                "payload": _payload(),
                "proofs": _proofs(),
                "verify_signature": lambda payload, sig, key: False,
                "nonce_store": InMemoryNonceStore(),
            }
        }
        errors = _c0_per_change_errors(
            {"c0_approval": {"root_threshold": 2, "seat_threshold": 2}},
            live,
            now=datetime.now(timezone.utc),
            permit={},
        )
        self.assertTrue(any("invalid signature" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
