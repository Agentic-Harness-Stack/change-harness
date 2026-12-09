"""Installation-token cache fed by the separate signer service.

This module holds no private key and does not sign JWTs. It receives a
short-lived installation token from a signer client (or any injected token
source) and caches it per installation until ``expires_at`` minus a safety
margin.
"""

from __future__ import annotations

import datetime as _datetime
import math
import threading
import time
from collections.abc import Callable, Mapping
from typing import Protocol, runtime_checkable

DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS = 60.0

Clock = Callable[[], float]


class CredentialError(RuntimeError):
    """A credential is missing, invalid, or could not be used safely."""


@runtime_checkable
class TokenSource(Protocol):
    def installation_token(
        self, app_id: int | str, installation_id: int | str
    ) -> object: ...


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


def _token_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CredentialError("GitHub installation token response is invalid")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise CredentialError("GitHub installation token response is invalid")
    return value


def _expiry_timestamp(value: object) -> float | None:
    if value is None:
        return None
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
                "signer token expiry is invalid"
            ) from None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=_datetime.timezone.utc)
        return parsed.timestamp()
    raise CredentialError("signer token expiry is invalid")


def _source_token(source: object, app_id: int, installation_id: int) -> object:
    method = getattr(source, "installation_token", None)
    if callable(method):
        try:
            return method(app_id, installation_id)
        except TypeError:
            return method(installation_id)
    if callable(source):
        try:
            return source(app_id, installation_id)
        except TypeError:
            return source(installation_id)
    raise CredentialError("signer token source is invalid")


def _response_token(value: object) -> tuple[str, float | None]:
    token_value: object = value
    expiry_value: object = None
    if isinstance(value, Mapping):
        token_value = value.get("token")
        expiry_value = value.get("expires_at")
    else:
        token_attr = getattr(value, "token", None)
        if token_attr is not None:
            token_value = token_attr
            expiry_value = getattr(value, "expires_at", None)
    token = _token_text(token_value)
    return token, _expiry_timestamp(expiry_value)


class InstallationTokenProvider:
    """Cache installation tokens obtained from the signer boundary."""

    def __init__(
        self,
        source: TokenSource | Callable[..., object],
        app_id: int | str,
        installation_id: int | str | None = None,
        *,
        clock: Clock | None = None,
        safety_margin: float = DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS,
    ) -> None:
        if not callable(getattr(source, "installation_token", None)) and not callable(
            source
        ):
            raise CredentialError(
                "source must provide installation_token() or be callable"
            )
        self._source = source
        self._app_id = _positive_int(app_id, "app_id")
        self._installation_id = (
            None
            if installation_id is None
            else _positive_int(installation_id, "installation_id")
        )
        self._clock = time.time if clock is None else clock
        if not callable(self._clock):
            raise CredentialError("clock must be callable")
        self._safety_margin = _non_negative_float(
            safety_margin, "safety_margin"
        )
        self._cache: dict[int, tuple[str, float]] = {}
        self._lock = threading.Lock()

    @property
    def app_id(self) -> int:
        return self._app_id

    @property
    def installation_id(self) -> int | None:
        return self._installation_id

    def get_token(self, installation_id: int | None = None) -> str:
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
            try:
                value = _source_token(self._source, self._app_id, chosen)
            except CredentialError:
                raise
            except Exception:
                raise CredentialError(
                    "signer token request failed"
                ) from None
            token, expiry = _response_token(value)
            if expiry is not None:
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

    def __repr__(self) -> str:
        cached = "cached" if self._cache else "empty"
        return (
            "InstallationTokenProvider("
            f"app_id={self._app_id!r}, "
            f"installation_id={self._installation_id!r}, cache={cached})"
        )


__all__ = [
    "CredentialError",
    "DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS",
    "InstallationTokenProvider",
    "TokenSource",
]
