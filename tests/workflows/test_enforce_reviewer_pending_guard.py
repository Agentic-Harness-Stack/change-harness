from __future__ import annotations

import unittest

from tests.paths import repo_root

REPO = repo_root()
ENFORCE = REPO / ".github" / "workflows" / "change-harness-enforce.yml"


class EnforceReviewerPendingGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ENFORCE.read_text(encoding="utf-8")

    def test_gate_checks_reviewer_evidence_runs_for_same_head(self) -> None:
        self.assertIn("name: Check whether reviewer-evidence is still running", self.text)
        self.assertIn("actions/workflows/reviewer-evidence.yml/runs?head_sha=$HEAD_SHA", self.text)
        self.assertIn("status == \"in_progress\" or .status == \"queued\"", self.text)
        self.assertIn("echo \"pending=$pending\" >> \"$GITHUB_OUTPUT\"", self.text)

    def test_pending_skips_quorum_and_failure_verdict(self) -> None:
        marker = "      - name: Resolve admission quorum inputs\n"
        start = self.text.index(marker)
        self.assertIn(
            "if: steps.reviewer-state.outputs.pending != 'true'",
            self.text[start : start + 300],
        )
        fallback = "      - name: Publish failure verdict when report is missing\n"
        start = self.text.index(fallback)
        block = self.text[start : self.text.index("        env:\n", start)]
        self.assertIn(
            "!(github.event.workflow_run.name == 'change-harness-pr' && steps.reviewer-state.outputs.pending == 'true')",
            block,
        )


if __name__ == "__main__":
    unittest.main()
