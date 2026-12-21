"""GitHub admin transport using the local credential helper instead of ``gh``.

The browser-facing console still never receives a token.  The backend resolves
the user's existing GitHub credential from environment variables, the local Git
credential helper (Git Credential Manager), or an existing ``gh`` login, then
uses the GitHub REST API directly.  Environment secret values are encrypted
with the repository public key (libsodium sealed box) before upload and never
enter logs, errors, or browser responses.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from .environment_sync import (
    ADMISSION_ENVIRONMENT_VARIABLE_NAMES,
    AdminAuthStatus,
    is_admission_environment_secret_name,
)
from .github_admin import (
    GhCliGitHubAdminTransport,
    GitHubAdminError,
    _HOSTNAME_RE,
    _REPOSITORY_RE,
    _validate_environment,
)


class LocalGitHubTokenProvider:
    """Resolve a GitHub token without exposing it to the browser or logs."""

    def __init__(
        self,
        hostname: str = "github.com",
        *,
        timeout: float = 10.0,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        if not isinstance(hostname, str) or _HOSTNAME_RE.fullmatch(hostname) is None:
            raise ValueError("hostname must be a safe GitHub hostname")
        self._hostname = hostname
        self._timeout = float(timeout)
        self._environ = dict(environ) if environ is not None else None
        self._cached: str | None = None

    def __repr__(self) -> str:
        return f"LocalGitHubTokenProvider(hostname={self._hostname!r})"

    def _env(self) -> dict[str, str]:
        return dict(os.environ if self._environ is None else self._environ)

    def token(self) -> str:
        if self._cached:
            return self._cached
        environment = self._env()
        for name in ("GITHUB_TOKEN", "GH_TOKEN"):
            value = environment.get(name, "").strip()
            if value:
                self._cached = value
                return value
        token = self._git_credential_token(environment)
        if not token:
            token = self._gh_auth_token(environment)
        if not token:
            raise GitHubAdminError(
                "github_auth.unavailable",
                "no local GitHub credential found; set GITHUB_TOKEN or sign in "
                "with the local Git credential helper",
            )
        self._cached = token
        return token

    def _git_credential_token(self, environment: Mapping[str, str]) -> str | None:
        env = dict(environment)
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"
        input_text = f"protocol=https\nhost={self._hostname}\n\n"
        try:
            completed = subprocess.run(
                ["git", "-c", "credential.interactive=false", "credential", "fill"],
                input=input_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                check=False,
                env=env,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if completed.returncode != 0:
            return None
        for line in (completed.stdout or "").splitlines():
            if line.startswith("password="):
                value = line.split("=", 1)[1].strip()
                if value:
                    return value
        return None

    def _gh_auth_token(self, environment: Mapping[str, str]) -> str | None:
        env = dict(environment)
        env["GH_PROMPT_DISABLED"] = "1"
        try:
            completed = subprocess.run(
                ["gh", "auth", "token", "--hostname", self._hostname],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
                check=False,
                env=env,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if completed.returncode != 0:
            return None
        value = (completed.stdout or "").strip()
        return value or None


def resolve_local_github_token(hostname: str = "github.com") -> str | None:
    try:
        return LocalGitHubTokenProvider(hostname).token()
    except GitHubAdminError:
        return None


def _parse_json(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, TypeError):
        return None


SecretSealer = Callable[[str, str], str]


class GitHubApiAdminTransport(GhCliGitHubAdminTransport):
    """GitHub environment admin transport backed by the REST API."""

    host = "github"

    def __init__(
        self,
        *,
        token_provider: LocalGitHubTokenProvider | None = None,
        secret_sealer: SecretSealer | None = None,
        hostname: str = "github.com",
        timeout: float = 30.0,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        if not isinstance(hostname, str) or _HOSTNAME_RE.fullmatch(hostname) is None:
            raise ValueError("hostname must be a safe GitHub hostname")
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
            raise ValueError("timeout must be positive")
        if secret_sealer is not None and not callable(secret_sealer):
            raise ValueError("secret_sealer must be callable")
        self._hostname = hostname
        self._timeout = float(timeout)
        self._secret_sealer = secret_sealer
        self._token_provider = token_provider or LocalGitHubTokenProvider(
            hostname, timeout=min(float(timeout), 10.0), environ=environ
        )
        self._base_url = (
            "https://api.github.com"
            if hostname == "github.com"
            else f"https://{hostname}/api/v3"
        )

    def __repr__(self) -> str:
        return f"GitHubApiAdminTransport(hostname={self._hostname!r})"

    def _api_request(
        self,
        method: str,
        endpoint: str,
        payload: Mapping[str, Any] | None = None,
    ) -> tuple[int, Any]:
        if method not in {"GET", "POST", "PUT", "DELETE", "PATCH"}:
            raise GitHubAdminError(
                "github_api.invalid_method", "unsupported GitHub API method"
            )
        if (
            not isinstance(endpoint, str)
            or not endpoint
            or any(char in endpoint for char in ("\r", "\n", "\0", " "))
        ):
            raise GitHubAdminError(
                "github_api.invalid_endpoint", "invalid GitHub API endpoint"
            )
        token = self._token_provider.token()
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "change-harness-local-console",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        data = None
        if payload is not None:
            data = json.dumps(
                payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
            ).encode("utf-8")
            headers["Content-Type"] = "application/json"
        url = f"{self._base_url}/{endpoint.lstrip('/')}"
        request = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                status = int(getattr(response, "status", response.getcode()))
                body = _parse_json(response.read())
                return status, body
        except urllib.error.HTTPError as exc:
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            return int(exc.code), _parse_json(raw)
        except (urllib.error.URLError, TimeoutError, OSError):
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API request failed for {method} {endpoint}",
            ) from None

    def auth_status(self, repository: str) -> AdminAuthStatus:
        target = self._repository_path(repository)
        try:
            status, payload = self._api_request("GET", f"repos/{target}")
        except GitHubAdminError as exc:
            if exc.code == "github_auth.unavailable":
                return AdminAuthStatus(authenticated=False, reason="not_authenticated")
            raise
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
        status, key_payload = self._api_request(
            "GET",
            f"repos/{target_repo}/environments/{target_env}/secrets/public-key",
        )
        if status != 200 or not isinstance(key_payload, Mapping):
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API could not read repository public key (HTTP {status})",
            )
        key_id = key_payload.get("key_id")
        public_key = key_payload.get("key")
        if not isinstance(key_id, str) or not isinstance(public_key, str):
            raise GitHubAdminError(
                "github_api.malformed",
                "GitHub repository public key response is malformed",
            )
        if self._secret_sealer is None:
            raise GitHubAdminError(
                "github_secret.encryption_unavailable",
                "environment secret encryption requires a configured secret sealer",
            )
        try:
            encrypted = self._secret_sealer(public_key, value)
        except Exception:
            raise GitHubAdminError(
                "github_secret.encrypt_failed",
                "environment secret could not be encrypted",
            ) from None
        status, _payload = self._api_request(
            "PUT",
            f"repos/{target_repo}/environments/{target_env}/secrets/{name}",
            payload={"encrypted_value": encrypted, "key_id": key_id},
        )
        if status not in {200, 201, 204}:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API could not set environment secret {name} (HTTP {status})",
            )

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
        existing = self.list_variable_names(repository, environment)
        if name in existing:
            status, _payload = self._api_request(
                "PATCH",
                f"repos/{target_repo}/environments/{target_env}/variables/{name}",
                payload={"name": name, "value": value},
            )
        else:
            status, _payload = self._api_request(
                "POST",
                f"repos/{target_repo}/environments/{target_env}/variables",
                payload={"name": name, "value": value},
            )
        if status not in {200, 201, 204}:
            raise GitHubAdminError(
                "github_api.failed",
                f"GitHub API could not set environment variable {name} (HTTP {status})",
            )


__all__ = [
    "GitHubApiAdminTransport",
    "LocalGitHubTokenProvider",
    "resolve_local_github_token",
]
