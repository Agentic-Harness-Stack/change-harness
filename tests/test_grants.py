from __future__ import annotations

import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.grants import authorize_c0, load_grants, verify_grant

NOW = datetime(2026, 11, 23, tzinfo=UTC)


class GrantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.grant = {
            "schema": "change-harness/standing-grant/v0.1",
            "grant_id": "test",
            "valid_from": "2026-11-23T00:00:00Z",
            "valid_until": "2027-02-28T00:00:00Z",
            "scopes": [{"paths": ["docs/design/**", "adapters/**"]}],
            "forbidden_paths": ["root/**", ".github/**", "scripts/**"],
        }

    def test_allowed_path(self) -> None:
        ok, reason = authorize_c0(self.grant, ["docs/design/a.md"], now=NOW)
        self.assertTrue(ok, reason)

    def test_forbidden_path(self) -> None:
        ok, reason = authorize_c0(self.grant, ["root/trustees.yaml"], now=NOW)
        self.assertFalse(ok)
        self.assertIn("forbidden", reason)

    def test_outside_scope(self) -> None:
        ok, reason = authorize_c0(self.grant, ["src/core.py"], now=NOW)
        self.assertFalse(ok)

    def test_expired(self) -> None:
        ok, _ = authorize_c0(self.grant, ["docs/design/a.md"], now=datetime(2027, 3, 1, tzinfo=UTC))
        self.assertFalse(ok)

    def test_quorum_required(self) -> None:
        grant = dict(self.grant)
        grant["required_seats"] = ["qianwen", "workbuddy"]
        ok, reason = authorize_c0(grant, ["docs/design/a.md"], now=NOW)
        self.assertFalse(ok)
        self.assertIn("quorum", reason)
        ok, _ = authorize_c0(grant, ["docs/design/a.md"], now=NOW, quorum_ok=True)
        self.assertTrue(ok)

    def test_signature_required(self) -> None:
        grant = dict(self.grant)
        grant["signature"] = "detached"
        self.assertFalse(authorize_c0(grant, ["docs/design/a.md"], now=NOW)[0])
        ok, _ = authorize_c0(grant, ["docs/design/a.md"], now=NOW, signature_verified=True)
        self.assertTrue(ok)
        self.assertTrue(verify_grant(grant, ["docs/design/a.md"], lambda _: True, now=NOW)[0])
        self.assertFalse(verify_grant(grant, ["docs/design/a.md"], lambda _: False, now=NOW)[0])

    def test_load(self) -> None:
        self.assertEqual(load_grants(Path(__file__).resolve().parents[1] / "root" / "standing-grants.example.json")["grant_id"], "example-docs-adapters")


if __name__ == "__main__":
    unittest.main()
