"""Structural invariants for the repository layout boundaries."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import unittest
from pathlib import Path

from change_harness.policy import classify, load_policy

REPO = repo_root()
POLICY = REPO / "policies" / "change-harness.policy.json"


def _gate_script_files() -> set[str]:
    spec = importlib.util.spec_from_file_location(
        "check_trust_policy_layout", REPO / "scripts" / "check_trust_policy.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.GATE_SCRIPT_FILES)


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

    def test_gate_paths_are_explicitly_pinned(self) -> None:
        # Gate code is R2 in the change policy, but it is inside the pinned
        # GATE_SCRIPT_FILES set. A change moves root/gates.lock, which is C0,
        # so the edit is C0 by composition without inflating the C0 path list.
        policy = load_policy(POLICY)
        pinned = _gate_script_files()
        for path in ("gate/admission-tests/test_invariants.py", "gate/github/merge_pr.mjs"):
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertEqual(result["matched_paths"], [path])
                self.assertIn(path, pinned)
                self.assertEqual(result["risk"], "R2")
                self.assertFalse(result["c0"])


if __name__ == "__main__":
    unittest.main()
