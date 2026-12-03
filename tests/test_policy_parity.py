from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "policy_parity.py"
CASES = REPO / "policies" / "parity" / "cases.json"
POLICY = REPO / "policies" / "change-harness.policy.json"


def load_module():
    spec = importlib.util.spec_from_file_location("policy_parity_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )


class CorpusTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self.policy = self.module.load_policy(POLICY)

    def test_corpus_loads(self) -> None:
        corpus = self.module.load_corpus(CASES)
        self.assertEqual(corpus["schema"], self.module.CORPUS_SCHEMA)
        ids = [case["id"] for case in corpus["cases"]]
        self.assertGreaterEqual(len(ids), 30)
        self.assertEqual(len(ids), len(set(ids)))

    def test_corpus_covers_required_categories(self) -> None:
        corpus = self.module.load_corpus(CASES)
        risks = {case["expected"]["risk"] for case in corpus["cases"]}
        self.assertEqual(risks, {"R0", "R1", "R2", "R3", "C0"})
        ids = {case["id"] for case in corpus["cases"]}
        for expected_id in (
            "r0-docs-markdown",
            "r1-tests",
            "r2-rfc-markdown",
            "r3-readme",
            "r3-precedence-mixed",
            "default-unknown",
            "empty-paths",
            "r3-windows-src",
            "r0-root-markdown-globstar",
            "r2-conftest-nested",
            "r2-pytest-config",
            "r2-policy-file",
            "r3-root-dir",
            "r3-spec",
            "r2-scripts",
            "r3-src",
            "rename-old-src",
        ):
            self.assertIn(expected_id, ids)

    def test_all_expected_cases_match(self) -> None:
        corpus = self.module.load_corpus(CASES)
        report = self.module.run_corpus(corpus, self.policy)
        self.assertTrue(report["ok"], json.dumps(report["failures"], indent=2))
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["passed"], report["cases"])

    def test_every_c0_path_in_the_policy_has_a_case(self) -> None:
        """The corpus must exercise every C0 path this repository's policy names.

        Moving a module back to `r3` fails `test_policy.py`, but dropping the
        corpus case that covers it used to fail nothing: the corpus would keep
        its `C0` category through the other modules and the deleted case would
        simply stop being run. Measured before adding this test — removing
        `c0-signature` from `policies/parity/cases.json` left the suite at
        `31 passed`. This assertion is what makes that removal visible.
        """
        corpus = self.module.load_corpus(CASES)
        covered = {path for case in corpus["cases"] for path in case["paths"]}
        missing = [path for path in self.policy["c0"] if path not in covered]
        self.assertEqual(missing, [], "C0 paths with no parity case: %r" % (missing,))


class MismatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self.policy = self.module.load_policy(POLICY)

    def test_mismatch_reports_structured_diff(self) -> None:
        corpus = {
            "schema": self.module.CORPUS_SCHEMA,
            "cases": [
                {
                    "id": "deliberate-mismatch",
                    "paths": ["docs/guide/intro.md"],
                    "expected": {
                        "risk": "R3",
                        "c0": False,
                        "match": True,
                        "matched_paths": ["docs/guide/intro.md"],
                    },
                }
            ],
        }
        report = self.module.run_corpus(corpus, self.policy)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failed"], 1)
        failure = report["failures"][0]
        self.assertEqual(failure["id"], "deliberate-mismatch")
        self.assertEqual(failure["observed"]["risk"], "R0")
        self.assertIn(
            {"field": "risk", "expected": "R3", "observed": "R0"},
            failure["diff"],
        )

    def test_cli_mismatch_returns_nonzero_with_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cases = Path(tmp) / "cases.json"
            cases.write_text(
                json.dumps(
                    {
                        "schema": self.module.CORPUS_SCHEMA,
                        "cases": [
                            {
                                "id": "cli-mismatch",
                                "paths": ["tests/test_policy.py"],
                                "expected": {
                                    "risk": "R0",
                                    "c0": False,
                                    "match": False,
                                    "matched_paths": [],
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            result = run_cli("--cases", str(cases), "--policy", str(POLICY))
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["failures"][0]["observed"]["risk"], "R1")


class FailClosedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_missing_corpus_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            result = run_cli("--cases", str(missing), "--policy", str(POLICY))
        self.assertEqual(result.returncode, 2, result.stderr)
        error = json.loads(result.stdout)["error"]
        self.assertEqual(error["code"], "corpus-missing")

    def test_invalid_json_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cases = Path(tmp) / "cases.json"
            cases.write_text("{not json", encoding="utf-8")
            result = run_cli("--cases", str(cases), "--policy", str(POLICY))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)["error"]["code"], "corpus-invalid-json")

    def test_wrong_schema_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cases = Path(tmp) / "cases.json"
            cases.write_text(json.dumps({"schema": "wrong", "cases": []}), encoding="utf-8")
            result = run_cli("--cases", str(cases), "--policy", str(POLICY))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)["error"]["code"], "corpus-schema")

    def test_invalid_case_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cases = Path(tmp) / "cases.json"
            cases.write_text(
                json.dumps(
                    {
                        "schema": self.module.CORPUS_SCHEMA,
                        "cases": [
                            {
                                "id": "bad",
                                "paths": [],
                                "expected": {
                                    "risk": "RX",
                                    "c0": False,
                                    "match": False,
                                    "matched_paths": [],
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            result = run_cli("--cases", str(cases), "--policy", str(POLICY))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(json.loads(result.stdout)["error"]["code"], "case-invalid")

    def test_unavailable_external_hook_fails_closed_without_fallback(self) -> None:
        result = run_cli(
            "--conftest",
            "change-harness-parity-definitely-missing-tool",
            "--cases",
            str(CASES),
            "--policy",
            str(POLICY),
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"]["code"], "external-unavailable")
        self.assertNotIn("cases", report)


if __name__ == "__main__":
    unittest.main()
