from __future__ import annotations

import http.client
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

from change_harness.local_ui import server as ui_server

TOKEN = "gitlab-preflight-test-token"
REPO = "demo/change-harness-gitlab"
API = "https://gitlab.example.test/api/v4"


class FakeGitLabTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None]] = []

    def get_json(self, url: str, token: str | None) -> Any:
        self.calls.append((url, token))
        if url == f"{API}/user":
            return {"id": 2, "username": "change-harness-bot"}
        if url == f"{API}/projects/demo%2Fchange-harness-gitlab":
            return {
                "id": 2,
                "path_with_namespace": REPO,
                "only_allow_merge_if_pipeline_succeeds": True,
                "only_allow_merge_if_all_discussions_are_resolved": True,
            }
        if url == f"{API}/projects/2/members/all/2":
            return {"id": 2, "access_level": 30}
        if url == f"{API}/projects/2/protected_branches":
            return [{"name": "main"}]
        raise AssertionError(f"unexpected URL {url}")


class GitLabPreflightUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(self.root),
                "remote",
                "add",
                "origin",
                "https://gitlab.example.test/demo/change-harness-gitlab.git",
            ],
            check=True,
        )
        (self.root / "change-harness.yaml").write_text(
            "schema: change-harness/consumer/v0.1\n"
            f"repository: {REPO}\n"
            "provider: gitlab\n",
            encoding="utf-8",
        )
        self.state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.state_tmp.cleanup)
        self.transport = FakeGitLabTransport()
        self.server = ui_server.create_server(
            self.root,
            REPO,
            port=0,
            token=TOKEN,
            workspace_path=Path(self.state_tmp.name) / "workspace.json",
            gitlab_preflight_transport=self.transport,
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
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "GET", path, headers={"Authorization": f"Bearer {TOKEN}"}
        )
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, body

    def test_gitlab_preflight_endpoint_returns_capability_report(self) -> None:
        status, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, body = self.request(
            f"/api/v1/repos/{repo_id}/gitlab-preflight"
        )
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["schema"], "change-harness/gitlab-preflight/v0.1")
        self.assertTrue(document["read_only"])
        self.assertTrue(document["ok"])
        capabilities = document["capabilities"]
        self.assertEqual(capabilities["account_id"], 2)
        self.assertEqual(capabilities["access_level"], 30)
        self.assertTrue(capabilities["can_publish_commit_status"])
        self.assertFalse(capabilities["can_merge"])
        self.assertEqual(
            capabilities["recommended_surface"], "commit_status_required_pipeline"
        )
        self.assertEqual(capabilities["blockers"], [])
        self.assertNotIn("secret", json.dumps(document).lower())
        self.assertTrue(self.transport.calls)

    def test_gitlab_preflight_rejects_query_and_unconfigured_repo(self) -> None:
        status, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _ = self.request(
            f"/api/v1/repos/{repo_id}/gitlab-preflight?x=1"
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
            f"/api/v1/repos/{entry.repo_id}/gitlab-preflight"
        )
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertFalse(document["ok"])
        self.assertEqual(
            document["error"]["code"], "ui.gitlab_preflight.not_configured"
        )


if __name__ == "__main__":
    unittest.main()
