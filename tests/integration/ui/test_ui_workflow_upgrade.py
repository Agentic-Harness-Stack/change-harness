"""UI preview/confirm workflow template upgrade action."""

from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import server as ui_server

TOKEN = "ui-workflow-upgrade-test-token"
REPO_SLUG = "acme/demo"
CONFIG = """\
schema: change-harness/consumer/v0.1
repo: acme/demo
mode: enforce
layout: lightweight
autonomy: R1
author: agent:test
reviewers: [reviewer-a]
runner: github-hosted
profile: profiles/change-harness.json
reuse:
  repo: public/change-harness
  ref: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
"""
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "workflow-upgrade-fixture",
    "phases": {"tests": {"command": "true", "timeout": 30}},
    "cadences": {"verify": ["tests"], "merge": ["tests"]},
    "risks": {"R0": [], "R1": ["tests"]},
    "autonomy_ceiling": "R1",
}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class UiWorkflowUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        _write(self.root / "change-harness.yaml", CONFIG)
        _write(self.root / "profiles/change-harness.json", json.dumps(PROFILE))
        _write(self.root / "pyproject.toml", "[project]\nname='demo'\nversion='0.1.0'\n")
        _write(self.root / ".github/workflows/change-harness-pr.yml", "on: pull_request\njobs:\n  pr:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo inline\n")
        _write(self.root / ".github/workflows/change-harness-verdict.yml", "# old inline\njobs: {}\n")
        _write(self.root / ".github/workflows/change-harness-pr-reusable.yml", "on: workflow_call\njobs: {}\n")
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=base / "workspace.json",
            identity_state_dir=base / "state",
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        self.entry = self.server.workspace.entries()[0]
        self.path = f"/api/v1/repos/{self.entry.repo_id}/actions/workflow-upgrade"

    def _stop(self):
        self.server.shutdown()
        self.thread.join(timeout=3)

    def _post(self, body):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        payload = json.dumps(body).encode()
        connection.request(
            "POST",
            self.path,
            body=payload,
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Content-Type": "application/json",
                "Origin": f"http://127.0.0.1:{self.port}",
            },
        )
        response = connection.getresponse()
        data = json.loads(response.read())
        connection.close()
        return response.status, data

    def test_preview_confirm_only_changes_workflows_and_is_idempotent(self):
        status, preview = self._post({"preview": True})
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["schema"], "change-harness/workflow-upgrade/v0.1")
        self.assertEqual(preview["state"], "upgrade_available")
        actions = {item["path"]: item["action"] for item in preview["changes"]}
        self.assertEqual(actions[".github/workflows/change-harness-pr.yml"], "update")
        self.assertEqual(actions[".github/workflows/change-harness-pr-reusable.yml"], "delete")
        self.assertIn("preview_token", preview)
        self.assertTrue((self.root / ".github/workflows/change-harness-pr-reusable.yml").exists())
        status, applied = self._post({"preview": False, "preview_token": preview["preview_token"]})
        self.assertEqual(status, 200, applied)
        self.assertTrue(applied["applied"])
        self.assertEqual(applied["state"], "up_to_date")
        pr_text = (self.root / ".github/workflows/change-harness-pr.yml").read_text()
        self.assertIn("# change-harness-template:", pr_text)
        self.assertFalse((self.root / ".github/workflows/change-harness-pr-reusable.yml").exists())
        status, again = self._post({"preview": False, "preview_token": preview["preview_token"]})
        self.assertEqual(status, 400)
        self.assertEqual(again["error"]["code"], "ui.action.preview_invalid")

    def test_frontend_wires_workflow_upgrade_preview_action(self):
        script = (Path(__file__).resolve().parents[3] / "src/change_harness/local_ui/assets/app.js").read_text()
        for needle in ("previewWorkflowUpgrade", "openWorkflowUpgradePreviewDrawer", "confirmWorkflowUpgrade", "/actions/workflow-upgrade", "workflow-upgrade-preview", "workflow-upgrade-confirm"):
            self.assertIn(needle, script)

    def test_rejects_secret_fields_and_non_sha_ref(self):
        status, document = self._post({"preview": True, "private_key": "x"})
        self.assertEqual(status, 400)
        self.assertNotIn("x", json.dumps(document))
        status, document = self._post({"preview": True, "ref": "main"})
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.workflow_upgrade.invalid_ref")


if __name__ == "__main__":
    unittest.main()
