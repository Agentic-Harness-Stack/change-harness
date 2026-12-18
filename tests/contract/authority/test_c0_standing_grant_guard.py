from __future__ import annotations

import json
import unittest

import yaml

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

from change_harness.policy import roles

REPO = repo_root()


class C0StandingGrantGuardTests(unittest.TestCase):
    def test_no_shipped_policy_enables_c0_delegation(self) -> None:
        policies = sorted((REPO / "policies").glob("*.json"))
        self.assertTrue(policies)
        for path in policies:
            with self.subTest(policy=path.name):
                data = json.loads(path.read_text())
                self.assertNotIn("c0_delegation", data)
                if path.name == "change-harness.policy.json":
                    self.assertEqual(
                        data.get("c0_approval"),
                        {"root_threshold": 2, "seat_threshold": 2},
                    )
                else:
                    self.assertNotIn("c0_approval", data)

    def test_authority_c0_is_root_only_and_not_auto_merge(self) -> None:
        authority = yaml.safe_load((REPO / "root/authority.yaml").read_text())
        c0 = authority["risk"]["classes"]["C0"]
        self.assertTrue(c0["requires_root"])
        self.assertFalse(c0["auto_merge"])
        self.assertIn("C0", roles._RISK_PROFILES)
        self.assertNotIn("C0-Scoped", roles._RISK_PROFILES)
        self.assertEqual(roles._RISK_PROFILES["C0"].reviewers, 2)

    def test_legacy_c0_delegation_is_removed(self) -> None:
        verify = (REPO / "src/change_harness/verification/verify.py").read_text()
        self.assertNotIn("_c0_delegation_errors", verify)
        self.assertNotIn("C0 delegation has no standing grant", verify)
        self.assertIn("C0 delegation is forbidden", verify)


if __name__ == "__main__":
    unittest.main()
