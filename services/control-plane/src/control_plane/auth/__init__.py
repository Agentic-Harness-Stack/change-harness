"""GitHub OAuth login state and HMAC session tokens.

The module is pure and deterministic: it performs no network I/O, reads no
ambient configuration unless ``from_env`` is called, and takes an injectable
clock and random-byte source.  It provides three pieces of the Remote UI
security foundation:

* a :class:`GitHubOAuthConfig` for the public OAuth client id, redirect URI,
  and the server-side state secret;
* single-use, expiring OAuth ``state`` values with a constant-time signature
  check (:class:`CSRFStateStore`, :meth:`GitHubOAuth.begin_login`,
  :meth:`GitHubOAuth.verify_callback`);
* stateless HMAC session tokens that bind an operator id, a tenant id, an
  expiry, and a nonce (:class:`SessionSigner`).

Only the standard library is used.  Secrets, state values, authorization
codes, and session tokens are never rendered in a ``repr``, an exception
message, or an authorize URL.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable
from urllib.parse import urlencode, urlsplit

GITHUB_AUTHORIZE_ENDPOINT = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_ENDPOINT = "https://github.com/login/oauth/access_token"
GITHUB_API_BASE = "https://api.github.com"
DEFAULT_STATE_TTL_SECONDS = 600
DEFAULT_SESSION_TTL_SECONDS = 3600
DEFAULT_SESSION_IDLE_TTL_SECONDS = 1800
DEFAULT_OAUTH_TIMEOUT_SECONDS = 10.0
DEFAULT_USER_AGENT = "change-harness-control-plane"
STATE_TOKEN_VERSION = 1
SESSION_TOKEN_VERSION = 1
MIN_RANDOM_BYTES = 16
PKCE_VERIFIER_BYTES = 32
PKCE_CHALLENGE_METHOD = "S256"

STATE_PURPOSE = b"change-harness/oauth-state/v1"
SESSION_PURPOSE = b"change-harness/session-token/v1"

CLIENT_ID_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_ID",
    "CONTROL_PLANE_GITHUB_OAUTH_CLIENT_ID",
    "GITHUB_OAUTH_CLIENT_ID",
)
REDIRECT_URI_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_REDIRECT_URI",
    "CONTROL_PLANE_GITHUB_OAUTH_REDIRECT_URI",
    "GITHUB_OAUTH_REDIRECT_URI",
)
STATE_SECRET_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_STATE_SECRET",
    "CONTROL_PLANE_GITHUB_OAUTH_STATE_SECRET",
    "GITHUB_OAUTH_STATE_SECRET",
)
SESSION_SECRET_ENV = (
    "CHANGE_HARNESS_SESSION_SECRET",
    "CONTROL_PLANE_SESSION_SECRET",
    "CHANGE_HARNESS_GITHUB_OAUTH_SESSION_SECRET",
)
CLIENT_SECRET_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_CLIENT_SECRET",
    "CONTROL_PLANE_GITHUB_OAUTH_CLIENT_SECRET",
    "GITHUB_OAUTH_CLIENT_SECRET",
)
SCOPE_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_SCOPE",
    "CONTROL_PLANE_GITHUB_OAUTH_SCOPE",
    "GITHUB_OAUTH_SCOPE",
)
TOKEN_ENDPOINT_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_TOKEN_ENDPOINT",
    "CONTROL_PLANE_GITHUB_OAUTH_TOKEN_ENDPOINT",
    "GITHUB_OAUTH_TOKEN_ENDPOINT",
)
API_BASE_ENV = (
    "CHANGE_HARNESS_GITHUB_API_BASE",
    "CONTROL_PLANE_GITHUB_API_BASE",
    "GITHUB_API_BASE",
)
EXPECTED_ORG_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_ORG",
    "CHANGE_HARNESS_EXPECTED_ORG",
    "CONTROL_PLANE_GITHUB_OAUTH_EXPECTED_ORG",
    "CONTROL_PLANE_EXPECTED_ORG",
    "EXPECTED_ORG",
)
EXPECTED_REPO_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_REPO",
    "CHANGE_HARNESS_EXPECTED_REPO",
    "CONTROL_PLANE_GITHUB_OAUTH_EXPECTED_REPO",
    "CONTROL_PLANE_EXPECTED_REPO",
    "EXPECTED_REPO",
)
EXPECTED_OPERATOR_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_EXPECTED_OPERATOR",
    "CONTROL_PLANE_GITHUB_OAUTH_EXPECTED_OPERATOR",
    "EXPECTED_OPERATOR",
)
PKCE_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_PKCE",
    "CONTROL_PLANE_GITHUB_OAUTH_PKCE",
    "GITHUB_OAUTH_PKCE",
)
STATE_TTL_ENV = (
    "CHANGE_HARNESS_GITHUB_OAUTH_STATE_TTL_SECONDS",
    "CONTROL_PLANE_GITHUB_OAUTH_STATE_TTL_SECONDS",
    "CHANGE_HARNESS_GITHUB_OAUTH_STATE_TTL",
    "CONTROL_PLANE_GITHUB_OAUTH_STATE_TTL",
)
SESSION_TTL_ENV = (
    "CHANGE_HARNESS_SESSION_TTL_SECONDS",
    "CONTROL_PLANE_SESSION_TTL_SECONDS",
    "CHANGE_HARNESS_SESSION_TTL",
    "CONTROL_PLANE_SESSION_TTL",
    "CHANGE_HARNESS_GITHUB_OAUTH_SESSION_TTL_SECONDS",
    "CHANGE_HARNESS_GITHUB_OAUTH_SESSION_TTL",
)
SESSION_IDLE_TTL_ENV = (
    "CHANGE_HARNESS_SESSION_IDLE_TTL_SECONDS",
    "CONTROL_PLANE_SESSION_IDLE_TTL_SECONDS",
    "CHANGE_HARNESS_SESSION_IDLE_TTL",
    "CONTROL_PLANE_SESSION_IDLE_TTL",
    "CHANGE_HARNESS_GITHUB_OAUTH_SESSION_IDLE_TTL_SECONDS",
    "CHANGE_HARNESS_GITHUB_OAUTH_SESSION_IDLE_TTL",
)

_B64_RE = re.compile(r"[A-Za-z0-9_-]+")
_REPOSITORY_RE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*\Z"
)
_CLOCK_ERROR = "clock returned an invalid time"
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"", "0", "false", "no", "off"})


class AuthError(ValueError):
    """Base class for authentication failures; messages carry no secrets."""


class ConfigurationError(AuthError):
    """The OAuth or session configuration is missing or invalid."""


OAuthConfigurationError = ConfigurationError


class OAuthError(AuthError):
    """A login or callback could not be accepted."""


class StateError(OAuthError):
    """An OAuth ``state`` value was rejected."""


class StateMismatchError(StateError):
    """The state is malformed, was not issued, or does not match."""


class StateExpiredError(StateError):
    """The issued state has passed its expiry."""


class StateReplayError(StateError):
    """The state was already consumed; a replay is refused."""


class CallbackError(OAuthError):
    """The authorization code or callback shape is invalid."""


class SessionError(OAuthError):
    """A session token was rejected."""


class SessionInvalidError(SessionError):
    """The session token is malformed, forged, or not signed correctly."""


class SessionExpiredError(SessionError):
    """The session token has passed its expiry."""


class SessionRevokedError(SessionInvalidError):
    """The session was revoked server-side before its expiry."""


class SessionMismatchError(SessionError):
    """The session token is valid but not for the requested tenant/operator."""


class SessionStoreError(SessionError):
    """The durable session store is unavailable; the request fails closed."""


# Compatibility aliases used by callers that prefer the short names.
InvalidStateError = StateMismatchError
ExpiredStateError = StateExpiredError
ReplayStateError = StateReplayError
InvalidSessionError = SessionInvalidError
ExpiredSessionError = SessionExpiredError
RevokedSessionError = SessionRevokedError
AuthConfigurationError = ConfigurationError


def _lookup(environ: Mapping[str, str], names: tuple[str, ...]) -> str | None:
    for name in names:
        value = environ.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _require_text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{label} is required")
    return value


def _require_claim(value: object, label: str, error: type[AuthError]) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value.strip() != value
        or "\n" in value
        or "\r" in value
        or "\x00" in value
    ):
        raise error(f"{label} is invalid")
    return value


def _require_positive_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigurationError(f"{label} must be a positive integer")
    return value


def _require_generation(value: object, label: str, error: type[AuthError]) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise error(f"{label} is invalid")
    return value


def _env_positive_int(
    environ: Mapping[str, str],
    names: tuple[str, ...],
    label: str,
) -> int | None:
    for name in names:
        value = environ.get(name)
        if not isinstance(value, str) or not value.strip():
            continue
        try:
            number = int(value.strip())
        except ValueError:
            raise ConfigurationError(
                f"{label} must be a positive integer"
            ) from None
        if number <= 0:
            raise ConfigurationError(f"{label} must be a positive integer")
        return number
    return None


def _secret_bytes(value: object, label: str) -> bytes:
    if isinstance(value, str):
        data = value.encode("utf-8")
    elif isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
    else:
        raise ConfigurationError(f"{label} must be a string or bytes")
    if not data:
        raise ConfigurationError(f"{label} is required")
    return data


def _derive_key(secret: object, purpose: bytes, label: str) -> bytes:
    return hmac.new(_secret_bytes(secret, label), purpose, hashlib.sha256).digest()


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: object, error: type[AuthError] = OAuthError) -> bytes:
    if not isinstance(value, str) or _B64_RE.fullmatch(value) is None:
        raise error("token encoding is invalid")
    padding = "=" * (-len(value) % 4)
    try:
        return base64.urlsafe_b64decode(value + padding)
    except (binascii.Error, ValueError):
        raise error("token encoding is invalid") from None


def _as_epoch(
    value: object | None = None, clock: Callable[[], object] | None = None
) -> int:
    raw = clock() if value is None and clock is not None else value
    if raw is None:
        return int(time.time())
    if isinstance(raw, bool):
        raise OAuthError(_CLOCK_ERROR)
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        if raw != raw or raw in (float("inf"), float("-inf")):
            raise OAuthError(_CLOCK_ERROR)
        return int(raw)
    if isinstance(raw, datetime):
        moment = raw if raw.tzinfo is not None else raw.replace(tzinfo=UTC)
        return int(moment.timestamp())
    if isinstance(raw, str):
        try:
            moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            raise OAuthError(
                "time value is not a valid ISO-8601 timestamp"
            ) from None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return int(moment.timestamp())
    raise OAuthError(_CLOCK_ERROR)


def _check_http_url(value: str, label: str) -> str:
    candidate = _require_text(value, label)
    try:
        parts = urlsplit(candidate)
    except ValueError:
        raise ConfigurationError(f"{label} is not a valid URL") from None
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ConfigurationError(f"{label} must be an absolute http(s) URL")
    if any(character.isspace() for character in candidate):
        raise ConfigurationError(f"{label} must not contain whitespace")
    return candidate


def _optional_text(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _require_claim(value, label, ConfigurationError)


def _repository_name(value: object, label: str = "repository") -> str | None:
    if value is None:
        return None
    text = _require_claim(value, label, ConfigurationError)
    if _REPOSITORY_RE.fullmatch(text) is None:
        raise ConfigurationError(f"{label} must be an owner/repo name")
    return text


def _optional_bool(value: object, label: str) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in _TRUE_VALUES:
            return True
        if normalized in _FALSE_VALUES:
            return False
    raise ConfigurationError(f"{label} must be a boolean")


def _positive_float(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigurationError(f"{label} must be a positive number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")) or number <= 0:
        raise ConfigurationError(f"{label} must be a positive number")
    return number


def _random_b64(random_bytes: Callable[[int], bytes], length: int, label: str) -> str:
    try:
        data = random_bytes(length)
    except Exception:
        raise OAuthError(f"{label} source failed") from None
    if not isinstance(data, (bytes, bytearray, memoryview)) or not data:
        raise OAuthError(f"{label} source failed")
    return _b64encode(bytes(data))


@dataclass(frozen=True)
class PKCEPair:
    """A PKCE verifier and its S256 challenge; the verifier stays server-side."""

    verifier: str = field(repr=False)
    challenge: str
    method: str = PKCE_CHALLENGE_METHOD

    def __repr__(self) -> str:
        return f"PKCEPair(challenge={self.challenge!r}, method={self.method!r})"


def create_pkce(
    random_bytes: Callable[[int], bytes] | None = None,
) -> PKCEPair:
    """Create a verifier/challenge pair for the authorization-code flow."""

    source = random_bytes or secrets.token_bytes
    verifier = _random_b64(source, PKCE_VERIFIER_BYTES, "PKCE verifier")
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return PKCEPair(verifier=verifier, challenge=_b64encode(digest))


@dataclass(frozen=True)
class GitHubOAuthConfig:
    """Public GitHub OAuth client and server-side signing configuration.

    ``state_secret`` and ``session_secret`` are kept out of ``repr``.  The
    session key is derived from ``session_secret`` when supplied, otherwise
    from ``state_secret`` with a distinct HMAC purpose label, so a deployment
    can hold one secret without reusing it directly for two token types.
    """

    client_id: str
    redirect_uri: str
    state_secret: str | bytes = field(repr=False)
    session_secret: str | bytes | None = field(default=None, repr=False)
    client_secret: str | bytes | None = field(default=None, repr=False)
    scope: str = "read:user"
    authorize_endpoint: str = GITHUB_AUTHORIZE_ENDPOINT
    token_endpoint: str = GITHUB_TOKEN_ENDPOINT
    api_base: str = GITHUB_API_BASE
    expected_org: str | None = None
    expected_repo: str | None = None
    expected_operator: str | None = None
    pkce: bool = True
    timeout_seconds: float = DEFAULT_OAUTH_TIMEOUT_SECONDS
    user_agent: str = DEFAULT_USER_AGENT
    state_ttl_seconds: int = DEFAULT_STATE_TTL_SECONDS
    session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS
    session_idle_ttl_seconds: int = DEFAULT_SESSION_IDLE_TTL_SECONDS

    def __post_init__(self) -> None:
        _require_text(self.client_id, "GitHub OAuth client id")
        _check_http_url(self.redirect_uri, "GitHub OAuth redirect URI")
        _check_http_url(
            self.authorize_endpoint, "GitHub OAuth authorize endpoint"
        )
        _check_http_url(self.token_endpoint, "GitHub OAuth token endpoint")
        _check_http_url(self.api_base, "GitHub API base")
        _secret_bytes(self.state_secret, "GitHub OAuth state secret")
        if self.session_secret is not None:
            _secret_bytes(self.session_secret, "session secret")
        if self.client_secret is not None:
            _secret_bytes(self.client_secret, "GitHub OAuth client secret")
        if not isinstance(self.scope, str):
            raise ConfigurationError("GitHub OAuth scope must be a string")
        _optional_text(self.expected_org, "expected_org")
        _repository_name(self.expected_repo, "expected_repo")
        _optional_text(self.expected_operator, "expected_operator")
        _optional_bool(self.pkce, "pkce")
        _positive_float(self.timeout_seconds, "timeout_seconds")
        _require_text(self.user_agent, "GitHub user agent")
        _require_positive_int(self.state_ttl_seconds, "state_ttl_seconds")
        _require_positive_int(self.session_ttl_seconds, "session_ttl_seconds")
        _require_positive_int(
            self.session_idle_ttl_seconds, "session_idle_ttl_seconds"
        )

    @property
    def state_key(self) -> bytes:
        return _derive_key(
            self.state_secret, STATE_PURPOSE, "GitHub OAuth state secret"
        )

    @property
    def session_key(self) -> bytes:
        secret = (
            self.state_secret
            if self.session_secret is None
            else self.session_secret
        )
        return _derive_key(secret, SESSION_PURPOSE, "session secret")

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        state_ttl_seconds: int = DEFAULT_STATE_TTL_SECONDS,
        session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
        session_idle_ttl_seconds: int = DEFAULT_SESSION_IDLE_TTL_SECONDS,
    ) -> GitHubOAuthConfig:
        env = os.environ if environ is None else environ
        configured_state_ttl = _env_positive_int(
            env, STATE_TTL_ENV, "state_ttl_seconds"
        )
        configured_session_ttl = _env_positive_int(
            env, SESSION_TTL_ENV, "session_ttl_seconds"
        )
        configured_idle_ttl = _env_positive_int(
            env, SESSION_IDLE_TTL_ENV, "session_idle_ttl_seconds"
        )
        return cls(
            client_id=_lookup(env, CLIENT_ID_ENV) or "",
            redirect_uri=_lookup(env, REDIRECT_URI_ENV) or "",
            state_secret=_lookup(env, STATE_SECRET_ENV) or "",
            session_secret=_lookup(env, SESSION_SECRET_ENV),
            client_secret=_lookup(env, CLIENT_SECRET_ENV),
            scope=_lookup(env, SCOPE_ENV) or "read:user",
            authorize_endpoint=(
                _lookup(env, ("GITHUB_AUTHORIZE_ENDPOINT",))
                or GITHUB_AUTHORIZE_ENDPOINT
            ),
            token_endpoint=(
                _lookup(env, TOKEN_ENDPOINT_ENV) or GITHUB_TOKEN_ENDPOINT
            ),
            api_base=_lookup(env, API_BASE_ENV) or GITHUB_API_BASE,
            expected_org=_lookup(env, EXPECTED_ORG_ENV),
            expected_repo=_lookup(env, EXPECTED_REPO_ENV),
            expected_operator=_lookup(env, EXPECTED_OPERATOR_ENV),
            pkce=(
                True
                if _lookup(env, PKCE_ENV) is None
                else _optional_bool(_lookup(env, PKCE_ENV), "pkce")
            ),
            state_ttl_seconds=(
                configured_state_ttl
                if configured_state_ttl is not None
                else state_ttl_seconds
            ),
            session_ttl_seconds=(
                configured_session_ttl
                if configured_session_ttl is not None
                else session_ttl_seconds
            ),
            session_idle_ttl_seconds=(
                configured_idle_ttl
                if configured_idle_ttl is not None
                else session_idle_ttl_seconds
            ),
        )


OAuthConfig = GitHubOAuthConfig
AuthConfig = GitHubOAuthConfig
GitHubOAuthSettings = GitHubOAuthConfig


def _state_signature(key: bytes, payload_b64: str) -> str:
    message = STATE_PURPOSE + b"." + payload_b64.encode("ascii")
    return _b64encode(hmac.new(key, message, hashlib.sha256).digest())


def _session_signature(key: bytes, payload_b64: str) -> str:
    message = SESSION_PURPOSE + b"." + payload_b64.encode("ascii")
    return _b64encode(hmac.new(key, message, hashlib.sha256).digest())


@dataclass
class _StateRecord:
    expires_at: int
    used: bool = False
    payload: dict[str, object] = field(default_factory=dict)


@runtime_checkable
class OAuthStateBackend(Protocol):
    """Raw storage interface for durable single-use OAuth state.

    SQLite (:class:`control_plane.persistence.Store`) implements this today.  A
    future shared store (for example Postgres or Redis) implements the same
    four methods and can be passed to :class:`SQLiteOAuthStateStore` without
    changing the auth or UI layers.  Implementations must persist only a hash
    of the state value, consume atomically, and fail closed on errors.
    """

    def save_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
        provider: str | None = None,
        ttl_seconds: int = 600,
        created_at: object | None = None,
        payload: Mapping[str, object] | None = None,
    ) -> object: ...

    def get_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
    ) -> Mapping[str, object] | None: ...

    def consume_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
    ) -> Mapping[str, object] | None: ...

    def delete_oauth_state(
        self,
        state: object,
        *,
        tenant_id: str | None = None,
    ) -> bool: ...


@runtime_checkable
class SessionBackend(Protocol):
    """Raw storage interface for durable session records.

    The token itself is an HMAC claim set; this backend stores only a hash of
    it plus tenant/operator/repository claims, idle and absolute expiry, a
    revocation timestamp, and an optional CSRF hash.  A future shared store
    implements the same methods.  ``revoke_all_sessions`` is required for the
    revoke-all API; callers fail closed when it is unavailable.
    """

    def save_session(
        self,
        session_token: object,
        tenant_id: str,
        *,
        operator_id: str | None = None,
        repo_id: str | None = None,
        idle_ttl_seconds: int = 1_800,
        absolute_ttl_seconds: int = 28_800,
        csrf_token: object | None = None,
        issued_at: object | None = None,
    ) -> Mapping[str, object]: ...

    def get_session_record(
        self,
        session_token: object,
        *,
        tenant_id: str | None = None,
    ) -> Mapping[str, object] | None: ...

    def revoke_session(
        self,
        session_token: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
    ) -> bool: ...

    def revoke_all_sessions(
        self,
        *,
        tenant_id: str | None = None,
        operator_id: str | None = None,
        now: object | None = None,
    ) -> int: ...


OAuthStateStoreBackend = OAuthStateBackend
OAuthStateStoreBackendProtocol = OAuthStateBackend
StateStoreBackend = OAuthStateBackend
StateBackend = OAuthStateBackend
OAuthStateStoreProtocol = OAuthStateBackend
SessionStoreBackend = SessionBackend
SessionStoreBackendProtocol = SessionBackend
SessionBackendProtocol = SessionBackend
SessionStoreProtocol = SessionBackend


class CSRFStateStore:
    """Single-use, expiring state records for one OAuth client process.

    The store is intentionally in-memory: losing it on restart fails closed
    (states become unknown), while a replay of a consumed state raises
    :class:`StateReplayError`.  Lookup compares the full stored state in
    constant time rather than relying on dict equality.  An optional payload
    carries non-secret server-side state such as a PKCE verifier; it is never
    placed in the state string or the browser URL.

    Production deployments should pass :class:`SQLiteOAuthStateStore` instead
    so state survives restarts and is shared across processes.
    """

    def __init__(
        self,
        *,
        clock: Callable[[], object] | None = None,
    ) -> None:
        self._clock = clock
        self._records: dict[str, _StateRecord] = {}

    def __len__(self) -> int:
        return len(self._records)

    def remember(
        self,
        state: str,
        expires_at: int,
        payload: Mapping[str, object] | None = None,
    ) -> None:
        if not isinstance(state, str) or not state:
            raise StateMismatchError("OAuth state is invalid")
        if isinstance(expires_at, bool) or not isinstance(expires_at, int):
            raise StateMismatchError("OAuth state expiry is invalid")
        if payload is not None and not isinstance(payload, Mapping):
            raise StateMismatchError("OAuth state payload is invalid")
        if self._find(state) is not None:
            raise StateMismatchError("OAuth state was already issued")
        self._records[state] = _StateRecord(
            expires_at=expires_at,
            payload=dict(payload) if payload is not None else {},
        )

    def _find(self, state: str) -> tuple[str, _StateRecord] | None:
        match: tuple[str, _StateRecord] | None = None
        for candidate, record in self._records.items():
            if hmac.compare_digest(candidate, state):
                match = (candidate, record)
        return match

    def consume_record(
        self, state: object, *, now: object | None = None
    ) -> tuple[int, dict[str, object]]:
        if not isinstance(state, str) or not state:
            raise StateMismatchError("OAuth state is missing")
        current = _as_epoch(now, self._clock)
        match = self._find(state)
        if match is None:
            raise StateMismatchError("OAuth state was not issued by this server")
        _, record = match
        if record.used:
            raise StateReplayError("OAuth state was already used")
        if current >= record.expires_at:
            raise StateExpiredError("OAuth state has expired")
        record.used = True
        return record.expires_at, dict(record.payload)

    def consume(self, state: object, *, now: object | None = None) -> int:
        expires_at, _ = self.consume_record(state, now=now)
        return expires_at

    def consume_payload(
        self, state: object, *, now: object | None = None
    ) -> dict[str, object]:
        _, payload = self.consume_record(state, now=now)
        return payload

    def is_used(self, state: str) -> bool:
        match = self._find(state)
        return match is not None and match[1].used

    def clear(self) -> None:
        self._records.clear()


StateStore = CSRFStateStore
OAuthStateStore = CSRFStateStore


class LoginStart(str):
    """The issued state plus the authorize URL built for the browser.

    It subclasses ``str`` so callers may pass the value directly wherever the
    raw state string is expected; ``.state`` and ``.authorize_url`` are also
    available.  ``repr`` redacts the state.
    """

    authorize_url: str
    expires_at: int
    code_verifier: str
    code_challenge: str
    code_challenge_method: str

    def __new__(
        cls,
        state: str,
        authorize_url: str,
        expires_at: int,
        code_verifier: str = "",
        code_challenge: str = "",
        method: str = "",
    ) -> LoginStart:
        instance = super().__new__(cls, state)
        instance.authorize_url = authorize_url
        instance.expires_at = expires_at
        instance.code_verifier = code_verifier
        instance.code_challenge = code_challenge
        instance.code_challenge_method = method
        return instance

    @property
    def state(self) -> str:
        return str(self)

    @property
    def url(self) -> str:
        return self.authorize_url

    def __repr__(self) -> str:
        return (
            f"LoginStart(state=<redacted>, expires_at={self.expires_at}, "
            "authorize_url=<redacted>)"
        )


class Callback(str):
    """The verified authorization code, with its state and issue time.

    It subclasses ``str`` so a caller that only needs the code can treat the
    result as one.  ``repr`` redacts both the code and the state.
    """

    state: str
    issued_at: int
    code_verifier: str
    code_challenge: str

    def __new__(
        cls,
        code: str,
        state: str,
        issued_at: int,
        code_verifier: str = "",
        code_challenge: str = "",
    ) -> Callback:
        instance = super().__new__(cls, code)
        instance.state = state
        instance.issued_at = issued_at
        instance.code_verifier = code_verifier
        instance.code_challenge = code_challenge
        return instance

    @property
    def code(self) -> str:
        return str(self)

    def __repr__(self) -> str:
        return "Callback(code=<redacted>, state=<redacted>)"


@dataclass(frozen=True)
class Session:
    """Claims carried by a verified session token."""

    operator_id: str
    tenant_id: str
    expires_at: int
    nonce: str = ""
    issued_at: int = 0
    version: int = SESSION_TOKEN_VERSION
    repo_id: str | None = None
    generation: int = 0

    @property
    def exp(self) -> int:
        return self.expires_at

    @property
    def expiry(self) -> int:
        return self.expires_at

    @property
    def operator(self) -> str:
        return self.operator_id

    @property
    def tenant(self) -> str:
        return self.tenant_id

    @property
    def repo(self) -> str | None:
        return self.repo_id

    @property
    def repository(self) -> str | None:
        return self.repo_id

    def expired(self, *, now: object | None = None) -> bool:
        return _as_epoch(now) >= self.expires_at

    def to_dict(self) -> dict[str, object]:
        return {
            "v": self.version,
            "operator_id": self.operator_id,
            "tenant_id": self.tenant_id,
            "exp": self.expires_at,
            "iat": self.issued_at,
            "nonce": self.nonce,
            "repo_id": self.repo_id,
            "gen": self.generation,
        }

    def as_dict(self) -> dict[str, object]:
        return self.to_dict()

    def __getitem__(self, key: str) -> object:
        return self.to_dict()[key]

    def get(self, key: str, default: object = None) -> object:
        return self.to_dict().get(key, default)


SessionClaims = Session
SessionToken = Session


class SessionSigner:
    """Issue and verify HMAC session tokens without server-side state."""

    def __init__(
        self,
        secret: str | bytes | bytearray | memoryview,
        *,
        ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
        clock: Callable[[], object] | None = None,
        random_bytes: Callable[[int], bytes] | None = None,
    ) -> None:
        self._key = _derive_key(secret, SESSION_PURPOSE, "session secret")
        self._ttl_seconds = _require_positive_int(
            ttl_seconds, "session_ttl_seconds"
        )
        self._clock = clock
        self._random_bytes = random_bytes or secrets.token_bytes

    @property
    def ttl_seconds(self) -> int:
        return self._ttl_seconds

    def _nonce(self) -> str:
        try:
            data = self._random_bytes(MIN_RANDOM_BYTES)
        except Exception:
            raise SessionInvalidError("session nonce source failed") from None
        if not isinstance(data, (bytes, bytearray, memoryview)) or not data:
            raise SessionInvalidError("session nonce source failed")
        return _b64encode(bytes(data))

    def issue(
        self,
        operator_id: str | None = None,
        tenant_id: str | None = None,
        *,
        operator: str | None = None,
        tenant: str | None = None,
        repo_id: str | None = None,
        repo: str | None = None,
        repository: str | None = None,
        target: str | None = None,
        ttl_seconds: int | None = None,
        ttl: int | None = None,
        now: object | None = None,
        nonce: str | None = None,
        generation: int = 0,
    ) -> str:
        if ttl_seconds is None and ttl is not None:
            ttl_seconds = ttl
        operator_value = _require_claim(
            operator_id if operator_id is not None else operator,
            "operator id",
            SessionInvalidError,
        )
        tenant_value = _require_claim(
            tenant_id if tenant_id is not None else tenant,
            "tenant id",
            SessionInvalidError,
        )
        repo_value = None
        for candidate in (repo_id, repo, repository, target):
            if candidate is None:
                continue
            repo_value = _require_claim(
                candidate, "repository", SessionInvalidError
            )
            break
        ttl = (
            self._ttl_seconds
            if ttl_seconds is None
            else _require_positive_int(ttl_seconds, "session_ttl_seconds")
        )
        current = _as_epoch(now, self._clock)
        nonce_value = (
            _require_claim(nonce, "session nonce", SessionInvalidError)
            if nonce is not None
            else self._nonce()
        )
        generation_value = _require_generation(
            generation, "session generation", SessionInvalidError
        )
        payload = {
            "v": SESSION_TOKEN_VERSION,
            "operator_id": operator_value,
            "tenant_id": tenant_value,
            "exp": current + ttl,
            "iat": current,
            "nonce": nonce_value,
            "repo_id": repo_value,
            "gen": generation_value,
        }
        payload_b64 = _b64encode(_canonical_bytes(payload))
        signature = _session_signature(self._key, payload_b64)
        return f"{payload_b64}.{signature}"

    def issue_session(
        self,
        operator_id: str | None = None,
        tenant_id: str | None = None,
        *,
        operator: str | None = None,
        tenant: str | None = None,
        repo_id: str | None = None,
        repo: str | None = None,
        repository: str | None = None,
        target: str | None = None,
        ttl_seconds: int | None = None,
        ttl: int | None = None,
        now: object | None = None,
        nonce: str | None = None,
        generation: int = 0,
    ) -> str:
        return self.issue(
            operator_id,
            tenant_id,
            operator=operator,
            tenant=tenant,
            repo_id=repo_id,
            repo=repo,
            repository=repository,
            target=target,
            ttl_seconds=ttl_seconds,
            ttl=ttl,
            now=now,
            nonce=nonce,
            generation=generation,
        )

    def verify(
        self,
        token: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
        required_operator: str | None = None,
        required_repo: str | None = None,
        required_repository: str | None = None,
    ) -> Session:
        if not isinstance(token, str) or not token or "\n" in token or "\r" in token:
            raise SessionInvalidError("session token is invalid")
        parts = token.split(".")
        if len(parts) != 2:
            raise SessionInvalidError("session token is invalid")
        payload_b64, supplied_signature = parts
        payload_bytes = _b64decode(payload_b64, SessionInvalidError)
        expected_signature = _session_signature(self._key, payload_b64)
        if not hmac.compare_digest(expected_signature, supplied_signature):
            raise SessionInvalidError("session token signature does not match")
        try:
            payload = json.loads(payload_bytes)
        except (UnicodeDecodeError, ValueError):
            raise SessionInvalidError("session token claims are invalid") from None
        if not isinstance(payload, dict):
            raise SessionInvalidError("session token claims are invalid")
        if payload.get("v") != SESSION_TOKEN_VERSION:
            raise SessionInvalidError("session token version is invalid")
        operator_value = payload.get("operator_id")
        tenant_value = payload.get("tenant_id")
        expires_at = payload.get("exp")
        issued_at = payload.get("iat", 0)
        nonce = payload.get("nonce")
        repo_value = payload.get("repo_id")
        generation = payload.get("gen", 0)
        if (
            not isinstance(operator_value, str)
            or not operator_value
            or not isinstance(tenant_value, str)
            or not tenant_value
            or isinstance(expires_at, bool)
            or not isinstance(expires_at, int)
            or isinstance(issued_at, bool)
            or not isinstance(issued_at, int)
            or not isinstance(nonce, str)
            or not nonce
            or isinstance(generation, bool)
            or not isinstance(generation, int)
            or generation < 0
            or (
                repo_value is not None
                and (not isinstance(repo_value, str) or not repo_value)
            )
        ):
            raise SessionInvalidError("session token claims are invalid")
        current = _as_epoch(now, self._clock)
        if current >= expires_at:
            raise SessionExpiredError("session token has expired")
        if required_tenant is not None and required_tenant != tenant_value:
            raise SessionMismatchError(
                "session token is not valid for the required tenant"
            )
        if required_operator is not None and required_operator != operator_value:
            raise SessionMismatchError(
                "session token is not valid for the required operator"
            )
        required = (
            required_repo
            if required_repo is not None
            else required_repository
        )
        if required is not None and (
            not isinstance(repo_value, str)
            or required.casefold() != repo_value.casefold()
        ):
            raise SessionMismatchError(
                "session token is not valid for the required repository"
            )
        return Session(
            operator_id=operator_value,
            tenant_id=tenant_value,
            expires_at=expires_at,
            nonce=nonce,
            issued_at=issued_at,
            repo_id=repo_value,
            generation=generation,
        )

    def verify_session(
        self,
        token: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
        required_operator: str | None = None,
        required_repo: str | None = None,
        required_repository: str | None = None,
    ) -> Session:
        return self.verify(
            token,
            now=now,
            required_tenant=required_tenant,
            required_operator=required_operator,
            required_repo=required_repo,
            required_repository=required_repository,
        )


SessionManager = SessionSigner


class SQLiteOAuthStateStore:
    """Durable single-use OAuth state backed by the control-plane SQLite store.

    The database keeps only the SHA-256 hash of the state value; the raw state
    is never persisted.  Replays, unknown states, expiry, and store failures
    all raise fixed :class:`StateError` subclasses with no secret material.
    """

    def __init__(
        self,
        store: object,
        *,
        tenant_id: str | None = None,
        provider: str = "github",
        clock: Callable[[], object] | None = None,
    ) -> None:
        for name in (
            "save_oauth_state",
            "get_oauth_state",
            "consume_oauth_state",
            "delete_oauth_state",
        ):
            if not callable(getattr(store, name, None)):
                raise ConfigurationError(
                    "state store must provide save_oauth_state(), "
                    "get_oauth_state(), consume_oauth_state(), and "
                    "delete_oauth_state()"
                )
        self._store = store
        self._tenant_id = tenant_id
        self._provider = provider
        self._clock = clock

    def _load(self, state: object, *, now: object | None) -> tuple[int, dict[str, object]]:
        current = _as_epoch(now, self._clock)
        try:
            row = self._store.get_oauth_state(
                state, tenant_id=self._tenant_id
            )
        except Exception:
            raise StateError("OAuth state store is unavailable") from None
        if row is None:
            raise StateMismatchError("OAuth state was not issued by this server")
        if row.get("consumed_at") is not None:
            raise StateReplayError("OAuth state was already used")
        try:
            expires_at = _as_epoch(row.get("expires_at"))
        except OAuthError:
            raise StateError("OAuth state store is unavailable") from None
        if current >= expires_at:
            try:
                self._store.delete_oauth_state(
                    state, tenant_id=self._tenant_id
                )
            except Exception:
                pass
            raise StateExpiredError("OAuth state has expired")
        return expires_at, dict(row.get("payload") or {})

    def remember(
        self,
        state: str,
        expires_at: int,
        payload: Mapping[str, object] | None = None,
    ) -> None:
        current = _as_epoch(None, self._clock)
        if isinstance(expires_at, bool) or not isinstance(expires_at, int):
            raise StateMismatchError("OAuth state expiry is invalid")
        ttl = expires_at - current
        if ttl <= 0:
            raise StateExpiredError("OAuth state has expired")
        try:
            self._store.save_oauth_state(
                state,
                tenant_id=self._tenant_id,
                provider=self._provider,
                ttl_seconds=ttl,
                created_at=current,
                payload={} if payload is None else payload,
            )
        except Exception:
            raise StateError("OAuth state could not be recorded") from None

    def _consume(
        self, state: object, *, now: object | None
    ) -> tuple[int, dict[str, object]]:
        expires_at, payload = self._load(state, now=now)
        current = _as_epoch(now, self._clock)
        try:
            consumed = self._store.consume_oauth_state(
                state, tenant_id=self._tenant_id, now=current
            )
        except Exception:
            raise StateError("OAuth state store is unavailable") from None
        if consumed is None:
            raise StateReplayError("OAuth state was already used")
        consumed_payload = consumed.get("payload")
        return expires_at, (
            dict(consumed_payload)
            if isinstance(consumed_payload, Mapping)
            else payload
        )

    def consume_record(
        self, state: object, *, now: object | None = None
    ) -> tuple[int, dict[str, object]]:
        return self._consume(state, now=now)

    def consume(self, state: object, *, now: object | None = None) -> int:
        expires_at, _ = self._consume(state, now=now)
        return expires_at

    def consume_payload(
        self, state: object, *, now: object | None = None
    ) -> dict[str, object]:
        _, payload = self._consume(state, now=now)
        return payload

    def is_used(self, state: str) -> bool:
        try:
            row = self._store.get_oauth_state(
                state, tenant_id=self._tenant_id
            )
        except Exception:
            return True
        return row is not None and row.get("consumed_at") is not None

    def clear(self) -> None:
        """Durable state is removed by expiry/pruning, never by a process."""

    @property
    def backend(self) -> object:
        """The underlying state backend (SQLite now, shared store later)."""

        return self._store


DurableOAuthStateStore = SQLiteOAuthStateStore
SQLiteStateStore = SQLiteOAuthStateStore
StoreBackedOAuthStateStore = SQLiteOAuthStateStore
DurableStateStore = SQLiteOAuthStateStore


class SQLiteSessionStore:
    """Durable session records used for revocation and expiry checks."""

    def __init__(
        self,
        store: object,
        *,
        clock: Callable[[], object] | None = None,
        idle_ttl_seconds: int = DEFAULT_SESSION_IDLE_TTL_SECONDS,
    ) -> None:
        if not callable(getattr(store, "save_session", None)) or not callable(
            getattr(store, "revoke_session", None)
        ):
            raise ConfigurationError(
                "session store must provide save_session() and "
                "revoke_session()"
            )
        if not callable(getattr(store, "get_session_record", None)) and not callable(
            getattr(store, "get_session", None)
        ):
            raise ConfigurationError(
                "session store must provide get_session_record() or "
                "get_session()"
            )
        self._store = store
        self._clock = clock
        self._idle_ttl_seconds = _require_positive_int(
            idle_ttl_seconds, "session_idle_ttl_seconds"
        )

    def save(
        self,
        session_token: object,
        tenant_id: str,
        operator_id: str,
        *,
        ttl_seconds: int,
        repo_id: str | None = None,
        now: object | None = None,
        csrf_token: object | None = None,
    ) -> object:
        current = _as_epoch(now, self._clock)
        try:
            return self._store.save_session(
                session_token,
                tenant_id,
                operator_id=operator_id,
                repo_id=repo_id,
                idle_ttl_seconds=min(ttl_seconds, self._idle_ttl_seconds),
                absolute_ttl_seconds=ttl_seconds,
                csrf_token=csrf_token,
                issued_at=current,
            )
        except Exception:
            raise SessionStoreError("session could not be recorded") from None

    def inspect(
        self,
        session_token: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
        touch: bool = False,
    ) -> object | None:
        current = _as_epoch(now, self._clock)
        if touch and callable(getattr(self._store, "get_session", None)):
            try:
                live = self._store.get_session(
                    session_token,
                    tenant_id=tenant_id,
                    now=current,
                    touch_idle=True,
                    idle_ttl_seconds=self._idle_ttl_seconds,
                )
            except TypeError:
                live = None
            except Exception:
                raise SessionStoreError("session store is unavailable") from None
            if live is not None:
                return live
        try:
            if callable(getattr(self._store, "get_session_record", None)):
                return self._store.get_session_record(
                    session_token, tenant_id=tenant_id
                )
            return self._store.get_session(
                session_token, tenant_id=tenant_id
            )
        except Exception:
            raise SessionStoreError("session store is unavailable") from None

    def revoke(
        self,
        session_token: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
    ) -> bool:
        current = _as_epoch(now, self._clock)
        try:
            return bool(
                self._store.revoke_session(
                    session_token, tenant_id=tenant_id, now=current
                )
            )
        except Exception:
            raise SessionStoreError("session store is unavailable") from None

    def revoke_all(
        self,
        *,
        tenant_id: str | None = None,
        operator_id: str | None = None,
        now: object | None = None,
    ) -> int:
        current = _as_epoch(now, self._clock)
        revoke_all = getattr(self._store, "revoke_all_sessions", None)
        if not callable(revoke_all):
            raise SessionStoreError(
                "session store does not support revoke-all"
            )
        try:
            count = revoke_all(
                tenant_id=tenant_id,
                operator_id=operator_id,
                now=current,
            )
        except SessionError:
            raise
        except Exception:
            raise SessionStoreError("session store is unavailable") from None
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise SessionStoreError("session store is unavailable")
        return count

    @property
    def backend(self) -> object:
        """The underlying session backend (SQLite now, shared store later)."""

        return self._store


DurableSessionStore = SQLiteSessionStore
SQLiteSessionStateStore = SQLiteSessionStore
StoreBackedSessionStore = SQLiteSessionStore

SQLiteSessionStore.save_session = SQLiteSessionStore.save
SQLiteSessionStore.issue_session = SQLiteSessionStore.save
SQLiteSessionStore.issue = SQLiteSessionStore.save
SQLiteSessionStore.get_session = SQLiteSessionStore.inspect
SQLiteSessionStore.get = SQLiteSessionStore.inspect
SQLiteSessionStore.verify = SQLiteSessionStore.inspect
SQLiteSessionStore.revoke_session = SQLiteSessionStore.revoke
SQLiteSessionStore.revoke_all_sessions = SQLiteSessionStore.revoke_all


def _record_value(record: object, key: str) -> object | None:
    getter = getattr(record, "get", None)
    if callable(getter):
        return getter(key)
    return getattr(record, key, None)


class GitHubOAuth:
    """GitHub OAuth login flow bound to one configured tenant deployment."""

    def __init__(
        self,
        config: GitHubOAuthConfig | None = None,
        *,
        client_id: str | None = None,
        redirect_uri: str | None = None,
        state_secret: str | bytes | None = None,
        session_secret: str | bytes | None = None,
        client_secret: str | bytes | None = None,
        scope: str | None = None,
        authorize_endpoint: str | None = None,
        token_endpoint: str | None = None,
        api_base: str | None = None,
        expected_org: str | None = None,
        expected_repo: str | None = None,
        expected_operator: str | None = None,
        pkce: bool | None = None,
        timeout_seconds: float | None = None,
        user_agent: str | None = None,
        state_ttl_seconds: int | None = None,
        session_ttl_seconds: int | None = None,
        session_idle_ttl_seconds: int | None = None,
        clock: Callable[[], object] | None = None,
        random_bytes: Callable[[int], bytes] | None = None,
        state_store: CSRFStateStore | object | None = None,
        session_store: object | None = None,
        store: object | None = None,
        tenant_id: str | None = None,
        repository: str | None = None,
    ) -> None:
        if config is None:
            config = GitHubOAuthConfig(
                client_id=client_id or "",
                redirect_uri=redirect_uri or "",
                state_secret=state_secret if state_secret is not None else "",
                session_secret=session_secret,
                client_secret=client_secret,
                scope=scope if scope is not None else "read:user",
                authorize_endpoint=(
                    authorize_endpoint
                    if authorize_endpoint is not None
                    else GITHUB_AUTHORIZE_ENDPOINT
                ),
                token_endpoint=(
                    token_endpoint
                    if token_endpoint is not None
                    else GITHUB_TOKEN_ENDPOINT
                ),
                api_base=api_base if api_base is not None else GITHUB_API_BASE,
                expected_org=expected_org,
                expected_repo=expected_repo,
                expected_operator=expected_operator,
                pkce=True if pkce is None else pkce,
                timeout_seconds=(
                    timeout_seconds
                    if timeout_seconds is not None
                    else DEFAULT_OAUTH_TIMEOUT_SECONDS
                ),
                user_agent=(
                    user_agent if user_agent is not None else DEFAULT_USER_AGENT
                ),
                state_ttl_seconds=(
                    state_ttl_seconds
                    if state_ttl_seconds is not None
                    else DEFAULT_STATE_TTL_SECONDS
                ),
                session_ttl_seconds=(
                    session_ttl_seconds
                    if session_ttl_seconds is not None
                    else DEFAULT_SESSION_TTL_SECONDS
                ),
                session_idle_ttl_seconds=(
                    session_idle_ttl_seconds
                    if session_idle_ttl_seconds is not None
                    else DEFAULT_SESSION_IDLE_TTL_SECONDS
                ),
            )
        elif not isinstance(config, GitHubOAuthConfig):
            raise ConfigurationError(
                "config must be a GitHubOAuthConfig instance"
            )
        self.config = config
        self._clock = clock
        self._random_bytes = random_bytes or secrets.token_bytes
        self._tenant_id = tenant_id
        self._repository = repository or config.expected_repo
        self._pkce = config.pkce if pkce is None else bool(pkce)
        if state_store is None and store is not None:
            state_store = SQLiteOAuthStateStore(
                store, tenant_id=tenant_id, clock=clock
            )
        elif state_store is not None and not callable(
            getattr(state_store, "remember", None)
        ):
            state_store = SQLiteOAuthStateStore(
                state_store, tenant_id=tenant_id, clock=clock
            )
        self.state_store: object = (
            state_store
            if state_store is not None
            else CSRFStateStore(clock=clock)
        )
        if session_store is None and store is not None:
            session_store = SQLiteSessionStore(
                store,
                clock=clock,
                idle_ttl_seconds=config.session_idle_ttl_seconds,
            )
        elif session_store is not None and not callable(
            getattr(session_store, "save", None)
        ):
            session_store = SQLiteSessionStore(
                session_store,
                clock=clock,
                idle_ttl_seconds=config.session_idle_ttl_seconds,
            )
        self.session_store = session_store
        session_secret = (
            config.session_secret
            if config.session_secret is not None
            else config.state_secret
        )
        self._session_signer = SessionSigner(
            session_secret,
            ttl_seconds=config.session_ttl_seconds,
            clock=clock,
            random_bytes=random_bytes,
        )
        self._revoked: set[str] = set()
        self._generation_floor = 0
        self._generations: dict[tuple[str, str | None], int] = {}

    @property
    def session_signer(self) -> SessionSigner:
        return self._session_signer

    def attach_store(
        self,
        store: object,
        *,
        tenant_id: str | None = None,
        repository: str | None = None,
        clock: Callable[[], object] | None = None,
    ) -> None:
        """Bind durable state and session records to an existing store.

        This replaces only the state/session backends; the signing keys and
        configured TTLs stay unchanged.  A store failure is reported with a
        fixed message and never includes a path or token.
        """

        effective_clock = self._clock if clock is None else clock
        target_tenant = tenant_id if tenant_id is not None else self._tenant_id
        try:
            state_store = SQLiteOAuthStateStore(
                store, tenant_id=target_tenant, clock=effective_clock
            )
            session_store = SQLiteSessionStore(
                store,
                clock=effective_clock,
                idle_ttl_seconds=self.config.session_idle_ttl_seconds,
            )
        except ConfigurationError:
            raise
        except Exception:
            raise ConfigurationError(
                "OAuth/session store is unavailable"
            ) from None
        if tenant_id is not None:
            self._tenant_id = tenant_id
        if repository is not None:
            self._repository = repository
        self.state_store = state_store
        self.session_store = session_store

    bind_store = attach_store
    use_store = attach_store

    @staticmethod
    def _token_hash(token: object) -> str:
        text = token if isinstance(token, str) else repr(token)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _generation_for(self, tenant_id: str, operator_id: str) -> int:
        return max(
            self._generation_floor,
            self._generations.get((tenant_id, None), 0),
            self._generations.get((tenant_id, operator_id), 0),
        )

    def _bump_generation(
        self, tenant_id: str | None, operator_id: str | None
    ) -> None:
        if tenant_id is None and operator_id is None:
            self._generation_floor += 1
            return
        if tenant_id is None:
            raise ConfigurationError(
                "an operator-wide revoke requires a tenant"
            )
        self._generations[(tenant_id, operator_id)] = (
            self._generations.get((tenant_id, operator_id), 0) + 1
        )

    def _state(
        self,
        now: object | None,
        *,
        payload: Mapping[str, object] | None = None,
    ) -> tuple[str, int]:
        current = _as_epoch(now, self._clock)
        expires_at = current + self.config.state_ttl_seconds
        try:
            random_value = self._random_bytes(MIN_RANDOM_BYTES)
        except Exception:
            raise StateMismatchError("OAuth state source failed") from None
        if (
            not isinstance(random_value, (bytes, bytearray, memoryview))
            or not random_value
        ):
            raise StateMismatchError("OAuth state source failed")
        body: dict[str, object] = {
            "v": STATE_TOKEN_VERSION,
            "exp": expires_at,
            "nonce": _b64encode(bytes(random_value)),
        }
        if payload:
            challenge = payload.get("cc")
            if isinstance(challenge, str) and challenge:
                body["cc"] = challenge
        payload_b64 = _b64encode(_canonical_bytes(body))
        signature = _state_signature(self.config.state_key, payload_b64)
        return f"{payload_b64}.{signature}", expires_at

    def begin_login(
        self,
        *,
        now: object | None = None,
        pkce: bool | None = None,
        repository: str | None = None,
        tenant_id: str | None = None,
    ) -> LoginStart:
        use_pkce = self._pkce if pkce is None else bool(pkce)
        pair = create_pkce(self._random_bytes) if use_pkce else None
        repository_value = repository or self._repository
        tenant_value = tenant_id or self._tenant_id
        record_payload: dict[str, object] = {}
        state_payload: dict[str, object] = {}
        if pair is not None:
            state_payload["cc"] = pair.challenge
            record_payload["code_verifier"] = pair.verifier
            record_payload["code_challenge"] = pair.challenge
        if repository_value:
            record_payload["repository"] = repository_value
        if tenant_value:
            record_payload["tenant_id"] = tenant_value
        state, expires_at = self._state(now, payload=state_payload)
        try:
            try:
                self.state_store.remember(state, expires_at, record_payload)
            except TypeError:
                self.state_store.remember(state, expires_at)
        except StateError:
            raise
        except Exception:
            raise StateError("OAuth state could not be recorded") from None
        parameters = [
            ("client_id", self.config.client_id),
            ("redirect_uri", self.config.redirect_uri),
            ("state", state),
        ]
        if self.config.scope:
            parameters.append(("scope", self.config.scope))
        if pair is not None:
            parameters.append(("code_challenge", pair.challenge))
            parameters.append(("code_challenge_method", pair.method))
        separator = "&" if "?" in self.config.authorize_endpoint else "?"
        authorize_url = (
            self.config.authorize_endpoint + separator + urlencode(parameters)
        )
        return LoginStart(
            state,
            authorize_url,
            expires_at,
            pair.verifier if pair is not None else "",
            pair.challenge if pair is not None else "",
            pair.method if pair is not None else "",
        )

    def begin_login_state(self, *, now: object | None = None) -> str:
        return str(self.begin_login(now=now))

    def _decode_state(self, state: object, current: int) -> dict[str, object]:
        if isinstance(state, LoginStart):
            value = str(state)
        elif isinstance(state, str):
            value = state
        else:
            raise StateMismatchError("OAuth state is missing")
        parts = value.split(".")
        if len(parts) != 2:
            raise StateMismatchError("OAuth state is invalid")
        payload_b64, supplied_signature = parts
        payload_bytes = _b64decode(payload_b64, StateMismatchError)
        expected_signature = _state_signature(
            self.config.state_key, payload_b64
        )
        if not hmac.compare_digest(expected_signature, supplied_signature):
            raise StateMismatchError("OAuth state does not match")
        try:
            payload = json.loads(payload_bytes)
        except (UnicodeDecodeError, ValueError):
            raise StateMismatchError("OAuth state is invalid") from None
        if not isinstance(payload, dict):
            raise StateMismatchError("OAuth state is invalid")
        if payload.get("v") != STATE_TOKEN_VERSION:
            raise StateMismatchError("OAuth state version is invalid")
        expires_at = payload.get("exp")
        nonce = payload.get("nonce")
        if (
            isinstance(expires_at, bool)
            or not isinstance(expires_at, int)
            or not isinstance(nonce, str)
            or not nonce
        ):
            raise StateMismatchError("OAuth state is invalid")
        if current >= expires_at:
            raise StateExpiredError("OAuth state has expired")
        return payload

    def _consume_state(
        self, state: object, current: int
    ) -> tuple[int, dict[str, object]]:
        try:
            if callable(getattr(self.state_store, "consume_record", None)):
                expires_at, payload = self.state_store.consume_record(
                    state, now=current
                )
            else:
                try:
                    expires_at = self.state_store.consume(
                        state, now=current
                    )
                except TypeError:
                    expires_at = self.state_store.consume(state)
                payload = {}
        except StateError:
            raise
        except Exception:
            raise StateError("OAuth state store is unavailable") from None
        return int(expires_at), dict(payload)

    def verify_callback(
        self,
        code: object,
        state: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
    ) -> Callback:
        if not isinstance(code, str) or not code or any(
            character in code for character in ("\n", "\r", "\x00")
        ):
            raise CallbackError("authorization code is invalid")
        current = _as_epoch(now, self._clock)
        decoded = self._decode_state(state, current)
        _, payload = self._consume_state(state, current)
        challenge = decoded.get("cc")
        stored_challenge = payload.get("code_challenge")
        if challenge is not None:
            if (
                not isinstance(challenge, str)
                or not isinstance(stored_challenge, str)
                or not hmac.compare_digest(challenge, stored_challenge)
            ):
                raise StateMismatchError("OAuth state does not match")
        if required_tenant is not None:
            stored_tenant = payload.get("tenant_id")
            if (
                stored_tenant is not None
                and stored_tenant != required_tenant
            ):
                raise StateMismatchError("OAuth state is not valid for this tenant")
        verifier = payload.get("code_verifier")
        if verifier is not None and not isinstance(verifier, str):
            raise StateMismatchError("OAuth state is invalid")
        return Callback(
            code,
            str(state),
            current,
            verifier or "",
            challenge if isinstance(challenge, str) else "",
        )

    def issue_session(
        self,
        operator_id: str | None = None,
        tenant_id: str | None = None,
        *,
        operator: str | None = None,
        tenant: str | None = None,
        repo_id: str | None = None,
        repo: str | None = None,
        repository: str | None = None,
        target: str | None = None,
        ttl_seconds: int | None = None,
        ttl: int | None = None,
        now: object | None = None,
        nonce: str | None = None,
        csrf_token: object | None = None,
    ) -> str:
        operator_value = _require_claim(
            operator_id if operator_id is not None else operator,
            "operator id",
            SessionInvalidError,
        )
        tenant_candidate = tenant_id if tenant_id is not None else tenant
        if tenant_candidate is None:
            tenant_candidate = self._tenant_id
        tenant_value = _require_claim(
            tenant_candidate,
            "tenant id",
            SessionInvalidError,
        )
        repo_value = next(
            (
                candidate
                for candidate in (repo_id, repo, repository, target)
                if candidate is not None
            ),
            self._repository,
        )
        generation = (
            0
            if self.session_store is not None
            else self._generation_for(tenant_value, operator_value)
        )
        token = self._session_signer.issue(
            operator_value,
            tenant_value,
            repo_id=repo_value,
            ttl_seconds=ttl_seconds,
            ttl=ttl,
            now=now,
            nonce=nonce,
            generation=generation,
        )
        if self.session_store is not None:
            effective_ttl = (
                ttl_seconds
                if ttl_seconds is not None
                else (ttl if ttl is not None else self._session_signer.ttl_seconds)
            )
            save = getattr(self.session_store, "save", None)
            current = _as_epoch(now, self._clock)
            try:
                if callable(save):
                    try:
                        save(
                            token,
                            tenant_value,
                            operator_value,
                            ttl_seconds=effective_ttl,
                            repo_id=repo_value,
                            now=current,
                            csrf_token=csrf_token,
                        )
                    except TypeError:
                        save(
                            token,
                            tenant_value,
                            operator_value,
                            ttl_seconds=effective_ttl,
                            now=current,
                            csrf_token=csrf_token,
                        )
                else:
                    try:
                        self.session_store.save_session(
                            token,
                            tenant_value,
                            operator_id=operator_value,
                            repo_id=repo_value,
                            idle_ttl_seconds=effective_ttl,
                            absolute_ttl_seconds=effective_ttl,
                            csrf_token=csrf_token,
                            issued_at=current,
                        )
                    except TypeError:
                        self.session_store.save_session(
                            token,
                            tenant_value,
                            operator_id=operator_value,
                            idle_ttl_seconds=effective_ttl,
                            absolute_ttl_seconds=effective_ttl,
                            csrf_token=csrf_token,
                            issued_at=current,
                        )
            except SessionError:
                raise
            except Exception:
                raise SessionStoreError("session could not be recorded") from None
        return token

    def verify_session(
        self,
        token: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
        required_operator: str | None = None,
        required_repo: str | None = None,
        required_repository: str | None = None,
    ) -> Session:
        session = self._session_signer.verify(
            token,
            now=now,
            required_tenant=required_tenant,
            required_operator=required_operator,
            required_repo=required_repo,
            required_repository=required_repository,
        )
        if isinstance(token, str) and self._token_hash(token) in self._revoked:
            raise SessionRevokedError("session has been revoked")
        if self.session_store is None and session.generation < self._generation_for(
            session.tenant_id, session.operator_id
        ):
            raise SessionRevokedError("session has been revoked")
        if self.session_store is not None:
            current = _as_epoch(now, self._clock)
            inspect = getattr(self.session_store, "inspect", None)
            try:
                if callable(inspect):
                    try:
                        record = inspect(token, now=current, touch=True)
                    except TypeError:
                        record = inspect(token)
                else:
                    record = self.session_store.get_session(token)
            except SessionError:
                raise
            except Exception:
                raise SessionStoreError("session store is unavailable") from None
            if record is None:
                raise SessionInvalidError("session is not active")
            if _record_value(record, "revoked_at") is not None:
                raise SessionRevokedError("session has been revoked")
            for label in ("idle_expires_at", "absolute_expires_at"):
                raw = _record_value(record, label)
                if raw is None:
                    raise SessionStoreError("session store is unavailable")
                try:
                    expires_at = _as_epoch(raw)
                except OAuthError:
                    raise SessionStoreError("session store is unavailable") from None
                if current >= expires_at:
                    raise SessionExpiredError("session has expired")
            stored_tenant = _record_value(record, "tenant_id")
            if (
                not isinstance(stored_tenant, str)
                or stored_tenant != session.tenant_id
            ):
                raise SessionMismatchError(
                    "session token is not valid for the stored tenant"
                )
            stored_operator = _record_value(record, "operator_id")
            if (
                not isinstance(stored_operator, str)
                or stored_operator != session.operator_id
            ):
                raise SessionMismatchError(
                    "session token is not valid for the stored operator"
                )
            stored_repo = _record_value(record, "repo_id")
            if stored_repo is not None and (
                session.repo_id is None
                or str(stored_repo).casefold()
                != str(session.repo_id).casefold()
            ):
                raise SessionMismatchError(
                    "session token is not valid for the stored repository"
                )
        return session

    def revoke_session(
        self,
        token: object,
        *,
        now: object | None = None,
        tenant_id: str | None = None,
    ) -> bool:
        if self.session_store is None:
            self._revoked.add(self._token_hash(token))
            return True
        revoke = getattr(self.session_store, "revoke", None)
        try:
            if callable(revoke):
                return bool(revoke(token, tenant_id=tenant_id, now=now))
            return bool(
                self.session_store.revoke_session(
                    token, tenant_id=tenant_id, now=now
                )
            )
        except SessionError:
            raise
        except Exception:
            raise SessionStoreError("session store is unavailable") from None

    def rotate_session(
        self,
        token: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
        required_operator: str | None = None,
        required_repo: str | None = None,
        required_repository: str | None = None,
        ttl_seconds: int | None = None,
        csrf_token: object | None = None,
    ) -> str:
        """Issue a replacement session and revoke the old one.

        The old token is rejected after this returns, which makes a replayed
        pre-rotation cookie fail closed.  A store failure while revoking the
        old token also revokes the replacement best-effort and raises
        :class:`SessionStoreError`; no replacement token is returned.
        """

        session = self.verify_session(
            token,
            now=now,
            required_tenant=required_tenant,
            required_operator=required_operator,
            required_repo=required_repo,
            required_repository=required_repository,
        )
        replacement = self.issue_session(
            session.operator_id,
            session.tenant_id,
            repo_id=session.repo_id,
            ttl_seconds=ttl_seconds,
            now=now,
            csrf_token=csrf_token,
        )
        try:
            revoked = self.revoke_session(
                token, now=now, tenant_id=session.tenant_id
            )
        except SessionError:
            try:
                self.revoke_session(
                    replacement, now=now, tenant_id=session.tenant_id
                )
            except SessionError:
                pass
            raise
        if not revoked:
            try:
                self.revoke_session(
                    replacement, now=now, tenant_id=session.tenant_id
                )
            except SessionError:
                pass
            raise SessionStoreError("session could not be rotated")
        return replacement

    rotate = rotate_session
    issue_rotated_session = rotate_session

    def revoke_all_sessions(
        self,
        *,
        tenant_id: str | None = None,
        operator_id: str | None = None,
        now: object | None = None,
    ) -> int:
        """Revoke every matching session for the tenant/operator.

        With a durable session store the revocation is persisted and survives
        restart.  Without one, a per-tenant/per-operator generation claim
        invalidates previously issued stateless tokens in this process and
        newly issued tokens remain valid.
        """

        target = tenant_id if tenant_id is not None else self._tenant_id
        self._bump_generation(target, operator_id)
        if self.session_store is None:
            return 1
        revoke_all = getattr(self.session_store, "revoke_all", None)
        try:
            if callable(revoke_all):
                count = revoke_all(
                    tenant_id=target,
                    operator_id=operator_id,
                    now=now,
                )
            else:
                count = self.session_store.revoke_all_sessions(
                    tenant_id=target,
                    operator_id=operator_id,
                    now=now,
                )
        except SessionError:
            raise
        except Exception:
            raise SessionStoreError("session store is unavailable") from None
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise SessionStoreError("session store is unavailable")
        return count

    logout_all = revoke_all_sessions

    def revoke(
        self,
        token: object,
        *,
        now: object | None = None,
        tenant_id: str | None = None,
    ) -> bool:
        return self.revoke_session(token, now=now, tenant_id=tenant_id)

    def revoke_token(
        self,
        token: object,
        *,
        now: object | None = None,
        tenant_id: str | None = None,
    ) -> bool:
        return self.revoke_session(token, now=now, tenant_id=tenant_id)

    def logout(
        self,
        token: object,
        *,
        now: object | None = None,
        tenant_id: str | None = None,
    ) -> bool:
        return self.revoke_session(token, now=now, tenant_id=tenant_id)


GithubOAuth = GitHubOAuth
OAuthClient = GitHubOAuth


def _signer_for(source: object) -> SessionSigner:
    if isinstance(source, SessionSigner):
        return source
    if isinstance(source, GitHubOAuth):
        return source.session_signer
    if isinstance(source, GitHubOAuthConfig):
        secret = (
            source.session_secret
            if source.session_secret is not None
            else source.state_secret
        )
        return SessionSigner(secret, ttl_seconds=source.session_ttl_seconds)
    if isinstance(source, (str, bytes, bytearray, memoryview)):
        return SessionSigner(source)
    raise ConfigurationError(
        "a session signer, OAuth configuration, or secret is required"
    )


def begin_login(
    config: GitHubOAuthConfig | GitHubOAuth,
    *,
    state_store: CSRFStateStore | object | None = None,
    session_store: object | None = None,
    clock: Callable[[], object] | None = None,
    random_bytes: Callable[[int], bytes] | None = None,
    now: object | None = None,
    pkce: bool | None = None,
) -> LoginStart:
    if isinstance(config, GitHubOAuth):
        return config.begin_login(now=now, pkce=pkce)
    flow = GitHubOAuth(
        config,
        state_store=state_store,
        session_store=session_store,
        clock=clock,
        random_bytes=random_bytes,
        pkce=pkce,
    )
    return flow.begin_login(now=now)


def verify_callback(
    config: GitHubOAuthConfig | GitHubOAuth,
    code: object,
    state: object,
    *,
    state_store: CSRFStateStore | object | None = None,
    session_store: object | None = None,
    clock: Callable[[], object] | None = None,
    now: object | None = None,
    required_tenant: str | None = None,
) -> Callback:
    if isinstance(config, GitHubOAuth):
        return config.verify_callback(
            code, state, now=now, required_tenant=required_tenant
        )
    flow = GitHubOAuth(
        config,
        state_store=state_store,
        session_store=session_store,
        clock=clock,
    )
    return flow.verify_callback(
        code, state, now=now, required_tenant=required_tenant
    )


def issue_session(
    source: (
        GitHubOAuthConfig
        | GitHubOAuth
        | SessionSigner
        | str
        | bytes
        | bytearray
        | memoryview
    ),
    operator_id: str | None = None,
    tenant_id: str | None = None,
    *,
    operator: str | None = None,
    tenant: str | None = None,
    repo_id: str | None = None,
    repo: str | None = None,
    repository: str | None = None,
    target: str | None = None,
    ttl_seconds: int | None = None,
    ttl: int | None = None,
    now: object | None = None,
    nonce: str | None = None,
) -> str:
    return _signer_for(source).issue(
        operator_id,
        tenant_id,
        operator=operator,
        tenant=tenant,
        repo_id=repo_id,
        repo=repo,
        repository=repository,
        target=target,
        ttl_seconds=ttl_seconds,
        ttl=ttl,
        now=now,
        nonce=nonce,
    )


def verify_session(
    source: (
        GitHubOAuthConfig
        | GitHubOAuth
        | SessionSigner
        | str
        | bytes
        | bytearray
        | memoryview
    ),
    token: object,
    *,
    now: object | None = None,
    required_tenant: str | None = None,
    required_operator: str | None = None,
    required_repo: str | None = None,
    required_repository: str | None = None,
) -> Session:
    return _signer_for(source).verify(
        token,
        now=now,
        required_tenant=required_tenant,
        required_operator=required_operator,
        required_repo=required_repo,
        required_repository=required_repository,
    )


__all__ = [
    "AuthConfig",
    "AuthConfigurationError",
    "AuthError",
    "CSRFStateStore",
    "Callback",
    "CallbackError",
    "ConfigurationError",
    "DEFAULT_OAUTH_TIMEOUT_SECONDS",
    "DEFAULT_SESSION_IDLE_TTL_SECONDS",
    "DEFAULT_SESSION_TTL_SECONDS",
    "DEFAULT_STATE_TTL_SECONDS",
    "DEFAULT_USER_AGENT",
    "DurableOAuthStateStore",
    "DurableSessionStore",
    "ExpiredSessionError",
    "ExpiredStateError",
    "GITHUB_API_BASE",
    "GITHUB_AUTHORIZE_ENDPOINT",
    "GITHUB_TOKEN_ENDPOINT",
    "GitHubOAuth",
    "GitHubOAuthConfig",
    "GitHubOAuthSettings",
    "GithubOAuth",
    "InvalidSessionError",
    "InvalidStateError",
    "LoginStart",
    "MIN_RANDOM_BYTES",
    "OAuthClient",
    "OAuthConfig",
    "OAuthConfigurationError",
    "OAuthError",
    "OAuthStateBackend",
    "OAuthStateStore",
    "OAuthStateStoreBackend",
    "OAuthStateStoreProtocol",
    "PKCE_CHALLENGE_METHOD",
    "PKCE_VERIFIER_BYTES",
    "PKCEPair",
    "ReplayStateError",
    "RevokedSessionError",
    "SESSION_TOKEN_VERSION",
    "SESSION_IDLE_TTL_ENV",
    "SESSION_TTL_ENV",
    "STATE_TOKEN_VERSION",
    "STATE_TTL_ENV",
    "SQLiteOAuthStateStore",
    "SQLiteSessionStore",
    "Session",
    "SessionBackend",
    "SessionBackendProtocol",
    "SessionClaims",
    "SessionError",
    "SessionExpiredError",
    "SessionInvalidError",
    "SessionManager",
    "SessionMismatchError",
    "SessionRevokedError",
    "SessionSigner",
    "SessionStoreBackend",
    "SessionStoreError",
    "SessionStoreProtocol",
    "SessionToken",
    "StateBackend",
    "StateError",
    "StateExpiredError",
    "StateMismatchError",
    "StateReplayError",
    "StateStore",
    "StateStoreBackend",
    "begin_login",
    "create_pkce",
    "issue_session",
    "verify_callback",
    "verify_session",
]
