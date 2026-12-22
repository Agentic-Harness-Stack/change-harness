"""Guardrail invariants for the CI workflow jobs."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()

FORK_AWARE_RUNS_ON = (
    "runs-on: ${{ fromJSON((github.event_name == 'pull_request' && "
    "github.event.pull_request.head.repo.fork) && '[\"ubuntu-latest\"]' || "
    "vars.CI_RUNNER_LABELS || '[\"ubuntu-latest\"]') }}"
)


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

    def test_ci_hosted_runners_only_for_fork_fallback(self) -> None:
        self.assertIn(FORK_AWARE_RUNS_ON, self.workflow)
        self.assertNotIn("windows-latest", self.workflow)
        self.assertNotIn("macos-latest", self.workflow)
        for job in self.jobs.values():
            if "runs-on:" in job:
                self.assertIn("github.event.pull_request.head.repo.fork", job)
                self.assertIn("vars.CI_RUNNER_LABELS", job)

    def test_required_and_visible_jobs_do_not_ignore_failures(self) -> None:
        for name in (
            "test",
            "test-311",
            "ledger-integrity",
            "ui_scope",
            "ui-browser",
        ):
            with self.subTest(job=name):
                self.assertIn(name, self.jobs)
                self.assertNotIn("continue-on-error", self.jobs[name])
                self.assertIn(FORK_AWARE_RUNS_ON, self.jobs[name])

    def test_ui_browser_runs_on_ui_scoped_pull_requests(self) -> None:
        scope = self.jobs["ui_scope"]
        self.assertIn("if: github.event_name == 'pull_request'", scope)
        self.assertIn("outputs:\n      ui: ${{ steps.diff.outputs.ui }}", scope)
        self.assertIn('echo "ui=$ui" >> "$GITHUB_OUTPUT"', scope)
        self.assertIn("needs: ui_scope", self.jobs["ui-browser"])
        self.assertIn("needs.ui_scope.outputs.ui == 'true'", self.jobs["ui-browser"])


if __name__ == "__main__":
    unittest.main()
