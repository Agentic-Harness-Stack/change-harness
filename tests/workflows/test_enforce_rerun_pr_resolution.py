"""#1342: workflow_run reruns with an empty pull_requests payload still resolve PR."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
ENFORCE = REPO / ".github" / "workflows" / "change-harness-enforce.yml"


class EnforceRerunPrResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ENFORCE.read_text(encoding="utf-8")

    def test_no_step_reads_workflow_run_pull_requests_payload(self) -> None:
        self.assertNotIn("github.event.workflow_run.pull_requests", self.text)

    def test_draft_job_resolves_pr_with_api_fallbacks_and_outputs_shas(self) -> None:
        start = self.text.index("  draft:\n")
        end = self.text.index("  inspect:\n", start)
        block = self.text[start:end]
        for output in ("pr_number", "base_sha", "head_sha", "is_draft"):
            self.assertIn(f"{output}: ${{{{ steps.resolve.outputs.{output} }}}}", block)
        self.assertIn("/actions/runs/$RUN_ID", block)
        self.assertIn("/commits/$EVENT_HEAD_SHA/pulls", block)
        self.assertIn("/pulls?state=open&head=$GITHUB_REPOSITORY:", block)
        self.assertIn("no associated PR", block)
        self.assertIn("exit 1", block)

    def test_downstream_jobs_use_draft_outputs(self) -> None:
        self.assertGreaterEqual(self.text.count("${{ needs.draft.outputs.base_sha }}"), 6)
        self.assertGreaterEqual(self.text.count("${{ needs.draft.outputs.head_sha }}"), 7)
        self.assertGreaterEqual(self.text.count("${{ needs.draft.outputs.pr_number }}"), 5)

    def test_verify_reads_pr_number_from_draft_output(self) -> None:
        start = self.text.index("      - name: Resolve PR authorization\n")
        end = self.text.index("      - uses: actions/download-artifact", start)
        block = self.text[start:end]
        self.assertIn("PR_NUMBER: ${{ needs.draft.outputs.pr_number }}", block)
        self.assertNotIn("GITHUB_EVENT_PATH", block)

    def test_merge_skips_when_draft_or_verify_skipped(self) -> None:
        start = self.text.index("  merge:\n")
        end = self.text.index("    runs-on:", start)
        condition = self.text[start:end]
        self.assertIn("needs.draft.result == 'success'", condition)
        self.assertIn("needs.verify.result != 'skipped'", condition)


if __name__ == "__main__":
    unittest.main()
