from __future__ import annotations

import unittest
try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
ENFORCE = REPO / ".github" / "workflows" / "change-harness-enforce.yml"


class C0AwaitingApprovalFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ENFORCE.read_text(encoding="utf-8")

    def test_missing_approval_does_not_publish_failure_verdict(self) -> None:
        marker = "      - name: Publish failure verdict when report is missing\n"
        start = self.text.index(marker)
        block = self.text[start : self.text.index("        env:\n", start)]
        self.assertIn(
            "!(needs.classify.outputs.risk == 'C0' && steps.upload-run.outputs.run-id == '')",
            block,
        )

    def test_awaiting_signal_still_fails_the_verify_job_without_writing_report(self) -> None:
        marker = "      - name: Signal awaiting root approval on C0 PRs\n"
        start = self.text.index(marker)
        block = self.text[start : start + 1500]
        self.assertIn("--state awaiting", block)
        self.assertIn("exit 1", block)
        self.assertNotIn("report.json", block)


if __name__ == "__main__":
    unittest.main()
