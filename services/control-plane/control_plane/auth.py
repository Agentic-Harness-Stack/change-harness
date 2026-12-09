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
from urllib.parse import urlencode, urlsplit

GITHUB_AUTHORIZE_ENDPOINT = "https://github.com/login/oauth/authorize"
DEFAULT_STATE_TTL_SECONDS = 600
DEFAULT_SESSION_TTL_SECONDS = 3600
STATE_TOKEN_VERSION = 1
SESSION_TOKEN_VERSION = 1
MIN_RANDOM_BYTES = 16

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

_B64_RE = re.compile(r"[A-Za-z0-9_-]+")
_CLOCK_ERROR = "clock returned an invalid time"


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


class SessionMismatchError(SessionError):
    """The session token is valid but not for the requested tenant/operator."""


# Compatibility aliases used by callers that prefer the short names.
InvalidStateError = StateMismatchError
ExpiredStateError = StateExpiredError
ReplayStateError = StateReplayError
InvalidSessionError = SessionInvalidError
ExpiredSessionError = SessionExpiredError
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
    state_ttl_seconds: int = DEFAULT_STATE_TTL_SECONDS
    session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS

    def __post_init__(self) -> None:
        _require_text(self.client_id, "GitHub OAuth client id")
        _check_http_url(self.redirect_uri, "GitHub OAuth redirect URI")
        _check_http_url(
            self.authorize_endpoint, "GitHub OAuth authorize endpoint"
        )
        _secret_bytes(self.state_secret, "GitHub OAuth state secret")
        if self.session_secret is not None:
            _secret_bytes(self.session_secret, "session secret")
        if self.client_secret is not None:
            _secret_bytes(self.client_secret, "GitHub OAuth client secret")
        if not isinstance(self.scope, str):
            raise ConfigurationError("GitHub OAuth scope must be a string")
        _require_positive_int(self.state_ttl_seconds, "state_ttl_seconds")
        _require_positive_int(self.session_ttl_seconds, "session_ttl_seconds")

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
    ) -> GitHubOAuthConfig:
        env = os.environ if environ is None else environ
        return cls(
            client_id=_lookup(env, CLIENT_ID_ENV) or "",
            redirect_uri=_lookup(env, REDIRECT_URI_ENV) or "",
            state_secret=_lookup(env, STATE_SECRET_ENV) or "",
            session_secret=_lookup(env, SESSION_SECRET_ENV),
            client_secret=_lookup(env, CLIENT_SECRET_ENV),
            scope=_lookup(env, SCOPE_ENV) or "read:user",
            state_ttl_seconds=state_ttl_seconds,
            session_ttl_seconds=session_ttl_seconds,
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


class CSRFStateStore:
    """Single-use, expiring state records for one OAuth client process.

    The store is intentionally in-memory: losing it on restart fails closed
    (states become unknown), while a replay of a consumed state raises
    :class:`StateReplayError`.  Lookup compares the full stored state in
    constant time rather than relying on dict equality.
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

    def remember(self, state: str, expires_at: int) -> None:
        if not isinstance(state, str) or not state:
            raise StateMismatchError("OAuth state is invalid")
        if isinstance(expires_at, bool) or not isinstance(expires_at, int):
            raise StateMismatchError("OAuth state expiry is invalid")
        if self._find(state) is not None:
            raise StateMismatchError("OAuth state was already issued")
        self._records[state] = _StateRecord(expires_at=expires_at)

    def _find(self, state: str) -> tuple[str, _StateRecord] | None:
        match: tuple[str, _StateRecord] | None = None
        for candidate, record in self._records.items():
            if hmac.compare_digest(candidate, state):
                match = (candidate, record)
        return match

    def consume(self, state: object, *, now: object | None = None) -> int:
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
        return record.expires_at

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

    def __new__(
        cls, state: str, authorize_url: str, expires_at: int
    ) -> LoginStart:
        instance = super().__new__(cls, state)
        instance.authorize_url = authorize_url
        instance.expires_at = expires_at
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

    def __new__(cls, code: str, state: str, issued_at: int) -> Callback:
        instance = super().__new__(cls, code)
        instance.state = state
        instance.issued_at = issued_at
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
        ttl_seconds: int | None = None,
        ttl: int | None = None,
        now: object | None = None,
        nonce: str | None = None,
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
        payload = {
            "v": SESSION_TOKEN_VERSION,
            "operator_id": operator_value,
            "tenant_id": tenant_value,
            "exp": current + ttl,
            "iat": current,
            "nonce": nonce_value,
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
        ttl_seconds: int | None = None,
        ttl: int | None = None,
        now: object | None = None,
        nonce: str | None = None,
    ) -> str:
        return self.issue(
            operator_id,
            tenant_id,
            operator=operator,
            tenant=tenant,
            ttl_seconds=ttl_seconds,
            ttl=ttl,
            now=now,
            nonce=nonce,
        )

    def verify(
        self,
        token: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
        required_operator: str | None = None,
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
        return Session(
            operator_id=operator_value,
            tenant_id=tenant_value,
            expires_at=expires_at,
            nonce=nonce,
            issued_at=issued_at,
        )

    def verify_session(
        self,
        token: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
        required_operator: str | None = None,
    ) -> Session:
        return self.verify(
            token,
            now=now,
            required_tenant=required_tenant,
            required_operator=required_operator,
        )


SessionManager = SessionSigner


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
        state_ttl_seconds: int | None = None,
        session_ttl_seconds: int | None = None,
        clock: Callable[[], object] | None = None,
        random_bytes: Callable[[int], bytes] | None = None,
        state_store: CSRFStateStore | None = None,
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
            )
        elif not isinstance(config, GitHubOAuthConfig):
            raise ConfigurationError(
                "config must be a GitHubOAuthConfig instance"
            )
        self.config = config
        self._clock = clock
        self._random_bytes = random_bytes or secrets.token_bytes
        self.state_store = (
            state_store if state_store is not None else CSRFStateStore(clock=clock)
        )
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

    @property
    def session_signer(self) -> SessionSigner:
        return self._session_signer

    def _state(self, now: object | None) -> tuple[str, int]:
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
        payload = {
            "v": STATE_TOKEN_VERSION,
            "exp": expires_at,
            "nonce": _b64encode(bytes(random_value)),
        }
        payload_b64 = _b64encode(_canonical_bytes(payload))
        signature = _state_signature(self.config.state_key, payload_b64)
        return f"{payload_b64}.{signature}", expires_at

    def begin_login(self, *, now: object | None = None) -> LoginStart:
        state, expires_at = self._state(now)
        self.state_store.remember(state, expires_at)
        parameters = [
            ("client_id", self.config.client_id),
            ("redirect_uri", self.config.redirect_uri),
            ("state", state),
        ]
        if self.config.scope:
            parameters.append(("scope", self.config.scope))
        separator = "&" if "?" in self.config.authorize_endpoint else "?"
        authorize_url = (
            self.config.authorize_endpoint + separator + urlencode(parameters)
        )
        return LoginStart(state, authorize_url, expires_at)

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

    def verify_callback(
        self,
        code: object,
        state: object,
        *,
        now: object | None = None,
    ) -> Callback:
        if not isinstance(code, str) or not code or any(
            character in code for character in ("\n", "\r", "\x00")
        ):
            raise CallbackError("authorization code is invalid")
        current = _as_epoch(now, self._clock)
        self._decode_state(state, current)
        self.state_store.consume(state, now=current)
        return Callback(code, str(state), current)

    def issue_session(
        self,
        operator_id: str | None = None,
        tenant_id: str | None = None,
        *,
        operator: str | None = None,
        tenant: str | None = None,
        ttl_seconds: int | None = None,
        ttl: int | None = None,
        now: object | None = None,
        nonce: str | None = None,
    ) -> str:
        return self._session_signer.issue(
            operator_id,
            tenant_id,
            operator=operator,
            tenant=tenant,
            ttl_seconds=ttl_seconds,
            ttl=ttl,
            now=now,
            nonce=nonce,
        )

    def verify_session(
        self,
        token: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
        required_operator: str | None = None,
    ) -> Session:
        return self._session_signer.verify(
            token,
            now=now,
            required_tenant=required_tenant,
            required_operator=required_operator,
        )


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
    state_store: CSRFStateStore | None = None,
    clock: Callable[[], object] | None = None,
    random_bytes: Callable[[int], bytes] | None = None,
    now: object | None = None,
) -> LoginStart:
    if isinstance(config, GitHubOAuth):
        return config.begin_login(now=now)
    flow = GitHubOAuth(
        config,
        state_store=state_store,
        clock=clock,
        random_bytes=random_bytes,
    )
    return flow.begin_login(now=now)


def verify_callback(
    config: GitHubOAuthConfig | GitHubOAuth,
    code: object,
    state: object,
    *,
    state_store: CSRFStateStore | None = None,
    clock: Callable[[], object] | None = None,
    now: object | None = None,
) -> Callback:
    if isinstance(config, GitHubOAuth):
        return config.verify_callback(code, state, now=now)
    flow = GitHubOAuth(config, state_store=state_store, clock=clock)
    return flow.verify_callback(code, state, now=now)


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
) -> Session:
    return _signer_for(source).verify(
        token,
        now=now,
        required_tenant=required_tenant,
        required_operator=required_operator,
    )


__all__ = [
    "AuthConfig",
    "AuthConfigurationError",
    "AuthError",
    "CSRFStateStore",
    "Callback",
    "CallbackError",
    "ConfigurationError",
    "DEFAULT_SESSION_TTL_SECONDS",
    "DEFAULT_STATE_TTL_SECONDS",
    "ExpiredSessionError",
    "ExpiredStateError",
    "GITHUB_AUTHORIZE_ENDPOINT",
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
    "OAuthStateStore",
    "ReplayStateError",
    "SESSION_TOKEN_VERSION",
    "STATE_TOKEN_VERSION",
    "Session",
    "SessionClaims",
    "SessionError",
    "SessionExpiredError",
    "SessionInvalidError",
    "SessionManager",
    "SessionMismatchError",
    "SessionSigner",
    "SessionToken",
    "StateError",
    "StateExpiredError",
    "StateMismatchError",
    "StateReplayError",
    "StateStore",
    "begin_login",
    "issue_session",
    "verify_callback",
    "verify_session",
]
