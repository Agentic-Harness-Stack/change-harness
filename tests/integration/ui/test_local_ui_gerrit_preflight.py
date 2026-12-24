from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

from change_harness.hosts.gerrit_forge import GerritForgeError
from change_harness.local_ui import server as ui_server

TOKEN = "gerrit-preflight-test-token"
REPO = "team/project"
BASE = "a" * 40
HEAD = "b" * 40
CHANGE_ID = "I" + "1" * 40


class FakeGerritTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, str | None]] = []

    def get_json(
        self, url: str, username: str | None, http_password: str | None
    ) -> Any:
        self.calls.append((url, username, http_password))
        if url == "https://gerrit.example.test/a/accounts/self":
            return {"_account_id": 1001, "username": "change-harness-bot"}
        if url == "https://gerrit.example.test/a/config/server/version":
            return "3.9.0"
        if url == "https://gerrit.example.test/a/projects/team%2Fproject/config":
            return {"submit_type": "MERGE_IF_NECESSARY"}
        if url == "https://gerrit.example.test/a/projects/team%2Fproject/labels/":
            return {"Verified": {}}
        if url.startswith("https://gerrit.example.test/a/changes/?"):
            return [self._change()]
        if url.startswith("https://gerrit.example.test/a/changes/42?"):
            return self._change()
        if url == (
            f"https://gerrit.example.test/a/changes/42/revisions/{HEAD}/checks"
        ):
            raise GerritForgeError("not found", status=404)
        raise AssertionError(f"unexpected URL {url}")

    def _change(self) -> dict[str, Any]:
        return {
            "number": 42,
            "project": REPO,
            "branch": "main",
            "status": "NEW",
            "subject": "fixture",
            "change_id": CHANGE_ID,
            "owner": {"username": "author"},
            "current_revision": HEAD,
            "revisions": {
                HEAD: {
                    "_number": 2,
                    "ref": "refs/changes/42/42/2",
                    "commit": {"parents": [{"commit": BASE}]},
                }
            },
            "labels": {"Verified": {"value": 0}},
            "submit_requirements": [{"name": "Verified"}],
        }


class GerritPreflightUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        (self.root / "change-harness.yaml").write_text(
            "schema: change-harness/consumer/v0.1\n"
            f"repository: {REPO}\n"
            "provider: gerrit\n"
            "gerrit:\n"
            f"  project: {REPO}\n"
            "  web_base_url: https://gerrit.example.test\n"
            "  label: Verified\n",
            encoding="utf-8",
        )
        self.state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.state_tmp.cleanup)
        self.transport = FakeGerritTransport()
        self.server = ui_server.create_server(
            self.root,
            REPO,
            port=0,
            token=TOKEN,
            workspace_path=Path(self.state_tmp.name) / "workspace.json",
            gerrit_preflight_transport=self.transport,
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(self, path: str) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=10
        )
        connection.request(
            "GET", path, headers={"Authorization": f"Bearer {TOKEN}"}
        )
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, body

    def test_preflight_endpoint_returns_capability_report_without_secrets(self) -> None:
        status, body = self.request("/api/v1/workspace")
        self.assertEqual(status, 200)
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]

        status, body = self.request(
            f"/api/v1/repos/{repo_id}/gerrit-preflight"
        )

        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["schema"], "change-harness/gerrit-preflight/v0.1")
        self.assertTrue(document["read_only"])
        self.assertTrue(document["ok"])
        self.assertEqual(document["repo"], REPO)
        capabilities = document["capabilities"]
        self.assertEqual(capabilities["project"], REPO)
        self.assertEqual(capabilities["recommended_surface"], "verified_label")
        self.assertTrue(capabilities["label_enforceable"])
        self.assertFalse(capabilities["checks_plugin"])
        self.assertEqual(capabilities["blockers"], [])
        self.assertNotIn("secret", json.dumps(document).lower())
        self.assertTrue(self.transport.calls)
        self.assertTrue(all(call[0].startswith("https://") for call in self.transport.calls))

    def test_preflight_endpoint_rejects_query_and_unconfigured_repo(self) -> None:
        status, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]

        status, _ = self.request(
            f"/api/v1/repos/{repo_id}/gerrit-preflight?x=1"
        )
        self.assertEqual(status, 400)

        other = Path(self.tmp.name) / "other"
        other.mkdir()
        (other / "change-harness.yaml").write_text(
            "schema: change-harness/consumer/v0.1\n"
            "repository: acme/other\n",
            encoding="utf-8",
        )
        entry = self.server.workspace.add(other, "acme/other")
        status, body = self.request(
            f"/api/v1/repos/{entry.repo_id}/gerrit-preflight"
        )
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertFalse(document["ok"])
        self.assertEqual(
            document["error"]["code"], "ui.gerrit_preflight.not_configured"
        )


if __name__ == "__main__":
    unittest.main()
