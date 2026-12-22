"""Tests for the Local UI background positive/negative canary runner."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from change_harness.local_ui import canary_runner as runner

REPO = "Agentic-Harness-Stack/doc-harness"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class CanaryRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        self.root.mkdir()
        self.state_patch = mock.patch.object(
            runner.protection_cli, "state_root", return_value=Path(self.temp.name) / "state"
        )
        self.state_patch.start()
        self.addCleanup(self.state_patch.stop)
        runner.RUNNING.clear()

    def test_read_canary_run_returns_none_when_missing(self) -> None:
        self.assertIsNone(runner.read_canary_run(self.root, REPO))

    def test_execute_canary_run_passes_and_writes_report(self) -> None:
        branches: list[str] = []
        files: list[tuple[str, str]] = []
        opened: list[tuple[str, str]] = []
        deleted: list[str] = []
        closed: list[int] = []
        refresh = mock.Mock()

        def open_pr(token, repo, title, head, base, body):
            opened.append((head, base))
            return {"number": 101 if len(opened) == 1 else 102}

        def get_pr(token, repo, number):
            if number == 101:
                return {
                    "number": 101,
                    "state": "closed",
                    "merged": True,
                    "head": {"sha": "a" * 40},
                }
            return {
                "number": 102,
                "state": "open",
                "merged": False,
                "head": {"sha": "b" * 40},
            }

        def check_runs(token, repo, sha):
            if sha == "a" * 40:
                return [
                    {
                        "name": "change-harness/verdict",
                        "conclusion": "success",
                        "app": {"id": 5871655},
                        "details_url": "https://github.com/x/y/actions/runs/777/job/1",
                    }
                ]
            return [{"name": "change-harness-pr / preflight", "conclusion": "success"}]

        def api(token, method, path, payload=None):
            if "/actions/runs?event=workflow_run" in path:
                return {
                    "workflow_runs": [
                        {
                            "id": 9001,
                            "name": "change-harness-enforce",
                            "status": "completed",
                            "conclusion": "failure",
                            "created_at": _now(),
                        }
                    ]
                }
            raise AssertionError(f"unexpected api call {method} {path}")

        record = {
            "status": "running",
            "run_id": "testrun",
            "repo": REPO,
            "started_at": _now(),
            "step": "starting",
        }
        run_path = runner.canary_run_path(self.root, REPO)
        with (
            mock.patch.object(runner, "_default_branch", return_value="main"),
            mock.patch.object(runner, "_actor", return_value="Tester <tester@example.invalid>"),
            mock.patch.object(runner, "_branch_sha", side_effect=["1" * 40, "2" * 40]),
            mock.patch.object(
                runner,
                "_create_branch",
                side_effect=lambda token, repo, branch, sha: branches.append(branch),
            ),
            mock.patch.object(
                runner,
                "_put_file",
                side_effect=lambda token, repo, branch, path, content, message: files.append((branch, path)),
            ),
            mock.patch.object(runner, "_open_pr", side_effect=open_pr),
            mock.patch.object(runner, "_get_pr", side_effect=get_pr),
            mock.patch.object(runner, "_check_runs", side_effect=check_runs),
            mock.patch.object(runner, "_api", side_effect=api),
            mock.patch.object(
                runner,
                "_delete_branch",
                side_effect=lambda token, repo, branch: deleted.append(branch),
            ),
            mock.patch.object(
                runner,
                "_close_pr",
                side_effect=lambda token, repo, number: closed.append(number),
            ),
            mock.patch.object(runner.protection_cli, "refresh", refresh),
        ):
            runner._execute_canary_run(self.root, REPO, run_path, record, "token")

        self.assertEqual(record["status"], "passed")
        report = json.loads(runner.canary_report_path(self.root, REPO).read_text(encoding="utf-8"))
        self.assertEqual(report["positive"]["status"], "pass")
        self.assertEqual(report["positive"]["pr"], 101)
        self.assertEqual(report["positive"]["run_id"], 777)
        self.assertEqual(report["negative"]["status"], "pass")
        self.assertEqual(report["negative"]["pr"], 102)
        self.assertEqual(report["negative"]["run_id"], 9001)
        self.assertEqual(len(branches), 2)
        self.assertTrue(branches[0].startswith("change-harness-canary-positive-"))
        self.assertTrue(branches[1].startswith("change-harness-canary-negative-"))
        self.assertEqual(opened[0][1], "main")
        self.assertEqual(opened[1][1], "main")
        self.assertTrue(any(path.startswith("docs/") for _, path in files))
        self.assertTrue(any(path.startswith("root/") for _, path in files))
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0], 102)
        self.assertEqual(len(deleted), 2)
        refresh.assert_called_once_with(self.root, REPO)

    def test_execute_canary_run_records_failure_when_positive_does_not_merge(self) -> None:
        record = {
            "status": "running",
            "run_id": "failing",
            "repo": REPO,
            "started_at": _now(),
            "step": "starting",
        }
        run_path = runner.canary_run_path(self.root, REPO)
        with (
            mock.patch.object(runner, "_default_branch", return_value="main"),
            mock.patch.object(runner, "_actor", return_value="Tester <tester@example.invalid>"),
            mock.patch.object(runner, "_branch_sha", return_value="1" * 40),
            mock.patch.object(runner, "_create_branch"),
            mock.patch.object(runner, "_put_file"),
            mock.patch.object(runner, "_open_pr", return_value={"number": 301}),
            mock.patch.object(
                runner,
                "_get_pr",
                return_value={"number": 301, "state": "closed", "merged": False, "head": {"sha": "a" * 40}},
            ),
        ):
            runner._execute_canary_run(self.root, REPO, run_path, record, "token")
        self.assertEqual(record["status"], "failed")
        self.assertIn("301", record["error"])
        self.assertFalse(runner.canary_report_path(self.root, REPO).exists())

    def test_start_canary_run_requires_local_github_token(self) -> None:
        with mock.patch.object(runner, "_github_token", side_effect=runner.CanaryRunError("no token")):
            with self.assertRaises(runner.CanaryRunError):
                runner.start_canary_run(self.root, REPO)


if __name__ == "__main__":
    unittest.main()
