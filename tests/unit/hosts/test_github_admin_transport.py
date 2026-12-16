from __future__ import annotations

import json
import unittest
from collections.abc import Callable, Sequence

from change_harness.hosts.environment_sync import (
    ADMISSION_SECRET_NAMES,
    AdminAuthStatus,
    DeploymentBranchPolicy,
    EnvironmentState,
)
from change_harness.hosts.github_admin import (
    GhCliGitHubAdminTransport,
    GhCommandResult,
    GitHubAdminError,
)

REPOSITORY = "acme/demo"
ENVIRONMENT = "admission"
MARKER = "GITHUB-ADMIN-SECRET-MARKER"
PEM = (
    "-----BEGIN RSA PRIVATE KEY-----\n"
    f"{MARKER}\n"
    "-----END RSA PRIVATE KEY-----"
)


def http_response(
    status: int, payload: object = None, *, body_text: str | None = None
) -> str:
    body = body_text if body_text is not None else (
        json.dumps(payload, sort_keys=True) if payload is not None else ""
    )
    return f"HTTP/2.0 {status} OK\r\ncontent-type: application/json\r\n\r\n{body}"


class FakeGhRunner:
    def __init__(
        self,
        handler: Callable[[list[str], str | None], GhCommandResult] | None = None,
    ) -> None:
        self.handler = handler
        self.responses: list[GhCommandResult] = []
        self.calls: list[tuple[list[str], str | None]] = []

    def queue(
        self, returncode: int = 0, stdout: str = "", stderr: str = ""
    ) -> None:
        self.responses.append(GhCommandResult(returncode, stdout, stderr))

    def run(
        self, argv: Sequence[str], *, input_text: str | None = None
    ) -> GhCommandResult:
        args = list(argv)
        self.calls.append((args, input_text))
        if self.handler is not None:
            return self.handler(args, input_text)
        if self.responses:
            return self.responses.pop(0)
        return GhCommandResult(0)

    def __repr__(self) -> str:
        return f"FakeGhRunner(calls={len(self.calls)})"


def transport_for(runner: FakeGhRunner) -> GhCliGitHubAdminTransport:
    return GhCliGitHubAdminTransport(runner=runner, hostname="github.com")


class GhCliSecretTests(unittest.TestCase):
    def test_set_secret_uses_stdin_not_argv(self) -> None:
        runner = FakeGhRunner()
        runner.queue(0, stdout=f"set {MARKER}")
        transport = transport_for(runner)
        transport.set_environment_secret(
            REPOSITORY,
            ENVIRONMENT,
            "CHANGE_HARNESS_APP_PRIVATE_KEY",
            PEM,
        )
        self.assertEqual(len(runner.calls), 1)
        argv, input_text = runner.calls[0]
        self.assertEqual(
            argv,
            [
                "secret",
                "set",
                "CHANGE_HARNESS_APP_PRIVATE_KEY",
                "--env",
                ENVIRONMENT,
                "--repo",
                REPOSITORY,
            ],
        )
        self.assertNotIn(MARKER, " ".join(argv))
        self.assertNotIn("PRIVATE KEY", " ".join(argv))
        self.assertEqual(input_text, PEM)
        self.assertNotIn("--body", argv)
        self.assertNotIn(MARKER, repr(transport))
        self.assertNotIn(MARKER, repr(runner))

    def test_set_secret_failure_redacts_value_and_cli_output(self) -> None:
        runner = FakeGhRunner()
        runner.queue(
            1,
            stdout=f"stdout {MARKER} {PEM}",
            stderr=f"stderr {MARKER} {PEM}",
        )
        transport = transport_for(runner)
        with self.assertRaises(GitHubAdminError) as ctx:
            transport.set_environment_secret(
                REPOSITORY,
                ENVIRONMENT,
                "CHANGE_HARNESS_APP_PRIVATE_KEY",
                PEM,
            )
        self.assertEqual(ctx.exception.code, "github_cli.failed")
        message = str(ctx.exception)
        self.assertNotIn(MARKER, message)
        self.assertNotIn(MARKER, repr(ctx.exception))
        self.assertIn("CHANGE_HARNESS_APP_PRIVATE_KEY", message)

    def test_set_secret_rejects_unknown_name_and_empty_value(self) -> None:
        runner = FakeGhRunner()
        transport = transport_for(runner)
        with self.assertRaises(GitHubAdminError) as name_error:
            transport.set_environment_secret(
                REPOSITORY, ENVIRONMENT, "NOT_ALLOWED", "value"
            )
        self.assertEqual(name_error.exception.code, "github_secret.invalid_name")
        with self.assertRaises(GitHubAdminError) as value_error:
            transport.set_environment_secret(
                REPOSITORY, ENVIRONMENT, "CHANGE_HARNESS_APP_ID", "   "
            )
        self.assertEqual(value_error.exception.code, "github_secret.invalid_value")
        self.assertEqual(runner.calls, [])

    def test_all_ten_admission_names_are_allowlisted(self) -> None:
        for name in ADMISSION_SECRET_NAMES:
            runner = FakeGhRunner()
            runner.queue(0)
            transport_for(runner).set_environment_secret(
                REPOSITORY, ENVIRONMENT, name, "value"
            )
            self.assertEqual(runner.calls[0][0][2], name)


class GhCliAuthAndRepositoryTests(unittest.TestCase):
    def test_auth_status_uses_existing_login_without_returning_token(self) -> None:
        def handler(argv: list[str], input_text: str | None) -> GhCommandResult:
            if argv[:2] == ["auth", "status"]:
                return GhCommandResult(0, stdout=f"logged in token-like {MARKER}", stderr="")
            if argv[:3] == ["api", "-i", "-X"] and argv[4] == "repos/acme/demo":
                return GhCommandResult(
                    0,
                    stdout=http_response(200, {"full_name": "acme/demo"}),
                    stderr="",
                )
            return GhCommandResult(1)

        runner = FakeGhRunner(handler)
        result = transport_for(runner).auth_status(REPOSITORY)
        self.assertEqual(
            result, AdminAuthStatus(authenticated=True, repository=REPOSITORY)
        )
        self.assertNotIn(MARKER, repr(result))
        self.assertNotIn("token", [arg.lower() for call in runner.calls for arg in call[0]])
        self.assertFalse(
            any(
                argv[:2] == ["auth", "token"] for argv, _input in runner.calls
            )
        )
        api_call = runner.calls[1][0]
        self.assertIn("repos/acme/demo", api_call)
        self.assertNotIn(MARKER, " ".join(api_call))

    def test_auth_status_not_authenticated_when_gh_auth_fails(self) -> None:
        runner = FakeGhRunner()
        runner.queue(1, stderr=f"not logged in {MARKER}")
        result = transport_for(runner).auth_status(REPOSITORY)
        self.assertEqual(
            result,
            AdminAuthStatus(authenticated=False, reason="not_authenticated"),
        )
        self.assertEqual(len(runner.calls), 1)
        self.assertNotIn(MARKER, repr(result))

    def test_auth_status_maps_unauthorized_not_found_and_mismatch(self) -> None:
        runner = FakeGhRunner()
        runner.queue(0)
        runner.queue(0, stdout=http_response(401, {"message": "bad credentials"}))
        self.assertFalse(transport_for(runner).auth_status(REPOSITORY).authenticated)

        runner = FakeGhRunner()
        runner.queue(0)
        runner.queue(0, stdout=http_response(404, {"message": "not found"}))
        status = transport_for(runner).auth_status(REPOSITORY)
        self.assertTrue(status.authenticated)
        self.assertIsNone(status.repository)
        self.assertEqual(status.reason, "repository_not_found")

        runner = FakeGhRunner()
        runner.queue(0)
        runner.queue(0, stdout=http_response(200, {"full_name": "other/repo"}))
        status = transport_for(runner).auth_status(REPOSITORY)
        self.assertEqual(status.repository, "other/repo")


class GhCliEnvironmentTests(unittest.TestCase):
    def test_get_environment_parses_policy_and_returns_none_on_404(self) -> None:
        runner = FakeGhRunner()
        runner.queue(
            0,
            stdout=http_response(
                200,
                {
                    "can_admins_bypass": False,
                    "deployment_branch_policy": {
                        "protected_branches": False,
                        "custom_branch_policies": True,
                    },
                },
            ),
        )
        state = transport_for(runner).get_environment(REPOSITORY, ENVIRONMENT)
        self.assertEqual(
            state,
            EnvironmentState(
                name=ENVIRONMENT,
                can_admins_bypass=False,
                protected_branches=False,
                custom_branch_policies=True,
            ),
        )
        runner = FakeGhRunner()
        runner.queue(1, stdout=http_response(404, {"message": "not found"}))
        self.assertIsNone(
            transport_for(runner).get_environment(REPOSITORY, ENVIRONMENT)
        )

    def test_configure_environment_puts_non_secret_json_via_stdin(self) -> None:
        runner = FakeGhRunner()
        runner.queue(0, stdout=http_response(200, {"name": ENVIRONMENT}))
        transport_for(runner).configure_environment(
            REPOSITORY,
            ENVIRONMENT,
            can_admins_bypass=False,
            protected_branches=False,
            custom_branch_policies=True,
        )
        argv, input_text = runner.calls[0]
        self.assertEqual(
            argv,
            [
                "api",
                "-i",
                "-X",
                "PUT",
                "repos/acme/demo/environments/admission",
                "--hostname",
                "github.com",
                "--input",
                "-",
            ],
        )
        self.assertEqual(
            json.loads(input_text or ""),
            {
                "can_admins_bypass": False,
                "deployment_branch_policy": {
                    "protected_branches": False,
                    "custom_branch_policies": True,
                },
            },
        )

    def test_branch_policy_list_add_and_delete(self) -> None:
        runner = FakeGhRunner()
        runner.queue(
            0,
            stdout=http_response(
                200,
                {
                    "total_count": 2,
                    "branch_policies": [
                        {"id": 7, "name": "develop", "type": "branch"},
                        {"id": 8, "name": "main", "type": "tag"},
                    ],
                },
            ),
        )
        policies = transport_for(runner).list_branch_policies(
            REPOSITORY, ENVIRONMENT
        )
        self.assertEqual(
            policies,
            (
                DeploymentBranchPolicy(id=7, name="develop", type="branch"),
                DeploymentBranchPolicy(id=8, name="main", type="tag"),
            ),
        )

        runner = FakeGhRunner()
        runner.queue(0, stdout=http_response(201, {"id": 9, "name": "main"}))
        transport_for(runner).add_branch_policy(REPOSITORY, ENVIRONMENT, "main")
        argv, input_text = runner.calls[0]
        self.assertEqual(argv[3], "POST")
        self.assertEqual(
            argv[4],
            "repos/acme/demo/environments/admission/deployment-branch-policies",
        )
        self.assertEqual(json.loads(input_text or ""), {"name": "main", "type": "branch"})

        runner = FakeGhRunner()
        runner.queue(0, stdout=http_response(204))
        transport_for(runner).delete_branch_policy(REPOSITORY, ENVIRONMENT, 7)
        argv, input_text = runner.calls[0]
        self.assertEqual(argv[3], "DELETE")
        self.assertEqual(
            argv[4],
            "repos/acme/demo/environments/admission/deployment-branch-policies/7",
        )
        self.assertIsNone(input_text)

    def test_list_secret_names_returns_names_only_and_refuses_pagination(self) -> None:
        runner = FakeGhRunner()
        runner.queue(
            0,
            stdout=http_response(
                200,
                {
                    "total_count": 2,
                    "secrets": [
                        {"name": "CHANGE_HARNESS_APP_ID"},
                        {"name": "CHANGE_HARNESS_APP_PRIVATE_KEY"},
                    ],
                },
            ),
        )
        names = transport_for(runner).list_secret_names(REPOSITORY, ENVIRONMENT)
        self.assertEqual(
            names,
            frozenset(
                {"CHANGE_HARNESS_APP_ID", "CHANGE_HARNESS_APP_PRIVATE_KEY"}
            ),
        )
        runner = FakeGhRunner()
        runner.queue(
            0,
            stdout=http_response(
                200,
                {
                    "total_count": 3,
                    "secrets": [{"name": "CHANGE_HARNESS_APP_ID"}],
                },
            ),
        )
        with self.assertRaises(GitHubAdminError) as ctx:
            transport_for(runner).list_secret_names(REPOSITORY, ENVIRONMENT)
        self.assertEqual(ctx.exception.code, "github_api.paginated")

    def test_api_failure_and_malformed_responses_do_not_leak_body(self) -> None:
        runner = FakeGhRunner()
        runner.queue(
            1,
            stdout=http_response(500, body_text=json.dumps({"message": MARKER})),
        )
        with self.assertRaises(GitHubAdminError) as ctx:
            transport_for(runner).get_environment(REPOSITORY, ENVIRONMENT)
        self.assertEqual(ctx.exception.code, "github_api.failed")
        self.assertNotIn(MARKER, str(ctx.exception))
        self.assertNotIn(MARKER, repr(ctx.exception))

        runner = FakeGhRunner()
        runner.queue(0, stdout=f"not-an-http-response {MARKER}")
        with self.assertRaises(GitHubAdminError) as malformed:
            transport_for(runner).get_environment(REPOSITORY, ENVIRONMENT)
        self.assertEqual(malformed.exception.code, "github_api.malformed")
        self.assertNotIn(MARKER, str(malformed.exception))

    def test_cli_and_runner_failures_are_redacted(self) -> None:
        runner = FakeGhRunner()
        runner.queue(1, stdout=f"stdout {MARKER}", stderr=f"stderr {MARKER}")
        with self.assertRaises(GitHubAdminError) as ctx:
            transport_for(runner).list_branch_policies(REPOSITORY, ENVIRONMENT)
        self.assertEqual(ctx.exception.code, "github_cli.failed")
        self.assertNotIn(MARKER, str(ctx.exception))
        self.assertNotIn(MARKER, repr(ctx.exception))

        class FailingRunner(FakeGhRunner):
            def run(
                self, argv: Sequence[str], *, input_text: str | None = None
            ) -> GhCommandResult:
                raise RuntimeError(f"runner exploded {MARKER}")

        with self.assertRaises(GitHubAdminError) as runner_error:
            transport_for(FailingRunner()).get_environment(REPOSITORY, ENVIRONMENT)
        self.assertEqual(runner_error.exception.code, "github_cli.failed")
        self.assertNotIn(MARKER, str(runner_error.exception))
        self.assertNotIn(MARKER, repr(runner_error.exception))

    def test_repr_hides_captured_output(self) -> None:
        result = GhCommandResult(
            1, stdout=f"stdout {MARKER}", stderr=f"stderr {MARKER}"
        )
        self.assertNotIn(MARKER, repr(result))


if __name__ == "__main__":
    unittest.main()
