from __future__ import annotations

import base64
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.root import root_sign
from change_harness.root.grant_authority import GrantAuthority, GrantAuthorityError


class GrantAuthorityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.document = {
            "schema": "change-harness/standing-grant/v0.1",
            "grant_id": "g-1",
            "valid_from": "2026-01-01T00:00:00Z",
            "valid_until": "2027-01-01T00:00:00Z",
            "required_seats": ["primary", "adversarial"],
            "scopes": [
                {
                    "paths": ["tests/**"],
                    "risk": "R3",
                    "required_seats": ["primary", "adversarial"],
                }
            ],
            "forbidden_paths": ["root/**"],
        }
        self.grants = self.root / "standing-grants.json"
        self.bundle = self.root / "standing-grants.bundle"
        self.grants.write_text(json.dumps(self.document), encoding="utf-8")
        signature = base64.b64encode(b"x" * 64).decode("ascii")
        root_sign.sign_document(
            self.grants,
            key_id="root-key",
            signer=lambda _payload: signature,
            out=self.bundle,
        )
        self.seats = [
            {"seat": "primary", "principal": "agent:a", "key_id": "key-a"},
            {"seat": "adversarial", "principal": "agent:b", "key_id": "key-b"},
        ]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def authority(self, verifier=lambda _payload, _signature: True) -> GrantAuthority:
        return GrantAuthority(self.grants, self.bundle, verifier=verifier)

    def test_accepts_a_signed_grant_for_covered_paths(self) -> None:
        authority = self.authority()
        self.assertTrue(
            authority(
                "g-1",
                {
                    "risk": "R3",
                    "paths": ["tests/test_gate.py"],
                    "seats": self.seats,
                    "now": datetime(2026, 6, 1, tzinfo=UTC),
                    "quorum_ok": True,
                },
            )
        )

    def test_rejects_wrong_grant_missing_quorum_scope_or_signature(self) -> None:
        authority = self.authority()
        now = datetime(2026, 6, 1, tzinfo=UTC)
        self.assertFalse(
            authority(
                "other",
                {"risk": "R3", "paths": ["tests/x.py"], "seats": self.seats, "now": now, "quorum_ok": True},
            )
        )
        self.assertFalse(
            authority(
                "g-1",
                {"risk": "R3", "paths": ["tests/x.py"], "seats": [], "now": now, "quorum_ok": True},
            )
        )
        self.assertFalse(
            authority(
                "g-1",
                {"risk": "R3", "paths": ["src/app.py"], "seats": self.seats, "now": now, "quorum_ok": True},
            )
        )
        self.assertFalse(
            authority(
                "g-1",
                {
                    "risk": "R3",
                    "paths": ["tests/x.py"],
                    "seats": self.seats,
                    "now": datetime(2028, 1, 1, tzinfo=UTC),
                    "quorum_ok": True,
                },
            )
        )

    def test_rejects_an_unverified_bundle(self) -> None:
        with self.assertRaises(GrantAuthorityError):
            self.authority(lambda _payload, _signature: False)

    def test_bundle_is_bound_to_the_document_name(self) -> None:
        other = self.root / "other.json"
        other.write_text(json.dumps(self.document), encoding="utf-8")
        with self.assertRaises(GrantAuthorityError):
            GrantAuthority(other, self.bundle, verifier=lambda _p, _s: True)


    def test_rejects_c0_and_missing_risk_context(self) -> None:
        authority = self.authority()
        now = datetime(2026, 6, 1, tzinfo=UTC)
        base = {
            "paths": ["tests/test_gate.py"],
            "seats": self.seats,
            "now": now,
            "quorum_ok": True,
        }
        self.assertFalse(authority("g-1", {**base, "risk": "C0"}))
        self.assertFalse(authority("g-1", base))
        self.assertFalse(authority("g-1", {**base, "risk": "R2"}))

if __name__ == "__main__":
    unittest.main()
