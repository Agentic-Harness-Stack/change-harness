"""Pin the two properties this change exists for, as behaviour tests.

1. Bootstrap writes the policy overlay the approval builder needs - the gap that
   blocked a consumer from producing a C0 approval at all.
2. A second bootstrap is byte-identical. The first attempt broke this by letting
   detection read `policies/` off the disk, so run 2 added it to `truth_paths` and
   the yaml no longer matched.

The fixture helpers live in `test_consumer_init`, which loads the script by path
rather than as a package module, so reuse its helpers through the same loader
instead of importing it by name (a top-level import fails under discover).
"""

from __future__ import annotations

try:
    from tests.paths import TESTS_ROOT
except ImportError:
    from paths import TESTS_ROOT

import importlib.util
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


class PolicyOverlayBootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        base.build_fixture(self.root)

    def init(self, *extra: str):
        return base.run(
            self.root, "--repo", "owner/doc-harness", "--mode", "shadow",
            "--autonomy", "R0", "--author", "agent-a", *extra,
        )

    def test_bootstrap_writes_the_policy_the_builder_reads(self) -> None:
        result = self.init()
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = {entry["path"]: entry for entry in json.loads(result.stdout)["files"]}
        self.assertIn("policies/consumer.policy.json", plan)

        document = json.loads(
            (self.root / "policies" / "consumer.policy.json").read_text(
                encoding="utf-8"
            )
        )
        # Extends the floor by name, like the shipped example extends "default":
        # a path resolves inside this file's own directory (a cycle) or names a
        # location that does not exist on the consumer's runner.
        self.assertEqual(document["extends"], "universal")
        self.assertEqual(document["schema"], "change-harness/policy-overlay/v0.1")
        # Nothing loosened by default; a consumer that needs it says so, per ADR 0014.
        self.assertEqual(document["demotions"], [])

    def test_second_run_does_not_add_policies_to_truth_paths(self) -> None:
        """The regression: the generated policy changed the next run's own output."""
        first = self.init("--reviewers", "A,B")
        self.assertEqual(first.returncode, 0, first.stderr)
        config = (self.root / "change-harness.yaml").read_text(encoding="utf-8")

        second = self.init("--reviewers", "A,B")
        self.assertEqual(second.returncode, 0, second.stderr)
        plan = json.loads(second.stdout)["files"]
        self.assertTrue(
            all(entry["action"] == "unchanged" for entry in plan),
            [entry for entry in plan if entry["action"] != "unchanged"],
        )
        self.assertEqual(
            (self.root / "change-harness.yaml").read_text(encoding="utf-8"), config
        )


if __name__ == "__main__":
    unittest.main()
