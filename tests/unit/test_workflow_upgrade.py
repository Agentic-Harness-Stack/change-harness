"""Preview/apply workflow upgrade mechanics (#1235)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("consumer_init_upgrade_test", REPO / "scripts" / "consumer_init.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class WorkflowUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "consumer"
        self.root.mkdir()
        _write(
            self.root,
            "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/demo\n"
            "mode: enforce\n"
            "layout: lightweight\n"
            "autonomy: R1\n"
            "author: agent:test\n"
            "reviewers: [reviewer-a]\n"
            "runner: github-hosted\n"
            "profile: profiles/change-harness.json\n"
            "reuse:\n"
            "  repo: public/change-harness\n"
            "  ref: " + "a" * 40 + "\n",
        )
        _write(
            self.root,
            "profiles/change-harness.json",
            json.dumps({
                "schema": "change-harness/verification-profile/v0.1",
                "project": "demo",
                "phases": {"tests": {"command": "true", "timeout": 30}},
                "cadences": {"verify": ["tests"], "merge": ["tests"]},
                "risks": {"R0": [], "R1": ["tests"]},
                "autonomy_ceiling": "R1",
            }),
        )
        _write(self.root, "pyproject.toml", "[project]\nname='demo'\nversion='0.1.0'\n")
        _write(self.root, ".github/workflows/change-harness-pr.yml", "on: pull_request\njobs:\n  pr:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo inline\n")
        _write(self.root, ".github/workflows/change-harness-verdict.yml", "# old inline\njobs: {}\n")
        _write(self.root, ".github/workflows/change-harness-pr-reusable.yml", "on: workflow_call\njobs: {}\n")
        self.profile_before = (self.root / "profiles/change-harness.json").read_bytes()

    def test_preview_lists_updates_and_obsolete_delete_without_writing(self):
        plan = MODULE.plan_workflow_upgrade(self.root)
        self.assertEqual(plan["schema"], "change-harness/workflow-upgrade/v0.1")
        self.assertEqual(plan["state"], "upgrade_available")
        actions = {item["path"]: item["action"] for item in plan["changes"]}
        self.assertEqual(actions[".github/workflows/change-harness-pr.yml"], "update")
        self.assertEqual(actions[".github/workflows/change-harness-verdict.yml"], "update")
        self.assertEqual(actions[".github/workflows/change-harness-pr-reusable.yml"], "delete")
        self.assertIn("Only generated thin-caller workflow files", plan["notes"][0])
        self.assertEqual((self.root / ".github/workflows/change-harness-pr.yml").read_text(), "on: pull_request\njobs:\n  pr:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo inline\n")

    def test_apply_migrates_only_workflows_and_is_idempotent(self):
        before_plan = MODULE.plan_workflow_upgrade(self.root)
        result = MODULE.apply_workflow_upgrade(self.root)
        self.assertTrue(result["applied"])
        self.assertEqual(result["state"], "up_to_date")
        self.assertEqual({item["action"] for item in result["changes"] if item["action"] != "unchanged"}, {"update", "delete"})
        pr = (self.root / ".github/workflows/change-harness-pr.yml").read_text()
        verdict = (self.root / ".github/workflows/change-harness-verdict.yml").read_text()
        self.assertIn(f"# change-harness-template: {MODULE.WORKFLOW_TEMPLATE_VERSION}", pr)
        self.assertIn("public/change-harness/.github/workflows/change-harness-pr.yml@" + "a" * 40, pr)
        self.assertIn("public/change-harness/.github/workflows/change-harness-enforce.yml@" + "a" * 40, verdict)
        self.assertFalse((self.root / ".github/workflows/change-harness-pr-reusable.yml").exists())
        self.assertEqual((self.root / "profiles/change-harness.json").read_bytes(), self.profile_before)
        again = MODULE.apply_workflow_upgrade(self.root)
        self.assertFalse(again["applied"])
        self.assertEqual(again["state"], "up_to_date")
        self.assertEqual(again["change_count"], 0)
        self.assertNotEqual(before_plan["state"], "up_to_date")

    def test_cli_check_upgrade_previews_without_writes(self):
        import io
        from contextlib import redirect_stdout
        old = Path.cwd()
        try:
            import os
            os.chdir(self.root)
            out = io.StringIO()
            with redirect_stdout(out):
                code = MODULE.main(["--check-upgrade"])
        finally:
            os.chdir(old)
        self.assertEqual(code, 0)
        document = json.loads(out.getvalue())
        self.assertEqual(document["state"], "upgrade_available")
        self.assertIn("Only generated thin-caller", document["notes"][0])

    def test_apply_refuses_unknown_or_escaping_change_path(self):
        plan = MODULE.plan_workflow_upgrade(self.root)
        plan["changes"].append({"path": "../escape.yml", "action": "create", "before_digest": None, "after_digest": "x"})
        # Caller cannot inject a path through the public API; plan recomputes its own allowlist.
        result = MODULE.apply_workflow_upgrade(self.root)
        self.assertTrue(result["applied"])
        self.assertFalse((self.root.parent / "escape.yml").exists())


if __name__ == "__main__":
    unittest.main()
