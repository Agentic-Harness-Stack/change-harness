from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.custody import root_approval_flow as flow
from change_harness.local_ui import server as ui_server

TOKEN = "ui-root-approvals-test-token"
REPO_SLUG = "acme/demo"
ASSETS = Path(ui_server.ASSETS)
CONFIG = """\
schema: change-harness/consumer/v0.1
repo: acme/demo
mode: shadow
layout: lightweight
autonomy: R2
profile: profiles/change-harness.json
branch: main
environment:
  name: admission
  deployment_branch: main
  can_admins_bypass: false
"""
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "root-approvals-fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R2",
}


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class FakeRootForge:
    def __init__(self, pulls=None, files=None) -> None:
        self.pulls = list(pulls or [])
        self.files = dict(files or {})

    def open_pulls(self, repo: str):
        return self.pulls

    def changed_files(self, repo: str, pr: int):
        return list(self.files.get(pr, []))


class RaisingRootForge:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def open_pulls(self, repo: str):
        raise self.error

    def changed_files(self, repo: str, pr: int):
        raise self.error


def lightweight_repo(base: Path) -> Path:
    root = base / "repo"
    root.mkdir()
    write(root / "change-harness.yaml", CONFIG)
    write(
        root / "profiles/change-harness.json",
        json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
    )
    write(
        root / "policies/consumer.policy.json",
        json.dumps(
            {
                "schema": "change-harness/policy-overlay/v0.1",
                "profile": "fixture",
                "extends": "universal",
                "default_risk": "R1",
                "risk_ceiling": "R2",
                "c0": ["ops/**"],
            }
        )
        + "\n",
    )
    write(
        root / "root/lightweight-policy.json",
        json.dumps(
            {
                "schema": "change-harness/lightweight-policy/v0.1",
                "epoch": 7,
                "root_fingerprint": "aa:bb",
            }
        )
        + "\n",
    )
    write(
        root / "root/trustees.yaml",
        "schema: change-harness/root-trustees/v0.1\n"
        "trustees:\n"
        "- id: root\n"
        "  kind: human\n"
        "  key_id: root-2026\n"
        "  fingerprint: aa:bb\n"
        "  roles: [root, c0-approver]\n"
        "  public_key_file: root/trustees.public.pem\n",
    )
    write(root / "root/trustees.public.pem", "pub\n")
    return root


class UiRootApprovalsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = lightweight_repo(base)
        self.forge = FakeRootForge(
            pulls=[
                flow.PullSnapshot(
                    REPO_SLUG,
                    42,
                    "C0 deploy config",
                    "a" * 40,
                    "b" * 40,
                    "open",
                    None,
                    "2026-12-22T00:00:00Z",
                    "2026-12-22T01:00:00Z",
                ),
                flow.PullSnapshot(
                    REPO_SLUG,
                    43,
                    "ordinary source change",
                    "a" * 40,
                    "c" * 40,
                    "open",
                ),
            ],
            files={
                42: ["ops/deploy.yaml", "docs/readme.md"],
                43: ["docs/readme.md"],
            },
        )
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=base / "workspace.json",
            identity_state_dir=base / "state",
            root_forge=self.forge,
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        self.entry = self.server.workspace.entries()[0]
        self.repo_id = self.entry.repo_id
        self.path = f"/api/v1/repos/{self.repo_id}/root-approvals"

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(self, path: str, *, token: str | None = TOKEN) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data)

    def test_pending_c0_prs_expose_only_read_only_command_handoff(self) -> None:
        status, document = self.request(self.path)
        self.assertEqual(status, 200, document)
        self.assertEqual(document["schema"], "change-harness/root-approvals/v0.1")
        self.assertEqual(document["state"], "pending")
        self.assertTrue(document["available"])
        self.assertEqual([row["pr"] for row in document["pending"]], [42])
        row = document["pending"][0]
        self.assertEqual(row["approve_command"], "ch root approve 42")
        self.assertEqual(row["preview_command"], "ch root approve 42 --dry-run")
        self.assertEqual(row["c0_paths"], ["ops/deploy.yaml"])
        self.assertEqual(
            row["pr_url"], "https://github.com/acme/demo/pull/42"
        )
        self.assertEqual(row["created_at"], "2026-12-22T00:00:00Z")
        self.assertEqual(row["updated_at"], "2026-12-22T01:00:00Z")
        self.assertIsInstance(row["age_seconds"], int)
        self.assertGreaterEqual(row["age_seconds"], 0)
        self.assertEqual(
            document["layout"],
            {"kind": "lightweight", "key_id": "root-2026", "epoch": 7, "ttl_seconds": 86400},
        )
        self.assertEqual(document["next_action"]["kind"], "ui")
        self.assertEqual(document["next_action"]["command"], "ch root approve 42")
        self.assertIn("可在本机 UI 输入 Root 口令后签名上传审批", document["note"])
        self.assertNotIn("BEGIN", json.dumps(document))

    def test_empty_inbox_and_auth_required(self) -> None:
        self.forge.pulls = []
        status, document = self.request(self.path)
        self.assertEqual(status, 200)
        self.assertEqual(document["state"], "empty")
        self.assertTrue(document["available"])
        self.assertEqual(document["pending"], [])
        self.assertIsNone(document["next_action"])
        status, _ = self.request(self.path, token=None)
        self.assertEqual(status, 401)

    def test_invalid_root_layout_is_reported_without_writing(self) -> None:
        (self.root / "root" / "lightweight-policy.json").unlink()
        status, document = self.request(self.path)
        self.assertEqual(status, 200)
        self.assertEqual(document["state"], "blocked")
        self.assertFalse(document["available"])
        self.assertTrue(document["errors"])
        self.assertEqual(document["pending"], [])

    def test_missing_gh_error_is_friendly_and_not_a_crash(self) -> None:
        self.server.root_forge = RaisingRootForge(
            flow.FlowError("gh is not on PATH; root approval requires GitHub CLI authentication")
        )
        status, document = self.request(self.path)
        self.assertEqual(status, 200)
        self.assertEqual(document["state"], "unavailable")
        self.assertFalse(document["available"])
        self.assertIn("未找到本机 gh", document["errors"][0])

    def test_unknown_repo_route_returns_404(self) -> None:
        status, document = self.request("/api/v1/repos/no-such/root-approvals")
        self.assertEqual(status, 404)
        self.assertEqual(document["error"]["code"], "ui.repo.not_found")

    def test_forge_errors_never_echo_paths_or_tokens(self) -> None:
        self.server.root_forge = RaisingRootForge(
            flow.FlowError(
                "gh api repos/acme/demo/pulls failed: /Users/private/checkout token ghp_secret"
            )
        )
        status, document = self.request(self.path)
        self.assertEqual(status, 200)
        self.assertEqual(document["state"], "blocked")
        rendered = json.dumps(document)
        self.assertNotIn("/Users/private", rendered)
        self.assertNotIn("ghp_secret", rendered)
        self.assertNotIn("gh api", rendered)


class RootApprovalsAssetContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.script = (ASSETS / "app.js").read_text(encoding="utf-8")

    def test_ui_fetches_and_renders_read_only_root_approval_inbox(self) -> None:
        for needle in (
            "/root-approvals",
            "rootApprovalsCard",
            "rootApprovalsSummary",
            "C0 需要所有者做的事：Root 审批",
            "root-approval-approve-${row.pr}",
            "root-approval-merge-${row.pr}",
            "async function mergeRootPr",
            "/actions/root-approval/merge",
            "function rootApprovalNextStep",
            "你现在需要做什么",
            "root-approvals-action-guide",
            "下一步：",
            "root-approval-passphrase",
            "root-approvals-card",
            "root-approvals-summary",
            "root-approvals-refresh",
            "刷新待审批",
            "function renderRootApprovalsPage",
            "Root 审批监控",
            'parsed.area === "root-approvals"',
        ):
            self.assertIn(needle, self.script)
        self.assertNotIn("rootApprovalSign", self.script)
        self.assertNotIn("rootPassphrase", self.script)
        self.assertNotIn("rootPrivateKey", self.script)

    def test_root_approvals_ui_requires_explicit_root_passphrase_input(self) -> None:
        start = self.script.index("function rootApprovalsCard(document, repoId) {")
        end = self.script.index("\n  function ", start + len("function rootApprovalsCard(document, repoId) {"))
        segment = self.script[start:end]
        self.assertIn('type: "password"', segment)
        self.assertIn('id: "root-approval-passphrase"', segment)
        self.assertNotIn("<textarea", segment)
        self.assertNotIn("api_key", segment)
        self.assertIn("approveRootPr", self.script)


if __name__ == "__main__":
    unittest.main()
