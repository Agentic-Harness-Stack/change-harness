from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from change_harness import cli
from change_harness.demo import run_demo


class DemoTests(unittest.TestCase):
    def test_demo_creates_secret_free_policy_and_reviewer_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = run_demo(tmp)
            root = Path(tmp)
            self.assertTrue(result["ok"])
            self.assertTrue((root / "policies" / "consumer.policy.json").is_file())
            self.assertTrue((root / ".change-harness" / "reviewer-plan.json").is_file())
            self.assertTrue((root / "README.md").is_file())
            body = (root / "policies" / "consumer.policy.json").read_text(
                encoding="utf-8"
            )
            self.assertIn("risk_ceiling", body)
            self.assertNotIn("PRIVATE KEY", body)
            self.assertNotIn("token", body.lower())

    def test_cli_demo_returns_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(["demo", "--root", tmp])
            self.assertEqual(code, 0)
            document = json.loads(out.getvalue())
            self.assertEqual(document["schema"], "change-harness/demo/v0.1")


if __name__ == "__main__":
    unittest.main()
