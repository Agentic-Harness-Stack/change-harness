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
    DEFAULT_PROVIDER_SECRET_REFERENCES,
    DEFAULT_SIGNING_SECRET_REFERENCES,
    EnvironmentState,
)
from change_harness.hosts.identity import MemorySecretStore, SecretReference
from change_harness.local_ui import server as ui_server

TOKEN = "ui-gha-environment-sync-test-token"
REPO_SLUG = "acme/demo"
KILO_SECRET = "CHANGE_HARNESS_KILO_API_KEY"
WORKBUDDY_SECRET = "CHANGE_HARNESS_WORKBUDDY_API_KEY"
PRIMARY_REVIEWER_SECRET = "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY"
ADVERSARIAL_REVIEWER_SECRET = (
    "CHANGE_HARNESS_REVIEWER_ADVERSARIAL_REVIEWER_PRIVATE_KEY"
)
KILO_MARKER = "KILO-CREDENTIAL-MARKER"
WORKBUDDY_MARKER = "WORKBUDDY-CREDENTIAL-MARKER"
PRIMARY_KEY_MARKER = "PRIMARY-REVIEWER-KEY-MARKER"
ADVERSARIAL_KEY_MARKER = "ADVERSARIAL-REVIEWER-KEY-MARKER"
LEGACY_MARKERS = {
    "CHANGE_HARNESS_APP_PRIVATE_KEY": "APP-PRIVATE-KEY-MARKER",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY": "MERGER-PRIVATE-KEY-MARKER",
    "CHANGE_HARNESS_EVIDENCE_KEY": "EVIDENCE-KEY-MARKER",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD": "EVIDENCE-PASSWORD-MARKER",
    "CHANGE_HARNESS_PERMIT_KEY": "PERMIT-KEY-MARKER",
    "CHANGE_HARNESS_PERMIT_PASSWORD": "PERMIT-PASSWORD-MARKER",
}
SECRET_MARKERS = (
    *LEGACY_MARKERS.values(),
    KILO_MARKER,
    WORKBUDDY_MARKER,
    PRIMARY_KEY_MARKER,
    ADVERSARIAL_KEY_MARKER,
)
ADJUDICATOR_KEY_REF = SecretReference(
    "local", "github/adjudicator/11111/private-key"
)
MERGER_KEY_REF = SecretReference("local", "github/merger/33333/private-key")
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
    "project": "gha-environment-sync-fixture",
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
REVIEWER_PLAN = {
    "schema": "change-harness/reviewer-plan/v0.1",
    "assurance": "dual",
    "target_risk": "R2",
    "seats": [
        {
            "seat": "primary_reviewer",
            "provider": "workbuddy-code-cli",
            "internet_environment": "internal",
        },
        {
            "seat": "adversarial_reviewer",
            "provider": "kilo-cloud",
        },
    ],
}


class FakeGhaEnvironmentTransport:
    host = "github"

    def __init__(self) -> None:
        self.authenticated = True
        self.repository: str | None = REPO_SLUG
        self.environment: EnvironmentState | None = None
        self.policies: list = []
        self.secret_names: set[str] = set()
        self.stored_secrets: dict[str, str] = {}
        self.variable_names: set[str] = set()
        self.stored_variables: dict[str, str] = {}
        self.write_calls: list[tuple[str, ...]] = []
        self._next_id = 1

    def auth_status(self, repository: str):
        from change_harness.hosts.environment_sync import AdminAuthStatus

        if not self.authenticated:
            return AdminAuthStatus(authenticated=False, reason="not_authenticated")
        return AdminAuthStatus(authenticated=True, repository=self.repository)

    def get_environment(self, repository: str, environment: str):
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
        from change_harness.hosts.environment_sync import EnvironmentState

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

    def list_branch_policies(self, repository: str, environment: str):
        return tuple(self.policies)

    def add_branch_policy(self, repository: str, environment: str, branch: str):
        from change_harness.hosts.environment_sync import DeploymentBranchPolicy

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

    def list_variable_names(
        self, repository: str, environment: str
    ) -> frozenset[str]:
        return frozenset(self.variable_names | set(self.stored_variables))

    def set_environment_variable(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        self.write_calls.append(("set_environment_variable", name))
        self.stored_variables[name] = value
        self.variable_names.add(name)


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


def assert_no_markers(test: unittest.TestCase, value: object) -> None:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    for marker in SECRET_MARKERS:
        test.assertNotIn(marker, text)


class UiGhaEnvironmentSyncTests(unittest.TestCase):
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
        write(
            self.root / ".change-harness" / "reviewer-plan.json",
            json.dumps(REVIEWER_PLAN, indent=2, sort_keys=True) + "\n",
        )
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "gha-sync@example.test")
        git(self.root, "config", "user.name", "GHA Sync Test")
        git(self.root, "remote", "add", "origin", "https://github.com/acme/demo.git")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "environment sync fixture")
        git(self.root, "branch", "-m", "main")
        self.store = MemorySecretStore()
        self.store.store(
            ADJUDICATOR_KEY_REF, LEGACY_MARKERS["CHANGE_HARNESS_APP_PRIVATE_KEY"]
        )
        self.store.store(
            MERGER_KEY_REF, LEGACY_MARKERS["CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY"]
        )
        for name in ADMISSION_SIGNING_SECRET_NAMES:
            self.store.store(
                DEFAULT_SIGNING_SECRET_REFERENCES[name], LEGACY_MARKERS[name]
            )
        self.state_dir = base / "identity-state"
        self.workspace_path = base / "workspace.json"
        self.transport = FakeGhaEnvironmentTransport()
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
        self.credentials_path = (
            f"/api/v1/repos/{self.repo_id}/actions/provider-credentials"
        )

    def _stop(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=3)

    def request(
        self,
        path: str,
        *,
        method: str = "GET",
        body: dict | None = None,
    ) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Authorization": f"Bearer {TOKEN}"}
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

    def preview(self) -> tuple[int, dict]:
        return self.json_request(
            self.sync_path, method="POST", body={"preview": True}
        )

    def confirm(self, token: object) -> tuple[int, dict]:
        return self.json_request(
            self.sync_path,
            method="POST",
            body={"preview": False, "preview_token": token},
        )

    def seed_reviewer_keys(self) -> None:
        self.store.store(
            SecretReference(
                "local", f"reviewer/{self.repo_id}/primary_reviewer/private-key"
            ),
            f"-----BEGIN PRIVATE KEY-----\n{PRIMARY_KEY_MARKER}\n-----END PRIVATE KEY-----",
        )
        self.store.store(
            SecretReference(
                "local",
                f"reviewer/{self.repo_id}/adversarial_reviewer/private-key",
            ),
            f"-----BEGIN PRIVATE KEY-----\n{ADVERSARIAL_KEY_MARKER}\n-----END PRIVATE KEY-----",
        )

    def seed_provider_keys(self) -> None:
        self.store.store(
            DEFAULT_PROVIDER_SECRET_REFERENCES[KILO_SECRET], KILO_MARKER
        )
        self.store.store(
            DEFAULT_PROVIDER_SECRET_REFERENCES[WORKBUDDY_SECRET], WORKBUDDY_MARKER
        )

    def test_ready_minimal_setup_previews_confirms_and_is_idempotent(self) -> None:
        self.seed_provider_keys()
        self.seed_reviewer_keys()
        status_code, status_document = self.json_request(self.status_path)
        self.assertEqual(status_code, 200)
        self.assertEqual(status_document["state"], "ready")
        self.assertTrue(status_document["can_confirm"])
        expected_names = list(ADMISSION_SECRET_NAMES) + [
            KILO_SECRET,
            WORKBUDDY_SECRET,
            PRIMARY_REVIEWER_SECRET,
            ADVERSARIAL_REVIEWER_SECRET,
        ]
        self.assertEqual(status_document["secret_names"], expected_names)
        self.assertEqual(
            status_document["variable_names"], ["CODEBUDDY_INTERNET_ENVIRONMENT"]
        )
        assert_no_markers(self, status_document)

        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            preview_code, preview = self.preview()
        self.assertEqual(preview_code, 200)
        self.assertTrue(preview["can_confirm"])
        self.assertEqual(preview["missing_secrets"], [])
        self.assertEqual(preview["available_secrets"], expected_names)
        self.assertEqual(
            preview["variables"],
            [
                {
                    "name": "CODEBUDDY_INTERNET_ENVIRONMENT",
                    "value": "internal",
                    "source": "workbuddy-code-cli",
                    "action": "set",
                }
            ],
        )
        self.assertEqual(self.transport.write_calls, [])
        self.assertEqual(self.transport.stored_secrets, {})
        assert_no_markers(self, preview)
        assert_no_markers(self, buffer.getvalue())

        confirm_code, document = self.confirm(preview["preview_token"])
        self.assertEqual(confirm_code, 200)
        self.assertEqual(document["status"], "synced")
        self.assertTrue(document["complete"])
        self.assertEqual(document["written_secret_names"], expected_names)
        self.assertEqual(
            document["written_variable_names"],
            ["CODEBUDDY_INTERNET_ENVIRONMENT"],
        )
        self.assertEqual(self.transport.stored_secrets[KILO_SECRET], KILO_MARKER)
        self.assertEqual(
            self.transport.stored_secrets[WORKBUDDY_SECRET], WORKBUDDY_MARKER
        )
        self.assertIn(PRIMARY_KEY_MARKER, self.transport.stored_secrets[PRIMARY_REVIEWER_SECRET])
        self.assertIn(
            ADVERSARIAL_KEY_MARKER,
            self.transport.stored_secrets[ADVERSARIAL_REVIEWER_SECRET],
        )
        self.assertEqual(
            self.transport.stored_variables,
            {"CODEBUDDY_INTERNET_ENVIRONMENT": "internal"},
        )
        assert_no_markers(self, document)
        audit_files = sorted(self.state_dir.glob("environment-sync-*.json"))
        self.assertEqual(len(audit_files), 1)
        audit_text = audit_files[0].read_text(encoding="utf-8")
        assert_no_markers(self, audit_text)
        audit = json.loads(audit_text)
        self.assertEqual(audit["written_secret_names"], expected_names)
        self.assertEqual(
            audit["written_variable_names"], ["CODEBUDDY_INTERNET_ENVIRONMENT"]
        )
        self.assertEqual(stat.S_IMODE(os.stat(audit_files[0]).st_mode), 0o600)

        status_code, setup = self.json_request(f"/api/v1/repos/{self.repo_id}/setup")
        self.assertEqual(status_code, 200)
        self.assertIn(
            "CODEBUDDY_INTERNET_ENVIRONMENT",
            setup["identity"]["environment"]["variable_names"],
        )
        self.assertIn(
            KILO_SECRET, setup["identity"]["environment"]["secret_names"]
        )
        self.assertIn(
            WORKBUDDY_SECRET, setup["identity"]["environment"]["secret_names"]
        )
        self.assertTrue(setup["plan_defaults"]["reviewer_providers"])
        assert_no_markers(self, setup)

        self.transport.write_calls.clear()
        preview_code, second_preview = self.preview()
        self.assertEqual(preview_code, 200)
        self.assertEqual(second_preview["environment_action"], "unchanged")
        self.assertEqual(second_preview["branch_policies"]["action"], "unchanged")
        confirm_code, second = self.confirm(second_preview["preview_token"])
        self.assertEqual(confirm_code, 200)
        self.assertEqual(second["status"], "synced")
        self.assertFalse(second["environment_written"])
        self.assertFalse(second["branch_policies_changed"])
        self.assertEqual(second["written_secret_names"], expected_names)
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

    def test_missing_provider_credentials_and_reviewer_keys_block_confirm(self) -> None:
        status_code, preview = self.preview()
        self.assertEqual(status_code, 200)
        self.assertFalse(preview["can_confirm"])
        self.assertEqual(
            preview["missing_secrets"],
            [
                KILO_SECRET,
                WORKBUDDY_SECRET,
                PRIMARY_REVIEWER_SECRET,
                ADVERSARIAL_REVIEWER_SECRET,
            ],
        )
        blockers = "\n".join(preview["blockers"])
        self.assertIn("provider API credentials", blockers)
        self.assertIn(KILO_SECRET, blockers)
        self.assertIn(WORKBUDDY_SECRET, blockers)
        self.assertIn("GitHub Actions reviewer private keys", blockers)
        self.assertIn(PRIMARY_REVIEWER_SECRET, blockers)
        self.assertIn(ADVERSARIAL_REVIEWER_SECRET, blockers)
        self.assertEqual(preview["variables"][0]["value"], "internal")
        assert_no_markers(self, preview)

        status_code, document = self.confirm(preview["preview_token"])
        self.assertEqual(status_code, 400)
        self.assertEqual(document["error"]["code"], "ui.environment.missing_secret")
        self.assertEqual(self.transport.write_calls, [])
        assert_no_markers(self, document)

    def test_provider_credential_endpoint_stores_without_returning_or_logging(self) -> None:
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            status_code, document = self.json_request(
                self.credentials_path,
                method="POST",
                body={
                    "provider": "workbuddy-code-cli",
                    "api_key": WORKBUDDY_MARKER,
                },
            )
        self.assertEqual(status_code, 200)
        self.assertTrue(document["stored"])
        self.assertEqual(document["secret_name"], WORKBUDDY_SECRET)
        self.assertEqual(document["runtime_env"], "CODEBUDDY_API_KEY")
        assert_no_markers(self, document)
        self.assertNotIn(WORKBUDDY_MARKER, buffer.getvalue())
        self.assertEqual(
            self.store.read(DEFAULT_PROVIDER_SECRET_REFERENCES[WORKBUDDY_SECRET]),
            WORKBUDDY_MARKER,
        )

        status_code, document = self.json_request(
            self.credentials_path,
            method="POST",
            body={"provider": "kilo-cloud", "api_key": KILO_MARKER},
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(document["secret_name"], KILO_SECRET)
        self.assertEqual(document["runtime_env"], "KILO_API_KEY")
        assert_no_markers(self, document)

        status_code, document = self.json_request(
            self.credentials_path,
            method="POST",
            body={"provider": "local-agent", "api_key": "not-a-secret"},
        )
        self.assertEqual(status_code, 400)
        self.assertEqual(
            document["error"]["code"], "ui.provider_credentials.unsupported"
        )
        status_code, document = self.json_request(
            self.credentials_path,
            method="POST",
            body={
                "provider": "workbuddy-code-cli",
                "api_key": WORKBUDDY_MARKER,
                "extra": "nope",
            },
        )
        self.assertEqual(status_code, 400)
        self.assertNotIn(WORKBUDDY_MARKER, json.dumps(document))

        self.seed_reviewer_keys()
        _, preview = self.preview()
        self.assertTrue(preview["can_confirm"])
        self.assertIn(KILO_SECRET, preview["available_secrets"])
        self.assertIn(WORKBUDDY_SECRET, preview["available_secrets"])
        assert_no_markers(self, preview)

    def test_reviewer_action_plan_accepts_minimal_provider_fields(self) -> None:
        path = f"/api/v1/repos/{self.repo_id}/actions/reviewers"
        plan = {
            "schema": "change-harness/reviewer-plan/v0.1",
            "assurance": "dual",
            "target_risk": "R2",
            "seats": [
                {"seat": "primary_reviewer", "provider": "workbuddy-code-cli"},
                {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
            ],
        }
        status_code, document = self.json_request(
            path,
            method="POST",
            body={"preview": True, "plan": plan, "force": True},
        )
        self.assertEqual(status_code, 200)
        seats = {item["seat"]: item for item in document["seats"]}
        self.assertEqual(seats["primary_reviewer"]["provider"], "workbuddy-code-cli")
        self.assertEqual(
            seats["primary_reviewer"]["runner_location"], "github-actions"
        )
        self.assertEqual(seats["adversarial_reviewer"]["provider"], "kilo-cloud")
        self.assertEqual(
            seats["adversarial_reviewer"]["runner_location"], "github-actions"
        )
        for forbidden in ("enterprise_id", "agent_id", "session_id"):
            self.assertNotIn(forbidden, seats["primary_reviewer"])

        bad_plan = {
            **plan,
            "seats": [
                {
                    "seat": "primary_reviewer",
                    "provider": "workbuddy-code-cli",
                    "api_key": WORKBUDDY_MARKER,
                },
                {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
            ],
        }
        status_code, document = self.json_request(
            path,
            method="POST",
            body={"preview": True, "plan": bad_plan, "force": True},
        )
        self.assertEqual(status_code, 400)
        self.assertEqual(document["error"]["code"], "ui.reviewer.secret_material")
        self.assertNotIn(WORKBUDDY_MARKER, json.dumps(document))

        managed_plan = {
            **plan,
            "seats": [
                {
                    "seat": "primary_reviewer",
                    "provider": "workbuddy-managed-agent",
                    "enterprise_id": "ent-1",
                    "agent_id": "agent-1",
                    "session_id": "session-1",
                },
                {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
            ],
        }
        status_code, document = self.json_request(
            path,
            method="POST",
            body={"preview": True, "plan": managed_plan, "force": True},
        )
        self.assertEqual(status_code, 200)
        managed_seat = document["seats"][0]
        self.assertEqual(managed_seat["enterprise_id"], "ent-1")
        self.assertEqual(managed_seat["agent_id"], "agent-1")
        self.assertEqual(managed_seat["session_id"], "session-1")

        missing_managed = {
            **plan,
            "seats": [
                {
                    "seat": "primary_reviewer",
                    "provider": "workbuddy-managed-agent",
                    "enterprise_id": "ent-1",
                },
                {"seat": "adversarial_reviewer", "provider": "kilo-cloud"},
            ],
        }
        status_code, document = self.json_request(
            path,
            method="POST",
            body={"preview": True, "plan": missing_managed, "force": True},
        )
        self.assertEqual(status_code, 400)
        self.assertEqual(document["error"]["code"], "ui.reviewer.invalid")


if __name__ == "__main__":
    unittest.main()
