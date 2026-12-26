"""Standard-library authenticated GitLab webhook receiver for private labs.

Starts a small HTTP server on a deployment-controlled host/port.  Each POST to
``/webhooks/gitlab`` verifies ``X-Gitlab-Token`` before parsing, deduplicates the
event durably by delivery digest, runs the injected deployment gate, and
publishes the commit status through the control-plane service.  It never logs
raw payloads, tokens, or response bodies.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import signal
import sys
import threading
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import quote

from change_harness.hosts.gitlab_events import GitLabEventStore
from change_harness.hosts.host_contract import Decision, HostEvent

from .clients import DEFAULT_GITLAB_API_BASE, HostClient, UrllibTransport
from .service import ControlPlaneService
from .settings import ConfigurationError, Settings
from .webhooks import dispatch_webhook

SCHEMA = "change-harness/gitlab-webhook-server/v0.1"
MAX_BODY = 2 * 1024 * 1024


class GitLabWebhookServerError(RuntimeError):
    """The webhook server cannot be configured safely."""


def load_gate(spec: str) -> Any:
    if not isinstance(spec, str) or not spec.strip():
        raise GitLabWebhookServerError("gate module is required (module:attribute)")
    text = spec.strip()
    sep = ":" if ":" in text else "."
    if sep not in text:
        raise GitLabWebhookServerError("gate module must be module:attribute")
    module_name, attribute = text.rsplit(sep, 1)
    if not module_name or not attribute:
        raise GitLabWebhookServerError("gate module reference is invalid")
    try:
        module = importlib.import_module(module_name)
        candidate = getattr(module, attribute)
    except Exception:
        raise GitLabWebhookServerError("gate module could not be loaded") from None
    if not callable(candidate):
        raise GitLabWebhookServerError("gate reference is not callable")
    return candidate


def build_service(
    settings: Settings,
    gate: Any,
    *,
    transport: Any = None,
) -> ControlPlaneService:
    api_transport = transport or UrllibTransport()
    host = HostClient(
        api_transport,
        gitlab_api_base=settings.gitlab_api_base or DEFAULT_GITLAB_API_BASE,
        gitlab_target_url_prefix=settings.gitlab_target_url,
    )
    return ControlPlaneService(settings, gate=gate, host_client=host)


class GitLabWebhookServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        settings: Settings,
        service: ControlPlaneService,
        store: GitLabEventStore,
        transport: Any = None,
    ) -> None:
        self.settings = settings
        self.service = service
        self.store = store
        self.transport = transport or UrllibTransport()
        super().__init__(address, _Handler)


class _Handler(BaseHTTPRequestHandler):
    server: GitLabWebhookServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _write(self, status: int, body: Mapping[str, Any]) -> None:
        raw = json.dumps(body, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/healthz":
            self._write(
                200,
                {
                    "schema": SCHEMA,
                    "ok": True,
                    "provider": "gitlab",
                    "project": self.server.settings.gitlab_project,
                },
            )
            return
        self._write(404, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") != "/webhooks/gitlab":
            self._write(404, {"ok": False, "error": "not found"})
            return
        length = self.headers.get("Content-Length")
        if length is None or not length.isdigit():
            self._write(400, {"ok": False, "error": {"code": "invalid_request"}})
            return
        size = int(length)
        if size <= 0 or size > MAX_BODY:
            self._write(413, {"ok": False, "error": {"code": "invalid_size"}})
            return
        body = self.rfile.read(size)
        headers = {key: value for key, value in self.headers.items()}
        try:
            body = _enrich_merge_request_body(
                body, headers, self.server.settings, self.server.transport
            )
        except Exception:
            self._write(
                502, {"ok": False, "error": {"code": "enrichment_failed"}}
            )
            return
        try:
            dispatched = dispatch_webhook(
                "gitlab", headers, body, self.server.settings
            )
        except Exception:
            self._write(
                500, {"ok": False, "error": {"code": "internal_error"}}
            )
            return
        if not dispatched.get("ok"):
            status = 403 if dispatched.get("error", {}).get("code") in {
                "invalid_token",
                "verification_failed",
            } else 400
            self._write(status, dispatched)
            return
        if dispatched.get("ignored"):
            self._write(200, dispatched)
            return
        try:
            raw_event = dispatched["event"]
            event = (
                raw_event
                if isinstance(raw_event, HostEvent)
                else HostEvent(**raw_event)
            )
            raw_default = dispatched["decision"]
            default = (
                raw_default
                if isinstance(raw_default, Decision)
                else Decision(**raw_default)
            )
        except Exception:
            self._write(
                500, {"ok": False, "error": {"code": "internal_error"}}
            )
            return
        try:
            first = self.server.store.record(event)
            if not first:
                self._write(200, {"ok": True, "duplicate": True})
                return
            result = self.server.service.handle_event(event, default)
        except Exception:
            self._write(
                500, {"ok": False, "error": {"code": "publish_error"}}
            )
            return
        status = 200 if result.get("ok") else 400
        self._write(status, result)


def _enrich_merge_request_body(
    body: bytes,
    headers: Mapping[str, str],
    settings: Settings,
    transport: Any,
) -> bytes:
    """Fill diff_refs from the GitLab API when a real MR webhook omits them."""

    event = next(
        (
            value
            for key, value in headers.items()
            if key.lower() == "x-gitlab-event"
        ),
        "",
    )
    if "merge request" not in event.casefold():
        return body
    try:
        payload = json.loads(body.decode("utf-8"))
    except Exception:
        return body
    if not isinstance(payload, Mapping):
        return body
    attributes = payload.get("object_attributes")
    if not isinstance(attributes, Mapping) or isinstance(
        attributes.get("diff_refs"), Mapping
    ):
        return body
    project = payload.get("project")
    if not isinstance(project, Mapping):
        return body
    iid = attributes.get("iid")
    project_id = project.get("id")
    project_path = project.get("path_with_namespace")
    if not isinstance(iid, int) or iid <= 0:
        return body
    token = settings.gitlab_api_token
    if not token:
        return body
    api_base = (settings.gitlab_api_base or DEFAULT_GITLAB_API_BASE).rstrip("/")
    project_ref = (
        str(project_id)
        if isinstance(project_id, int) and project_id > 0
        else quote(str(project_path), safe="")
    )
    url = f"{api_base}/projects/{project_ref}/merge_requests/{iid}"
    response = transport.request(
        "GET",
        url,
        headers={
            "PRIVATE-TOKEN": token,
            "Accept": "application/json",
            "User-Agent": "change-harness-gitlab-webhook-server",
        },
        body=None,
        timeout=5.0,
    )
    status = getattr(response, "status", None)
    raw = getattr(response, "body", None)
    if status != 200 or not isinstance(raw, (bytes, bytearray, memoryview)):
        raise ValueError("GitLab MR enrichment failed")
    mr = json.loads(bytes(raw).decode("utf-8"))
    diff_refs = mr.get("diff_refs") if isinstance(mr, Mapping) else None
    if not isinstance(diff_refs, Mapping):
        raise ValueError("GitLab MR has no diff_refs")
    mutable = dict(payload)
    new_attrs = dict(attributes)
    new_attrs["diff_refs"] = dict(diff_refs)
    mutable["object_attributes"] = new_attrs
    return json.dumps(mutable, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Private GitLab webhook receiver")
    parser.add_argument(
        "--gate-module",
        default=os.environ.get("CHANGE_HARNESS_GATE_MODULE"),
        help="deployment gate callable as module:attribute",
    )
    parser.add_argument("--host", default=os.environ.get("CHANGE_HARNESS_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("CHANGE_HARNESS_PORT", "18180")))
    parser.add_argument(
        "--state",
        default=os.environ.get(
            "CHANGE_HARNESS_GITLAB_STATE", "/state/gitlab-events.sqlite"
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        gate = load_gate(str(args.gate_module or ""))
        settings = Settings.from_env()
        transport = UrllibTransport()
        service = build_service(settings, gate, transport=transport)
        store = GitLabEventStore(args.state)
    except (GitLabWebhookServerError, ConfigurationError, RuntimeError, ValueError) as exc:
        sys.stderr.write(f"gitlab webhook server: {exc}\n")
        return 2
    try:
        server = GitLabWebhookServer(
            (args.host, int(args.port)),
            settings=settings,
            service=service,
            store=store,
            transport=transport,
        )
    except OSError:
        sys.stderr.write("gitlab webhook server: could not bind listen address\n")
        store.close()
        return 2
    stop = threading.Event()

    def _stop(*_args: object) -> None:
        stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _stop)
        except (ValueError, OSError):
            pass
    sys.stdout.write(
        json.dumps(
            {
                "schema": SCHEMA,
                "listening": f"{args.host}:{args.port}",
                "project": settings.gitlab_project,
            },
            sort_keys=True,
        )
        + "\n"
    )
    sys.stdout.flush()
    try:
        server.serve_forever()
    finally:
        server.server_close()
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "GitLabWebhookServer",
    "GitLabWebhookServerError",
    "SCHEMA",
    "build_parser",
    "build_service",
    "load_gate",
    "main",
]
