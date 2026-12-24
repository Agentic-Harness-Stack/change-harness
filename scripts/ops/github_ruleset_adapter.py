#!/usr/bin/env python3
"""Reviewed GitHub ruleset transport for ``scripts/ops/ruleset_apply.py``.

The offline apply tool never calls GitHub. This module is the explicitly
injected live adapter: it reads a token only through the caller's provider,
sends the reviewed ruleset update to the GitHub repository rulesets API, and
returns request/result metadata without the token.

Safety properties:

- The token is resolved per request through ``token_provider``. It is never
  stored on the adapter, placed in a URL, logged, or returned.
- A 4xx response fails closed and is never retried. ``429`` and ``5xx``
  responses are retried with bounded exponential backoff, honoring
  ``Retry-After`` when GitHub supplies it.
- Network errors and timeouts fail closed after the bounded retries.
- The transport is injectable so tests and rehearsals make no network call.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 30.0
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_RETRY_BASE_SECONDS = 1.0
MAX_RETRY_SECONDS = 30.0
SUCCESS_STATUSES = frozenset({200, 201, 204})
API_VERSION = "2022-11-28"
USER_AGENT = "change-harness-ruleset-apply"
ACCEPT = "application/vnd.github+json"
REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
RETRYABLE_TRANSPORT_CODES = frozenset(
    {"GITHUB_TIMEOUT", "GITHUB_TRANSPORT_ERROR"}
)

_LOGGER = logging.getLogger(__name__)


class GitHubRulesetAdapterError(RuntimeError):
    """A ruleset request was refused or failed; the message is safe to show."""

    def __init__(self, message: str, code: str = "GITHUB_RULESET_ERROR") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class HttpResponse:
    status: int
    payload: Any = None
    headers: Mapping[str, str] = field(default_factory=dict)


@runtime_checkable
class RulesetTransport(Protocol):
    """One JSON request to the GitHub API."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResponse:
        ...


class UrllibRulesetTransport:
    """HTTPS-only urllib transport with JSON decoding."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResponse:
        if not url.startswith("https://"):
            raise GitHubRulesetAdapterError(
                "GitHub API URL must use HTTPS", "INSECURE_URL"
            )
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read()
                status = response.status
                response_headers = dict(response.headers.items())
        except urllib.error.HTTPError as exc:
            data = exc.read()
            status = exc.code
            response_headers = dict(exc.headers.items()) if exc.headers else {}
            exc.close()
        except (TimeoutError, urllib.error.URLError, OSError) as exc:
            raise GitHubRulesetAdapterError(
                f"GitHub ruleset transport failed for {method} {url}: "
                f"{exc.__class__.__name__}",
                "GITHUB_TRANSPORT_ERROR",
            ) from None
        payload: Any = None
        if data:
            try:
                payload = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise GitHubRulesetAdapterError(
                    f"GitHub ruleset {method} {url} returned invalid JSON",
                    "GITHUB_INVALID_RESPONSE",
                ) from None
        return HttpResponse(status=status, payload=payload, headers=response_headers)


def _validate_base_url(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GitHubRulesetAdapterError(
            "GitHub API base URL must be a non-empty HTTPS URL",
            "INVALID_BASE_URL",
        )
    candidate = value.strip().rstrip("/")
    if any(character.isspace() for character in candidate):
        raise GitHubRulesetAdapterError(
            "GitHub API base URL must not contain whitespace",
            "INVALID_BASE_URL",
        )
    parts = urllib.parse.urlsplit(candidate)
    if parts.scheme != "https":
        raise GitHubRulesetAdapterError(
            "GitHub API base URL must use HTTPS",
            "INSECURE_URL",
        )
    if not parts.netloc or parts.username or parts.password:
        raise GitHubRulesetAdapterError(
            "GitHub API base URL must have a host and no credentials",
            "INVALID_BASE_URL",
        )
    if parts.query or parts.fragment:
        raise GitHubRulesetAdapterError(
            "GitHub API base URL must not carry a query or fragment",
            "INVALID_BASE_URL",
        )
    return candidate


def _validate_repo(value: Any) -> str:
    if not isinstance(value, str):
        raise GitHubRulesetAdapterError(
            "GitHub repo must be an owner/name string",
            "INVALID_REPO",
        )
    candidate = value.strip()
    if not REPO_PATTERN.match(candidate):
        raise GitHubRulesetAdapterError(
            "GitHub repo must be owner/name with no URL or path characters",
            "INVALID_REPO",
        )
    owner, name = candidate.split("/", 1)
    if owner in {".", ".."} or name in {".", ".."}:
        raise GitHubRulesetAdapterError(
            "GitHub repo owner and name must not be dot segments",
            "INVALID_REPO",
        )
    return candidate


def _validate_ruleset_id(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GitHubRulesetAdapterError(
            "GitHub ruleset id must be a positive integer",
            "INVALID_RULESET_ID",
        )
    return value


def _digest(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _canonical_json(document: Mapping[str, Any]) -> bytes:
    return json.dumps(
        dict(document), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


class GitHubRulesetAdapter:
    """GET and PUT one repository ruleset through an injected transport.

    ``token_provider`` is called for every request, so a caller can rotate
    tokens and the adapter still never stores one. The provider is the only
    token source; this module never reads the environment.
    """

    def __init__(
        self,
        transport: RulesetTransport | None = None,
        base_url: str = DEFAULT_API_BASE,
        repo: str | None = None,
        ruleset_id: int | None = None,
        token_provider: Callable[[], str | None] | None = None,
        *,
        create_mode: bool = False,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        retry_base_seconds: float = DEFAULT_RETRY_BASE_SECONDS,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if token_provider is not None and not callable(token_provider):
            raise GitHubRulesetAdapterError(
                "token_provider must be callable and return a token",
                "INVALID_TOKEN_PROVIDER",
            )
        if token_provider is None:
            raise GitHubRulesetAdapterError(
                "token_provider is required; the adapter never reads the "
                "environment",
                "INVALID_TOKEN_PROVIDER",
            )
        if transport is None:
            transport = UrllibRulesetTransport()
        if not callable(getattr(transport, "request", None)):
            raise GitHubRulesetAdapterError(
                "transport must expose request(method, url, headers, body, timeout)",
                "INVALID_TRANSPORT",
            )
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or timeout <= 0
        ):
            raise GitHubRulesetAdapterError(
                "timeout must be a positive number of seconds",
                "INVALID_TIMEOUT",
            )
        if (
            isinstance(max_attempts, bool)
            or not isinstance(max_attempts, int)
            or max_attempts < 1
        ):
            raise GitHubRulesetAdapterError(
                "max_attempts must be a positive integer",
                "INVALID_RETRY_POLICY",
            )
        if (
            isinstance(retry_base_seconds, bool)
            or not isinstance(retry_base_seconds, (int, float))
            or retry_base_seconds < 0
        ):
            raise GitHubRulesetAdapterError(
                "retry_base_seconds must be zero or positive",
                "INVALID_RETRY_POLICY",
            )
        if not callable(sleep):
            raise GitHubRulesetAdapterError(
                "sleep must be callable", "INVALID_RETRY_POLICY"
            )
        if not isinstance(create_mode, bool):
            raise GitHubRulesetAdapterError(
                "create_mode must be a boolean", "INVALID_CREATE_MODE"
            )
        self._repo = _validate_repo(repo)
        self._create_mode = create_mode
        if create_mode:
            if ruleset_id is not None:
                raise GitHubRulesetAdapterError(
                    "create_mode cannot carry a ruleset id", "INVALID_RULESET_ID"
                )
            self._ruleset_id = None
        else:
            self._ruleset_id = _validate_ruleset_id(ruleset_id)
        self._base_url = _validate_base_url(base_url)
        self._token_provider = token_provider
        self._transport = transport
        self._timeout = float(timeout)
        self._max_attempts = max_attempts
        self._retry_base_seconds = float(retry_base_seconds)
        self._sleep = sleep
        if create_mode:
            self._url_value = f"{self._base_url}/repos/{self._repo}/rulesets"
        else:
            self._url_value = (
                f"{self._base_url}/repos/{self._repo}/rulesets/{self._ruleset_id}"
            )

    @property
    def ruleset_id(self) -> int | None:
        return self._ruleset_id

    @property
    def url(self) -> str:
        return self._url_value

    def __repr__(self) -> str:
        return (
            f"GitHubRulesetAdapter(repo={self._repo!r}, "
            f"ruleset_id={self._ruleset_id}, create_mode={self._create_mode}, "
            f"url={self._url_value!r})"
        )

    def _token(self) -> str:
        try:
            token = self._token_provider()
        except Exception:
            raise GitHubRulesetAdapterError(
                "the GitHub token provider failed; no request was sent",
                "MISSING_TOKEN",
            ) from None
        if not isinstance(token, str) or not token.strip():
            raise GitHubRulesetAdapterError(
                "the GitHub token provider returned no token; no request was sent",
                "MISSING_TOKEN",
            )
        return token.strip()

    def _headers(self, token: str, *, with_body: bool) -> dict[str, str]:
        headers = {
            "Accept": ACCEPT,
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
            "Authorization": f"Bearer {token}",
        }
        if with_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _retry_delay(
        self, attempt: int, response: HttpResponse | None
    ) -> float:
        if response is not None:
            for key, value in response.headers.items():
                if str(key).lower() == "retry-after":
                    try:
                        seconds = float(str(value).strip())
                    except ValueError:
                        seconds = None
                    if seconds is not None and seconds >= 0:
                        return min(seconds, MAX_RETRY_SECONDS)
        return min(
            self._retry_base_seconds * (2 ** (attempt - 1)),
            MAX_RETRY_SECONDS,
        )

    def _pause(self, attempt: int, response: HttpResponse | None) -> None:
        delay = self._retry_delay(attempt, response)
        _LOGGER.warning(
            "GitHub ruleset request returned a retryable result; retrying in "
            "%.1fs (attempt %d/%d)",
            delay,
            attempt,
            self._max_attempts,
        )
        self._sleep(delay)

    def _request(
        self, method: str, body: Mapping[str, Any] | None = None
    ) -> HttpResponse:
        token = self._token()
        headers = self._headers(token, with_body=body is not None)
        data = None if body is None else _canonical_json(body)
        last_error: GitHubRulesetAdapterError | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = self._transport.request(
                    method, self._url_value, headers, data, self._timeout
                )
            except GitHubRulesetAdapterError as exc:
                if exc.code not in RETRYABLE_TRANSPORT_CODES:
                    raise
                last_error = exc
                if attempt < self._max_attempts:
                    self._pause(attempt, None)
                continue
            except (TimeoutError, OSError):
                last_error = GitHubRulesetAdapterError(
                    f"GitHub ruleset {method} {self._url_value} timed out",
                    "GITHUB_TIMEOUT",
                )
                if attempt < self._max_attempts:
                    self._pause(attempt, None)
                continue
            status = response.status
            if isinstance(status, bool) or not isinstance(status, int):
                raise GitHubRulesetAdapterError(
                    "the GitHub transport returned no HTTP status",
                    "GITHUB_INVALID_RESPONSE",
                )
            _LOGGER.debug(
                "GitHub ruleset %s %s -> HTTP %s",
                method,
                self._url_value,
                status,
            )
            if status in SUCCESS_STATUSES:
                return response
            if status == 429 or 500 <= status < 600:
                last_error = GitHubRulesetAdapterError(
                    f"GitHub ruleset {method} {self._url_value} failed with "
                    f"HTTP {status} after {self._max_attempts} attempts",
                    "GITHUB_RETRY_EXHAUSTED",
                )
                if attempt < self._max_attempts:
                    self._pause(attempt, response)
                    continue
                raise last_error
            raise GitHubRulesetAdapterError(
                f"GitHub ruleset {method} {self._url_value} failed with "
                f"HTTP {status}",
                "GITHUB_HTTP_ERROR",
            )
        if last_error is not None:
            raise last_error
        raise GitHubRulesetAdapterError(
            "the GitHub ruleset request was not attempted",
            "GITHUB_RULESET_ERROR",
        )

    def get(self) -> dict[str, Any]:
        """Return the exported ruleset for the configured repository."""

        response = self._request("GET")
        if not isinstance(response.payload, Mapping):
            raise GitHubRulesetAdapterError(
                "GitHub ruleset GET returned no JSON object",
                "GITHUB_INVALID_RESPONSE",
            )
        return dict(response.payload)

    def update(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """PUT the reviewed ruleset body and return request/result metadata."""

        if self._create_mode:
            raise GitHubRulesetAdapterError(
                "create-mode adapter cannot update a ruleset", "INVALID_REQUEST"
            )
        if not isinstance(body, Mapping):
            raise GitHubRulesetAdapterError(
                "the GitHub ruleset update body must be an object",
                "INVALID_REQUEST",
            )
        try:
            request_bytes = _canonical_json(body)
        except (TypeError, ValueError):
            raise GitHubRulesetAdapterError(
                "the GitHub ruleset update body must be JSON-serializable",
                "INVALID_REQUEST",
            ) from None
        response = self._request("PUT", body)
        result: dict[str, Any] = {
            "adapter": "GitHubRulesetAdapter",
            "method": "PUT",
            "ruleset_id": self._ruleset_id,
            "url": self._url_value,
            "status": response.status,
            "request_body_digest": _digest(request_bytes),
            "response_body_digest": None,
            "response_id": None,
            "response_name": None,
        }
        if isinstance(response.payload, Mapping):
            result["response_body_digest"] = _digest(
                _canonical_json(response.payload)
            )
            result["response_id"] = response.payload.get("id")
            name = response.payload.get("name")
            if isinstance(name, str):
                result["response_name"] = name
        return result

    def create(self, body: Mapping[str, Any]) -> dict[str, Any]:
        """POST a reviewed ledger ruleset body to create a new ruleset."""

        if not self._create_mode:
            raise GitHubRulesetAdapterError(
                "create requires create_mode=True", "INVALID_REQUEST"
            )
        if not isinstance(body, Mapping):
            raise GitHubRulesetAdapterError(
                "the GitHub ruleset create body must be an object",
                "INVALID_REQUEST",
            )
        try:
            request_bytes = _canonical_json(body)
        except (TypeError, ValueError):
            raise GitHubRulesetAdapterError(
                "the GitHub ruleset create body must be JSON-serializable",
                "INVALID_REQUEST",
            ) from None
        response = self._request("POST", body)
        result: dict[str, Any] = {
            "adapter": "GitHubRulesetAdapter",
            "method": "POST",
            "ruleset_id": None,
            "url": self._url_value,
            "status": response.status,
            "request_body_digest": _digest(request_bytes),
            "response_body_digest": None,
            "response_id": None,
            "response_name": None,
        }
        if isinstance(response.payload, Mapping):
            result["response_body_digest"] = _digest(_canonical_json(response.payload))
            result["response_id"] = response.payload.get("id")
            name = response.payload.get("name")
            if isinstance(name, str):
                result["response_name"] = name
        return result

    def apply(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """Apply a reviewed request body; ``ruleset_apply.py`` calls this."""

        if self._create_mode:
            return self.create(request)
        return self.update(request)

    def update_ruleset(self, request: Mapping[str, Any]) -> dict[str, Any]:
        if self._create_mode:
            return self.create(request)
        return self.update(request)


__all__ = [
    "ACCEPT",
    "API_VERSION",
    "DEFAULT_API_BASE",
    "DEFAULT_MAX_ATTEMPTS",
    "DEFAULT_RETRY_BASE_SECONDS",
    "DEFAULT_TIMEOUT_SECONDS",
    "GitHubRulesetAdapter",
    "GitHubRulesetAdapterError",
    "HttpResponse",
    "RulesetTransport",
    "UrllibRulesetTransport",
]
