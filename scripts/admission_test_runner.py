"""Run a hidden test package and report structured results.

Hidden tests exist so the PR author cannot choose what is checked. That promise
only holds if the result cannot be edited on the way out: stdout is
self-reported, so this runner reports through a JSON file and records whether
the unittest machinery changed while the tests ran.

Invoked by ``scripts/run_admission_tests.py`` in a ``-S -B -E -P`` subprocess. The
parent requires the expected ids, zero failures, and an untampered result.
"""

from __future__ import annotations

import argparse
import builtins
import json
import sys
import time
import unittest
from pathlib import Path

SCHEMA = "change-harness/hidden-test-results/v0.1"


class _RecordingResult(unittest.TestResult):
    def __init__(self) -> None:
        super().__init__()
        self.succeeded: list[str] = []
        self.skipped_ids: list[str] = []
        self.failure_ids: list[str] = []
        self.error_ids: list[str] = []

    def addSuccess(self, test: unittest.TestCase) -> None:
        super().addSuccess(test)
        self.succeeded.append(test.id())

    def addSkip(self, test: unittest.TestCase, reason: str) -> None:
        super().addSkip(test, reason)
        self.skipped_ids.append(test.id())

    def addFailure(self, test: unittest.TestCase, err) -> None:  # type: ignore[no-untyped-def]
        super().addFailure(test, err)
        self.failure_ids.append(test.id())

    def addError(self, test: unittest.TestCase, err) -> None:  # type: ignore[no-untyped-def]
        super().addError(test, err)
        self.error_ids.append(test.id())


def _capture() -> dict[str, object]:
    return {
        "TestCase.run": unittest.TestCase.run,
        "TestResult.startTest": unittest.TestResult.startTest,
        "TestResult.addSuccess": unittest.TestResult.addSuccess,
        "TestResult.addFailure": unittest.TestResult.addFailure,
        "TestResult.addError": unittest.TestResult.addError,
        "TestLoader.discover": unittest.TestLoader.discover,
        "builtins.__import__": builtins.__import__,
        "sys.exit": sys.exit,
    }


def _current() -> dict[str, object]:
    return {
        "TestCase.run": unittest.TestCase.run,
        "TestResult.startTest": unittest.TestResult.startTest,
        "TestResult.addSuccess": unittest.TestResult.addSuccess,
        "TestResult.addFailure": unittest.TestResult.addFailure,
        "TestResult.addError": unittest.TestResult.addError,
        "TestLoader.discover": unittest.TestLoader.discover,
        "builtins.__import__": builtins.__import__,
        "sys.exit": sys.exit,
    }


def _tampered(captured: dict[str, object]) -> list[str]:
    current = _current()
    return [name for name, original in captured.items() if current[name] is not original]


def run(worktree: Path, tests_dir: str) -> dict:
    captured = _capture()
    root = worktree.resolve()
    suite_dir = root / tests_dir
    if not suite_dir.is_dir():
        return {"error": f"hidden tests directory does not exist: {tests_dir}"}
    sys.path.insert(0, str(root / "src"))
    sys.path.insert(0, str(suite_dir))
    baseline_path = list(sys.path)
    baseline_modules = set(sys.modules)
    started = time.monotonic()
    loader = unittest.TestLoader()
    suite = loader.discover(str(suite_dir), top_level_dir=str(suite_dir))
    result = _RecordingResult()
    suite.run(result)
    duration_ms = int((time.monotonic() - started) * 1000)
    ids = sorted(result.succeeded + result.skipped_ids + result.failure_ids + result.error_ids)
    return {
        "schema": SCHEMA,
        "python": sys.executable,
        "isolated": bool(sys.flags.isolated),
        "ids": ids,
        "succeeded": sorted(result.succeeded),
        "skipped": sorted(result.skipped_ids),
        "failures": sorted(result.failure_ids),
        "errors": sorted(result.error_ids),
        "tampered": _tampered(captured),
        "path_additions": [entry for entry in sys.path if entry not in baseline_path],
        "foreign_modules": sorted(
            name
            for name in set(sys.modules) - baseline_modules
            if name in {"sitecustomize", "usercustomize"}
        ),
        "duration_ms": duration_ms,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hidden-test-runner")
    parser.add_argument("--worktree", type=Path, default=Path("."))
    parser.add_argument("--tests-dir", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        report = run(args.worktree, args.tests_dir)
    except Exception as exc:  # fail closed: a runner crash is a failed run
        report = {"schema": SCHEMA, "error": f"{exc.__class__.__name__}: {exc}"}
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    if "error" in report:
        return 2
    return 1 if (report.get("failures") or report.get("errors")) else 0


if __name__ == "__main__":
    raise SystemExit(main())
