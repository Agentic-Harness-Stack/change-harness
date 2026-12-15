"""The verdict context is App-owned and never a PR-controlled shadow success."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import unittest

REPO = repo_root()
WORKFLOWS = REPO / ".github" / "workflows"


class VerdictWorkflowBoundaryTests(unittest.TestCase):
    def test_pr_controlled_shadow_workflow_never_publishes_the_verdict_context(
        self,
    ) -> None:
        text = (WORKFLOWS / "change-harness-verdict.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn('name:"change-harness/verdict"', text)
        self.assertIn('name:"change-harness/shadow"', text)
        self.assertIn('conclusion:"neutral"', text)
        self.assertIn("Not a merge decision", text)

    def test_trusted_merger_binds_app_installation_and_signed_artifacts(
        self,
    ) -> None:
        for name in ("verdict.yml", "change-harness-enforce.yml"):
            with self.subTest(workflow=name):
                text = (WORKFLOWS / name).read_text(encoding="utf-8")
                self.assertIn(
                    "CHANGE_HARNESS_ADJUDICATOR_INSTALLATION_ID", text
                )
                self.assertIn("CHANGE_HARNESS_COSIGN", text)
                self.assertIn("merge_pr.mjs", text)
                self.assertIn("--expected-installation-id", text)


if __name__ == "__main__":
    unittest.main()
