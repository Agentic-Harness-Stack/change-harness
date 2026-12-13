"""Atomicity and operator-boundary tests for the local setup write action."""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from change_harness.local_ui import server as ui_server

TOKEN = "ui-setup-atomic-token"
REPO_SLUG = "acme/setup-atomic"
HARNESS_SHA = "a" * 40
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    f"repo: {REPO_SLUG}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R2\n"
    "profile: consumer-r2\n"
)
CANDIDATES = {
    "policies/consumer.policy.json",
    "profiles/r2.json",
    "change-harness.candidate.yaml",
    "base-ref-caller.candidate.yml",
    "ruleset.candidate.json",
    ".change-harness/reviewer-plan.json",
    "SETUP.md",
}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def plan(**overrides: object) -> dict:
    value: dict = {
        "schema": "change-harness/setup-plan/v0.1",
        "repo": REPO_SLUG,
        "root_principal": "human:acme",
        "harness_sha": HARNESS_SHA,
        "profile": "acme-r2",
        "base_ref_check": "base-ref",
        "required_checks": [
            "quality (3.12)",
            "base-ref",
            "change-harness/verdict",
            "change-harness/root-approval",
        ],
        "test_command": "python -m pytest",
        "reviewers": [
            {"seat": "primary_reviewer", "owner": "a", "agent": "primary", "principal": "agent:primary", "vendor": "v-a", "model_family": "m-a", "framework": "f-a", "context": "c-a"},
            {"seat": "adversarial_reviewer", "owner": "b", "agent": "adversarial", "principal": "agent:adversarial", "vendor": "v-b", "model_family": "m-b", "framework": "f-b", "context": "c-b"},
            {"seat": "contracts_reviewer", "owner": "c", "agent": "contracts", "principal": "agent:contracts", "vendor": "v-c", "model_family": "m-c", "framework": "f-c", "context": "c-c"},
        ],
    }
    value.update(overrides)
    return value


class SetupAtomicWriteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        write(self.root / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        state = Path(self.tmp.name) / "state"
        state.mkdir()
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=state / "workspace.json",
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

    def request(self, payload: dict) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "POST",
            f"/api/v1/repos/{self.repo_id}/actions/setup",
            body=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {TOKEN}",
                "Content-Type": "application/json",
                "Origin": self.origin,
            },
        )
        response = connection.getresponse()
        body = response.read()
        connection.close()
        return response.status, json.loads(body)

    def snapshot(self) -> dict[str, bytes]:
        return {
            path.relative_to(self.root).as_posix(): path.read_bytes()
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and ".git" not in path.parts and not path.is_symlink()
        }

    def preview(self, candidate: dict, *, force: bool = False) -> tuple[int, dict]:
        return self.request({"preview": True, "force": force, "plan": candidate})

    def write_candidates(self, candidate: dict, *, force: bool) -> tuple[int, dict]:
        status, preview = self.preview(candidate, force=force)
        self.assertEqual(status, 200, preview)
        return self.request(
            {
                "preview": False,
                "force": force,
                "plan": candidate,
                "preview_token": preview["preview_token"],
            }
        )

    def test_failed_commit_rolls_back_every_candidate(self) -> None:
        before = self.snapshot()
        status, preview = self.preview(plan())
        self.assertEqual(status, 200, preview)
        real_replace = os.replace
        calls = {"count": 0}

        def flaky_replace(source: str, destination: str) -> None:
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("simulated replace failure")
            real_replace(source, destination)

        with mock.patch("change_harness.local_ui.setup._replace", flaky_replace):
            status, error = self.request(
                {
                    "preview": False,
                    "force": False,
                    "plan": plan(),
                    "preview_token": preview["preview_token"],
                }
            )
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.setup.failed")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(list(self.root.glob(".ch-setup-*")), [])

    def test_partial_write_reports_written_paths_when_rollback_fails(self) -> None:
        status, written = self.write_candidates(plan(), force=False)
        self.assertEqual(status, 200, written)
        changed = plan(profile="acme-changed")
        status, preview = self.preview(changed, force=True)
        self.assertEqual(status, 200, preview)
        real_replace = os.replace
        calls = {"count": 0}

        def failing_replace(source: str, destination: str) -> None:
            calls["count"] += 1
            if calls["count"] >= 2:
                raise OSError("simulated rollback failure")
            real_replace(source, destination)

        with mock.patch("change_harness.local_ui.setup._replace", failing_replace):
            status, error = self.request(
                {
                    "preview": False,
                    "force": True,
                    "plan": changed,
                    "preview_token": preview["preview_token"],
                }
            )
        self.assertEqual(status, 409, error)
        self.assertEqual(error["error"]["code"], "ui.setup.partial")
        self.assertTrue(error["partial_write"])
        self.assertTrue(error["writes_repository"])
        self.assertIn("policies/consumer.policy.json", error["written"])
        self.assertIn(
            "acme-changed",
            (self.root / "policies" / "consumer.policy.json").read_text(encoding="utf-8"),
        )

    def test_setup_never_runs_root_app_ruleset_or_operator_actions(self) -> None:
        before = self.snapshot()
        blocked = mock.Mock(side_effect=AssertionError("operator action executed"))
        with (
            mock.patch("subprocess.run", blocked),
            mock.patch("subprocess.Popen", blocked),
            mock.patch("subprocess.check_call", blocked),
            mock.patch("subprocess.check_output", blocked),
        ):
            status, preview = self.preview(plan())
            self.assertEqual(status, 200, preview)
            status, written = self.request(
                {
                    "preview": False,
                    "force": False,
                    "plan": plan(),
                    "preview_token": preview["preview_token"],
                }
            )
        self.assertEqual(status, 200, written)
        created = set(self.snapshot()) - set(before)
        self.assertLessEqual(created, CANDIDATES)
        for forbidden in (
            "root/apps.yaml",
            "root/self-hosted.json",
            "root/seat-registry.json",
            ".github/workflows/base-ref.yml",
        ):
            self.assertFalse((self.root / forbidden).exists(), forbidden)


if __name__ == "__main__":
    unittest.main()
