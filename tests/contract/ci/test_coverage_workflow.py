"""Contract for the standalone main-branch coverage workflow."""

from __future__ import annotations

import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()


class CoverageWorkflowContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = (REPO / ".github/workflows/coverage.yml").read_text(encoding="utf-8")
        self.ci = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")

    def test_coverage_is_independent_main_code_gate(self) -> None:
        self.assertIn("branches: [main]", self.workflow)
        self.assertIn('"src/**"', self.workflow)
        self.assertIn("cancel-in-progress: false", self.workflow)
        self.assertIn("python3 -m tests.coverage_ratchet", self.workflow)
        self.assertIn("github.event.pull_request.head.repo.fork", self.workflow)
        self.assertIn("vars.CI_RUNNER_LABELS", self.workflow)
        self.assertIn("uses: ./.github/actions/select-ecs-python", self.workflow)
        self.assertNotIn("runs-on: ubuntu-latest", self.workflow)
        self.assertNotIn("windows-latest", self.workflow)
        self.assertNotIn("macos-latest", self.workflow)
        self.assertNotIn("upload-artifact", self.workflow)

    def test_coverage_job_is_removed_from_ci_workflow(self) -> None:
        self.assertNotIn("\n  coverage:\n", self.ci)


if __name__ == "__main__":
    unittest.main()
