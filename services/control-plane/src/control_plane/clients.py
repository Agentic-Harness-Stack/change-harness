"""Outbound host HTTP clients for the control plane.

The clients are pure and injectable.  They build request bodies with the
existing offline adapters, depend only on the :class:`Transport` protocol for
I/O, and never read configuration, log credentials, or hold ambient tokens.
:class:`UrllibTransport` is the only class that opens a socket; tests use a
fake transport and never touch the network.

Only status publication is implemented: a GitHub check-run, a GitLab commit
status, or a Gerrit ``Verified`` review label.  There is no merge, approval,
queue, or repository-settings mutation.
"""

from __future__ import annotations

import base64
import json
import math
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from change_harness.host_contract import Decision, HostEvent
from change_harness.hosts import gerrit, github, gitlab

DEFAULT_GITHUB_API_BASE = "https://api.github.com"
DEFAULT_GITLAB_API_BASE = "https://gitlab.com/api/v4"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_SECONDS = 0.5
MAX_BACKOFF_SECONDS = 30.0
GITHUB_API_VERSION = "2022-11-28"
USER_AGENT = "change-harness-control-plane"

_RETRYABLE_STATUS = 429


class HostClientError(RuntimeError):
    """A host write failed or was refused; the message carries no secrets."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        method: str | None = None,
        path: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.method = method
        self.path = path


class TransportError(HostClientError):
    """A request could not be sent or its response could not be read."""


class TransportTimeout(TransportError):
    """A request exceeded its timeout without returning a response."""


@dataclass(frozen=True)
class Response:
    """One HTTP response as seen by the transport boundary."""

    status: int
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)


@runtime_checkable
class Transport(Protocol):
    """The single I/O operation every host client is allowed to perform."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> Response:
        ...


class UrllibTransport:
    """HTTPS-only stdlib transport with no third-party dependency.

    A private Gerrit deployment can pass ``ca_bundle`` or an explicit
    ``ssl_context`` for its internal CA.  Verification is never disabled.
    """

    def __init__(
        self,
        default_timeout: float = DEFAULT_TIMEOUT_SECONDS,
        *,
        ca_bundle: str | Path | None = None,
        ssl_context: ssl.SSLContext | None = None,
    ) -> None:
        self._default_timeout = _positive_float(
            default_timeout, "default_timeout"
        )
        if ca_bundle is not None and ssl_context is not None:
            raise ValueError("pass either ca_bundle or ssl_context, not both")
        if ca_bundle is not None:
            if not isinstance(ca_bundle, (str, Path)):
                raise TypeError("ca_bundle must be a path or None")
            path = Path(ca_bundle)
            if not path.is_file():
                raise ValueError("ca_bundle must point to a readable file")
            self._ssl_context: ssl.SSLContext | None = ssl.create_default_context(
                cafile=str(path)
            )
        else:
            if ssl_context is not None and not isinstance(
                ssl_context, ssl.SSLContext
            ):
                raise TypeError("ssl_context must be an SSLContext or None")
            self._ssl_context = ssl_context

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float | None = None,
    ) -> Response:
        effective_timeout = (
            self._default_timeout
            if timeout is None
            else _positive_float(timeout, "timeout")
        )
        target = _safe_target(url)
        _require_https(url, method, target)
        data = _request_body(body)
        try:
            request = urllib.request.Request(
                url,
                data=data,
                headers=dict(headers),
                method=method,
            )
        except (TypeError, ValueError):
            raise TransportError(
                f"invalid request for {method} {target}",
                method=method,
                path=target,
            ) from None
        try:
            with urllib.request.urlopen(
                request,
                timeout=effective_timeout,
                context=self._ssl_context,
            ) as raw:
                status = _response_code(raw)
                payload = raw.read()
                response_headers = _response_headers(raw)
        except urllib.error.HTTPError as exc:
            status = exc.code
            payload = exc.read() or b""
            response_headers = (
                dict(exc.headers.items()) if exc.headers is not None else {}
            )
            exc.close()
        except TimeoutError:
            raise TransportTimeout(
                f"{method} {target} timed out",
                method=method,
                path=target,
            ) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TransportTimeout(
                    f"{method} {target} timed out",
                    method=method,
                    path=target,
                ) from None
            raise TransportError(
                f"network error for {method} {target}",
                method=method,
                path=target,
            ) from None
        except (OSError, ValueError):
            raise TransportError(
                f"network error for {method} {target}",
                method=method,
                path=target,
            ) from None
        return Response(
            status=status,
            body=bytes(payload),
            headers=response_headers,
        )


class HostClient:
    """Publish a host-neutral :class:`Decision` through one injected transport.

    Credentials are explicit per-call arguments and are never stored.  Retries
    happen only for HTTP 429 and 5xx responses; 4xx responses fail closed
    immediately.  Transport failures and timeouts are not retried.
    """

    def __init__(
        self,
        transport: Transport,
        *,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        backoff: float = DEFAULT_BACKOFF_SECONDS,
        sleep: Callable[[float], None] | None = None,
        github_api_base: str = DEFAULT_GITHUB_API_BASE,
        gitlab_api_base: str = DEFAULT_GITLAB_API_BASE,
        gitlab_target_url_prefix: str | None = None,
        gerrit_base_url: str | None = None,
    ) -> None:
        if not callable(getattr(transport, "request", None)):
            raise TypeError("transport must provide request()")
        self._transport = transport
        self._timeout = _positive_float(timeout, "timeout")
        self._max_attempts = _positive_int(max_attempts, "max_attempts")
        self._backoff = _non_negative_float(backoff, "backoff")
        self._sleep = time.sleep if sleep is None else sleep
        if not callable(self._sleep):
            raise TypeError("sleep must be callable")
        self._github_api_base = _base_url(
            github_api_base, "github_api_base"
        )
        self._gitlab_api_base = _base_url(
            gitlab_api_base, "gitlab_api_base"
        )
        self._gitlab_target_url_prefix = (
            None
            if gitlab_target_url_prefix is None
            else _base_url(gitlab_target_url_prefix, "gitlab_target_url_prefix")
        )
        self._gerrit_base_url = (
            None
            if gerrit_base_url is None
            else _base_url(gerrit_base_url, "gerrit_base_url")
        )

    @property
    def transport(self) -> Transport:
        """The injected transport, shared with credential acquisition."""

        return self._transport

    def create_check_run(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        installation_token: str,
    ) -> Response:
        """Create the ``change-harness/verdict`` check-run for a commit."""

        token = _credential(installation_token, "installation_token")
        payload = github.build_check_run(event, decision)
        url = (
            f"{self._github_api_base}/repos/"
            f"{_github_repository(event.repo)}/check-runs"
        )
        return self._request_json(
            "POST", url, _github_headers(token), payload, "GitHub check-run"
        )

    def update_check_run(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        installation_token: str,
        check_run_id: int,
    ) -> Response:
        """Update an existing check-run by id."""

        token = _credential(installation_token, "installation_token")
        run_id = _positive_int(check_run_id, "check_run_id")
        payload = github.build_check_run(event, decision)
        url = (
            f"{self._github_api_base}/repos/"
            f"{_github_repository(event.repo)}/check-runs/{run_id}"
        )
        return self._request_json(
            "PATCH", url, _github_headers(token), payload, "GitHub check-run"
        )

    def publish_check_run(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        installation_token: str,
        check_run_id: int | None = None,
    ) -> Response:
        """Create a check-run, or update it when an id is supplied."""

        if check_run_id is None:
            return self.create_check_run(
                event,
                decision,
                installation_token=installation_token,
            )
        return self.update_check_run(
            event,
            decision,
            installation_token=installation_token,
            check_run_id=check_run_id,
        )

    def create_commit_status(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        token: str,
        project: str | int | None = None,
        target_url: str | None = None,
    ) -> Response:
        """Create the ``change-harness/verdict`` commit status."""

        api_token = _credential(token, "token")
        payload = gitlab.build_commit_status(
            event,
            decision,
            target_url=target_url,
            target_url_prefix=self._gitlab_target_url_prefix,
        )
        project_id = _project_identifier(
            event.repo if project is None else project
        )
        url = (
            f"{self._gitlab_api_base}/projects/{project_id}"
            f"/statuses/{event.head_sha}"
        )
        return self._request_json(
            "POST",
            url,
            _gitlab_headers(api_token),
            payload,
            "GitLab commit status",
        )

    def set_verified_label(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        username: str,
        http_password: str,
        change: str | int | None = None,
        revision: str | int | None = None,
        label: str = gerrit.VERIFIED_LABEL,
    ) -> Response:
        """Set the Gerrit ``Verified`` label with HTTP basic auth."""

        user = _basic_username(username)
        password = _basic_password(http_password)
        if self._gerrit_base_url is None:
            raise HostClientError(
                "Gerrit base URL is not configured",
                method="POST",
            )
        payload = gerrit.build_verified_label(
            event, decision, label=label
        )
        change_id = _identifier(
            event.change_id if change is None else change, "change"
        )
        revision_id = _identifier(
            event.head_sha if revision is None else revision, "revision"
        )
        url = (
            f"{_gerrit_api_base(self._gerrit_base_url)}/changes/"
            f"{urllib.parse.quote(change_id, safe='')}/revisions/"
            f"{urllib.parse.quote(revision_id, safe='')}/review"
        )
        return self._request_json(
            "POST",
            url,
            _gerrit_headers(user, password),
            payload,
            "Gerrit review",
        )

    def set_gerrit_check(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        username: str,
        http_password: str,
        checker_uuid: str,
        change: str | int | None = None,
        revision: str | int | None = None,
    ) -> Response:
        """Create/update a Gerrit Checks-plugin result with HTTP basic auth."""

        user = _basic_username(username)
        password = _basic_password(http_password)
        if self._gerrit_base_url is None:
            raise HostClientError(
                "Gerrit base URL is not configured",
                method="POST",
            )
        payload = gerrit.build_checks_input(
            event, decision, checker_uuid=checker_uuid
        )
        change_id = _identifier(
            event.change_id if change is None else change, "change"
        )
        revision_id = _identifier(
            event.head_sha if revision is None else revision, "revision"
        )
        url = (
            f"{_gerrit_api_base(self._gerrit_base_url)}/changes/"
            f"{urllib.parse.quote(change_id, safe='')}/revisions/"
            f"{urllib.parse.quote(revision_id, safe='')}/checks"
        )
        return self._request_json(
            "POST",
            url,
            _gerrit_headers(user, password),
            payload,
            "Gerrit check",
        )

    def _request_json(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        label: str,
    ) -> Response:
        body = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return self._send(method, url, headers, body, label)

    def _send(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes,
        label: str,
    ) -> Response:
        path = _safe_target(url)
        for attempt in range(1, self._max_attempts + 1):
            response = self._transport_request(
                method, url, headers, body, path, label
            )
            status = _response_status(response, method, path, label)
            if _retryable(status):
                if attempt >= self._max_attempts:
                    raise HostClientError(
                        f"{label} request {method} {path} failed with HTTP "
                        f"{status} after {attempt} attempts",
                        status=status,
                        method=method,
                        path=path,
                    )
                self._sleep(self._delay(attempt, response))
                continue
            if 200 <= status < 300:
                return response
            raise HostClientError(
                f"{label} request {method} {path} failed with HTTP {status}",
                status=status,
                method=method,
                path=path,
            )
        raise HostClientError(
            f"{label} request {method} {path} failed",
            method=method,
            path=path,
        )

    def _transport_request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes,
        path: str,
        label: str,
    ) -> Response:
        try:
            return self._transport.request(
                method, url, dict(headers), body, self._timeout
            )
        except (TimeoutError, TransportTimeout):
            raise HostClientError(
                f"{label} request {method} {path} timed out",
                method=method,
                path=path,
            ) from None
        except Exception:
            raise HostClientError(
                f"{label} request {method} {path} failed in transport",
                method=method,
                path=path,
            ) from None

    def _delay(self, attempt: int, response: object) -> float:
        delay = self._backoff * (2 ** (attempt - 1))
        retry_after = _retry_after(response)
        if retry_after is not None:
            delay = max(delay, retry_after)
        return min(delay, MAX_BACKOFF_SECONDS)


def _request_body(body: bytes | None) -> bytes | None:
    if body is None:
        return None
    if isinstance(body, (bytes, bytearray, memoryview)):
        return bytes(body)
    raise TransportError("request body must be bytes or None")


def _response_code(response: object) -> int:
    getcode = getattr(response, "getcode", None)
    if callable(getcode):
        return int(getcode())
    status = getattr(response, "status", None)
    if isinstance(status, bool) or not isinstance(status, int):
        raise ValueError("response is missing a status code")
    return status


def _response_headers(response: object) -> dict[str, str]:
    headers = getattr(response, "headers", None)
    items = getattr(headers, "items", None)
    if not callable(items):
        return {}
    return dict(items())


def _require_https(url: str, method: str, path: str) -> None:
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        raise TransportError(
            f"invalid URL for {method} {path}", method=method, path=path
        ) from None
    loopback_http = parts.scheme == "http" and (parts.hostname or "").lower() in {
        "127.0.0.1",
        "::1",
        "localhost",
    }
    if (parts.scheme != "https" and not loopback_http) or not parts.netloc:
        raise TransportError(
            f"{method} {path} must use HTTPS", method=method, path=path
        )
    if parts.username is not None or parts.password is not None:
        raise TransportError(
            f"{method} {path} must not embed credentials",
            method=method,
            path=path,
        )


def _safe_target(url: str) -> str:
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return "/"
    return parts.path or "/"


def _response_status(
    response: object, method: str, path: str, label: str
) -> int:
    status = getattr(response, "status", None)
    if isinstance(status, bool) or not isinstance(status, int):
        raise HostClientError(
            f"{label} request {method} {path} returned an invalid response",
            method=method,
            path=path,
        )
    return status


def _retryable(status: int) -> bool:
    return status == _RETRYABLE_STATUS or 500 <= status <= 599


def _retry_after(response: object) -> float | None:
    headers = getattr(response, "headers", None)
    if not isinstance(headers, Mapping):
        return None
    for key, value in headers.items():
        if str(key).lower() != "retry-after":
            continue
        try:
            seconds = float(str(value).strip())
        except ValueError:
            return None
        if math.isfinite(seconds) and seconds >= 0:
            return seconds
        return None
    return None


def _github_repository(repository: str) -> str:
    return "/".join(
        urllib.parse.quote(part, safe="") for part in repository.split("/")
    )


def _project_identifier(project: object) -> str:
    if isinstance(project, bool):
        raise ValueError("project must be a path or a positive integer")
    if isinstance(project, int):
        return str(_positive_int(project, "project"))
    return urllib.parse.quote(_identifier(project, "project"), safe="")


def _identifier(value: object, name: str) -> str:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a string or a positive integer")
    if isinstance(value, int):
        return str(_positive_int(value, name))
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string or a positive integer")
    text = value.strip()
    if not text:
        raise ValueError(f"{name} must be a non-empty string")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise ValueError(f"{name} must not contain control characters")
    return text


def _github_headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
    }


def _gitlab_headers(token: str) -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "PRIVATE-TOKEN": token,
        "User-Agent": USER_AGENT,
    }


def _gerrit_headers(username: str, http_password: str) -> dict[str, str]:
    credentials = base64.b64encode(
        f"{username}:{http_password}".encode("utf-8")
    ).decode("ascii")
    return {
        "Accept": "application/json",
        "Authorization": f"Basic {credentials}",
        "Content-Type": "application/json; charset=UTF-8",
        "User-Agent": USER_AGENT,
    }


def _credential(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise ValueError(f"{name} must not contain control characters")
    return value


def _basic_username(value: object) -> str:
    username = _credential(value, "username")
    if ":" in username:
        raise ValueError("username must not contain a colon")
    return username


def _basic_password(value: object) -> str:
    return _credential(value, "http_password")


def _gerrit_api_base(value: str) -> str:
    base = value.rstrip("/")
    if base.endswith("/a"):
        return base
    return f"{base}/a"


def _base_url(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be an absolute HTTP(S) URL")
    text = value.strip()
    if not text:
        raise ValueError(f"{name} must be an absolute HTTP(S) URL")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise ValueError(f"{name} must not contain control characters")
    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:
        raise ValueError(f"{name} must be an absolute HTTP(S) URL") from None
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError(f"{name} must be an absolute HTTP(S) URL")
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"{name} must not embed credentials")
    if parts.query or parts.fragment:
        raise ValueError(f"{name} must not contain a query or fragment")
    return text.rstrip("/")


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _positive_float(value: object, name: str) -> float:
    number = _number(value, name)
    if number <= 0:
        raise ValueError(f"{name} must be positive")
    return number


def _non_negative_float(value: object, name: str) -> float:
    number = _number(value, name)
    if number < 0:
        raise ValueError(f"{name} must not be negative")
    return number


def _number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


__all__ = [
    "DEFAULT_BACKOFF_SECONDS",
    "DEFAULT_GITHUB_API_BASE",
    "DEFAULT_GITLAB_API_BASE",
    "DEFAULT_MAX_ATTEMPTS",
    "DEFAULT_TIMEOUT_SECONDS",
    "GITHUB_API_VERSION",
    "HostClient",
    "HostClientError",
    "MAX_BACKOFF_SECONDS",
    "Response",
    "Transport",
    "TransportError",
    "TransportTimeout",
    "USER_AGENT",
    "UrllibTransport",
]
