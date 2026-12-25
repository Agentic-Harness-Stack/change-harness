from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
import sys

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

REPO = repo_root()
if str(REPO / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO / "scripts"))
import consumer_init  # noqa: E402
from change_harness.policy import classify, load_policy  # noqa: E402


class ConsumerC0ScopeTests(unittest.TestCase):
    def test_universal_floor_keeps_workflows_c0_and_other_github_metadata_r2(self) -> None:
        policy = load_policy(REPO / "policies" / "universal.policy.json")
        expected = {
            ".github/workflows/ci.yml": "C0",
            ".github/dependabot.yml": "R2",
            ".github/pull_request_template.md": "R2",
            ".github/CODEOWNERS": "R2",
            "unclassified/asset.bin": "C0",
            "root/trustees.yaml": "C0",
            "spec/admission.yaml.md": "C0",
        }
        for path, risk in expected.items():
            with self.subTest(path=path):
                self.assertEqual(classify([path], policy)["risk"], risk)

    def test_consumer_init_overlay_classifies_ordinary_project_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "consumer.policy.json"
            path.write_text(consumer_init.render_policy_overlay("owner/example"), encoding="utf-8")
            policy = load_policy(path)
            expected = {
                "src/app/main.py": "R2",
                "scripts/check.py": "R2",
                "profiles/r2.json": "R2",
                "pyproject.toml": "R2",
                "Makefile": "R2",
                ".change-harness/reviewer-plan.json": "R1",
                "tests/test_app.py": "R1",
                "docs/guide.md": "R0",
                ".github/workflows/ci.yml": "C0",
                ".github/dependabot.yml": "R2",
                ".github/pull_request_template.md": "R2",
                ".github/CODEOWNERS": "R2",
                "unclassified/asset.bin": "C0",
            }
            for path_name, risk in expected.items():
                with self.subTest(path=path_name):
                    self.assertEqual(classify([path_name], policy)["risk"], risk)

    def test_setup_policy_overlay_uses_generic_src_scope(self) -> None:
        from change_harness import setup

        policy = setup._policy_plan({"repo": "owner/example"})
        self.assertEqual(policy["risk_overrides"]["src/**"], "R2")
        self.assertNotIn("src/pptforge/**", policy["risk_overrides"])
        self.assertEqual(policy["default_risk"], "C0")


if __name__ == "__main__":
    unittest.main()
