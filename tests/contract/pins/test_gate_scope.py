"""Gate scope for ``tools/``/``scripts/ops/`` scripts and policy material.

Three fail-closed properties:

* A new tracked file under ``tools/`` or ``scripts/ops/`` is gate-relevant. It
  must be pinned in ``GATE_SCRIPT_FILES`` or explicitly allowlisted; a broad R2
  glob is not enough, so ``gate-scripts-extra`` fails.
* ``scripts/ops/`` holds authority-bearing operator tools and is explicitly
  pinned; ``tools/`` holds read-only dev/evidence helpers.
* Policy material is R2 but pinned. A policy edit moves ``root/gates.lock``
  (C0), so the file that defines the risk tiers cannot be changed without root
  approval; a new policy file must be pinned or allowlisted.
"""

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

from change_harness.policy import classify, load_policy

REPO = repo_root()
SCRIPT = REPO / "scripts" / "check_trust_policy.py"
POLICY = REPO / "policies" / "change-harness.policy.json"
CASES = REPO / "policies" / "parity" / "cases.json"
GIT = ("git", "-c", "core.autocrlf=false")
TOOL_PATTERNS = ("tools/*.py", "tools/**/*.py")
OPS_PATTERNS = ("scripts/ops/*.py", "scripts/ops/**/*.py")


def load_gate_module():
    spec = importlib.util.spec_from_file_location("check_trust_policy_gate_scope", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def git_init(root: Path) -> None:
    subprocess.run([*GIT, "init", "-q"], cwd=root, check=True)


def track(root: Path, relative: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("print('tool')\n", encoding="utf-8")
    subprocess.run([*GIT, "-C", str(root), "add", "--", relative], check=True)


class ToolsGateScopeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_gate_module()
        self.policy = load_policy(POLICY)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        git_init(self.root)

    def extras(
        self,
        allowlist: tuple[str, ...] | None = None,
    ) -> list[str]:
        if allowlist is None:
            allowlist = self.module.GATE_SCRIPT_FILES + self.module.GATE_R2_ALLOWLIST + self.module.GATE_UNPINNED_DEV
        return self.module.extra_gate_files(
            self.root,
            self.module.GATE_SCRIPT_PATTERNS,
            allowlist,
        )

    def test_tools_patterns_cover_flat_and_nested_files(self) -> None:
        patterns = set(self.module.GATE_SCRIPT_PATTERNS)
        for pattern in TOOL_PATTERNS:
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)
        for extension in (".sh", ".mjs", ".js", ".ts", ".ps1"):
            for pattern in (f"tools/*{extension}", f"tools/**/*{extension}"):
                with self.subTest(pattern=pattern):
                    self.assertIn(pattern, patterns)
        for pattern in ("tools/*", "tools/**/*"):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)

    def test_ops_patterns_cover_flat_and_nested_files(self) -> None:
        patterns = set(self.module.GATE_SCRIPT_PATTERNS)
        for pattern in OPS_PATTERNS:
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)
        for extension in (".sh", ".mjs", ".js", ".ts", ".ps1", ".py"):
            for pattern in (
                f"scripts/ops/*{extension}",
                f"scripts/ops/**/*{extension}",
            ):
                with self.subTest(pattern=pattern):
                    self.assertIn(pattern, patterns)
        for pattern in ("scripts/ops/*", "scripts/ops/**/*"):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, patterns)

    def test_new_tracked_ops_tool_fails_until_listed(self) -> None:
        for relative in (
            "scripts/ops/apply.py",
            "scripts/ops/evil.sh",
            "scripts/ops/evil",
            "scripts/ops/nested/evil.mjs",
        ):
            with self.subTest(relative=relative):
                track(self.root, relative)
                self.assertIn(relative, self.extras())
                self.assertEqual(classify([relative], self.policy)["risk"], "R2")
                listed = self.module.GATE_SCRIPT_FILES + self.module.GATE_R2_ALLOWLIST + (
                    relative,
                )
                self.assertNotIn(relative, self.extras(allowlist=listed))

    def test_ordinary_ops_data_and_docs_are_not_flagged(self) -> None:
        for relative in (
            "scripts/ops/README.md",
            "scripts/ops/data.json",
            "scripts/ops/nested/NOTES.md",
        ):
            with self.subTest(relative=relative):
                track(self.root, relative)
        self.assertEqual(self.extras(), [])

    def test_new_tracked_tool_fails_until_listed(self) -> None:
        track(self.root, "tools/foo.py")
        self.assertIn("tools/foo.py", self.extras())
        # R2 classification is not enough: the pin or the explicit allowlist is
        # the control, so a broad tools/** glob does not accept a new file.
        self.assertEqual(classify(["tools/foo.py"], self.policy)["risk"], "R2")

        listed = self.module.GATE_SCRIPT_FILES + self.module.GATE_R2_ALLOWLIST + (
            "tools/foo.py",
        )
        self.assertNotIn("tools/foo.py", self.extras(allowlist=listed))

    def test_new_non_python_tools_fail_until_listed(self) -> None:
        for relative in ("tools/evil.sh", "tools/evil.mjs", "tools/evil.rb", "tools/evil.wasm", "tools/evil"):
            with self.subTest(relative=relative):
                track(self.root, relative)
                self.assertIn(relative, self.extras())
                self.assertEqual(classify([relative], self.policy)["risk"], "R2")

                listed = self.module.GATE_SCRIPT_FILES + self.module.GATE_R2_ALLOWLIST + (
                    relative,
                )
                self.assertNotIn(relative, self.extras(allowlist=listed))

    def test_new_policy_file_fails_until_listed(self) -> None:
        track(self.root, "policies/new.policy.json")
        self.assertIn("policies/new.policy.json", self.extras())
        self.assertEqual(classify(["policies/new.policy.json"], self.policy)["risk"], "R2")
        listed = self.module.GATE_SCRIPT_FILES + self.module.GATE_R2_ALLOWLIST + (
            "policies/new.policy.json",
        )
        self.assertNotIn("policies/new.policy.json", self.extras(allowlist=listed))

    def test_ordinary_tools_data_and_docs_are_not_flagged(self) -> None:
        for relative in ("tools/README.md", "tools/data.json", "tools/nested/NOTES.md"):
            with self.subTest(relative=relative):
                track(self.root, relative)
        self.assertEqual(self.extras(), [])

    def test_new_nested_tracked_tool_fails_until_listed(self) -> None:
        track(self.root, "tools/pkg/bar.py")
        self.assertIn("tools/pkg/bar.py", self.extras())
        listed = self.module.GATE_SCRIPT_FILES + self.module.GATE_R2_ALLOWLIST + (
            "tools/pkg/bar.py",
        )
        self.assertNotIn("tools/pkg/bar.py", self.extras(allowlist=listed))

    def test_untracked_tool_is_not_gate_relevant(self) -> None:
        path = self.root / "tools" / "scratch.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("print('scratch')\n", encoding="utf-8")
        self.assertEqual(self.extras(), [])

    def test_every_tracked_tool_is_listed(self) -> None:
        tracked = self.module._tracked_files(REPO, TOOL_PATTERNS + OPS_PATTERNS)
        self.assertIsNotNone(tracked)
        assert tracked is not None
        listed = set(self.module.GATE_SCRIPT_FILES) | set(self.module.GATE_R2_ALLOWLIST) | set(self.module.GATE_UNPINNED_DEV)
        self.assertTrue(tracked, "no tracked tools/*.py or scripts/ops/*.py files were found")
        for relative in sorted(tracked):
            with self.subTest(relative=relative):
                self.assertIn(relative, listed)

    def test_services_and_templates_are_not_gate_pins(self) -> None:
        pins = set(self.module.GATE_SCRIPT_FILES)
        patterns = set(self.module.GATE_SCRIPT_PATTERNS)
        self.assertFalse({p for p in pins if p.startswith(("services/", "templates/"))})
        self.assertNotIn("services/**/*", patterns)
        self.assertNotIn("templates/**/*", patterns)

    def test_every_tracked_ops_script_is_pinned(self) -> None:
        tracked = self.module._tracked_files(REPO, OPS_PATTERNS)
        self.assertIsNotNone(tracked)
        assert tracked is not None
        self.assertTrue(tracked, "no tracked scripts/ops/*.py files were found")
        pins = set(self.module.GATE_SCRIPT_FILES)
        for relative in sorted(tracked):
            with self.subTest(relative=relative):
                self.assertIn(relative, pins)

    def test_authority_tools_do_not_live_in_tools(self) -> None:
        moved = (
            "build_action_bundle.py",
            "merge_pr.py",
            "opa_bundle.py",
            "public_action.py",
            "public_release.py",
            "ruleset_apply.py",
            "github_ruleset_adapter.py",
            "pptforge_kit.py",
            "pptforge_activate.py",
            "gh_aw/attest.py",
            "r1/agent_keygen.py",
            "r1/node_keys.py",
            "r1/sign_registry.py",
        )
        for relative in moved:
            with self.subTest(relative=relative):
                self.assertFalse((REPO / "tools" / relative).exists(), relative)
                self.assertTrue((REPO / "scripts" / "ops" / relative).is_file(), relative)

    def test_repository_has_no_unlisted_gate_files(self) -> None:
        self.assertEqual(
            self.module.extra_gate_files(
                REPO,
                self.module.GATE_SCRIPT_PATTERNS,
                self.module.GATE_SCRIPT_FILES + self.module.GATE_R2_ALLOWLIST + self.module.GATE_UNPINNED_DEV,
            ),
            [],
        )


class PolicyIsC0MirrorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_gate_module()

    @staticmethod
    def _policy(**fields: object) -> dict:
        policy: dict[str, object] = {
            "c0": [],
            "r3": [],
            "r2": [],
            "r1": [],
            "r0": [],
            "default_risk": "R0",
        }
        policy.update(fields)
        return policy

    def test_source_paths_risk_is_mirrored(self) -> None:
        policy = self._policy(source_paths=["src/**"], source_risk="C0")
        self.assertTrue(self.module.policy_is_c0("src/app.py", policy))
        policy["source_risk"] = "R2"
        self.assertFalse(self.module.policy_is_c0("src/app.py", policy))

    def test_test_paths_risk_is_mirrored(self) -> None:
        policy = self._policy(test_paths=["tests/**"], test_risk="C0")
        self.assertTrue(self.module.policy_is_c0("tests/test_x.py", policy))
        policy["test_risk"] = "R1"
        self.assertFalse(self.module.policy_is_c0("tests/test_x.py", policy))

    def test_protected_and_truth_paths_are_c0(self) -> None:
        policy = self._policy(
            protected_paths=["root/**"],
            truth_paths=["spec/**"],
        )
        self.assertTrue(self.module.policy_is_c0("root/trust-policy.json", policy))
        self.assertTrue(self.module.policy_is_c0("spec/schema.json", policy))

    def test_unmirrored_stages_fail_closed(self) -> None:
        overrides = self._policy(
            r2=["tools/**"],
            risk_overrides={"tools/evil": "R0"},
        )
        self.assertTrue(self.module.policy_is_c0("tools/evil", overrides))

        packages = self._policy(
            r2=["packages/**"],
            packages={"roots": ["packages"]},
        )
        self.assertTrue(self.module.policy_is_c0("packages/pkg/app.py", packages))

    def test_real_policy_keeps_policy_file_non_c0_but_pinned(self) -> None:
        policy = load_policy(POLICY)
        relative = "policies/change-harness.policy.json"
        self.assertFalse(self.module.policy_is_c0(relative, policy))
        self.assertIn(relative, self.module.GATE_SCRIPT_FILES)
        self.assertFalse(self.module.policy_is_c0("src/change_harness/forge.py", policy))
        self.assertFalse(self.module.policy_is_c0("tests/test_policy_parity.py", policy))


class PolicyPinTests(unittest.TestCase):
    def setUp(self) -> None:
        self.policy = load_policy(POLICY)
        self.module = load_gate_module()

    def test_policy_file_is_r2_and_pinned(self) -> None:
        relative = "policies/change-harness.policy.json"
        decision = classify([relative], self.policy)
        self.assertEqual(decision["risk"], "R2")
        self.assertFalse(decision["c0"])
        self.assertEqual(decision["matched_paths"], [relative])
        self.assertFalse(self.module.policy_is_c0(relative, self.policy))
        self.assertIn(relative, self.module.GATE_SCRIPT_FILES)

    def test_all_policy_material_is_r2_and_pinned(self) -> None:
        for relative in (
            "policies/change-harness.policy.json",
            "policies/universal.policy.json",
            "policies/default.policy.json",
            "policies/parity/cases.json",
            "policies/parity/policy.rego",
        ):
            with self.subTest(relative=relative):
                decision = classify([relative], self.policy)
                self.assertEqual(decision["risk"], "R2")
                self.assertFalse(decision["c0"])
                self.assertEqual(decision["matched_paths"], [relative])
                self.assertIn(relative, self.module.GATE_SCRIPT_FILES)

    def test_policies_glob_is_r2_not_c0(self) -> None:
        self.assertIn("policies/**", self.policy["r2"])
        self.assertNotIn("policies/**", self.policy["c0"])

    def test_parity_corpus_has_an_r2_case_for_the_policy_file(self) -> None:
        corpus = json.loads(CASES.read_text(encoding="utf-8-sig"))
        cases = [
            case
            for case in corpus["cases"]
            if "policies/change-harness.policy.json" in case["paths"]
        ]
        self.assertTrue(cases, "the parity corpus does not exercise the policy file")
        self.assertTrue(
            any(
                case["expected"]["risk"] == "R2" and not case["expected"]["c0"]
                for case in cases
            ),
            "no corpus case expects the policy file to be R2",
        )


if __name__ == "__main__":
    unittest.main()
