from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import api as ui_api
from change_harness.local_ui import server as ui_server

TOKEN = "ui-r3-test-token-value"
REPO_SLUG = "acme/r3-demo"
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}
WORKFLOW = """\
name: CI
on:
  pull_request:
jobs:
  quality:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - run: python -m pytest
  lint:
    continue-on-error: true
    runs-on: ubuntu-latest
    steps:
      - run: python -m ruff check src tests
  render-preview:
    continue-on-error: true
    runs-on: ubuntu-latest
    steps:
      - run: echo render
"""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class UiR3RoutesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            f"repo: {REPO_SLUG}\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n"
            "required_checks:\n"
            "  - change-harness/verdict\n"
            '  - "quality (3.11)"\n'
            "  - lint\n"
            "  - old-check\n",
        )
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
        )
        write(self.root / ".github" / "workflows" / "ci.yml", WORKFLOW)
        (self.root / ".git").mkdir()

        self.state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.state_tmp.cleanup)
        self.workspace_path = Path(self.state_tmp.name) / "workspace.json"
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=self.workspace_path,
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        entry = self.server.workspace.active()
        assert entry is not None
        self.repo_id = entry.repo_id

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(
        self,
        path: str,
        *,
        token: str | None = TOKEN,
        method: str = "GET",
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        connection.request(method, path, headers=headers)
        response = connection.getresponse()
        body = response.read()
        response_headers = dict(response.getheaders())
        connection.close()
        return response.status, response_headers, body

    def json(self, path: str) -> tuple[int, dict]:
        status, _headers, body = self.request(path)
        return status, json.loads(body)

    def test_nested_onboard_errors_are_redacted(self) -> None:
        root = Path("/home/alice/private/repo")
        document = {
            "stages": [{"detail": str(root / "root" / "secret.json")}],
            "errors": [str(root / "error.txt")],
        }
        redacted = ui_api._redact_tree(document, root)
        serialized = json.dumps(redacted)
        self.assertNotIn(str(root), serialized)
        self.assertNotIn("/home/alice", serialized)

    def test_r3_route_returns_schema_and_blockers(self) -> None:
        status, document = self.json(f"/api/v1/repos/{self.repo_id}/r3")
        self.assertEqual(status, 200)
        self.assertEqual(document["schema"], "change-harness/r3-readiness/v0.1")
        self.assertEqual(document["repo"], REPO_SLUG)
        self.assertFalse(document["ready"])
        self.assertFalse(document["live"])
        self.assertTrue(document["read_only"])
        self.assertFalse(document["network"])
        blocker_ids = {item["id"] for item in document["blockers"]}
        self.assertIn("authority", blocker_ids)
        self.assertIn("hidden_tests", blocker_ids)
        self.assertIn("canary", blocker_ids)
        self.assertIn("config", {item["id"] for item in document["checks"]})
        self.assertTrue(all(item["fix"] for item in document["blockers"]))

    def test_adoption_route_returns_local_plan_and_gate_check(self) -> None:
        status, document = self.json(f"/api/v1/repos/{self.repo_id}/adoption")
        self.assertEqual(status, 200)
        self.assertEqual(document["schema"], "change-harness/adoption-plan/v0.1")
        self.assertEqual(document["repo"], REPO_SLUG)
        self.assertEqual(document["gate_check"], "change-harness/verdict")
        self.assertEqual(document["required"][0]["name"], "change-harness/verdict")
        required = {item["name"] for item in document["required"]}
        self.assertIn("change-harness/verdict", required)
        self.assertIn("quality (3.11)", required)
        retired = {item["name"] for item in document["retire_from_required"]}
        self.assertIn("lint", retired)
        advisory = {item["name"] for item in document["advisory"]}
        self.assertIn("render-preview", advisory)
        conflicts = {item["name"] for item in document["conflicts"]}
        self.assertIn("old-check", conflicts)
        self.assertFalse(document["coverage"]["check_runs"])
        self.assertFalse(document["coverage"]["remote_github"])
        self.assertIn(".github/workflows/ci.yml", document["preserved_workflows"])
        self.assertTrue(document["read_only"])
        self.assertFalse(document["network"])
        self.assertFalse(document["applied"])

    def test_both_routes_require_the_bearer_token(self) -> None:
        for section in ("r3", "adoption"):
            with self.subTest(section=section):
                status, _headers, body = self.request(
                    f"/api/v1/repos/{self.repo_id}/{section}", token=None
                )
                self.assertEqual(status, 401)
                document = json.loads(body)
                self.assertEqual(document["schema"], "change-harness/ui-error/v0.1")
                self.assertEqual(document["error"]["code"], "ui.auth.rejected")

    def test_unknown_repo_is_a_404_error_document(self) -> None:
        for section in ("r3", "adoption"):
            with self.subTest(section=section):
                status, document = self.json(f"/api/v1/repos/r-missing/{section}")
                self.assertEqual(status, 404)
                self.assertEqual(document["schema"], "change-harness/ui-error/v0.1")
                self.assertEqual(document["error"]["code"], "ui.repo.not_found")

    def test_responses_have_no_secrets_or_absolute_paths(self) -> None:
        for section in ("r3", "adoption"):
            with self.subTest(section=section):
                _status, _headers, body = self.request(
                    f"/api/v1/repos/{self.repo_id}/{section}"
                )
                text = body.decode("utf-8")
                self.assertNotIn(TOKEN, text)
                self.assertNotIn("PRIVATE KEY", text)
                self.assertNotIn("Bearer", text)
                self.assertNotIn(str(self.root), text)
                self.assertNotIn(str(Path.home()), text)
                self.assertNotIn(str(self.state_tmp.name), text)

    def test_scaffold_requires_a_boolean_preview(self) -> None:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "POST",
            f"/api/v1/repos/{self.repo_id}/actions/scaffold",
            body=json.dumps({"preview": "false"}),
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Content-Type": "application/json",
            },
        )
        response = connection.getresponse()
        body = response.read()
        connection.close()
        self.assertEqual(response.status, 400)
        document = json.loads(body)
        self.assertEqual(document["error"]["code"], "ui.action.invalid_preview")

    def test_new_routes_are_read_only(self) -> None:
        for section in ("r3", "adoption"):
            with self.subTest(section=section):
                status, headers, _body = self.request(
                    f"/api/v1/repos/{self.repo_id}/{section}", method="POST"
                )
                self.assertEqual(status, 405)
                self.assertEqual(headers["Allow"], "GET")


if __name__ == "__main__":
    unittest.main()
