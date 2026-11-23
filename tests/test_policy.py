from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.policy import classify, load_policy

POLICY = Path(__file__).resolve().parents[1] / "policies" / "zeren.policy.json"
CHANGE_POLICY = Path(__file__).resolve().parents[1] / "policies" / "change-harness.policy.json"


class PolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY)

    def test_c0_wins(self) -> None:
        result = classify([".github/workflows/ci.yml", "docs/readme.md"], self.policy)
        self.assertEqual(result["risk"], "C0")
        self.assertEqual(result["decision"], "ESCALATE")

    def test_docs_are_r0(self) -> None:
        result = classify(["docs/readme.md"], self.policy)
        self.assertEqual(result["risk"], "R0")
        self.assertEqual(result["decision"], "ALLOW_POLICY_ONLY")

    def test_tests_are_r1(self) -> None:
        result = classify(["tests/test_foo.py"], self.policy)
        self.assertEqual(result["risk"], "R1")

    def test_core_is_r2(self) -> None:
        result = classify(["zeren/kernel/permit.py"], self.policy)
        self.assertEqual(result["risk"], "R2")

    def test_deploy_is_r3(self) -> None:
        result = classify(["deploy/helm/values.yaml"], self.policy)
        self.assertEqual(result["risk"], "R3")

    def test_unknown_default_is_r2(self) -> None:
        result = classify(["new_area/file.xyz"], self.policy)
        self.assertEqual(result["risk"], "R2")

    def test_globstar_matches_nested_markdown(self) -> None:
        result = classify(["docs/a.md"], self.policy)
        self.assertEqual(result["risk"], "R0")

    def test_globstar_matches_nested_pth(self) -> None:
        result = classify(["foo/bar.pth"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "C0")

    def test_change_unknown_is_c0(self) -> None:
        result = classify(["new_area/file.xyz"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "C0")

    def test_change_dockerfile_is_c0(self) -> None:
        result = classify(["Dockerfile"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "C0")

    def test_change_docs_are_r0(self) -> None:
        result = classify(["docs/ordinary.md"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "R0")

    def test_change_truth_docs_are_r3(self) -> None:
        for path in ("README.md", "docs/status.md", "docs/plan.json", "docs/reviews/x.md"):
            with self.subTest(path=path):
                self.assertEqual(classify([path], load_policy(CHANGE_POLICY))["risk"], "R3")

    def test_globstar_conftest(self) -> None:
        result = classify(["a/b/conftest.py"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "C0")


if __name__ == "__main__":
    unittest.main()
