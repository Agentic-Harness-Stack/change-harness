"""Contract checks for the minimal C0 profile in verdict.yml."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
VERDICT = REPO / ".github/workflows/verdict.yml"


class C0MinimalWorkflowTests(unittest.TestCase):
    def test_single_owner_uses_root_approval_artifact_not_github_review(self) -> None:
        text = VERDICT.read_text(encoding="utf-8")
        self.assertIn('get("c0_profile", "multi-custodian")', text)
        self.assertIn("resolving root-approval artifact upload run", text)
        self.assertIn("steps.upload-run.outputs.run-id != ''", text)
        self.assertIn('--root-approval "$APPROVAL_DIR/root-approval.json"', text)
        self.assertNotIn("single_owner_approval.py", text)
        self.assertNotIn("--single-owner-approval-required", text)


if __name__ == "__main__":
    unittest.main()
