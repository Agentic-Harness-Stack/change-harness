from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import subprocess
import unittest
from pathlib import Path

REPO = repo_root()
MAKEFILE = REPO / "Makefile"


class PromotionCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = MAKEFILE.read_text(encoding="utf-8")

    def test_promotion_target_runs_the_local_gate(self) -> None:
        for token in (
            "promotion-check:",
            "tools/integration_readiness.py --root . --fail-on-p0",
            "tools/live_pins.py --root .",
            "upstream/upstream_check.py",
            "scripts/check_workflow_boundaries.py --root .",
            "tools/check_trust_policy.py",
            "tools/check_docs_integrity.py --root .",
            "tools/check_encoding.py --root .",
            "scripts/check_plan.py",
        ):
            self.assertIn(token, self.text)

    def test_dry_run_is_read_only(self) -> None:
        completed = subprocess.run(
            ["make", "-n", "promotion-check"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        combined = completed.stdout + completed.stderr
        for forbidden in ("git push", "git commit", "rm -rf"):
            self.assertNotIn(forbidden, combined)


class PromotionCheckWorkflowTests(unittest.TestCase):
    def test_ci_runs_the_promotion_gate(self) -> None:
        ci = (REPO / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("promotion-check:", ci)
        self.assertIn("run: make promotion-check", ci)


if __name__ == "__main__":
    unittest.main()
