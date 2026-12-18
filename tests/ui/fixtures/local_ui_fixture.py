#!/usr/bin/env python3
"""Start the real ``ch ui`` console for Playwright production coverage.

The fixture creates a throwaway checkout, launches the installed CLI as a
subprocess, parses the loopback URL and bearer token that the console prints,
and emits one ``READY {...}`` line for the browser harness.  Nothing here
mocks the HTTP API or fabricates a protection result: every page is rendered
from the real local UI server and the temporary checkout.
"""

from __future__ import annotations

import argparse
import json
import re
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

READY_PREFIX = "READY "
URL_PATTERN = re.compile(r"ch ui: (http://127\.0\.0\.1:\d+/#token=\S+)")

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
    "project": "ui-browser-fixture",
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


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def prepare_checkout(root: Path, scenario: str) -> str:
    git(root, "init", "-q")
    git(root, "config", "user.email", "ui-browser@example.test")
    git(root, "config", "user.name", "UI Browser Fixture")
    if scenario == "self-hosted":
        write(
            root / "root" / "self-hosted.json",
            '{"schema": "change-harness/self-hosted-root/v0.1"}\n',
        )
        git(root, "add", ".")
        git(root, "commit", "-qm", "self-hosted instance fixture")
        git(root, "branch", "-m", "main")
        return "acme/demo"
    if scenario == "configured":
        write(root / "change-harness.yaml", CONFIG)
        write(
            root / "profiles" / "change-harness.json",
            json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
        )
        git(root, "add", ".")
        git(root, "commit", "-qm", "fixture checkout")
        git(root, "branch", "-m", "main")
        return "acme/demo"
    if scenario == "pptforge-placeholder":
        write(
            root / "change-harness.yaml",
            "schema: change-harness/consumer/v0.1\n"
            "repo: ralf003/PPTForge\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R0\n"
            "branch: main\n"
            "profile: profiles/change-harness.json\n",
        )
        placeholder_profile = {
            "schema": "change-harness/verification-profile/v0.1",
            "project": "PPTForge",
            "phases": {
                "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": 300},
                "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
            },
            "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
            "risks": {"R0": ["static"], "R1": ["static", "tests"]},
            "capability": {},
            "autonomy_ceiling": "R0",
        }
        write(
            root / "profiles" / "change-harness.json",
            json.dumps(placeholder_profile, indent=2, sort_keys=True) + "\n",
        )
        write(
            root / "root" / "lightweight-policy.json",
            json.dumps(
                {
                    "schema": "change-harness/lightweight-policy/v0.1",
                    "root_fingerprint": "REPLACE_WITH_ROOT_FINGERPRINT",
                    "valid_from": "REPLACE_WITH_ISO8601_TIMESTAMP",
                    "valid_until": "REPLACE_WITH_ISO8601_TIMESTAMP",
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
        write(
            root / "root" / "apps.yaml",
            "schema: change-harness/apps/v0.1\n"
            "apps:\n"
            "  - slug: REPLACE_WITH_YOUR_ADJUDICATOR_SLUG\n"
            "    app_id: 0\n"
            "    installation_id: 0\n"
            "    role: adjudicator\n"
            "  - slug: REPLACE_WITH_YOUR_MERGER_SLUG\n"
            "    app_id: 0\n"
            "    installation_id: 0\n"
            "    role: merger\n",
        )
        write(
            root / "root" / "authority.yaml",
            "root_principal: REPLACE_WITH_ROOT_PRINCIPAL\n",
        )
        write(
            root / "root" / "trustees.yaml",
            "trustees:\n"
            "  - key_id: REPLACE_WITH_TRUSTEE_KEY\n",
        )
        write(
            root / "pyproject.toml",
            '[project]\nname = "pptforge"\nrequires-python = ">=3.11"\n',
        )
        write(root / "tests" / "test_smoke.py", "def test_smoke():\n    assert True\n")
        write(
            root / ".github" / "workflows" / "ci.yml",
            "name: CI\n"
            "on: [pull_request, push]\n"
            "jobs:\n"
            "  quality:\n"
            "    runs-on: ubuntu-latest\n"
            "    strategy:\n"
            "      matrix:\n"
            '        python-version: ["3.11", "3.12", "3.13"]\n'
            "    steps:\n"
            "      - run: ruff check src tests\n"
            "      - run: mypy src\n"
            "      - run: pytest\n",
        )
        git(root, "add", ".")
        git(root, "commit", "-qm", "pptforge placeholder fixture")
        git(root, "branch", "-m", "main")
        return "ralf003/PPTForge"
    # Empty repository: a valid checkout with no consumer config and no
    # commits. The console must render its real unconfigured state.
    git(root, "symbolic-ref", "HEAD", "refs/heads/main")
    return "local/empty-repo"


def launch(root: Path, workspace: Path, repo: str) -> subprocess.Popen[str]:
    command = [
        sys.executable,
        "-m",
        "change_harness.cli",
        "ui",
        "--root",
        str(root),
        "--repo",
        repo,
        "--port",
        "0",
        "--no-open",
        "--workspace",
        str(workspace),
    ]
    return subprocess.Popen(
        command,
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        start_new_session=False,
    )


def pump_stderr(stream: object) -> None:
    if stream is None:
        return
    for line in stream:  # type: ignore[union-attr]
        sys.stderr.write(line)
        sys.stderr.flush()


def wait_for_url(process: subprocess.Popen[str]) -> str:
    assert process.stdout is not None
    for line in process.stdout:
        match = URL_PATTERN.search(line)
        if match:
            return match.group(1)
        sys.stderr.write(line)
        sys.stderr.flush()
    detail = ""
    if process.stderr is not None:
        detail = process.stderr.read()
    raise SystemExit(
        "the local console exited before printing its loopback URL"
        + (f":\n{detail}" if detail else "")
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenario",
        choices=("configured", "empty", "pptforge-placeholder", "self-hosted"),
        default="configured",
    )
    args = parser.parse_args(argv)

    stopping = threading.Event()

    def stop(_signum: int, _frame: object) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    with tempfile.TemporaryDirectory(prefix="ch-ui-browser-") as temporary:
        base = Path(temporary)
        root = base / "repo"
        root.mkdir()
        repo = prepare_checkout(root, args.scenario)
        workspace = base / "workspace.json"
        process = launch(root, workspace, repo)
        if process.stderr is not None:
            threading.Thread(
                target=pump_stderr, args=(process.stderr,), daemon=True
            ).start()
        try:
            url = wait_for_url(process)
            print(
                READY_PREFIX
                + json.dumps(
                    {
                        "url": url,
                        "root": str(root),
                        "workspace": str(workspace),
                        "repo": repo,
                        "scenario": args.scenario,
                    },
                    sort_keys=True,
                ),
                flush=True,
            )
            while process.poll() is None and not stopping.is_set():
                stopping.wait(0.2)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
