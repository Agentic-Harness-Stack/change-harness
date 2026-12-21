"""Reviewer evidence reruns must re-trigger verdict enforcement."""

from __future__ import annotations

import unittest

from tests.paths import repo_root

REPO = repo_root()


class ReviewerEvidenceRetriggerTests(unittest.TestCase):
    def test_consumer_caller_triggers_on_reviewer_evidence(self) -> None:
        source = (REPO / "scripts/consumer_init.py").read_text(encoding="utf-8")
        self.assertIn(
            'workflows: ["change-harness-pr", "reviewer-evidence"]',
            source,
        )

    def test_enforce_resolves_preflight_run_for_reviewer_retrigger(self) -> None:
        workflow = (REPO / ".github/workflows/change-harness-enforce.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("name: Resolve preflight workflow run", workflow)
        self.assertIn("EVENT_WORKFLOW: ${{ github.event.workflow_run.name }}", workflow)
        self.assertIn("change-harness-pr.yml/runs?head_sha=$HEAD_SHA", workflow)
        self.assertIn("RUN_ID: ${{ steps.preflight.outputs.run_id }}", workflow)


if __name__ == "__main__":
    unittest.main()
