from __future__ import annotations

import json
import unittest

if __package__ and __package__.split(".")[0] == "tests":
    from tests.paths import repo_root
else:  # `python -m unittest discover -s tests` imports from tests/ directly.
    from paths import repo_root

ROOT = repo_root()
CI = ROOT / ".github" / "workflows" / "ci.yml"
PACKAGE = ROOT / "gate" / "github" / "package.json"


class NodeGateWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ci = CI.read_text(encoding="utf-8")
        self.package = json.loads(PACKAGE.read_text(encoding="utf-8"))

    def test_node_tests_run_in_ci_with_a_pinned_toolchain(self) -> None:
        self.assertIn("node-gate:", self.ci)
        self.assertIn(
            "actions/setup-node@8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce",
            self.ci,
        )
        self.assertIn('node-version: "24.13.1"', self.ci)
        self.assertIn("working-directory: gate/github", self.ci)
        self.assertIn("run: npm test", self.ci)

    def test_package_runs_every_test_file(self) -> None:
        script = self.package["scripts"]["test"]
        self.assertIn("tests/merge_pr.test.mjs", script)
        self.assertIn("tests/verify_oidc.test.mjs", script)
        self.assertIn("tests/check_run_direction.test.mjs", script)

    def test_package_has_no_third_party_dependencies(self) -> None:
        self.assertNotIn("dependencies", self.package)
        self.assertNotIn("devDependencies", self.package)


if __name__ == "__main__":
    unittest.main()
