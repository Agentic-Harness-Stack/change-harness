"""Guardrail invariants for the CI workflow jobs."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()


def _job_blocks(workflow: str) -> dict[str, str]:
    lines = workflow.splitlines()
    starts: list[tuple[str, int]] = []
    for index, line in enumerate(lines):
        match = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if match:
            starts.append((match.group(1), index))
    blocks: dict[str, str] = {}
    for pos, (name, start) in enumerate(starts):
        end = starts[pos + 1][1] if pos + 1 < len(starts) else len(lines)
        blocks[name] = "\n".join(lines[start:end])
    return blocks


class CiGateInvariantTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        self.jobs = _job_blocks(self.workflow)

    def test_ci_has_no_hosted_runners(self) -> None:
        self.assertNotIn("ubuntu-latest", self.workflow)
        self.assertNotIn("windows-latest", self.workflow)
        self.assertNotIn("macos-latest", self.workflow)

    def test_required_and_visible_jobs_do_not_ignore_failures(self) -> None:
        for name in (
            "test",
            "test-311",
            "ledger-integrity",
            "coverage",
            "ui-browser",
        ):
            with self.subTest(job=name):
                self.assertIn(name, self.jobs)
                self.assertNotIn("continue-on-error", self.jobs[name])
                self.assertIn("runs-on: ${{ fromJSON(vars.CI_RUNNER_LABELS) }}", self.jobs[name])

    def test_coverage_job_is_main_only_and_has_no_artifact_upload(self) -> None:
        coverage = self.jobs["coverage"]
        self.assertIn("if: github.event_name != 'pull_request'", coverage)
        self.assertIn("python3 -m tests.coverage_ratchet", coverage)
        self.assertNotIn("upload-artifact", coverage)


if __name__ == "__main__":
    unittest.main()
