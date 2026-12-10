from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "policy_parity.py"
CASES = REPO / "policies" / "parity" / "cases.json"
POLICY = REPO / "policies" / "change-harness.policy.json"


def sample_source(path: str) -> str:
    """Path normalised enough for a rule comparison.

    Windows separators and a leading ``./`` name the same file as their POSIX
    spelling, so a sample built from a case must use the form the policy globs
    are written in.
    """
    normalised = path.replace("\\", "/")
    while normalised.startswith("./"):
        normalised = normalised[2:]
    return normalised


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
        # The minimal C0 model keeps root/** and spec/** at C0, truth documents
        # at R3, gate/policy material at pinned R2, and the ordinary tiers
        # unchanged. Assert the exact set the corpus can reach.
        self.assertEqual(risks, {"R0", "R1", "R2", "R3", "C0"})
        ids = {case["id"] for case in corpus["cases"]}
        for expected_id in (
            "r0-docs-markdown",
            "r1-tests",
            "r2-rfc-markdown",
            "r3-readme",
            "c0-workflow",
            "r2-precedence-mixed",
            "default-unknown",
            "empty-paths",
            "r2-windows-src",
            "r0-root-markdown-globstar",
            "r2-conftest-nested",
            "r2-pytest-config",
            "r2-policy-file",
            "c0-root-dir",
            "c0-spec",
            "r2-scripts",
            "r2-src-policy",
            "r2-core-admission",
            "r2-core-attestation",
            "r2-core-merge-queue",
            "r2-core-permit",
            "r2-core-receipt",
            "r2-core-registry",
            "r2-core-signature",
            "r2-core-verify",
            "rename-old-src",
        ):
            self.assertIn(expected_id, ids)

    def test_all_expected_cases_match(self) -> None:
        corpus = self.module.load_corpus(CASES)
        report = self.module.run_corpus(corpus, self.policy)
        self.assertTrue(report["ok"], json.dumps(report["failures"], indent=2))
        self.assertEqual(report["failed"], 0)
        self.assertEqual(report["passed"], report["cases"])


class EnforcementCoreCoverageTests(unittest.TestCase):
    """Every explicit C0 pattern must be exercised by a C0 case.

    The corpus's own replay only proves the paths it lists. Adding a C0 entry
    without a case leaves the corpus green, and this repository's policy sets
    ``default_risk`` to C0, so the missing case is invisible even when the path
    is re-classified: it lands on C0 by the fail-closed default instead of by
    the rule that was meant to cover it. Coverage is therefore judged at the
    rule level (``matched_by``), not by the resulting risk label.
    """

    def setUp(self) -> None:
        self.module = load_module()
        self.policy = self.module.load_policy(POLICY)

    def covered(self, corpus: dict, pattern: str) -> list[str]:
        """C0 case ids whose own matched paths are pulled in by ``pattern``.

        The case's ``matched_paths`` is the evidence: it names the path the
        classifier decided on, so a C0 case that only reaches C0 through
        ``default_risk`` (``matched_paths == []``) never credits a pattern.
        """
        matched: list[str] = []
        for case in corpus["cases"]:
            if case["expected"].get("risk") != "C0":
                continue
            if case["expected"].get("matched_paths") == []:
                continue
            for path in case["expected"].get("matched_paths") or []:
                member = sample_source(path)
                if pattern in self.module.matched_by(member, [pattern]):
                    matched.append(case["id"])
                    break
        return matched

    def uncovered(self, corpus: dict, policy: dict) -> list[str]:
        return [
            pattern
            for pattern in self.module.c0_patterns(policy)
            if not self.covered(corpus, pattern)
        ]

    def test_every_c0_pattern_has_a_case(self) -> None:
        corpus = self.module.load_corpus(CASES)
        missing = self.uncovered(corpus, self.policy)
        self.assertEqual(
            missing, [], "C0 patterns with no C0 case in the corpus: " + repr(missing)
        )

    def test_a_new_c0_entry_without_a_case_is_red(self) -> None:
        corpus = self.module.load_corpus(CASES)
        policy = dict(self.policy)
        added = "src/change_harness/new_core.py"
        policy["c0"] = self.module.c0_patterns(self.policy) + [added]
        self.assertIn(added, self.uncovered(corpus, policy))

    def test_removing_a_c0_pattern_is_caught_by_the_corpus(self) -> None:
        # The edit a reviewer actually worries about: the spec C0 rule is
        # quietly removed. The corpus case for a spec path expects C0 *and* a
        # matched path; with the entry gone the path is still reported C0 (it
        # falls through to default_risk) but nothing matches it, so `match`
        # flips.
        pattern = "spec/**"
        demoted = "spec/schemas/v1/policy.json"
        policy = dict(self.policy)
        self.assertIn(pattern, self.module.c0_patterns(policy))
        policy["c0"] = [p for p in self.module.c0_patterns(policy) if p != pattern]
        self.assertEqual(
            self.module.matched_by(demoted, self.module.c0_patterns(policy)),
            [],
            "precondition: the demoted path must no longer be matched by any C0 pattern",
        )
        corpus = self.module.load_corpus(CASES)
        stale = [
            case["id"]
            for case in corpus["cases"]
            if demoted in [sample_source(x) for x in case["paths"]]
        ]
        self.assertTrue(stale, "no corpus case exercised the demoted pattern")
        report = self.module.run_corpus(corpus, policy)
        self.assertFalse(
            report["ok"],
            "policy no longer matches "
            + demoted
            + " but the corpus stayed green (cases: "
            + repr(stale)
            + ")",
        )
        self.assertTrue(
            any(demoted in json.dumps(failure) for failure in report["failures"]),
            json.dumps(report["failures"], indent=2),
        )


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
