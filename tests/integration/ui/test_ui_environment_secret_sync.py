from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import stat
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from change_harness.hosts.environment_sync import (
    ADMISSION_SECRET_NAMES,
    ADMISSION_SIGNING_SECRET_NAMES,
    DEFAULT_SIGNING_SECRET_REFERENCES,
    AdminAuthStatus,
    DeploymentBranchPolicy,
    EnvironmentState,
)
from change_harness.hosts.identity import MemorySecretStore, SecretReference
from change_harness.local_ui import server as ui_server

TOKEN = "ui-environment-sync-test-token"
REPO_SLUG = "acme/demo"
ADJUDICATOR_KEY_REF = SecretReference(
    "local", "github/adjudicator/11111/private-key"
)
MERGER_KEY_REF = SecretReference("local", "github/merger/33333/private-key")
MARKERS = {
    "CHANGE_HARNESS_APP_ID": "11111",
    "CHANGE_HARNESS_INSTALLATION_ID": "22222",
    "CHANGE_HARNESS_APP_PRIVATE_KEY": (
        "-----BEGIN RSA PRIVATE KEY-----\nAPP-PRIVATE-KEY-MARKER\n"
        "-----END RSA PRIVATE KEY-----"
    ),
    "CHANGE_HARNESS_MERGER_APP_ID": "33333",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID": "44444",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY": (
        "-----BEGIN RSA PRIVATE KEY-----\nMERGER-PRIVATE-KEY-MARKER\n"
        "-----END RSA PRIVATE KEY-----"
    ),
    "CHANGE_HARNESS_EVIDENCE_KEY": "EVIDENCE-KEY-MARKER",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD": "EVIDENCE-PASSWORD-MARKER",
    "CHANGE_HARNESS_PERMIT_KEY": "PERMIT-KEY-MARKER",
    "CHANGE_HARNESS_PERMIT_PASSWORD": "PERMIT-PASSWORD-MARKER",
}
SECRET_MARKERS = (
    "APP-PRIVATE-KEY-MARKER",
    "MERGER-PRIVATE-KEY-MARKER",
    "EVIDENCE-KEY-MARKER",
    "EVIDENCE-PASSWORD-MARKER",
    "PERMIT-KEY-MARKER",
    "PERMIT-PASSWORD-MARKER",
)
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
    "project": "environment-sync-fixture",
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
TEMPLATE_APPS = """\
apps:
  - slug: REPLACE_WITH_APP_SLUG
    role: adjudicator
    app_id: REPLACE_WITH_APP_ID
    installation_id: REPLACE_WITH_INSTALLATION_ID
  - slug: REPLACE_WITH_MERGER_APP_SLUG
    role: merger
    app_id: REPLACE_WITH_MERGER_APP_ID
    installation_id: REPLACE_WITH_MERGER_INSTALLATION_ID
"""


class FakeEnvironmentAdminTransport:
    host = "github"

    def __init__(self) -> None:
        self.authenticated = True
        self.repository: str | None = REPO_SLUG
        self.environment: EnvironmentState | None = None
        self.policies: list[DeploymentBranchPolicy] = []
        self.secret_names: set[str] = set()
        self.stored_secrets: dict[str, str] = {}
        self.write_calls: list[tuple[str, ...]] = []
        self.fail_on: str | None = None
        self.fail_marker = ""
        self._next_id = 1

    def __repr__(self) -> str:
        return "FakeEnvironmentAdminTransport(repository=%r)" % self.repository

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
        if self.fail_on == "configure_environment":
            raise RuntimeError(f"configure failed {self.fail_marker}")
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
        if self.fail_on == "add_branch_policy":
            raise RuntimeError(f"add policy failed {self.fail_marker}")
        self.policies.append(
            DeploymentBranchPolicy(id=self._next_id, name=branch, type="branch")
        )
        self._next_id += 1

    def delete_branch_policy(
        self, repository: str, environment: str, policy_id: int
    ) -> None:
        self.write_calls.append(("delete_branch_policy", str(policy_id)))
        if self.fail_on == "delete_branch_policy":
            raise RuntimeError(f"delete policy failed {self.fail_marker}")
        self.policies = [item for item in self.policies if item.id != policy_id]

    def list_secret_names(self, repository: str, environment: str) -> frozenset[str]:
        return frozenset(self.secret_names | set(self.stored_secrets))

    def set_environment_secret(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        self.write_calls.append(("set_environment_secret", name))
        if self.fail_on == "set_environment_secret":
            raise RuntimeError(f"set secret failed {value} {self.fail_marker}")
        self.stored_secrets[name] = value
        self.secret_names.add(name)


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


def seed_secrets(
    store: MemorySecretStore,
    *,
    private_keys: bool = True,
    signing: bool = True,
) -> None:
    if private_keys:
        store.store(
            ADJUDICATOR_KEY_REF, MARKERS["CHANGE_HARNESS_APP_PRIVATE_KEY"]
        )
        store.store(MERGER_KEY_REF, MARKERS["CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY"])
    if signing:
        for name in ADMISSION_SIGNING_SECRET_NAMES:
            store.store(DEFAULT_SIGNING_SECRET_REFERENCES[name], MARKERS[name])


def assert_no_markers(test: unittest.TestCase, value: object) -> None:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    for marker in SECRET_MARKERS:
        test.assertNotIn(marker, text)


class UiEnvironmentSyncTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.root = base / "repo"
        self.root.mkdir()
        write(self.root / "change-harness.yaml", CONFIG)
        write(
            self.root / "profiles" / "change-harness.json",
            json.dumps(PROFILE, indent=2, sort_keys=True) + "\n",
        )
        write(self.root / "root" / "apps.yaml", APPS)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "environment-sync@example.test")
        git(self.root, "config", "user.name", "Environment Sync Test")
        git(self.root, "remote", "add", "origin", "https://github.com/acme/demo.git")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "environment sync fixture")
        git(self.root, "branch", "-m", "main")
        self.store = MemorySecretStore()
        seed_secrets(self.store)
        self.state_dir = base / "identity-state"
        self.workspace_path = base / "workspace.json"
        self.transport = FakeEnvironmentAdminTransport()
        self.server = ui_server.create_server(
            self.root,
            REPO_SLUG,
            port=0,
            token=TOKEN,
            workspace_path=self.workspace_path,
            identity_state_dir=self.state_dir,
            identity_secret_store=self.store,
            environment_admin_transport=self.transport,
        )
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.port = self.server.server_address[1]
        self.entry = self.server.workspace.entries()[0]
        self.repo_id = self.entry.repo_id
        self.sync_path = f"/api/v1/repos/{self.repo_id}/identity/environment/sync"
        self.status_path = f"/api/v1/repos/{self.repo_id}/identity/environment"

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        body: dict | None = None,
        token: str | None = TOKEN,
    ) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers: dict[str, str] = {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
            payload = json.dumps(body).encode("utf-8")
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data

    def json_request(
        self, path: str, *, method: str = "GET", body: dict | None = None
    ) -> tuple[int, dict]:
        status, data = self.request(path, method=method, body=body)
        return status, json.loads(data)

    def preview(self, **extra: object) -> tuple[int, dict]:
        return self.json_request(
            self.sync_path,
            method="POST",
            body={"preview": True, **extra},
        )

    def confirm(self, preview_token: object, **extra: object) -> tuple[int, dict]:
        return self.json_request(
            self.sync_path,
            method="POST",
            body={
                "preview": False,
                "preview_token": preview_token,
                **extra,
            },
        )

    def test_status_and_setup_expose_opaque_sync_status_without_secrets(self) -> None:
        status, document = self.json_request(self.status_path)
        self.assertEqual(status, 200)
        self.assertEqual(
            document["schema"], "change-harness/environment-sync-status/v0.1"
        )
        self.assertEqual(document["host"], "github")
        self.assertFalse(document["verified"])
        self.assertFalse(document["protected"])
        self.assertFalse(document["protection_claimed"])
        self.assertTrue(document["available"])
        self.assertTrue(document["can_confirm"])
        self.assertEqual(document["state"], "ready")
        self.assertEqual(
            [item["name"] for item in document["secret_mapping"]],
            list(ADMISSION_SECRET_NAMES),
        )
        self.assertEqual(document["missing_secret_names"], [])
        assert_no_markers(self, document)

        status, setup = self.json_request(f"/api/v1/repos/{self.repo_id}/setup")
        self.assertEqual(status, 200)
        sync = setup["identity"]["environment"]["sync"]
        self.assertEqual(sync["schema"], document["schema"])
        self.assertEqual(sync["state"], "ready")
        self.assertEqual(sync["available_secret_names"], list(ADMISSION_SECRET_NAMES))
        self.assertFalse(sync["verified"])
        self.assertFalse(setup["identity"]["environment"]["sync"].get("protected", False))
        assert_no_markers(self, setup)

    def test_preview_is_read_only_and_returns_confirmation_token(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            status, document = self.preview()
        self.assertEqual(status, 200)
        self.assertTrue(document["preview"])
        self.assertEqual(document["status"], "planned")
        self.assertEqual(document["environment_action"], "create")
        self.assertEqual(document["branch_policies"]["add"], ["main"])
        self.assertEqual(document["available_secrets"], list(ADMISSION_SECRET_NAMES))
        self.assertEqual(document["missing_secrets"], [])
        self.assertIsInstance(document["preview_token"], str)
        self.assertTrue(document["preview_token"])
        self.assertTrue(document["preview_expires_at"])
        self.assertFalse(document["protected"])
        self.assertFalse(document["verified"])
        self.assertEqual(self.transport.write_calls, [])
        self.assertEqual(self.transport.stored_secrets, {})
        assert_no_markers(self, document)
        assert_no_markers(self, buffer.getvalue())

    def test_confirm_applies_and_audit_record_is_non_secret_and_rerun_idempotent(self) -> None:
        _status, preview = self.preview()
        status, document = self.confirm(preview["preview_token"])
        self.assertEqual(status, 200)
        self.assertFalse(document["preview"])
        self.assertEqual(document["status"], "synced")
        self.assertTrue(document["complete"])
        self.assertEqual(document["written_secret_names"], list(ADMISSION_SECRET_NAMES))
        self.assertEqual(document["missing_secrets"], [])
        self.assertTrue(document["environment_written"])
        self.assertTrue(document["branch_policies_changed"])
        self.assertEqual(
            self.transport.environment,
            EnvironmentState(
                name="admission",
                can_admins_bypass=False,
                protected_branches=False,
                custom_branch_policies=True,
            ),
        )
        self.assertEqual(
            [(item.name, item.type) for item in self.transport.policies],
            [("main", "branch")],
        )
        self.assertEqual(self.transport.stored_secrets, MARKERS)
        self.assertFalse(document["protected"])
        self.assertFalse(document["verified"])
        assert_no_markers(self, document)

        audit_files = sorted(self.state_dir.glob("environment-sync-*.json"))
        self.assertEqual(len(audit_files), 1)
        audit_path = audit_files[0]
        audit_text = audit_path.read_text(encoding="utf-8")
        assert_no_markers(self, audit_text)
        audit = json.loads(audit_text)
        self.assertEqual(audit["schema"], "change-harness/environment-sync-record/v0.1")
        self.assertEqual(audit["status"], "synced")
        self.assertEqual(audit["written_secret_names"], list(ADMISSION_SECRET_NAMES))
        self.assertFalse(audit["protected"])
        self.assertFalse(audit["verified"])
        self.assertEqual(stat.S_IMODE(os.stat(audit_path).st_mode), 0o600)

        status_code, sync_status = self.json_request(self.status_path)
        self.assertEqual(status_code, 200)
        self.assertEqual(sync_status["state"], "synced")
        self.assertEqual(sync_status["last_sync"]["status"], "synced")
        assert_no_markers(self, sync_status)

        self.transport.write_calls.clear()
        status_code, second_preview = self.preview()
        self.assertEqual(status_code, 200)
        self.assertEqual(second_preview["environment_action"], "unchanged")
        self.assertEqual(second_preview["branch_policies"]["action"], "unchanged")
        self.assertEqual(second_preview["branch_policies"]["add"], [])
        self.assertEqual(second_preview["branch_policies"]["remove"], [])
        self.assertEqual(self.transport.write_calls, [])
        status_code, second = self.confirm(second_preview["preview_token"])
        self.assertEqual(status_code, 200)
        self.assertEqual(second["status"], "synced")
        self.assertFalse(second["environment_written"])
        self.assertFalse(second["branch_policies_changed"])
        self.assertEqual(second["written_secret_names"], list(ADMISSION_SECRET_NAMES))
        self.assertFalse(
            any(
                call[0]
                in {
                    "configure_environment",
                    "add_branch_policy",
                    "delete_branch_policy",
                }
                for call in self.transport.write_calls
            )
        )
        assert_no_markers(self, second)

    def test_confirm_requires_valid_preview_token(self) -> None:
        status, document = self.json_request(
            self.sync_path,
            method="POST",
            body={"preview": False},
        )
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.preview_required")
        status, document = self.confirm("not-a-token")
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.preview_invalid")
        self.assertEqual(self.transport.write_calls, [])

        status, preview = self.preview()
        self.assertEqual(status, 200)
        self.transport.environment = EnvironmentState(
            name="admission",
            can_admins_bypass=True,
            protected_branches=True,
            custom_branch_policies=False,
        )
        status, document = self.confirm(preview["preview_token"])
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.preview_invalid")
        self.assertEqual(self.transport.write_calls, [])

    def test_missing_auth_refuses_without_writes(self) -> None:
        self.transport.authenticated = False
        self.transport.repository = None
        status, document = self.preview()
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.not_authenticated")
        self.assertFalse(self.transport.write_calls)

    def test_wrong_repository_refuses_without_writes(self) -> None:
        self.transport.repository = "other/repo"
        status, document = self.preview()
        self.assertEqual(status, 400)
        self.assertEqual(
            document["error"]["code"], "ui.environment.repository_mismatch"
        )
        self.assertEqual(self.transport.write_calls, [])

        self.transport.repository = REPO_SLUG
        write(
            self.root / "change-harness.yaml",
            CONFIG.replace("repo: acme/demo", "repo: other/repo"),
        )
        status, document = self.preview()
        self.assertEqual(status, 400)
        self.assertEqual(
            document["error"]["code"], "ui.environment.repository_mismatch"
        )
        self.assertEqual(self.transport.write_calls, [])

    def test_wrong_branch_refuses_without_writes(self) -> None:
        status, document = self.preview(branch="develop")
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.branch_mismatch")
        self.assertEqual(self.transport.write_calls, [])

        write(
            self.root / "change-harness.yaml",
            CONFIG.replace("deployment_branch: main", "deployment_branch: develop"),
        )
        status, document = self.preview()
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.branch_mismatch")
        self.assertEqual(self.transport.write_calls, [])

    def test_placeholder_and_missing_identities_refuse(self) -> None:
        write(self.root / "root" / "apps.yaml", TEMPLATE_APPS)
        status, document = self.preview()
        self.assertEqual(status, 400)
        self.assertEqual(
            document["error"]["code"], "ui.environment.identity_placeholder"
        )
        self.assertEqual(self.transport.write_calls, [])

        (self.root / "root" / "apps.yaml").unlink()
        status, document = self.preview()
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.identity_missing")
        self.assertEqual(self.transport.write_calls, [])

    def test_missing_required_secret_reported_and_confirm_refused(self) -> None:
        self.store.delete(ADJUDICATOR_KEY_REF)
        status, preview = self.preview()
        self.assertEqual(status, 200)
        self.assertIn("CHANGE_HARNESS_APP_PRIVATE_KEY", preview["missing_secrets"])
        self.assertFalse(preview["can_confirm"])
        self.assertTrue(preview["blockers"])
        assert_no_markers(self, preview)
        status, document = self.confirm(preview["preview_token"])
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.missing_secret")
        self.assertEqual(self.transport.write_calls, [])

    def test_missing_signing_secrets_produce_partial_sync_without_inventing(self) -> None:
        for name in ADMISSION_SIGNING_SECRET_NAMES:
            self.store.delete(DEFAULT_SIGNING_SECRET_REFERENCES[name])
        status, preview = self.preview()
        self.assertEqual(status, 200)
        self.assertEqual(preview["missing_secrets"], list(ADMISSION_SIGNING_SECRET_NAMES))
        self.assertTrue(preview["can_confirm"])
        status, document = self.confirm(preview["preview_token"])
        self.assertEqual(status, 200)
        self.assertEqual(document["status"], "partial")
        self.assertFalse(document["complete"])
        self.assertEqual(
            document["missing_secrets"], list(ADMISSION_SIGNING_SECRET_NAMES)
        )
        self.assertEqual(
            document["written_secret_names"],
            [
                name
                for name in ADMISSION_SECRET_NAMES
                if name not in ADMISSION_SIGNING_SECRET_NAMES
            ],
        )
        self.assertEqual(
            set(self.transport.stored_secrets),
            set(document["written_secret_names"]),
        )
        self.assertFalse(document["protected"])
        self.assertFalse(document["verified"])
        assert_no_markers(self, document)

        status_code, sync_status = self.json_request(self.status_path)
        self.assertEqual(status_code, 200)
        self.assertEqual(sync_status["state"], "partial")
        self.assertEqual(
            sync_status["missing_secret_names"], list(ADMISSION_SIGNING_SECRET_NAMES)
        )

    def test_secret_material_in_request_is_rejected_and_not_echoed(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            status, data = self.request(
                self.sync_path,
                method="POST",
                body={
                    "preview": True,
                    "private_key": MARKERS["CHANGE_HARNESS_APP_PRIVATE_KEY"],
                },
            )
        document = json.loads(data)
        self.assertEqual(status, 400)
        self.assertEqual(
            document["error"]["code"], "ui.environment.secret_material"
        )
        self.assertNotIn(MARKERS["CHANGE_HARNESS_APP_PRIVATE_KEY"], data.decode("utf-8"))
        self.assertNotIn("APP-PRIVATE-KEY-MARKER", buffer.getvalue())
        self.assertEqual(self.transport.write_calls, [])

    def test_command_failure_is_safe_and_redacted(self) -> None:
        self.transport.fail_on = "configure_environment"
        self.transport.fail_marker = "STDERR-FAILURE-MARKER"
        status, preview = self.preview()
        self.assertEqual(status, 200)
        status, document = self.confirm(preview["preview_token"])
        self.assertEqual(status, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.transport_failed")
        self.assertNotIn("STDERR-FAILURE-MARKER", json.dumps(document))
        assert_no_markers(self, document)
        self.assertEqual(self.transport.stored_secrets, {})


if __name__ == "__main__":
    unittest.main()
