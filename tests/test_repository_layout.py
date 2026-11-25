"""Structural invariants for the repository layout boundaries."""

from __future__ import annotations

import unittest
from pathlib import Path

from change_harness.policy import classify, load_policy

REPO = Path(__file__).resolve().parents[1]
POLICY = REPO / "policies" / "change-harness.policy.json"


class RepositoryLayoutTests(unittest.TestCase):
    def test_admission_tests_live_under_gate_not_tests(self) -> None:
        self.assertTrue((REPO / "gate" / "admission-tests" / "test_invariants.py").is_file())
        self.assertTrue((REPO / "gate" / "admission-tests" / "test_r1_guards.py").is_file())
        self.assertFalse((REPO / "hidden_tests").exists())
        self.assertFalse((REPO / "tests" / "hidden").exists())

    def test_github_gate_is_self_describing(self) -> None:
        gate = REPO / "gate" / "github"
        for name in ("check_run.mjs", "merge_pr.mjs", "verify_oidc.mjs", "package.json"):
            with self.subTest(name=name):
                self.assertTrue((gate / name).is_file())
        self.assertTrue((gate / "tests" / "merge_pr.test.mjs").is_file())
        self.assertFalse((REPO / "tests" / "js").exists())

    def test_gate_paths_are_explicit_c0(self) -> None:
        policy = load_policy(POLICY)
        for path in ("gate/admission-tests/test_invariants.py", "gate/github/merge_pr.mjs"):
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertEqual(result["risk"], "C0")
                self.assertTrue(result["c0"])
                self.assertEqual(result["matched_paths"], [path])


if __name__ == "__main__":
    unittest.main()
