"""Preview-before-write enforcement for the local UI scaffold.

Every test uses a temporary workspace and temporary checkouts; the real
repository is never written. The preview token is an HMAC over the repo id,
the rendered scaffold plan (including content and base state), and an expiry,
so a write must first show the operator what it would change and then present
that confirmation back.
"""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from change_harness.cli import onboard as onboard_module
from change_harness.hosts import consumer_config
from change_harness.local_ui import api as ui_api
from change_harness.local_ui import server as ui_server
from change_harness.local_ui import workspace as workspace_module

TOKEN = "ui-preview-test-token-value"
REPO_SLUG = "acme/preview-demo"
OTHER_SLUG = "acme/preview-other"
VALID_PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "fixture",
    "phases": {
        "static": {"command": "true", "timeout": 30},
        "tests": {"command": "true", "timeout": 30},
    },
    "cadences": {"verify": ["static", "tests"], "merge": ["static", "tests"]},
    "risks": {"R0": ["static"], "R1": ["static", "tests"]},
    "capability": {},
    "autonomy_ceiling": "R0",
}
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


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


class UiPreviewTokenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        write(self.root / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(VALID_PROFILE, indent=2, sort_keys=True) + "\n",
        )
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "ui-preview@example.com")
        git(self.root, "config", "user.name", "UI Preview Test")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "init")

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

    def scaffold(
        self, payload: dict[str, object], *, repo_id: str | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        return self.request(
            f"/api/v1/repos/{repo_id or self.repo_id}/actions/scaffold",
            method="POST",
            body=json.dumps(payload).encode("utf-8"),
            content_type="application/json",
            origin=self.origin,
        )

    def preview(self, repo_id: str | None = None) -> dict[str, object]:
        status, _headers, body = self.scaffold({"preview": True}, repo_id=repo_id)
        self.assertEqual(status, 200, body)
        document = json.loads(body)
        self.assertIsInstance(document, dict)
        return document

    def entry(self) -> workspace_module.RepoEntry:
        entry = self.server.workspace.get(self.repo_id)
        assert entry is not None
        return entry

    def add_repo(
        self, name: str, *, config: str | None = None
    ) -> workspace_module.RepoEntry:
        root = Path(self.state_tmp.name) / name
        root.mkdir()
        if config is not None:
            write(root / "change-harness.yaml", config)
            write(
                root / "profiles" / "change-harness.json",
                json.dumps(VALID_PROFILE, indent=2, sort_keys=True) + "\n",
            )
        git(root, "init", "-q")
        git(root, "symbolic-ref", "HEAD", "refs/heads/trunk")
        git(root, "config", "user.email", "ui-preview@example.com")
        git(root, "config", "user.name", "UI Preview Test")
        git(root, "add", ".")
        git(root, "commit", "-qm", "init")
        return self.server.workspace.add(root, f"acme/{name}")

    @staticmethod
    def snapshot(root: Path) -> dict[str, bytes]:
        files: dict[str, bytes] = {}
        for path in sorted(root.rglob("*")):
            if ".git" in path.parts or not path.is_file() or path.is_symlink():
                continue
            files[path.relative_to(root).as_posix()] = path.read_bytes()
        return files

    def test_preview_returns_a_token_and_stays_read_only(self) -> None:
        before = self.snapshot(self.root)
        document = self.preview()
        self.assertTrue(document["preview"])
        self.assertFalse(document["writes_repository"])
        token = document["preview_token"]
        self.assertIsInstance(token, str)
        self.assertTrue(token)
        self.assertEqual(token.count("."), 1)
        self.assertIn("preview_expires_at", document)
        after = self.snapshot(self.root)
        self.assertEqual(after, before)
        for payload in after.values():
            self.assertNotIn(token.encode("utf-8"), payload)

    def test_protected_branch_preview_is_read_only_and_write_uses_it(self) -> None:
        entry = self.add_repo("branch-repo")
        root = Path(entry.path)
        before = self.snapshot(root)
        status, _headers, body = self.scaffold(
            {"preview": True, "branch": "release/1.0"}, repo_id=entry.repo_id
        )
        self.assertEqual(status, 200, body)
        document = json.loads(body)
        self.assertEqual(document["protected_branch"], "release/1.0")
        self.assertIn("change-harness.yaml", document["would_write"])
        self.assertEqual(self.snapshot(root), before)
        self.assertFalse((root / "change-harness.yaml").exists())

        status, _headers, body = self.scaffold(
            {
                "preview": False,
                "preview_token": document["preview_token"],
                "branch": "release/1.0",
            },
            repo_id=entry.repo_id,
        )
        self.assertEqual(status, 200, body)
        written = json.loads(body)
        self.assertEqual(written["protected_branch"], "release/1.0")
        config = consumer_config.load_config(
            root / "change-harness.yaml",
            require_repository=False,
        )
        self.assertEqual(config.branch, "release/1.0")
        self.assertEqual(config.deployment_branch, "release/1.0")

    def test_omitted_branch_uses_detected_default_branch(self) -> None:
        entry = self.add_repo("detected-branch")
        status, _headers, body = self.scaffold(
            {"preview": True}, repo_id=entry.repo_id
        )
        self.assertEqual(status, 200, body)
        document = json.loads(body)
        self.assertEqual(document["protected_branch"], "trunk")
        status, _headers, body = self.scaffold(
            {
                "preview": False,
                "preview_token": document["preview_token"],
            },
            repo_id=entry.repo_id,
        )
        self.assertEqual(status, 200, body)
        config = consumer_config.load_config(
            Path(entry.path) / "change-harness.yaml",
            require_repository=False,
        )
        self.assertEqual(config.branch, "trunk")
        self.assertEqual(config.deployment_branch, "trunk")

    def test_invalid_protected_branch_is_rejected_without_writes(self) -> None:
        before = self.snapshot(self.root)
        for branch in ("../main", "release//1.0", "release 1.0", "/main", "main."):
            with self.subTest(branch=branch):
                status, _headers, body = self.scaffold(
                    {"preview": True, "branch": branch}
                )
                self.assertEqual(status, 400, body)
                error = json.loads(body)
                self.assertEqual(error["error"]["code"], "ui.action.invalid_branch")
                self.assertIn("保护分支无效", error["error"]["message"])
                self.assertNotIn(b"preview_token", body)
        self.assertEqual(self.snapshot(self.root), before)

    def test_configured_branch_is_the_scaffold_default(self) -> None:
        entry = self.add_repo(
            "configured-branch",
            config=CONFIG.format(repo="acme/configured-branch")
            + "branch: release/1.0\n",
        )
        status, _headers, body = self.scaffold(
            {"preview": True}, repo_id=entry.repo_id
        )
        self.assertEqual(status, 200, body)
        document = json.loads(body)
        self.assertEqual(document["protected_branch"], "release/1.0")
        self.assertTrue(document["preview_token"])

    def test_conflicting_config_branch_is_rejected_without_writes(self) -> None:
        entry = self.add_repo(
            "explicit-branch",
            config=CONFIG.format(repo="acme/explicit-branch") + "branch: main\n",
        )
        root = Path(entry.path)
        before = self.snapshot(root)
        status, _headers, body = self.scaffold(
            {"preview": True, "branch": "release/1.0"}, repo_id=entry.repo_id
        )
        self.assertEqual(status, 400, body)
        error = json.loads(body)
        self.assertEqual(error["error"]["code"], "ui.action.branch_conflict")
        self.assertIn("保护分支冲突", error["error"]["message"])
        self.assertIn("main", error["error"]["message"])
        self.assertNotIn(b"preview_token", body)
        self.assertEqual(self.snapshot(root), before)

    def test_changed_branch_invalidates_the_preview_token(self) -> None:
        entry = self.add_repo("branch-token")
        root = Path(entry.path)
        status, _headers, body = self.scaffold(
            {"preview": True, "branch": "release/1.0"}, repo_id=entry.repo_id
        )
        self.assertEqual(status, 200, body)
        document = json.loads(body)
        before = self.snapshot(root)
        status, _headers, body = self.scaffold(
            {
                "preview": False,
                "preview_token": document["preview_token"],
                "branch": "main",
            },
            repo_id=entry.repo_id,
        )
        self.assertEqual(status, 400, body)
        self.assertEqual(
            json.loads(body)["error"]["code"], "ui.action.preview_invalid"
        )
        self.assertEqual(self.snapshot(root), before)
        self.assertFalse((root / "change-harness.yaml").exists())

    def test_write_without_a_token_is_rejected_without_writes(self) -> None:
        document = self.preview()
        self.assertTrue(document["preview_token"])
        before = self.snapshot(self.root)
        for payload in (
            {"preview": False},
            {"preview": False, "preview_token": ""},
            {"preview": False, "preview_token": "not-a-preview-token"},
            {"preview": False, "preview_token": 123},
        ):
            with self.subTest(payload=payload):
                status, _headers, body = self.scaffold(payload)
                self.assertEqual(status, 400)
                error = json.loads(body)
                self.assertEqual(error["schema"], "change-harness/ui-error/v0.1")
                self.assertIn(
                    error["error"]["code"],
                    {"ui.action.preview_required", "ui.action.preview_invalid"},
                )
                self.assertNotIn(b"not-a-preview-token", body)
        self.assertEqual(self.snapshot(self.root), before)

    def test_write_with_a_valid_token_writes_the_scaffold(self) -> None:
        document = self.preview()
        token = document["preview_token"]
        self.assertTrue(document["would_write"])
        status, _headers, body = self.scaffold(
            {"preview": False, "preview_token": token}
        )
        self.assertEqual(status, 200, body)
        applied = json.loads(body)
        self.assertFalse(applied["preview"])
        self.assertTrue(applied["writes_repository"])
        self.assertTrue(applied["written"])
        self.assertLessEqual(
            set(document["would_write"]), set(applied["written"])
        )
        self.assertNotIn(token.encode("utf-8"), body)
        self.assertTrue((self.root / "root" / "lightweight-policy.json").is_file())

    def test_token_for_another_repo_is_rejected(self) -> None:
        other_root = Path(self.state_tmp.name) / "other-repo"
        write(other_root / "change-harness.yaml", CONFIG.format(repo=OTHER_SLUG))
        write(
            other_root / "profiles" / "change-harness.json",
            json.dumps(VALID_PROFILE, indent=2, sort_keys=True) + "\n",
        )
        other = self.server.workspace.add(other_root, OTHER_SLUG)
        document = self.preview()
        token = document["preview_token"]
        before = self.snapshot(other_root)
        status, _headers, body = self.scaffold(
            {"preview": False, "preview_token": token}, repo_id=other.repo_id
        )
        self.assertEqual(status, 400)
        error = json.loads(body)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")
        self.assertNotIn(token.encode("utf-8"), body)
        self.assertEqual(self.snapshot(other_root), before)
        self.assertFalse((other_root / "root" / "lightweight-policy.json").exists())

    def test_expired_token_is_rejected_without_writes(self) -> None:
        document = self.preview()
        plan = ui_api.build_preview_plan(self.entry())
        expired, expires_at = ui_api.issue_preview_token(
            self.server.preview_secret,
            self.repo_id,
            plan,
            ttl_seconds=-60,
        )
        self.assertTrue(expires_at)
        before = self.snapshot(self.root)
        status, _headers, body = self.scaffold(
            {"preview": False, "preview_token": expired}
        )
        self.assertEqual(status, 400)
        error = json.loads(body)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")
        self.assertNotIn(expired.encode("utf-8"), body)
        self.assertEqual(self.snapshot(self.root), before)
        self.assertTrue(document["preview_token"])

    def test_changed_preview_writes_are_rejected(self) -> None:
        document = self.preview()
        token = document["preview_token"]
        planned = list(document["would_write"])
        self.assertTrue(planned)
        target = self.root / next(
            item for item in planned if item != "change-harness.yaml"
        )
        write(target, "operator edit\n")
        before = self.snapshot(self.root)
        status, _headers, body = self.scaffold(
            {"preview": False, "preview_token": token}
        )
        self.assertEqual(status, 400)
        error = json.loads(body)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")
        self.assertEqual(self.snapshot(self.root), before)
        self.assertEqual(target.read_text(encoding="utf-8"), "operator edit\n")

    def test_template_content_change_invalidates_the_token(self) -> None:
        template = Path(self.state_tmp.name) / "apps.example.yaml"
        template.write_text("first: true\n", encoding="utf-8")
        real_module = onboard_module._load_script("init_consumer_root")
        original_loader = onboard_module._load_script

        def fake_loader(name: str) -> object:
            if name == "init_consumer_root":
                return real_module
            return original_loader(name)

        def fake_plan_files(root: Path, layout: str) -> list[tuple[Path, Path]]:
            return [(template, Path(root) / "root" / "apps.yaml")]

        with mock.patch.object(
            onboard_module, "_load_script", side_effect=fake_loader
        ), mock.patch.object(real_module, "plan_files", side_effect=fake_plan_files):
            document = self.preview()
            token = document["preview_token"]
            self.assertEqual(
                set(document["would_write"]),
                {
                    "change-harness.yaml",
                    "root/apps.yaml",
                    "root/lightweight-policy.json",
                },
            )
            before = self.snapshot(self.root)
            template.write_text("second: true\n", encoding="utf-8")
            status, _headers, body = self.scaffold(
                {"preview": False, "preview_token": token}
            )
            self.assertEqual(status, 400)
            self.assertEqual(
                json.loads(body)["error"]["code"], "ui.action.preview_invalid"
            )
            self.assertEqual(self.snapshot(self.root), before)
            self.assertFalse((self.root / "root" / "apps.yaml").exists())

    def test_dangling_symlink_target_is_refused_in_preview(self) -> None:
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        target = self.root / "root" / "apps.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(outside / "apps.yaml", target)
        status, _headers, body = self.scaffold({"preview": True})
        self.assertEqual(status, 400)
        self.assertEqual(
            json.loads(body)["error"]["code"], "ui.action.unsafe_path"
        )
        self.assertNotIn(b"preview_token", body)
        self.assertFalse((outside / "apps.yaml").exists())
        self.assertTrue(target.is_symlink())

    def test_symlink_attached_after_preview_is_refused_without_writing(self) -> None:
        document = self.preview()
        token = document["preview_token"]
        before = self.snapshot(self.root)
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        target = self.root / "root" / "apps.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(outside / "apps.yaml", target)
        status, _headers, body = self.scaffold(
            {"preview": False, "preview_token": token}
        )
        self.assertEqual(status, 400)
        self.assertEqual(
            json.loads(body)["error"]["code"], "ui.action.unsafe_path"
        )
        self.assertFalse((outside / "apps.yaml").exists())
        self.assertEqual(self.snapshot(self.root), before)

    def test_symlinked_parent_outside_root_is_refused(self) -> None:
        outside = Path(self.tmp.name) / "outside-parent"
        outside.mkdir()
        os.symlink(outside, self.root / "root")
        status, _headers, body = self.scaffold({"preview": True})
        self.assertEqual(status, 400)
        self.assertEqual(
            json.loads(body)["error"]["code"], "ui.action.unsafe_path"
        )
        self.assertEqual(list(outside.iterdir()), [])

    def test_onboard_apply_refuses_a_dangling_symlink_target(self) -> None:
        work = Path(self.tmp.name) / "onboard-apply"
        write(work / "change-harness.yaml", CONFIG.format(repo="acme/onboard"))
        outside = Path(self.tmp.name) / "onboard-outside"
        outside.mkdir()
        target = work / "root" / "apps.yaml"
        target.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(outside / "apps.yaml", target)
        document = onboard_module.run(
            work, apply=True, repo="acme/onboard", strict=False
        )
        self.assertFalse((outside / "apps.yaml").exists())
        self.assertFalse(document["ok"])
        self.assertTrue(any("symlink" in error for error in document["errors"]))

    def test_non_boolean_preview_is_rejected(self) -> None:
        before = self.snapshot(self.root)
        for payload in (
            {},
            {"preview": "false"},
            {"preview": 0},
            {"preview": 1},
            {"preview": None},
            {"preview": []},
        ):
            with self.subTest(payload=payload):
                status, _headers, body = self.scaffold(payload)
                self.assertEqual(status, 400)
                error = json.loads(body)
                self.assertEqual(error["error"]["code"], "ui.action.invalid_preview")
        self.assertEqual(self.snapshot(self.root), before)

    def test_token_never_appears_in_pages_assets_errors_or_logs(self) -> None:
        document = self.preview()
        token = document["preview_token"]
        for path in ("/", "/index.html", "/assets/app.js", "/assets/styles.css"):
            with self.subTest(path=path):
                status, _headers, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertNotIn(token.encode("utf-8"), body)
        for asset in ("index.html", "app.js", "styles.css"):
            self.assertNotIn(
                token.encode("utf-8"), (ui_server.ASSETS / asset).read_bytes()
            )
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            self.scaffold({"preview": False})
            status, _headers, body = self.scaffold(
                {"preview": False, "preview_token": token + "tampered"}
            )
        self.assertEqual(status, 400)
        self.assertNotIn(token.encode("utf-8"), body)
        self.assertNotIn(token, buffer.getvalue())
        for payload in self.snapshot(self.root).values():
            self.assertNotIn(token.encode("utf-8"), payload)


if __name__ == "__main__":
    unittest.main()
