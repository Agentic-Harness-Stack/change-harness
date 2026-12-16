from __future__ import annotations

import json
import unittest

from change_harness.hosts.environment_sync import (
    ADMISSION_SECRET_NAMES,
    ADMISSION_SIGNING_SECRET_NAMES,
    AdminAuthStatus,
    AdmissionAppIdentity,
    DEFAULT_SIGNING_SECRET_REFERENCES,
    DeploymentBranchPolicy,
    EnvironmentAdminTransport,
    EnvironmentState,
    EnvironmentSyncError,
    SecretMappingEntry,
    build_admission_secret_mapping,
    confirm_environment_sync,
    preview_environment_sync,
    resolve_environment_sync_plan,
)
from change_harness.hosts.identity import MemorySecretStore, SecretReference

REPOSITORY = "acme/demo"
BRANCH = "main"
ADJUDICATOR_KEY = "-----BEGIN RSA PRIVATE KEY-----\nADJ-MARKER\n-----END RSA PRIVATE KEY-----"
MERGER_KEY = "-----BEGIN RSA PRIVATE KEY-----\nMERGER-MARKER\n-----END RSA PRIVATE KEY-----"
EVIDENCE_KEY = "EVIDENCE-SIGNING-MARKER"
EVIDENCE_PASSWORD = "EVIDENCE-PASSWORD-MARKER"
PERMIT_KEY = "PERMIT-SIGNING-MARKER"
PERMIT_PASSWORD = "PERMIT-PASSWORD-MARKER"
SECRET_MARKERS = (
    "ADJ-MARKER",
    "MERGER-MARKER",
    "EVIDENCE-SIGNING-MARKER",
    "EVIDENCE-PASSWORD-MARKER",
    "PERMIT-SIGNING-MARKER",
    "PERMIT-PASSWORD-MARKER",
)
APP_SECRETS = (
    "CHANGE_HARNESS_APP_ID",
    "CHANGE_HARNESS_INSTALLATION_ID",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_MERGER_APP_ID",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
)

ADJUDICATOR_KEY_REF = SecretReference(
    "local", "github/adjudicator/11111/private-key"
)
MERGER_KEY_REF = SecretReference("local", "github/merger/22222/private-key")


class FakeAdminTransport:
    host = "github"

    def __init__(
        self,
        *,
        authenticated: bool = True,
        repository: str | None = REPOSITORY,
        environment: EnvironmentState | None = None,
        policies: tuple[DeploymentBranchPolicy, ...] = (),
        secret_names: frozenset[str] = frozenset(),
        fail_on: str | None = None,
        fail_marker: str = "",
    ) -> None:
        self.authenticated = authenticated
        self.repository = repository
        self.environment = environment
        self.policies = list(policies)
        self.secret_names = set(secret_names)
        self.fail_on = fail_on
        self.fail_marker = fail_marker
        self.write_calls: list[tuple[str, ...]] = []
        self.stored_secrets: dict[str, str] = {}
        self._next_id = max((item.id for item in policies), default=0) + 1

    def __repr__(self) -> str:
        return (
            f"FakeAdminTransport(repository={self.repository!r}, "
            f"environment={self.environment!r})"
        )

    def auth_status(self, repository: str) -> AdminAuthStatus:
        if self.fail_on == "auth_status":
            raise RuntimeError(f"auth failure {self.fail_marker}")
        if not self.authenticated:
            return AdminAuthStatus(authenticated=False, reason="not_authenticated")
        return AdminAuthStatus(authenticated=True, repository=self.repository)

    def get_environment(
        self, repository: str, environment: str
    ) -> EnvironmentState | None:
        if self.fail_on == "get_environment":
            raise RuntimeError(f"get environment failure {self.fail_marker}")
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
            raise RuntimeError(f"configure failure {self.fail_marker}")
        self.environment = EnvironmentState(
            name=environment,
            can_admins_bypass=can_admins_bypass,
            protected_branches=protected_branches,
            custom_branch_policies=custom_branch_policies,
        )

    def list_branch_policies(
        self, repository: str, environment: str
    ) -> tuple[DeploymentBranchPolicy, ...]:
        if self.fail_on == "list_branch_policies":
            raise RuntimeError(f"list policy failure {self.fail_marker}")
        return tuple(self.policies)

    def add_branch_policy(
        self, repository: str, environment: str, branch: str
    ) -> None:
        self.write_calls.append(("add_branch_policy", branch))
        if self.fail_on == "add_branch_policy":
            raise RuntimeError(f"add policy failure {self.fail_marker}")
        policy = DeploymentBranchPolicy(id=self._next_id, name=branch, type="branch")
        self._next_id += 1
        self.policies.append(policy)

    def delete_branch_policy(
        self, repository: str, environment: str, policy_id: int
    ) -> None:
        self.write_calls.append(("delete_branch_policy", str(policy_id)))
        if self.fail_on == "delete_branch_policy":
            raise RuntimeError(f"delete policy failure {self.fail_marker}")
        self.policies = [item for item in self.policies if item.id != policy_id]

    def list_secret_names(self, repository: str, environment: str) -> frozenset[str]:
        if self.fail_on == "list_secret_names":
            raise RuntimeError(f"list secret failure {self.fail_marker}")
        return frozenset(self.secret_names | set(self.stored_secrets))

    def set_environment_secret(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        self.write_calls.append(("set_environment_secret", name))
        if self.fail_on == "set_environment_secret":
            raise RuntimeError(f"set secret failure {value} {self.fail_marker}")
        self.stored_secrets[name] = value
        self.secret_names.add(name)


def app_identities() -> dict[str, AdmissionAppIdentity]:
    return {
        "adjudicator": AdmissionAppIdentity(
            role="adjudicator",
            slug="acme-change-harness-adjudicator",
            app_id="11111",
            installation_id="22222",
            private_key_reference=ADJUDICATOR_KEY_REF,
        ),
        "merger": AdmissionAppIdentity(
            role="merger",
            slug="acme-change-harness-merger",
            app_id="33333",
            installation_id="44444",
            private_key_reference=MERGER_KEY_REF,
        ),
    }


def secret_entries(
    *,
    signing: bool = True,
    adjudicator_key: bool = True,
    merger_key: bool = True,
    signing_overrides: dict[str, str] | None = None,
) -> tuple[SecretMappingEntry, ...]:
    store = MemorySecretStore()
    if adjudicator_key:
        store.store(ADJUDICATOR_KEY_REF, ADJUDICATOR_KEY)
    if merger_key:
        store.store(MERGER_KEY_REF, MERGER_KEY)
    if signing:
        values = {
            "CHANGE_HARNESS_EVIDENCE_KEY": EVIDENCE_KEY,
            "CHANGE_HARNESS_EVIDENCE_PASSWORD": EVIDENCE_PASSWORD,
            "CHANGE_HARNESS_PERMIT_KEY": PERMIT_KEY,
            "CHANGE_HARNESS_PERMIT_PASSWORD": PERMIT_PASSWORD,
        }
        if signing_overrides:
            values.update(signing_overrides)
        for name, value in values.items():
            store.store(DEFAULT_SIGNING_SECRET_REFERENCES[name], value)
    return build_admission_secret_mapping(
        app_identities(),
        secret_reader=store.read,
        signing_references=DEFAULT_SIGNING_SECRET_REFERENCES,
    )


def assert_no_markers(test: unittest.TestCase, value: object) -> None:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    for marker in SECRET_MARKERS:
        test.assertNotIn(marker, text)


class EnvironmentSyncPreviewTests(unittest.TestCase):
    def test_fake_transport_conforms_to_protocol(self) -> None:
        self.assertIsInstance(FakeAdminTransport(), EnvironmentAdminTransport)

    def test_preview_is_read_only_and_reports_missing_signing_secrets(self) -> None:
        fake = FakeAdminTransport()
        entries = secret_entries(signing=False)
        document = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
        )
        self.assertTrue(document["preview"])
        self.assertEqual(document["environment_action"], "create")
        self.assertEqual(document["branch_policies"]["add"], [BRANCH])
        self.assertEqual(document["available_secrets"], list(APP_SECRETS))
        self.assertEqual(
            document["missing_secrets"], list(ADMISSION_SIGNING_SECRET_NAMES)
        )
        self.assertFalse(document["environment_written"])
        self.assertFalse(document["complete"])
        self.assertFalse(document["protected"])
        self.assertFalse(document["verified"])
        self.assertFalse(document["protection_claimed"])
        self.assertEqual(fake.write_calls, [])
        self.assertEqual(fake.stored_secrets, {})
        assert_no_markers(self, document)

    def test_preview_maps_exactly_ten_secret_names_without_values(self) -> None:
        fake = FakeAdminTransport()
        document = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=secret_entries(),
        )
        names = [entry["name"] for entry in document["secret_mapping"]]
        self.assertEqual(names, list(ADMISSION_SECRET_NAMES))
        self.assertEqual(len(names), 10)
        self.assertTrue(all(entry["available"] for entry in document["secret_mapping"]))
        assert_no_markers(self, document)
        for entry in document["secret_mapping"]:
            self.assertNotIn("value", entry)
            self.assertEqual(entry["action"], "set")

    def test_plan_repr_redacts_secret_values(self) -> None:
        entries = secret_entries()
        plan = resolve_environment_sync_plan(
            FakeAdminTransport(),
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
        )
        representations = [repr(plan), repr(plan.materials[0]), repr(entries)]
        for text in representations:
            assert_no_markers(self, text)
        self.assertIn("value=<redacted>", repr(plan.materials[0]))

    def test_invalid_branch_and_environment_are_refused(self) -> None:
        fake = FakeAdminTransport()
        entries = secret_entries()
        with self.assertRaises(EnvironmentSyncError) as branch_error:
            preview_environment_sync(
                fake,
                repository=REPOSITORY,
                branch="../main",
                secret_entries=entries,
            )
        self.assertEqual(branch_error.exception.code, "environment.branch_mismatch")
        with self.assertRaises(EnvironmentSyncError) as env_error:
            preview_environment_sync(
                fake,
                repository=REPOSITORY,
                branch=BRANCH,
                environment="production",
                secret_entries=entries,
            )
        self.assertEqual(env_error.exception.code, "environment.name_mismatch")
        self.assertEqual(fake.write_calls, [])


class EnvironmentSyncConfirmTests(unittest.TestCase):
    def test_confirm_syncs_environment_policies_and_all_ten_secrets(self) -> None:
        fake = FakeAdminTransport()
        entries = secret_entries()
        preview = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
        )
        document = confirm_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
            expected_digest=preview["plan_digest"],
        )
        self.assertFalse(document["preview"])
        self.assertEqual(document["status"], "synced")
        self.assertTrue(document["complete"])
        self.assertTrue(document["environment_written"])
        self.assertTrue(document["branch_policies_changed"])
        self.assertEqual(document["written_secret_names"], list(ADMISSION_SECRET_NAMES))
        self.assertEqual(document["missing_secrets"], [])
        self.assertEqual(
            fake.environment,
            EnvironmentState(
                name="admission",
                can_admins_bypass=False,
                protected_branches=False,
                custom_branch_policies=True,
            ),
        )
        self.assertEqual(
            [(item.name, item.type) for item in fake.policies],
            [(BRANCH, "branch")],
        )
        self.assertEqual(fake.stored_secrets["CHANGE_HARNESS_APP_ID"], "11111")
        self.assertEqual(
            fake.stored_secrets["CHANGE_HARNESS_INSTALLATION_ID"], "22222"
        )
        self.assertEqual(
            fake.stored_secrets["CHANGE_HARNESS_APP_PRIVATE_KEY"],
            ADJUDICATOR_KEY,
        )
        self.assertEqual(fake.stored_secrets["CHANGE_HARNESS_MERGER_APP_ID"], "33333")
        self.assertEqual(
            fake.stored_secrets["CHANGE_HARNESS_MERGER_INSTALLATION_ID"], "44444"
        )
        self.assertEqual(
            fake.stored_secrets["CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY"],
            MERGER_KEY,
        )
        self.assertEqual(fake.stored_secrets["CHANGE_HARNESS_EVIDENCE_KEY"], EVIDENCE_KEY)
        self.assertEqual(
            fake.stored_secrets["CHANGE_HARNESS_EVIDENCE_PASSWORD"],
            EVIDENCE_PASSWORD,
        )
        self.assertEqual(fake.stored_secrets["CHANGE_HARNESS_PERMIT_KEY"], PERMIT_KEY)
        self.assertEqual(
            fake.stored_secrets["CHANGE_HARNESS_PERMIT_PASSWORD"],
            PERMIT_PASSWORD,
        )
        self.assertFalse(document["protected"])
        self.assertFalse(document["verified"])
        self.assertFalse(document["protection_claimed"])
        assert_no_markers(self, document)
        assert_no_markers(self, repr(fake))
        for call in fake.write_calls:
            assert_no_markers(self, list(call))

    def test_confirm_partial_reports_missing_signing_secrets_without_inventing(self) -> None:
        fake = FakeAdminTransport()
        entries = secret_entries(signing=False)
        document = confirm_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
        )
        self.assertEqual(document["status"], "partial")
        self.assertFalse(document["complete"])
        self.assertEqual(document["written_secret_names"], list(APP_SECRETS))
        self.assertEqual(
            document["missing_secrets"], list(ADMISSION_SIGNING_SECRET_NAMES)
        )
        self.assertEqual(set(fake.stored_secrets), set(APP_SECRETS))
        assert_no_markers(self, document)

    def test_confirm_refuses_missing_required_app_secret_before_any_write(self) -> None:
        fake = FakeAdminTransport()
        entries = secret_entries(adjudicator_key=False)
        preview = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
        )
        self.assertIn(
            "CHANGE_HARNESS_APP_PRIVATE_KEY", preview["missing_secrets"]
        )
        self.assertFalse(preview["can_confirm"])
        self.assertTrue(preview["blockers"])
        assert_no_markers(self, preview)
        with self.assertRaises(EnvironmentSyncError) as ctx:
            confirm_environment_sync(
                fake,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries,
            )
        self.assertEqual(ctx.exception.code, "environment.missing_secret")
        self.assertIn("CHANGE_HARNESS_APP_PRIVATE_KEY", str(ctx.exception))
        self.assertEqual(fake.write_calls, [])

    def test_confirm_rejects_stale_preview_digest(self) -> None:
        fake = FakeAdminTransport()
        entries = secret_entries()
        with self.assertRaises(EnvironmentSyncError) as ctx:
            confirm_environment_sync(
                fake,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries,
                expected_digest="sha256:" + "0" * 64,
            )
        self.assertEqual(ctx.exception.code, "environment.preview_stale")
        self.assertEqual(fake.write_calls, [])

    def test_existing_environment_with_bypass_and_wrong_branch_is_updated(self) -> None:
        fake = FakeAdminTransport(
            environment=EnvironmentState(
                name="admission",
                can_admins_bypass=True,
                protected_branches=True,
                custom_branch_policies=False,
            ),
            policies=(
                DeploymentBranchPolicy(id=7, name="develop", type="branch"),
                DeploymentBranchPolicy(id=8, name="main", type="tag"),
            ),
        )
        entries = secret_entries()
        preview = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
        )
        self.assertEqual(preview["environment_action"], "update")
        self.assertEqual(preview["branch_policies"]["add"], [BRANCH])
        self.assertEqual(preview["branch_policies"]["remove"], [7, 8])
        self.assertEqual(fake.write_calls, [])
        document = confirm_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
        )
        self.assertEqual(document["environment_action"], "update")
        self.assertTrue(document["branch_policies_changed"])
        configure_calls = [
            call for call in fake.write_calls if call[0] == "configure_environment"
        ]
        self.assertEqual(
            configure_calls,
            [("configure_environment", "False", "False", "True")],
        )
        self.assertIn(("delete_branch_policy", "7"), fake.write_calls)
        self.assertIn(("delete_branch_policy", "8"), fake.write_calls)
        self.assertIn(("add_branch_policy", BRANCH), fake.write_calls)
        self.assertEqual(
            [(item.name, item.type) for item in fake.policies],
            [(BRANCH, "branch")],
        )
        assert_no_markers(self, document)

    def test_idempotent_rerun_avoids_environment_and_branch_policy_writes(self) -> None:
        fake = FakeAdminTransport()
        entries = secret_entries()
        first = confirm_environment_sync(
            fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
        )
        self.assertEqual(first["status"], "synced")
        self.assertTrue(first["environment_written"])
        self.assertTrue(first["branch_policies_changed"])
        fake.write_calls.clear()
        preview = preview_environment_sync(
            fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
        )
        self.assertEqual(preview["environment_action"], "unchanged")
        self.assertEqual(preview["branch_policies"]["action"], "unchanged")
        self.assertEqual(preview["branch_policies"]["add"], [])
        self.assertEqual(preview["branch_policies"]["remove"], [])
        second = confirm_environment_sync(
            fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
        )
        self.assertFalse(second["environment_written"])
        self.assertFalse(second["branch_policies_changed"])
        self.assertEqual(second["status"], "synced")
        self.assertEqual(second["written_secret_names"], list(ADMISSION_SECRET_NAMES))
        self.assertFalse(
            any(
                call[0]
                in {
                    "configure_environment",
                    "add_branch_policy",
                    "delete_branch_policy",
                }
                for call in fake.write_calls
            )
        )
        self.assertEqual(
            [call for call in fake.write_calls if call[0] == "set_environment_secret"],
            [("set_environment_secret", name) for name in ADMISSION_SECRET_NAMES],
        )

    def test_missing_authentication_refuses_preview_and_confirm(self) -> None:
        fake = FakeAdminTransport(authenticated=False, repository=None)
        entries = secret_entries()
        for operation in (
            lambda: preview_environment_sync(
                fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
            ),
            lambda: confirm_environment_sync(
                fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
            ),
        ):
            with self.assertRaises(EnvironmentSyncError) as ctx:
                operation()
            self.assertEqual(ctx.exception.code, "environment.not_authenticated")
            self.assertEqual(fake.write_calls, [])

    def test_wrong_repository_and_missing_repository_are_refused(self) -> None:
        entries = secret_entries()
        wrong = FakeAdminTransport(repository="other/repo")
        with self.assertRaises(EnvironmentSyncError) as ctx:
            preview_environment_sync(
                wrong, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
            )
        self.assertEqual(ctx.exception.code, "environment.repository_mismatch")
        self.assertEqual(wrong.write_calls, [])
        missing = FakeAdminTransport(repository=None)
        with self.assertRaises(EnvironmentSyncError) as missing_ctx:
            preview_environment_sync(
                missing, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
            )
        self.assertEqual(
            missing_ctx.exception.code, "environment.repository_not_found"
        )
        self.assertEqual(missing.write_calls, [])

    def test_command_failure_is_redacted(self) -> None:
        entries = secret_entries()
        fake = FakeAdminTransport(
            fail_on="configure_environment", fail_marker="EXTRA-ERROR-MARKER"
        )
        with self.assertRaises(EnvironmentSyncError) as ctx:
            confirm_environment_sync(
                fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
            )
        self.assertEqual(ctx.exception.code, "environment.transport_failed")
        self.assertNotIn("EXTRA-ERROR-MARKER", str(ctx.exception))
        self.assertNotIn("EXTRA-ERROR-MARKER", repr(ctx.exception))
        assert_no_markers(self, str(ctx.exception))
        assert_no_markers(self, repr(ctx.exception))

        secret_failure = FakeAdminTransport(
            fail_on="set_environment_secret", fail_marker="STDERR-MARKER"
        )
        with self.assertRaises(EnvironmentSyncError) as secret_ctx:
            confirm_environment_sync(
                secret_failure,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries,
            )
        for marker in (*SECRET_MARKERS, "STDERR-MARKER"):
            self.assertNotIn(marker, str(secret_ctx.exception))
            self.assertNotIn(marker, repr(secret_ctx.exception))

    def test_placeholder_secret_value_is_not_available_or_written(self) -> None:
        entries = secret_entries(
            signing_overrides={"CHANGE_HARNESS_PERMIT_KEY": "REPLACE_WITH_PERMIT_KEY"}
        )
        fake = FakeAdminTransport()
        preview = preview_environment_sync(
            fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
        )
        mapping = {
            item["name"]: item for item in preview["secret_mapping"]
        }
        self.assertFalse(mapping["CHANGE_HARNESS_PERMIT_KEY"]["available"])
        self.assertEqual(
            mapping["CHANGE_HARNESS_PERMIT_KEY"]["reason"],
            "placeholder secret value",
        )
        self.assertNotIn("REPLACE_WITH_PERMIT_KEY", json.dumps(preview))
        document = confirm_environment_sync(
            fake, repository=REPOSITORY, branch=BRANCH, secret_entries=entries
        )
        self.assertEqual(document["status"], "partial")
        self.assertNotIn("CHANGE_HARNESS_PERMIT_KEY", fake.stored_secrets)


if __name__ == "__main__":
    unittest.main()
