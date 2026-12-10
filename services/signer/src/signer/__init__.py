"""App-key signing boundary for the hosted Change Harness service.

This package is deliberately independent of :mod:`control_plane` and of the
core gate. It holds one GitHub App private key, signs short-lived App JWTs, and
returns installation tokens to the authenticated control plane. The control
plane never receives the private key and never imports a JWT signer.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import stat
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

DEFAULT_JWT_IAT_SKEW_SECONDS = 60
DEFAULT_JWT_TTL_SECONDS = 600
DEFAULT_GITHUB_API_BASE = "https://api.github.com"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8770
MAX_REQUEST_BODY = 8192
SUPPORTED_PATHS = (
    ("GET", "/healthz"),
    ("POST", "/v1/app-jwt"),
    ("POST", "/v1/installation-token"),
)

APP_ID_ENV = ("CHANGE_HARNESS_SIGNER_APP_ID", "CONTROL_PLANE_SIGNER_APP_ID")
KEY_FILE_ENV = (
    "CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY_FILE",
    "CONTROL_PLANE_SIGNER_APP_PRIVATE_KEY_FILE",
)
INLINE_KEY_ENV = (
    "CHANGE_HARNESS_SIGNER_APP_PRIVATE_KEY",
    "CONTROL_PLANE_SIGNER_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "GITHUB_APP_PRIVATE_KEY",
)
SERVICE_TOKEN_ENV = (
    "CHANGE_HARNESS_SIGNER_SERVICE_TOKEN",
    "CONTROL_PLANE_SIGNER_SERVICE_TOKEN",
)
API_BASE_ENV = (
    "CHANGE_HARNESS_SIGNER_GITHUB_API_BASE",
    "CONTROL_PLANE_SIGNER_GITHUB_API_BASE",
)
HOST_ENV = ("CHANGE_HARNESS_SIGNER_HOST", "CONTROL_PLANE_SIGNER_HOST")
PORT_ENV = ("CHANGE_HARNESS_SIGNER_PORT", "CONTROL_PLANE_SIGNER_PORT")


class SignerError(RuntimeError):
    """A signing or token request failed; messages never carry key material."""


class SignerConfigError(SignerError):
    """The signer configuration is incomplete or unsafe."""


class InstallationTokenError(SignerError):
    """The installation token exchange failed; no stale token is returned."""


@dataclass(frozen=True)
class InstallationToken:
    token: str
    expires_at: str

    def __post_init__(self) -> None:
        if not isinstance(self.token, str) or not self.token.strip():
            raise ValueError("token must be a non-empty string")
        if not isinstance(self.expires_at, str) or not self.expires_at.strip():
            raise ValueError("expires_at must be a non-empty string")

    def __repr__(self) -> str:
        return "InstallationToken(token=<redacted>, expires_at=%r)" % (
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


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _clock(clock: Callable[[], float] | None) -> Callable[[], float]:
    return time.time if clock is None else clock


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            value = int(text)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise SignerConfigError(f"{name} must be a positive integer")
    return value


def _lookup(environ: Mapping[str, str], names: tuple[str, ...]) -> str | None:
    for name in names:
        value = environ.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _header(headers: Mapping[str, str], name: str) -> str | None:
    target = name.casefold()
    for key, value in headers.items():
        if isinstance(key, str) and key.casefold() == target:
            return value
    return None


def _iso_now(clock: Callable[[], float]) -> str:
    return datetime.fromtimestamp(clock(), tz=UTC).isoformat()


class AppKeySigner:
    """Hold one RSA App key and sign short-lived RS256 App JWTs."""

    def __init__(
        self,
        app_id: int | str,
        private_key_pem: str | bytes,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._app_id = _positive_int(app_id, "app_id")
        self._clock = _clock(clock)
        self._key = self._load_key(private_key_pem)

    @staticmethod
    def _load_key(private_key_pem: str | bytes) -> rsa.RSAPrivateKey:
        if isinstance(private_key_pem, str):
            data = private_key_pem.encode("utf-8")
        elif isinstance(private_key_pem, (bytes, bytearray, memoryview)):
            data = bytes(private_key_pem)
        else:
            raise SignerConfigError("GitHub App private key is invalid")
        try:
            key = serialization.load_pem_private_key(data, password=None)
        except Exception:
            raise SignerConfigError(
                "GitHub App private key is invalid"
            ) from None
        if not isinstance(key, rsa.RSAPrivateKey):
            raise SignerConfigError(
                "GitHub App private key must be an RSA key"
            )
        return key

    @classmethod
    def from_file(
        cls,
        app_id: int | str,
        path: str | Path,
        clock: Callable[[], float] | None = None,
    ) -> AppKeySigner:
        try:
            data = Path(path).read_bytes()
        except OSError:
            raise SignerConfigError(
                "GitHub App private key file is not readable"
            ) from None
        return cls(app_id, data, clock)

    @property
    def app_id(self) -> int:
        return self._app_id

    def claims(self, *, now: float | None = None) -> dict[str, Any]:
        timestamp = int(self._clock() if now is None else now)
        issued_at = timestamp - DEFAULT_JWT_IAT_SKEW_SECONDS
        return {
            "iat": issued_at,
            "exp": issued_at + DEFAULT_JWT_TTL_SECONDS,
            "iss": self._app_id,
        }

    def jwt(self, *, now: float | None = None) -> str:
        claims = self.claims(now=now)
        header = {"alg": "RS256", "typ": "JWT"}
        encoded_header = _b64url(
            json.dumps(
                header, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        )
        encoded_payload = _b64url(
            json.dumps(
                claims, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        )
        signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
        try:
            signature = self._key.sign(
                signing_input, padding.PKCS1v15(), hashes.SHA256()
            )
        except Exception:
            raise SignerError("GitHub App JWT signing failed") from None
        return f"{encoded_header}.{encoded_payload}.{_b64url(signature)}"

    def expires_at(self, *, now: float | None = None) -> int:
        return int(self.claims(now=now)["exp"])

    def __repr__(self) -> str:
        return f"AppKeySigner(app_id={self._app_id!r}, key=<redacted>)"


class UrllibTransport:
    """HTTPS-only stdlib transport for the GitHub token exchange."""

    def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        if timeout <= 0:
            raise SignerConfigError("timeout must be positive")
        self._timeout = float(timeout)

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float | None = None,
    ) -> object:
        import urllib.error
        import urllib.request

        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname:
            raise InstallationTokenError(
                "the token endpoint must be an HTTPS URL"
            )
        request = urllib.request.Request(
            url, data=body, headers=dict(headers), method=method
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self._timeout if timeout is None else timeout
            ) as response:
                return _TransportResponse(
                    response.status, response.read(), dict(response.headers)
                )
        except urllib.error.HTTPError as error:
            return _TransportResponse(error.code, error.read(), {})
        except (urllib.error.URLError, TimeoutError):
            raise InstallationTokenError(
                "the token endpoint is unavailable"
            ) from None


@dataclass(frozen=True)
class _TransportResponse:
    status: int
    body: bytes = b""
    headers: Mapping[str, str] | None = None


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


class InstallationTokenMinter:
    """Exchange an App JWT for a short-lived installation token."""

    def __init__(
        self,
        signer: AppKeySigner,
        transport: Transport,
        *,
        api_base: str = DEFAULT_GITHUB_API_BASE,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if not isinstance(signer, AppKeySigner):
            raise SignerConfigError("signer must be an AppKeySigner")
        if not callable(getattr(transport, "request", None)):
            raise SignerConfigError("transport must provide request()")
        parts = urlsplit(api_base)
        if parts.scheme != "https" or not parts.hostname:
            raise SignerConfigError("GitHub API base must be an HTTPS URL")
        self._signer = signer
        self._transport = transport
        self._api_base = api_base.rstrip("/")
        self._timeout = float(timeout)
        self._clock = _clock(clock)

    def mint(self, installation_id: int | str) -> InstallationToken:
        installation = _positive_int(installation_id, "installation_id")
        jwt_token = self._signer.jwt()
        url = (
            f"{self._api_base}/app/installations/{installation}"
            "/access_tokens"
        )
        response = self._transport.request(
            "POST",
            url,
            {
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {jwt_token}",
                "User-Agent": "change-harness-signer",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            b"{}",
            self._timeout,
        )
        status = getattr(response, "status", None)
        payload = _response_payload(response)
        if status != 201 or payload is None:
            raise InstallationTokenError(
                "GitHub did not return an installation token"
            )
        token = payload.get("token")
        expires_at = payload.get("expires_at")
        if not isinstance(token, str) or not token.strip():
            raise InstallationTokenError(
                "GitHub did not return an installation token"
            )
        if not isinstance(expires_at, str) or not expires_at.strip():
            raise InstallationTokenError(
                "GitHub did not return a token expiry"
            )
        try:
            datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError:
            raise InstallationTokenError(
                "GitHub returned an invalid token expiry"
            ) from None
        return InstallationToken(token=token, expires_at=expires_at)


class SignerService:
    """Authenticated JSON surface for App JWTs and installation tokens."""

    def __init__(
        self,
        signer: AppKeySigner,
        service_token: str,
        *,
        minter: InstallationTokenMinter | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if not isinstance(signer, AppKeySigner):
            raise SignerConfigError("signer must be an AppKeySigner")
        if not isinstance(service_token, str) or len(service_token) < 16:
            raise SignerConfigError(
                "signer service token must be at least 16 characters"
            )
        if minter is not None and not isinstance(
            minter, InstallationTokenMinter
        ):
            raise SignerConfigError("minter must be an InstallationTokenMinter")
        self._signer = signer
        self._service_token = service_token
        self._minter = minter
        self._clock = _clock(clock)

    @property
    def app_id(self) -> int:
        return self._signer.app_id

    def handle(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str],
        body: bytes | str | None,
    ) -> tuple[int, dict[str, Any]]:
        try:
            return self._handle(method, path, headers, body)
        except Exception:
            return 500, _error("internal_error", "signer request failed")

    def _handle(
        self,
        method: str,
        path: str,
        headers: Mapping[str, str],
        body: bytes | str | None,
    ) -> tuple[int, dict[str, Any]]:
        verb = method.strip().upper() if isinstance(method, str) else ""
        target = urlsplit(path).path if isinstance(path, str) else ""
        if (verb, target) == ("GET", "/healthz"):
            return 200, {"status": "ok"}
        if (verb, target) not in SUPPORTED_PATHS:
            return 404, _error("not_found", "unknown signer endpoint")
        supplied = _header(headers, "Authorization")
        expected = f"Bearer {self._service_token}"
        if not isinstance(supplied, str) or not hmac.compare_digest(
            supplied.encode("utf-8", "surrogateescape"),
            expected.encode("utf-8", "surrogateescape"),
        ):
            return 401, _error("unauthorized", "signer authentication failed")
        raw = _body_bytes(body)
        if raw is None:
            return 413, _error("body_too_large", "request body is too large")
        payload = _json_object(raw)
        if payload is None:
            return 400, _error("invalid_request", "request body must be JSON")
        if target == "/v1/app-jwt":
            return self._app_jwt(payload)
        return self._installation_token(payload)

    def _app_jwt(self, payload: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        unexpected = set(payload) - {"app_id"}
        if unexpected:
            return 422, _error("invalid_request", "request body is invalid")
        if "app_id" in payload:
            try:
                app_id = _positive_int(payload["app_id"], "app_id")
            except SignerConfigError:
                return 422, _error("invalid_request", "app_id is invalid")
            if app_id != self._signer.app_id:
                return 403, _error("forbidden", "app_id is not configured")
        token = self._signer.jwt()
        return 200, {
            "jwt": token,
            "expires_at": self._signer.expires_at(),
        }

    def _installation_token(
        self, payload: Mapping[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        if self._minter is None:
            return 503, _error(
                "unavailable", "installation token minting is not configured"
            )
        unexpected = set(payload) - {"installation_id", "app_id"}
        if unexpected:
            return 422, _error("invalid_request", "request body is invalid")
        if "app_id" in payload:
            try:
                app_id = _positive_int(payload["app_id"], "app_id")
            except SignerConfigError:
                return 422, _error("invalid_request", "app_id is invalid")
            if app_id != self._signer.app_id:
                return 403, _error("forbidden", "app_id is not configured")
        if "installation_id" not in payload:
            return 422, _error(
                "invalid_request", "installation_id is required"
            )
        try:
            minted = self._minter.mint(payload["installation_id"])
        except Exception:
            return 502, _error(
                "upstream_error", "GitHub token exchange failed"
            )
        return 200, {
            "token": minted.token,
            "expires_at": minted.expires_at,
        }


def _body_bytes(body: bytes | str | None) -> bytes | None:
    if body is None:
        return b""
    if isinstance(body, str):
        raw = body.encode("utf-8")
    elif isinstance(body, (bytes, bytearray, memoryview)):
        raw = bytes(body)
    else:
        return None
    return raw if len(raw) <= MAX_REQUEST_BODY else None


def _json_object(raw: bytes) -> Mapping[str, Any] | None:
    if not raw:
        return {}
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, Mapping) else None


def _error(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def build_from_env(
    environ: Mapping[str, str] | None = None,
) -> tuple[SignerService, str, int]:
    env = os.environ if environ is None else environ
    app_id = _lookup(env, APP_ID_ENV)
    if app_id is None:
        raise SignerConfigError("signer app id is required")
    key_file = _lookup(env, KEY_FILE_ENV)
    if key_file is None:
        raise SignerConfigError("signer private-key file is required")
    if _lookup(env, INLINE_KEY_ENV) is not None:
        raise SignerConfigError(
            "inline App private keys are refused; mount a key file instead"
        )
    service_token = _lookup(env, SERVICE_TOKEN_ENV)
    if service_token is None:
        raise SignerConfigError("signer service token is required")
    key_path = Path(key_file)
    if os.name == "posix":
        try:
            mode = key_path.stat().st_mode
        except OSError:
            raise SignerConfigError(
                "signer private-key file is not readable"
            ) from None
        if stat.S_IMODE(mode) & 0o077:
            raise SignerConfigError(
                "signer private-key file must not be group/world readable"
            )
    signer = AppKeySigner.from_file(app_id, key_path)
    api_base = _lookup(env, API_BASE_ENV) or DEFAULT_GITHUB_API_BASE
    minter = InstallationTokenMinter(signer, UrllibTransport(), api_base=api_base)
    service = SignerService(signer, service_token, minter=minter)
    host = _lookup(env, HOST_ENV) or DEFAULT_HOST
    port_text = _lookup(env, PORT_ENV)
    port = DEFAULT_PORT
    if port_text is not None:
        try:
            port = int(port_text)
        except ValueError:
            raise SignerConfigError("signer port must be an integer") from None
    if not 1 <= port <= 65535:
        raise SignerConfigError("signer port is out of range")
    return service, host, port


class _Handler(BaseHTTPRequestHandler):
    server_version = "change-harness-signer/0.1"
    sys_version = ""

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def _dispatch(self, method: str) -> None:
        service = getattr(self.server, "service", None)
        if not isinstance(service, SignerService):
            self._send(500, _error("internal_error", "signer is unavailable"))
            return
        length = self.headers.get("Content-Length")
        try:
            size = int(length) if length is not None else 0
        except ValueError:
            self._send(400, _error("invalid_request", "invalid content length"))
            return
        if size < 0 or size > MAX_REQUEST_BODY:
            self._send(413, _error("body_too_large", "request body is too large"))
            return
        body = self.rfile.read(size) if size else b""
        status, payload = service.handle(
            method, self.path, dict(self.headers.items()), body
        )
        self._send(status, payload)

    def _send(self, status: int, payload: Mapping[str, Any]) -> None:
        body = json.dumps(
            payload, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        sys.stderr.write(
            "%s %s\n" % (self.command, urlsplit(self.path).path)
        )


def create_server(
    service: SignerService, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT
) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), _Handler)
    server.service = service
    return server


def serve(service: SignerService, host: str, port: int) -> None:
    server = create_server(service, host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


__all__ = [
    "APP_ID_ENV",
    "API_BASE_ENV",
    "AppKeySigner",
    "DEFAULT_GITHUB_API_BASE",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "HOST_ENV",
    "INLINE_KEY_ENV",
    "InstallationToken",
    "InstallationTokenError",
    "InstallationTokenMinter",
    "KEY_FILE_ENV",
    "MAX_REQUEST_BODY",
    "PORT_ENV",
    "SERVICE_TOKEN_ENV",
    "SUPPORTED_PATHS",
    "SignerConfigError",
    "SignerError",
    "SignerService",
    "Transport",
    "UrllibTransport",
    "build_from_env",
    "create_server",
    "serve",
]
