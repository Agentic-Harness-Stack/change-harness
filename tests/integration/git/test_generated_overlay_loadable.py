"""Test that the generated overlay can actually be loaded, not just parsed.

The previous test asserted the literal `extends` string, which is exactly the kind
of assertion that passes while the file is unusable. Load it through the real
policy loader, exactly as the builder does.
"""

from __future__ import annotations

try:
    from tests.paths import TESTS_ROOT
except ImportError:
    from paths import TESTS_ROOT

import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

HERE = TESTS_ROOT


def _load_sibling(name: str):
    spec = importlib.util.spec_from_file_location(name, next(TESTS_ROOT.rglob(f"{name}.py")))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


base = _load_sibling("test_consumer_init")


class GeneratedOverlayIsLoadableTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        base.build_fixture(self.root)
        result = base.run(
            self.root, "--repo", "owner/doc-harness", "--mode", "shadow",
            "--autonomy", "R0", "--author", "agent-a",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.overlay = self.root / base.consumer_init.POLICY_OVERLAY_FILE

    def test_overlay_exists(self) -> None:
        self.assertTrue(self.overlay.is_file(), self.overlay)

    def test_overlay_loads_without_a_cycle(self) -> None:
        """The bug: `extends` naming this file's own path made it extend itself."""
        from change_harness.policy import load_policy

        policy = load_policy(self.overlay)
        self.assertEqual(policy["profile"], "doc-harness")

    def test_overlay_inherits_the_floor_classification(self) -> None:
        """Loading is not enough - the result must carry the floor's rules."""
        from change_harness.policy import classify, load_policy

        policy = load_policy(self.overlay)
        # An unknown path must still fail closed, which only holds if the floor
        # was actually merged in.
        self.assertEqual(classify(["unknown/area/file.xyz"], policy)["risk"], "C0")
        # And a universal C0 path must stay C0.
        self.assertEqual(classify([".github/workflows/ci.yml"], policy)["risk"], "C0")

    def test_overlay_does_not_loosen_anything(self) -> None:
        from change_harness.policy import load_policy

        policy = load_policy(self.overlay)
        self.assertEqual(policy["default_risk"], "C0")
        self.assertEqual(json.loads(self.overlay.read_text(encoding="utf-8"))["demotions"], [])


if __name__ == "__main__":
    unittest.main()
