"""The test summary parser must never invent a count it did not read.

Night board round 19: three different situations - an interpreter that never
started, a suite that aborted after printing ``Ran N tests``, and one genuine
failure - all produced identical evidence (``collected: 2481, failed: 1,
skipped: 0``). The #414 bundle carried exactly that shape for a run that never
printed a result line, so the artifact could not name its own failure.

The rule these tests pin is the 2026-11-26 one: a value must mean one thing.
Where the output does not say, the field is ``None`` and a ``reason`` names it -
never ``0``, and never ``1``.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import sys
import unittest
from pathlib import Path

REPO_ROOT = repo_root()
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import ci_evidence  # noqa: E402
import trusted_evidence  # noqa: E402


class ParseTestsSummaryTests(unittest.TestCase):
    def test_green_run_counts_skips_from_the_ok_line(self) -> None:
        output = "....\n----\nRan 5 tests in 0.1s\n\nOK (skipped=2)\n"
        counts = trusted_evidence.parse_tests(output, 0)
        self.assertEqual(counts["collected"], 5)
        self.assertEqual(counts["passed"], 3)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(counts["skipped"], 2)
        self.assertTrue(counts["summary_seen"])

    def test_single_failure_is_one_not_a_constant(self) -> None:
        output = "F....\n----\nRan 5 tests in 0.1s\n\nFAILED (failures=1)\n"
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertEqual(counts["collected"], 5)
        self.assertEqual(counts["failed"], 1)
        # A FAILED summary does not report skips, so the count is unknown - not 0.
        self.assertIsNone(counts["skipped"])
        self.assertIsNone(counts["passed"])

    def test_many_failures_are_counted_not_collapsed(self) -> None:
        # The old parser returned a hardcoded 1 for every non-zero exit, so a
        # run with 7 failures and 2 errors was reported as "1 failed".
        output = "----\nRan 40 tests in 3.0s\n\nFAILED (failures=7, errors=2)\n"
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertEqual(counts["failed"], 9)
        self.assertEqual(counts["collected"], 40)

    def test_failed_line_with_skips_is_a_failure_not_an_abort(self) -> None:
        # Python 3.12 lists every non-empty category on the FAILED line, skips
        # first. LegacyPilot #271: a real failure with 25 skips was filed as
        # `summary_seen: false` - "aborted after Ran 1131 tests" - because the
        # grammar knew only failures= and errors=.
        output = "Ran 104 tests in 0.6s\n\nFAILED (skipped=25, errors=62)\n"
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertTrue(counts["summary_seen"])
        self.assertEqual(counts["failed"], 62)
        self.assertEqual(counts["skipped"], 25)
        self.assertNotIn("aborted", counts.get("reason", ""))

    def test_every_unittest_category_is_read_in_any_order(self) -> None:
        output = "Ran 10 tests in 0.1s\n\nFAILED (errors=1, unexpected successes=2, failures=3, skipped=4)\n"
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertEqual(counts["failed"], 6)
        self.assertEqual(counts["skipped"], 4)

    def test_ok_line_with_expected_failures_is_green(self) -> None:
        output = "Ran 10 tests in 0.1s\n\nOK (skipped=2, expected failures=1)\n"
        counts = trusted_evidence.parse_tests(output, 0)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(counts["skipped"], 2)
        self.assertEqual(counts["passed"], 8)

    def test_unknown_summary_key_is_not_a_result_line(self) -> None:
        # A line that merely starts with FAILED is not unittest's summary.
        output = "Ran 3 tests in 0.1s\nFAILED (reason=whatever)\n"
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertFalse(counts["summary_seen"])
        self.assertIsNone(counts["failed"])

    def test_bare_failed_word_is_not_a_summary(self) -> None:
        # unittest always prints the categories after FAILED; a bare word is
        # some test's own output and must not be read as "0 failed".
        output = "Ran 3 tests in 0.1s\nFAILED\n"
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertFalse(counts["summary_seen"])
        self.assertIsNone(counts["failed"])

    def test_no_tests_ran_is_a_summary_with_nothing_collected(self) -> None:
        # unittest prints this in place of OK for an empty suite (3.12). It is
        # a seen summary, so the run is named "no tests collected", not aborted.
        output = "Ran 0 tests in 0.000s\n\nNO TESTS RAN\n"
        counts = trusted_evidence.parse_tests(output, 5)
        self.assertTrue(counts["summary_seen"])
        self.assertEqual(counts["collected"], 0)
        self.assertEqual(counts["failed"], 0)
        self.assertEqual(counts["passed"], 0)

    def test_aborted_run_names_the_abort_instead_of_a_failure_count(self) -> None:
        # This is the #414 shape: "Ran 2481" present, no result line, exit 1.
        output = "....\n----\nRan 2481 tests in 240.0s\n"
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertEqual(counts["collected"], 2481)
        self.assertIsNone(counts["failed"])
        self.assertIsNone(counts["passed"])
        self.assertIsNone(counts["skipped"])
        self.assertFalse(counts["summary_seen"])
        self.assertIn("aborted", counts["reason"])
        self.assertIn("2481", counts["reason"])

    def test_no_output_at_all_is_not_one_collected_test(self) -> None:
        counts = trusted_evidence.parse_tests("", 1)
        self.assertIsNone(counts["collected"])
        self.assertIsNone(counts["failed"])
        self.assertIn("no result", counts["reason"])

    def test_traceback_before_any_test_fails_no_suite(self) -> None:
        output = (
            "Traceback (most recent call last):\n"
            '  File "<stdin>", line 1, in <module>\n'
            "ImportError: cannot import name 'x'\n"
        )
        counts = trusted_evidence.parse_tests(output, 1)
        self.assertIsNone(counts["collected"])
        self.assertIsNone(counts["failed"])

    def test_both_entry_points_share_one_parser(self) -> None:
        # The gate and the evidence builder used to carry byte-identical copies.
        # A copy is how the skipped-ids loss happened in round 18; this is the
        # ratchet that keeps a third copy from appearing.
        self.assertIs(ci_evidence.parse_tests, trusted_evidence.parse_tests)

    def test_schema_accepts_the_unknown_counts_the_parser_emits(self) -> None:
        """The bundle schema must accept None, or every abort becomes a validation error.

        Found while reviewing this change: ``ci_evidence`` writes the parser's
        counts straight into the bundle, but ``tests.collected`` was
        ``{"type": "integer"}``. A run that produced no result line then built a
        bundle its own validator rejects - which hides the abort behind "schema
        error" instead of naming it.
        """

        import json

        schema = json.loads(
            (REPO_ROOT / "spec" / "admission" / "schemas" / "evidence-bundle.schema.json").read_text(
                encoding="utf-8"
            )
        )
        node = schema["properties"]["tests"]
        # The type contract is asserted directly rather than by importing the
        # suite's own validator: test-to-test imports are forbidden by
        # tests/contract/test_helpers_contract.py, and a second copy of a
        # validator is how parsers drift.
        for field in ("collected", "passed", "failed", "skipped"):
            self.assertIn(
                "null",
                node["properties"][field]["type"],
                f"tests.{field} must accept null, or an aborted run builds a bundle "
                "its own validator rejects",
            )
        unknown = {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": None,
            "passed": None,
            "failed": None,
            "skipped": None,
            "summary_seen": False,
            "reason": "test runner aborted after 'Ran 5 tests' without an OK/FAILED result line",
        }
        # Every key present must be declared, or additionalProperties rejects it.
        declared = set(node["properties"])
        self.assertFalse(
            set(unknown) - declared, "test fixture uses fields the schema does not declare"
        )
        # The counts must still be integers when they are known.
        for field in ("collected", "passed", "failed", "skipped"):
            self.assertIn("integer", node["properties"][field]["type"])
        self.assertNotIn("summary_seen", node.get("required", []))
        self.assertNotIn("reason", node.get("required", []))

    def test_verifier_reports_unknown_counts_instead_of_raising(self) -> None:
        """An unknown count is inadmissible evidence, not a verifier crash.

        ``verify_documents`` summed ``passed + failed + skipped``. With the
        parser now able to report ``None``, that line raised TypeError on a
        legal bundle, so ``ch verify`` would traceback instead of rejecting.
        Measured before the fix: 'unsupported operand type(s) for +: NoneType'.
        """

        from change_harness.verification.verify import verify_documents

        bundle = {
            "schema": "change-harness/evidence-bundle/v0.1",
            "subject": {
                "base_sha": "0" * 40,
                "head_sha": "1" * 40,
                "tree_sha": "2" * 40,
                "patch_digest": "sha256:" + "3" * 64,
            },
            "policy": {"risk_class": "R0"},
            "tests": {
                "ran_on_head": True,
                "trusted_test_set": True,
                "collected": None,
                "passed": None,
                "failed": None,
                "skipped": None,
            },
            "verdict": "FAIL",
            "signatures": [],
        }
        permit = {
            "schema": "change-harness/merge-permit/v0.1",
            "risk_class": "R0",
            "subject": bundle["subject"],
        }
        # The contract of the function is "return error strings". Reaching a
        # result at all is the property under test; the TypeError is the bug.
        errors = verify_documents(bundle, permit)
        joined = " | ".join(errors)
        self.assertIn("not reported by the runner", joined)


class CiEvidenceUnknownCountTests(unittest.TestCase):
    def _bundle(self, tmp: Path, command: str) -> dict:
        import json
        import os
        import subprocess

        repo = tmp / "repo"
        repo.mkdir(exist_ok=True)
        policy = tmp / "policy.json"
        policy.write_text(
            json.dumps(
                {
                    "schema": "change-harness/policy/v0.1",
                    "default_risk": "R0",
                    "c0": [],
                    "r3": [],
                    "r2": [],
                    "r1": [],
                    "r0": ["**"],
                }
            ),
            encoding="utf-8",
        )
        out = tmp / "evidence.json"
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        if head.returncode != 0:
            self.skipTest("git unavailable")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT / "src") + os.pathsep + str(REPO_ROOT / "scripts")
        subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "ci_evidence.py"),
                "--repo",
                str(repo),
                "--slug",
                "o/r",
                "--pr",
                "1",
                "--base",
                head.stdout.strip(),
                "--head",
                head.stdout.strip(),
                "--policy",
                str(policy),
                "--out",
                str(out),
                "--test-command",
                command,
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        return json.loads(out.read_text(encoding="utf-8"))

    def test_aborted_suite_reports_unknown_not_one_failed(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            import subprocess

            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(
                ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit",
                 "-q", "--allow-empty", "-m", "x"],
                cwd=repo,
                check=True,
            )
            evidence = self._bundle(Path(tmp), f'{sys.executable} -c "print(1)"')
            tests = evidence["tests"]
            self.assertEqual(evidence["verdict"], "FAIL")
            # No "Ran N tests" line: collected must stay unknown, failed must not
            # be invented as 1, and the reason must say why.
            self.assertIsNone(tests["collected"])
            self.assertIsNone(tests["failed"])
            joined = " | ".join(evidence["gate_verdict"]["reasons"])
            self.assertIn("no tests collected", joined)
            self.assertIn("no result", joined)


if __name__ == "__main__":
    unittest.main()
