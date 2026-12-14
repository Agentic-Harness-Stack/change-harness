#!/usr/bin/env python3
"""Serve the real Remote UI from ``services/control-plane`` for Playwright.

This is a local authenticated test server.  It imports the production
``RemoteUI`` router and the production page renderers, injects deterministic
read-only data through the same provider seams the control-plane tests use,
and issues a real signed session through the production OAuth adapter.

It deliberately does *not* implement a GitHub OAuth callback.  The browser
suite exercises the real login landing page and the real login-start redirect;
the exchange with GitHub is the one boundary that needs a live OAuth app and
HTTPS.  Everything after authentication is the real server-rendered UI.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
for candidate in (REPO_ROOT / "services/control-plane/src", REPO_ROOT / "src"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from control_plane import app as app_module  # noqa: E402
from control_plane import auth, settings, tenancy, web  # noqa: E402
from control_plane.persistence import StoreError  # noqa: E402

TENANT = "tenant-ui-browser"
OPERATOR = "operator-ui-browser"
REPO = "acme/remote-ui"
EVIDENCE_DIGEST = "sha256:" + "a" * 64
PERMIT_DIGEST = "sha256:" + "b" * 64
AUDIT_DIGEST = "sha256:" + "c" * 64
EVIDENCE_URL = "https://evidence.example.test/run/ui-browser"
BASE_SHA = "1" * 40
HEAD_SHA = "2" * 40
TREE_SHA = "3" * 40
SECRET_TOKEN = "ghp_" + "d" * 40
SECRET_PATH = "/Users/example/private/checkout"
SECRET_PRIVATE_KEY = "-----BEGIN PRIVATE KEY-----"
SCENARIOS = ("default", "empty-evidence", "store-error")


def data_provider(scenario: str):
    def provider(_session: object) -> dict[str, object]:
        if scenario == "store-error":
            raise StoreError("fixture store unavailable")
        evidence = [
            {
                "title": "Gate run",
                "href": EVIDENCE_URL,
                "status": "pass",
                "fresh": True,
                "digest": EVIDENCE_DIGEST,
            },
            {
                "title": "Root pin",
                "href": "/ui/evidence",
                "status": "pass",
                "fresh": True,
                "digest": AUDIT_DIGEST,
            },
        ]
        if scenario == "empty-evidence":
            evidence = []
        return {
            "tenant_id": TENANT,
            "repo": REPO,
            "reviewer_status": "approved",
            "grant_status": "granted",
            "verification_status": "verified",
            "evidence": evidence,
            "config": {
                "check_name": "change-harness/verdict",
                "mode": "shadow",
                "publish_enabled": True,
                "profile": "profiles/change-harness.json",
                "token": SECRET_TOKEN,
                "workspace_path": SECRET_PATH,
                "private_key": SECRET_PRIVATE_KEY,
                "default_branch": SECRET_PATH,
                "trust_policy": SECRET_TOKEN,
                "trust_root": SECRET_PRIVATE_KEY,
            },
        }

    return provider



def audit_reader(_session: object) -> list[dict[str, object]]:
    return [
        {
            "seq": "7",
            "timestamp": "2026-12-11T08:00:00Z",
            "actor": OPERATOR,
            "action": "login",
            "target": REPO,
            "result": "success",
            "digest": AUDIT_DIGEST,
        },
        {
            "seq": "8",
            "timestamp": "2026-12-11T08:01:00Z",
            "actor": OPERATOR,
            "action": "publish_status",
            "target": REPO,
            "result": "pass",
            "digest": AUDIT_DIGEST,
        },
    ]


def publication_provider(_session: object) -> dict[str, object]:
    return {
        "tenant_id": TENANT,
        "repo": REPO,
        "publications": [
            {
                "delivery_id": "delivery-ui-browser",
                "state": "pending",
                "provider": "github",
                "repo": REPO,
                "change_id": "pr-42",
                "base_sha": BASE_SHA,
                "head_sha": HEAD_SHA,
                "tree_sha": TREE_SHA,
                "policy_digest": EVIDENCE_DIGEST,
                "evidence_digest": EVIDENCE_DIGEST,
                "permit_digest": PERMIT_DIGEST,
                "created_at": "2026-12-11T08:00:00Z",
            }
        ],
        "publisher": {
            "published": True,
            "status": "success",
            "check_name": "change-harness/verdict",
            "reasons": ["gate evidence verified"],
            "result": {
                "evidence_digest": EVIDENCE_DIGEST,
                "permit_digest": PERMIT_DIGEST,
            },
        },
        "decisions": [
            {
                "seq": "12",
                "timestamp": "2026-12-11T08:01:00Z",
                "actor": OPERATOR,
                "action": "publish_status",
                "verdict": "pass",
                "risk": "R0",
                "check_name": "change-harness/verdict",
                "target": REPO,
                "evidence_digest": EVIDENCE_DIGEST,
                "permit_digest": PERMIT_DIGEST,
                "reasons": ["publication verified"],
            }
        ],
    }


def exchange_code(_code: str) -> object:
    raise RuntimeError(
        "the browser fixture does not exchange a live GitHub OAuth code"
    )


def build_ui(scenario: str = "default") -> tuple[object, str]:
    oauth = auth.GitHubOAuth(
        auth.GitHubOAuthConfig(
            client_id="ui-browser-client-id",
            redirect_uri="http://127.0.0.1/ui/callback",
            state_secret=secrets.token_bytes(32),
            session_secret=secrets.token_bytes(32),
            client_secret=secrets.token_bytes(32),
            scope="read:user",
            state_ttl_seconds=300,
            session_ttl_seconds=3600,
        )
    )
    binding = tenancy.TenantBinding(tenant_id=TENANT, provider="github", repo=REPO)
    ui = web.RemoteUI(
        oauth,
        binding,
        exchange_code=exchange_code,
        data_provider=data_provider(scenario),
        audit_reader=audit_reader,
        publication_provider=publication_provider,
    )
    token = oauth.issue_session(OPERATOR, TENANT)
    return ui, token


def tls_files() -> tuple[Path, Path]:
    directory = Path(tempfile.mkdtemp(prefix="ui-remote-tls-"))
    key = directory / "key.pem"
    cert = directory / "cert.pem"
    subprocess.run(
        (
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ),
        check=True,
        capture_output=True,
    )
    return cert, key


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="default")
    args = parser.parse_args(argv)

    import uvicorn

    ui, session_token = build_ui(args.scenario)
    config = settings.Settings(
        github_webhook_secret=secrets.token_urlsafe(24),
        expected_repo=REPO,
    )
    application = app_module.create_app(config, ui=ui)
    port = free_port()
    scheme = "http"
    tls: dict[str, str] = {}
    if os.environ.get("CH_UI_TEST_TLS") == "1":
        cert, key = tls_files()
        tls = {"ssl_certfile": str(cert), "ssl_keyfile": str(key)}
        scheme = "https"
    server = uvicorn.Server(
        uvicorn.Config(
            application,
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
            **tls,
        )
    )
    server.install_signal_handlers = lambda: None  # handled below

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        if time.monotonic() > deadline:
            raise SystemExit("the Remote UI fixture server did not start")
        time.sleep(0.02)

    print(
        "READY "
        + json.dumps(
            {
                "url": f"{scheme}://127.0.0.1:{port}",
                "session": {
                    "name": web.SESSION_COOKIE_NAME,
                    "value": session_token,
                    "domain": "127.0.0.1",
                    "path": "/",
                    "secure": True,
                    "httpOnly": True,
                    "sameSite": "Lax",
                },
                "tenant": TENANT,
                "repo": REPO,
                "operator": OPERATOR,
                "scenario": args.scenario,
                "redaction": {
                    "token": SECRET_TOKEN,
                    "path": SECRET_PATH,
                    "private_key_marker": SECRET_PRIVATE_KEY,
                },
            },
            sort_keys=True,
        ),
        flush=True,
    )

    stopping = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping.is_set():
        stopping.wait(0.2)
    server.should_exit = True
    thread.join(timeout=10)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
