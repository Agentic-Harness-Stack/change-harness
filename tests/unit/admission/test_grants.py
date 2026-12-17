from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import unittest
from datetime import UTC, datetime

from change_harness.root.grants import (
    authorize_c0,
    hard_protected_reason,
    load_grants,
    verify_grant,
)

NOW = datetime(2026, 11, 23, tzinfo=UTC)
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

    def test_c0_standing_grant_is_rejected_even_when_valid(self) -> None:
        ok, reason = authorize_c0(
            self.grant,
            ["docs/design/a.md"],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=SEATS,
        )
        self.assertFalse(ok)
        self.assertIn("C0 standing grants are rejected", reason)

    def test_verify_grant_is_rejected_for_c0(self) -> None:
        ok, _ = verify_grant(
            self.grant,
            ["docs/design/a.md"],
            lambda _: True,
            now=NOW,
            quorum_ok=True,
            seats=SEATS,
        )
        self.assertFalse(ok)

    def test_hard_protected_reason_still_blocks_c0_paths(self) -> None:
        for path in (
            "root/trustees.yaml",
            "spec/public/profile.md",
            ".github/workflows/ci.yml",
            "templates/hosts/../../root/x",
        ):
            with self.subTest(path=path):
                self.assertIsNotNone(hard_protected_reason(path))
        self.assertIsNone(hard_protected_reason("templates/hosts/renderer.py"))

    def test_load(self) -> None:
        example = load_grants(repo_root() / "root" / "standing-grants.example.json")
        self.assertEqual(example["grant_id"], "example-docs-adapters")


if __name__ == "__main__":
    unittest.main()
