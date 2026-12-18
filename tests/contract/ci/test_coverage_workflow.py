"""Contract for the main-branch coverage gate job."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()


class CoverageWorkflowContractTests(unittest.TestCase):
    def test_coverage_job_is_main_only_and_uses_ecs(self) -> None:
        workflow = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.assertIn("  coverage:\n", workflow)
        self.assertIn("if: github.event_name != 'pull_request'", workflow)
        self.assertIn("python3 -m tests.coverage_ratchet", workflow)
        self.assertIn("runs-on: ${{ fromJSON(vars.CI_RUNNER_LABELS) }}", workflow)
        self.assertNotIn("runs-on: ubuntu-latest", workflow)


if __name__ == "__main__":
    unittest.main()
