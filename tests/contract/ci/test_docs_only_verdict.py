"""Contract checks for docs-only PR verdict coverage."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
EVIDENCE = REPO / ".github/workflows/evidence.yml"
VERDICT = REPO / ".github/workflows/verdict.yml"


class DocsOnlyVerdictTests(unittest.TestCase):
    def test_evidence_runs_for_all_pull_requests(self) -> None:
        text = EVIDENCE.read_text(encoding="utf-8")
        self.assertIn("pull_request:", text)
        self.assertNotIn("paths-ignore:", text)
        self.assertNotIn("paths:", text.split("jobs:", 1)[0])

    def test_verdict_allows_r0_without_a_verification_report(self) -> None:
        text = VERDICT.read_text(encoding="utf-8")
        start = text.index("- name: Recompute trusted evidence")
        end = text.index("- name: Sign, consume, verify")
        step = text[start:end]
        self.assertIn("R0)", step)
        self.assertIn("R1|R2|R3)", step)
        self.assertIn("risk '$RISK' has no evidence path in verdict.yml", step)


if __name__ == "__main__":
    unittest.main()
