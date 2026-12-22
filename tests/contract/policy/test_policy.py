from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import unittest

from change_harness.policy import classify, load_policy

POLICY = repo_root() / "tests" / "fixtures" / "policies" / "zeren.policy.json"
CHANGE_POLICY = repo_root() / "policies" / "change-harness.policy.json"
UNIVERSAL_POLICY = (repo_root()
                    / "policies" / "universal.policy.json")
SRC = repo_root() / "src" / "change_harness"
ENFORCEMENT_MODULES = (
    "verification/admission.py",
    "verification/attestation.py",
    "review/merge_queue.py",
    "verification/permit.py",
    "policy/policy.py",
    "verification/receipt.py",
    "custody/registry.py",
    "verification/signature.py",
    "verification/verify.py",
)


def _gate_script_files() -> set[str]:
    spec = importlib.util.spec_from_file_location(
        "check_trust_policy_for_policy_tests",
        repo_root() / "scripts" / "check_trust_policy.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.GATE_SCRIPT_FILES)


def enforcement_modules() -> set[str]:
    """Paths of the modules that compute a verdict, which stay at C0.

    Kept as names only to state *which* modules carry the verdict, and checked
    below against the tree: a name that no longer exists fails loudly.
    """
    return {f"src/change_harness/{name}" for name in ENFORCEMENT_MODULES}


def every_module_path(extra: list[str] | None = None) -> list[str]:
    """Repository-relative paths of every module under ``src/change_harness``.

    Derived from the tree so a newly added module is held to the same rule
    without anyone remembering to edit a tuple here. Recursive on purpose: a
    new subpackage (``core/verdict.py``) is new source under the mechanism just
    like a new top-level module, and a non-recursive glob would let it in
    unseen.
    """
    paths = sorted(p.relative_to(SRC.parents[1]).as_posix() for p in SRC.rglob("*.py"))
    return paths + list(extra or [])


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
        # The property is that ``**/*.pth`` matches at depth; the bucket it lands in
        # is configuration, not capability.
        result = classify(["foo/bar.pth"], load_policy(CHANGE_POLICY))
        self.assertEqual(result["matched_paths"], ["foo/bar.pth"])

    def test_change_enforcement_core_is_r2_and_pinned(self) -> None:
        """The verdict code is ordinary R2, but its bytes are pinned.

        The minimal C0 model keeps only `root/**` and `spec/**` as C0. The
        modules that compute a verdict stay R2 in the change policy, but they
        are members of `GATE_SCRIPT_FILES`; a change moves `root/gates.lock`,
        which is C0, so the change is C0 by composition even though the file is
        not.

        The list is derived from the tree, not typed by hand: a hand-written
        nine-name tuple stays green when a tenth module appears, which is the
        exact failure this test exists to prevent.
        """
        policy = load_policy(CHANGE_POLICY)
        pinned = _gate_script_files()
        for path in every_module_path():
            with self.subTest(path=path):
                result = classify([path], policy)
                if path in enforcement_modules():
                    self.assertEqual(
                        result["risk"], "R2",
                        f"{path} computes a verdict; it is R2 but must be pinned",
                    )
                    self.assertIn(
                        path, pinned,
                        f"{path} computes a verdict and must be in GATE_SCRIPT_FILES",
                    )
                else:
                    self.assertNotIn(
                        result["risk"],
                        ("R0", "R1"),
                        f"{path} must never be an auto-allow tier: it is "
                        "the mechanism's own source",
                    )
                # ``matched_paths`` names the rules that decided, not the input:
                # an unenumerated file matches no glob and falls to
                # ``default_risk``, so requiring ``[path]`` here would demand an
                # explicit entry for every module -- the hand-maintained list
                # this test exists to avoid.
                self.assertIn(path, result["paths"])

    def test_a_new_module_is_not_frozen_out(self) -> None:
        """Deriving the list is only worth it if a new file actually joins it.

        Simulate "someone adds ``merge_bus.py`` and touches nothing else": the
        derived list must grow, and the new name must land at C0 -- the
        repository policy's ``default_risk`` -- through the policy's own rules,
        not because a fixture enumerated it.
        """
        policy = load_policy(CHANGE_POLICY)
        sample = "src/change_harness/merge_bus.py"
        self.assertIn(sample, every_module_path(extra=[sample]))
        result = classify([sample], policy)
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
        # Truth documents describe the system; they are R3, not C0. The
        # machine-checked contracts are in spec/** and the policy.
        policy = load_policy(CHANGE_POLICY)
        for path in ("README.md", "README.zh-CN.md", "docs/status.md", "docs/plan.json", "docs/roadmap.md", "docs/design/x.md", "docs/reviews/x.md"):
            with self.subTest(path=path):
                self.assertEqual(classify([path], policy)["risk"], "R3")

    def test_change_c0_is_the_minimal_trust_base(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        self.assertEqual(
            sorted(policy["c0"]),
            [
                "**/*.pth",
                "**/conftest.py",
                "**/pytest.ini",
                "**/setup.cfg",
                "**/sitecustomize*.py",
                "**/tox.ini",
                "**/usercustomize*.py",
                "*.pth",
                ".github/workflows/**",
                "/setup.py",
                "conftest.py",
                "pyproject.toml",
                "pytest.ini",
                "root/**",
                "setup.cfg",
                "sitecustomize*.py",
                "spec/**",
                "tox.ini",
                "usercustomize*.py",
            ],
        )
        self.assertEqual(policy["default_risk"], "C0")
        for path in (
            "conftest.py",
            "a/b/conftest.py",
            "sitecustomize.py",
            "src/sitecustomize.py",
            "usercustomize.py",
            "pkg/x.pth",
            "pytest.ini",
            "pkg/pytest.ini",
            "tox.ini",
            "setup.cfg",
            "setup.py",
            "pyproject.toml",
        ):
            with self.subTest(path=path):
                decision = classify([path], policy)
                self.assertEqual(decision["risk"], "C0", path)
                self.assertTrue(decision["c0"], path)

    def test_policy_material_and_trusted_closure_are_pinned(self) -> None:
        pinned = _gate_script_files()
        for path in (
            "policies/change-harness.policy.json",
            "policies/universal.policy.json",
            "policies/default.policy.json",
            "policies/parity/cases.json",
            "Makefile",
            "pyproject.toml",
            ".gitattributes",
            "src/change_harness/__init__.py",
            "src/change_harness/verification/admission.py",
            "src/change_harness/report.py",
            "src/change_harness/verification/verification_report.py",
        ):
            with self.subTest(path=path):
                self.assertIn(path, pinned)

    def test_globstar_conftest(self) -> None:
        result = classify(["a/b/conftest.py"], load_policy(CHANGE_POLICY))
        # The property is that ``**/conftest.py`` matches at depth; the
        # bucket is configuration, not capability.
        self.assertEqual(result["matched_paths"], ["a/b/conftest.py"])

    def test_floor_gate_critical_src_is_c0(self) -> None:
        policy = load_policy(UNIVERSAL_POLICY)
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
            "hosts/forge",
            "hosts/github_forge",
            "hosts/gitlab_forge",
            "cli/main",
            "report",
        ):
            with self.subTest(module=module):
                result = classify([f"src/change_harness/{module}.py"], policy)
                self.assertEqual(result["risk"], "R2")
                self.assertFalse(result["c0"])

    def test_service_deploy_templates_examples_are_explicitly_tiered(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        expected = {
            "services/control-plane/src/control_plane/main.py": "R3",
            "deploy/control-plane/Dockerfile": "R3",
            "templates/hosts/github/base-ref.yml": "R2",
            "examples/example.py": "R2",
        }
        for path, risk in expected.items():
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertEqual(result["risk"], risk)
                self.assertTrue(result["matched_paths"])

    def test_change_merge_queue_is_c0(self) -> None:
        result = classify(["src/change_harness/review/merge_queue.py"], load_policy(UNIVERSAL_POLICY))
        self.assertEqual(result["risk"], "C0")

    def test_floor_c0_critical_paths_are_c0(self) -> None:
        """The floor keeps the paths a consumer's verdict depends on at C0."""
        policy = load_policy(UNIVERSAL_POLICY)
        paths = (
            "root/authority.yaml",
            "gate/admission-tests/test_invariants.py",
            "gate/github/merge_pr.mjs",
            "spec/schemas/v1/policy.json",
            "src/change_harness/verification/permit.py",
            "src/change_harness/verification/admission.py",
            "src/change_harness/verification/verify.py",
            "src/change_harness/verification/signature.py",
            "src/change_harness/verification/receipt.py",
        )
        for path in paths:
            with self.subTest(path=path):
                result = classify([path], policy)
                self.assertEqual(result["risk"], "C0")
                self.assertEqual(result["matched_paths"], [path])

    def test_change_keeps_r0_only_ceiling(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        self.assertEqual(policy["default_risk"], "C0")
        # This repository no longer gates itself; the floor carries the ceiling
        # that consumers rely on. A ceiling bounds the automated R0-R3 range, so
        # it is R3; C0 changes still escalate through default_risk and the c0
        # list.
        floor = load_policy(UNIVERSAL_POLICY)
        self.assertEqual(floor["risk_ceiling"], "R3")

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
        policy = load_policy(UNIVERSAL_POLICY)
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

    def test_c0_profile_names_are_canonicalized_with_legacy_aliases(self) -> None:
        from change_harness.policy import normalize_c0_profile

        self.assertEqual(
            load_policy(CHANGE_POLICY).get("c0_profile"), "single-owner"
        )
        self.assertEqual(normalize_c0_profile("minimal"), "single-owner")
        self.assertEqual(normalize_c0_profile("threshold"), "multi-custodian")
        self.assertEqual(normalize_c0_profile("single-owner"), "single-owner")
        self.assertEqual(normalize_c0_profile("multi-custodian"), "multi-custodian")

    def test_target_c0_approval_is_enabled_without_delegation(self) -> None:
        policy = load_policy(CHANGE_POLICY)
        self.assertEqual(
            policy.get("c0_approval"),
            {"root_threshold": 2, "seat_threshold": 2},
        )
        self.assertNotIn("c0_delegation", policy)


if __name__ == "__main__":
    unittest.main()
