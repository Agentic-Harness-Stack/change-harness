"""GitHub admin transport backed by the local GitHub CLI credential.

The transport never reads or returns a token and never places secret values in
command-line arguments. Non-secret API payloads are sent over stdin with
``gh api --input -``; environment secret values are sent over stdin to
``gh secret set``. Subprocess output is captured and never echoed in errors or
reprs.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from .environment_sync import (
    ADMISSION_ENVIRONMENT_VARIABLE_NAMES,
    AdminAuthStatus,
    DeploymentBranchPolicy,
    EnvironmentState,
    is_admission_environment_secret_name,
)
from .identity import SafeIdentityError

_REPOSITORY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_ENVIRONMENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_BRANCH_RE = re.compile(r"[A-Za-z0-9._/-]{1,255}")
_HOSTNAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}")
_HTTP_STATUS_RE = re.compile(r"\bHTTP\s+(\d{3})\b")


class GitHubAdminError(SafeIdentityError):
    """A safe failure from the local GitHub admin transport."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = str(self)

    def __repr__(self) -> str:
        return f"GitHubAdminError(code={self.code!r})"


@dataclass(frozen=True)
class GhCommandResult:
    """Captured CLI output; output fields are hidden from repr."""

    returncode: int
    stdout: str = field(default="", repr=False)
    stderr: str = field(default="", repr=False)


class GhCommandRunner(Protocol):
    """Injectable command runner used by tests."""

    def run(
        self, argv: Sequence[str], *, input_text: str | None = None
    ) -> GhCommandResult:
        ...


class SubprocessGhRunner:
    """Run ``gh`` without a shell and without echoing output."""

    def __init__(
        self,
        *,
        executable: str = "gh",
        timeout: float = 30.0,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        if not isinstance(executable, str) or not executable.strip():
            raise ValueError("gh executable must be a non-empty string")
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise ValueError("gh timeout must be positive")
        self._executable = executable
        self._timeout = float(timeout)
        self._environ = dict(environ) if environ is not None else None

    def __repr__(self) -> str:
        return f"SubprocessGhRunner(executable={self._executable!r})"

    def run(
        self, argv: Sequence[str], *, input_text: str | None = None
    ) -> GhCommandResult:
        if isinstance(argv, (str, bytes)):
            raise GitHubAdminError(
                "github_cli.invalid", "GitHub CLI arguments must be a sequence"
            )
        command = [self._executable, *[str(item) for item in argv]]
        environment = dict(os.environ if self._environ is None else self._environ)
        environment["GH_PROMPT_DISABLED"] = "1"
        environment["NO_COLOR"] = "1"
        options: dict[str, Any] = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": self._timeout,
            "check": False,
            "env": environment,
        }
        if input_text is not None:
            options["input"] = input_text
        try:
            completed = subprocess.run(command, **options)
        except subprocess.TimeoutExpired:
            raise GitHubAdminError(
                "github_cli.timeout", "GitHub CLI command timed out"
            ) from None
        except OSError:
            raise GitHubAdminError(
                "github_cli.unavailable", "GitHub CLI could not be executed"
            ) from None
        return GhCommandResult(
            returncode=completed.returncode,
            stdout=completed.stdout or "",
            stderr=completed.stderr or "",
        )


def _validate_repository(repository: object) -> str:
    if not isinstance(repository, str) or _REPOSITORY_RE.fullmatch(repository) is None:
        raise GitHubAdminError(
            "github_admin.invalid_repository",
            "repository must be an owner/name path",
        )
    return repository


def _validate_environment(environment: object) -> str:
    if (
        not isinstance(environment, str)
        or _ENVIRONMENT_RE.fullmatch(environment) is None
    ):
        raise GitHubAdminError(
            "github_admin.invalid_environment",
            "environment name must be URL-safe",
        )
    return environment


def _validate_branch(branch: object) -> str:
    if (
        not isinstance(branch, str)
        or _BRANCH_RE.fullmatch(branch) is None
        or branch.startswith(("-", "/", "."))
        or branch.endswith(("/", "."))
        or ".." in branch
        or "//" in branch
    ):
        raise GitHubAdminError(
            "github_admin.invalid_branch",
            "branch must be a safe branch name",
        )
    return branch


def _parse_http_output(output: str) -> tuple[int, Any] | None:
    if not isinstance(output, str) or not output.strip():
        return None
    normalized = output.replace("\r\n", "\n").replace("\r", "\n")
    head, separator, body = normalized.partition("\n\n")
    if not separator:
        return None
    lines = head.splitlines()
    if not lines:
        return None
    parts = lines[0].split()
    if len(parts) < 2 or not parts[0].upper().startswith("HTTP/"):
        return None
    try:
        status = int(parts[1])
    except ValueError:
        return None
    if status < 100 or status > 599:
        return None
    text = body.strip()
    if not text:
        return status, None
    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        return status, None
    return status, parsed


class GhCliGitHubAdminTransport:
    """Environment admin transport using an already-authorized ``gh`` login."""

    host = "github"

    def __init__(
        self,
        *,
        runner: GhCommandRunner | None = None,
        hostname: str = "github.com",
        executable: str = "gh",
        timeout: float = 30.0,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        if (
            not isinstance(hostname, str)
            or _HOSTNAME_RE.fullmatch(hostname) is None
        ):
            raise ValueError("hostname must be a safe GitHub hostname")
        self._hostname = hostname
        self._runner = (
            runner
            if runner is not None
            else SubprocessGhRunner(
                executable=executable, timeout=timeout, environ=environ
            )
        )

    def __repr__(self) -> str:
        return f"GhCliGitHubAdminTransport(hostname={self._hostname!r})"

    def _repository_path(self, repository: object) -> str:
        target = _validate_repository(repository)
        owner, name = target.split("/", 1)
        return f"{owner}/{name}"

    def _run(
        self, argv: Sequence[str], *, input_text: str | None = None
    ) -> GhCommandResult:
        try:
            result = self._runner.run(argv, input_text=input_text)
        except GitHubAdminError:
            raise
        except Exception:
            raise GitHubAdminError(
                "github_cli.failed", "GitHub CLI command failed"
            ) from None
        if not isinstance(result, GhCommandResult):
            raise GitHubAdminError(
                "github_cli.invalid",
                "GitHub CLI runner returned an invalid result",
            )
        return result

    def _api_request(
        self,
        method: str,
        endpoint: str,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[int, Any]:
        if method not in {"GET", "POST", "PUT", "DELETE"}:
            raise GitHubAdminError(
                "github_api.invalid_method", "unsupported GitHub API method"
            )
        if not isinstance(endpoint, str) or not endpoint or any(
            char in endpoint for char in ("\r", "\n", "\0", " ")
        ):
            raise GitHubAdminError(
                "github_api.invalid_endpoint", "invalid GitHub API endpoint"
            )
        argv: list[str] = [
            "api",
            "-i",
            "-X",
            method,
            endpoint,
            "--hostname",
            self._hostname,
        ]
        input_text: str | None = None
        if payload is not None:
            input_text = json.dumps(
                payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
            )
            argv.extend(["--input", "-"])
        result = self._run(argv, input_text=input_text)
        parsed = _parse_http_output(result.stdout)
        if parsed is None and result.returncode != 0:
            match = _HTTP_STATUS_RE.search(result.stderr)
            if match is not None:
                status = int(match.group(1))
                if 100 <= status <= 599:
                    return status, None
            raise GitHubAdminError(
                "github_cli.failed",
                f"GitHub CLI request failed for {method} {endpoint}",
            )
        if parsed is None:
            raise GitHubAdminError(
                "github_api.malformed",
                f"GitHub API returned a malformed response for {method} {endpoint}",
            )
        status, body = parsed
        return status, body

    def auth_status(self, repository: str) -> AdminAuthStatus:
        auth = self._run(["auth", "status", "--hostname", self._hostname])
        if auth.returncode != 0:
            return AdminAuthStatus(authenticated=False, reason="not_authenticated")
        endpoint = f"repos/{self._repository_path(repository)}"
        status, payload = self._api_request("GET", endpoint)
        if status == 200:
            if not isinstance(payload, Mapping):
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub repository response is not a JSON object",
                )
            full_name = payload.get("full_name")
            if not isinstance(full_name, str) or _REPOSITORY_RE.fullmatch(full_name) is None:
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub repository response has no valid full_name",
                )
            return AdminAuthStatus(authenticated=True, repository=full_name)
        if status in (401, 403):
            return AdminAuthStatus(authenticated=False, reason="unauthorized")
        if status == 404:
            return AdminAuthStatus(
                authenticated=True,
                repository=None,
                reason="repository_not_found",
            )
        raise GitHubAdminError(
            "github_api.failed",
            f"GitHub API GET repository failed with HTTP {status}",
        )

    def get_environment(
        self, repository: str, environment: str
    ) -> EnvironmentState | None:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        endpoint = f"repos/{target_repo}/environments/{target_env}"
        status, payload = self._api_request("GET", endpoint)
        if status == 404:
            return None
        if status != 200:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API GET environment failed with HTTP {status}",
            )
        if not isinstance(payload, Mapping):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub environment response is not a JSON object",
            )
        policy = payload.get("deployment_branch_policy")
        protected: bool | None = None
        custom: bool | None = None
        if policy is not None:
            if not isinstance(policy, Mapping):
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub environment deployment branch policy is malformed",
                )
            raw_protected = policy.get("protected_branches")
            if isinstance(raw_protected, bool):
                protected = raw_protected
            raw_custom = policy.get("custom_branch_policies")
            if isinstance(raw_custom, bool):
                custom = raw_custom
        raw_bypass = payload.get("can_admins_bypass")
        bypass = raw_bypass if isinstance(raw_bypass, bool) else None
        try:
            return EnvironmentState(
                name=target_env,
                can_admins_bypass=bypass,
                protected_branches=protected,
                custom_branch_policies=custom,
            )
        except ValueError:
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub environment response is malformed",
            ) from None

    def configure_environment(
        self,
        repository: str,
        environment: str,
        *,
        can_admins_bypass: bool,
        protected_branches: bool,
        custom_branch_policies: bool,
    ) -> None:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        for value in (can_admins_bypass, protected_branches, custom_branch_policies):
            if not isinstance(value, bool):
                raise GitHubAdminError(
                    "github_admin.invalid_payload",
                    "environment protection values must be booleans",
                )
        endpoint = f"repos/{target_repo}/environments/{target_env}"
        status, _payload = self._api_request(
            "PUT",
            endpoint,
            payload={
                "can_admins_bypass": can_admins_bypass,
                "deployment_branch_policy": {
                    "protected_branches": protected_branches,
                    "custom_branch_policies": custom_branch_policies,
                },
            },
        )
        if status not in {200, 201, 204}:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API PUT environment failed with HTTP {status}",
            )

    def list_branch_policies(
        self, repository: str, environment: str
    ) -> tuple[DeploymentBranchPolicy, ...]:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        endpoint = (
            f"repos/{target_repo}/environments/{target_env}"
            "/deployment-branch-policies"
        )
        status, payload = self._api_request("GET", endpoint)
        if status == 404:
            return ()
        if status != 200:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API GET deployment branch policies failed with HTTP {status}",
            )
        if not isinstance(payload, Mapping):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub deployment branch policy response is not a JSON object",
            )
        raw_policies = payload.get("branch_policies")
        if not isinstance(raw_policies, list):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub deployment branch policy response is missing branch_policies",
            )
        total_count = payload.get("total_count")
        if isinstance(total_count, int) and not isinstance(total_count, bool):
            if total_count > len(raw_policies):
                raise GitHubAdminError(
                    "github_api.paginated",
                    "GitHub deployment branch policy list is paginated; refusing a partial read",
                )
        policies: list[DeploymentBranchPolicy] = []
        for item in raw_policies:
            if not isinstance(item, Mapping):
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub deployment branch policy entry is malformed",
                )
            policy_id = item.get("id")
            name = item.get("name")
            entry_type = item.get("type")
            if (
                isinstance(policy_id, bool)
                or not isinstance(policy_id, int)
                or not isinstance(name, str)
                or not isinstance(entry_type, str)
            ):
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub deployment branch policy entry is malformed",
                )
            try:
                policies.append(
                    DeploymentBranchPolicy(id=policy_id, name=name, type=entry_type)
                )
            except ValueError:
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub deployment branch policy entry is malformed",
                ) from None
        return tuple(policies)

    def add_branch_policy(
        self, repository: str, environment: str, branch: str
    ) -> None:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        target_branch = _validate_branch(branch)
        endpoint = (
            f"repos/{target_repo}/environments/{target_env}"
            "/deployment-branch-policies"
        )
        status, _payload = self._api_request(
            "POST",
            endpoint,
            payload={"name": target_branch, "type": "branch"},
        )
        if status not in {200, 201, 204}:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API POST deployment branch policy failed with HTTP {status}",
            )

    def delete_branch_policy(
        self, repository: str, environment: str, policy_id: int
    ) -> None:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        if isinstance(policy_id, bool) or not isinstance(policy_id, int) or policy_id <= 0:
            raise GitHubAdminError(
                "github_admin.invalid_policy_id",
                "deployment branch policy id must be a positive integer",
            )
        endpoint = (
            f"repos/{target_repo}/environments/{target_env}"
            f"/deployment-branch-policies/{policy_id}"
        )
        status, _payload = self._api_request("DELETE", endpoint)
        if status not in {200, 204, 404}:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API DELETE deployment branch policy failed with HTTP {status}",
            )

    def list_secret_names(
        self, repository: str, environment: str
    ) -> frozenset[str]:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        endpoint = f"repos/{target_repo}/environments/{target_env}/secrets"
        status, payload = self._api_request("GET", endpoint)
        if status == 404:
            return frozenset()
        if status != 200:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API GET environment secrets failed with HTTP {status}",
            )
        if not isinstance(payload, Mapping):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub environment secrets response is not a JSON object",
            )
        raw_secrets = payload.get("secrets")
        if not isinstance(raw_secrets, list):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub environment secrets response is missing secrets",
            )
        total_count = payload.get("total_count")
        if isinstance(total_count, int) and not isinstance(total_count, bool):
            if total_count > len(raw_secrets):
                raise GitHubAdminError(
                    "github_api.paginated",
                    "GitHub environment secret list is paginated; refusing a partial read",
                )
        names: set[str] = set()
        for item in raw_secrets:
            if not isinstance(item, Mapping):
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub environment secret entry is malformed",
                )
            name = item.get("name")
            if not isinstance(name, str) or not name:
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub environment secret entry is malformed",
                )
            names.add(name)
        return frozenset(names)

    def set_environment_secret(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        if not is_admission_environment_secret_name(name):
            raise GitHubAdminError(
                "github_secret.invalid_name",
                "environment secret name is not an admission secret",
            )
        if not isinstance(value, str) or not value.strip():
            raise GitHubAdminError(
                "github_secret.invalid_value",
                "environment secret value must be non-empty",
            )
        if "\0" in value:
            raise GitHubAdminError(
                "github_secret.invalid_value",
                "environment secret value must not contain NUL",
            )
        argv = [
            "secret",
            "set",
            name,
            "--env",
            target_env,
            "--repo",
            target_repo,
        ]
        result = self._run(argv, input_text=value)
        if result.returncode != 0:
            raise GitHubAdminError(
                "github_cli.failed",
                f"GitHub CLI could not set environment secret {name}",
            )


    def list_variable_names(
        self, repository: str, environment: str
    ) -> frozenset[str]:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        endpoint = f"repos/{target_repo}/environments/{target_env}/variables"
        status, payload = self._api_request("GET", endpoint)
        if status == 404:
            return frozenset()
        if status != 200:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API GET environment variables failed with HTTP {status}",
            )
        if not isinstance(payload, Mapping):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub environment variables response is not a JSON object",
            )
        raw_variables = payload.get("variables")
        if not isinstance(raw_variables, list):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub environment variables response is missing variables",
            )
        total_count = payload.get("total_count")
        if isinstance(total_count, int) and not isinstance(total_count, bool):
            if total_count > len(raw_variables):
                raise GitHubAdminError(
                    "github_api.paginated",
                    "GitHub environment variable list is paginated; refusing a partial read",
                )
        names: set[str] = set()
        for item in raw_variables:
            if not isinstance(item, Mapping):
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub environment variable entry is malformed",
                )
            name = item.get("name")
            if not isinstance(name, str) or not name:
                raise GitHubAdminError(
                    "github_api.malformed",
                    "GitHub environment variable entry is malformed",
                )
            names.add(name)
        return frozenset(names)

    def list_environment_variable_names(
        self, repository: str, environment: str
    ) -> frozenset[str]:
        return self.list_variable_names(repository, environment)

    def set_environment_variable(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        target_repo = self._repository_path(repository)
        target_env = _validate_environment(environment)
        if name not in ADMISSION_ENVIRONMENT_VARIABLE_NAMES:
            raise GitHubAdminError(
                "github_variable.invalid_name",
                "environment variable name is not allowed",
            )
        if (
            not isinstance(value, str)
            or not value.strip()
            or any(char in value for char in "\r\n\0")
            or len(value) > 512
        ):
            raise GitHubAdminError(
                "github_variable.invalid_value",
                "environment variable value must be a safe non-empty string",
            )
        argv = [
            "variable",
            "set",
            name,
            "--env",
            target_env,
            "--repo",
            target_repo,
        ]
        result = self._run(argv, input_text=value)
        if result.returncode != 0:
            raise GitHubAdminError(
                "github_cli.failed",
                f"GitHub CLI could not set environment variable {name}",
            )


__all__ = [
    "GhCliGitHubAdminTransport",
    "GhCommandResult",
    "GhCommandRunner",
    "GitHubAdminError",
    "SubprocessGhRunner",
]
