#!/usr/bin/env python3
"""Start the real local UI server with config repair browser fixtures.

Two temporary checkouts are supported:

* ``ready``: profile phase commands are exact placeholders, CI supplies
  verified static/test commands, and root/apps files keep manual placeholder
  blockers. Preview must write nothing; confirm replaces only the two profile
  command fields.
* ``no-suggestion``: profile phase placeholders remain but the checkout has no
  CI workflow or test evidence, so the repair plan is blocked with no verified
  suggestion and must not mint a preview token or write anything.
"""

from __future__ import annotations

import argparse
import json
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from change_harness.local_ui.server import create_server

READY_PREFIX = "READY "
TOKEN = "config-repair-browser-fixture-token"
REPO = "acme/demo"
PROFILE_PATH = "profiles/change-harness.json"
CONFIG = """\
schema: change-harness/consumer/v0.1
repo: acme/demo
mode: shadow
layout: lightweight
autonomy: R1
branch: main
profile: profiles/change-harness.json
reviewers:
  - seat: primary_reviewer
  - seat: adversarial_reviewer
  - seat: contracts_reviewer
"""
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "config-repair-browser-fixture",
    "custom_keep": {"nested": ["value", 7], "flag": True},
    "phases": {
        "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": 300},
        "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
    },
    "cadences": {
        "verify": ["static", "tests"],
        "merge": ["static", "tests"],
    },
    "risks": {
        "R0": ["static"],
        "R1": ["static", "tests"],
    },
    "capability": {"tests": True},
    "autonomy_ceiling": "R1",
}
CI_WORKFLOW = """\
name: CI
on:
  pull_request:
  push:
    branches: [main]
jobs:
  quality:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - run: python -m ruff check src tests
      - run: python -m mypy src
      - run: python -m pytest
"""
APPS = """\
schema: change-harness/apps/v0.1
apps:
  - slug: REPLACE_WITH_YOUR_ADJUDICATOR_SLUG
    app_id: 0
    installation_id: 0
    role: adjudicator
  - slug: REPLACE_WITH_YOUR_MERGER_SLUG
    app_id: 0
    installation_id: 0
    role: merger
"""
ROOT_POLICY = {
    "schema": "change-harness/lightweight-policy/v0.1",
    "root_fingerprint": "REPLACE_WITH_ROOT_FINGERPRINT",
    "valid_from": "REPLACE_WITH_ISO8601_TIMESTAMP",
    "valid_until": "REPLACE_WITH_ISO8601_TIMESTAMP",
}
AUTHORITY = "root_principal: REPLACE_WITH_ROOT_PRINCIPAL\n"
TRUSTEES = "trustees:\n  - key_id: REPLACE_WITH_TRUSTEE_KEY\n"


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


def prepare_checkout(root: Path, scenario: str) -> None:
    git(root, "init", "-q")
    git(root, "config", "user.email", "config-repair-browser@example.test")
    git(root, "config", "user.name", "Config Repair Browser Fixture")
    write(root / "change-harness.yaml", CONFIG)
    write(root / PROFILE_PATH, json.dumps(PROFILE, indent=2) + "\n")
    write(root / "root" / "apps.yaml", APPS)
    write(root / "root" / "lightweight-policy.json", json.dumps(ROOT_POLICY, indent=2) + "\n")
    write(root / "root" / "authority.yaml", AUTHORITY)
    write(root / "root" / "trustees.yaml", TRUSTEES)
    if scenario == "ready":
        write(root / ".github" / "workflows" / "ci.yml", CI_WORKFLOW)
        write(
            root / "pyproject.toml",
            "[project]\n"
            'name = "config-repair-browser-fixture"\n'
            'requires-python = ">=3.11"\n',
        )
        write(root / "src" / "demo" / "__init__.py", "VERSION = '0.1.0'\n")
        write(root / "tests" / "test_smoke.py", "def test_smoke():\n    assert True\n")
    git(root, "remote", "add", "origin", "https://github.com/acme/demo.git")
    git(root, "add", ".")
    git(root, "commit", "-qm", f"config repair fixture ({scenario})")
    git(root, "branch", "-m", "main")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        choices=("ready", "no-suggestion"),
        default="ready",
    )
    args = parser.parse_args(argv)

    stopping = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    with tempfile.TemporaryDirectory(prefix="ch-config-repair-ui-") as temporary:
        base = Path(temporary)
        root = base / "repo"
        root.mkdir()
        prepare_checkout(root, args.scenario)
        workspace = base / "workspace.json"
        state_dir = base / "identity-state"
        ci_state_dir = base / "ci-state"
        server = create_server(
            root,
            REPO,
            port=0,
            token=TOKEN,
            workspace_path=workspace,
            identity_state_dir=state_dir,
            ci_state_dir=ci_state_dir,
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
                    "scenario": args.scenario,
                    "profile_path": PROFILE_PATH,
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
