"""Offline tests for the WorkBuddy Managed Agents reviewer bridge.

The bridge is a template, not an installed package, so it is loaded by path.
A loopback ``ThreadingHTTPServer`` plays the WorkBuddy control plane and ACP
data plane; no live credential and no external network request is used.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import importlib.util
import io
import json
import queue
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO = repo_root()
BRIDGE_PATH = REPO / "examples/community/workbuddy/workbuddy_bridge.py"
SERVICE_TOKEN = "service-token-secret"
ACCESS_TOKEN = "access-token-secret"
ENTERPRISE = "enterprise-1"
AGENT = "agent-1"
SESSION = "session-1"
CONNECTION = "connection-1"
HEAD = "2" * 40
BASE = "1" * 40
TREE = "3" * 40

VALID_RESULT = {
    "verdict": "APPROVE",
    "findings": [
        {
            "code": "WB-001",
            "severity": "info",
            "target": "README.md:1",
            "message": "looks correct",
            "fix": "",
        }
    ],
}


def load_bridge() -> Any:
    spec = importlib.util.spec_from_file_location("workbuddy_bridge_under_test", BRIDGE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class MockState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.events: queue.Queue[Any] = queue.Queue()
        self.closed = threading.Event()
        self.session_id = SESSION
        self.agent_text: str | None = json.dumps(VALID_RESULT)
        self.prompt_final = True
        self.raw_prompt_events: list[str] = []
        self.token_status = 201
        self.session_delay = 0.0
        self.include_endpoint = True

    def record(self, method: str, path: str, headers: dict[str, str], body: Any) -> None:
        with self.lock:
            self.requests.append(
                {"method": method, "path": path, "headers": headers, "body": body}
            )

    def paths(self) -> list[str]:
        with self.lock:
            return [item["path"] for item in self.requests]


class MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, _format: str, *args: object) -> None:
        return

    @property
    def state(self) -> MockState:
        return self.server.state  # type: ignore[attr-defined]

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> Any:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if not length:
            return None
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": self.headers.get("Authorization", ""),
            "X-Agent-Session-Id": self.headers.get("X-Agent-Session-Id", ""),
            "Acp-Connection-Id": self.headers.get("Acp-Connection-Id", ""),
        }

    def _control_authorized(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {SERVICE_TOKEN}"

    def _acp_authorized(self, *, require_connection: bool = True) -> bool:
        if (
            self.headers.get("Authorization") != f"Bearer {ACCESS_TOKEN}"
            or self.headers.get("X-Agent-Session-Id") != self.state.session_id
        ):
            return False
        return not require_connection or (
            self.headers.get("Acp-Connection-Id", "") == CONNECTION
        )

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
        path = urllib.parse.urlparse(self.path).path
        body = self._body()
        self.state.record("POST", path, self._headers(), body)
        token_path = f"/v2/enterprises/{ENTERPRISE}/managedagent/user-access-token"
        session_path = (
            f"/v2/enterprises/{ENTERPRISE}/managedagent/agents/{AGENT}/sessions"
        )
        if path == token_path:
            if not self._control_authorized():
                return self._json(401, {"code": "AuthFailure", "msg": "bad control token"})
            if self.state.token_status != 201:
                return self._json(
                    self.state.token_status,
                    {"code": "AuthFailure", "msg": "token exchange refused"},
                )
            return self._json(
                201,
                {
                    "code": 0,
                    "data": {
                        "accessToken": ACCESS_TOKEN,
                        "tokenType": "Bearer",
                        "expiresIn": 3600,
                    },
                    "msg": "OK",
                },
            )
        if path == session_path:
            if not self._control_authorized():
                return self._json(401, {"code": "AuthFailure", "msg": "bad control token"})
            if self.state.session_delay:
                time.sleep(self.state.session_delay)
            data: dict[str, Any] = {"sessionId": self.state.session_id}
            if self.state.include_endpoint:
                port = self.server.server_address[1]  # type: ignore[attr-defined]
                data["endpointSet"] = [
                    {
                        "endpointType": "PUBLIC",
                        "url": f"http://127.0.0.1:{port}",
                    }
                ]
            return self._json(201, {"code": 0, "data": data, "msg": "OK"})
        if path.endswith("/v1/agents/acp"):
            if not self._acp_authorized():
                return self._json(401, {"code": "AuthFailure", "msg": "bad acp token"})
            assert isinstance(body, dict)
            method = body.get("method")
            if method == "initialize":
                self.state.events.put(self._response(body, {"protocolVersion": 1}))
            elif method == "session/load":
                self.state.events.put(self._response(body, None))
            elif method == "session/prompt":
                if self.state.agent_text is not None:
                    self.state.events.put(self._chunk(self.state.agent_text))
                for raw_event in self.state.raw_prompt_events:
                    self.state.events.put(raw_event)
                if self.state.prompt_final:
                    self.state.events.put(
                        self._response(body, {"stopReason": "end_turn"})
                    )
            else:
                self.state.events.put(
                    {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "error": {"code": -32601, "message": "unknown method"},
                    }
                )
            return self._json(202, {})
        return self._json(404, {"code": "NotFound", "msg": "unknown path"})

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        path = urllib.parse.urlparse(self.path).path
        self.state.record("GET", path, self._headers(), None)
        if not path.endswith("/v1/agents/acp"):
            return self._json(404, {"code": "NotFound", "msg": "unknown path"})
        if not self._acp_authorized(require_connection=False):
            return self._json(401, {"code": "AuthFailure", "msg": "bad acp token"})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Acp-Connection-Id", CONNECTION)
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while not self.state.closed.is_set():
                try:
                    item = self.state.events.get(timeout=0.05)
                except queue.Empty:
                    continue
                if item is None:
                    break
                payload = json.dumps(item) if not isinstance(item, str) else item
                raw = f"data: {payload}\n\n".encode("utf-8")
                self.wfile.write(f"{len(raw):X}\r\n".encode("ascii") + raw + b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except OSError:
                pass

    def do_DELETE(self) -> None:  # noqa: N802 - stdlib handler API
        path = urllib.parse.urlparse(self.path).path
        self.state.record("DELETE", path, self._headers(), None)
        self.state.events.put(None)
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    @staticmethod
    def _response(request: dict[str, Any], result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request.get("id"), "result": result}

    @staticmethod
    def _chunk(text: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": SESSION,
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": text},
                },
            },
        }


class MockServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), MockHandler)
        self.state = MockState()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    @property
    def acp_url(self) -> str:
        return self.base_url + "/v1/agents/acp"


class WorkBuddyBridgeTests(unittest.TestCase):
    def test_bridge_is_a_community_example_not_a_product_template(self) -> None:
        self.assertTrue(BRIDGE_PATH.is_file())
        self.assertFalse((REPO / "templates/hosts/reviewers/workbuddy").exists())

    def setUp(self) -> None:
        self.bridge = load_bridge()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.diff = self.tmp / "change.diff"
        self.diff.write_text(
            "diff --git a/README.md b/README.md\n"
            "--- a/README.md\n"
            "+++ b/README.md\n"
            "@@ -1 +1 @@\n"
            "-old\n"
            "+new\n",
            encoding="utf-8",
        )
        self.server = MockServer()
        thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()

        def cleanup() -> None:
            self.server.state.closed.set()
            self.server.state.events.put(None)
            self.server.shutdown()
            self.server.server_close()
            thread.join(timeout=2)

        self.addCleanup(cleanup)
        self.output = self.tmp / "reviewer-output" / "findings.json"

    def env(self, **overrides: str) -> dict[str, str]:
        values = {
            "WORKBUDDY_API_URL": self.server.base_url,
            "WORKBUDDY_ENTERPRISE_ID": ENTERPRISE,
            "WORKBUDDY_AGENT_ID": AGENT,
            "WORKBUDDY_API_KEY_ENV": "TEST_WORKBUDDY_KEY",
            "TEST_WORKBUDDY_KEY": SERVICE_TOKEN,
            "WORKBUDDY_TIMEOUT_SECONDS": "5",
            "CH_REVIEW_REPO": "owner/repo",
            "CH_REVIEW_CHANGE_ID": "42",
            "CH_REVIEW_BASE_SHA": BASE,
            "CH_REVIEW_HEAD_SHA": HEAD,
            "CH_REVIEW_TREE_SHA": TREE,
            "CH_REVIEW_DIFF": str(self.diff),
            "CH_REVIEW_FINDINGS": str(self.output),
        }
        values.update(overrides)
        return values

    def run_bridge(
        self, env: dict[str, str], *args: str
    ) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = self.bridge.main(list(args), env=env)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_creates_session_and_normalizes_findings(self) -> None:
        code, stdout, stderr = self.run_bridge(self.env(), "--output", str(self.output))

        self.assertEqual(code, 0, stderr)
        self.assertEqual(stdout, "")
        self.assertTrue(self.output.is_file())
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)
        document = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(
            document,
            {
                "schema": "change-harness/reviewer-result/v0.1",
                "verdict": "APPROVE",
                "repo": "owner/repo",
                "base_sha": BASE,
                "head_sha": HEAD,
                "tree_sha": TREE,
                "findings": VALID_RESULT["findings"],
            },
        )
        paths = self.server.state.paths()
        self.assertIn(
            f"/v2/enterprises/{ENTERPRISE}/managedagent/user-access-token", paths
        )
        self.assertIn(
            f"/v2/enterprises/{ENTERPRISE}/managedagent/agents/{AGENT}/sessions",
            paths,
        )
        self.assertEqual(paths.count("/v1/agents/acp"), 5)  # GET + 3 POST + DELETE
        self.assertNotIn(SERVICE_TOKEN, self.output.read_text(encoding="utf-8"))
        self.assertNotIn(ACCESS_TOKEN, self.output.read_text(encoding="utf-8"))
        self.assertNotIn(SERVICE_TOKEN, stderr)
        self.assertNotIn(ACCESS_TOKEN, stderr)

    def test_reuses_configured_session_without_creating_one(self) -> None:
        env = self.env(
            WORKBUDDY_SESSION_ID=SESSION,
            WORKBUDDY_ACP_URL=self.server.acp_url,
        )
        code, _stdout, stderr = self.run_bridge(env, "--output", str(self.output))

        self.assertEqual(code, 0, stderr)
        paths = self.server.state.paths()
        self.assertNotIn(
            f"/v2/enterprises/{ENTERPRISE}/managedagent/agents/{AGENT}/sessions",
            paths,
        )
        loads = [
            item
            for item in self.server.state.requests
            if item["method"] == "POST"
            and isinstance(item["body"], dict)
            and item["body"].get("method") == "session/load"
        ]
        self.assertEqual(len(loads), 1)
        self.assertEqual(loads[0]["body"]["params"]["sessionId"], SESSION)

    def test_malformed_agent_json_fails_closed_and_removes_stale_output(self) -> None:
        self.output.parent.mkdir(parents=True)
        self.output.write_text("stale\n", encoding="utf-8")
        self.server.state.agent_text = "not-json"

        code, _stdout, stderr = self.run_bridge(
            self.env(), "--output", str(self.output)
        )

        self.assertEqual(code, 4, stderr)
        self.assertIn("REV-OUTPUT-INVALID", stderr)
        self.assertFalse(self.output.exists())

    def test_malformed_sse_event_fails_closed(self) -> None:
        self.server.state.agent_text = None
        self.server.state.raw_prompt_events = ["{not-json"]

        code, _stdout, stderr = self.run_bridge(
            self.env(), "--output", str(self.output)
        )

        self.assertEqual(code, 4, stderr)
        self.assertIn("REV-OUTPUT-INVALID", stderr)
        self.assertFalse(self.output.exists())

    def test_timeout_fails_closed_without_output(self) -> None:
        self.server.state.prompt_final = False
        env = self.env(WORKBUDDY_TIMEOUT_SECONDS="0.5")
        started = time.monotonic()

        code, _stdout, stderr = self.run_bridge(env, "--output", str(self.output))

        self.assertEqual(code, 5, stderr)
        self.assertIn("REV-TIMEOUT", stderr)
        self.assertLess(time.monotonic() - started, 5)
        self.assertFalse(self.output.exists())

    def test_binding_mismatch_fails_closed(self) -> None:
        self.server.state.agent_text = json.dumps(
            {"verdict": "APPROVE", "findings": [], "head_sha": "9" * 40}
        )

        code, _stdout, stderr = self.run_bridge(
            self.env(), "--output", str(self.output)
        )

        self.assertEqual(code, 4, stderr)
        self.assertIn("REV-BINDING-MISMATCH", stderr)
        self.assertFalse(self.output.exists())

    def test_control_plane_auth_failure_redacts_tokens(self) -> None:
        self.server.state.token_status = 401

        code, _stdout, stderr = self.run_bridge(
            self.env(), "--output", str(self.output)
        )

        self.assertEqual(code, 3, stderr)
        self.assertIn("REV-COMMAND-FAILED", stderr)
        self.assertNotIn(SERVICE_TOKEN, stderr)
        self.assertNotIn(ACCESS_TOKEN, stderr)
        self.assertFalse(self.output.exists())

    def test_missing_service_token_is_a_configuration_error(self) -> None:
        env = self.env()
        env.pop("TEST_WORKBUDDY_KEY")

        code, _stdout, stderr = self.run_bridge(env, "--output", str(self.output))

        self.assertEqual(code, 2, stderr)
        self.assertIn("REV-RUNNER-MISSING", stderr)
        self.assertFalse(self.output.exists())

    def test_request_file_and_stdout_output(self) -> None:
        request = self.tmp / "request.json"
        request.write_text(
            json.dumps(
                {
                    "schema": "change-harness/reviewer-request/v0.1",
                    "repo": "owner/repo",
                    "change_id": "42",
                    "base_sha": BASE,
                    "head_sha": HEAD,
                    "tree_sha": TREE,
                    "policy_digest": "sha256:" + "4" * 64,
                    "evidence_bundle_digest": "sha256:" + "5" * 64,
                    "diff": self.diff.read_text(encoding="utf-8"),
                }
            ),
            encoding="utf-8",
        )
        env = self.env()
        for name in (
            "CH_REVIEW_REPO",
            "CH_REVIEW_CHANGE_ID",
            "CH_REVIEW_BASE_SHA",
            "CH_REVIEW_HEAD_SHA",
            "CH_REVIEW_TREE_SHA",
            "CH_REVIEW_DIFF",
        ):
            env.pop(name)

        code, stdout, stderr = self.run_bridge(
            env, "--request", str(request), "--output", "-"
        )

        self.assertEqual(code, 0, stderr)
        document = json.loads(stdout)
        self.assertEqual(document["schema"], "change-harness/reviewer-result/v0.1")
        self.assertEqual(document["head_sha"], HEAD)


if __name__ == "__main__":
    unittest.main()
