"""Error-path coverage for the local UI HTTP server.

Every test uses a temporary checkout, a temporary workspace registry, and an
ephemeral loopback port. The console has no SSE endpoint, so the implemented
request-error mapping and lifecycle failures are covered instead. Each assertion
pins the exact status, envelope keys, and stable message the browser receives.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from change_harness.local_ui import server as ui_server

ERROR_SCHEMA = "change-harness/ui-error/v0.1"
TOKEN = "ui-error-path-token-value"
REPO_SLUG = "acme/error-paths"
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    "repo: {repo}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R0\n"
    "profile: profiles/change-harness.json\n"
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def sized_repo_body(size: int) -> bytes:
    prefix = b'{"repo_id":"r-missing","padding":"'
    suffix = b'"}'
    return prefix + b"x" * (size - len(prefix) - len(suffix)) + suffix


class UiErrorServerTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        write(self.root / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        (self.root / ".git").mkdir(parents=True)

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
        self.origin = f"http://127.0.0.1:{self.port}"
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
        body: bytes | None = None,
        content_type: str | None = None,
        origin: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if content_type is not None:
            headers["Content-Type"] = content_type
        if origin is not None:
            headers["Origin"] = origin
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        payload = response.read()
        response_headers = dict(response.getheaders())
        connection.close()
        return response.status, response_headers, payload

    def post_json(
        self, path: str, document: object
    ) -> tuple[int, dict[str, str], bytes]:
        return self.request(
            path,
            method="POST",
            body=json.dumps(document).encode("utf-8"),
            content_type="application/json",
            origin=self.origin,
        )

    def raw_exchange(self, request: bytes) -> tuple[int, dict[str, str], bytes]:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as sock:
            sock.sendall(request)
            chunks: list[bytes] = []
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                chunks.append(data)
        payload = b"".join(chunks)
        head, separator, body = payload.partition(b"\r\n\r\n")
        self.assertTrue(separator, payload)
        lines = head.split(b"\r\n")
        status = int(lines[0].split(b" ")[1])
        headers: dict[str, str] = {}
        for line in lines[1:]:
            name, _, value = line.partition(b":")
            headers[name.decode("ascii").strip().lower()] = value.decode("utf-8").strip()
        return status, headers, body

    def raw_post(
        self, path: str, header_lines: list[str], body: bytes = b""
    ) -> tuple[int, dict[str, str], bytes]:
        lines = [
            f"POST {path} HTTP/1.1",
            f"Host: 127.0.0.1:{self.port}",
            f"Authorization: Bearer {TOKEN}",
            *header_lines,
        ]
        request = ("\r\n".join(lines) + "\r\n\r\n").encode("ascii") + body
        return self.raw_exchange(request)

    def assert_error(
        self, document: object, code: str, message: str | None = None
    ) -> dict[str, str]:
        self.assertIsInstance(document, dict)
        assert isinstance(document, dict)
        self.assertEqual(set(document), {"schema", "error"})
        self.assertEqual(document["schema"], ERROR_SCHEMA)
        self.assertIsInstance(document["error"], dict)
        error = document["error"]
        self.assertEqual(set(error), {"code", "message"})
        self.assertEqual(error["code"], code)
        self.assertIsInstance(error["message"], str)
        if message is not None:
            self.assertEqual(error["message"], message)
        return error

    def assert_security_headers(self, headers: dict[str, str]) -> None:
        for name, value in ui_server.SECURITY_HEADERS.items():
            self.assertEqual(headers[name], value)


class RequestBodyErrorTests(UiErrorServerTestCase):
    def test_content_type_must_be_application_json(self) -> None:
        for content_type in (None, "text/plain", "application/json-patch+json"):
            with self.subTest(content_type=content_type):
                status, headers, body = self.request(
                    "/api/v1/workspace/forget",
                    method="POST",
                    body=b'{"repo_id":"r-missing"}',
                    content_type=content_type,
                    origin=self.origin,
                )
                self.assertEqual(status, 415)
                self.assertEqual(
                    headers["Content-Type"], "application/json; charset=utf-8"
                )
                self.assert_error(
                    json.loads(body),
                    "ui.content_type.required",
                    "Content-Type must be application/json",
                )

    def test_content_length_header_is_required(self) -> None:
        status, headers, body = self.raw_post(
            "/api/v1/workspace/forget", ["Content-Type: application/json"]
        )
        self.assertEqual(status, 411)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assert_error(
            json.loads(body),
            "ui.length.required",
            "Content-Length is required",
        )

    def test_non_integer_content_length_is_rejected(self) -> None:
        # ``1_0``/``+10`` are ASCII-transmittable and int()-parseable to 10;
        # they are the smuggling-relevant cases a bare int() would accept.
        for value in ("not-a-number", "1.5", "1_0", "+10"):
            with self.subTest(value=value):
                status, _headers, body = self.raw_post(
                    "/api/v1/workspace/forget",
                    [
                        "Content-Type: application/json",
                        f"Content-Length: {value}",
                    ],
                )
                self.assertEqual(status, 400)
                self.assert_error(
                    json.loads(body),
                    "ui.length.invalid",
                    "invalid Content-Length",
                )

    def test_zero_or_negative_content_length_is_rejected(self) -> None:
        status, _headers, body = self.request(
            "/api/v1/workspace/forget",
            method="POST",
            body=b"",
            content_type="application/json",
            origin=self.origin,
        )
        self.assertEqual(status, 400)
        self.assert_error(
            json.loads(body),
            "ui.body.required",
            "a JSON object is required",
        )
        status, _headers, body = self.raw_post(
            "/api/v1/workspace/forget",
            ["Content-Type: application/json", "Content-Length: -1"],
        )
        self.assertEqual(status, 400)
        self.assert_error(
            json.loads(body),
            "ui.body.required",
            "a JSON object is required",
        )

    def test_malformed_json_and_utf8_are_rejected(self) -> None:
        for payload in (b"{not json", b"\xff\xfe"):
            with self.subTest(payload=payload):
                status, _headers, body = self.request(
                    "/api/v1/workspace/forget",
                    method="POST",
                    body=payload,
                    content_type="application/json",
                    origin=self.origin,
                )
                self.assertEqual(status, 400)
                self.assert_error(
                    json.loads(body),
                    "ui.body.invalid",
                    "request body is not valid JSON",
                )

    def test_non_object_json_is_rejected(self) -> None:
        for payload in (b"[]", b"null", b"42", b'"text"'):
            with self.subTest(payload=payload):
                status, _headers, body = self.request(
                    "/api/v1/workspace/forget",
                    method="POST",
                    body=payload,
                    content_type="application/json",
                    origin=self.origin,
                )
                self.assertEqual(status, 400)
                self.assert_error(
                    json.loads(body),
                    "ui.body.object_required",
                    "request body must be a JSON object",
                )

    def test_body_size_limit_is_exact(self) -> None:
        for size in (65536, 65537):
            with self.subTest(size=size):
                payload = sized_repo_body(size)
                self.assertEqual(len(payload), size)
                status, _headers, body = self.request(
                    "/api/v1/workspace/forget",
                    method="POST",
                    body=payload,
                    content_type="application/json",
                    origin=self.origin,
                )
                document = json.loads(body)
                if size == 65536:
                    self.assertEqual(status, 404)
                    self.assert_error(
                        document,
                        "ui.workspace.repo_not_found",
                        "no such repo in the workspace",
                    )
                else:
                    self.assertEqual(status, 413)
                    self.assert_error(
                        document,
                        "ui.body.too_large",
                        "request body is too large",
                    )


class RouteAndIDErrorTests(UiErrorServerTestCase):
    def test_unknown_api_route_is_a_404_json_error(self) -> None:
        status, headers, body = self.request("/api/v1/does-not-exist")
        self.assertEqual(status, 404)
        self.assert_security_headers(headers)
        self.assert_error(
            json.loads(body),
            "ui.route.not_found",
            "/api/v1/does-not-exist",
        )

    def test_unknown_repo_ids_are_404_for_every_route_family(self) -> None:
        paths = (
            "/api/v1/repos/r-missing",
            "/api/v1/repos/r-missing/status",
            "/api/v1/repos/r-missing/home",
            "/api/v1/repos/r-missing/r3",
            "/api/v1/repos/r-missing/adoption",
            "/api/v1/repos/r-missing/admissions/1",
        )
        for path in paths:
            with self.subTest(path=path):
                status, _headers, body = self.request(path)
                self.assertEqual(status, 404)
                self.assert_error(
                    json.loads(body),
                    "ui.repo.not_found",
                    "no such repo in the workspace",
                )

    def test_unknown_admission_sequence_is_a_404_error(self) -> None:
        status, _headers, body = self.request(
            f"/api/v1/repos/{self.repo_id}/admissions/999"
        )
        self.assertEqual(status, 404)
        self.assert_error(
            json.loads(body),
            "ui.admission.not_found",
            "no such ledger event",
        )

    def test_route_pattern_rejects_traversal_and_extra_segments(self) -> None:
        cases = (
            ("/api/v1/repos/../home", "ui.repo.not_found", "no such repo in the workspace"),
            ("/api/v1/repos/%2e%2e/home", "ui.route.not_found", "/api/v1/repos/%2e%2e/home"),
            (
                "/api/v1/repos/r-abc/status/extra",
                "ui.route.not_found",
                "/api/v1/repos/r-abc/status/extra",
            ),
        )
        for path, code, message in cases:
            with self.subTest(path=path):
                status, _headers, body = self.request(path)
                self.assertEqual(status, 404)
                self.assert_error(json.loads(body), code, message)


class WorkspaceValidationErrorTests(UiErrorServerTestCase):
    def test_forget_and_active_require_a_string_repo_id(self) -> None:
        for path in ("/api/v1/workspace/forget", "/api/v1/workspace/active"):
            for document in ({}, {"repo_id": ""}, {"repo_id": 7}, {"repo_id": None}):
                with self.subTest(path=path, document=document):
                    status, _headers, body = self.post_json(path, document)
                    self.assertEqual(status, 400)
                    self.assert_error(
                        json.loads(body),
                        "ui.workspace.repo_required",
                        "repo_id is required",
                    )

    def test_add_repo_requires_a_non_blank_path(self) -> None:
        for document in ({}, {"path": ""}, {"path": "   "}, {"path": 3}):
            with self.subTest(document=document):
                status, _headers, body = self.post_json(
                    "/api/v1/workspace/repos", document
                )
                self.assertEqual(status, 400)
                self.assert_error(
                    json.loads(body),
                    "ui.workspace.source_required",
                    "a repository URL or local path is required",
                )

    def test_add_repo_rejects_a_missing_or_non_checkout_directory(self) -> None:
        missing = Path(self.tmp.name) / "missing-checkout"
        status, _headers, body = self.post_json(
            "/api/v1/workspace/repos", {"path": str(missing)}
        )
        self.assertEqual(status, 400)
        self.assert_error(
            json.loads(body),
            "ui.workspace.path_missing",
            "local repository path does not exist",
        )

        plain = Path(self.tmp.name) / "plain-directory"
        plain.mkdir()
        status, _headers, body = self.post_json(
            "/api/v1/workspace/repos", {"path": str(plain)}
        )
        self.assertEqual(status, 400)
        self.assert_error(
            json.loads(body),
            "ui.workspace.path_invalid",
            "local path is not a git checkout or change-harness repository",
        )

    def test_add_repo_rejects_an_embedded_nul_path(self) -> None:
        status, _headers, body = self.post_json(
            "/api/v1/workspace/repos", {"path": "/tmp/\u0000bad"}
        )
        self.assertEqual(status, 400)
        self.assert_error(
            json.loads(body),
            "ui.workspace.source_invalid",
            "repository source contains a NUL",
        )
        self.assertNotIn(b"\x00", body)

    def test_adding_the_same_checkout_focuses_instead_of_duplicating(self) -> None:
        first_status, _headers, first_body = self.post_json(
            "/api/v1/workspace/repos", {"path": str(self.root)}
        )
        self.assertEqual(first_status, 201)
        first = json.loads(first_body)
        self.assertEqual(first["repo"]["repo_id"], self.repo_id)
        second_status, _headers, second_body = self.post_json(
            "/api/v1/workspace/repos", {"path": str(self.root)}
        )
        self.assertEqual(second_status, 201)
        second = json.loads(second_body)
        self.assertEqual(second["repo"]["repo_id"], self.repo_id)
        self.assertEqual(len(self.server.workspace.entries()), 1)
        self.assertEqual(self.server.workspace.active().repo_id, self.repo_id)

    def test_forgetting_twice_removes_once_then_reports_not_found(self) -> None:
        extra = Path(self.tmp.name) / "extra-checkout"
        extra.mkdir()
        (extra / ".git").mkdir()
        entry = self.server.workspace.add(extra, "acme/extra-checkout")
        status, _headers, body = self.post_json(
            "/api/v1/workspace/forget", {"repo_id": entry.repo_id}
        )
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(document["schema"], "change-harness/workspace-forget/v0.1")
        self.assertEqual(document["repo_id"], entry.repo_id)
        status, _headers, body = self.post_json(
            "/api/v1/workspace/forget", {"repo_id": entry.repo_id}
        )
        self.assertEqual(status, 404)
        self.assert_error(
            json.loads(body),
            "ui.workspace.repo_not_found",
            "no such repo in the workspace",
        )

    def test_activating_an_unknown_repo_is_a_404_error(self) -> None:
        status, _headers, body = self.post_json(
            "/api/v1/workspace/active", {"repo_id": "r-missing"}
        )
        self.assertEqual(status, 404)
        self.assert_error(
            json.loads(body),
            "ui.workspace.repo_not_found",
            "unknown repo: r-missing",
        )


class PreviewValidationErrorTests(UiErrorServerTestCase):
    def test_scaffold_requires_a_boolean_preview(self) -> None:
        for document in ({}, {"preview": "false"}, {"preview": 0}, {"preview": []}):
            with self.subTest(document=document):
                status, _headers, body = self.post_json(
                    f"/api/v1/repos/{self.repo_id}/actions/scaffold", document
                )
                self.assertEqual(status, 400)
                self.assert_error(
                    json.loads(body),
                    "ui.action.invalid_preview",
                    "scaffold preview must be a JSON boolean",
                )

    def test_scaffold_unknown_repo_is_a_404_error(self) -> None:
        status, _headers, body = self.post_json(
            "/api/v1/repos/r-missing/actions/scaffold", {"preview": True}
        )
        self.assertEqual(status, 404)
        self.assert_error(
            json.loads(body),
            "ui.repo.not_found",
            "no such repo in the workspace",
        )

    def test_scaffold_write_requires_a_preview_token(self) -> None:
        for document in (
            {"preview": False},
            {"preview": False, "preview_token": ""},
            {"preview": False, "preview_token": 123},
        ):
            with self.subTest(document=document):
                status, _headers, body = self.post_json(
                    f"/api/v1/repos/{self.repo_id}/actions/scaffold", document
                )
                self.assertEqual(status, 400)
                self.assert_error(
                    json.loads(body),
                    "ui.action.preview_required",
                    "confirming a write requires a preview token; run preview first",
                )

    def test_malformed_or_forged_preview_tokens_are_rejected(self) -> None:
        cases = (
            ("not-a-token", "preview token is malformed"),
            ("body.signature.extra", "preview token is malformed"),
            ("e30.AAAA", "preview token signature rejected"),
        )
        for token, message in cases:
            with self.subTest(token=token):
                status, _headers, body = self.post_json(
                    f"/api/v1/repos/{self.repo_id}/actions/scaffold",
                    {"preview": False, "preview_token": token},
                )
                self.assertEqual(status, 400)
                self.assert_error(json.loads(body), "ui.action.preview_invalid", message)


class DisabledFeatureTests(UiErrorServerTestCase):
    def test_meta_reports_the_disabled_capabilities(self) -> None:
        status, _headers, body = self.request("/api/v1/meta")
        self.assertEqual(status, 200)
        document = json.loads(body)
        self.assertEqual(
            document["capabilities"],
            {
                "observe": True,
                "doctor_local": True,
                "onboard_plan": True,
                "actions": True,
                "action_scope": "local-scaffold",
                "secrets": False,
                "remote_github": False,
            },
        )
        self.assertEqual(document["api"]["read_only"], True)
        self.assertEqual(document["api"]["network"], False)
        self.assertEqual(document["security"]["writes_repository"], "explicit-preview")
        self.assertEqual(document["security"]["secrets_in_browser"], False)

    def test_write_methods_on_read_only_routes_are_refused(self) -> None:
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            with self.subTest(method=method):
                status, headers, body = self.request(
                    "/api/v1/workspace", method=method
                )
                self.assertEqual(status, 405)
                self.assertEqual(headers["Allow"], "GET")
                self.assert_error(
                    json.loads(body),
                    "ui.method.not_allowed",
                    "This console is read-only; use GET.",
                )


class RequestErrorMappingTests(UiErrorServerTestCase):
    def test_route_builder_exception_maps_to_a_generic_500(self) -> None:
        def explode(_context: object) -> dict[str, object]:
            raise RuntimeError(f"builder exploded at {self.root}")

        buffer = io.StringIO()
        with mock.patch.object(
            ui_server, "api_routes", return_value={"/api/v1/status": explode}
        ), contextlib.redirect_stderr(buffer):
            status, headers, body = self.request("/api/v1/status")
        self.assertEqual(status, 500)
        self.assert_security_headers(headers)
        self.assert_error(
            json.loads(body),
            "ui.route.failed",
            "the local builder failed; run the CLI for the full diagnostic",
        )
        self.assertNotIn(str(self.root), body.decode("utf-8"))
        self.assertNotIn("builder exploded", buffer.getvalue())
        self.assertIn("ch ui: route failed: RuntimeError", buffer.getvalue())

    def test_builder_error_document_maps_to_a_500(self) -> None:
        document = {
            "schema": ERROR_SCHEMA,
            "error": {"code": "ui.meta.failed", "message": "meta is unavailable"},
        }
        with mock.patch.object(
            ui_server,
            "api_routes",
            return_value={"/api/v1/meta": lambda _context: document},
        ):
            status, _headers, body = self.request("/api/v1/meta")
        self.assertEqual(status, 500)
        self.assert_error(
            json.loads(body),
            "ui.meta.failed",
            "meta is unavailable",
        )

    def test_malformed_request_line_maps_to_the_json_envelope(self) -> None:
        status, headers, body = self.raw_exchange(b"BAD\r\n\r\n")
        self.assertEqual(status, 400)
        self.assertEqual(headers["content-type"], "application/json; charset=utf-8")
        self.assertIn("content-security-policy", headers)
        document = json.loads(body)
        self.assert_error(document, "ui.http.invalid")
        self.assertTrue(document["error"]["message"])


class ServerLifecycleErrorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        write(self.root / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        (self.root / ".git").mkdir(parents=True)

    def test_create_server_refuses_a_non_loopback_bind(self) -> None:
        for host in ("0.0.0.0", "127.0.0.2", "localhost"):
            with self.subTest(host=host):
                with self.assertRaisesRegex(
                    ValueError, "the local console binds 127.0.0.1 only"
                ):
                    ui_server.create_server(self.root, REPO_SLUG, host=host)

    def test_registry_registration_failure_does_not_stop_startup(self) -> None:
        with mock.patch.object(
            ui_server.Workspace,
            "add",
            side_effect=ui_server.WorkspaceError("registry is read-only"),
        ):
            server = ui_server.create_server(
                self.root,
                REPO_SLUG,
                port=0,
                token=TOKEN,
                workspace_path=Path(self.tmp.name) / "workspace.json",
            )
        try:
            self.assertEqual(server.context.root, self.root.resolve())
            self.assertEqual(server.context.repo, REPO_SLUG)
            self.assertEqual(server.workspace.entries(), [])
        finally:
            server.server_close()

    def test_serve_propagates_a_startup_failure_before_opening_a_browser(self) -> None:
        with mock.patch.object(
            ui_server, "create_server", side_effect=OSError("address already in use")
        ), mock.patch.object(ui_server.webbrowser, "open") as open_browser:
            with self.assertRaisesRegex(OSError, "address already in use"):
                ui_server.serve(self.root, REPO_SLUG)
        open_browser.assert_not_called()

    def test_browser_failure_and_interrupt_stop_cleanly(self) -> None:
        server = mock.Mock()
        server.server_address = ("127.0.0.1", 45123)
        server.token = "fake-token"
        server.serve_forever.side_effect = KeyboardInterrupt
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(
            ui_server, "create_server", return_value=server
        ), mock.patch.object(
            ui_server.webbrowser, "open", side_effect=RuntimeError("no browser")
        ), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = ui_server.serve(self.root, REPO_SLUG, open_browser=True)
        self.assertEqual(code, 0)
        server.server_close.assert_called_once_with()
        self.assertIn("http://127.0.0.1:45123/#token=fake-token", stdout.getvalue())
        self.assertIn("could not open a browser; use the URL above", stderr.getvalue())
        self.assertIn("ch ui: stopped", stderr.getvalue())

    def test_serving_failure_still_closes_the_server(self) -> None:
        server = mock.Mock()
        server.server_address = ("127.0.0.1", 45124)
        server.token = "fake-token"
        server.serve_forever.side_effect = RuntimeError("serve failed")
        with mock.patch.object(
            ui_server, "create_server", return_value=server
        ), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "serve failed"):
                ui_server.serve(self.root, REPO_SLUG, open_browser=False)
        server.server_close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
