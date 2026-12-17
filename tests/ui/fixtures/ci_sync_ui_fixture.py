#!/usr/bin/env python3
"""Start the real local UI server with offline CI and environment fakes.

The production HTTP routes, CI binding store, environment sync preview/confirm
state machine, and local SecretStore paths are all exercised. Only outbound
GitHub API/CLI calls are replaced with deterministic fakes so browser tests
stay offline and never read real credentials or secret values.
"""

from __future__ import annotations

import argparse
import json
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from change_harness.hosts.ci_binding import DEFAULT_API_BASE
from change_harness.hosts.environment_sync import (
    ADMISSION_SIGNING_SECRET_NAMES,
    DEFAULT_SIGNING_SECRET_REFERENCES,
    AdminAuthStatus,
    DeploymentBranchPolicy,
    EnvironmentState,
)
from change_harness.hosts.github_settings import HttpResponse
from change_harness.hosts.identity import MemorySecretStore, SecretReference
from change_harness.local_ui.server import create_server

READY_PREFIX = "READY "
TOKEN = "ci-sync-browser-fixture-token"
REPO = "acme/demo"
ADJUDICATOR_KEY_REF = SecretReference("local", "github/adjudicator/11111/private-key")
MERGER_KEY_REF = SecretReference("local", "github/merger/33333/private-key")
CI_TOKEN = "ghs_ciSyncBrowserFixtureSecretInstallationToken123456"
SECRET_MARKERS = {
    "CHANGE_HARNESS_APP_ID": "11111",
    "CHANGE_HARNESS_INSTALLATION_ID": "22222",
    "CHANGE_HARNESS_APP_PRIVATE_KEY": (
        "-----BEGIN RSA PRIVATE KEY-----\nBROWSER-APP-PRIVATE-KEY-MARKER\n"
        "-----END RSA PRIVATE KEY-----"
    ),
    "CHANGE_HARNESS_MERGER_APP_ID": "33333",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID": "44444",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY": (
        "-----BEGIN RSA PRIVATE KEY-----\nBROWSER-MERGER-PRIVATE-KEY-MARKER\n"
        "-----END RSA PRIVATE KEY-----"
    ),
    "CHANGE_HARNESS_EVIDENCE_KEY": "BROWSER-EVIDENCE-KEY-MARKER",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD": "BROWSER-EVIDENCE-PASSWORD-MARKER",
    "CHANGE_HARNESS_PERMIT_KEY": "BROWSER-PERMIT-KEY-MARKER",
    "CHANGE_HARNESS_PERMIT_PASSWORD": "BROWSER-PERMIT-PASSWORD-MARKER",
}
CONFIG = """\
schema: change-harness/consumer/v0.1
repo: acme/demo
mode: shadow
layout: lightweight
autonomy: R0
profile: profiles/change-harness.json
branch: main
environment:
  name: admission
  deployment_branch: main
  can_admins_bypass: false
"""
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "ci-sync-browser-fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}
APPS = """\
apps:
  - slug: acme-change-harness-adjudicator
    role: adjudicator
    app_id: 11111
    installation_id: 22222
  - slug: acme-change-harness-merger
    role: merger
    app_id: 33333
    installation_id: 44444
"""
WORKFLOW = """\
name: CI
on:
  pull_request:
  push:
    branches: [main]
jobs:
  quality:
    name: quality
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pytest
"""
REMOTES = {
    "github": "https://github.com/acme/demo.git",
    "gitlab": "https://gitlab.com/acme/demo.git",
    "gerrit": "https://gerrit.example.org/acme/demo",
}


class FakeCiTransport:
    def __init__(self, *, head_sha: str, mode: str) -> None:
        self.head_sha = head_sha
        self.mode = mode
        self.requests: list[tuple[str, str]] = []

    def request(self, method: str, url: str, token: str | None, payload=None):
        self.requests.append((method, url))
        if not url.startswith(f"{DEFAULT_API_BASE}/repos/{REPO}/commits/"):
            return HttpResponse(404, {"message": "not found"})
        if self.mode == "error":
            return HttpResponse(500, {"message": "BROWSER-UPSTREAM-ERROR-MARKER"})
        return HttpResponse(
            200,
            {
                "total_count": 1,
                "check_runs": [
                    {
                        "id": 9001,
                        "name": "quality",
                        "head_sha": self.head_sha,
                        "status": "completed",
                        "conclusion": "success",
                        "app": {"id": 15368, "slug": "github-actions"},
                        "installation_id": 42,
                        "repository": {"full_name": REPO},
                        "output": {
                            "title": "CI",
                            "summary": "BROWSER-CHECK-OUTPUT-MARKER",
                        },
                    }
                ],
            },
        )


class FakeEnvironmentAdminTransport:
    host = "github"

    def __init__(self, *, authenticated: bool) -> None:
        self.authenticated = authenticated
        self.repository: str | None = REPO
        self.environment: EnvironmentState | None = None
        self.policies: list[DeploymentBranchPolicy] = []
        self.secret_names: set[str] = set()
        self.stored_secrets: dict[str, str] = {}
        self.write_calls: list[tuple[str, ...]] = []
        self._next_id = 1

    def auth_status(self, repository: str) -> AdminAuthStatus:
        if not self.authenticated:
            return AdminAuthStatus(authenticated=False, reason="not_authenticated")
        return AdminAuthStatus(authenticated=True, repository=self.repository)

    def get_environment(
        self, repository: str, environment: str
    ) -> EnvironmentState | None:
        return self.environment

    def configure_environment(
        self,
        repository: str,
        environment: str,
        *,
        can_admins_bypass: bool,
        protected_branches: bool,
        custom_branch_policies: bool,
    ) -> None:
        self.write_calls.append(
            (
                "configure_environment",
                str(can_admins_bypass),
                str(protected_branches),
                str(custom_branch_policies),
            )
        )
        self.environment = EnvironmentState(
            name=environment,
            can_admins_bypass=can_admins_bypass,
            protected_branches=protected_branches,
            custom_branch_policies=custom_branch_policies,
        )

    def list_branch_policies(
        self, repository: str, environment: str
    ) -> tuple[DeploymentBranchPolicy, ...]:
        return tuple(self.policies)

    def add_branch_policy(
        self, repository: str, environment: str, branch: str
    ) -> None:
        self.write_calls.append(("add_branch_policy", branch))
        self.policies.append(
            DeploymentBranchPolicy(id=self._next_id, name=branch, type="branch")
        )
        self._next_id += 1

    def delete_branch_policy(
        self, repository: str, environment: str, policy_id: int
    ) -> None:
        self.write_calls.append(("delete_branch_policy", str(policy_id)))
        self.policies = [item for item in self.policies if item.id != policy_id]

    def list_secret_names(self, repository: str, environment: str) -> frozenset[str]:
        return frozenset(self.secret_names | set(self.stored_secrets))

    def set_environment_secret(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        self.write_calls.append(("set_environment_secret", name))
        self.stored_secrets[name] = value
        self.secret_names.add(name)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    return result.stdout.strip()


def prepare_checkout(root: Path, host: str) -> str:
    git(root, "init", "-q")
    git(root, "config", "user.email", "ci-sync-browser@example.test")
    git(root, "config", "user.name", "CI Sync Browser Fixture")
    write(root / "change-harness.yaml", CONFIG)
    write(
        root / "profiles" / "change-harness.json",
        json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
    )
    write(root / "root" / "apps.yaml", APPS)
    write(root / ".github" / "workflows" / "ci.yml", WORKFLOW)
    remote = REMOTES.get(host)
    if remote:
        git(root, "remote", "add", "origin", remote)
    git(root, "add", ".")
    git(root, "commit", "-qm", "ci sync fixture checkout")
    git(root, "branch", "-m", "main")
    return git(root, "rev-parse", "HEAD")


def seed_secrets(store: MemorySecretStore, mode: str) -> None:
    if mode != "missing-app":
        store.store(ADJUDICATOR_KEY_REF, SECRET_MARKERS["CHANGE_HARNESS_APP_PRIVATE_KEY"])
    store.store(MERGER_KEY_REF, SECRET_MARKERS["CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY"])
    if mode != "missing-signing":
        for name in ADMISSION_SIGNING_SECRET_NAMES:
            store.store(DEFAULT_SIGNING_SECRET_REFERENCES[name], SECRET_MARKERS[name])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--host", choices=("github", "gitlab", "gerrit", "unknown"), default="github"
    )
    parser.add_argument(
        "--secrets",
        choices=("full", "missing-signing", "missing-app"),
        default="full",
    )
    parser.add_argument("--ci-auth", choices=("ready", "missing"), default="ready")
    parser.add_argument("--ci-mode", choices=("observed", "error"), default="observed")
    parser.add_argument("--env-auth", choices=("ready", "missing"), default="ready")
    args = parser.parse_args(argv)

    stopping = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    with tempfile.TemporaryDirectory(prefix="ch-ci-sync-ui-") as temporary:
        base = Path(temporary)
        root = base / "repo"
        root.mkdir()
        head_sha = prepare_checkout(root, args.host)
        workspace = base / "workspace.json"
        state_dir = base / "identity-state"
        ci_state_dir = base / "ci-state"
        store = MemorySecretStore()
        seed_secrets(store, args.secrets)
        ci_transport = FakeCiTransport(head_sha=head_sha, mode=args.ci_mode)
        token_provider = (
            None if args.ci_auth == "missing" else lambda: CI_TOKEN
        )
        environment_transport = FakeEnvironmentAdminTransport(
            authenticated=args.env_auth == "ready"
        )
        server = create_server(
            root,
            REPO,
            port=0,
            token=TOKEN,
            workspace_path=workspace,
            identity_state_dir=state_dir,
            identity_secret_store=store,
            ci_state_dir=ci_state_dir,
            ci_transport=ci_transport,
            ci_token_provider=token_provider,
            environment_admin_transport=environment_transport,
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
                    "token": TOKEN,
                    "root": str(root),
                    "workspace": str(workspace),
                    "state_dir": str(state_dir),
                    "ci_state_dir": str(ci_state_dir),
                    "repo_id": entry.repo_id,
                    "repo": REPO,
                    "host": args.host,
                    "head_sha": head_sha,
                    "secrets": args.secrets,
                    "ci_auth": args.ci_auth,
                    "ci_mode": args.ci_mode,
                    "env_auth": args.env_auth,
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
