#!/usr/bin/env python3
"""Start the real local UI server with an offline GitHub manifest exchange.

The server, callback route, state files, and secure local SecretStore are the
production code paths. Only the outbound GitHub manifest conversion HTTP call
is replaced with a deterministic fake response so browser tests stay offline.
"""

from __future__ import annotations

import argparse
import json
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from change_harness.hosts.github_settings import HttpResponse
from change_harness.local_ui.server import create_server

READY_PREFIX = "READY "
TOKEN = "identity-browser-fixture-token"
REPO = "acme/demo"
APP_TEMPLATE = Path(__file__).resolve().parents[3] / "root" / "apps.example.yaml"
CONFIG = """\
schema: change-harness/consumer/v0.1
repo: acme/demo
mode: shadow
layout: lightweight
autonomy: R0
profile: profiles/change-harness.json
"""
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "identity-browser-fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}
REMOTES = {
    "github": "https://github.com/acme/demo.git",
    "gitlab": "https://gitlab.com/acme/demo.git",
    "gerrit": "https://gerrit.example.org/acme/demo",
}
MARKERS = {
    "adjudicator": "BROWSER-PRIVATE-KEY-ADJUDICATOR",
    "merger": "BROWSER-PRIVATE-KEY-MERGER",
}


class FakeGitHubTransport:
    def __init__(self) -> None:
        self.requests: list[str] = []

    def request(self, method, url, token, payload=None):
        self.requests.append(url)
        role = "merger" if "merger" in url else "adjudicator"
        app_id = 22222 if role == "merger" else 11111
        if role == "merger":
            permissions = {
                "actions": "read",
                "checks": "read",
                "contents": "write",
                "metadata": "read",
                "pull_requests": "write",
            }
            slug = "acme-change-harness-merger"
        else:
            permissions = {
                "checks": "write",
                "contents": "read",
                "metadata": "read",
                "pull_requests": "read",
            }
            slug = "acme-change-harness-adjudicator"
        return HttpResponse(
            201,
            {
                "id": app_id,
                "slug": slug,
                "client_id": f"Iv-{role}",
                "client_secret": f"BROWSER-CLIENT-SECRET-{role}",
                "pem": (
                    "-----BEGIN RSA PRIVATE KEY-----\n"
                    f"{MARKERS[role]}\n"
                    "-----END RSA PRIVATE KEY-----"
                ),
                "webhook_secret": f"BROWSER-WEBHOOK-SECRET-{role}",
                "html_url": f"https://github.com/apps/{slug}",
                "owner": {"login": "acme"},
                "permissions": permissions,
            },
        )


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def prepare_checkout(root: Path, host: str) -> None:
    git(root, "init", "-q")
    git(root, "config", "user.email", "identity-browser@example.test")
    git(root, "config", "user.name", "Identity Browser Fixture")
    write(root / "change-harness.yaml", CONFIG)
    write(
        root / "profiles" / "change-harness.json",
        json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
    )
    write(root / "root" / "apps.yaml", APP_TEMPLATE.read_text(encoding="utf-8"))
    remote = REMOTES.get(host)
    if remote:
        git(root, "remote", "add", "origin", remote)
    git(root, "add", ".")
    git(root, "commit", "-qm", "identity fixture checkout")
    git(root, "branch", "-m", "main")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--host", choices=("github", "gitlab", "gerrit", "unknown"), default="github"
    )
    args = parser.parse_args(argv)

    stopping = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    with tempfile.TemporaryDirectory(prefix="ch-identity-ui-") as temporary:
        base = Path(temporary)
        root = base / "repo"
        root.mkdir()
        prepare_checkout(root, args.host)
        workspace = base / "workspace.json"
        state_dir = base / "identity-state"
        transport = FakeGitHubTransport()
        server = create_server(
            root,
            REPO,
            port=0,
            token=TOKEN,
            workspace_path=workspace,
            identity_state_dir=state_dir,
            identity_transport=transport,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        entry = server.workspace.entries()[0]
        print(
            READY_PREFIX
            + json.dumps(
                {
                    "url": f"http://127.0.0.1:{port}/#token={TOKEN}",
                    "origin": f"http://127.0.0.1:{port}",
                    "callback": f"http://127.0.0.1:{port}/identity/callback",
                    "token": TOKEN,
                    "root": str(root),
                    "workspace": str(workspace),
                    "state_dir": str(state_dir),
                    "repo_id": entry.repo_id,
                    "repo": REPO,
                    "host": args.host,
                },
                sort_keys=True,
            ),
            flush=True,
        )
        try:
            while not stopping.is_set():
                stopping.wait(0.2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
