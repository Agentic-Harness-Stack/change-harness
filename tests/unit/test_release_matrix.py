"""Unit tests for the release-matrix output parsers and options."""

from __future__ import annotations

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import run_release_matrix as matrix
from tests.run_release_matrix import _parse_node, _parse_unittest


class ReleaseMatrixParserTests(unittest.TestCase):
    def test_unittest_skip_count(self) -> None:
        self.assertEqual(_parse_unittest("Ran 12 tests in 0.1s\n\nOK (skipped=2)\n"), (12, 2))

    def test_unittest_no_skips(self) -> None:
        self.assertEqual(_parse_unittest("Ran 3 tests in 0.1s\n\nOK\n"), (3, 0))

    def test_unittest_failure_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            _parse_unittest("Ran 3 tests in 0.1s\n\nFAILED (failures=1)\n")

    def test_unittest_missing_summary_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            _parse_unittest("discovery found nothing\n")

    def test_node_summary(self) -> None:
        self.assertEqual(_parse_node("ℹ pass 53\nℹ fail 0\n"), (53, 0))

    def test_node_ascii_summary(self) -> None:
        self.assertEqual(_parse_node("i pass 7\ni fail 2\n"), (7, 2))

    def test_node_missing_summary_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            _parse_node("all tests passed\n")


class ReleaseMatrixOptionTests(unittest.TestCase):
    def test_default_options(self) -> None:
        args = matrix._build_parser().parse_args([])

        self.assertFalse(args.root_only)
        self.assertIsNone(args.suites)
        self.assertEqual(args.skip_profile, "local")
        self.assertIsNone(args.expected_skips)
        self.assertIsNone(args.evidence)
        self.assertIsNone(args.log_dir)

    def test_root_only_and_suites_conflict(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as caught:
                matrix._build_parser().parse_args(["--root-only", "--suites", "root"])

        self.assertEqual(caught.exception.code, 2)

    def test_suites_accept_space_or_comma_separated(self) -> None:
        parser = matrix._build_parser()

        spaced = parser.parse_args(["--suites", "root", "service"])
        comma = parser.parse_args(["--suites", "node,root"])

        self.assertEqual(matrix._parse_suites(spaced.suites), ("root", "service"))
        self.assertEqual(matrix._parse_suites(comma.suites), ("root", "node"))

    def test_suites_are_canonical_and_deduplicated(self) -> None:
        self.assertEqual(
            matrix._parse_suites(["hidden", "root", "hidden"]),
            ("root", "hidden"),
        )

    def test_unknown_suite_is_rejected(self) -> None:
        with self.assertRaises(ValueError) as caught:
            matrix._parse_suites(["root,unknown"])

        self.assertIn("unknown suite(s): unknown", str(caught.exception))

    def test_empty_suite_selection_is_rejected(self) -> None:
        for values in ([], [""], ["root,"]):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    matrix._parse_suites(values)

    def test_expected_skip_override_parsing(self) -> None:
        self.assertEqual(
            matrix._parse_expected_skips("root=4, service=0"),
            {"root": 4, "service": 0},
        )
        self.assertEqual(matrix._parse_expected_skips("service=2"), {"service": 2})
        repeated = matrix._build_parser().parse_args(
            [
                "--expected-skips",
                "root=1",
                "--expected-skips",
                "service=2",
            ]
        )
        self.assertEqual(repeated.expected_skips, [{"root": 1}, {"service": 2}])

    def test_expected_skip_override_rejects_bad_entries(self) -> None:
        for value in ("", "root", "node=1", "root=x", "root=-1", "root=1,"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    matrix._parse_expected_skips(value)

    def test_skip_profiles_and_overrides(self) -> None:
        self.assertEqual(
            matrix._resolve_expected_skips("local", None),
            {"root": 4, "service": 1},
        )
        self.assertEqual(
            matrix._resolve_expected_skips("ci", None),
            {"root": 4, "service": 0},
        )
        self.assertEqual(
            matrix._resolve_expected_skips("ci", {"service": 1}),
            {"root": 4, "service": 1},
        )
        self.assertEqual(
            matrix._resolve_expected_skips("acceptance", None),
            {"root": 14, "service": 2},
        )
        with self.assertRaises(ValueError):
            matrix._resolve_expected_skips("unknown", None)

    def test_ansi_is_stripped(self) -> None:
        self.assertEqual(matrix._strip_ansi("\x1b[31mFAIL\x1b[0m\n"), "FAIL\n")
        self.assertEqual(
            matrix._strip_ansi("\x1b]8;;https://example.test\x07text\x1b]8;;\x07"),
            "text",
        )


class ReleaseMatrixMainTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def _main(
        self,
        argv: list[str],
        *,
        output: str = "Ran 5 tests in 0.1s\n\nOK (skipped=4)\n",
        returncode: int = 0,
    ) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        completed = subprocess.CompletedProcess(
            args=[], returncode=returncode, stdout=output, stderr=""
        )
        with (
            mock.patch.object(matrix, "_git_sha", return_value="a" * 40),
            mock.patch.object(matrix.subprocess, "run", return_value=completed),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = matrix.main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_root_only_writes_json_evidence(self) -> None:
        evidence = self.tmp / "nested" / "evidence.json"

        code, stdout, stderr = self._main(
            ["--root-only", "--evidence", str(evidence)]
        )

        self.assertEqual((code, stderr), (0, ""))
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "passed")
        self.assertEqual(data["suites"], ["root"])
        self.assertEqual(data["root"]["tests"], 5)
        self.assertEqual(data["root"]["skipped"], 4)
        self.assertEqual(json.loads(stdout), data)

    def test_suite_selection_runs_only_selected_suite(self) -> None:
        evidence = self.tmp / "evidence.json"

        code, _, stderr = self._main(
            ["--suites", "node", "--evidence", str(evidence)],
            output="ℹ pass 53\nℹ fail 0\n",
        )

        self.assertEqual((code, stderr), (0, ""))
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(data["suites"], ["node"])
        self.assertEqual(data["node"]["passed"], 53)
        self.assertNotIn("root", data)

    def test_ci_profile_expects_no_service_skip(self) -> None:
        evidence = self.tmp / "evidence.json"

        code, _, stderr = self._main(
            [
                "--suites",
                "service",
                "--skip-profile",
                "ci",
                "--evidence",
                str(evidence),
            ],
            output="Ran 9 tests in 0.1s\n\nOK\n",
        )

        self.assertEqual((code, stderr), (0, ""))
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(data["expected_skips"], {"root": 4, "service": 0})
        self.assertEqual(data["service"]["expected_skips"], 0)

    def test_explicit_override_wins_over_profile(self) -> None:
        evidence = self.tmp / "evidence.json"

        code, _, stderr = self._main(
            [
                "--root-only",
                "--expected-skips",
                "root=0",
                "--evidence",
                str(evidence),
            ],
            output="Ran 5 tests in 0.1s\n\nOK\n",
        )

        self.assertEqual((code, stderr), (0, ""))
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(data["expected_skips"]["root"], 0)

    def test_skip_mismatch_fails_with_concise_error_and_evidence(self) -> None:
        evidence = self.tmp / "evidence.json"

        code, stdout, stderr = self._main(
            ["--root-only", "--evidence", str(evidence)],
            output="Ran 5 tests in 0.1s\n\nOK (skipped=5)\n",
        )

        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn(
            "release-matrix: root (skips): skipped 5, expected 4", stderr
        )
        self.assertNotIn("Ran 5 tests", stderr)
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["root"]["check"], "skips")
        self.assertEqual(
            data["root"]["output"], "Ran 5 tests in 0.1s\n\nOK (skipped=5)\n"
        )

    def test_command_failure_keeps_ansi_free_output_in_evidence(self) -> None:
        evidence = self.tmp / "evidence.json"

        code, _, stderr = self._main(
            ["--root-only", "--evidence", str(evidence)],
            output="\x1b[31mboom\x1b[0m\n",
            returncode=2,
        )

        self.assertEqual(code, 1)
        self.assertIn(
            "release-matrix: root (command): command failed (exit 2)", stderr
        )
        self.assertNotIn("\x1b", stderr)
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(data["root"]["output"], "boom\n")
        self.assertNotIn("\x1b", json.dumps(data))

    def test_log_dir_preserves_full_output(self) -> None:
        evidence = self.tmp / "evidence.json"
        logs = self.tmp / "logs"

        code, _, stderr = self._main(
            ["--root-only", "--log-dir", str(logs), "--evidence", str(evidence)]
        )

        self.assertEqual((code, stderr), (0, ""))
        log = logs / "root.log"
        self.assertEqual(
            log.read_text(encoding="utf-8"),
            "Ran 5 tests in 0.1s\n\nOK (skipped=4)\n",
        )
        data = json.loads(evidence.read_text(encoding="utf-8"))
        self.assertEqual(data["root"]["log"], str(log))

    def test_failure_without_artifact_prints_full_output(self) -> None:
        code, stdout, stderr = self._main(
            ["--root-only"],
            output="Ran 5 tests in 0.1s\n\nOK (skipped=5)\n",
        )

        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("Ran 5 tests in 0.1s", stderr)

    def test_parse_failure_is_deterministic(self) -> None:
        evidence = self.tmp / "evidence.json"

        code, _, stderr = self._main(
            ["--root-only", "--evidence", str(evidence)],
            output="garbage\n",
        )

        self.assertEqual(code, 1)
        self.assertIn(
            "release-matrix: root (parse): unittest output has no 'Ran N tests' line",
            stderr,
        )
        self.assertTrue(evidence.is_file())
