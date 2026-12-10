"""Client for the separate App-key signer service.

The control plane never sees an App private key or signs an App JWT. It asks
the signer for a short-lived installation token over an authenticated HTTPS
connection, and caches only that token until its expiry.
"""

from __future__ import annotations

import json
import time
import urllib.parse
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

DEFAULT_SIGNER_TIMEOUT_SECONDS = 10.0
DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS = 60.0
SIGNER_TOKEN_PATH = "/v1/installation-token"


class SignerClientError(RuntimeError):
    """The signer request failed; messages never carry a token or key."""


@dataclass(frozen=True)
class SignerToken:
    token: str
    expires_at: str

    def __post_init__(self) -> None:
        if not isinstance(self.token, str) or not self.token.strip():
            raise SignerClientError("signer returned no installation token")
        if not isinstance(self.expires_at, str) or not self.expires_at.strip():
            raise SignerClientError("signer returned no token expiry")

    def __repr__(self) -> str:
        return "SignerToken(token=<redacted>, expires_at=%r)" % (
            self.expires_at,
        )


@runtime_checkable
class Transport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> object: ...


@dataclass(frozen=True)
class _Response:
    status: int
    body: bytes = b""
    headers: Mapping[str, str] | None = None


class UrllibTransport:
    """HTTPS-only stdlib transport for the signer endpoint."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> object:
        import urllib.error
        import urllib.request

        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise SignerClientError("the signer endpoint must use HTTPS")
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return _Response(
                    response.status, response.read(), dict(response.headers)
                )
        except urllib.error.HTTPError as error:
            return _Response(error.code, error.read(), {})
        except (urllib.error.URLError, TimeoutError):
            raise SignerClientError("the signer endpoint is unavailable") from None


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            value = int(text)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise SignerClientError(f"{name} must be a positive integer")
    return value


def _base_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SignerClientError("signer URL is required")
    parts = urllib.parse.urlsplit(value.strip())
    if not parts.hostname or parts.username or parts.password:
        raise SignerClientError("signer URL is invalid")
    if parts.query or parts.fragment:
        raise SignerClientError("signer URL must not contain a query or fragment")
    if parts.scheme == "https":
        return value.strip().rstrip("/")
    if parts.scheme == "http" and parts.hostname in {"127.0.0.1", "::1", "localhost"}:
        return value.strip().rstrip("/")
    raise SignerClientError("signer URL must use HTTPS")


def _response_payload(response: object) -> Mapping[str, Any] | None:
    body = getattr(response, "body", b"")
    if isinstance(body, str):
        raw = body.encode("utf-8")
    elif isinstance(body, (bytes, bytearray, memoryview)):
        raw = bytes(body)
    else:
        return None
    if not raw:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, Mapping) else None


class SignerClient:
    """Request one short-lived installation token from the signer service."""

    def __init__(
        self,
        base_url: str,
        service_token: str,
        *,
        transport: Transport | None = None,
        timeout: float = DEFAULT_SIGNER_TIMEOUT_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if not isinstance(service_token, str) or len(service_token) < 16:
            raise SignerClientError(
                "signer service token must be at least 16 characters"
            )
        if timeout <= 0:
            raise SignerClientError("signer timeout must be positive")
        self._base_url = _base_url(base_url)
        self._service_token = service_token
        self._transport = UrllibTransport() if transport is None else transport
        if not callable(getattr(self._transport, "request", None)):
            raise SignerClientError("transport must provide request()")
        self._timeout = float(timeout)
        self._clock = time.time if clock is None else clock

    def installation_token(
        self, app_id: int | str, installation_id: int | str
    ) -> SignerToken:
        app = _positive_int(app_id, "app_id")
        installation = _positive_int(installation_id, "installation_id")
        body = json.dumps(
            {"app_id": app, "installation_id": installation},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        try:
            response = self._transport.request(
                "POST",
                f"{self._base_url}{SIGNER_TOKEN_PATH}",
                {
                    "Authorization": f"Bearer {self._service_token}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                    "User-Agent": "change-harness-control-plane",
                },
                body,
                self._timeout,
            )
        except SignerClientError:
            raise
        except Exception:
            raise SignerClientError("the signer endpoint is unavailable") from None
        status = getattr(response, "status", None)
        payload = _response_payload(response)
        if status != 200 or payload is None:
            raise SignerClientError("the signer returned no installation token")
        token = payload.get("token")
        expires_at = payload.get("expires_at")
        if not isinstance(token, str) or not token.strip():
            raise SignerClientError("the signer returned no installation token")
        if not isinstance(expires_at, str) or not expires_at.strip():
            raise SignerClientError("the signer returned no token expiry")
        return SignerToken(token=token, expires_at=expires_at)

    def __repr__(self) -> str:
        return (
            "SignerClient(base_url=%r, service_token=<redacted>)"
            % self._base_url
        )


__all__ = [
    "DEFAULT_SIGNER_TIMEOUT_SECONDS",
    "DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS",
    "SIGNER_TOKEN_PATH",
    "SignerClient",
    "SignerClientError",
    "SignerToken",
    "Transport",
    "UrllibTransport",
]
