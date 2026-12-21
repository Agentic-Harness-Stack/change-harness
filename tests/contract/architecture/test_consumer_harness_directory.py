"""Consumer `.change-harness/` contract vs ephemeral CI runtime checkout."""

from __future__ import annotations

import unittest
from pathlib import Path

from change_harness.review import reviewer_onboarding
from tests.paths import repo_root

REPO = repo_root()


class ConsumerHarnessDirectoryTests(unittest.TestCase):
    def test_runtime_checkout_is_separate_from_consumer_directory(self) -> None:
        for name in (
            "change-harness-enforce.yml",
            "change-harness-pr.yml",
            "change-harness-verdict.yml",
            "change-harness-verify.yml",
        ):
            text = (REPO / ".github/workflows" / name).read_text(encoding="utf-8")
            with self.subTest(workflow=name):
                self.assertIn("path: .change-harness-runtime", text)
                self.assertNotIn("path: .change-harness\n", text)
                self.assertNotIn(".change-harness/scripts", text)
                self.assertNotIn(".change-harness/src", text)
                self.assertNotIn(".change-harness/gate", text)
                self.assertNotIn(".change-harness/policies", text)

    def test_consumer_generated_plan_path_is_stable(self) -> None:
        self.assertEqual(
            reviewer_onboarding.PLAN_RELATIVE,
            Path(".change-harness/reviewer-plan.json"),
        )
        self.assertEqual(
            reviewer_onboarding.STATE_RELATIVE,
            Path(".change-harness/state/reviewer-tests.json"),
        )
        ignore = (REPO / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".change-harness/state/", ignore)
        self.assertIn(".change-harness-runtime/", ignore)

    def test_bundle_excludes_ephemeral_runtime_checkout(self) -> None:
        source = (REPO / "scripts/ops/build_action_bundle.py").read_text(encoding="utf-8")
        self.assertIn('".change-harness-runtime"', source)
        self.assertIn('".change-harness"', source)


if __name__ == "__main__":
    unittest.main()
