from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "ctrf_report.py"
JUNIT = """<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="suite" tests="3" failures="1" errors="0" skipped="1" time="0.25">
  <testcase classname="tests.demo" name="passes" time="0.10" />
  <testcase classname="tests.demo" name="fails" time="0.08">
    <failure message="boom">trace line</failure>
  </testcase>
  <testcase classname="tests.demo" name="skips" time="0.07">
    <skipped message="not today" />
  </testcase>
</testsuite>
"""


def load_module():
    spec = importlib.util.spec_from_file_location("ctrf_report_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
        sys.modules.pop(spec.name, None)
    return module


def minimal() -> dict:
    return {
        "reportFormat": "CTRF",
        "specVersion": "0.3.0",
        "results": {
            "tool": {"name": "runner"},
            "summary": {
                "tests": 1,
                "passed": 1,
                "failed": 0,
                "skipped": 0,
                "pending": 0,
                "other": 0,
                "start": 0,
                "stop": 100,
            },
            "tests": [{"name": "a", "status": "passed", "duration": 100}],
        },
    }


class ValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_minimal_is_valid(self) -> None:
        self.assertEqual(self.module.validate(minimal()), [])

    def test_bad_format_and_summary(self) -> None:
        document = minimal()
        document["reportFormat"] = "JUnit"
        document["results"]["summary"]["passed"] = 0
        errors = self.module.validate(document)
        self.assertTrue(any("reportFormat" in error for error in errors))
        self.assertTrue(any("summary.passed" in error for error in errors))

    def test_bad_status(self) -> None:
        document = minimal()
        document["results"]["tests"][0]["status"] = "green"
        self.assertTrue(self.module.validate(document))


class JunitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "junit.xml"
            path.write_text(JUNIT, encoding="utf-8")
            report = self.module.from_junit(path, timestamp="2026-12-08T00:00:00Z")
        self.assertEqual(report["reportFormat"], "CTRF")
        self.assertEqual(report["specVersion"], "0.3.0")
        summary = report["results"]["summary"]
        self.assertEqual((summary["tests"], summary["passed"], summary["failed"], summary["skipped"]), (3, 1, 1, 1))
        names = [test["name"] for test in report["results"]["tests"]]
        self.assertEqual(names, ["tests.demo.passes", "tests.demo.fails", "tests.demo.skips"])
        self.assertEqual(report["results"]["tests"][1]["message"], "boom")

    def test_cli_conversion_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            junit = Path(tmp) / "junit.xml"
            junit.write_text(JUNIT, encoding="utf-8")
            out = Path(tmp) / "report.json"
            code = self.module.main(
                [
                    "from-junit",
                    "--junit",
                    str(junit),
                    "--out",
                    str(out),
                    "--timestamp",
                    "2026-12-08T00:00:00Z",
                ]
            )
            self.assertEqual(code, 0)
            self.assertEqual(self.module.validate(json.loads(out.read_text(encoding="utf-8"))), [])
            with contextlib.redirect_stdout(io.StringIO()):
                code = self.module.main(["validate", "--report", str(out)])
            self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
