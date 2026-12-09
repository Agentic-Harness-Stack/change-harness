"""GitHub App credentials and installation-token acquisition.

The module is standard-library only at import time.  PyJWT (with cryptography)
or cryptography is imported lazily when a JWT must actually be signed, so the
pure control-plane tests and the server skeleton keep working without optional
dependencies.  A caller may inject a ``signer`` callable to avoid both.

The private key and minted installation tokens are never rendered, logged, or
included in an error message.  ``repr()`` shows only the App id and whether a
token is currently cached.
"""

from __future__ import annotations

import base64
import datetime as _datetime
import json
import math
import threading
import time
import urllib.parse
from collections.abc import Callable, Mapping
from typing import Any, Protocol, runtime_checkable

DEFAULT_GITHUB_API_BASE = "https://api.github.com"
DEFAULT_GITHUB_API_VERSION = "2022-11-28"
DEFAULT_USER_AGENT = "change-harness-control-plane"
DEFAULT_JWT_IAT_SKEW_SECONDS = 60
DEFAULT_JWT_TTL_SECONDS = 600
DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS = 60.0
DEFAULT_TIMEOUT_SECONDS = 10.0

Clock = Callable[[], float]
Signer = Callable[..., str]

try:  # Optional dependency; importing this module must always succeed.
    import jwt as _pyjwt
except ImportError:  # pragma: no cover - exercised only where PyJWT is absent
    _pyjwt = None


class CredentialError(RuntimeError):
    """A credential is missing, invalid, or could not be used safely."""


@runtime_checkable
class CredentialTransport(Protocol):
    """The one HTTP operation these credentials need."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> Any:
        ...


def _app_id(value: object) -> int | str:
    if isinstance(value, bool):
        raise CredentialError("GitHub App id is invalid")
    if isinstance(value, int):
        if value <= 0:
            raise CredentialError("GitHub App id is invalid")
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise CredentialError("GitHub App id is invalid")
        if text.isdigit() and int(text) > 0:
            return int(text)
        raise CredentialError("GitHub App id is invalid")
    raise CredentialError("GitHub App id is invalid")


def _private_key(value: object) -> str:
    if isinstance(value, (bytes, bytearray, memoryview)):
        try:
            text = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            raise CredentialError("GitHub App private key is invalid") from None
    elif isinstance(value, str):
        text = value
    else:
        raise CredentialError("GitHub App private key is invalid")
    if not text.strip():
        raise CredentialError("GitHub App private key is invalid")
    return text


def _clock(value: object) -> Clock:
    if not callable(value):
        raise CredentialError("clock must be callable")
    return value


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            value = int(text)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise CredentialError(f"{name} must be a positive integer")
    return value


def _non_negative_float(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CredentialError(f"{name} must be a number")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise CredentialError(f"{name} must be a finite non-negative number")
    return number


def _positive_float(value: object, name: str) -> float:
    number = _non_negative_float(value, name)
    if number <= 0:
        raise CredentialError(f"{name} must be positive")
    return number


def _base_url(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise CredentialError(f"{name} must be an absolute HTTP(S) URL")
    text = value.strip()
    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:
        raise CredentialError(f"{name} must be an absolute HTTP(S) URL") from None
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise CredentialError(f"{name} must be an absolute HTTP(S) URL")
    if parts.username is not None or parts.password is not None:
        raise CredentialError(f"{name} must not embed credentials")
    if parts.query or parts.fragment:
        raise CredentialError(f"{name} must not contain a query or fragment")
    return text.rstrip("/")


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _sign_with_cryptography(claims: Mapping[str, Any], key: str) -> str:
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError:
        raise CredentialError(
            "PyJWT[crypto] or cryptography is required to sign GitHub App JWTs"
        ) from None
    try:
        private_key = serialization.load_pem_private_key(
            key.encode("utf-8"), password=None
        )
        header = _b64url(
            json.dumps(
                {"alg": "RS256", "typ": "JWT"},
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        )
        payload = _b64url(
            json.dumps(
                dict(claims), separators=(",", ":"), sort_keys=True
            ).encode("utf-8")
        )
        signing_input = f"{header}.{payload}".encode("ascii")
        signature = private_key.sign(
            signing_input, padding.PKCS1v15(), hashes.SHA256()
        )
        return f"{header}.{payload}.{_b64url(signature)}"
    except CredentialError:
        raise
    except Exception:
        raise CredentialError("GitHub App JWT signing failed") from None


def _default_signer(claims: Mapping[str, Any], key: str) -> str:
    if _pyjwt is not None:
        try:
            return _pyjwt.encode(dict(claims), key, algorithm="RS256")
        except Exception:
            pass
    return _sign_with_cryptography(claims, key)


def _invoke_signer(
    signer: object, claims: Mapping[str, Any], key: str
) -> str:
    target = signer
    if not callable(target):
        target = getattr(signer, "sign", None)
    if not callable(target):
        raise CredentialError("GitHub App JWT signer is invalid")
    try:
        try:
            result = target(dict(claims), key)
        except TypeError:
            result = target(dict(claims))
    except CredentialError:
        raise
    except Exception:
        raise CredentialError("GitHub App JWT signing failed") from None
    if isinstance(result, (bytes, bytearray, memoryview)):
        try:
            result = bytes(result).decode("ascii")
        except UnicodeDecodeError:
            raise CredentialError(
                "GitHub App JWT signer returned an invalid token"
            ) from None
    if not isinstance(result, str) or not result.strip():
        raise CredentialError(
            "GitHub App JWT signer returned an invalid token"
        )
    return result


class GitHubAppCredentials:
    """Mint the short-lived RS256 JWT that authenticates a GitHub App."""

    def __init__(
        self,
        app_id: int | str,
        private_key_pem: str | bytes,
        clock: Clock | None = None,
        *,
        signer: Signer | object | None = None,
    ) -> None:
        self._app_id = _app_id(app_id)
        self._private_key_pem = _private_key(private_key_pem)
        self._clock = _clock(time.time if clock is None else clock)
        self._signer = signer

    @property
    def app_id(self) -> int | str:
        return self._app_id

    @property
    def clock(self) -> Clock:
        return self._clock

    def claims(self, *, now: float | None = None) -> dict[str, Any]:
        """Return the JWT claims for the current (or supplied) time."""

        timestamp = int(self._clock() if now is None else now)
        issued_at = timestamp - DEFAULT_JWT_IAT_SKEW_SECONDS
        return {
            "iat": issued_at,
            "exp": issued_at + DEFAULT_JWT_TTL_SECONDS,
            "iss": self._app_id,
        }

    def payload(self, *, now: float | None = None) -> dict[str, Any]:
        return self.claims(now=now)

    def jwt(
        self,
        *,
        signer: Signer | object | None = None,
        now: float | None = None,
    ) -> str:
        """Return a signed RS256 JWT.  The private key never leaks."""

        chosen = self._signer if signer is None else signer
        claims = self.claims(now=now)
        if chosen is None:
            return _default_signer(claims, self._private_key_pem)
        return _invoke_signer(chosen, claims, self._private_key_pem)

    def create_jwt(
        self,
        *,
        signer: Signer | object | None = None,
        now: float | None = None,
    ) -> str:
        return self.jwt(signer=signer, now=now)

    def app_jwt(
        self,
        *,
        signer: Signer | object | None = None,
        now: float | None = None,
    ) -> str:
        return self.jwt(signer=signer, now=now)

    def generate_jwt(
        self,
        *,
        signer: Signer | object | None = None,
        now: float | None = None,
    ) -> str:
        return self.jwt(signer=signer, now=now)

    def build_jwt(
        self,
        *,
        signer: Signer | object | None = None,
        now: float | None = None,
    ) -> str:
        return self.jwt(signer=signer, now=now)

    def token(
        self,
        *,
        signer: Signer | object | None = None,
        now: float | None = None,
    ) -> str:
        return self.jwt(signer=signer, now=now)

    def __repr__(self) -> str:
        return (
            f"GitHubAppCredentials(app_id={self._app_id!r}, "
            "private_key=<redacted>)"
        )


class InstallationTokenProvider:
    """Mint and cache GitHub App installation access tokens.

    Tokens are cached per installation until ``expires_at`` minus the safety
    margin.  A refresh failure raises :class:`CredentialError`; a stale token is
    never returned as if it were fresh, and neither the JWT nor the installation
    token appears in an error or ``repr()``.
    """

    def __init__(
        self,
        credentials: GitHubAppCredentials,
        installation_id: int | None = None,
        transport: CredentialTransport | None = None,
        *,
        clock: Clock | None = None,
        api_base: str = DEFAULT_GITHUB_API_BASE,
        safety_margin: float = DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        user_agent: str = DEFAULT_USER_AGENT,
        signer: Signer | object | None = None,
    ) -> None:
        if not isinstance(credentials, GitHubAppCredentials):
            if not callable(getattr(credentials, "jwt", None)):
                raise CredentialError(
                    "credentials must be GitHubAppCredentials"
                )
        if _looks_like_transport(installation_id) and not _looks_like_transport(
            transport
        ):
            installation_id, transport = transport, installation_id
        if transport is None:
            raise CredentialError("transport must provide request()")
        if not callable(getattr(transport, "request", None)):
            raise CredentialError("transport must provide request()")
        self._credentials = credentials
        self._installation_id = (
            None
            if installation_id is None
            else _positive_int(installation_id, "installation_id")
        )
        self._transport = transport
        self._clock = _clock(time.time if clock is None else clock)
        self._api_base = _base_url(api_base, "api_base")
        self._safety_margin = _non_negative_float(
            safety_margin, "safety_margin"
        )
        self._timeout = _positive_float(timeout, "timeout")
        self._user_agent = _credential_text(user_agent, "user_agent")
        self._signer = signer
        self._cache: dict[int, tuple[str, float]] = {}
        self._lock = threading.Lock()

    @property
    def installation_id(self) -> int | None:
        return self._installation_id

    def get_token(self, installation_id: int | None = None) -> str:
        """Return a fresh cached token, minting one when needed."""

        chosen = (
            self._installation_id
            if installation_id is None
            else _positive_int(installation_id, "installation_id")
        )
        if chosen is None:
            raise CredentialError("GitHub installation id is not configured")
        now = float(self._clock())
        with self._lock:
            cached = self._cache.get(chosen)
            if cached is not None:
                token, expiry = cached
                if now < expiry - self._safety_margin:
                    return token
            token, expiry = self._mint(chosen, now)
            self._cache[chosen] = (token, expiry)
            return token

    def token(self, installation_id: int | None = None) -> str:
        return self.get_token(installation_id)

    def installation_token(self, installation_id: int | None = None) -> str:
        return self.get_token(installation_id)

    def mint(self, installation_id: int | None = None) -> str:
        return self.get_token(installation_id)

    def fetch_token(self, installation_id: int | None = None) -> str:
        return self.get_token(installation_id)

    def mint_installation_token(
        self, installation_id: int | None = None
    ) -> str:
        return self.get_token(installation_id)

    def __call__(self, installation_id: int | None = None) -> str:
        return self.get_token(installation_id)

    def invalidate(self, installation_id: int | None = None) -> None:
        with self._lock:
            if installation_id is None:
                self._cache.clear()
            else:
                self._cache.pop(
                    _positive_int(installation_id, "installation_id"), None
                )

    @property
    def cached(self) -> bool:
        return bool(self._cache)

    def _mint(self, installation_id: int, now: float) -> tuple[str, float]:
        try:
            if self._signer is None:
                jwt_token = self._credentials.jwt()
            else:
                jwt_token = self._credentials.jwt(signer=self._signer)
        except CredentialError:
            raise
        except Exception:
            raise CredentialError(
                "GitHub App JWT could not be created"
            ) from None
        url = (
            f"{self._api_base}/app/installations/"
            f"{installation_id}/access_tokens"
        )
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {jwt_token}",
            "User-Agent": self._user_agent,
            "X-GitHub-Api-Version": DEFAULT_GITHUB_API_VERSION,
        }
        try:
            response = self._transport.request(
                "POST", url, headers, None, self._timeout
            )
        except CredentialError:
            raise
        except Exception:
            raise CredentialError(
                "GitHub installation token request failed"
            ) from None
        if isinstance(response, Mapping):
            payload = response
        else:
            status = _response_status(response)
            if status < 200 or status >= 300:
                raise CredentialError(
                    "GitHub installation token request failed with HTTP "
                    f"{status}"
                )
            payload = _response_json(response)
        token = payload.get("token")
        if not isinstance(token, str) or not token.strip():
            raise CredentialError(
                "GitHub installation token response is invalid"
            )
        token = _credential_text(token, "GitHub installation token")
        expiry = _expiry(payload, now)
        return token, expiry

    def __repr__(self) -> str:
        cached = "cached" if self._cache else "empty"
        return (
            "InstallationTokenProvider("
            f"installation_id={self._installation_id!r}, cache={cached})"
        )


def _looks_like_transport(value: object) -> bool:
    return callable(getattr(value, "request", None))


def _credential_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise CredentialError(f"{name} is invalid")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise CredentialError(f"{name} is invalid")
    return value


def _response_status(response: object) -> int:
    status = getattr(response, "status", None)
    if not isinstance(status, int) or isinstance(status, bool):
        status = getattr(response, "status_code", None)
    if isinstance(status, bool) or not isinstance(status, int):
        raise CredentialError(
            "GitHub installation token response is invalid"
        )
    return status


def _response_json(response: object) -> Mapping[str, Any]:
    json_method = getattr(response, "json", None)
    if callable(json_method):
        try:
            value = json_method()
        except Exception:
            value = None
        if isinstance(value, Mapping):
            return value
    body = getattr(response, "body", b"")
    if isinstance(body, Mapping):
        return body
    if body is None:
        raw = b""
    elif isinstance(body, str):
        raw = body.encode("utf-8")
    elif isinstance(body, (bytes, bytearray, memoryview)):
        raw = bytes(body)
    else:
        raise CredentialError(
            "GitHub installation token response is invalid"
        )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise CredentialError(
            "GitHub installation token response is invalid"
        ) from None
    if not isinstance(payload, Mapping):
        raise CredentialError(
            "GitHub installation token response is invalid"
        )
    return payload


def _expiry(payload: Mapping[str, Any], now: float) -> float:
    value = payload.get("expires_at")
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and value >= 0
    ):
        return float(value)
    if isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        try:
            parsed = _datetime.datetime.fromisoformat(text)
        except ValueError:
            raise CredentialError(
                "GitHub installation token expiry is invalid"
            ) from None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=_datetime.timezone.utc)
        return parsed.timestamp()
    expires_in = payload.get("expires_in")
    if (
        isinstance(expires_in, (int, float))
        and not isinstance(expires_in, bool)
        and math.isfinite(float(expires_in))
        and expires_in >= 0
    ):
        return now + float(expires_in)
    raise CredentialError(
        "GitHub installation token expiry is invalid"
    )


__all__ = [
    "CredentialError",
    "CredentialTransport",
    "DEFAULT_GITHUB_API_BASE",
    "DEFAULT_GITHUB_API_VERSION",
    "DEFAULT_JWT_IAT_SKEW_SECONDS",
    "DEFAULT_JWT_TTL_SECONDS",
    "DEFAULT_TIMEOUT_SECONDS",
    "DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS",
    "GitHubAppCredentials",
    "InstallationTokenProvider",
]
