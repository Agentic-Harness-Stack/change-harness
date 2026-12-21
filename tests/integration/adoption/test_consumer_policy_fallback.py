from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import unittest
from pathlib import Path

ROOT = repo_root()
WORKFLOWS = (
    ROOT / ".github" / "workflows" / "change-harness-enforce.yml",
    ROOT / ".github" / "workflows" / "change-harness-pr.yml",
)
UNIVERSAL = ROOT / "policies" / "universal.policy.json"


class ConsumerPolicyFallbackTests(unittest.TestCase):
    """#573: an empty risk_policy must not fall back to this repository's self policy."""

    def test_universal_policy_exists(self) -> None:
        self.assertTrue(UNIVERSAL.is_file())

    def test_workflows_fall_back_to_universal(self) -> None:
        for path in WORKFLOWS:
            text = path.read_text(encoding="utf-8")
            with self.subTest(workflow=path.name):
                self.assertIn(".change-harness-runtime/policies/universal.policy.json", text)
                self.assertNotIn(".change-harness-runtime/policies/change-harness.policy.json", text)
                self.assertIn("Empty uses the universal consumer policy", text)


if __name__ == "__main__":
    unittest.main()
