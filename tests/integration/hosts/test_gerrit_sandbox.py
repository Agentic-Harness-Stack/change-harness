from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib.util
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from change_harness.hosts.gerrit_remote import parse_gerrit_remote

REPO = repo_root()
TOOL = REPO / "tools" / "gerrit_sandbox.py"
PREFLIGHT_TOOL = REPO / "tools" / "gerrit_preflight.py"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("gerrit_tool_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GerritSandboxTests(unittest.TestCase):
    def test_tool_is_offline_and_matrix_passes(self) -> None:
        sandbox = _load(TOOL)
        report = sandbox.run_matrix()
        self.assertTrue(report["passed"], report)
        self.assertTrue(report["read_only"])
        self.assertTrue(report["cases"])
        self.assertEqual(report["schema"], "change-harness/gerrit-sandbox/v0.1")
        self.assertIn("sha256:", report["matrix_digest"])

    def test_cli_emit_json_and_require_pass(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(TOOL),
                "--matrix",
                "--json",
                "--require-pass",
            ],
            capture_output=True,
            text=True,
            env={"PYTHONPATH": str(REPO / "src")},
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertTrue(document["passed"])


class GerritPreflightToolTests(unittest.TestCase):
    def test_cli_exposes_gerrit_preflight_help(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "change_harness.cli",
                "gerrit",
                "--help",
            ],
            capture_output=True,
            text=True,
            env={"PYTHONPATH": str(REPO / "src")},
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("preflight", completed.stdout)
        self.assertIn("never votes", completed.stdout)

    def test_tool_resolves_target_gitweb_url_without_network(self) -> None:
        tool = _load(PREFLIGHT_TOOL)
        self.assertEqual(tool.REPORT_SCHEMA, "change-harness/gerrit-preflight/v0.1")
        remote = parse_gerrit_remote(
            "https://gerrit.example.test/gitweb?p=team%2Fproject.git;a=summary"
        )
        self.assertEqual(remote.project, "team/project")
        self.assertEqual(
            tool.UrllibGerritTransport.get_json.__name__, "get_json"
        )

    def test_preflight_rejects_http_private_target(self) -> None:
        tool = _load(PREFLIGHT_TOOL)
        transport = tool.UrllibGerritTransport()
        with self.assertRaises(Exception) as caught:
            transport.get_json(
                "http://gerrit.example.internal/a/changes/1", None, None
            )
        self.assertIn("HTTPS", str(caught.exception))

    def test_preflight_reads_local_fake_gerrit_without_writes(self) -> None:
        tool = _load(PREFLIGHT_TOOL)
        base = "a" * 40
        head = "b" * 40
        change_id = "I" + "1" * 40
        payload = {
            "number": 42,
            "project": "team/project",
            "branch": "main",
            "status": "NEW",
            "subject": "fixture",
            "change_id": change_id,
            "current_revision": head,
            "revisions": {
                head: {
                    "_number": 2,
                    "ref": "refs/changes/42/42/2",
                    "commit": {"parents": [{"commit": base}]},
                }
            },
            "labels": {"Verified": {"value": 0}},
            "submit_requirements": [{"name": "Verified"}],
        }
        requested: list[tuple[str, str]] = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                requested.append(("GET", self.path))
                if self.path == "/a/accounts/self":
                    body = {"_account_id": 1001, "username": "bot"}
                elif self.path == "/a/config/server/version":
                    body = "3.9.0"
                elif self.path == "/a/projects/team%2Fproject/config":
                    body = {}
                elif self.path == "/a/projects/team%2Fproject/labels/":
                    body = {"Verified": {}}
                elif self.path.startswith("/a/changes/42?"):
                    body = payload
                elif self.path == f"/a/changes/42/revisions/{head}/checks":
                    self.send_response(404)
                    self.end_headers()
                    return
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                encoded = (")]}'\n" + json.dumps(body)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, *_: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        self.addCleanup(server.server_close)
        port = server.server_address[1]
        args = tool.build_parser().parse_args(
            [
                "--web-url",
                f"http://127.0.0.1:{port}/team/project",
                "--change",
                "42",
            ]
        )
        with mock.patch.dict(
            os.environ,
            {
                "CHANGE_HARNESS_GERRIT_USERNAME": "bot",
                "CHANGE_HARNESS_GERRIT_HTTP_PASSWORD": "secret-value",
            },
            clear=False,
        ):
            status, document = tool.preflight(args)

        self.assertEqual(status, 0, document)
        self.assertTrue(document["read_only"])
        self.assertEqual(document["remote"]["project"], "team/project")
        capabilities = document["capabilities"]
        self.assertEqual(capabilities["recommended_surface"], "verified_label")
        self.assertTrue(capabilities["label_enforceable"])
        self.assertFalse(capabilities["checks_plugin"])
        self.assertNotIn("secret-value", json.dumps(document))
        self.assertTrue(all(method == "GET" for method, _ in requested))
        self.assertTrue(any(path.endswith("/labels/") for _, path in requested))


if __name__ == "__main__":
    unittest.main()
