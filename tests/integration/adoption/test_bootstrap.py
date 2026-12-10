from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from collections.abc import Mapping
from unittest import mock
from pathlib import Path
from typing import Any

REPO_ROOT = repo_root()
SCRIPT = REPO_ROOT / "scripts" / "bootstrap.py"


def load_module():
    spec = importlib.util.spec_from_file_location("bootstrap_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


bootstrap = load_module()

REPO = "Agentic-Harness-Stack/change-harness"
ENV = "admission"
API = bootstrap.DEFAULT_API_BASE
TOKEN = "test-token"
ENVIRON = {"GITHUB_TOKEN": TOKEN}
ENV_URL = f"{API}/repos/{REPO}/environments/{ENV}"
POLICIES_URL = f"{ENV_URL}/deployment-branch-policies"
ENV_SECRETS_URL = f"{ENV_URL}/secrets"
REPO_SECRETS_URL = f"{API}/repos/{REPO}/actions/secrets"
PUBLIC_KEY = "cHVibGljLWtleQ=="
EXPECTED_ENVIRONMENT_PAYLOAD = {
    "can_admins_bypass": False,
    "deployment_branch_policy": {
        "protected_branches": False,
        "custom_branch_policies": True,
    },
}


class FakeTransport:
    def __init__(self, overrides: Mapping[tuple[str, str], Any] | None = None) -> None:
        self.overrides = dict(overrides or {})
        self.calls: list[tuple[str, str, str | None, Mapping[str, Any] | None]] = []

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: Mapping[str, Any] | None = None,
    ) -> Any:
        self.calls.append((method, url, token, payload))
        key = (method, url)
        if key in self.overrides:
            return self.overrides[key]
        if method == "GET" and url == ENV_URL:
            return bootstrap.HttpResponse(404, None)
        if method == "GET" and url == f"{ENV_URL}/secrets/public-key":
            return bootstrap.HttpResponse(200, {"key_id": "key-id", "key": PUBLIC_KEY})
        if method == "GET" and url == ENV_SECRETS_URL:
            names = list(bootstrap.SECRET_NAMES)
            return bootstrap.HttpResponse(
                200,
                {"total_count": len(names), "secrets": [{"name": name} for name in names]},
            )
        if method == "GET" and url == REPO_SECRETS_URL:
            return bootstrap.HttpResponse(200, {"total_count": 0, "secrets": []})
        if method == "GET" and url == POLICIES_URL:
            return bootstrap.HttpResponse(200, {"branch_policies": []})
        if method == "PUT" and url == ENV_URL:
            return bootstrap.HttpResponse(200, {})
        if method == "POST" and url == POLICIES_URL:
            return bootstrap.HttpResponse(201, {})
        if method == "PUT" and url.startswith(f"{ENV_URL}/secrets/"):
            return bootstrap.HttpResponse(201, {})
        if method == "DELETE":
            return bootstrap.HttpResponse(204, None)
        raise AssertionError(f"unexpected request {method} {url}")


class FakeSealer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def seal(self, public_key: str, value: str) -> str:
        self.calls.append((public_key, value))
        return base64.b64encode(f"sealed:{value}".encode("utf-8")).decode("ascii")


class MissingSealer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def seal(self, public_key: str, value: str) -> str:
        self.calls.append((public_key, value))
        raise bootstrap.BootstrapError(bootstrap.NACL_INSTALL_GUIDANCE)


class LeakingSealer:
    def seal(self, public_key: str, value: str) -> str:
        raise RuntimeError(f"sealer exploded with {value}")


def write_all_secrets(
    source: Path,
    values: Mapping[str, str] | None = None,
    missing: tuple[str, ...] = (),
) -> None:
    for name in bootstrap.SECRET_NAMES:
        if name in missing:
            continue
        value = (values or {}).get(name, f"value-{name}")
        (source / name).write_text(value, encoding="utf-8")


class BootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.source = Path(self._tmp.name)
        write_all_secrets(self.source)

    def options(self, **overrides: Any) -> Any:
        values: dict[str, Any] = {
            "repository": REPO,
            "environment": ENV,
            "secret_source": self.source,
        }
        values.update(overrides)
        return bootstrap.BootstrapOptions(**values)

    def run_ok(
        self,
        *,
        options: Any | None = None,
        transport: FakeTransport | None = None,
        sealer: Any | None = None,
        prompter: Any | None = None,
        workflow_guard: Any | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> tuple[FakeTransport, Any, list[str]]:
        transport = transport or FakeTransport()
        sealer = sealer if sealer is not None else FakeSealer()
        output: list[str] = []
        bootstrap.run_bootstrap(
            options or self.options(),
            transport,
            sealer=sealer,
            prompter=prompter,
            workflow_guard=workflow_guard,
            output=output.append,
            environ=ENVIRON if environ is None else environ,
        )
        return transport, sealer, output

    def existing_environment(self, **policy_overrides: Any) -> dict[str, Any]:
        policy: dict[str, Any] = {
            "protected_branches": False,
            "custom_branch_policies": True,
        }
        policy.update(policy_overrides)
        return {
            "name": ENV,
            "wait_timer": 30,
            "reviewers": [{"type": "User", "id": 7}],
            "deployment_branch_policy": policy,
        }

    def test_missing_environment_is_created_with_default_payload(self) -> None:
        transport, _, _ = self.run_ok()

        environment_calls = [call for call in transport.calls if call[1] == ENV_URL]

        self.assertEqual(
            [(call[0], call[3]) for call in environment_calls],
            [("GET", None), ("PUT", EXPECTED_ENVIRONMENT_PAYLOAD)],
        )
        self.assertEqual(environment_calls[1][2], TOKEN)

    def test_existing_environment_is_not_overwritten(self) -> None:
        transport = FakeTransport(
            {("GET", ENV_URL): bootstrap.HttpResponse(200, self.existing_environment())}
        )

        transport, _, output = self.run_ok(transport=transport)

        self.assertFalse(
            any(call[0] == "PUT" and call[1] == ENV_URL for call in transport.calls)
        )
        self.assertTrue(any("preserving protection rules" in line for line in output))

    def test_existing_environment_without_custom_policy_fails_before_writes(self) -> None:
        transport = FakeTransport(
            {
                ("GET", ENV_URL): bootstrap.HttpResponse(
                    200,
                    self.existing_environment(
                        protected_branches=True, custom_branch_policies=False
                    ),
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport)

        self.assertIn("refusing to overwrite protection rules", str(raised.exception))
        self.assertEqual(
            [call for call in transport.calls if call[0] in {"PUT", "POST", "DELETE"}],
            [],
        )

    def test_bare_environment_is_taken_over(self) -> None:
        # Regression: a failed create can leave a bare environment (no rules,
        # no policy). Re-running bootstrap must take it over instead of failing.
        transport = FakeTransport(
            {
                ("GET", ENV_URL): bootstrap.HttpResponse(
                    200,
                    {
                        "name": ENV,
                        "can_admins_bypass": True,
                        "protection_rules": [],
                        "deployment_branch_policy": None,
                    },
                )
            }
        )

        transport, _, output = self.run_ok(transport=transport)

        environment_calls = [call for call in transport.calls if call[1] == ENV_URL]
        self.assertEqual(
            [(call[0], call[3]) for call in environment_calls],
            [("GET", None), ("PUT", EXPECTED_ENVIRONMENT_PAYLOAD)],
        )
        self.assertTrue(any("environment configured" in line for line in output))

    def test_environment_with_rules_but_no_policy_fails_before_writes(self) -> None:
        transport = FakeTransport(
            {
                ("GET", ENV_URL): bootstrap.HttpResponse(
                    200,
                    {
                        "name": ENV,
                        "protection_rules": [{"type": "wait_timer"}],
                        "deployment_branch_policy": None,
                    },
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport)

        self.assertIn("refusing to overwrite protection rules", str(raised.exception))
        self.assertEqual(
            [call for call in transport.calls if call[0] in {"PUT", "POST", "DELETE"}],
            [],
        )

    def test_branch_policy_adds_main_when_absent(self) -> None:
        transport, _, _ = self.run_ok()

        policy_calls = [call for call in transport.calls if call[1] == POLICIES_URL]

        self.assertEqual(
            [(call[0], call[3]) for call in policy_calls],
            [("GET", None), ("POST", {"name": "main", "type": "branch"})],
        )

    def test_branch_policy_restricts_to_main(self) -> None:
        transport = FakeTransport(
            {
                ("GET", ENV_URL): bootstrap.HttpResponse(
                    200, self.existing_environment()
                ),
                ("GET", POLICIES_URL): bootstrap.HttpResponse(
                    200,
                    {
                        "branch_policies": [
                            {"id": 11, "name": "main", "type": "branch"},
                            {"id": 12, "name": "dev", "type": "branch"},
                        ]
                    },
                ),
            }
        )

        transport, _, _ = self.run_ok(transport=transport)

        policy_calls = [call for call in transport.calls if call[1].startswith(POLICIES_URL)]
        self.assertEqual(
            [(call[0], call[1]) for call in policy_calls],
            [("GET", POLICIES_URL), ("DELETE", f"{POLICIES_URL}/12")],
        )
        self.assertFalse(
            any(call[0] == "PUT" and call[1] == ENV_URL for call in transport.calls)
        )

    def test_branch_policy_adds_main_before_removing_others(self) -> None:
        transport = FakeTransport(
            {
                ("GET", ENV_URL): bootstrap.HttpResponse(
                    200, self.existing_environment()
                ),
                ("GET", POLICIES_URL): bootstrap.HttpResponse(
                    200,
                    {"branch_policies": [{"id": 12, "name": "dev", "type": "branch"}]},
                ),
            }
        )

        transport, _, _ = self.run_ok(transport=transport)

        methods = [call[0] for call in transport.calls if call[1].startswith(POLICIES_URL)]
        self.assertEqual(methods, ["GET", "POST", "DELETE"])

    def test_uploads_only_explicitly_allowlisted_names(self) -> None:
        transport, sealer, _ = self.run_ok()

        upload_calls = [
            call
            for call in transport.calls
            if call[0] == "PUT"
            and call[1].startswith(f"{ENV_URL}/secrets/")
            and not call[1].endswith("/public-key")
        ]
        uploaded_names = [call[1].rsplit("/", 1)[1] for call in upload_calls]

        self.assertEqual(uploaded_names, list(bootstrap.SECRET_NAMES))
        self.assertEqual(len(sealer.calls), len(bootstrap.SECRET_NAMES))
        self.assertEqual({call[3]["key_id"] for call in upload_calls}, {"key-id"})
        self.assertEqual(
            {frozenset(call[3]) for call in upload_calls},
            {frozenset({"encrypted_value", "key_id"})},
        )

    def test_unknown_secret_file_is_rejected_before_network(self) -> None:
        (self.source / "CHANGE_HARNESS_EXTRA").write_text("not allowed", encoding="utf-8")
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport)

        self.assertIn("unknown secret source entry", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_empty_secret_file_is_rejected_before_network(self) -> None:
        name = "CHANGE_HARNESS_EVIDENCE_PASSWORD"
        (self.source / name).write_text("\n", encoding="utf-8")
        transport = FakeTransport()
        sealer = FakeSealer()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport, sealer=sealer)

        self.assertIn(f"empty value for secret: {name}", str(raised.exception))
        self.assertEqual(transport.calls, [])
        self.assertEqual(sealer.calls, [])

    def test_missing_secret_file_prompts_without_leaking_or_echoing(self) -> None:
        missing = "CHANGE_HARNESS_PERMIT_KEY"
        (self.source / missing).unlink()
        prompts: list[str] = []

        def prompter(message: str) -> str:
            prompts.append(message)
            return "prompted-secret-value"

        transport, sealer, output = self.run_ok(prompter=prompter)

        self.assertEqual(prompts, [f"Enter {missing} (input hidden): "])
        self.assertIn((PUBLIC_KEY, "prompted-secret-value"), sealer.calls)
        self.assertNotIn("prompted-secret-value", "\n".join(output))
        upload_url = f"{ENV_URL}/secrets/{missing}"
        upload = next(call for call in transport.calls if call[0] == "PUT" and call[1] == upload_url)
        self.assertEqual(upload[3]["key_id"], "key-id")
        self.assertTrue(upload[3]["encrypted_value"])

    def test_missing_secret_file_defaults_to_getpass(self) -> None:
        missing = "CHANGE_HARNESS_PERMIT_KEY"
        (self.source / missing).unlink()

        with mock.patch.object(
            bootstrap, "_stdin_is_tty", return_value=True
        ), mock.patch.object(
            bootstrap.getpass, "getpass", return_value="from-getpass"
        ) as getpass_mock:
            transport, sealer, output = self.run_ok(prompter=None)

        getpass_mock.assert_called_once_with(f"Enter {missing} (input hidden): ")
        self.assertIn((PUBLIC_KEY, "from-getpass"), sealer.calls)
        self.assertNotIn("from-getpass", "\n".join(output))
        upload_url = f"{ENV_URL}/secrets/{missing}"
        upload = next(call for call in transport.calls if call[0] == "PUT" and call[1] == upload_url)
        self.assertTrue(upload[3]["encrypted_value"])

    def test_empty_prompt_value_fails_closed(self) -> None:
        missing = "CHANGE_HARNESS_PERMIT_KEY"
        (self.source / missing).unlink()
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport, prompter=lambda _message: "")

        self.assertIn(f"empty value for secret: {missing}", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_dry_run_prints_names_only_and_performs_no_network(self) -> None:
        missing = "CHANGE_HARNESS_EVIDENCE_KEY"
        (self.source / missing).unlink()
        transport = FakeTransport()
        output: list[str] = []

        bootstrap.run_bootstrap(
            self.options(dry_run=True, delete_repo_secrets=True),
            transport,
            sealer=None,
            prompter=lambda _message: (_ for _ in ()).throw(
                AssertionError("dry-run must not prompt")
            ),
            output=output.append,
            environ={},
        )

        joined = "\n".join(output)
        self.assertEqual(transport.calls, [])
        self.assertIn(
            f"would upload environment secret {bootstrap.SECRET_NAMES[0]}", joined
        )
        self.assertIn(f"would prompt for environment secret {missing}", joined)
        self.assertIn(f"would delete repository secret {bootstrap.SECRET_NAMES[0]}", joined)
        self.assertIn("no network writes performed", joined)
        self.assertNotIn("value-", joined)

    def test_dry_run_rejects_zero_length_file_without_network(self) -> None:
        name = "CHANGE_HARNESS_EVIDENCE_PASSWORD"
        (self.source / name).write_bytes(b"")
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            bootstrap.run_bootstrap(
                self.options(dry_run=True),
                transport,
                sealer=None,
                output=lambda _message: None,
                environ={},
            )

        self.assertIn(f"empty value for secret: {name}", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_dry_run_does_not_read_secret_file_contents(self) -> None:
        transport = FakeTransport()
        output: list[str] = []

        with mock.patch.object(
            bootstrap.Path,
            "read_text",
            side_effect=AssertionError("dry-run must not read secret file contents"),
        ):
            bootstrap.run_bootstrap(
                self.options(dry_run=True),
                transport,
                sealer=None,
                output=output.append,
                environ={},
            )

        self.assertEqual(transport.calls, [])
        self.assertIn("would upload environment secret", "\n".join(output))

    def test_dry_run_does_not_require_live_confirmation(self) -> None:
        transport = FakeTransport()
        output: list[str] = []

        bootstrap.run_bootstrap(
            self.options(dry_run=True, delete_repo_secrets=True),
            transport,
            sealer=None,
            output=output.append,
            environ={},
        )

        self.assertEqual(transport.calls, [])
        self.assertIn("would delete repository secret", "\n".join(output))

    def test_delete_repo_secrets_runs_after_all_environment_uploads(self) -> None:
        transport, _, _ = self.run_ok(
            options=self.options(
                delete_repo_secrets=True, confirm_environment_live=True
            ),
            workflow_guard=lambda: None,
        )

        upload_indexes = [
            index
            for index, call in enumerate(transport.calls)
            if call[0] == "PUT"
            and call[1].startswith(f"{ENV_URL}/secrets/")
            and not call[1].endswith("/public-key")
        ]
        delete_indexes = [
            index
            for index, call in enumerate(transport.calls)
            if call[0] == "DELETE" and "/actions/secrets/" in call[1]
        ]

        self.assertEqual(len(upload_indexes), len(bootstrap.SECRET_NAMES))
        self.assertEqual(len(delete_indexes), len(bootstrap.SECRET_NAMES))
        self.assertLess(max(upload_indexes), min(delete_indexes))
        self.assertEqual(
            [transport.calls[index][1].rsplit("/", 1)[1] for index in delete_indexes],
            list(bootstrap.SECRET_NAMES),
        )
        repo_read_indexes = [
            index
            for index, call in enumerate(transport.calls)
            if call[0] == "GET" and call[1] == REPO_SECRETS_URL
        ]
        self.assertEqual(len(repo_read_indexes), 1)
        self.assertLess(max(delete_indexes), repo_read_indexes[0])

    def test_delete_repo_secrets_is_refused_when_workflow_guard_fails(self) -> None:
        transport = FakeTransport()

        def failing_guard() -> None:
            raise RuntimeError("guard exploded with workflow text")

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(
                    delete_repo_secrets=True, confirm_environment_live=True
                ),
                workflow_guard=failing_guard,
            )

        message = str(raised.exception)
        self.assertIn("workflow boundary guard failed", message)
        self.assertIn("refusing to delete repository secrets", message)
        self.assertNotIn("guard exploded", message)
        upload_calls = [
            call
            for call in transport.calls
            if call[0] == "PUT"
            and call[1].startswith(f"{ENV_URL}/secrets/")
            and not call[1].endswith("/public-key")
        ]
        self.assertEqual(len(upload_calls), len(bootstrap.SECRET_NAMES))
        self.assertFalse(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )
        self.assertFalse(
            any(call[0] == "GET" and call[1] == REPO_SECRETS_URL for call in transport.calls)
        )

    def test_delete_repo_secrets_proceeds_after_workflow_guard_passes(self) -> None:
        transport = FakeTransport()
        observed: list[tuple[str, str, str | None, Mapping[str, Any] | None]] = []

        def passing_guard() -> None:
            observed.extend(transport.calls)

        _, sealer, output = self.run_ok(
            transport=transport,
            options=self.options(
                delete_repo_secrets=True, confirm_environment_live=True
            ),
            workflow_guard=passing_guard,
        )

        self.assertEqual(len(sealer.calls), len(bootstrap.SECRET_NAMES))
        self.assertTrue(observed)
        observed_uploads = [
            call
            for call in observed
            if call[0] == "PUT"
            and call[1].startswith(f"{ENV_URL}/secrets/")
            and not call[1].endswith("/public-key")
        ]
        self.assertEqual(len(observed_uploads), len(bootstrap.SECRET_NAMES))
        self.assertTrue(
            any(call[0] == "GET" and call[1] == ENV_SECRETS_URL for call in observed)
        )
        self.assertFalse(
            any(call[0] == "DELETE" and "/actions/secrets/" in call[1] for call in observed)
        )
        self.assertFalse(
            any(call[0] == "GET" and call[1] == REPO_SECRETS_URL for call in observed)
        )
        deletes = [
            call
            for call in transport.calls
            if call[0] == "DELETE" and "/actions/secrets/" in call[1]
        ]
        self.assertEqual(len(deletes), len(bootstrap.SECRET_NAMES))
        self.assertIn("verified no repository secret copies remain", output)

    def delete_only_options(self, **overrides: Any) -> Any:
        values: dict[str, Any] = {
            "delete_only": True,
            "confirm_environment_live": True,
            "secret_source": None,
        }
        values.update(overrides)
        return self.options(**values)

    def test_delete_only_runs_guard_verifies_environment_then_deletes(self) -> None:
        transport = FakeTransport()
        guard_call_indexes: list[int] = []

        def guard() -> None:
            guard_call_indexes.append(len(transport.calls))

        transport, sealer, output = self.run_ok(
            transport=transport,
            options=self.delete_only_options(),
            workflow_guard=guard,
        )

        self.assertEqual(guard_call_indexes, [0])
        self.assertFalse(
            any(call[0] in {"PUT", "POST"} for call in transport.calls)
        )
        self.assertFalse(
            any(call[0] == "GET" and call[1] == ENV_URL for call in transport.calls)
        )
        environment_reads = [
            index
            for index, call in enumerate(transport.calls)
            if call[0] == "GET" and call[1] == ENV_SECRETS_URL
        ]
        deletes = [
            index
            for index, call in enumerate(transport.calls)
            if call[0] == "DELETE" and "/actions/secrets/" in call[1]
        ]
        repository_reads = [
            index
            for index, call in enumerate(transport.calls)
            if call[0] == "GET" and call[1] == REPO_SECRETS_URL
        ]

        self.assertEqual(len(environment_reads), 1)
        self.assertEqual(len(deletes), len(bootstrap.SECRET_NAMES))
        self.assertEqual(len(repository_reads), 1)
        self.assertLess(environment_reads[0], deletes[0])
        self.assertLess(deletes[-1], repository_reads[0])
        self.assertEqual(
            [transport.calls[index][1].rsplit("/", 1)[1] for index in deletes],
            list(bootstrap.SECRET_NAMES),
        )
        self.assertEqual(sealer.calls, [])
        self.assertIn(
            "verified environment secret names before delete-only deletion",
            output,
        )
        self.assertIn("verified no repository secret copies remain", output)

    def test_delete_only_requires_live_confirmation(self) -> None:
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.delete_only_options(confirm_environment_live=False),
            )

        self.assertIn("--confirm-environment-live", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_delete_only_guard_failure_blocks_before_any_network_call(self) -> None:
        transport = FakeTransport()

        def failing_guard() -> None:
            raise RuntimeError("guard exploded with workflow text")

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.delete_only_options(),
                workflow_guard=failing_guard,
            )

        message = str(raised.exception)
        self.assertIn("workflow boundary guard failed", message)
        self.assertIn("refusing to delete repository secrets", message)
        self.assertNotIn("guard exploded", message)
        self.assertEqual(transport.calls, [])

    def test_delete_only_missing_environment_secret_blocks_delete(self) -> None:
        missing = bootstrap.SECRET_NAMES[0]
        present = [
            {"name": name}
            for name in bootstrap.SECRET_NAMES
            if name != missing
        ]
        transport = FakeTransport(
            {
                ("GET", ENV_SECRETS_URL): bootstrap.HttpResponse(
                    200, {"total_count": len(present), "secrets": present}
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.delete_only_options(),
                workflow_guard=lambda: None,
            )

        message = str(raised.exception)
        self.assertIn("missing before delete-only deletion", message)
        self.assertIn(missing, message)
        self.assertFalse(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )
        self.assertFalse(
            any(call[0] == "GET" and call[1] == REPO_SECRETS_URL for call in transport.calls)
        )

    def test_delete_only_never_reads_prompts_or_uploads(self) -> None:
        transport = FakeTransport()

        def fail_on_file_access(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("delete-only must not read the secret source")

        def fail_on_prompt(_message: str) -> str:
            raise AssertionError("delete-only must not prompt")

        with mock.patch.object(bootstrap.Path, "read_text", fail_on_file_access), \
                mock.patch.object(bootstrap.Path, "iterdir", fail_on_file_access):
            transport, sealer, _ = self.run_ok(
                transport=transport,
                options=self.delete_only_options(),
                prompter=fail_on_prompt,
                workflow_guard=lambda: None,
            )

        self.assertEqual(sealer.calls, [])
        self.assertFalse(
            any(
                call[0] == "PUT" and "/secrets/" in call[1]
                for call in transport.calls
            )
        )
        self.assertFalse(any(call[0] == "POST" for call in transport.calls))
        self.assertEqual(
            len(
                [
                    call
                    for call in transport.calls
                    if call[0] == "DELETE" and "/actions/secrets/" in call[1]
                ]
            ),
            len(bootstrap.SECRET_NAMES),
        )

    def test_delete_only_repository_copy_remaining_fails_closed(self) -> None:
        name = bootstrap.SECRET_NAMES[0]
        transport = FakeTransport(
            {
                ("GET", REPO_SECRETS_URL): bootstrap.HttpResponse(
                    200, {"total_count": 1, "secrets": [{"name": name}]}
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.delete_only_options(),
                workflow_guard=lambda: None,
            )

        message = str(raised.exception)
        self.assertIn("copies remain", message)
        self.assertIn(name, message)
        self.assertTrue(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )

    def test_delete_only_refuses_secret_source(self) -> None:
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.delete_only_options(secret_source=self.source),
            )

        self.assertIn(
            "cannot be combined with --secret-source", str(raised.exception)
        )
        self.assertEqual(transport.calls, [])

    def test_delete_only_refuses_dry_run(self) -> None:
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.delete_only_options(dry_run=True),
            )

        self.assertIn("cannot be combined with --dry-run", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_full_run_requires_secret_source(self) -> None:
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(secret_source=None),
            )

        self.assertIn("--secret-source is required", str(raised.exception))
        self.assertEqual(transport.calls, [])
    def test_workflow_guard_is_not_run_without_delete(self) -> None:
        calls: list[str] = []

        self.run_ok(workflow_guard=lambda: calls.append("guard"))

        self.assertEqual(calls, [])

    def test_workflow_boundary_guard_runner_requires_zero_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "scripts" / "check_workflow_boundaries.py"
            script.parent.mkdir(parents=True)
            script.write_text(
                "import sys\nprint('FAIL fake workflow violation')\nsys.exit(1)\n",
                encoding="utf-8",
            )

            with self.assertRaises(bootstrap.BootstrapError) as raised:
                bootstrap.run_workflow_boundary_guard(ENV, root=root)

        message = str(raised.exception)
        self.assertIn("workflow boundary guard failed", message)
        self.assertIn("refusing to delete repository secrets", message)
        self.assertIn("FAIL fake workflow violation", message)

    def test_workflow_boundary_guard_runner_accepts_zero_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "scripts" / "check_workflow_boundaries.py"
            script.parent.mkdir(parents=True)
            script.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")

            bootstrap.run_workflow_boundary_guard(ENV, root=root)

    def test_workflow_boundary_guard_runner_refuses_a_missing_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(bootstrap.BootstrapError) as raised:
                bootstrap.run_workflow_boundary_guard(ENV, root=Path(tmp))

        self.assertIn("refusing to delete repository secrets", str(raised.exception))

    def test_delete_repo_secrets_requires_live_confirmation(self) -> None:
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(delete_repo_secrets=True),
            )

        self.assertIn("--confirm-environment-live", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_delete_repo_secrets_requires_explicit_flag(self) -> None:
        transport, _, _ = self.run_ok()

        self.assertFalse(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )

    def test_delete_repo_secrets_is_skipped_when_upload_fails(self) -> None:
        name = bootstrap.SECRET_NAMES[3]
        transport = FakeTransport(
            {("PUT", f"{ENV_URL}/secrets/{name}"): bootstrap.HttpResponse(500, {})}
        )

        with self.assertRaises(bootstrap.BootstrapError):
            self.run_ok(
                transport=transport,
                options=self.options(
                    delete_repo_secrets=True, confirm_environment_live=True
                ),
            )

        self.assertFalse(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )

    def test_repo_secret_delete_of_missing_name_is_idempotent(self) -> None:
        name = bootstrap.SECRET_NAMES[0]
        delete_url = f"{API}/repos/{REPO}/actions/secrets/{name}"
        transport = FakeTransport(
            {("DELETE", delete_url): bootstrap.HttpResponse(404, None)}
        )

        _, _, output = self.run_ok(
            transport=transport,
            options=self.options(
                delete_repo_secrets=True, confirm_environment_live=True
            ),
            workflow_guard=lambda: None,
        )

        self.assertIn(f"deleted repository secret {name}", output)
        self.assertIn("verified no repository secret copies remain", output)

    def test_missing_environment_secret_after_upload_fails_before_delete(self) -> None:
        missing = bootstrap.SECRET_NAMES[0]
        present = [
            {"name": name}
            for name in bootstrap.SECRET_NAMES
            if name != missing
        ]
        transport = FakeTransport(
            {
                ("GET", ENV_SECRETS_URL): bootstrap.HttpResponse(
                    200, {"total_count": len(present), "secrets": present}
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(
                    delete_repo_secrets=True, confirm_environment_live=True
                ),
            )

        message = str(raised.exception)
        self.assertIn("missing after upload", message)
        self.assertIn(missing, message)
        self.assertFalse(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )

    def test_environment_secret_recheck_requires_read_access(self) -> None:
        transport = FakeTransport(
            {
                ("GET", ENV_SECRETS_URL): bootstrap.HttpResponse(
                    403, {"message": "Forbidden"}
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport)

        self.assertIn("403", str(raised.exception))

    def test_paginated_secret_list_fails_closed(self) -> None:
        names = list(bootstrap.SECRET_NAMES)
        transport = FakeTransport(
            {
                ("GET", ENV_SECRETS_URL): bootstrap.HttpResponse(
                    200,
                    {
                        "total_count": len(names) + 1,
                        "secrets": [{"name": name} for name in names],
                    },
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport)

        self.assertIn("paginated", str(raised.exception))

    def test_repository_secret_copy_after_delete_fails_closed(self) -> None:
        name = bootstrap.SECRET_NAMES[0]
        transport = FakeTransport(
            {
                ("GET", REPO_SECRETS_URL): bootstrap.HttpResponse(
                    200,
                    {"total_count": 1, "secrets": [{"name": name}]},
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(
                    delete_repo_secrets=True, confirm_environment_live=True
                ),
                workflow_guard=lambda: None,
            )

        message = str(raised.exception)
        self.assertIn("copies remain", message)
        self.assertIn(name, message)
        self.assertTrue(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )

    def test_repository_secret_recheck_requires_read_access(self) -> None:
        transport = FakeTransport(
            {
                ("GET", REPO_SECRETS_URL): bootstrap.HttpResponse(
                    403, {"message": "Forbidden"}
                )
            }
        )

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(
                    delete_repo_secrets=True, confirm_environment_live=True
                ),
                workflow_guard=lambda: None,
            )

        self.assertIn("403", str(raised.exception))

    def test_symlink_secret_file_is_rejected_before_network(self) -> None:
        name = bootstrap.SECRET_NAMES[0]
        transport = FakeTransport()

        def fake_is_symlink(candidate: Path) -> bool:
            return candidate.name == name

        with mock.patch.object(bootstrap.Path, "is_symlink", fake_is_symlink):
            with self.assertRaises(bootstrap.BootstrapError) as raised:
                self.run_ok(transport=transport)

        self.assertIn("must not be a symlink", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_non_tty_prompt_is_refused(self) -> None:
        missing = "CHANGE_HARNESS_PERMIT_KEY"
        (self.source / missing).unlink()
        transport = FakeTransport()

        with mock.patch.object(bootstrap, "_stdin_is_tty", return_value=False):
            with self.assertRaises(bootstrap.BootstrapError) as raised:
                self.run_ok(transport=transport, prompter=None)

        self.assertIn("require a TTY", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_non_tty_does_not_block_explicit_prompter(self) -> None:
        missing = "CHANGE_HARNESS_PERMIT_KEY"
        (self.source / missing).unlink()

        with mock.patch.object(bootstrap, "_stdin_is_tty", return_value=False):
            transport, sealer, _ = self.run_ok(
                prompter=lambda _message: "explicit-value"
            )

        self.assertIn((PUBLIC_KEY, "explicit-value"), sealer.calls)

    def test_http_api_base_is_rejected_before_network(self) -> None:
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(api_base="http://api.github.com"),
            )

        self.assertIn("HTTPS", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_api_base_with_credentials_is_rejected(self) -> None:
        transport = FakeTransport()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(
                transport=transport,
                options=self.options(api_base="https://user:pass@example.test"),
            )

        self.assertIn("credentials", str(raised.exception))
        self.assertEqual(transport.calls, [])

    def test_secret_values_never_appear_in_output_or_errors(self) -> None:
        sentinel = {name: f"SENTINEL-{name}-VALUE" for name in bootstrap.SECRET_NAMES}
        write_all_secrets(self.source, sentinel)

        _, _, output = self.run_ok()
        joined = "\n".join(output)
        for value in sentinel.values():
            self.assertNotIn(value, joined)

        transport = FakeTransport()
        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport, sealer=LeakingSealer())
        message = str(raised.exception)
        for value in sentinel.values():
            self.assertNotIn(value, message)

    def test_missing_pynacl_guidance_via_injected_sealer(self) -> None:
        transport = FakeTransport()
        sealer = MissingSealer()

        with self.assertRaises(bootstrap.BootstrapError) as raised:
            self.run_ok(transport=transport, sealer=sealer)

        self.assertIn("pip install pynacl", str(raised.exception))
        self.assertFalse(
            any(
                call[0] == "PUT" and call[1].startswith(f"{ENV_URL}/secrets/")
                for call in transport.calls
            )
        )
        self.assertFalse(
            any(
                call[0] == "DELETE" and "/actions/secrets/" in call[1]
                for call in transport.calls
            )
        )

    def test_cli_dry_run_needs_no_token_and_never_writes(self) -> None:
        transport = FakeTransport()
        stdout = io.StringIO()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = bootstrap.main(
                [
                    "--repo",
                    REPO,
                    "--environment",
                    ENV,
                    "--secret-source",
                    str(self.source),
                    "--dry-run",
                    "--delete-repo-secrets",
                ],
                transport=transport,
                environ={},
            )

        self.assertEqual(code, 0, stderr.getvalue())
        self.assertEqual(transport.calls, [])
        self.assertIn("would delete repository secret", stdout.getvalue())

    def test_cli_live_delete_requires_confirmation(self) -> None:
        transport = FakeTransport()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            code = bootstrap.main(
                [
                    "--repo",
                    REPO,
                    "--environment",
                    ENV,
                    "--secret-source",
                    str(self.source),
                    "--delete-repo-secrets",
                ],
                transport=transport,
                sealer=FakeSealer(),
                environ=ENVIRON,
            )

        self.assertEqual(code, 1)
        self.assertIn("--confirm-environment-live", stderr.getvalue())
        self.assertEqual(transport.calls, [])

    def test_cli_delete_only_needs_no_secret_source(self) -> None:
        transport = FakeTransport()
        stdout = io.StringIO()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = bootstrap.main(
                [
                    "--repo",
                    REPO,
                    "--environment",
                    ENV,
                    "--delete-only",
                    "--confirm-environment-live",
                ],
                transport=transport,
                sealer=FakeSealer(),
                workflow_guard=lambda: None,
                environ=ENVIRON,
            )

        self.assertEqual(code, 0, stderr.getvalue())
        self.assertFalse(any(call[0] in {"PUT", "POST"} for call in transport.calls))
        self.assertEqual(
            len(
                [
                    call
                    for call in transport.calls
                    if call[0] == "DELETE" and "/actions/secrets/" in call[1]
                ]
            ),
            len(bootstrap.SECRET_NAMES),
        )
        self.assertIn(
            "verified no repository secret copies remain", stdout.getvalue()
        )

    def test_cli_delete_only_requires_confirmation(self) -> None:
        transport = FakeTransport()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            code = bootstrap.main(
                [
                    "--repo",
                    REPO,
                    "--environment",
                    ENV,
                    "--delete-only",
                ],
                transport=transport,
                sealer=FakeSealer(),
                environ=ENVIRON,
            )

        self.assertEqual(code, 1)
        self.assertIn("--confirm-environment-live", stderr.getvalue())
        self.assertEqual(transport.calls, [])

    def test_cli_delete_only_rejects_secret_source(self) -> None:
        transport = FakeTransport()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            code = bootstrap.main(
                [
                    "--repo",
                    REPO,
                    "--environment",
                    ENV,
                    "--delete-only",
                    "--confirm-environment-live",
                    "--secret-source",
                    str(self.source),
                ],
                transport=transport,
                sealer=FakeSealer(),
                environ=ENVIRON,
            )

        self.assertEqual(code, 1)
        self.assertIn("cannot be combined with --secret-source", stderr.getvalue())
        self.assertEqual(transport.calls, [])
    def test_cli_missing_token_fails_closed_without_network(self) -> None:
        transport = FakeTransport()
        stderr = io.StringIO()

        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            code = bootstrap.main(
                [
                    "--repo",
                    REPO,
                    "--environment",
                    ENV,
                    "--secret-source",
                    str(self.source),
                ],
                transport=transport,
                sealer=FakeSealer(),
                environ={},
            )

        self.assertEqual(code, 1)
        self.assertIn("GITHUB_TOKEN", stderr.getvalue())
        self.assertEqual(transport.calls, [])

    def test_real_transport_returns_404_response(self):
        # Regression for the production transport: a 404 must surface as an
        # HttpResponse so the create-if-missing branch runs, instead of being
        # raised as HttpStatusError. FakeTransport-only tests had hidden this.
        body = b'{"message": "Not Found"}'
        http_error = bootstrap.urllib_error.HTTPError(
            ENV_URL, 404, "Not Found", {}, io.BytesIO(body)
        )
        transport = bootstrap.UrllibHttpTransport()
        with mock.patch.object(
            bootstrap.urllib_request, "urlopen", side_effect=http_error
        ):
            response = transport.request("GET", ENV_URL, TOKEN)
        self.assertIsInstance(response, bootstrap.HttpResponse)
        self.assertEqual(response.status, 404)
        self.assertEqual(response.payload, {"message": "Not Found"})

    def test_real_transport_empty_404_body_returns_none_payload(self):
        http_error = bootstrap.urllib_error.HTTPError(
            ENV_URL, 404, "Not Found", {}, io.BytesIO(b"")
        )
        transport = bootstrap.UrllibHttpTransport()
        with mock.patch.object(
            bootstrap.urllib_request, "urlopen", side_effect=http_error
        ):
            response = transport.request("GET", ENV_URL, TOKEN)
        self.assertEqual(response.status, 404)
        self.assertIsNone(response.payload)

    def test_real_transport_network_error_raises_bootstrap_error(self):
        transport = bootstrap.UrllibHttpTransport()
        with mock.patch.object(
            bootstrap.urllib_request,
            "urlopen",
            side_effect=bootstrap.urllib_error.URLError("boom"),
        ):
            with self.assertRaises(bootstrap.BootstrapError):
                transport.request("GET", ENV_URL, TOKEN)


if __name__ == "__main__":
    unittest.main()