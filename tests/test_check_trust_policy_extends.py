"""The gate must treat gate/**, root/** and spec/** as C0 - and actually refuse.

`scripts/check_trust_policy.py` reads the change policy as raw JSON. The repo
policy deliberately declares no C0 entries (#497 / ADR 0004) so routine
gate/root/spec edits stay convenient. Two things still have to hold:

1. The floor paths must classify as C0 anyway, because the script re-adds the
   floor itself instead of trusting the policy to carry it.
2. A new gate-critical file must fail the check rather than pass it.

Both tests below are written from the outside: they assert the outcome a
reviewer cares about (is this path C0? does the gate reject it?), not which
internal helper produced it.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_trust_policy.py"

UNIVERSAL_C0_PATHS = (
    # The enforcement core: the code that computes a verdict. A wrong edit here
    # stays green, because the tests use this code to judge everything else.
    "src/change_harness/verify.py",
    "src/change_harness/permit.py",
    "src/change_harness/admission.py",
    "src/change_harness/signature.py",
    "src/change_harness/receipt.py",
    "src/change_harness/attestation.py",
    "src/change_harness/policy.py",
    "src/change_harness/registry.py",
    "src/change_harness/merge_queue.py",
    "src/change_harness/test_manifest.py",
    "scripts/check_plan.py",
)
# Guarded by live_pins / check_trust_policy / test_schemas: a wrong edit goes red,
# so they do not also need a signature.
CHECKED_PATHS = (
    "gate/github/merge_pr.mjs",
    "root/trust-policy.json",
    "root/self-hosted.json",
    ".github/workflows/ci.yml",
    "spec/v0.1/receipt.schema.json",
)
ORDINARY_PATHS = ("README.md", "docs/design/x.md", "tests/test_x.py")


def load_module():
    spec = importlib.util.spec_from_file_location("check_trust_policy_extends_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


class ShippedPolicyKeepsTheFloorTest(unittest.TestCase):
    """What the script actually uses to classify must keep the universal C0."""

    def setUp(self) -> None:
        self.module = load_module()
        # The same entry point main() uses, so the test cannot pass on a helper
        # that main() forgot to call.
        self.policy = json.loads(
            (REPO / "policies/change-harness.policy.json").read_text(encoding="utf-8-sig")
        )

    def test_shipped_policy_itself_has_no_c0(self) -> None:
        # The convenience design is kept: the floor lives in the script, not in
        # a policy the next routine change has to edit.
        self.assertEqual(self.policy.get("c0"), [])

    def test_floor_paths_are_c0(self) -> None:
        for path in UNIVERSAL_C0_PATHS:
            with self.subTest(path=path):
                self.assertTrue(
                    self.module.policy_is_c0(path, self.policy),
                    f"{path} is on the universal floor but is not C0",
                )

    def test_ordinary_paths_are_not_c0(self) -> None:
        for path in ORDINARY_PATHS:
            with self.subTest(path=path):
                self.assertFalse(
                    self.module.policy_is_c0(path, self.policy),
                    f"{path} is ordinary work but was classified C0",
                )

    def test_checked_directories_do_not_need_a_signature(self) -> None:
        # Convenience is deliberate: these trees are guarded by live_pins,
        # check_trust_policy and test_schemas. Making them C0 too would block
        # routine changes for no safety gain.
        for path in CHECKED_PATHS:
            with self.subTest(path=path):
                self.assertFalse(
                    self.module.policy_is_c0(path, self.policy),
                    f"{path} needs no signature - the checks guard it",
                )


class NewGateFileIsRefusedTest(unittest.TestCase):
    """A planted, unpinned gate file must make the gate fail - not sail through."""

    def run_gate(self, root: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--root-dir",
                str(root),
                "--policy",
                str(root / "root/trust-policy.json"),
                "--gates",
                str(root / "root/gates.lock"),
                "--trustees",
                str(root / "root/trustees.yaml"),
                "--evidence-pub",
                str(root / "root/trusted-evidence.pub"),
                "--permit-pub",
                str(root / "root/trusted-permit.pub"),
            ],
            capture_output=True,
            text=True,
        )

    def build_tree(self, root: Path) -> None:
        module = load_module()
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
        for relative in ("root", "spec/v0.1", "policies"):
            shutil.copytree(REPO / relative, root / relative, ignore=ignore)
        for relative in (
            module.GATE_SCRIPT_FILES + module.GATE_R2_ALLOWLIST + module.GATE_WORKFLOW_FILES
        ):
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / relative, target)

    def test_planted_gate_file_fails_the_check(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="ctp-backdoor-"))
        self.addCleanup(shutil.rmtree, root, True)
        self.build_tree(root)
        planted = root / "gate/github/backdoor.mjs"
        planted.parent.mkdir(parents=True, exist_ok=True)
        planted.write_text("/* planted: not pinned, not allowlisted */\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)

        result = self.run_gate(root)

        self.assertEqual(
            result.returncode,
            1,
            "a new unpinned gate file passed the trust-policy check; "
            f"stdout={result.stdout!r} stderr={result.stderr!r}",
        )
        self.assertIn("gate-scripts-extra", result.stderr)

    def test_clean_tree_still_passes(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="ctp-clean-"))
        self.addCleanup(shutil.rmtree, root, True)
        self.build_tree(root)
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)

        result = self.run_gate(root)

        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
