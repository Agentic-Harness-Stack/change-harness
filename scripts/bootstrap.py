"""One-command bootstrap for the privileged GitHub environment and secrets.

The script creates the `admission` environment when it is missing, preserves
existing reviewer and wait-timer settings, reconciles only custom deployment
branch policies to `main`, uploads the known CHANGE_HARNESS_* environment
secrets, and optionally removes the matching repository-scoped secrets after
every environment upload and name verification succeeds and the workflow
boundary guard passes.

The `--delete-only` mode handles the final migration step without re-uploading:
it runs the workflow boundary guard, verifies that the environment already holds
every required secret name, deletes the matching repository secrets, and
re-reads them. It never scans or reads a secret source, never prompts, never
uploads, and requires `--confirm-environment-live`.

Secret values are read from one file per secret, an interactive getpass prompt,
or are sealed for GitHub with PyNaCl. Values are never printed and never added
to ordinary reports; only secret names and actions are emitted.

A live run prompts only on a TTY. Existing environments are reconciled without
overwriting reviewer or wait-timer settings. After writes, secret names are
re-read and verified. Only an HTTPS API base is accepted.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

DEFAULT_API_BASE = "https://api.github.com"

# This is an explicit allowlist. Names are bound one-to-one to source file
# names below; never derive a secret name from arbitrary input.
SECRET_NAMES: tuple[str, ...] = (
    "CHANGE_HARNESS_APP_ID",
    "CHANGE_HARNESS_INSTALLATION_ID",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_EVIDENCE_KEY",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD",
    "CHANGE_HARNESS_PERMIT_KEY",
    "CHANGE_HARNESS_PERMIT_PASSWORD",
    "CHANGE_HARNESS_MERGER_APP_ID",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
)
_SECRET_NAME_SET = frozenset(SECRET_NAMES)

REQUIRED_BRANCH = "main"
NACL_INSTALL_GUIDANCE = "PyNaCl is required to upload secrets; install it with `pip install pynacl`."

_REPOSITORY_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_ENVIRONMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_ENV_VAR_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class BootstrapError(RuntimeError):
    """A bootstrap failure whose message is safe to show."""


class HttpStatusError(BootstrapError):
    """GitHub returned a non-success status without exposing response bodies."""

    def __init__(self, method: str, url: str, status: int) -> None:
        super().__init__(f"GitHub API {method} {url} failed with status {status}")
        self.method = method
        self.url = url
        self.status = status


@dataclass(frozen=True)
class HttpResponse:
    status: int
    payload: Mapping[str, Any] | None = None


class HttpTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: Mapping[str, Any] | None = None,
    ) -> HttpResponse:
        ...


class SecretSealer(Protocol):
    def seal(self, public_key: str, value: str) -> str:
        ...


class UrllibHttpTransport:
    """Small production transport using urllib and JSON only."""

    def __init__(self, timeout: float = 30.0) -> None:
        self._timeout = timeout

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: Mapping[str, Any] | None = None,
    ) -> HttpResponse:
        data = None
        if payload is not None:
            data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "change-harness-bootstrap",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        http_request = urllib_request.Request(
            url, data=data, headers=headers, method=method
        )
        try:
            with urllib_request.urlopen(http_request, timeout=self._timeout) as response:
                body = response.read()
                status = response.status
        except urllib_error.HTTPError as exc:
            # An HTTPError is a real HTTP response carrying a status code and
            # body (notably 404 for a missing environment). Return it so the
            # create-if-missing logic and _expect can decide by status; only a
            # transport-level failure is raised below. Mirrors the production
            # transport in github_settings.py and the FakeTransport in tests.
            status = exc.code
            body = exc.read()
            exc.close()
        except (urllib_error.URLError, TimeoutError, OSError):
            # Do not include the request payload or token in the error.
            raise BootstrapError(f"network error for {method} {url}") from None
        decoded: Mapping[str, Any] | None = None
        if body:
            try:
                raw = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise BootstrapError(
                    f"GitHub API {method} {url} returned invalid JSON"
                ) from None
            if not isinstance(raw, Mapping):
                raise BootstrapError(
                    f"GitHub API {method} {url} did not return a JSON object"
                )
            decoded = raw
        return HttpResponse(status=status, payload=decoded)


class NaclSealer:
    """PyNaCl-backed libsodium sealed box; imported only for real uploads."""

    def __init__(self) -> None:
        try:
            from nacl.public import PublicKey, SealedBox
        except ImportError:
            raise BootstrapError(NACL_INSTALL_GUIDANCE) from None
        self._public_key = PublicKey
        self._sealed_box = SealedBox

    def seal(self, public_key: str, value: str) -> str:
        try:
            raw_key = base64.b64decode(public_key, validate=True)
            sealed = self._sealed_box(self._public_key(raw_key)).encrypt(
                value.encode("utf-8")
            )
            return base64.b64encode(sealed).decode("ascii")
        except Exception:
            # Never chain or echo an exception that could carry plaintext.
            raise BootstrapError("failed to seal a secret for upload") from None


@dataclass(frozen=True)
class BootstrapOptions:
    repository: str
    environment: str
    secret_source: Path | None = None
    dry_run: bool = False
    delete_repo_secrets: bool = False
    delete_only: bool = False
    confirm_environment_live: bool = False
    token_env: str = "GITHUB_TOKEN"
    api_base: str = DEFAULT_API_BASE


def _stdin_is_tty() -> bool:
    isatty = getattr(sys.stdin, "isatty", None)
    if isatty is None:
        return False
    try:
        return bool(isatty())
    except Exception:
        return False


def _getpass_prompt(message: str) -> str:
    if not _stdin_is_tty():
        raise BootstrapError(
            "interactive secret prompts require a TTY; provide a secret file for every name"
        )
    return getpass.getpass(message)


def _validated_repository(repository: str) -> str:
    segments = repository.split("/")
    if len(segments) < 2 or any(
        not segment or _REPOSITORY_SEGMENT.fullmatch(segment) is None
        for segment in segments
    ):
        raise BootstrapError("repository must be an owner/name path")
    return repository


def _validated_environment(environment: str) -> str:
    if _ENVIRONMENT_NAME.fullmatch(environment) is None:
        raise BootstrapError("environment must be a non-empty URL-safe name")
    return environment


def _validated_token_env(name: str) -> str:
    if _ENV_VAR_NAME.fullmatch(name) is None:
        raise BootstrapError("token environment variable name is invalid")
    return name


def _validated_api_base(api_base: str) -> str:
    base = api_base.rstrip("/")
    parts = urllib_parse.urlsplit(base)
    if parts.scheme != "https" or not parts.netloc:
        raise BootstrapError("api base must be an absolute HTTPS URL")
    if parts.username is not None or parts.password is not None:
        raise BootstrapError("api base must not include credentials")
    if parts.query or parts.fragment:
        raise BootstrapError("api base must not include a query or fragment")
    return base


def _repository_path(repository: str) -> str:
    return "/".join(
        urllib_parse.quote(segment, safe="") for segment in repository.split("/")
    )


def _quote_environment(environment: str) -> str:
    return urllib_parse.quote(environment, safe="")


def _scan_secret_source(source: Path) -> dict[str, Path]:
    if not source.is_dir():
        raise BootstrapError(f"secret source is not a directory: {source}")
    try:
        entries = sorted(source.iterdir(), key=lambda entry: entry.name)
    except OSError:
        raise BootstrapError(f"cannot read secret source directory: {source}") from None
    unknown = [entry.name for entry in entries if entry.name not in _SECRET_NAME_SET]
    if unknown:
        raise BootstrapError("unknown secret source entry: " + ", ".join(unknown))
    files: dict[str, Path] = {}
    for name in SECRET_NAMES:
        candidate = source / name
        if candidate.is_symlink():
            raise BootstrapError(f"secret source entry must not be a symlink: {name}")
        if candidate.exists():
            if not candidate.is_file():
                raise BootstrapError(f"secret source entry is not a file: {name}")
            files[name] = candidate
    return files


def _read_secret_file(path: Path, secret_name: str) -> str:
    if path.is_symlink():
        raise BootstrapError(f"secret source entry must not be a symlink: {secret_name}")
    try:
        value = path.read_text(encoding="utf-8").rstrip("\r\n")
    except (OSError, UnicodeDecodeError):
        raise BootstrapError(f"cannot read secret file: {secret_name}") from None
    return value


def _prompt_secret(secret_name: str, prompter: Callable[[str], str]) -> str:
    try:
        value = prompter(f"Enter {secret_name} (input hidden): ")
    except BootstrapError:
        raise
    except (EOFError, KeyboardInterrupt):
        raise BootstrapError(f"no value provided for secret: {secret_name}") from None
    except Exception:
        raise BootstrapError(f"failed to read value for secret: {secret_name}") from None
    if not isinstance(value, str):
        raise BootstrapError(f"invalid value provided for secret: {secret_name}")
    return value


def _secret_names(payload: Mapping[str, Any]) -> set[str]:
    entries = payload.get("secrets")
    if not isinstance(entries, list):
        raise BootstrapError("unexpected secret list response")
    total = payload.get("total_count")
    if isinstance(total, int) and not isinstance(total, bool) and total > len(entries):
        raise BootstrapError("secret list response is paginated; refusing to verify names")
    names: set[str] = set()
    for entry in entries:
        if not isinstance(entry, Mapping) or not isinstance(entry.get("name"), str):
            raise BootstrapError("unexpected secret list entry")
        names.add(entry["name"])
    return names


def _require_nonempty(secret_name: str, value: str) -> str:
    if not value or not value.strip():
        raise BootstrapError(
            f"empty value for secret: {secret_name}; provide a non-empty file or prompt value"
        )
    return value


WORKFLOW_GUARD_TIMEOUT_SECONDS = 120


def _workflow_guard_detail(returncode: int, stdout: str, stderr: str) -> str:
    for line in (stdout + "\n" + stderr).splitlines():
        stripped = line.strip()
        if stripped.startswith("FAIL"):
            return stripped[:240]
    return f"exit status {returncode}"


def run_workflow_boundary_guard(environment: str, root: Path | None = None) -> None:
    """Run the repository workflow-boundary guard and fail closed on non-zero.

    The guard is read-only. A failing, missing, or unrunnable guard refuses
    repository secret deletion; it never deletes a secret on its own.
    """
    repository_root = Path(__file__).resolve().parents[1] if root is None else root
    script = repository_root / "scripts" / "check_workflow_boundaries.py"
    if not script.is_file():
        raise BootstrapError(
            "workflow boundary guard script is missing; refusing to delete repository secrets"
        )
    command = [
        sys.executable,
        str(script),
        "--root",
        str(repository_root),
        "--environment",
        environment,
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=WORKFLOW_GUARD_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise BootstrapError(
            "workflow boundary guard timed out; refusing to delete repository secrets"
        ) from None
    except OSError:
        raise BootstrapError(
            "workflow boundary guard could not run; refusing to delete repository secrets"
        ) from None
    if completed.returncode != 0:
        detail = _workflow_guard_detail(
            completed.returncode, completed.stdout or "", completed.stderr or ""
        )
        raise BootstrapError(
            "workflow boundary guard failed; refusing to delete repository secrets"
            + (f": {detail}" if detail else "")
        )


def _collect_secret_values(
    files: Mapping[str, Path], prompter: Callable[[str], str]
) -> dict[str, str]:
    values: dict[str, str] = {}
    for name in SECRET_NAMES:
        path = files.get(name)
        if path is None:
            value = _prompt_secret(name, prompter)
        else:
            value = _read_secret_file(path, name)
        values[name] = _require_nonempty(name, value)
    return values


class Bootstrap:
    def __init__(
        self,
        options: BootstrapOptions,
        transport: HttpTransport,
        *,
        sealer: SecretSealer | None = None,
        prompter: Callable[[str], str] | None = None,
        workflow_guard: Callable[[], None] | None = None,
        output: Callable[[str], None] | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self._options = options
        self._transport = transport
        self._sealer = sealer
        self._prompter = prompter if prompter is not None else _getpass_prompt
        self._workflow_guard = workflow_guard
        self._output = output if output is not None else print
        self._environ = environ if environ is not None else os.environ

    def run(self) -> None:
        repository = _validated_repository(self._options.repository)
        environment = _validated_environment(self._options.environment)
        token_env = _validated_token_env(self._options.token_env)
        api_base = _validated_api_base(self._options.api_base)
        if self._options.delete_only:
            if not self._options.confirm_environment_live:
                raise BootstrapError(
                    "--delete-only requires --confirm-environment-live"
                )
            if self._options.dry_run:
                raise BootstrapError(
                    "--delete-only cannot be combined with --dry-run"
                )
            if self._options.secret_source is not None:
                raise BootstrapError(
                    "--delete-only cannot be combined with --secret-source; "
                    "delete-only never reads or uploads secret values"
                )
            token = self._token(token_env)
            self._delete_only(api_base, repository, environment, token)
            return

        if (
            self._options.delete_repo_secrets
            and not self._options.dry_run
            and not self._options.confirm_environment_live
        ):
            raise BootstrapError(
                "--delete-repo-secrets requires --confirm-environment-live for a live run"
            )
        if self._options.secret_source is None:
            raise BootstrapError(
                "--secret-source is required unless --delete-only is set"
            )
        files = _scan_secret_source(self._options.secret_source)

        if self._options.dry_run:
            self._dry_run(repository, environment, files)
            return

        token = self._token(token_env)
        sealer = self._sealer if self._sealer is not None else NaclSealer()
        values = _collect_secret_values(files, self._prompter)

        environment_url = (
            f"{api_base}/repos/{_repository_path(repository)}"
            f"/environments/{_quote_environment(environment)}"
        )
        self._ensure_environment(environment_url, token)
        self._ensure_main_branch_policy(environment_url, token)
        self._upload_environment_secrets(environment_url, token, values, sealer)
        self._verify_environment_secrets(environment_url, token)
        if self._options.delete_repo_secrets:
            self._require_workflow_guard(environment)
            self._delete_repository_secrets(api_base, repository, token)
            self._verify_repository_secrets(api_base, repository, token)

    def _token(self, token_env: str) -> str:
        token = self._environ.get(token_env, "")
        if not isinstance(token, str) or not token.strip():
            raise BootstrapError(
                f"missing GitHub token: set environment variable {token_env}"
            )
        if "\r" in token or "\n" in token:
            raise BootstrapError("GitHub token contains an invalid newline")
        return token

    def _dry_run(
        self,
        repository: str,
        environment: str,
        files: Mapping[str, Path],
    ) -> None:
        self._emit(
            f"dry-run: would create environment {repository} {environment} if missing "
            "and preserve existing protection rules"
        )
        self._emit(
            f"dry-run: would restrict {environment} deployment branch policy to {REQUIRED_BRANCH}"
        )
        for name in SECRET_NAMES:
            path = files.get(name)
            if path is None:
                self._emit(f"dry-run: would prompt for environment secret {name}")
            else:
                try:
                    size = path.stat().st_size
                except OSError:
                    raise BootstrapError(f"cannot stat secret file: {name}") from None
                if size == 0:
                    # Metadata-only check: dry-run never opens the file.
                    _require_nonempty(name, "")
                self._emit(f"dry-run: would upload environment secret {name}")
        if self._options.delete_repo_secrets:
            self._emit(
                "dry-run: would run the workflow boundary guard before deleting "
                "repository secrets"
            )
            for name in SECRET_NAMES:
                self._emit(f"dry-run: would delete repository secret {name}")
        self._emit("dry-run: no network writes performed")

    def _request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: Mapping[str, Any] | None = None,
    ) -> HttpResponse:
        response = self._transport.request(method, url, token, payload)
        if not isinstance(response, HttpResponse):
            raise BootstrapError(
                f"transport returned an invalid response for {method} {url}"
            )
        return response

    @staticmethod
    def _expect(
        response: HttpResponse,
        method: str,
        url: str,
        allowed: frozenset[int],
    ) -> HttpResponse:
        if response.status not in allowed:
            raise HttpStatusError(method, url, response.status)
        return response

    def _environment_payload(self) -> dict[str, Any]:
        # On private repositories the wait-timer, self-review and reviewer
        # protection rules are gated by the billing plan; the API rejects
        # them (even wait_timer=0 and reviewers=[]) with a 422. They are not
        # needed for admission control, so configure only the admin-bypass
        # and custom branch-policy rules the gate relies on, which apply on
        # every plan.
        return {
            "can_admins_bypass": False,
            "deployment_branch_policy": {
                "protected_branches": False,
                "custom_branch_policies": True,
            },
        }

    @staticmethod
    def _is_unconfigured_environment(body: Mapping[str, Any]) -> bool:
        # A bare environment carries no protection rules or reviewers.
        return body.get("protection_rules") in (None, []) and not body.get("reviewers")

    def _configure_environment(self, environment_url: str, token: str, message: str) -> None:
        response = self._request("PUT", environment_url, token, self._environment_payload())
        self._expect(response, "PUT", environment_url, frozenset({200, 201, 204}))
        self._emit(message)

    def _ensure_environment(self, environment_url: str, token: str) -> None:
        response = self._request("GET", environment_url, token)
        if response.status == 404:
            self._configure_environment(environment_url, token, "environment created")
            return
        self._expect(response, "GET", environment_url, frozenset({200}))
        body = response.payload or {}
        policy = body.get("deployment_branch_policy")
        if isinstance(policy, Mapping):
            if policy.get("protected_branches") is True:
                raise BootstrapError(
                    "existing environment uses protected-branches deployment; refusing to overwrite protection rules; configure an explicit custom main branch policy manually"
                )
            if policy.get("custom_branch_policies") is not True:
                raise BootstrapError(
                    "existing environment does not use custom deployment branch policies; refusing to overwrite protection rules; configure an explicit custom main branch policy manually"
                )
            self._emit("environment exists; preserving protection rules")
            return
        if not self._is_unconfigured_environment(body):
            raise BootstrapError(
                "existing environment has protection rules but no deployment branch policy; refusing to overwrite protection rules"
            )
        # The API can create the environment while rejecting a protection rule
        # (e.g. a billing-plan 422), leaving a bare environment behind. Such an
        # environment has no manual configuration to preserve, so take it over
        # exactly like a missing one to keep bootstrap re-runnable.
        self._configure_environment(environment_url, token, "environment configured")

    def _ensure_main_branch_policy(self, environment_url: str, token: str) -> None:
        policies_url = f"{environment_url}/deployment-branch-policies"
        response = self._request("GET", policies_url, token)
        if response.status == 404:
            existing: list[Any] = []
        else:
            self._expect(response, "GET", policies_url, frozenset({200}))
            payload = response.payload or {}
            raw_policies = payload.get("branch_policies")
            if not isinstance(raw_policies, list):
                raise BootstrapError("unexpected deployment branch policy response")
            existing = raw_policies

        main_present = False
        others: list[int] = []
        for policy in existing:
            if not isinstance(policy, Mapping):
                raise BootstrapError("unexpected deployment branch policy entry")
            policy_id = policy.get("id")
            if (
                isinstance(policy_id, bool)
                or not isinstance(policy_id, int)
                or policy_id <= 0
            ):
                raise BootstrapError(
                    "deployment branch policy entry is missing a positive id"
                )
            if policy.get("name") == REQUIRED_BRANCH and policy.get("type") == "branch":
                if not main_present:
                    main_present = True
                else:
                    others.append(policy_id)
            else:
                others.append(policy_id)

        if not main_present:
            response = self._request(
                "POST",
                policies_url,
                token,
                {"name": REQUIRED_BRANCH, "type": "branch"},
            )
            self._expect(response, "POST", policies_url, frozenset({200, 201, 204}))
            self._emit(f"deployment branch policy added: {REQUIRED_BRANCH}")

        for policy_id in others:
            policy_url = f"{policies_url}/{policy_id}"
            response = self._request("DELETE", policy_url, token)
            self._expect(response, "DELETE", policy_url, frozenset({200, 204, 404}))
            self._emit(f"deployment branch policy removed: {policy_id}")

    def _upload_environment_secrets(
        self,
        environment_url: str,
        token: str,
        values: Mapping[str, str],
        sealer: SecretSealer,
    ) -> None:
        public_key_url = f"{environment_url}/secrets/public-key"
        response = self._request("GET", public_key_url, token)
        self._expect(response, "GET", public_key_url, frozenset({200}))
        payload = response.payload or {}
        key_id = payload.get("key_id")
        public_key = payload.get("key")
        if (
            not isinstance(key_id, str)
            or not key_id
            or not isinstance(public_key, str)
            or not public_key
        ):
            raise BootstrapError("unexpected environment secret public key response")

        for name in SECRET_NAMES:
            value = values[name]
            try:
                encrypted = sealer.seal(public_key, value)
            except BootstrapError as exc:
                # Preserve only dependency guidance; never re-raise arbitrary
                # text from a sealer that could contain the plaintext value.
                if str(exc) == NACL_INSTALL_GUIDANCE or "pip install pynacl" in str(exc):
                    raise
                raise BootstrapError(
                    f"failed to seal secret for upload: {name}"
                ) from None
            except Exception:
                raise BootstrapError(
                    f"failed to seal secret for upload: {name}"
                ) from None
            if not isinstance(encrypted, str) or not encrypted:
                raise BootstrapError(
                    f"sealer returned an invalid value for secret: {name}"
                )
            secret_url = f"{environment_url}/secrets/{name}"
            response = self._request(
                "PUT",
                secret_url,
                token,
                {"encrypted_value": encrypted, "key_id": key_id},
            )
            self._expect(response, "PUT", secret_url, frozenset({200, 201, 204}))
            self._emit(f"uploaded environment secret {name}")

    def _require_workflow_guard(self, environment: str) -> None:
        if self._workflow_guard is None:
            run_workflow_boundary_guard(environment)
            return
        try:
            self._workflow_guard()
        except BootstrapError:
            raise
        except Exception:
            raise BootstrapError(
                "workflow boundary guard failed; refusing to delete repository secrets"
            ) from None

    def _delete_only(
        self, api_base: str, repository: str, environment: str, token: str
    ) -> None:
        self._require_workflow_guard(environment)
        environment_url = (
            f"{api_base}/repos/{_repository_path(repository)}"
            f"/environments/{_quote_environment(environment)}"
        )
        self._verify_environment_secrets(
            environment_url, token, reason="before delete-only deletion"
        )
        self._delete_repository_secrets(api_base, repository, token)
        self._verify_repository_secrets(api_base, repository, token)

    def _delete_repository_secrets(
        self, api_base: str, repository: str, token: str
    ) -> None:
        repo_path = _repository_path(repository)
        for name in SECRET_NAMES:
            secret_url = f"{api_base}/repos/{repo_path}/actions/secrets/{name}"
            response = self._request("DELETE", secret_url, token)
            self._expect(response, "DELETE", secret_url, frozenset({200, 204, 404}))
            self._emit(f"deleted repository secret {name}")

    def _verify_environment_secrets(
        self, environment_url: str, token: str, *, reason: str = "after upload"
    ) -> None:
        url = f"{environment_url}/secrets"
        response = self._request("GET", url, token)
        self._expect(response, "GET", url, frozenset({200}))
        present = _secret_names(response.payload or {})
        missing = [name for name in SECRET_NAMES if name not in present]
        if missing:
            raise BootstrapError(
                f"environment secret verification failed; missing {reason}: "
                + ", ".join(missing)
            )
        self._emit(f"verified environment secret names {reason}")

    def _verify_repository_secrets(
        self, api_base: str, repository: str, token: str
    ) -> None:
        url = f"{api_base}/repos/{_repository_path(repository)}/actions/secrets"
        response = self._request("GET", url, token)
        self._expect(response, "GET", url, frozenset({200}))
        present = _secret_names(response.payload or {})
        remaining = [name for name in SECRET_NAMES if name in present]
        if remaining:
            raise BootstrapError(
                "repository secret verification failed; copies remain: "
                + ", ".join(remaining)
            )
        self._emit("verified no repository secret copies remain")

    def _emit(self, message: str) -> None:
        if self._output is not None:
            self._output(message)


def run_bootstrap(
    options: BootstrapOptions,
    transport: HttpTransport,
    *,
    sealer: SecretSealer | None = None,
    prompter: Callable[[str], str] | None = None,
    workflow_guard: Callable[[], None] | None = None,
    output: Callable[[str], None] | None = None,
    environ: Mapping[str, str] | None = None,
) -> None:
    Bootstrap(
        options,
        transport,
        sealer=sealer,
        prompter=prompter,
        workflow_guard=workflow_guard,
        output=output,
        environ=environ,
    ).run()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="bootstrap")
    parser.add_argument("--repo", required=True, help="owner/name repository")
    parser.add_argument("--environment", required=True, help="environment name")
    parser.add_argument(
        "--secret-source",
        type=Path,
        help="directory with one file per CHANGE_HARNESS_* secret; required unless --delete-only is set",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print planned names/actions using file existence and size only, without reading file contents or using the network",
    )
    parser.add_argument(
        "--delete-repo-secrets",
        action="store_true",
        help="delete matching repository secrets after environment uploads and name verification succeed; requires --confirm-environment-live",
    )
    parser.add_argument(
        "--delete-only",
        action="store_true",
        help="skip uploads entirely: run the workflow boundary guard, verify existing environment secret names, delete repository secrets, then re-read them; requires --confirm-environment-live and rejects --secret-source/--dry-run",
    )
    parser.add_argument(
        "--confirm-environment-live",
        action="store_true",
        help="confirm a live run before deleting repository secrets; required with --delete-repo-secrets",
    )
    parser.add_argument(
        "--token-env",
        default="GITHUB_TOKEN",
        help="environment variable holding the GitHub token (default: GITHUB_TOKEN)",
    )
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    transport: HttpTransport | None = None,
    sealer: SecretSealer | None = None,
    prompter: Callable[[str], str] | None = None,
    workflow_guard: Callable[[], None] | None = None,
    output: Callable[[str], None] | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    args = parse_args(argv)
    options = BootstrapOptions(
        repository=args.repo,
        environment=args.environment,
        secret_source=args.secret_source,
        dry_run=args.dry_run,
        delete_repo_secrets=args.delete_repo_secrets,
        delete_only=args.delete_only,
        confirm_environment_live=args.confirm_environment_live,
        token_env=args.token_env,
    )
    try:
        run_bootstrap(
            options,
            transport if transport is not None else UrllibHttpTransport(),
            sealer=sealer,
            prompter=prompter,
            workflow_guard=workflow_guard,
            output=output,
            environ=environ,
        )
    except BootstrapError as exc:
        print(f"bootstrap: error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("bootstrap: interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())