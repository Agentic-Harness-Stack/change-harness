from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.policy import classify, load_policy

POLICY = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "policies" / "zeren.policy.json"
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
        for path in ("README.md", "docs/status.md", "docs/plan.json", "docs/roadmap.md", "docs/design/x.md", "docs/reviews/x.md"):
            with self.subTest(path=path):
                self.assertEqual(classify([path], load_policy(CHANGE_POLICY))["risk"], "R3")

    def test_globstar_conftest(self) -> None:
        result = classify(["a/b/conftest.py"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "C0")

    def test_change_gate_critical_src_is_c0(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        modules = (
            "verify",
            "permit",
            "signature",
            "policy",
            "admission",
            "attestation",
            "runtime",
            "verification",
            "roles",
            "grants",
            "artifact",
            "ledger",
            "verify_profile",
            "intoto",
            "dsse",
            "identity",
        )
        for module in modules:
            with self.subTest(module=module):
                result = classify([f"src/change_harness/{module}.py"], policy)
                self.assertEqual(result["risk"], "C0")
                self.assertTrue(result["c0"])

    def test_change_integration_manifest_is_r2(self) -> None:
        result = classify(["integrations/extra.json"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "R2")
        self.assertFalse(result["c0"])

    def test_change_ordinary_src_is_r2(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        for module in (
            "forge",
            "github_forge",
            "gitlab_forge",
            "cli",
            "report",
        ):
            with self.subTest(module=module):
                result = classify([f"src/change_harness/{module}.py"], policy)
                self.assertEqual(result["risk"], "R2")
                self.assertFalse(result["c0"])

    def test_change_merge_queue_is_c0(self) -> None:
        result = classify(["src/change_harness/merge_queue.py"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["risk"], "C0")

    def test_change_c0_critical_paths_are_c0(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        paths = (
            ".github/workflows/ci.yml",
            "root/authority.yaml",
            "scripts/policy_parity.py",
            "gate/admission-tests/test_invariants.py",
            "gate/github/merge_pr.mjs",
            "spec/schemas/v1/policy.json",
            "policies/change-harness.policy.json",
            "profiles/change-harness.json",
            "Makefile",
            "pyproject.toml",
            "AGENTS.md",
            "SECURITY.md",
            ".kilo/claims/task.yaml",
            "kilo.json",
            "uv.lock",
            "package-lock.json",
            "pnpm-lock.yaml",
            "yarn.lock",
            "requirements-dev.txt",
        )
        for path in paths:
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertEqual(result["risk"], "C0")
                self.assertEqual(result["matched_paths"], [path])

    def test_change_keeps_r0_only_ceiling(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        self.assertEqual(policy["default_risk"], "C0")
        self.assertEqual(policy["risk_ceiling"], "R0")

    def test_change_unknown_src_module_fails_closed_to_c0(self) -> None:
        """A new verifier/audit module must not inherit an R2 by default.

        Regression for the ``r2: ["src/**"]`` catch-all: it classified every
        newly added ``src/change_harness/*.py`` as ordinary R2, so a module
        that can influence admission could be added without root/C0 review.
        With the catch-all removed, unlisted paths fall back to default_risk
        (C0).
        """
        policy = load_policy(CHANGE_POLICY)
        self.assertNotIn("src/**", policy["r2"])
        for module in (
            "evil_verifier",
            "new_audit_module",
            "shadow_gate",
            "unregistered_checker",
        ):
            with self.subTest(module=module):
                result = classify([f"src/change_harness/{module}.py"], policy)
                self.assertEqual(result["risk"], "C0")
                self.assertTrue(result["c0"])
                self.assertEqual(result["decision"], "ESCALATE")

    def test_change_tracked_src_modules_are_c0_or_explicitly_r2(self) -> None:
        """Keep the R2 allowlist and the real source tree from drifting.

        Any tracked module under ``src/change_harness/`` that is not named by
        an explicit R2 path must classify as C0. This turns "a new module was
        added and silently became R2" into a failing test instead of a gate
        bypass.
        """
        repo = CHANGE_POLICY.resolve().parents[1]
        policy = load_policy(CHANGE_POLICY)
        r2_exact = {p for p in policy["r2"] if p.endswith(".py") and "*" not in p}
        tracked = sorted((repo / "src" / "change_harness").glob("*.py"))
        self.assertTrue(tracked)
        for path in tracked:
            relative = path.relative_to(repo).as_posix()
            with self.subTest(path=relative):
                result = classify([relative], policy)
                if relative in r2_exact:
                    self.assertEqual(result["risk"], "R2")
                else:
                    self.assertEqual(result["risk"], "C0")


if __name__ == "__main__":
    unittest.main()
