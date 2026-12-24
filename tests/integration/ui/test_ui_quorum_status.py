"""Read-only quorum diagnostics exposed by the local UI."""

from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import server as ui_server

TOKEN = "ui-quorum-status-test-token"
REPO_SLUG = "acme/demo"
CONFIG = """\
schema: change-harness/consumer/v0.1
repo: acme/demo
mode: shadow
layout: lightweight
autonomy: R2
profile: profiles/change-harness.json
branch: main
environment:
  name: admission
  deployment_branch: main
  can_admins_bypass: false
"""
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "quorum-status-fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R2",
}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _repo(base: Path) -> Path:
    root = base / "repo"
    root.mkdir()
    _write(root / "change-harness.yaml", CONFIG)
    _write(root / "profiles/change-harness.json", json.dumps(PROFILE, indent=2, sort_keys=True) + "\n")
    _write(
        root / "policies/consumer.policy.json",
        json.dumps({"schema": "change-harness/policy-overlay/v0.1", "profile": "fixture", "extends": "universal", "default_risk": "R1", "risk_ceiling": "R2", "c0": ["ops/**"]}) + "\n",
    )
    _write(
        root / "root/lightweight-policy.json",
        json.dumps({"schema": "change-harness/lightweight-policy/v0.1", "epoch": 7, "root_fingerprint": "aa:bb"}) + "\n",
    )
    _write(
        root / "root/trustees.yaml",
        "schema: change-harness/root-trustees/v0.1\ntrustees:\n- id: root\n  kind: human\n  key_id: root-2026\n  fingerprint: aa:bb\n  roles: [root, c0-approver]\n  public_key_file: root/trustees.public.pem\n",
    )
    _write(root / "root/trustees.public.pem", "pub\n")
    return root


class UiQuorumStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = _repo(base)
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

    def _stop(self):
        self.server.shutdown()
        self.thread.join(timeout=3)

    def test_frontend_renders_quorum_bootstrap_card(self):
        script = (Path(__file__).resolve().parents[3] / "src/change_harness/local_ui/assets/app.js").read_text()
        for needle in ("quorumStatusCard", "quorum-status", "quorum-status-refresh", "Root / Quorum Bootstrap 配置", "ch quorum check --root . --github --repo"):
            self.assertIn(needle, script)

    def test_quorum_status_is_read_only_and_reports_blockers(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "GET",
            f"/api/v1/repos/{self.entry.repo_id}/quorum-status",
            headers={"Authorization": f"Bearer {TOKEN}"},
        )
        response = connection.getresponse()
        document = json.loads(response.read())
        connection.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(document["schema"], "change-harness/quorum-config/v0.1")
        self.assertFalse(document["ok"])
        self.assertIn("ch quorum check --github", document["note"])
        self.assertIn("variables", document)
        self.assertIn("checks", document)
        self.assertIn("root/seat-registry.json", json.dumps(document))


if __name__ == "__main__":
    unittest.main()
