"""Preview-before-write tests for the local setup form API.

The setup action is deliberately separate from the scaffold: it calls
``change_harness.setup.build_setup``, never accepts private material, and binds
a short-lived token to the canonical plan and repository.
"""

from __future__ import annotations

import http.client
import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.local_ui import server as ui_server

TOKEN = "ui-setup-test-token"
REPO_SLUG = "acme/setup-demo"
OTHER_SLUG = "acme/setup-other"
HARNESS_SHA = "a" * 40
SECRET_LIKE_VALUES = (
    "password=hunter2",
    "github_pat_" + "11ABCDEFG01234567890",
    "sk-" + "ABCDEFGHIJKLMNOPQRSTUVWX",
    "glpat-" + "ABCDEFGHIJKLMNOPQRSTUV",
)
CONFIG = (
    "schema: change-harness/consumer/v0.1\n"
    "repo: {repo}\n"
    "mode: shadow\n"
    "layout: lightweight\n"
    "autonomy: R2\n"
    "profile: profiles/change-harness.json\n"
)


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


class UiSetupActionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        write(self.root / "change-harness.yaml", CONFIG.format(repo=REPO_SLUG))
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.state = Path(self.tmp.name) / "state"
        self.state.mkdir()
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=self.state / "workspace.json",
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

    def request(self, payload: dict, *, path: str | None = None) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "POST",
            path or f"/api/v1/repos/{self.repo_id}/actions/setup",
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

    def get(self, path: str) -> tuple[int, dict]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(
            "GET",
            path,
            headers={
                "Authorization": f"Bearer {TOKEN}",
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

    def preview(self, **overrides: object) -> tuple[int, dict]:
        return self.request({"preview": True, "plan": plan(**overrides)})

    def test_preview_is_read_only_and_returns_a_token(self) -> None:
        before = self.snapshot()
        status, document = self.preview()
        self.assertEqual(status, 200, document)
        self.assertTrue(document["preview"])
        self.assertFalse(document["writes_repository"])
        self.assertTrue(document["would_write"])
        self.assertIn("preview_token", document)
        self.assertEqual(self.snapshot(), before)

    def test_write_requires_token_and_writes_candidates(self) -> None:
        status, preview = self.preview()
        self.assertEqual(status, 200, preview)
        status, error = self.request({"preview": False, "plan": plan()})
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_required")
        status, document = self.request(
            {
                "preview": False,
                "plan": plan(),
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, document)
        self.assertTrue(document["writes_repository"])
        self.assertTrue((self.root / "policies" / "consumer.policy.json").is_file())
        self.assertTrue((self.root / "SETUP.md").is_file())
        self.assertNotIn(preview["preview_token"], json.dumps(document))

    def test_r3_shadow_setup_plan_writes_r3_profile_and_config(self) -> None:
        overrides = {
            "target_risk": "R3",
            "mode": "shadow",
            "profile": "acme-r3",
        }
        status, preview = self.preview(**overrides)
        self.assertEqual(status, 200, preview)
        self.assertIn("profiles/r3.json", preview["would_write"])
        self.assertIn("SETUP.md", preview["would_write"])
        status, document = self.request(
            {
                "preview": False,
                "plan": plan(**overrides),
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, document)
        self.assertTrue(document["writes_repository"])
        self.assertTrue((self.root / "profiles" / "r3.json").is_file())
        self.assertFalse((self.root / "profiles" / "r2.json").exists())
        config = (self.root / "change-harness.candidate.yaml").read_text(encoding="utf-8")
        self.assertIn("mode: shadow", config)
        self.assertIn("autonomy: R3", config)
        self.assertIn("profile: profiles/r3.json", config)

    def test_secret_material_is_rejected(self) -> None:
        status, error = self.request(
            {"preview": True, "plan": plan(private_key="do-not-store-me")}
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.setup.invalid")
        self.assertNotIn("do-not-store-me", json.dumps(error))

    def test_changed_plan_is_rejected(self) -> None:
        status, preview = self.preview()
        self.assertEqual(status, 200, preview)
        changed = plan()
        changed["reviewers"][0]["principal"] = "agent:changed"
        status, error = self.request(
            {
                "preview": False,
                "plan": changed,
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

    def test_plan_defaults_prefer_the_explicit_config_branch(self) -> None:
        write(
            self.root / "change-harness.yaml",
            CONFIG.format(repo=REPO_SLUG) + "branch: release/1.0\n",
        )
        status, document = self.get(f"/api/v1/repos/{self.repo_id}/setup")
        self.assertEqual(status, 200, document)
        self.assertEqual(document["plan_defaults"]["branch"], "release/1.0")

    def test_omitted_branch_uses_detected_default_branch(self) -> None:
        subprocess.run(
            ["git", "symbolic-ref", "HEAD", "refs/heads/trunk"],
            cwd=self.root,
            check=True,
        )
        status, preview = self.preview()
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["plan"]["branch"], "trunk")
        status, written = self.request(
            {
                "preview": False,
                "plan": plan(),
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, written)
        config = (self.root / "change-harness.candidate.yaml").read_text(
            encoding="utf-8"
        )
        self.assertIn("branch: trunk", config)
        self.assertIn("deployment_branch: trunk", config)

    def test_branch_is_shared_by_config_ruleset_and_caller(self) -> None:
        status, preview = self.preview(branch="release/1.0")
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["plan"]["branch"], "release/1.0")
        status, written = self.request(
            {
                "preview": False,
                "plan": plan(branch="release/1.0"),
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, written)
        config = (self.root / "change-harness.candidate.yaml").read_text(
            encoding="utf-8"
        )
        ruleset = json.loads(
            (self.root / "ruleset.candidate.json").read_text(encoding="utf-8")
        )
        caller = (self.root / "base-ref-caller.candidate.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("branch: release/1.0", config)
        self.assertIn("deployment_branch: release/1.0", config)
        self.assertEqual(
            ruleset["conditions"]["ref_name"]["include"],
            ["refs/heads/release/1.0"],
        )
        self.assertIn('branches: ["release/1.0"]', caller)

    def test_invalid_branch_is_rejected_without_writes(self) -> None:
        before = self.snapshot()
        for branch in ("../main", "release//1.0", "release 1.0", "/main"):
            with self.subTest(branch=branch):
                status, error = self.request(
                    {"preview": True, "plan": plan(branch=branch)}
                )
                self.assertEqual(status, 400, error)
                self.assertEqual(
                    error["error"]["code"], "ui.setup.invalid_branch"
                )
                self.assertIn("保护分支无效", error["error"]["message"])
                self.assertNotIn("preview_token", error)
                self.assertEqual(self.snapshot(), before)

    def test_existing_candidates_need_force(self) -> None:
        status, preview = self.preview()
        self.assertEqual(status, 200, preview)
        status, document = self.request(
            {
                "preview": False,
                "plan": plan(),
                "preview_token": preview["preview_token"],
            }
        )
        self.assertEqual(status, 200, document)
        status, error = self.preview()
        self.assertEqual(status, 200)
        self.assertIn("preview_token", error)
        status, error = self.request(
            {
                "preview": False,
                "plan": plan(),
                "preview_token": error["preview_token"],
            }
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.setup.failed")

    def test_other_repository_token_is_rejected(self) -> None:
        other = Path(self.tmp.name) / "other"
        write(other / "change-harness.yaml", CONFIG.format(repo=OTHER_SLUG))
        subprocess.run(["git", "init", "-q"], cwd=other, check=True)
        entry = self.server.workspace.add(other, OTHER_SLUG)
        status, preview = self.preview()
        self.assertEqual(status, 200, preview)
        status, error = self.request(
            {
                "preview": False,
                "plan": plan(repo=OTHER_SLUG),
                "preview_token": preview["preview_token"],
            },
            path=f"/api/v1/repos/{entry.repo_id}/actions/setup",
        )
        self.assertEqual(status, 400)
        self.assertEqual(error["error"]["code"], "ui.action.preview_invalid")

    def test_secret_like_reviewer_and_config_values_are_rejected_on_preview(self) -> None:
        before = self.snapshot()
        for secret in SECRET_LIKE_VALUES:
            for field in ("reviewers", "config"):
                with self.subTest(secret=secret, field=field):
                    candidate = plan()
                    if field == "reviewers":
                        candidate["reviewers"][0]["context"] = secret
                    else:
                        candidate["profile"] = secret
                    status, error = self.request({"preview": True, "plan": candidate})
                    self.assertEqual(status, 400, error)
                    self.assertEqual(error["error"]["code"], "ui.setup.invalid")
                    self.assertNotIn("preview_token", error)
                    self.assertNotIn(secret, json.dumps(error))
                    self.assertEqual(self.snapshot(), before)

    def test_secret_like_reviewer_and_config_values_are_rejected_on_write(self) -> None:
        before = self.snapshot()
        status, preview = self.preview()
        self.assertEqual(status, 200, preview)
        for secret in SECRET_LIKE_VALUES:
            for field in ("reviewers", "config"):
                with self.subTest(secret=secret, field=field):
                    candidate = plan()
                    if field == "reviewers":
                        candidate["reviewers"][0]["vendor"] = secret
                    else:
                        candidate["test_command"] = secret
                    status, error = self.request(
                        {
                            "preview": False,
                            "plan": candidate,
                            "preview_token": preview["preview_token"],
                        }
                    )
                    self.assertEqual(status, 400, error)
                    self.assertEqual(error["error"]["code"], "ui.setup.invalid")
                    self.assertNotIn(secret, json.dumps(error))
                    self.assertEqual(self.snapshot(), before)

    def test_validation_errors_do_not_echo_caller_paths_or_secrets(self) -> None:
        duplicate_path = plan()
        duplicate_path["reviewers"][0]["context"] = "/etc/passwd"
        duplicate_path["reviewers"][1]["context"] = "/etc/passwd"
        duplicate_private = plan()
        duplicate_private["reviewers"][0]["context"] = "/var/private/x"
        duplicate_private["reviewers"][1]["context"] = "/var/private/x"
        duplicate_windows = plan()
        duplicate_windows["reviewers"][0]["context"] = "C:\\Users\\Alice\\secret.txt"
        duplicate_windows["reviewers"][1]["context"] = "C:\\Users\\Alice\\secret.txt"
        duplicate_unc = plan()
        duplicate_unc["reviewers"][0]["context"] = "\\\\server\\share\\secret.txt"
        duplicate_unc["reviewers"][1]["context"] = "\\\\server\\share\\secret.txt"
        secret_value = plan(test_command="password=hunter2")
        secret_key = plan(**{"password=hunter2": "value"})
        for candidate, leaked in (
            (duplicate_path, "/etc/passwd"),
            (duplicate_private, "/var/private/x"),
            (duplicate_windows, "C:\\Users\\Alice\\secret.txt"),
            (duplicate_unc, "\\\\server\\share\\secret.txt"),
            (secret_value, "hunter2"),
            (secret_value, "password=hunter2"),
            (secret_key, "hunter2"),
        ):
            with self.subTest(leaked=leaked):
                status, error = self.request({"preview": True, "plan": candidate})
                self.assertEqual(status, 400, error)
                self.assertEqual(error["error"]["code"], "ui.setup.invalid")
                body = json.dumps(error)
                self.assertNotIn(leaked, body)
                self.assertNotIn("preview_token", error)

    def test_custom_base_ref_check_is_rejected(self) -> None:
        candidate = plan(
            base_ref_check="custom-base-ref",
            required_checks=["change-harness/verdict", "change-harness/root-approval"],
        )

        status, error = self.request({"preview": True, "plan": candidate})

        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.setup.invalid")
        self.assertIn("base-ref", error["error"]["message"])

    def test_self_hosted_refuses_all_new_consumer_mutations(self) -> None:
        write(
            self.root / "root" / "self-hosted.json",
            '{"schema": "change-harness/self-hosted-root/v0.1"}\n',
        )
        before = self.snapshot()
        cases = (
            ("/identity/reconcile", {"role": "adjudicator"}),
            ("/identity/begin", {"role": "adjudicator"}),
            ("/identity/environment/sync", {"preview": True}),
            (
                "/actions/ci-binding",
                {"preview": True, "workflow": "ci.yml", "job": "test"},
            ),
            ("/actions/repair-config", {"preview": True}),
        )
        for suffix, payload in cases:
            with self.subTest(suffix=suffix):
                status, error = self.request(
                    payload, path=f"/api/v1/repos/{self.repo_id}{suffix}"
                )
                self.assertEqual(status, 409, error)
                self.assertEqual(error["error"]["code"], "ui.setup.unavailable")
        self.assertEqual(self.snapshot(), before)

    def test_self_hosted_instance_refuses_setup_and_hides_the_form(self) -> None:
        write(self.root / "root" / "self-hosted.json", '{"schema": "change-harness/self-hosted-root/v0.1"}\n')
        before = self.snapshot()
        status, error = self.preview()
        self.assertEqual(status, 400, error)
        self.assertEqual(error["error"]["code"], "ui.setup.unavailable")
        self.assertEqual(self.snapshot(), before)
        status, document = self.get(f"/api/v1/repos/{self.repo_id}/setup")
        self.assertEqual(status, 200, document)
        self.assertEqual(document["classification"], "self-hosted")
        self.assertNotIn("setup", document["safe_actions"])


if __name__ == "__main__":
    unittest.main()
