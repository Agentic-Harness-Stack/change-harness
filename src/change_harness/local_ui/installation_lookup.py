"""Resolve a GitHub App installation from the locally held App key.

The install callback is the preferred path, but a user can install from the
GitHub App settings page without the local loopback callback firing. This
module reconciles that state by authenticating as the App itself and checking
which installation can see the target repository. It never returns or logs
the private key, App JWT, access token, or repository credentials.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from ..hosts.github_identity import InstallationAccess

API_BASE = "https://api.github.com"
_HTTP = Callable[[str, str, Mapping[str, str], bytes | None], tuple[int, Any]]


def ascii_id_int(value: Any) -> int | None:
    """Parse an App/installation id, failing closed on non-ASCII digits.

    ``str.isdigit()`` is true for non-ASCII decimal digits (superscript ``²``,
    Arabic-Indic ``١٢``, fullwidth ``１``). ``int()`` either rejects those with
    ``ValueError`` or silently coerces them to a different ASCII number, so a
    caller that checks ``isdigit()`` before ``int()`` can crash on malformed
    identity input or bind the wrong id. Only ASCII decimal digits are valid
    GitHub ids; everything else is refused as ``None`` rather than coerced.
    The length guard keeps CPython's 4300-digit ``int()`` limit from escaping
    as an exception on oversized input.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or not text.isascii() or not text.isdigit():
        return None
    if len(text) > 4300:
        return None
    return int(text)


class InstallationLookupError(ValueError):
    """Safe failure while reconciling a GitHub App installation."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _app_jwt(app_id: str, private_key_pem: str, *, now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    header = _b64url(
        json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode()
    )
    payload = _b64url(
        json.dumps(
            {"iat": issued - 60, "exp": issued + 600, "iss": str(app_id)},
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    key_path = ""
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", delete=False, prefix="ch-app-key-", suffix=".pem"
        ) as handle:
            handle.write(private_key_pem)
            key_path = handle.name
        os.chmod(key_path, 0o600)
        try:
            completed = subprocess.run(
                ["openssl", "dgst", "-sha256", "-sign", key_path],
                input=signing_input,
                capture_output=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise InstallationLookupError(
                "ui.identity.lookup_signing_failed",
                "could not sign GitHub App request",
            ) from exc
        if completed.returncode != 0 or not completed.stdout:
            raise InstallationLookupError(
                "ui.identity.lookup_signing_failed",
                "could not sign GitHub App request",
            )
        return f"{header}.{payload}.{_b64url(completed.stdout)}"
    finally:
        if key_path:
            try:
                os.unlink(key_path)
            except OSError:
                pass


def _urllib_http(
    method: str, url: str, headers: Mapping[str, str], body: bytes | None
) -> tuple[int, Any]:
    request = urllib.request.Request(
        url,
        data=body,
        headers=dict(headers),
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            raw = response.read()
            status = int(getattr(response, "status", 200))
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        raw = exc.read()
    except (OSError, ValueError) as exc:
        raise InstallationLookupError(
            "ui.identity.lookup_unreachable",
            "could not reach GitHub to check the installation",
        ) from exc
    if not raw:
        return status, None
    try:
        return status, json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return status, None


def _api_headers(auth: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {auth}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "change-harness-local-console",
    }


def inspect_installation(
    app_id: str,
    private_key_pem: str,
    installation_id: str,
    *,
    http: _HTTP | None = None,
    jwt: str | None = None,
    now: float | None = None,
) -> InstallationAccess:
    """Read installation permissions and repository access as the App.

    The caller already holds the App private key; this helper only performs
    read-only GitHub API calls and returns non-secret installation metadata.
    """

    if ascii_id_int(app_id) is None:
        raise InstallationLookupError(
            "ui.identity.invalid_app_id", "App ID must be numeric"
        )
    if ascii_id_int(installation_id) is None:
        raise InstallationLookupError(
            "ui.identity.invalid_installation", "installation ID must be numeric"
        )
    request = http or _urllib_http
    token = jwt or _app_jwt(app_id, private_key_pem, now=now)
    status, installation = request(
        "GET",
        f"{API_BASE}/app/installations/{installation_id}",
        _api_headers(token),
        None,
    )
    if status != 200 or not isinstance(installation, Mapping):
        raise InstallationLookupError(
            "ui.identity.inspect_failed",
            "GitHub did not return installation details",
        )
    if str(installation.get("app_id")) != str(app_id):
        raise InstallationLookupError(
            "ui.identity.inspect_failed",
            "installation belongs to another App",
        )
    permissions = installation.get("permissions")
    if not isinstance(permissions, Mapping):
        raise InstallationLookupError(
            "ui.identity.inspect_failed",
            "GitHub installation has no permissions map",
        )
    repository_selection = installation.get("repository_selection")
    if repository_selection is not None and not isinstance(repository_selection, str):
        repository_selection = None
    repositories: list[str] = []
    expires_at: str | None = None
    status, token_payload = request(
        "POST",
        f"{API_BASE}/app/installations/{installation_id}/access_tokens",
        _api_headers(token),
        b"{}",
    )
    if status not in {200, 201} or not isinstance(token_payload, Mapping):
        raise InstallationLookupError(
            "ui.identity.inspect_failed",
            "GitHub did not issue an installation token for inspection",
        )
    installation_token = token_payload.get("token")
    if not isinstance(installation_token, str) or not installation_token:
        raise InstallationLookupError(
            "ui.identity.inspect_failed",
            "GitHub returned an empty installation token",
        )
    expires_value = token_payload.get("expires_at")
    if isinstance(expires_value, str):
        expires_at = expires_value
    status, repo_payload = request(
        "GET",
        f"{API_BASE}/installation/repositories?per_page=100",
        _api_headers(installation_token),
        None,
    )
    if status == 200 and isinstance(repo_payload, Mapping):
        for item in repo_payload.get("repositories") or []:
            if isinstance(item, Mapping):
                name = item.get("full_name")
                if isinstance(name, str) and name:
                    repositories.append(name)
    try:
        return InstallationAccess(
            permissions=permissions,
            repository_selection=repository_selection,
            repositories=tuple(repositories),
            expires_at=expires_at,
        )
    except ValueError as exc:
        raise InstallationLookupError(
            "ui.identity.inspect_failed",
            "GitHub returned permissions that could not be parsed",
        ) from exc


def find_installation(
    app_id: str,
    private_key_pem: str,
    repository: str,
    *,
    http: _HTTP | None = None,
    jwt: str | None = None,
    now: float | None = None,
) -> str:
    """Return the installation id that can access ``repository``.

    The caller must already have a valid App key; this function only performs
    read-only GitHub API calls and returns a numeric id.
    """

    if ascii_id_int(app_id) is None:
        raise InstallationLookupError(
            "ui.identity.invalid_app_id", "App ID must be numeric"
        )
    if not isinstance(repository, str) or "/" not in repository:
        raise InstallationLookupError(
            "ui.identity.invalid_repository", "repository must be owner/name"
        )
    request = http or _urllib_http
    token = jwt or _app_jwt(app_id, private_key_pem, now=now)
    status, payload = request(
        "GET",
        f"{API_BASE}/app/installations?per_page=100",
        _api_headers(token),
        None,
    )
    if status != 200 or not isinstance(payload, list):
        raise InstallationLookupError(
            "ui.identity.lookup_failed",
            "GitHub did not return App installations",
        )
    for item in payload:
        if not isinstance(item, Mapping) or str(item.get("app_id")) != str(app_id):
            continue
        installation_id = item.get("id")
        if isinstance(installation_id, bool) or not isinstance(installation_id, int):
            continue
        status, token_payload = request(
            "POST",
            f"{API_BASE}/app/installations/{installation_id}/access_tokens",
            _api_headers(token),
            b"{}",
        )
        if status not in {200, 201} or not isinstance(token_payload, Mapping):
            continue
        installation_token = token_payload.get("token")
        if not isinstance(installation_token, str) or not installation_token:
            continue
        status, repo_payload = request(
            "GET",
            f"{API_BASE}/installation/repositories?per_page=100",
            _api_headers(installation_token),
            None,
        )
        if status != 200 or not isinstance(repo_payload, Mapping):
            continue
        repositories = repo_payload.get("repositories")
        if not isinstance(repositories, list):
            continue
        for repo in repositories:
            if (
                isinstance(repo, Mapping)
                and str(repo.get("full_name", "")).lower() == repository.lower()
            ):
                return str(installation_id)
    raise InstallationLookupError(
        "ui.identity.installation_not_found",
        "no installation of this App can access the repository yet",
    )


__all__ = ["InstallationLookupError", "ascii_id_int", "find_installation", "inspect_installation"]
