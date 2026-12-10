from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from change_harness import adoption, cli

WORKFLOW = '''\
name: CI
on:
  pull_request:
jobs:
  quality:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - run: python -m ruff check src tests
      - run: python -m pytest
  render-preview:
    continue-on-error: true
    runs-on: ubuntu-latest
    steps:
      - run: echo render
  failure-ticket:
    if: failure()
    runs-on: ubuntu-latest
    steps:
      - run: echo ticket
  close-ticket:
    if: success()
    runs-on: ubuntu-latest
    steps:
      - run: echo close
'''


class AdoptionTests(unittest.TestCase):
    def test_parse_workflow_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ci.yml"
            path.write_text(WORKFLOW, encoding="utf-8")
            jobs = {job.job: job for job in adoption.parse_workflow(path)}
        self.assertIn("quality", jobs)
        self.assertFalse(jobs["quality"].continue_on_error)
        self.assertTrue(jobs["render-preview"].continue_on_error)

    def test_pptforge_like_plan_preserves_matrix_and_advises_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workflows = Path(tmp) / ".github" / "workflows"
            workflows.mkdir(parents=True)
            (workflows / "ci.yml").write_text(WORKFLOW, encoding="utf-8")
            jobs = adoption.scan_repository(tmp)
        plan = adoption.plan(
            adoption.AdoptionInput(
                repo="ralf003/PPTForge",
                branch="main",
                required_checks=(),
                check_runs=(
                    adoption.CheckRun("quality (3.11)", "success"),
                    adoption.CheckRun("quality (3.12)", "success"),
                    adoption.CheckRun("render-preview", "success"),
                    adoption.CheckRun("failure-ticket", "skipped"),
                    adoption.CheckRun("close-ticket", "success"),
                ),
                workflow_jobs=jobs,
            )
        )
        required = [item["name"] for item in plan["required"]]
        advisory = [item["name"] for item in plan["advisory"]]
        self.assertIn("change-harness/verdict", required)
        self.assertIn("quality (3.11)", required)
        self.assertIn("quality (3.12)", required)
        self.assertIn("render-preview", advisory)
        self.assertNotIn("failure-ticket", required)
        self.assertNotIn("close-ticket", required)
        self.assertEqual(plan["retire_from_required"], [])
        self.assertEqual(plan["conflicts"], [])
        self.assertIn("ci.yml", " ".join(plan["preserved_workflows"]))

    def test_orphan_and_continue_on_error_required_are_retired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workflows = Path(tmp) / ".github" / "workflows"
            workflows.mkdir(parents=True)
            (workflows / "ci.yml").write_text(WORKFLOW, encoding="utf-8")
            jobs = adoption.scan_repository(tmp)
        plan = adoption.plan(
            adoption.AdoptionInput(
                repo="acme/app",
                required_checks=("old-check", "render-preview"),
                check_runs=(adoption.CheckRun("render-preview", "success"),),
                workflow_jobs=jobs,
            )
        )
        retired = [item["name"] for item in plan["retire_from_required"]]
        self.assertIn("old-check", retired)
        self.assertIn("render-preview", retired)
        self.assertNotIn("render-preview", [item["name"] for item in plan["required"]])

    def test_unknown_active_check_is_a_conflict(self) -> None:
        plan = adoption.plan(
            adoption.AdoptionInput(
                repo="acme/app",
                check_runs=(adoption.CheckRun("mystery", "success"),),
            )
        )
        self.assertEqual([item["name"] for item in plan["conflicts"]], ["mystery"])
        self.assertNotIn("mystery", [item["name"] for item in plan["required"]])

    def test_cli_plan_prints_json_and_does_not_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workflows = root / ".github" / "workflows"
            workflows.mkdir(parents=True)
            (workflows / "ci.yml").write_text(WORKFLOW, encoding="utf-8")
            code = cli.main(
                [
                    "adopt",
                    "plan",
                    "--repo",
                    str(root),
                    "--check",
                    "quality (3.12):success",
                    "--check",
                    "render-preview:success",
                    "--json",
                ]
            )
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
