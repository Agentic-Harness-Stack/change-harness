"""Contract checks for the minimal C0 profile in verdict.yml."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
VERDICT = REPO / ".github/workflows/verdict.yml"


class C0MinimalWorkflowTests(unittest.TestCase):
    def test_minimal_profile_skips_root_approval_artifact_and_passes_policy(self) -> None:
        text = VERDICT.read_text(encoding="utf-8")
        self.assertIn('get("c0_profile", "multi-custodian")', text)
        self.assertIn("c0_profile=single-owner: human review is enforced on the protected branch", text)
        self.assertIn("steps.upload-run.outputs.run-id != ''", text)
        self.assertIn("--root-approval-policy policies/change-harness.policy.json", text)
        self.assertIn('--root-approval "$APPROVAL_DIR/root-approval.json"', text)


if __name__ == "__main__":
    unittest.main()
