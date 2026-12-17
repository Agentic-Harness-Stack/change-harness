from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.root.grants import authorize_r3_grant, load_grants, verify_grant

NOW = datetime(2026, 11, 23, tzinfo=UTC)

#: Every grant call needs a fully independent quorum now: one attestation per
#: required seat, distinct principals and distinct key ids. Tests that pass no
#: seats are asserting a refusal, which is the other half of the contract.
SEATS = [
    {"seat": "qianwen", "principal": "agent-a", "key_id": "key-a"},
    {"seat": "workbuddy", "principal": "agent-b", "key_id": "key-b"},
]


class GrantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.grant = {
            "schema": "change-harness/standing-grant/v0.1",
            "grant_id": "test",
            "valid_from": "2026-11-23T00:00:00Z",
            "valid_until": "2027-02-28T00:00:00Z",
            "scopes": [{"paths": ["docs/design/**", "templates/hosts/**"]}],
            "forbidden_paths": ["root/**", ".github/**", "scripts/**"],
            "signature": "detached",
            "required_seats": ["qianwen", "workbuddy"],
        }

    def test_allowed_path(self) -> None:
        ok, reason = authorize_r3_grant(self.grant, ["docs/design/a.md"], now=NOW, signature_verified=True, quorum_ok=True, seats=SEATS)
        self.assertTrue(ok, reason)

    def test_forbidden_path(self) -> None:
        ok, reason = authorize_r3_grant(self.grant, ["root/trustees.yaml"], now=NOW, signature_verified=True, quorum_ok=True, seats=SEATS)
        self.assertFalse(ok)
        # ``root/**`` is refused by the hard-coded barrier before the grant's
        # own forbidden list is consulted, so the reason names protection.
        self.assertIn("not delegable", reason)

    def test_outside_scope(self) -> None:
        ok, reason = authorize_r3_grant(self.grant, ["src/core.py"], now=NOW, signature_verified=True, quorum_ok=True, seats=SEATS)
        self.assertFalse(ok)

    def test_c0_scoped_grant_is_rejected(self) -> None:
        grant = dict(self.grant)
        grant["scopes"] = [
            {"paths": ["docs/**"], "risk": "C0-scoped", "required_seats": ["qianwen", "workbuddy"]}
        ]
        ok, reason = authorize_r3_grant(
            grant,
            ["docs/design/a.md"],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=SEATS,
        )
        self.assertFalse(ok)
        self.assertIn("R3 only", reason)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c0-grant.json"
            path.write_text(json.dumps(grant), encoding="utf-8")
            with self.assertRaisesRegex(Exception, "R3 only"):
                load_grants(path)

    def test_normalized_forbidden_pattern_is_enforced(self) -> None:
        grant = dict(self.grant)
        grant["scopes"] = [{"paths": ["secrets/**"]}]
        grant["forbidden_paths"] = ["docs/../secrets/**"]
        ok, reason = authorize_r3_grant(
            grant,
            ["secrets/token.txt"],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=SEATS,
        )
        self.assertFalse(ok)
        self.assertIn("forbidden", reason)

    def test_expired(self) -> None:
        ok, _ = authorize_r3_grant(self.grant, ["docs/design/a.md"], now=datetime(2027, 3, 1, tzinfo=UTC), signature_verified=True, quorum_ok=True, seats=SEATS)
        self.assertFalse(ok)

    def test_quorum_required(self) -> None:
        grant = dict(self.grant)
        ok, reason = authorize_r3_grant(grant, ["docs/design/a.md"], now=NOW, signature_verified=True)
        self.assertFalse(ok)
        self.assertIn("quorum", reason)
        ok, _ = authorize_r3_grant(grant, ["docs/design/a.md"], now=NOW, signature_verified=True, quorum_ok=True, seats=SEATS)
        self.assertTrue(ok)

    def test_unsigned_grant_is_rejected(self) -> None:
        grant = dict(self.grant)
        del grant["signature"]
        ok, reason = authorize_r3_grant(grant, ["docs/design/a.md"], now=NOW, signature_verified=True, quorum_ok=True, seats=SEATS)
        self.assertFalse(ok)
        self.assertIn("signature", reason)

    def test_signature_required(self) -> None:
        grant = dict(self.grant)
        self.assertFalse(authorize_r3_grant(grant, ["docs/design/a.md"], now=NOW, quorum_ok=True)[0])
        ok, _ = authorize_r3_grant(grant, ["docs/design/a.md"], now=NOW, signature_verified=True, quorum_ok=True, seats=SEATS)
        self.assertTrue(ok)
        self.assertTrue(verify_grant(grant, ["docs/design/a.md"], lambda _: True, now=NOW, quorum_ok=True, seats=SEATS)[0])
        self.assertFalse(verify_grant(grant, ["docs/design/a.md"], lambda _: False, now=NOW, quorum_ok=True, seats=SEATS)[0])

    def test_no_seats_is_rejected(self) -> None:
        ok, reason = authorize_r3_grant(self.grant, ["docs/design/a.md"], now=NOW, signature_verified=True, quorum_ok=True)
        self.assertFalse(ok)
        self.assertIn("no attested seats", reason)

    def test_one_principal_two_seats_is_rejected(self) -> None:
        seats = [dict(SEATS[0]), {**SEATS[1], "principal": SEATS[0]["principal"]}]
        ok, reason = authorize_r3_grant(self.grant, ["docs/design/a.md"], now=NOW, signature_verified=True, quorum_ok=True, seats=seats)
        self.assertFalse(ok)
        self.assertIn("distinct principals", reason)

    def test_missing_required_seat_is_rejected(self) -> None:
        ok, reason = authorize_r3_grant(self.grant, ["docs/design/a.md"], now=NOW, signature_verified=True, quorum_ok=True, seats=SEATS[:1])
        self.assertFalse(ok)
        self.assertIn("has no attestation", reason)

    def test_load(self) -> None:
        self.assertEqual(load_grants(repo_root() / "root" / "standing-grants.example.json")["grant_id"], "example-docs-adapters")


if __name__ == "__main__":
    unittest.main()
