"""Read-only workflow template drift detection."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from change_harness.local_ui import detection


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class WorkflowDriftTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_host_reusable_workflows_are_not_marked_stale(self):
        _write(self.root, ".github/workflows/change-harness-pr.yml", "on:\n  workflow_call:\njobs:\n  preflight:\n    runs-on: ubuntu-latest\n")
        result = detection._workflow_drift(self.root)
        self.assertEqual(result["state"], "host")
        self.assertEqual(result["next_action"], "none")
        self.assertEqual(result["findings"], [])

    def test_absent_and_current_thin_callers(self):
        self.assertEqual(detection._workflow_drift(self.root)["state"], "absent")
        marker = f"# change-harness-template: {detection.CURRENT_WORKFLOW_TEMPLATE_VERSION}\n"
        _write(self.root, ".github/workflows/change-harness-pr.yml", marker + "jobs:\n  pr:\n    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-pr.yml@" + "a"*40 + "\n")
        _write(self.root, ".github/workflows/change-harness-verdict.yml", marker + "jobs:\n  enforce:\n    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-enforce.yml@" + "b"*40 + "\n")
        result = detection._workflow_drift(self.root)
        self.assertEqual(result["state"], "current", result)
        self.assertEqual(result["next_action"], "none")
        self.assertEqual(result["observed_template_versions"], [detection.CURRENT_WORKFLOW_TEMPLATE_VERSION])
        self.assertEqual(len(result["pins"]), 2)

    def test_legacy_inline_layout_detected(self):
        _write(self.root, ".github/workflows/change-harness-pr-reusable.yml", "on: workflow_call\njobs: {}\n")
        _write(self.root, ".github/workflows/change-harness-pr.yml", "on: pull_request\njobs:\n  pr:\n    uses: ./.github/workflows/change-harness-pr-reusable.yml\n")
        _write(self.root, ".github/workflows/change-harness-verdict.yml", "jobs:\n  enforce:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo inline\n")
        result = detection._workflow_drift(self.root)
        self.assertEqual(result["state"], "legacy_inline")
        self.assertEqual(result["next_action"], "upgrade_workflows")
        codes = {f["code"] for f in result["findings"]}
        self.assertIn("legacy_obsolete_files", codes)
        self.assertIn("legacy_inline_layout", codes)

    def test_stale_version_unpinned_ref_and_mutable_image_detected(self):
        _write(self.root, ".github/workflows/change-harness-pr.yml", "# change-harness-template: old\njobs:\n  pr:\n    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-pr.yml@main\n")
        _write(self.root, ".github/workflows/change-harness-verdict.yml", "# change-harness-template: old\njobs:\n  enforce:\n    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-enforce.yml@main\n    # ghcr.io/agentic-harness-stack/change-harness:latest\n")
        result = detection._workflow_drift(self.root)
        self.assertEqual(result["state"], "stale")
        codes = {f["code"] for f in result["findings"]}
        self.assertIn("template_version_drift", codes)
        self.assertIn("unpinned_ref", codes)
        self.assertIn("mutable_image_pin", codes)

    def test_consumer_init_generated_workflows_carry_current_marker(self):
        import importlib.util
        import sys
        script = Path(__file__).resolve().parents[2] / "scripts" / "consumer_init.py"
        spec = importlib.util.spec_from_file_location("consumer_init_marker_test", script)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        assert spec.loader is not None
        spec.loader.exec_module(module)
        args = SimpleNamespace(
            repo="owner/consumer",
            mode="shadow",
            autonomy="R0",
            runner="github-hosted",
            python_extras="",
            external_tests="",
            risk_policy="",
            public_action=True,
            distribution_repo="public/change-harness",
            distribution_ref="a" * 40,
        )
        simple = SimpleNamespace(package_managers=("pip",), python_extras=(), source_paths=("src",))
        for text in (
            module.render_pr_workflow(args, "profiles/x.json", simple),
            module.render_verdict_workflow(args, "profiles/x.json", simple),
        ):
            self.assertIn(f"# change-harness-template: {module.WORKFLOW_TEMPLATE_VERSION}", text)

    def test_doctor_wrapper_adds_warning_for_stale_or_legacy_workflows(self):
        import importlib
        cli_entry = importlib.import_module("change_harness.cli.main")
        _write(self.root, ".github/workflows/change-harness-pr.yml", "# change-harness-template: old\njobs:\n  pr:\n    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-pr.yml@main\n")
        _write(self.root, ".github/workflows/change-harness-verdict.yml", "# change-harness-template: old\njobs:\n  enforce:\n    uses: Agentic-Harness-Stack/change-harness/.github/workflows/change-harness-enforce.yml@main\n")
        result = {"status": "PASS", "ok": True, "local_status": "PASS", "remote_status": "SKIP", "counts": {"pass": 1, "warn": 0, "fail": 0}, "checks": []}
        cli_entry._add_workflow_drift_check(result, self.root)
        self.assertEqual(result["status"], "WARN")
        self.assertEqual(result["local_status"], "WARN")
        self.assertEqual(result["counts"]["warn"], 1)
        self.assertTrue(result["ok"])
        self.assertEqual(result["checks"][0]["name"], "workflow-template")
        self.assertIn("consumer_init --check-upgrade", result["checks"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
