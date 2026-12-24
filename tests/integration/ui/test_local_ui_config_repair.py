"""Backend-only config repair preview/confirm tests for the local UI.

Every test uses a temporary checkout and temporary workspace.  The repair path
must propose exact placeholder replacements from verified detection suggestions,
write nothing on preview, require a preview token bound to the repository and
canonical plan, preserve unrelated profile fields, and report every other
placeholder or secret-like value as a manual blocker.
"""

from __future__ import annotations

import copy
import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import server as ui_server

TOKEN = "config-repair-test-token-value"
REPO_SLUG = "acme/pptforge"
OTHER_SLUG = "acme/other-repo"
SECRET_TOKEN = "SECRET-REPAIR-TOKEN"
PROFILE_SECRET = "ghp_" + "A1" * 12
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    "repo: {repo}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R1\n"
    "profile: {profile}\n"
    "reviewers:\n"
    "  - seat: primary_reviewer\n"
    "  - seat: adversarial_reviewer\n"
    "  - seat: contracts_reviewer\n"
)
PROFILE = {
    "schema": "change-harness/verification-profile/v0.1",
    "project": "pptforge",
    "custom_keep": {"nested": ["value", 7], "flag": True},
    "phases": {
        "static": {"command": "REPLACE_WITH_STATIC_COMMAND", "timeout": 300},
        "tests": {"command": "REPLACE_WITH_TEST_COMMAND", "timeout": 900},
    },
    "cadences": {
        "verify": ["static", "tests"],
        "merge": ["static", "tests"],
        "daily": ["merge"],
        "weekly": ["daily"],
    },
    "risks": {
        "R0": ["static"],
        "R1": ["static", "tests"],
    },
    "capability": {"tests": True},
    "externally_satisfied": [],
    "autonomy_ceiling": "R1",
}
CI_WORKFLOW = (
    "name: CI\n"
    "on:\n"
    "  pull_request:\n"
    "jobs:\n"
    "  quality:\n"
    "    runs-on: ubuntu-latest\n"
    "    strategy:\n"
    "      matrix:\n"
    '        python-version: ["3.11", "3.12"]\n'
    "    steps:\n"
    "      - run: python -m ruff check src tests\n"
    "      - run: python -m mypy src\n"
    "      - run: python -m pytest\n"
    "      - run: pptforge build examples/sample_spec.yaml -o /tmp/sample.pptx\n"
    "      - run: /usr/bin/python -m pytest\n"
    "      - run: python -m pytest --token=SECRET-CI-TOKEN\n"
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


class ConfigRepairTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "pptforge"
        self.write_base_repo(self.root, REPO_SLUG)
        self.state_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.state_tmp.cleanup)
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=Path(self.state_tmp.name) / "workspace.json",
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

    def write_base_repo(
        self,
        root: Path,
        repo_slug: str,
        *,
        profile_name: str = "profiles/change-harness.json",
        profile: dict | None = None,
        with_ci: bool = True,
        with_root_placeholders: bool = True,
    ) -> None:
        write(root / "change-harness.yaml", CONFIG.format(repo=repo_slug, profile=profile_name))
        write(
            root / profile_name,
            json.dumps(profile if profile is not None else PROFILE, indent=2) + "\n",
        )
        if with_ci:
            write(root / ".github" / "workflows" / "ci.yml", CI_WORKFLOW)
            write(
                root / "pyproject.toml",
                "[project]\n"
                'name = "pptforge"\n'
                'requires-python = ">=3.11"\n'
                "[tool.pytest.ini_options]\n"
                'testpaths = ["tests"]\n',
            )
            write(root / "src" / "pptforge" / "__init__.py", "VERSION = '0.1.0'\n")
            write(root / "tests" / "test_sample.py", "def test_ok():\n    assert True\n")
            write(root / "examples" / "sample_spec.yaml", "pages: []\n")
        if with_root_placeholders:
            write(
                root / "root" / "apps.yaml",
                "apps:\n"
                "  - slug: REPLACE_WITH_YOUR_ADJUDICATOR_SLUG\n"
                "    app_id: 0\n",
            )
            write(
                root / "root" / "lightweight-policy.json",
                json.dumps({"root_fingerprint": "REPLACE_WITH_ROOT_FINGERPRINT"}) + "\n",
            )
            write(
                root / "root" / "authority.yaml",
                "seats:\n  author:\n    principals: [agent:REPLACE_WITH_YOUR_AUTHOR]\n",
            )
            write(
                root / "root" / "trustees.yaml",
                "trustees:\n  - id: REPLACE_WITH_YOUR_TRUSTEE_ID\n",
            )

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        payload: dict | None = None,
        repo_id: str | None = None,
        origin: str | None = None,
    ) -> tuple[int, dict, bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        body: bytes | None = None
        if method == "POST":
            headers["Content-Type"] = "application/json"
            headers["Origin"] = origin if origin is not None else self.origin
            body = json.dumps(payload if payload is not None else {}).encode("utf-8")
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        headers_out = dict(response.getheaders())
        connection.close()
        return response.status, headers_out, raw

    def get(self, path: str) -> tuple[int, dict]:
        status, _headers, body = self.request(path)
        return status, json.loads(body)

    def preview_get(self, repo_id: str | None = None) -> tuple[int, dict]:
        return self.get(f"/api/v1/repos/{repo_id or self.repo_id}/repair-plan")

    def preview_post(self, repo_id: str | None = None) -> tuple[int, dict]:
        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id or self.repo_id}/actions/repair-config",
            method="POST",
            payload={"preview": True},
        )
        return status, json.loads(body)

    def confirm(
        self, token: str | None, repo_id: str | None = None
    ) -> tuple[int, dict]:
        payload: dict = {"preview": False}
        if token is not None:
            payload["preview_token"] = token
        status, _headers, body = self.request(
            f"/api/v1/repos/{repo_id or self.repo_id}/actions/repair-config",
            method="POST",
            payload=payload,
        )
        return status, json.loads(body)

    def snapshot(self, root: Path | None = None) -> dict[str, bytes]:
        base = root or self.root
        return {
            path.relative_to(base).as_posix(): path.read_bytes()
            for path in sorted(base.rglob("*"))
            if path.is_file() and ".git" not in path.parts and not path.is_symlink()
        }

    def add_repo(
        self, name: str, *, profile_name: str = "profiles/change-harness.json",
        profile: dict | None = None, with_ci: bool = True,
        with_root_placeholders: bool = True,
    ) -> tuple[Path, str]:
        root = Path(self.state_tmp.name) / name
        slug = f"acme/{name}"
        self.write_base_repo(
            root,
            slug,
            profile_name=profile_name,
            profile=profile,
            with_ci=with_ci,
            with_root_placeholders=with_root_placeholders,
        )
        entry = self.server.workspace.add(root, slug)
        return root, entry.repo_id

    def test_preview_is_read_only_and_returns_exact_before_after_fields(self) -> None:
        before = self.snapshot()
        status, document = self.preview_get()
        self.assertEqual(status, 200, document)
        self.assertEqual(document["schema"], "change-harness/ui-config-repair/v0.1")
        self.assertTrue(document["preview"])
        self.assertFalse(document["writes_repository"])
        self.assertFalse(document["changed"])
        self.assertEqual(
            document["profile"], "profiles/change-harness.json"
        )
        self.assertEqual(
            document["would_write"], ["profiles/change-harness.json"]
        )
        self.assertEqual(
            document["before"],
            {
                "phases.static.command": "REPLACE_WITH_STATIC_COMMAND",
                "phases.tests.command": "REPLACE_WITH_TEST_COMMAND",
            },
        )
        self.assertEqual(
            document["after"],
            {
                "phases.static.command": "python -m ruff check src tests",
                "phases.tests.command": "python -m pytest",
            },
        )
        changes = {item["field"]: item for item in document["changes"]}
        self.assertEqual(
            changes["phases.static.command"]["before"],
            "REPLACE_WITH_STATIC_COMMAND",
        )
        self.assertEqual(
            changes["phases.static.command"]["after"],
            "python -m ruff check src tests",
        )
        self.assertEqual(
            changes["phases.tests.command"]["after"], "python -m pytest"
        )
        self.assertTrue(document["confirmable"])
        self.assertEqual(document["status"], "ready")
        self.assertIsInstance(document["preview_token"], str)
        self.assertTrue(document["preview_token"])
        self.assertIn("preview_expires_at", document)

        blockers = {
            item["path"]: item for item in document["manual_blockers"]
        }
        for relative in (
            "root/apps.yaml",
            "root/authority.yaml",
            "root/lightweight-policy.json",
            "root/trustees.yaml",
        ):
            self.assertIn(relative, blockers)
            self.assertTrue(blockers[relative]["blocked"])
            self.assertTrue(blockers[relative]["manual"])
            self.assertEqual(blockers[relative]["action"], "manual")
        self.assertEqual(document["manual_blockers"], document["remaining_manual_blockers"])
        self.assertTrue(document["blocked"])
        self.assertFalse(document["profile_blocked"])

        self.assertEqual(self.snapshot(), before)
        text = json.dumps(document)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn(SECRET_TOKEN, text)
        self.assertNotIn("SECRET-CI-TOKEN", text)
        self.assertNotIn("/tmp/sample.pptx", text)
        self.assertNotIn("/usr/bin/python", text)
        self.assertNotIn("protected", text.lower())

    def test_post_preview_mints_token_without_writing(self) -> None:
        before = self.snapshot()
        status, document = self.preview_post()
        self.assertEqual(status, 200, document)
        self.assertTrue(document["preview"])
        self.assertFalse(document["writes_repository"])
        self.assertTrue(document["preview_token"])
        self.assertEqual(self.snapshot(), before)

    def test_confirm_replaces_only_placeholders_and_preserves_unrelated_fields(self) -> None:
        status, preview = self.preview_get()
        self.assertEqual(status, 200, preview)
        token = preview["preview_token"]
        root_before = {
            relative: payload
            for relative, payload in self.snapshot().items()
            if relative.startswith("root/")
        }
        status, applied = self.confirm(token)
        self.assertEqual(status, 200, applied)
        self.assertFalse(applied["preview"])
        self.assertTrue(applied["writes_repository"])
        self.assertTrue(applied["changed"])
        self.assertTrue(applied["applied"])
        self.assertEqual(
            applied["written"], ["profiles/change-harness.json"]
        )
        self.assertNotIn(token, json.dumps(applied))

        profile_path = self.root / "profiles" / "change-harness.json"
        updated = json.loads(profile_path.read_text(encoding="utf-8"))
        expected = copy.deepcopy(PROFILE)
        expected["phases"]["static"]["command"] = "python -m ruff check src tests"
        expected["phases"]["tests"]["command"] = "python -m pytest"
        self.assertEqual(updated, expected)
        self.assertEqual(updated["phases"]["static"]["timeout"], 300)
        self.assertEqual(updated["phases"]["tests"]["timeout"], 900)
        self.assertEqual(updated["custom_keep"], PROFILE["custom_keep"])
        after_root = {
            relative: payload
            for relative, payload in self.snapshot().items()
            if relative.startswith("root/")
        }
        self.assertEqual(after_root, root_before)
        self.assertIn("root/apps.yaml", {b["path"] for b in applied["manual_blockers"]})

        text = json.dumps(applied)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(str(Path.home()), text)
        self.assertNotIn(SECRET_TOKEN, text)
        self.assertNotIn("protected", text.lower())

    def test_no_suggestion_fails_closed_with_no_token_or_write(self) -> None:
        root, repo_id = self.add_repo(
            "no-suggestion",
            with_ci=False,
            with_root_placeholders=False,
        )
        before = self.snapshot(root)
        status, document = self.preview_get(repo_id)
        self.assertEqual(status, 200, document)
        self.assertEqual(document["changes"], [])
        self.assertEqual(document["before"], {})
        self.assertEqual(document["after"], {})
        self.assertFalse(document["confirmable"])
        self.assertTrue(document["profile_blocked"])
        self.assertEqual(document["status"], "blocked")
        self.assertNotIn("preview_token", document)
        self.assertEqual(document["would_write"], [])
        blockers = {
            (item.get("field"), item.get("code"))
            for item in document["manual_blockers"]
        }
        self.assertIn(
            ("phases.static.command", "missing_suggestion"), blockers
        )
        self.assertIn(
            ("phases.tests.command", "missing_suggestion"), blockers
        )
        for blocker in document["manual_blockers"]:
            self.assertTrue(blocker["blocked"])
            self.assertEqual(blocker["action"], "manual")

        status, error = self.confirm("not-a-preview-token", repo_id)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")
        status, error = self.confirm(None, repo_id)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_required")
        self.assertEqual(self.snapshot(root), before)

    def test_placeholder_only_replaces_exact_command_placeholders(self) -> None:
        profile = copy.deepcopy(PROFILE)
        profile["project"] = "REPLACE_WITH_PROJECT"
        profile["phases"]["tests"]["command"] = (
            "python -m pytest && REPLACE_WITH_TEST_COMMAND"
        )
        root, repo_id = self.add_repo(
            "placeholder-only",
            profile=profile,
            with_root_placeholders=False,
        )
        status, preview = self.preview_get(repo_id)
        self.assertEqual(status, 200, preview)
        self.assertEqual(
            list(preview["after"]), ["phases.static.command"]
        )
        blockers = {
            (item.get("field"), item.get("code"))
            for item in preview["manual_blockers"]
        }
        self.assertIn(
            ("phases.tests.command", "placeholder_only"), blockers
        )
        self.assertIn(("project", "manual_placeholder"), blockers)
        self.assertTrue(preview["confirmable"])

        status, applied = self.confirm(preview["preview_token"], repo_id)
        self.assertEqual(status, 200, applied)
        updated = json.loads(
            (root / "profiles" / "change-harness.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            updated["phases"]["static"]["command"],
            "python -m ruff check src tests",
        )
        self.assertEqual(
            updated["phases"]["tests"]["command"],
            "python -m pytest && REPLACE_WITH_TEST_COMMAND",
        )
        self.assertEqual(updated["project"], "REPLACE_WITH_PROJECT")
        remaining = {
            (item.get("field"), item.get("code"))
            for item in applied["manual_blockers"]
        }
        self.assertIn(
            ("phases.tests.command", "placeholder_only"), remaining
        )
        self.assertIn(("project", "manual_placeholder"), remaining)

    def test_supported_configured_profile_path_is_repaired(self) -> None:
        profile_name = "profiles/custom-profile.json"
        root, repo_id = self.add_repo(
            "custom-profile",
            profile_name=profile_name,
            with_root_placeholders=False,
        )
        status, preview = self.preview_get(repo_id)
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["profile"], profile_name)
        self.assertEqual(preview["would_write"], [profile_name])
        status, applied = self.confirm(preview["preview_token"], repo_id)
        self.assertEqual(status, 200, applied)
        updated = json.loads((root / profile_name).read_text(encoding="utf-8"))
        self.assertEqual(
            updated["phases"]["static"]["command"],
            "python -m ruff check src tests",
        )
        self.assertEqual(updated["phases"]["tests"]["command"], "python -m pytest")

    def test_token_mismatch_replay_and_changed_preview_are_rejected(self) -> None:
        status, preview = self.preview_get()
        self.assertEqual(status, 200, preview)
        token = preview["preview_token"]

        other_root, other_id = self.add_repo(
            "token-other",
            with_root_placeholders=False,
        )
        other_before = self.snapshot(other_root)
        status, error = self.confirm(token, other_id)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")
        self.assertEqual(self.snapshot(other_root), other_before)

        # Flip a character in the middle: changing the final base64 character
        # can leave the decoded bytes unchanged because of padding bits.
        middle = len(token) // 2
        mutated = token[:middle] + ("x" if token[middle] != "x" else "y") + token[middle + 1 :]
        status, error = self.confirm(mutated)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

        profile_path = self.root / "profiles" / "change-harness.json"
        original = profile_path.read_text(encoding="utf-8")
        changed = json.loads(original)
        changed["phases"]["static"]["timeout"] = 301
        profile_path.write_text(json.dumps(changed, indent=2) + "\n", encoding="utf-8")
        changed_snapshot = self.snapshot()
        status, error = self.confirm(token)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")
        self.assertEqual(self.snapshot(), changed_snapshot)
        self.assertIn("REPLACE_WITH_STATIC_COMMAND", profile_path.read_text(encoding="utf-8"))

        status, error = self.confirm(None)
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_required")

    def test_non_profile_path_request_and_config_are_rejected(self) -> None:
        status, _headers, body = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/repair-config",
            method="POST",
            payload={"preview": True, "profile": "root/lightweight-policy.json"},
        )
        self.assertEqual(status, 400)
        error = json.loads(body)
        self.assertEqual(error["error"]["code"], "ui.repair.unsupported_profile")
        self.assertNotIn("REPLACE_WITH_ROOT_FINGERPRINT", body.decode("utf-8"))

        status, _headers, body = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/repair-config",
            method="POST",
            payload={"preview": False, "path": "../outside.json"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.action.unsafe_path")

        status, _headers, body = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/repair-config",
            method="POST",
            payload={
                "preview": True,
                "profile": "profiles/change-harness.json",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["preview_token"])

        root, repo_id = self.add_repo(
            "non-profile-config",
            profile_name="root/lightweight-policy.json",
            with_root_placeholders=False,
        )
        before = self.snapshot(root)
        status, document = self.preview_get(repo_id)
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.repair.unsupported_profile")
        self.assertEqual(self.snapshot(root), before)

    def test_symlink_and_path_traversal_are_refused(self) -> None:
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        outside_profile = outside / "profile.json"
        outside_profile.write_text(json.dumps(PROFILE) + "\n", encoding="utf-8")
        profile_path = self.root / "profiles" / "change-harness.json"
        profile_path.unlink()
        os.symlink(outside_profile, profile_path)
        status, document = self.preview_get()
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.action.unsafe_path")
        self.assertEqual(len(list(outside.iterdir())), 1)
        self.assertEqual(
            outside_profile.read_text(encoding="utf-8"),
            json.dumps(PROFILE) + "\n",
        )

        profile_path.unlink()
        profile_path.parent.rmdir()
        outside_dir = outside / "linked-profiles"
        outside_dir.mkdir()
        (outside_dir / "change-harness.json").write_text(
            json.dumps(PROFILE) + "\n", encoding="utf-8"
        )
        os.symlink(outside_dir, profile_path.parent)
        status, document = self.preview_get()
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.action.unsafe_path")
        status, document = self.preview_get()
        self.assertEqual(status, 400)
        self.assertEqual(
            (outside_dir / "change-harness.json").read_text(encoding="utf-8"),
            json.dumps(PROFILE) + "\n",
        )

        traversal_root, traversal_id = self.add_repo(
            "path-traversal",
            with_root_placeholders=False,
        )
        (traversal_root / "change-harness.yaml").write_text(
            "schema: change-harness/consumer/v0.1\n"
            "repo: acme/path-traversal\n"
            "mode: shadow\n"
            "layout: lightweight\n"
            "autonomy: R1\n"
            "profile: ../outside.json\n"
            "reviewers:\n"
            "  - seat: primary_reviewer\n"
            "  - seat: adversarial_reviewer\n"
            "  - seat: contracts_reviewer\n",
            encoding="utf-8",
        )
        status, document = self.preview_get(traversal_id)
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.repair.invalid_config")
        self.assertNotIn(str(outside), json.dumps(document))
        status, document = self.get(
            f"/api/v1/repos/{self.repo_id}/repair-plan?path=../outside.json"
        )
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.repair.invalid_query")

    def test_idempotent_rerun_does_not_rewrite_the_profile(self) -> None:
        status, preview = self.preview_get()
        self.assertEqual(status, 200, preview)
        status, applied = self.confirm(preview["preview_token"])
        self.assertEqual(status, 200, applied)
        profile_path = self.root / "profiles" / "change-harness.json"
        profile_bytes = profile_path.read_bytes()
        inode = profile_path.stat().st_ino

        status, second = self.preview_get()
        self.assertEqual(status, 200, second)
        self.assertEqual(second["changes"], [])
        self.assertTrue(second["already_repaired"])
        self.assertTrue(second["confirmable"])
        self.assertEqual(second["status"], "no_changes")
        self.assertEqual(second["would_write"], [])
        self.assertTrue(second["preview_token"])
        status, noop = self.confirm(second["preview_token"])
        self.assertEqual(status, 200, noop)
        self.assertFalse(noop["changed"])
        self.assertFalse(noop["applied"])
        self.assertFalse(noop["writes_repository"])
        self.assertEqual(noop["written"], [])
        self.assertTrue(noop["already_repaired"])
        self.assertTrue(noop["idempotent"])
        self.assertEqual(profile_path.read_bytes(), profile_bytes)
        self.assertEqual(profile_path.stat().st_ino, inode)

    def test_secret_like_profile_is_blocked_without_leaking_values(self) -> None:
        profile = copy.deepcopy(PROFILE)
        profile["deploy"] = {"token": PROFILE_SECRET}
        root, repo_id = self.add_repo(
            "secret-profile",
            profile=profile,
            with_root_placeholders=False,
        )
        before = self.snapshot(root)
        status, document = self.preview_get(repo_id)
        self.assertEqual(status, 200, document)
        self.assertEqual(document["changes"], [])
        self.assertFalse(document["confirmable"])
        self.assertTrue(document["profile_blocked"])
        self.assertNotIn("preview_token", document)
        blockers = {item["code"]: item for item in document["manual_blockers"]}
        self.assertIn("secret_like_content", blockers)
        self.assertTrue(blockers["secret_like_content"]["blocked"])
        self.assertTrue(blockers["secret_like_content"]["manual"])
        text = json.dumps(document)
        self.assertNotIn(PROFILE_SECRET, text)
        self.assertNotIn(str(root), text)
        self.assertNotIn(str(Path.home()), text)
        status, error = self.confirm("not-a-preview-token", repo_id)
        self.assertEqual(status, 400)
        self.assertEqual(self.snapshot(root), before)

    def test_manual_blockers_never_expose_absolute_paths_or_secrets(self) -> None:
        profile = copy.deepcopy(PROFILE)
        profile["phases"]["tests"]["command"] = (
            "/usr/bin/python REPLACE_WITH_TEST_COMMAND"
        )
        root, repo_id = self.add_repo(
            "redacted-blocker",
            profile=profile,
            with_root_placeholders=False,
        )
        status, document = self.preview_get(repo_id)
        self.assertEqual(status, 200, document)
        self.assertEqual(
            list(document["after"]), ["phases.static.command"]
        )
        blockers = {
            (item.get("field"), item.get("code")): item
            for item in document["manual_blockers"]
        }
        blocker = blockers[("phases.tests.command", "placeholder_only")]
        self.assertEqual(blocker["before"], "<redacted>")
        text = json.dumps(document)
        self.assertNotIn("/usr/bin/python", text)
        self.assertNotIn("SECRET-TEST-TOKEN", text)
        self.assertNotIn(str(root), text)
        self.assertNotIn(str(Path.home()), text)

    def test_repair_unknown_repo_and_method_errors(self) -> None:
        status, document = self.preview_get("r-missing")
        self.assertEqual(status, 404)
        self.assertEqual(document["error"]["code"], "ui.repo.not_found")
        status, _headers, body = self.request(
            "/api/v1/repos/r-missing/actions/repair-config",
            method="POST",
            payload={"preview": True},
        )
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.repo.not_found")
        status, _headers, body = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/repair-config",
            method="POST",
            payload={"preview": "yes"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.repair.invalid_preview")
        status, _headers, body = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/repair-config",
            method="POST",
            payload={},
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.repair.invalid_preview")
        status, _headers, body = self.request(
            f"/api/v1/repos/{self.repo_id}/actions/repair-config",
            method="POST",
            payload={"preview": True, "secret": "value"},
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "ui.repair.secret_material")


if __name__ == "__main__":
    unittest.main()
