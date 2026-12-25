from __future__ import annotations

import contextlib
import http.client
import io
import json
import socket
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from change_harness import audit, cli
from change_harness.local_ui import server as ui_server

TOKEN = "ui-test-token-value"
REPO_SLUG = "acme/demo"
VALID_PROFILE = {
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


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


class UiServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            f"repo: {REPO_SLUG}\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n",
        )
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(VALID_PROFILE, indent=2, sort_keys=True) + "\n",
        )
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "ui@example.com")
        git(self.root, "config", "user.name", "UI Test")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "init")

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

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(
        self,
        path: str,
        *,
        token: str | None = TOKEN,
        method: str = "GET",
        host: str | None = None,
        body: bytes | None = None,
        content_type: str | None = None,
        origin: str | None = None,
        sec_fetch_site: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if host is not None:
            headers["Host"] = host
        if content_type is not None:
            headers["Content-Type"] = content_type
        if origin is not None:
            headers["Origin"] = origin
        if sec_fetch_site is not None:
            headers["Sec-Fetch-Site"] = sec_fetch_site
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        body = response.read()
        response_headers = dict(response.getheaders())
        connection.close()
        return response.status, response_headers, body

    def json(self, path: str) -> tuple[int, dict[str, str], dict]:
        status, headers, body = self.request(path)
        return status, headers, json.loads(body)

    def raw(self, payload: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(payload)
            chunks = []
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
        return b"".join(chunks)

    def test_static_shell_and_assets(self) -> None:
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Change Harness", body)
        self.assertIn(b"/assets/app.js", body)
        self.assertNotIn(b"/assets/i18n.js", body)
        self.assertIn(b'lang="zh-CN"', body)
        self.assertIn("Content-Security-Policy", headers)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

        status, headers, body = self.request("/assets/styles.css")
        self.assertEqual(status, 200)
        self.assertIn(b"--accent", body)
        self.assertIn("text/css", headers["Content-Type"])

        status, headers, body = self.request("/assets/app.js")
        self.assertEqual(status, 200)
        self.assertIn(b"/api/v1/workspace", body)
        self.assertIn("javascript", headers["Content-Type"])

        status, _headers, _body = self.request("/assets/i18n.js")
        self.assertEqual(status, 404)

    def test_favicon_is_empty_not_a_404(self) -> None:
        status, _headers, _body = self.request("/favicon.ico")
        self.assertEqual(status, 204)

    def test_api_requires_the_bearer_token(self) -> None:
        status, _headers, _body = self.request("/api/v1/status", token=None)
        self.assertEqual(status, 401)
        status, _headers, _body = self.request("/api/v1/status", token="wrong")
        self.assertEqual(status, 401)
        status, headers, body = self.request("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertTrue(body)
        self.assertNotIn("Set-Cookie", headers)

    def test_status_is_read_only_and_complete(self) -> None:
        status, _headers, document = self.json("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(document["schema"], "change-harness/ui-status/v0.1")
        self.assertEqual(document["repo"], REPO_SLUG)
        self.assertTrue(document["read_only"])
        self.assertFalse(document["network"])
        self.assertEqual(document["tier"], "shadow")
        self.assertEqual(document["mode"], "shadow")
        self.assertEqual(document["onboard"]["schema"], "change-harness/onboard/v0.1")
        self.assertEqual(document["doctor"]["schema"], "change-harness/doctor/v0.1")
        self.assertEqual(document["observe"]["schema"], "change-harness/observe/v0.1")
        self.assertFalse(document["observe"]["authorizes_merge"])
        self.assertTrue(document["next"])

    def test_doctor_remote_layer_is_skipped_not_passed(self) -> None:
        status, _headers, document = self.json("/api/v1/doctor")
        self.assertEqual(status, 200)
        self.assertEqual(document["remote_status"], "SKIP")
        self.assertIn(document["local_status"], {"PASS", "WARN"})
        self.assertIn("remote_note", document)
        self.assertNotEqual(document["remote_status"], "PASS")

    def test_onboard_is_plan_only_and_has_no_writes(self) -> None:
        status, _headers, document = self.json("/api/v1/onboard")
        self.assertEqual(status, 200)
        self.assertEqual(document["schema"], "change-harness/onboard/v0.1")
        self.assertEqual(document["mode"], "plan")
        self.assertNotIn("written", document)
        self.assertTrue(document["read_only"])

    def test_observe_is_advisory(self) -> None:
        status, _headers, document = self.json("/api/v1/observe")
        self.assertEqual(status, 200)
        self.assertFalse(document["authorizes_merge"])
        self.assertFalse(document["executes_merge"])
        self.assertTrue(document["read_only"])

    def test_no_secret_value_in_the_status_response(self) -> None:
        _status, _headers, body = self.request("/api/v1/status")
        text = body.decode("utf-8")
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("PRIVATE KEY", text)
        self.assertNotIn("Bearer", text)

    def test_query_string_never_reaches_the_log(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            self.request("/api/v1/status?token=SECRET-QUERY")
        logged = buffer.getvalue()
        self.assertNotIn("SECRET-QUERY", logged)
        self.assertNotIn(TOKEN, logged)

    def test_host_header_is_checked(self) -> None:
        status, _headers, _body = self.request("/", host="evil.example")
        self.assertEqual(status, 403)
        status, _headers, _body = self.request("/api/v1/status", host="evil.example")
        self.assertEqual(status, 403)
        status, _headers, _body = self.request("/", host=f"LOCALHOST:{self.port}")
        self.assertEqual(status, 200)

    def test_malformed_requests_get_a_json_error_with_headers(self) -> None:
        response = self.raw(b"BAD\r\n\r\n")
        self.assertIn(b"ui.http.invalid", response)
        self.assertIn(b"Content-Security-Policy", response)
        self.assertIn(b"X-Frame-Options", response)
        response = self.raw(
            b"GET / HTTP/9.9\r\nHost: 127.0.0.1\r\n\r\n"
        )
        self.assertIn(b"ui.http.invalid", response)
        self.assertIn(b"Content-Security-Policy", response)

    def test_head_requires_host_and_token_then_allows_get_only(self) -> None:
        status, _headers, _body = self.request("/api/v1/status", method="HEAD")
        self.assertEqual(status, 405)
        status, _headers, _body = self.request(
            "/api/v1/status", method="HEAD", token=None
        )
        self.assertEqual(status, 401)
        status, headers, _body = self.request(
            "/api/v1/status", method="HEAD", token=TOKEN
        )
        self.assertEqual(status, 405)
        self.assertEqual(headers["Allow"], "GET")

    def test_unknown_paths_and_methods(self) -> None:
        status, _headers, _body = self.request("/assets/../server.py")
        self.assertEqual(status, 404)
        status, _headers, _body = self.request("/api/v1/nope")
        self.assertEqual(status, 404)
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            with self.subTest(method=method):
                status, headers, _body = self.request("/api/v1/status", method=method)
                self.assertEqual(status, 405)
                self.assertEqual(headers["Allow"], "GET")
        status, headers, _body = self.request("/", method="TRACE")
        self.assertEqual(status, 501)
        self.assertIn("Content-Security-Policy", headers)

    def test_create_server_refuses_a_public_bind(self) -> None:
        with self.assertRaises(ValueError):
            ui_server.create_server(self.root, REPO_SLUG, host="0.0.0.0")

    def test_self_hosted_tree_is_reported_not_crashed(self) -> None:
        write(
            self.root / "root" / "self-hosted.json",
            json.dumps(
                {
                    "schema": "change-harness/self-hosted-root/v0.1",
                    "kind": "self-hosting",
                }
            ),
        )
        status, _headers, document = self.json("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(document["tier"], "self-hosted")
        self.assertTrue(document["onboard"]["refused"])

    def test_ui_does_not_touch_the_network(self) -> None:
        with mock.patch(
            "urllib.request.urlopen",
            side_effect=AssertionError("the local console must not use the network"),
        ):
            status, _headers, document = self.json("/api/v1/status")
        self.assertEqual(status, 200)
        self.assertEqual(document["doctor"]["remote_status"], "SKIP")

    def test_cli_ui_delegates_to_the_local_server(self) -> None:
        with mock.patch(
            "change_harness.local_ui.serve",
            return_value=0,
        ) as serve:
            code = cli.main(
                ["ui", "--repo", str(self.root), "--no-open", "--port", "0"]
            )
        self.assertEqual(code, 0)
        serve.assert_called_once()
        args, kwargs = serve.call_args
        self.assertEqual(args[0], self.root.resolve())
        self.assertEqual(args[1], REPO_SLUG)
        self.assertFalse(kwargs["open_browser"])

    def test_refresh_rebuilds_the_config_context(self) -> None:
        _status, _headers, before = self.json("/api/v1/status")
        self.assertEqual(before["mode"], "shadow")
        write(
            self.root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            f"repo: {REPO_SLUG}\n"
            "mode: enforce\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n"
            "reviewers:\n"
            "  - seat: security\n",
        )
        _status, _headers, after = self.json("/api/v1/status")
        self.assertEqual(after["mode"], "enforce")
        self.assertEqual(after["tier"], "enforce")

    def test_section_failures_are_partial_data_not_crashes(self) -> None:
        with mock.patch(
            "change_harness.local_ui.api.onboard_module.run",
            side_effect=RuntimeError(f"boom {self.root}/secret"),
        ):
            status, _headers, document = self.json("/api/v1/onboard")
            self.assertEqual(status, 500)
            self.assertEqual(document["schema"], "change-harness/ui-error/v0.1")
            status, _headers, aggregate = self.json("/api/v1/status")
            self.assertEqual(status, 200)
            self.assertTrue(
                any(item["section"] == "onboard" for item in aggregate["errors"])
            )
            self.assertNotIn(str(self.root), json.dumps(aggregate))

    def test_policy_profile_cannot_escape_the_repository(self) -> None:
        outside = self.root.parent / f"{self.root.name}-outside.json"
        write(outside, "{}\n")
        safe = (self.root / "profiles" / "change-harness.json").resolve()
        self.assertEqual(
            audit._discover_profile(self.root, {"profile": "../outside"}),
            safe,
        )
        self.assertEqual(
            audit._discover_profile(
                self.root,
                {"profile": str(outside.with_suffix(""))},
            ),
            safe,
        )
        self.assertEqual(
            audit._discover_profile(self.root, {"profile": "change-harness"}),
            (self.root / "profiles" / "change-harness.json").resolve(),
        )

    def test_redacts_the_macos_private_path_alias(self) -> None:
        from change_harness.local_ui import api as api_module

        message = f"boom /private{self.root}/secret"
        redacted = api_module._redact(message, self.root)
        self.assertNotIn(str(self.root), redacted)
        self.assertIn("boom", redacted)

    def test_no_absolute_paths_in_api_responses(self) -> None:
        for path in (
            "/api/v1/status",
            "/api/v1/onboard",
            "/api/v1/doctor",
            "/api/v1/observe",
        ):
            with self.subTest(path=path):
                _status, _headers, body = self.request(path)
                text = body.decode("utf-8")
                self.assertNotIn(str(self.root), text)
                self.assertNotIn(str(Path.home()), text)

    def test_cli_ui_sanitizes_a_directory_placeholder(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ui space ") as tmp:
            root = Path(tmp)
            with mock.patch("change_harness.local_ui.serve", return_value=0) as serve:
                code = cli.main(["ui", "--repo", str(root), "--no-open"])
            self.assertEqual(code, 0)
            serve.assert_called_once()
            args, _kwargs = serve.call_args
            self.assertTrue(args[1].startswith("local/"))
            self.assertNotIn(" ", args[1])

    def test_workspace_lists_repo_and_redacts_absolute_path(self) -> None:
        status, _headers, body = self.request("/api/v1/workspace")
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["schema"], "change-harness/workspace-view/v0.1")
        self.assertEqual(len(document["repos"]), 1)
        repo = document["repos"][0]["repo"]
        self.assertEqual(repo["full_name"], REPO_SLUG)
        self.assertEqual(repo["path"], self.root.name)
        self.assertNotIn(str(self.root).encode(), body)

    def test_repo_scoped_routes_and_unknown_repo(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        for section in (
            "home",
            "status",
            "overview",
            "setup",
            "evidence",
            "protection",
            "readiness",
            "trust",
            "admissions",
            "config",
        ):
            with self.subTest(section=section):
                status, _headers, payload = self.request(
                    f"/api/v1/repos/{repo_id}/{section}"
                )
                self.assertEqual(status, 200)
                self.assertTrue(payload)
        status, _headers, _payload = self.request("/api/v1/repos/r-missing/home")
        self.assertEqual(status, 404)
        status, _headers, _payload = self.request(
            f"/api/v1/repos/{repo_id}/admissions/999"
        )
        self.assertEqual(status, 404)

    def test_workspace_add_repo_and_isolation(self) -> None:
        other = self.root / "other"
        write(
            other / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/other\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n",
        )
        payload = json.dumps({"path": str(other)}).encode("utf-8")
        status, _headers, body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            body=payload,
            content_type="application/json",
            origin=f"http://127.0.0.1:{self.port}",
        )
        self.assertEqual(status, 201)
        added = json.loads(body)
        self.assertEqual(added["repo"]["full_name"], "acme/other")
        self.assertEqual(added["repo"]["path"], "other")
        self.assertEqual(len(self.server.workspace.entries()), 2)

        # Adding the same checkout again focuses the existing entry.
        status, _headers, _body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            body=payload,
            content_type="application/json",
            origin=f"http://127.0.0.1:{self.port}",
        )
        self.assertEqual(status, 201)
        self.assertEqual(len(self.server.workspace.entries()), 2)

        status, _headers, _body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            body=b"{}",
            content_type="text/plain",
        )
        self.assertEqual(status, 415)
        status, _headers, _body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            body=payload,
            content_type="application/json",
            origin="http://evil.example",
        )
        self.assertEqual(status, 403)

    def test_workspace_adds_a_hosted_source_after_clone(self) -> None:
        clone = self.root / "hosted-clone"
        write(
            clone / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: ralf003/PPTForge\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n",
        )
        payload = json.dumps(
            {"source": "https://github.com/ralf003/PPTForge"}
        ).encode("utf-8")
        with mock.patch.object(
            ui_server, "materialize_repo_source", return_value=clone
        ):
            status, _headers, body = self.request(
                "/api/v1/workspace/repos",
                method="POST",
                body=payload,
                content_type="application/json",
                origin=f"http://127.0.0.1:{self.port}",
            )
        self.assertEqual(status, 201)
        added = json.loads(body)
        self.assertEqual(added["source"]["kind"], "hosted")
        self.assertEqual(added["source"]["full_name"], "ralf003/PPTForge")
        self.assertEqual(added["repo"]["full_name"], "ralf003/PPTForge")
        self.assertEqual(len(self.server.workspace.entries()), 2)

    def test_admissions_reads_interactive_ledger(self) -> None:
        write(
            self.root / "ledger" / "events.jsonl",
            json.dumps(
                {
                    "schema": "change-harness/ledger-event/v0.1",
                    "seq": 1,
                    "type": "CONSUMED",
                    "pr": 12,
                    "permit_id": "permit_one",
                    "at": "2026-12-07T09:00:00Z",
                }
            )
            + "\n"
            + json.dumps(
                {
                    "schema": "change-harness/ledger-event/v0.1",
                    "seq": 2,
                    "type": "MERGED",
                    "pr": 12,
                    "permit_id": "permit_one",
                    "at": "2026-12-07T09:01:00Z",
                }
            )
            + "\n",
        )
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id}/admissions"
        )
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["total"], 2)
        self.assertEqual([event["type"] for event in document["events"]], ["CONSUMED", "MERGED"])
        self.assertFalse(document["verified"])
        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id}/admissions/2"
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["event"]["type"], "MERGED")

    def test_setup_plan_has_classification_phases_and_handoff(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(f"/api/v1/repos/{repo_id}/setup")
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertIn(document["classification"], {"new", "partial", "shadow", "enforce", "self-hosted"})
        self.assertEqual(len(document["phases"]), 4)
        self.assertIn("refresh_command", document)
        self.assertIn("scaffold", document["safe_actions"])
        self.assertEqual(document["phases"][0]["id"], "prepare")
        self.assertEqual(document["reviewers"]["schema"], "change-harness/ui-reviewers/v0.1")
        self.assertEqual(len(document["reviewers"]["seats"]), 3)
        self.assertEqual(document["reviewers"]["overall_state"], "identity_pending")
        self.assertEqual(document["c0_approval"]["schema"], "change-harness/ui-c0-approval/v0.1")
        self.assertIn(document["c0_approval"]["mode"], {"single-owner", "multi-custodian"})
        reviewer_tasks = [
            task
            for task in document["phases"][1]["tasks"]
            if task["id"].startswith("reviewer_")
        ]
        self.assertEqual(len(reviewer_tasks), 3)
        self.assertNotIn("PRIVATE KEY", body.decode("utf-8"))

    def test_trust_metadata_never_contains_secret_values(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(f"/api/v1/repos/{repo_id}/trust")
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["schema"], "change-harness/trust/v0.1")
        self.assertFalse(document["coverage"]["remote_github"])
        text = body.decode("utf-8")
        self.assertNotIn("PRIVATE KEY", text)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("Bearer", text)

    def test_workspace_write_requires_token(self) -> None:
        status, _headers, _body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            token=None,
            body=json.dumps({"path": str(self.root)}).encode("utf-8"),
            content_type="application/json",
        )
        self.assertEqual(status, 401)

    def test_repo_id_path_traversal_is_not_a_route(self) -> None:
        status, _headers, _body = self.request("/api/v1/repos/../home")
        self.assertEqual(status, 404)
        status, _headers, _body = self.request("/api/v1/repos/%2e%2e/home")
        self.assertEqual(status, 404)

    def test_corrupt_registry_is_quarantined(self) -> None:
        from change_harness.local_ui import workspace as workspace_module

        path = Path(self.state_tmp.name) / "bad-workspace.json"
        path.write_text("{not json", encoding="utf-8")
        workspace = workspace_module.Workspace(path)
        self.assertEqual(workspace.entries(), [])
        self.assertIsNotNone(workspace.load_warning)
        self.assertFalse(path.exists())
        self.assertTrue(list(path.parent.glob("bad-workspace.json.corrupt-*")))

    def test_concurrent_registry_writes_do_not_lose_entries(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        from change_harness.local_ui import workspace as workspace_module

        path = Path(self.state_tmp.name) / "concurrent-workspace.json"
        workspace = workspace_module.Workspace(path)
        roots = []
        for index in range(8):
            root = Path(self.state_tmp.name) / f"repo-{index}"
            root.mkdir()
            (root / ".git").mkdir()
            roots.append(root)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(
                pool.map(
                    lambda item: workspace.add(item[1], f"acme/repo-{item[0]}"),
                    enumerate(roots),
                )
            )
        self.assertEqual(len(workspace.entries()), 8)

    def test_admission_detail_searches_beyond_the_visible_page(self) -> None:
        events = []
        for seq in range(1, 61):
            events.append(
                json.dumps(
                    {
                        "schema": "change-harness/ledger-event/v0.1",
                        "seq": seq,
                        "type": "MERGED" if seq % 2 == 0 else "CONSUMED",
                        "pr": seq,
                        "permit_id": f"permit_{seq}",
                        "at": "2026-12-07T09:00:00Z",
                    }
                )
            )
        write(self.root / "ledger" / "events.jsonl", "\n".join(events) + "\n")
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id}/admissions"
        )
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["total"], 60)
        self.assertEqual(len(document["events"]), 50)
        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id}/admissions/1"
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["event"]["seq"], 1)

    def test_two_repo_isolation(self) -> None:
        other = Path(self.state_tmp.name) / "other-repo"
        other.mkdir()
        (other / ".git").mkdir()
        write(
            other / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/other\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "profile: profiles/change-harness.json\n",
        )
        write(
            self.root / "ledger" / "events.jsonl",
            json.dumps(
                {
                    "schema": "change-harness/ledger-event/v0.1",
                    "seq": 1,
                    "type": "MERGED",
                    "pr": 1,
                    "permit_id": "permit_a",
                    "at": "2026-12-07T09:00:00Z",
                }
            )
            + "\n",
        )
        other_entry = self.server.workspace.add(other, "acme/other")
        self_repo_id = self.server.workspace.entries()[0].repo_id
        status, _headers, body = self.request(
            f"/api/v1/repos/{self_repo_id}/admissions"
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["total"], 1)
        status, _headers, body = self.request(
            f"/api/v1/repos/{other_entry.repo_id}/admissions"
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["total"], 0)
        status, _headers, body = self.request(
            f"/api/v1/repos/{other_entry.repo_id}/home"
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["repo"]["full_name"], "acme/other")

    def test_post_errors_do_not_leak_absolute_paths(self) -> None:
        payload = json.dumps({"path": "/definitely/not/a/repo"}).encode("utf-8")
        status, _headers, body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            body=payload,
            content_type="application/json",
        )
        self.assertEqual(status, 400)
        self.assertNotIn(b"/definitely", body)
        nul_payload = json.dumps({"path": "/tmp/\u0000bad"}).encode("utf-8")
        status, _headers, body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            body=nul_payload,
            content_type="application/json",
        )
        self.assertEqual(status, 400)
        self.assertNotIn(b"\x00", body)

    def test_cross_site_fetch_without_origin_is_rejected(self) -> None:
        payload = json.dumps({"path": str(self.root)}).encode("utf-8")
        status, _headers, _body = self.request(
            "/api/v1/workspace/repos",
            method="POST",
            body=payload,
            content_type="application/json",
            sec_fetch_site="cross-site",
        )
        self.assertEqual(status, 403)

    def test_overview_is_state_based_and_has_one_action(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(f"/api/v1/repos/{repo_id}/overview")
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["repo"]["full_name"], REPO_SLUG)
        self.assertIn(document["state"], {"unconfigured", "in_progress", "protected", "attention"})
        self.assertIn("label", document["primary_action"])
        self.assertEqual(len(document["steps"]), 3)
        self.assertEqual([item["id"] for item in document["basis"]], ["canary", "required_check", "root"])
        self.assertNotIn("PRIVATE KEY", body.decode("utf-8"))

    def test_evidence_summary_has_three_sections(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(f"/api/v1/repos/{repo_id}/evidence")
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual([item["id"] for item in document["summary"]], ["admissions", "readiness", "trust"])
        trust = next(item for item in document["summary"] if item["id"] == "trust")
        self.assertIn("信任材料", trust["detail"])
        self.assertNotIn("元数据", trust["detail"])
        self.assertIn("protection", document)
        self.assertNotIn("PRIVATE KEY", body.decode("utf-8"))

    def test_scaffold_action_previews_then_writes(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id}/actions/scaffold",
            method="POST",
            body=json.dumps({"preview": True}).encode("utf-8"),
            content_type="application/json",
            origin=f"http://127.0.0.1:{self.port}",
        )
        self.assertEqual(status, 200)
        preview = json.loads(body)
        self.assertTrue(preview["preview"])
        self.assertTrue(preview["would_write"])
        self.assertIsInstance(preview.get("preview_token"), str)
        self.assertTrue(preview["preview_token"])
        self.assertFalse((self.root / "root" / "lightweight-policy.json").exists())

        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id}/actions/scaffold",
            method="POST",
            body=json.dumps(
                {
                    "preview": False,
                    "preview_token": preview["preview_token"],
                }
            ).encode("utf-8"),
            content_type="application/json",
            origin=f"http://127.0.0.1:{self.port}",
        )
        self.assertEqual(status, 200)
        applied = json.loads(body)
        self.assertFalse(applied["preview"])
        self.assertTrue((self.root / "root" / "lightweight-policy.json").exists())
        self.assertNotIn("PRIVATE KEY", body.decode("utf-8"))

    def test_protection_refresh_action_runs_observation_and_fails_safely(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        snapshot = {
            "schema": "change-harness/protection/v0.1",
            "repo": REPO_SLUG,
            "checked_at": "2026-12-18T00:00:00Z",
            "expires_at": "2026-12-19T00:00:00Z",
            "checks": [],
            "digest": "sha256:" + "0" * 64,
        }
        with mock.patch(
            "change_harness.local_ui.api.protection_cli.refresh",
            return_value={"snapshot": snapshot, "repo_id": repo_id},
        ) as refresh:
            status, _headers, body = self.request(
                f"/api/v1/repos/{repo_id}/actions/protection/refresh",
                method="POST",
                body=b"{}",
                content_type="application/json",
                origin=f"http://127.0.0.1:{self.port}",
            )
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["schema"], "change-harness/ui-protection-refresh/v0.1")
        self.assertTrue(document["ok"])
        self.assertIn("protection", document)
        refresh.assert_called_once_with(str(self.root), REPO_SLUG)
        self.assertNotIn("PRIVATE KEY", body.decode("utf-8"))

        with mock.patch(
            "change_harness.local_ui.api.protection_cli.refresh",
            side_effect=ValueError("observation rejected"),
        ):
            status, _headers, body = self.request(
                f"/api/v1/repos/{repo_id}/actions/protection/refresh",
                method="POST",
                body=b"{}",
                content_type="application/json",
                origin=f"http://127.0.0.1:{self.port}",
            )
        self.assertEqual(status, 400)
        error = json.loads(body)["error"]
        self.assertEqual(error["code"], "ui.protection.refresh_failed")
        self.assertIn("保护检查未能完成", error["message"])

    def test_overview_and_setup_do_not_leak_absolute_paths(self) -> None:
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        for section in ("overview", "setup", "evidence", "protection"):
            with self.subTest(section=section):
                _status, _headers, body = self.request(f"/api/v1/repos/{repo_id}/{section}")
                self.assertNotIn(str(self.root).encode(), body)

    def test_workspace_prune_and_forget(self) -> None:
        extra = Path(self.state_tmp.name) / "extra-checkout"
        extra.mkdir()
        (extra / ".git").mkdir()
        entry = self.server.workspace.add(extra, "acme/extra-checkout")
        shutil.rmtree(extra)
        status, _headers, body = self.request(
            "/api/v1/workspace/prune",
            method="POST",
            body=json.dumps({"missing": True}).encode("utf-8"),
            content_type="application/json",
            origin=f"http://127.0.0.1:{self.port}",
        )
        self.assertEqual(status, 200)
        self.assertIn(entry.repo_id, json.loads(body)["removed"])

        other = Path(self.state_tmp.name) / "forget-checkout"
        other.mkdir()
        (other / ".git").mkdir()
        forgotten = self.server.workspace.add(other, "acme/forget-checkout")
        status, _headers, _body = self.request(
            "/api/v1/workspace/forget",
            method="POST",
            body=json.dumps({"repo_id": forgotten.repo_id}).encode("utf-8"),
            content_type="application/json",
            origin=f"http://127.0.0.1:{self.port}",
        )
        self.assertEqual(status, 200)
        self.assertIsNone(self.server.workspace.get(forgotten.repo_id))

    def test_self_hosted_repo_is_not_offered_onboarding(self) -> None:
        write(
            self.root / "root" / "self-hosted.json",
            json.dumps(
                {
                    "schema": "change-harness/self-hosted-root/v0.1",
                    "kind": "self-hosting",
                }
            ),
        )
        _status, _headers, body = self.request("/api/v1/workspace")
        repo_id = json.loads(body)["repos"][0]["repo"]["repo_id"]
        status, _headers, body = self.request(f"/api/v1/repos/{repo_id}/overview")
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["display_state"], "self-hosted")
        self.assertEqual(document["primary_action"]["target"], "help")

    def test_assets_have_no_external_resources(self) -> None:
        html = (ui_server.ASSETS / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('src="http', html)
        self.assertNotIn('href="http', html)
        css = (ui_server.ASSETS / "styles.css").read_text(encoding="utf-8")
        self.assertNotIn("url(http", css)

    def test_design_tokens_are_served_from_the_shared_source(self) -> None:
        status, headers, body = self.request("/assets/tokens.css")
        self.assertEqual(status, 200)
        self.assertIn("text/css", headers.get("Content-Type", ""))
        css = body.decode("utf-8")
        self.assertIn("--bg: #f7f8f5;", css)
        self.assertIn('[data-theme="dark"]', css)
        self.assertIn("prefers-color-scheme: dark", css)


if __name__ == "__main__":
    unittest.main()
