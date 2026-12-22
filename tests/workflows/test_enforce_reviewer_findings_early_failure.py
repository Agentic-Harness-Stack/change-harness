"""Contracts for reviewer findings visibility and early verify failures."""

from __future__ import annotations

import unittest

from tests.paths import repo_root

REPO = repo_root()


class EnforceReviewerFindingsEarlyFailureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = (REPO / ".github/workflows/change-harness-enforce.yml").read_text(
            encoding="utf-8"
        )

    def test_downloads_per_seat_artifacts_and_collects_findings(self) -> None:
        self.assertIn(".change-harness-runtime/scripts/ops/collect_reviewer_attestations.py", self.workflow)
        self.assertIn("--allow-missing", self.workflow)
        self.assertNotIn("--name reviewer-attestations", self.workflow)
        self.assertIn("reviewer-findings.json", self.workflow)
        self.assertIn("reviewer attestations collected", self.workflow)

    def test_notify_comment_is_head_specific_and_surfaces_rejections(self) -> None:
        self.assertIn('MARKER="<!-- change-harness:needs-author:${PR_HEAD_SHA} -->"', self.workflow)
        self.assertIn('ADMISSION_INPUTS: ${{ steps.quorum-inputs.outputs.admission_inputs }}', self.workflow)
        self.assertIn("Reviewer findings:", self.workflow)
        self.assertIn("Quorum rejections:", self.workflow)

    def test_early_failure_publishes_bound_failure_verdict(self) -> None:
        self.assertIn("name: Publish failure verdict when report is missing", self.workflow)
        self.assertIn("if: always() && !cancelled()", self.workflow)
        self.assertIn("te.failure_report(", self.workflow)
        self.assertIn("check_run.mjs --report", self.workflow)
        self.assertIn("Change Harness verification failed before a verdict report", self.workflow)


if __name__ == "__main__":
    unittest.main()
