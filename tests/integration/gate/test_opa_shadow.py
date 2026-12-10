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
from unittest import mock

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "tools" / "opa_shadow.py"


def load_module():
    spec = importlib.util.spec_from_file_location("opa_shadow_under_test", SCRIPT)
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


def corpus_document():
    return {
        "schema": "change-harness/policy-parity-cases/v0.1",
        "policy": "policies/change-harness.policy.json",
        "cases": [
            {
                "id": "r0-docs",
                "paths": ["docs/guide/intro.md"],
                "expected": {
                    "risk": "R0",
                    "c0": False,
                    "match": True,
                    "matched_paths": ["docs/guide/intro.md"],
                },
            },
            {
                "id": "c0-root",
                "paths": ["root/gates.lock"],
                "expected": {
                    "risk": "C0",
                    "c0": True,
                    "match": True,
                    "matched_paths": ["root/gates.lock"],
                },
            },
        ],
    }


class LoadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_corpus_duplicate_id_is_rejected(self) -> None:
        document = corpus_document()
        document["cases"][1]["id"] = "r0-docs"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaises(self.module.ShadowError):
                self.module.load_corpus(path)

    def test_policy_rejects_unmodelled_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "policy.json"
            path.write_text(json.dumps({"packages": {"roots": ["pkg"]}}), encoding="utf-8")
            with self.assertRaises(self.module.ShadowError):
                self.module.load_policy(path)

    def test_compare(self) -> None:
        expected = {"risk": "R0", "c0": False, "matched_paths": ["a.md"]}
        self.assertTrue(self.module.compare(expected, expected))
        self.assertFalse(self.module.compare(expected, {**expected, "risk": "C0"}))


class EvaluateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self.corpus = corpus_document()

    def test_all_cases_pass(self) -> None:
        def fake(opa, rego, payload, bundle=None, timeout=30):
            case = self.corpus["cases"][0] if payload["paths"][0].endswith(".md") else self.corpus["cases"][1]
            return case["expected"]

        with mock.patch.object(self.module, "run_opa", side_effect=fake):
            results = self.module.evaluate(
                self.corpus["cases"],
                {"default_risk": "C0"},
                "opa",
                Path("policy.rego"),
                python_parity=False,
            )
        self.assertTrue(all(result.passed for result in results))

    def test_mismatch_is_reported(self) -> None:
        def fake(opa, rego, payload, bundle=None, timeout=30):
            return {"risk": "R2", "c0": False, "matched_paths": []}

        with mock.patch.object(self.module, "run_opa", side_effect=fake):
            results = self.module.evaluate(
                self.corpus["cases"],
                {"default_risk": "C0"},
                "opa",
                Path("policy.rego"),
                python_parity=False,
            )
        self.assertTrue(all(not result.passed for result in results))

    def test_error_is_reported_as_failure(self) -> None:
        with mock.patch.object(self.module, "run_opa", side_effect=self.module.ShadowError("boom")):
            results = self.module.evaluate(
                self.corpus["cases"],
                {"default_risk": "C0"},
                "opa",
                Path("policy.rego"),
                python_parity=False,
            )
        self.assertTrue(all(not result.passed for result in results))
        self.assertIn("boom", results[0].error)


class PythonParityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_python_mismatch_fails_even_if_opa_matches_expected(self) -> None:
        corpus = self.module.load_corpus(self.module.DEFAULT_CORPUS)
        policy = self.module.load_policy(self.module.DEFAULT_POLICY)
        case = corpus["cases"][0]

        def wrong(paths, selected):
            return {"risk": "C0", "c0": True, "matched_paths": []}

        results = self.module.evaluate(
            [case],
            policy,
            "opa",
            self.module.DEFAULT_REGO,
            python_parity=True,
            python_decider=wrong,
        )
        self.assertFalse(results[0].passed)

    def test_repository_corpus_matches_python_authority(self) -> None:
        corpus = self.module.load_corpus(self.module.DEFAULT_CORPUS)
        policy = self.module.load_policy(self.module.DEFAULT_POLICY)
        for case in corpus["cases"]:
            result = self.module.python_classify(list(case["paths"]), policy)
            self.assertTrue(
                self.module.compare(case["expected"], result),
                f"{case['id']}: {result} != {case['expected']}",
            )


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()

    def test_missing_opa_returns_2(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.module.main(["--opa", "/definitely-not-opa"])
        self.assertEqual(code, 2)
        self.assertIn("OPA binary not found", stderr.getvalue())

    def test_markdown_and_json_shape(self) -> None:
        results = [
            self.module.CaseResult(
                id="a",
                passed=True,
                expected={"risk": "R0", "c0": False, "matched_paths": []},
                actual={"risk": "R0", "c0": False, "matched_paths": []},
            )
        ]
        markdown = self.module.render_markdown(results)
        self.assertIn("Cases: 1", markdown)
        report = self.module.report_json(results)
        self.assertEqual(report["schema"], "change-harness/opa-shadow-report/v0.1")
        self.assertEqual(report["passed"], 1)


if __name__ == "__main__":
    unittest.main()
