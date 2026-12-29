"""Regression tests for #1304: failed reviewer-evidence publishes a verdict."""

from __future__ import annotations

import unittest

from tests.paths import repo_root

REPO = repo_root()
ENFORCE = REPO / ".github" / "workflows" / "change-harness-enforce.yml"


class ReviewerFailureVerdictTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ENFORCE.read_text(encoding="utf-8")
        self.consumer_init = (REPO / "scripts" / "consumer_init.py").read_text(
            encoding="utf-8"
        )

    def test_caller_allows_reviewer_evidence_failure_event(self) -> None:
        self.assertIn(
            "github.event.workflow_run.conclusion == 'success' || "
            "(github.event.workflow_run.name == 'reviewer-evidence' && "
            "github.event.workflow_run.conclusion == 'failure')",
            self.consumer_init,
        )

    def test_draft_and_classify_run_for_reviewer_failure(self) -> None:
        draft = self.text.index("  draft:\n")
        classify = self.text.index("  classify:\n")
        for start, end in ((draft, self.text.index("  inspect:\n", draft)), (classify, self.text.index("  test:\n", classify))):
            block = self.text[start:end]
            self.assertIn("github.event.workflow_run.name == 'reviewer-evidence'", block)
            self.assertIn("github.event.workflow_run.conclusion == 'failure'", block)

    def test_reviewer_failure_job_is_fail_closed_and_excludes_c0(self) -> None:
        start = self.text.index("  reviewer-failure:\n")
        end = self.text.index("  root-approval-upload:\n", start)
        block = self.text[start:end]
        self.assertIn("needs: [draft, classify]", block)
        self.assertIn("github.event.workflow_run.conclusion == 'failure'", block)
        self.assertIn("needs.classify.outputs.risk == 'R3'", block)
        self.assertNotIn("needs.classify.outputs.risk == 'C0'", block.split("steps:", 1)[0])
        self.assertIn("trusted_evidence as te", block)
        self.assertIn("te.failure_report(", block)
        self.assertIn("check_run.mjs", block)
        self.assertIn("Notify author when blocked", block)
        self.assertIn("exit 1", block)

    def test_reviewer_failure_publishes_with_app_key_and_marker(self) -> None:
        start = self.text.index("  reviewer-failure:\n")
        end = self.text.index("  root-approval-upload:\n", start)
        block = self.text[start:end]
        self.assertIn("GH_APP_KEY: ${{ runner.temp }}/app.pem", block)
        export = block.index('echo "PR_NUMBER=$PR_NUMBER" >> "$GITHUB_ENV"')
        node = block.index("node .change-harness-runtime/gate/github/check_run.mjs")
        marker = block.index('> "$RUNNER_TEMP/verdict-published"')
        self.assertLess(export, node)
        self.assertLess(node, marker)
        self.assertIn('if [ ! -s "$RUNNER_TEMP/verdict-published" ]; then', block)
        self.assertIn("failure verdict was NOT published", block)

    def test_merge_is_skipped_for_reviewer_evidence_failure(self) -> None:
        start = self.text.index("  merge:\n")
        end = self.text.index("  reviewer-failure:\n", start)
        block = self.text[start:end]
        self.assertIn(
            "!(github.event.workflow_run.name == 'reviewer-evidence' && "
            "github.event.workflow_run.conclusion != 'success')",
            block.split("runs-on:", 1)[0],
        )


if __name__ == "__main__":
    unittest.main()
