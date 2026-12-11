from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
TOOL = REPO / "tests" / "contract" / "authority" / "c0_effective_map.py"


def _load_tool():
    spec = importlib.util.spec_from_file_location("_c0_effective_test", TOOL)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {TOOL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EffectiveC0MapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tool = _load_tool()
        cls.report = cls.tool.build_map(REPO)
        cls.effective = set(cls.report["effective_paths"])

    def test_schema_and_check(self) -> None:
        self.assertEqual(self.report["summary"]["schema"], "change-harness/c0-effective/v0.1")
        self.assertEqual(self.tool.check(self.report), [])
        self.assertGreater(self.report["summary"]["tracked_files"], 0)
        self.assertGreater(self.report["summary"]["effective_c0"], 0)

    def test_root_and_pinned_gate_are_covered(self) -> None:
        paths = {item["path"] for item in self.report["hidden_c0"]}
        # Hidden C0 is the important view: policy says R2/R3 but another
        # mechanism makes the path effective C0.
        for path in (
            "policies/change-harness.policy.json",
            "src/change_harness/verification/verify.py",
            "scripts/check_trust_policy.py",
            "gate/github/check_run.mjs",
            "Makefile",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)

    def test_product_and_consumer_paths_are_not_effective_c0(self) -> None:
        for path in (
            "services/control-plane/README.md",
            "deploy/control-plane/Dockerfile",
            "templates/hosts/github/base-ref.yml",
            "examples/community/workbuddy/workbuddy_bridge.py",
            "docs/adr/README.md",
        ):
            with self.subTest(path=path):
                self.assertNotIn(path, self.effective)

    def test_split_analysis_exposes_phase_two_targets(self) -> None:
        self.assertGreater(self.report["summary"]["pin_coupled_r2"], 0)
        self.assertGreater(self.report["summary"]["protected_r2"], 0)
        self.assertGreater(self.report["summary"]["universal_only"], 0)
        self.assertIn(
            "policies/change-harness.policy.json",
            self.report["pin_coupled_r2"],
        )
        self.assertIn(".github/CODEOWNERS", self.report["protected_r2"])
        self.assertIn(
            "src/change_harness/admission.py",
            self.report["universal_only"],
        )

    def test_no_pin_registration_gaps(self) -> None:
        self.assertEqual(self.report["pin_gaps"], [])
        self.assertEqual(self.report["missing_pins"], [])

    def test_closure_watch_list_is_reported(self) -> None:
        # This is a visibility check, not a claim that the closure is complete.
        self.assertIsInstance(self.report["unpinned_hooks"], list)
        self.assertIsInstance(self.report["default_c0"], list)


if __name__ == "__main__":
    unittest.main()
