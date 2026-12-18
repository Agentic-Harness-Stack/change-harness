from __future__ import annotations

import json
import unittest

from change_harness.hosts.environment_sync import (
    ADMISSION_SECRET_NAMES,
    ADMISSION_SIGNING_SECRET_NAMES,
    DEFAULT_PROVIDER_SECRET_REFERENCES,
    DEFAULT_SIGNING_SECRET_REFERENCES,
    AdminAuthStatus,
    AdmissionAppIdentity,
    DeploymentBranchPolicy,
    EnvironmentState,
    EnvironmentSyncError,
    EnvironmentVariableSetting,
    SecretMappingEntry,
    build_admission_secret_mapping,
    confirm_environment_sync,
    preview_environment_sync,
)
from change_harness.hosts.github_admin import (
    GhCliGitHubAdminTransport,
    GhCommandResult,
    GitHubAdminError,
)
from change_harness.hosts.identity import MemorySecretStore, SecretReference

REPOSITORY = "acme/demo"
BRANCH = "main"
KILO_MARKER = "KILO-API-KEY-MARKER"
WORKBUDDY_MARKER = "WORKBUDDY-API-KEY-MARKER"
REVIEWER_MARKER = "REVIEWER-PRIVATE-KEY-MARKER"
SIGNING_MARKER = "SIGNING-MARKER"
SECRET_MARKERS = (
    KILO_MARKER,
    WORKBUDDY_MARKER,
    REVIEWER_MARKER,
    SIGNING_MARKER,
)
KILO_SECRET = "CHANGE_HARNESS_KILO_API_KEY"
WORKBUDDY_SECRET = "CHANGE_HARNESS_WORKBUDDY_API_KEY"
REVIEWER_SECRET = "CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY"
VARIABLE = EnvironmentVariableSetting(
    name="CODEBUDDY_INTERNET_ENVIRONMENT",
    value="internal",
    source="workbuddy-code-cli",
)
ADJUDICATOR_KEY_REF = SecretReference("local", "github/adjudicator/1/private-key")
MERGER_KEY_REF = SecretReference("local", "github/merger/2/private-key")
REVIEWER_KEY_REF = SecretReference(
    "local", "reviewer/r-1/primary_reviewer/private-key"
)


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


class FakeVariableTransport:
    host = "github"

    def __init__(self) -> None:
        self.authenticated = True
        self.repository = REPOSITORY
        self.environment_line: EnvironmentState | None = None
        self.policies: list[DeploymentBranchPolicy] = []
        self.secret_names: set[str] = set()
        self.stored_secrets: dict[str, str] = {}
        self.variable_names: set[str] = set()
        self.stored_variables: dict[str, str] = {}
        self.write_calls: list[tuple[str, ...]] = []
        self.fail_on: str | None = None
        self.fail_marker = ""
        self._next_policy_id = 1

    def auth_status(self, repository: str) -> AdminAuthStatus:
        if not self.authenticated:
            return AdminAuthStatus(authenticated=False, reason="not_authenticated")
        return AdminAuthStatus(authenticated=True, repository=self.repository)

    def get_environment(
        self, repository: str, environment: str
    ) -> EnvironmentState | None:
        return self.environment_line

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
        self.environment_line = EnvironmentState(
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
        self.policies.append(
            DeploymentBranchPolicy(
                id=self._next_policy_id, name=branch, type="branch"
            )
        )
        self._next_policy_id += 1

    def delete_branch_policy(
        self, repository: str, environment: str, policy_id: int
    ) -> None:
        self.write_calls.append(("delete_branch_policy", str(policy_id)))
        self.policies = [item for item in self.policies if item.id != policy_id]

    def list_secret_names(self, repository: str, environment: str) -> frozenset[str]:
        if self.fail_on == "list_secret_names":
            raise RuntimeError(f"list failure {self.fail_marker}")
        return frozenset(self.secret_names | set(self.stored_secrets))

    def set_environment_secret(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        self.write_calls.append(("set_environment_secret", name))
        if self.fail_on == "set_environment_secret":
            raise RuntimeError(f"set failure {value} {self.fail_marker}")
        self.stored_secrets[name] = value
        self.secret_names.add(name)

    def list_variable_names(
        self, repository: str, environment: str
    ) -> frozenset[str]:
        if self.fail_on == "list_variable_names":
            raise RuntimeError(f"variable list failure {self.fail_marker}")
        return frozenset(self.variable_names | set(self.stored_variables))

    def set_environment_variable(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        self.write_calls.append(("set_environment_variable", name))
        if self.fail_on == "set_environment_variable":
            raise RuntimeError(f"variable failure {value} {self.fail_marker}")
        self.stored_variables[name] = value
        self.variable_names.add(name)


def build_entries(
    *,
    provider_keys: bool = True,
    reviewer_key: bool = True,
    signing_key: bool = False,
) -> tuple[SecretMappingEntry, ...]:
    store = MemorySecretStore()
    store.store(ADJUDICATOR_KEY_REF, "APP-KEY-MARKER")
    store.store(MERGER_KEY_REF, "MERGER-KEY-MARKER")
    if provider_keys:
        store.store(DEFAULT_PROVIDER_SECRET_REFERENCES[KILO_SECRET], KILO_MARKER)
        store.store(
            DEFAULT_PROVIDER_SECRET_REFERENCES[WORKBUDDY_SECRET], WORKBUDDY_MARKER
        )
    if reviewer_key:
        store.store(REVIEWER_KEY_REF, f"-----BEGIN PRIVATE KEY-----\n{REVIEWER_MARKER}\n-----END PRIVATE KEY-----")
    signing_refs = DEFAULT_SIGNING_SECRET_REFERENCES
    if signing_key:
        for reference in signing_refs.values():
            store.store(reference, SIGNING_MARKER)
    return build_admission_secret_mapping(
        app_identities(),
        secret_reader=store.read,
        signing_references=signing_refs,
        provider_references={
            KILO_SECRET: DEFAULT_PROVIDER_SECRET_REFERENCES[KILO_SECRET],
            WORKBUDDY_SECRET: DEFAULT_PROVIDER_SECRET_REFERENCES[WORKBUDDY_SECRET],
        },
        reviewer_references={
            "primary_reviewer": REVIEWER_KEY_REF,
        },
    )


def assert_no_markers(test: unittest.TestCase, value: object) -> None:
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
    for marker in SECRET_MARKERS:
        test.assertNotIn(marker, text)


class ExtendedSecretMappingTests(unittest.TestCase):
    def test_mapping_adds_documented_provider_and_reviewer_secret_names(self) -> None:
        entries = build_entries()
        self.assertEqual(
            tuple(entry.name for entry in entries),
            tuple(ADMISSION_SECRET_NAMES)
            + (KILO_SECRET, WORKBUDDY_SECRET, REVIEWER_SECRET),
        )
        by_name = {entry.name: entry for entry in entries}
        self.assertTrue(by_name[KILO_SECRET].available)
        self.assertTrue(by_name[WORKBUDDY_SECRET].available)
        self.assertTrue(by_name[REVIEWER_SECRET].available)
        assert_no_markers(self, [entry.public_dict() for entry in entries])
        self.assertNotIn(KILO_MARKER, repr(entries))
        self.assertNotIn(WORKBUDDY_MARKER, repr(entries))

    def test_mapping_rejects_duplicate_reviewer_secret_names_and_unknown_provider(self) -> None:
        store = MemorySecretStore()
        with self.assertRaises(EnvironmentSyncError) as duplicate:
            build_admission_secret_mapping(
                app_identities(),
                secret_reader=store.read,
                reviewer_references={
                    "primary_reviewer": REVIEWER_KEY_REF,
                    "primary-reviewer": REVIEWER_KEY_REF,
                },
            )
        self.assertEqual(
            duplicate.exception.code, "environment.secret_mapping_invalid"
        )
        with self.assertRaises(EnvironmentSyncError) as unknown:
            build_admission_secret_mapping(
                app_identities(),
                secret_reader=store.read,
                provider_references={"CHANGE_HARNESS_OTHER_KEY": None},
            )
        self.assertEqual(unknown.exception.code, "environment.config_invalid")


class ExtendedSyncPreviewTests(unittest.TestCase):
    def test_legacy_ten_secret_mapping_is_unchanged(self) -> None:
        store = MemorySecretStore()
        store.store(ADJUDICATOR_KEY_REF, "a")
        store.store(MERGER_KEY_REF, "b")
        entries = build_admission_secret_mapping(
            app_identities(),
            secret_reader=store.read,
            signing_references=DEFAULT_SIGNING_SECRET_REFERENCES,
        )
        self.assertEqual(
            tuple(entry.name for entry in entries), ADMISSION_SECRET_NAMES
        )

    def test_missing_provider_credentials_and_reviewer_key_block_confirm(self) -> None:
        fake = FakeVariableTransport()
        entries = build_entries(provider_keys=False, reviewer_key=False)
        preview = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
            variables=(VARIABLE,),
        )
        self.assertFalse(preview["can_confirm"])
        self.assertIn(KILO_SECRET, preview["missing_secrets"])
        self.assertIn(WORKBUDDY_SECRET, preview["missing_secrets"])
        self.assertIn(REVIEWER_SECRET, preview["missing_secrets"])
        blockers = "\n".join(preview["blockers"])
        self.assertIn("provider API credentials", blockers)
        self.assertIn(KILO_SECRET, blockers)
        self.assertIn(WORKBUDDY_SECRET, blockers)
        self.assertIn("GitHub Actions reviewer private keys", blockers)
        self.assertIn(REVIEWER_SECRET, blockers)
        self.assertEqual(preview["variables"], [VARIABLE.public_dict()])
        self.assertEqual(
            preview["variable_names"], ["CODEBUDDY_INTERNET_ENVIRONMENT"]
        )
        self.assertIn(
            "set environment variable CODEBUDDY_INTERNET_ENVIRONMENT=internal",
            preview["environment_actions"],
        )
        self.assertEqual(fake.write_calls, [])
        assert_no_markers(self, preview)

        with self.assertRaises(EnvironmentSyncError) as ctx:
            confirm_environment_sync(
                fake,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries,
                variables=(VARIABLE,),
            )
        self.assertEqual(ctx.exception.code, "environment.missing_secret")
        self.assertIn(KILO_SECRET, str(ctx.exception))
        self.assertIn("CHANGE_HARNESS_REVIEWER_PRIMARY_REVIEWER_PRIVATE_KEY", str(ctx.exception))
        assert_no_markers(self, str(ctx.exception))
        assert_no_markers(self, repr(ctx.exception))
        self.assertEqual(fake.write_calls, [])

    def test_confirm_writes_extended_secrets_variables_and_is_idempotent(self) -> None:
        fake = FakeVariableTransport()
        entries = build_entries(signing_key=False)
        preview = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
            variables=(VARIABLE,),
        )
        self.assertTrue(preview["can_confirm"])
        self.assertEqual(preview["missing_secrets"], list(ADMISSION_SIGNING_SECRET_NAMES))
        document = confirm_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
            variables=(VARIABLE,),
            expected_digest=preview["plan_digest"],
        )
        self.assertEqual(document["status"], "partial")
        self.assertFalse(document["complete"])
        self.assertEqual(
            document["written_secret_names"][-3:],
            [KILO_SECRET, WORKBUDDY_SECRET, REVIEWER_SECRET],
        )
        self.assertEqual(
            document["written_variable_names"],
            ["CODEBUDDY_INTERNET_ENVIRONMENT"],
        )
        self.assertEqual(fake.stored_variables, {"CODEBUDDY_INTERNET_ENVIRONMENT": "internal"})
        self.assertEqual(fake.stored_secrets[KILO_SECRET], KILO_MARKER)
        self.assertEqual(fake.stored_secrets[WORKBUDDY_SECRET], WORKBUDDY_MARKER)
        self.assertIn("PRIVATE KEY", fake.stored_secrets[REVIEWER_SECRET])
        self.assertIn(("set_environment_variable", "CODEBUDDY_INTERNET_ENVIRONMENT"), fake.write_calls)
        assert_no_markers(self, document)
        assert_no_markers(self, preview)

        fake.write_calls.clear()
        second_preview = preview_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
            variables=(VARIABLE,),
        )
        self.assertEqual(second_preview["environment_action"], "unchanged")
        self.assertEqual(second_preview["branch_policies"]["action"], "unchanged")
        second = confirm_environment_sync(
            fake,
            repository=REPOSITORY,
            branch=BRANCH,
            secret_entries=entries,
            variables=(VARIABLE,),
        )
        self.assertEqual(second["status"], "partial")
        self.assertFalse(second["environment_written"])
        self.assertFalse(second["branch_policies_changed"])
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
        assert_no_markers(self, second)

    def test_missing_variable_transport_write_fails_safely(self) -> None:
        fake = FakeVariableTransport()
        entries = build_entries()

        class NoVariableTransport:
            pass

        no_vars = NoVariableTransport()
        for attr in (
            "auth_status",
            "get_environment",
            "configure_environment",
            "list_branch_policies",
            "add_branch_policy",
            "delete_branch_policy",
            "list_secret_names",
            "set_environment_secret",
        ):
            setattr(no_vars, attr, getattr(fake, attr))
        with self.assertRaises(EnvironmentSyncError) as ctx:
            confirm_environment_sync(
                no_vars,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries,
                variables=(VARIABLE,),
            )
        self.assertEqual(ctx.exception.code, "environment.transport_failed")
        assert_no_markers(self, str(ctx.exception))

    def test_duplicate_entries_and_variables_are_rejected(self) -> None:
        fake = FakeVariableTransport()
        entries = list(build_entries())
        with self.assertRaises(EnvironmentSyncError) as duplicate_secret:
            preview_environment_sync(
                fake,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries + [entries[-1]],
            )
        self.assertEqual(
            duplicate_secret.exception.code, "environment.secret_mapping_invalid"
        )
        with self.assertRaises(EnvironmentSyncError) as duplicate_variable:
            preview_environment_sync(
                fake,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries,
                variables=(VARIABLE, VARIABLE),
            )
        self.assertEqual(
            duplicate_variable.exception.code,
            "environment.variable_mapping_invalid",
        )
        self.assertEqual(fake.write_calls, [])

    def test_provider_credential_failure_is_redacted(self) -> None:
        fake = FakeVariableTransport()
        fake.fail_on = "set_environment_secret"
        fake.fail_marker = "PROVIDER-FAILURE-MARKER"
        entries = build_entries()
        with self.assertRaises(EnvironmentSyncError) as ctx:
            confirm_environment_sync(
                fake,
                repository=REPOSITORY,
                branch=BRANCH,
                secret_entries=entries,
            )
        for marker in (*SECRET_MARKERS, "PROVIDER-FAILURE-MARKER"):
            self.assertNotIn(marker, str(ctx.exception))
            self.assertNotIn(marker, repr(ctx.exception))


class GhCliExtendedContractTests(unittest.TestCase):
    def test_transport_accepts_extended_secret_names_and_variables(self) -> None:
        calls: list[tuple[list[str], str | None]] = []

        def handler(argv: list[str], input_text: str | None) -> GhCommandResult:
            calls.append((argv, input_text))
            if argv[:2] == ["api", "-i"] and "variables" in " ".join(argv):
                return GhCommandResult(
                    0,
                    stdout=(
                        'HTTP/2.0 200 OK\r\ncontent-type: application/json\r\n\r\n'
                        '{"total_count":1,"variables":[{"name":"CODEBUDDY_INTERNET_ENVIRONMENT"}]}'
                    ),
                )
            return GhCommandResult(0)

        class Runner:
            def run(
                self, argv: list[str], *, input_text: str | None = None
            ) -> GhCommandResult:
                return handler(list(argv), input_text)

        transport = GhCliGitHubAdminTransport(runner=Runner(), hostname="github.com")
        for name in (
            KILO_SECRET,
            WORKBUDDY_SECRET,
            REVIEWER_SECRET,
        ):
            transport.set_environment_secret(REPOSITORY, "admission", name, "value")
        transport.set_environment_variable(
            REPOSITORY,
            "admission",
            "CODEBUDDY_INTERNET_ENVIRONMENT",
            "internal",
        )
        self.assertEqual(
            transport.list_variable_names(REPOSITORY, "admission"),
            frozenset({"CODEBUDDY_INTERNET_ENVIRONMENT"}),
        )
        variable_call = [
            call for call in calls if call[0][:2] == ["variable", "set"]
        ]
        self.assertEqual(len(variable_call), 1)
        argv, input_text = variable_call[0]
        self.assertEqual(
            argv,
            [
                "variable",
                "set",
                "CODEBUDDY_INTERNET_ENVIRONMENT",
                "--env",
                "admission",
                "--repo",
                REPOSITORY,
            ],
        )
        self.assertEqual(input_text, "internal")

    def test_transport_rejects_unknown_variable_and_redacts_failures(self) -> None:
        calls: list[list[str]] = []

        def handler(argv: list[str], input_text: str | None) -> GhCommandResult:
            calls.append(list(argv))
            return GhCommandResult(1, stderr=f"failure {SIGNING_MARKER}")

        class Runner:
            def run(
                self, argv: list[str], *, input_text: str | None = None
            ) -> GhCommandResult:
                return handler(list(argv), input_text)

        transport = GhCliGitHubAdminTransport(runner=Runner(), hostname="github.com")
        with self.assertRaises(GitHubAdminError) as invalid:
            transport.set_environment_variable(
                REPOSITORY, "admission", "NOT_ALLOWED", "internal"
            )
        self.assertEqual(invalid.exception.code, "github_variable.invalid_name")
        self.assertEqual(calls, [])
        with self.assertRaises(GitHubAdminError) as failed:
            transport.set_environment_variable(
                REPOSITORY,
                "admission",
                "CODEBUDDY_INTERNET_ENVIRONMENT",
                "internal",
            )
        self.assertEqual(failed.exception.code, "github_cli.failed")
        self.assertNotIn(SIGNING_MARKER, str(failed.exception))
        self.assertNotIn(SIGNING_MARKER, repr(failed.exception))


if __name__ == "__main__":
    unittest.main()
