"""Live GitHub OAuth authorization-code adapter.

The adapter owns the network-facing half of the login flow while keeping the
security decisions pure and injectable:

* :class:`GitHubOAuthAdapter` builds the authorize URL (state plus optional
  PKCE S256), exchanges the authorization code at GitHub's token endpoint,
  fetches the authenticated user, and enforces the configured organization,
  repository, and operator bindings;
* :class:`OAuthSettings` is an injectable settings object; an existing
  :class:`control_plane.auth.GitHubOAuthConfig` is also accepted;
* the only I/O boundary is an injected transport implementing the same
  ``request(method, url, headers, body, timeout)`` shape as
  :class:`control_plane.clients.Transport`.  Tests use a fake transport and
  never open a socket.  :class:`control_plane.clients.UrllibTransport` is the
  default, HTTPS-only implementation for a deployment.

Secrets, authorization codes, access tokens, state values, and PKCE verifiers
are never rendered in ``repr``, an exception message, or a log line.  Client
ids, expected org/repo names, and HTTP status codes are safe to report.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, quote, urlencode

from .auth import (
    API_BASE_ENV,
    CLIENT_ID_ENV,
    CLIENT_SECRET_ENV,
    DEFAULT_SESSION_IDLE_TTL_SECONDS,
    EXPECTED_OPERATOR_ENV,
    EXPECTED_ORG_ENV,
    EXPECTED_REPO_ENV,
    GITHUB_API_BASE,
    GITHUB_AUTHORIZE_ENDPOINT,
    GITHUB_TOKEN_ENDPOINT,
    PKCE_CHALLENGE_METHOD,
    REDIRECT_URI_ENV,
    SCOPE_ENV,
    SESSION_IDLE_TTL_ENV,
    SESSION_SECRET_ENV,
    STATE_SECRET_ENV,
    TOKEN_ENDPOINT_ENV,
    Callback,
    CallbackError,
    ConfigurationError,
    GitHubOAuth,
    GitHubOAuthConfig,
    LoginStart,
    OAuthError,
    PKCEPair,
    Session,
    SessionError,
    create_pkce,
)
from .clients import Response, Transport, TransportError, UrllibTransport

DEFAULT_SCOPE = "read:user"
DEFAULT_TIMEOUT_SECONDS = 10.0
DEFAULT_USER_AGENT = "change-harness-control-plane"
GITHUB_API_VERSION = "2022-11-28"
PKCE_METHOD = PKCE_CHALLENGE_METHOD
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_LOGIN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}\Z")
_REPOSITORY_RE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*\Z"
)
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_FALSE_VALUES = frozenset({"", "0", "false", "no", "off"})


class OAuthAdapterError(OAuthError):
    """Base class for live OAuth adapter failures; no secrets in messages."""


class OAuthTransportError(OAuthAdapterError):
    """The injected transport failed or returned an unusable response."""


class OAuthExchangeError(OAuthAdapterError):
    """The authorization code could not be exchanged for an access token."""


class OAuthIdentityError(OAuthAdapterError):
    """The authenticated GitHub user could not be fetched or parsed."""


class OAuthBindingError(OAuthAdapterError):
    """The GitHub identity does not match the configured org/repo binding."""


class OAuthOrgMismatchError(OAuthBindingError):
    """The GitHub account is not a member of the expected organization."""


class OAuthRepoMismatchError(OAuthBindingError):
    """The GitHub account cannot access the expected repository."""


TokenExchangeError = OAuthExchangeError
UserFetchError = OAuthIdentityError
OrgMismatchError = OAuthOrgMismatchError
RepoMismatchError = OAuthRepoMismatchError


def _lookup(environ: Mapping[str, str], names: tuple[str, ...]) -> str | None:
    for name in names:
        value = environ.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _text(value: object, label: str, *, max_length: int = 512) -> str:
    if not isinstance(value, str) or not value:
        raise ConfigurationError(f"{label} is required")
    if value.strip() != value:
        raise ConfigurationError(f"{label} is invalid")
    if len(value) > max_length:
        raise ConfigurationError(f"{label} is too long")
    if any(character in value for character in ("\n", "\r", "\x00")):
        raise ConfigurationError(f"{label} is invalid")
    return value


def _secret_text(value: object, label: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray, memoryview)):
        try:
            value = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            raise ConfigurationError(f"{label} is invalid") from None
    if not isinstance(value, str):
        raise ConfigurationError(f"{label} is invalid")
    if not value:
        raise ConfigurationError(f"{label} is required")
    return value


def _url(value: object, label: str) -> str:
    from urllib.parse import urlsplit

    text = _text(value, label)
    try:
        parts = urlsplit(text)
    except ValueError:
        raise ConfigurationError(f"{label} is not a valid URL") from None
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ConfigurationError(f"{label} must be an absolute http(s) URL")
    if parts.username is not None or parts.password is not None:
        raise ConfigurationError(f"{label} must not embed credentials")
    if any(character.isspace() for character in text):
        raise ConfigurationError(f"{label} must not contain whitespace")
    return text


def _optional_text(value: object, label: str) -> str | None:
    if value is None:
        return None
    return _text(value, label)


def _repository(value: object, label: str = "repository") -> str | None:
    if value is None:
        return None
    text = _text(value, label)
    if _REPOSITORY_RE.fullmatch(text) is None:
        raise ConfigurationError(f"{label} must be an owner/repo name")
    return text


def _boolean(value: object, label: str) -> bool:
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


def _positive_int(value: object, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigurationError(f"{label} must be a positive integer")
    return value


def _value(settings: object, name: str, default: object = None) -> object:
    if isinstance(settings, Mapping):
        return settings.get(name, default)
    return getattr(settings, name, default)


@dataclass(frozen=True)
class OAuthSettings:
    """Injectable GitHub OAuth client, endpoint, and binding settings."""

    client_id: str
    redirect_uri: str
    client_secret: str | bytes | None = field(default=None, repr=False)
    state_secret: str | bytes | None = field(default=None, repr=False)
    session_secret: str | bytes | None = field(default=None, repr=False)
    scope: str = DEFAULT_SCOPE
    authorize_endpoint: str = GITHUB_AUTHORIZE_ENDPOINT
    token_endpoint: str = GITHUB_TOKEN_ENDPOINT
    api_base: str = GITHUB_API_BASE
    expected_org: str | None = None
    expected_repo: str | None = None
    expected_operator: str | None = None
    tenant_id: str | None = None
    state_ttl_seconds: int = 600
    session_ttl_seconds: int = 3_600
    session_idle_ttl_seconds: int = DEFAULT_SESSION_IDLE_TTL_SECONDS
    pkce: bool = True
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    user_agent: str = DEFAULT_USER_AGENT

    def __post_init__(self) -> None:
        _text(self.client_id, "GitHub OAuth client id")
        _url(self.redirect_uri, "GitHub OAuth redirect URI")
        _url(self.authorize_endpoint, "GitHub OAuth authorize endpoint")
        _url(self.token_endpoint, "GitHub OAuth token endpoint")
        _url(self.api_base, "GitHub API base")
        _secret_text(self.client_secret, "GitHub OAuth client secret")
        _secret_text(self.state_secret, "GitHub OAuth state secret")
        _secret_text(self.session_secret, "session secret")
        if not isinstance(self.scope, str):
            raise ConfigurationError("GitHub OAuth scope must be a string")
        _optional_text(self.expected_org, "expected_org")
        _repository(self.expected_repo, "expected_repo")
        _optional_text(self.expected_operator, "expected_operator")
        _optional_text(self.tenant_id, "tenant_id")
        _positive_int(self.state_ttl_seconds, "state_ttl_seconds")
        _positive_int(self.session_ttl_seconds, "session_ttl_seconds")
        _positive_int(
            self.session_idle_ttl_seconds, "session_idle_ttl_seconds"
        )
        _boolean(self.pkce, "pkce")
        _positive_float(self.timeout_seconds, "timeout_seconds")
        _text(self.user_agent, "GitHub user agent")

    def flow_config(self) -> GitHubOAuthConfig:
        """Build the state/session configuration used by the pure flow."""

        state_secret = self.state_secret or self.client_secret
        if state_secret is None:
            raise ConfigurationError(
                "a GitHub OAuth state secret or client secret is required"
            )
        return GitHubOAuthConfig(
            client_id=self.client_id,
            redirect_uri=self.redirect_uri,
            state_secret=state_secret,
            session_secret=self.session_secret,
            client_secret=self.client_secret,
            scope=self.scope,
            authorize_endpoint=self.authorize_endpoint,
            token_endpoint=self.token_endpoint,
            api_base=self.api_base,
            expected_org=self.expected_org,
            expected_repo=self.expected_repo,
            expected_operator=self.expected_operator,
            pkce=self.pkce,
            timeout_seconds=self.timeout_seconds,
            user_agent=self.user_agent,
            state_ttl_seconds=self.state_ttl_seconds,
            session_ttl_seconds=self.session_ttl_seconds,
            session_idle_ttl_seconds=self.session_idle_ttl_seconds,
        )

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        **overrides: object,
    ) -> OAuthSettings:
        env = os.environ if environ is None else environ
        values: dict[str, object] = {
            "client_id": _lookup(env, CLIENT_ID_ENV) or "",
            "redirect_uri": _lookup(env, REDIRECT_URI_ENV) or "",
            "client_secret": _lookup(env, CLIENT_SECRET_ENV),
            "state_secret": _lookup(env, STATE_SECRET_ENV),
            "session_secret": _lookup(env, SESSION_SECRET_ENV),
            "scope": _lookup(env, SCOPE_ENV) or DEFAULT_SCOPE,
            "authorize_endpoint": (
                _lookup(env, ("GITHUB_AUTHORIZE_ENDPOINT",))
                or GITHUB_AUTHORIZE_ENDPOINT
            ),
            "token_endpoint": (
                _lookup(env, TOKEN_ENDPOINT_ENV) or GITHUB_TOKEN_ENDPOINT
            ),
            "api_base": _lookup(env, API_BASE_ENV) or GITHUB_API_BASE,
            "expected_org": _lookup(env, EXPECTED_ORG_ENV),
            "expected_repo": _lookup(env, EXPECTED_REPO_ENV),
            "expected_operator": _lookup(env, EXPECTED_OPERATOR_ENV),
        }
        configured_idle = _lookup(env, SESSION_IDLE_TTL_ENV)
        if configured_idle is not None:
            try:
                values["session_idle_ttl_seconds"] = int(
                    configured_idle.strip()
                )
            except ValueError:
                raise ConfigurationError(
                    "session_idle_ttl_seconds must be a positive integer"
                ) from None
        values.update(overrides)
        return cls(**values)  # type: ignore[arg-type]


OAuthConfig = OAuthSettings
GitHubOAuthSettings = OAuthSettings


@dataclass(frozen=True)
class OAuthResponse:
    """A normalized HTTP response returned by the adapter boundary."""

    status: int
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)


class AccessToken(str):
    """A GitHub access token that redacts itself in ``repr``."""

    scope: str
    token_type: str

    def __new__(
        cls, token: str, scope: str = "", token_type: str = "bearer"
    ) -> AccessToken:
        instance = super().__new__(cls, token)
        instance.scope = scope
        instance.token_type = token_type
        return instance

    @property
    def access_token(self) -> str:
        return str(self)

    def __repr__(self) -> str:
        return "AccessToken(<redacted>)"


@dataclass(frozen=True)
class GitHubUser:
    """The minimal GitHub user identity this adapter needs."""

    login: str
    id: int | None = None
    name: str = ""
    email: str = ""
    organizations: tuple[str, ...] = ()
    repositories: tuple[str, ...] = ()

    @property
    def operator_id(self) -> str:
        return self.login

    def __repr__(self) -> str:
        return (
            f"GitHubUser(login={self.login!r}, id={self.id!r}, "
            "email=<redacted>)"
        )


@dataclass(frozen=True)
class OAuthIdentity:
    """A verified GitHub identity and its (redacted) access token."""

    user: GitHubUser
    access_token: AccessToken = field(repr=False)
    organizations: tuple[str, ...] = ()
    repository: str | None = None

    @property
    def operator_id(self) -> str:
        return self.user.login

    @property
    def login(self) -> str:
        return self.user.login

    def __repr__(self) -> str:
        return (
            f"OAuthIdentity(login={self.user.login!r}, "
            f"repository={self.repository!r}, access_token=<redacted>)"
        )


@dataclass(frozen=True)
class OAuthLoginResult:
    """A completed callback: identity, session claims, and session token."""

    identity: OAuthIdentity
    session: Session
    session_token: str = field(repr=False)
    callback: Callback = field(repr=False)

    @property
    def operator_id(self) -> str:
        return self.identity.user.login

    @property
    def tenant_id(self) -> str:
        return self.session.tenant_id

    @property
    def repo_id(self) -> str | None:
        return self.session.repo_id

    def __repr__(self) -> str:
        return (
            f"OAuthLoginResult(operator_id={self.operator_id!r}, "
            f"tenant_id={self.tenant_id!r}, repo_id={self.repo_id!r}, "
            "session_token=<redacted>)"
        )


GitHubOAuthUser = GitHubUser


def _response_parts(response: object) -> tuple[int, bytes, Mapping[str, str]]:
    if isinstance(response, tuple) and len(response) == 2:
        response = {"status": response[0], "body": response[1]}
    if isinstance(response, Mapping):
        status = response.get("status", response.get("status_code"))
        body = response.get("body", response.get("content", b""))
        headers = response.get("headers", {})
    else:
        status = getattr(response, "status", getattr(response, "status_code", None))
        body = getattr(response, "body", getattr(response, "content", b""))
        headers = getattr(response, "headers", {})
    if isinstance(response, int) and not isinstance(response, bool):
        status = response
    if isinstance(status, bool) or not isinstance(status, int):
        raise OAuthTransportError("OAuth transport returned an invalid response")
    if body is None and callable(getattr(response, "read", None)):
        try:
            body = response.read()
        except Exception:
            body = b""
    if body is None and callable(getattr(response, "json", None)):
        try:
            body = response.json()
        except Exception:
            body = b""
    if body is None:
        body = b""
    if isinstance(body, str):
        body = body.encode("utf-8")
    elif isinstance(body, (Mapping, list, tuple)):
        try:
            body = json.dumps(body).encode("utf-8")
        except (TypeError, ValueError):
            raise OAuthTransportError(
                "OAuth transport returned an invalid response"
            ) from None
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise OAuthTransportError("OAuth transport returned an invalid response")
    if len(body) > MAX_RESPONSE_BYTES:
        raise OAuthTransportError("OAuth transport response was too large")
    if not isinstance(headers, Mapping):
        headers = {}
    return status, bytes(body), {str(key): str(value) for key, value in headers.items()}


def _json_body(body: bytes, label: str) -> object:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise OAuthAdapterError(f"{label} response is not valid JSON") from None


def _login(value: object, label: str = "login") -> str:
    if not isinstance(value, str) or _LOGIN_RE.fullmatch(value) is None:
        raise OAuthIdentityError(f"GitHub {label} is invalid")
    return value


def _organization_names(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    names: list[str] = []
    for item in value:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, Mapping):
            candidate = item.get("login", item.get("name"))
            if isinstance(candidate, str):
                names.append(candidate)
    return tuple(names)


def _repository_names(value: object) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    names: list[str] = []
    for item in value:
        if isinstance(item, str):
            if _REPOSITORY_RE.fullmatch(item):
                names.append(item)
        elif isinstance(item, Mapping):
            candidate = item.get("full_name")
            if isinstance(candidate, str) and _REPOSITORY_RE.fullmatch(candidate):
                names.append(candidate)
    return tuple(names)


class GitHubOAuthAdapter:
    """Authorization-code adapter with an injectable HTTP transport."""

    def __init__(
        self,
        settings: object | None = None,
        *,
        transport: object | None = None,
        state_store: object | None = None,
        session_store: object | None = None,
        store: object | None = None,
        tenant_id: str | None = None,
        repository: str | None = None,
        clock: Callable[[], object] | None = None,
        random_bytes: Callable[[int], bytes] | None = None,
        client_id: str | None = None,
        redirect_uri: str | None = None,
        client_secret: str | bytes | None = None,
        state_secret: str | bytes | None = None,
        session_secret: str | bytes | None = None,
        session_idle_ttl_seconds: int | None = None,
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
    ) -> None:
        overrides = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "client_secret": client_secret,
            "state_secret": state_secret,
            "session_secret": session_secret,
            "session_idle_ttl_seconds": session_idle_ttl_seconds,
            "scope": scope,
            "authorize_endpoint": authorize_endpoint,
            "token_endpoint": token_endpoint,
            "api_base": api_base,
            "expected_org": expected_org,
            "expected_repo": expected_repo,
            "expected_operator": expected_operator,
            "pkce": pkce,
            "timeout_seconds": timeout_seconds,
            "user_agent": user_agent,
        }
        if isinstance(settings, GitHubOAuthConfig):
            config = settings
            normalized = OAuthSettings(
                client_id=config.client_id,
                redirect_uri=config.redirect_uri,
                client_secret=config.client_secret,
                state_secret=config.state_secret,
                session_secret=config.session_secret,
                scope=config.scope,
                authorize_endpoint=config.authorize_endpoint,
                token_endpoint=config.token_endpoint,
                api_base=config.api_base,
                expected_org=config.expected_org,
                expected_repo=config.expected_repo,
                expected_operator=config.expected_operator,
                state_ttl_seconds=config.state_ttl_seconds,
                session_ttl_seconds=config.session_ttl_seconds,
                session_idle_ttl_seconds=config.session_idle_ttl_seconds,
                pkce=config.pkce,
                timeout_seconds=config.timeout_seconds,
                user_agent=config.user_agent,
            )
        else:
            if settings is None:
                values = {
                    "client_id": client_id or "",
                    "redirect_uri": redirect_uri or "",
                    "client_secret": client_secret,
                    "state_secret": state_secret,
                    "session_secret": session_secret,
                    "scope": scope if scope is not None else DEFAULT_SCOPE,
                    "authorize_endpoint": (
                        authorize_endpoint or GITHUB_AUTHORIZE_ENDPOINT
                    ),
                    "token_endpoint": token_endpoint or GITHUB_TOKEN_ENDPOINT,
                    "api_base": api_base or GITHUB_API_BASE,
                    "expected_org": expected_org,
                    "expected_repo": expected_repo,
                    "expected_operator": expected_operator,
                    "pkce": True if pkce is None else pkce,
                    "timeout_seconds": (
                        timeout_seconds
                        if timeout_seconds is not None
                        else DEFAULT_TIMEOUT_SECONDS
                    ),
                    "user_agent": user_agent or DEFAULT_USER_AGENT,
                }
                normalized = OAuthSettings(**values)  # type: ignore[arg-type]
            elif isinstance(settings, OAuthSettings):
                normalized = settings
            else:
                values = {}
                for name, default in (
                    ("client_id", ""),
                    ("redirect_uri", ""),
                    ("client_secret", None),
                    ("state_secret", None),
                    ("session_secret", None),
                    ("scope", DEFAULT_SCOPE),
                    ("authorize_endpoint", GITHUB_AUTHORIZE_ENDPOINT),
                    ("token_endpoint", GITHUB_TOKEN_ENDPOINT),
                    ("api_base", GITHUB_API_BASE),
                    ("expected_org", None),
                    ("expected_repo", None),
                    ("expected_operator", None),
                    ("tenant_id", None),
                    ("pkce", True),
                    ("timeout_seconds", DEFAULT_TIMEOUT_SECONDS),
                    ("user_agent", DEFAULT_USER_AGENT),
                    ("state_ttl_seconds", 600),
                    ("session_ttl_seconds", 3_600),
                    ("session_idle_ttl_seconds", DEFAULT_SESSION_IDLE_TTL_SECONDS),
                ):
                    candidate = overrides.get(name)
                    if candidate is None:
                        candidate = _value(settings, name, default)
                    values[name] = candidate
                normalized = OAuthSettings(**values)  # type: ignore[arg-type]
            config = normalized.flow_config()
        if overrides:
            for key, value in overrides.items():
                if value is not None and hasattr(config, key):
                    object.__setattr__(config, key, value)
        self.settings = normalized
        self.config = config
        self._tenant_id = tenant_id or getattr(settings, "tenant_id", None)
        self._repository = repository or config.expected_repo
        self._expected_org = config.expected_org
        self._expected_repo = config.expected_repo or repository
        self._expected_operator = config.expected_operator
        self._timeout = config.timeout_seconds
        self._user_agent = config.user_agent
        self._transport = (
            transport
            if transport is not None
            else UrllibTransport(default_timeout=config.timeout_seconds)
        )
        for name in ("request",):
            if not callable(getattr(self._transport, name, None)):
                raise ConfigurationError("transport must provide request()")
        self._flow = GitHubOAuth(
            config,
            state_store=state_store,
            session_store=session_store,
            store=store,
            tenant_id=self._tenant_id,
            repository=self._repository,
            clock=clock,
            random_bytes=random_bytes,
            pkce=pkce,
        )
        self.state_store = self._flow.state_store
        self.session_store = self._flow.session_store

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        **kwargs: object,
    ) -> GitHubOAuthAdapter:
        return cls(OAuthSettings.from_env(environ), **kwargs)  # type: ignore[arg-type]

    def __repr__(self) -> str:
        return (
            f"GitHubOAuthAdapter(client_id={self.config.client_id!r}, "
            f"expected_org={self._expected_org!r}, "
            f"expected_repo={self._expected_repo!r})"
        )

    @property
    def session_signer(self) -> object:
        return self._flow.session_signer

    def attach_store(
        self,
        store: object,
        *,
        tenant_id: str | None = None,
        repository: str | None = None,
        clock: Callable[[], object] | None = None,
    ) -> None:
        """Bind durable OAuth state and session records to an existing store."""

        self._flow.attach_store(
            store,
            tenant_id=tenant_id,
            repository=repository,
            clock=clock,
        )
        if tenant_id is not None:
            self._tenant_id = tenant_id
        if repository is not None:
            self._repository = repository
            if self._expected_repo is None:
                self._expected_repo = repository
        self.state_store = self._flow.state_store
        self.session_store = self._flow.session_store

    bind_store = attach_store
    use_store = attach_store

    @property
    def transport(self) -> object:
        return self._transport

    # ------------------------------------------------------------------
    # HTTP boundary
    # ------------------------------------------------------------------

    def _request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
    ) -> tuple[int, bytes, Mapping[str, str]]:
        try:
            response = self._transport.request(
                method, url, headers, body, self._timeout
            )
        except TypeError:
            try:
                response = self._transport.request(  # type: ignore[call-arg]
                    method=method,
                    url=url,
                    headers=headers,
                    body=body,
                    timeout=self._timeout,
                )
            except Exception:
                raise OAuthTransportError("OAuth request failed") from None
        except Exception:
            raise OAuthTransportError("OAuth request failed") from None
        return _response_parts(response)

    def _headers(self, access_token: object | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": self._user_agent,
            "X-GitHub-Api-Version": GITHUB_API_VERSION,
        }
        if access_token is not None:
            if not isinstance(access_token, str) or not access_token:
                raise OAuthIdentityError("GitHub access token is invalid")
            headers["Authorization"] = f"Bearer {access_token}"
        return headers

    # ------------------------------------------------------------------
    # Authorization, exchange, and identity
    # ------------------------------------------------------------------

    def authorize_url(
        self,
        state: object,
        *,
        code_challenge: str | None = None,
        code_challenge_method: str = PKCE_METHOD,
        redirect_uri: str | None = None,
        scope: str | None = None,
    ) -> str:
        """Build an authorize URL without exposing any secret."""

        if not isinstance(state, str) or not state:
            raise OAuthAdapterError("OAuth state is required")
        parameters = [
            ("client_id", self.config.client_id),
            ("redirect_uri", redirect_uri or self.config.redirect_uri),
            ("state", state),
        ]
        effective_scope = self.config.scope if scope is None else scope
        if effective_scope:
            parameters.append(("scope", effective_scope))
        if code_challenge is not None:
            if isinstance(code_challenge, PKCEPair):
                code_challenge = code_challenge.challenge
            if not isinstance(code_challenge, str) or not code_challenge:
                raise OAuthAdapterError("PKCE challenge is invalid")
            parameters.append(("code_challenge", code_challenge))
            parameters.append(("code_challenge_method", code_challenge_method))
        separator = "&" if "?" in self.config.authorize_endpoint else "?"
        return self.config.authorize_endpoint + separator + urlencode(parameters)

    def begin_login(
        self,
        *,
        now: object | None = None,
        pkce: bool | None = None,
        repository: str | None = None,
        tenant_id: str | None = None,
    ) -> LoginStart:
        return self._flow.begin_login(
            now=now,
            pkce=pkce,
            repository=repository,
            tenant_id=tenant_id,
        )

    def verify_callback(
        self,
        code: object,
        state: object,
        *,
        now: object | None = None,
        required_tenant: str | None = None,
    ) -> Callback:
        return self._flow.verify_callback(
            code, state, now=now, required_tenant=required_tenant
        )

    def exchange_code(
        self,
        code: object,
        code_verifier: object | None = None,
        *,
        redirect_uri: str | None = None,
    ) -> AccessToken:
        if not isinstance(code, str) or not code or any(
            character in code for character in ("\n", "\r", "\x00")
        ):
            raise OAuthExchangeError("authorization code is invalid")
        verifier: str | None = None
        if code_verifier is not None:
            if (
                not isinstance(code_verifier, str)
                or not code_verifier
                or len(code_verifier) > 256
                or any(
                    character in code_verifier
                    for character in ("\n", "\r", "\x00", " ")
                )
            ):
                raise OAuthExchangeError("PKCE verifier is invalid")
            verifier = code_verifier
        secret = _secret_text(self.config.client_secret, "GitHub OAuth client secret")
        if secret is None:
            raise OAuthExchangeError("GitHub OAuth client secret is not configured")
        fields = [
            ("client_id", self.config.client_id),
            ("code", code),
            ("redirect_uri", redirect_uri or self.config.redirect_uri),
            ("grant_type", "authorization_code"),
            ("client_secret", secret),
        ]
        if verifier is not None:
            fields.append(("code_verifier", verifier))
        body = urlencode(fields).encode("utf-8")
        headers = self._headers()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        status, payload, _ = self._request(
            "POST", self.config.token_endpoint, headers, body
        )
        if status < 200 or status >= 300:
            raise OAuthExchangeError(
                f"GitHub OAuth code exchange failed with HTTP {status}"
            )
        try:
            document = _json_body(payload, "GitHub OAuth token")
        except OAuthAdapterError:
            document = _form_document(payload)
        if not isinstance(document, Mapping):
            raise OAuthExchangeError("GitHub OAuth code exchange response is invalid")
        error = document.get("error")
        if error:
            raise OAuthExchangeError("GitHub OAuth code exchange was refused")
        token = document.get("access_token")
        if not isinstance(token, str) or not token or any(
            character in token for character in ("\n", "\r", "\x00", " ")
        ):
            raise OAuthExchangeError("GitHub OAuth code exchange response is invalid")
        scope = document.get("scope")
        token_type = document.get("token_type")
        return AccessToken(
            token,
            scope if isinstance(scope, str) else "",
            token_type if isinstance(token_type, str) else "bearer",
        )

    exchange = exchange_code

    def fetch_user(self, access_token: object) -> GitHubUser:
        status, payload, _ = self._request(
            "GET",
            f"{self.config.api_base.rstrip('/')}/user",
            self._headers(access_token),
            None,
        )
        if status in (401, 403):
            raise OAuthIdentityError("GitHub user fetch was refused")
        if status < 200 or status >= 300:
            raise OAuthIdentityError(
                f"GitHub user fetch failed with HTTP {status}"
            )
        document = _json_body(payload, "GitHub user")
        if not isinstance(document, Mapping):
            raise OAuthIdentityError("GitHub user response is invalid")
        login = _login(document.get("login"))
        identifier = document.get("id")
        if identifier is not None and (
            isinstance(identifier, bool) or not isinstance(identifier, int)
        ):
            raise OAuthIdentityError("GitHub user id is invalid")
        name = document.get("name")
        email = document.get("email")
        organizations = _organization_names(
            document.get("organizations", document.get("orgs"))
        )
        repositories = _repository_names(
            document.get("repositories", document.get("repos"))
        )
        return GitHubUser(
            login=login,
            id=identifier,
            name=name if isinstance(name, str) else "",
            email=email if isinstance(email, str) else "",
            organizations=organizations,
            repositories=repositories,
        )

    fetch_identity = fetch_user

    def fetch_organizations(self, access_token: object) -> tuple[str, ...]:
        status, payload, _ = self._request(
            "GET",
            f"{self.config.api_base.rstrip('/')}/user/orgs?per_page=100",
            self._headers(access_token),
            None,
        )
        if status in (401, 403):
            raise OAuthIdentityError("GitHub organization fetch was refused")
        if status < 200 or status >= 300:
            raise OAuthIdentityError(
                f"GitHub organization fetch failed with HTTP {status}"
            )
        document = _json_body(payload, "GitHub organization")
        if not isinstance(document, list):
            raise OAuthIdentityError("GitHub organization response is invalid")
        return _organization_names(document)

    fetch_orgs = fetch_organizations

    def fetch_repository(
        self, access_token: object, repository: str | None = None
    ) -> str:
        expected = _repository(
            repository or self._expected_repo, "expected_repo"
        )
        if expected is None:
            raise OAuthAdapterError("expected repository is not configured")
        owner, name = expected.split("/", 1)
        status, payload, _ = self._request(
            "GET",
            f"{self.config.api_base.rstrip('/')}/repos/"
            f"{quote(owner, safe='')}/{quote(name, safe='')}",
            self._headers(access_token),
            None,
        )
        if status in (403, 404):
            raise OAuthRepoMismatchError(
                "GitHub account cannot access the expected repository"
            )
        if status < 200 or status >= 300:
            raise OAuthIdentityError(
                f"GitHub repository fetch failed with HTTP {status}"
            )
        document = _json_body(payload, "GitHub repository")
        if not isinstance(document, Mapping):
            raise OAuthIdentityError("GitHub repository response is invalid")
        full_name = document.get("full_name")
        if full_name is None:
            return expected
        if not isinstance(full_name, str) or not _REPOSITORY_RE.fullmatch(full_name):
            raise OAuthIdentityError("GitHub repository response is invalid")
        if full_name.casefold() != expected.casefold():
            raise OAuthRepoMismatchError(
                "GitHub repository does not match the expected repository"
            )
        return full_name

    def verify_operator(self, user: GitHubUser) -> GitHubUser:
        if not isinstance(user, GitHubUser):
            raise OAuthIdentityError("GitHub identity is invalid")
        if self._expected_operator is not None:
            if user.login.casefold() != self._expected_operator.casefold():
                raise OAuthBindingError(
                    "GitHub account is not the expected operator"
                )
        return user

    def verify_org(
        self,
        user: GitHubUser,
        *,
        access_token: object | None = None,
        organizations: tuple[str, ...] | None = None,
    ) -> GitHubUser:
        self.verify_operator(user)
        if self._expected_org is not None:
            expected = self._expected_org.casefold()
            names = (
                organizations
                if organizations is not None
                else user.organizations
            )
            if not names and access_token is not None:
                names = self.fetch_organizations(access_token)
            if expected not in {name.casefold() for name in names}:
                raise OAuthOrgMismatchError(
                    "GitHub account is not a member of the expected organization"
                )
        return user

    def verify_repo(
        self,
        access_token: object,
        repository: str | None = None,
        *,
        user: GitHubUser | None = None,
    ) -> str:
        expected_repo = _repository(
            repository or self._expected_repo, "expected_repo"
        )
        if expected_repo is None:
            raise OAuthAdapterError("expected repository is not configured")
        if user is not None:
            known = {name.casefold() for name in user.repositories}
            if expected_repo.casefold() in known:
                return expected_repo
            if user.repositories:
                raise OAuthRepoMismatchError(
                    "GitHub repository does not match the expected repository"
                )
        return self.fetch_repository(access_token, expected_repo)

    check_repo = verify_repo

    def verify_identity(
        self,
        user: GitHubUser,
        *,
        access_token: object | None = None,
        organizations: tuple[str, ...] | None = None,
        repository: str | None = None,
    ) -> GitHubUser:
        """Check the expected operator, organization, and repository bindings."""

        self.verify_org(
            user,
            access_token=access_token,
            organizations=organizations,
        )
        expected_repo = _repository(
            repository or self._expected_repo, "expected_repo"
        )
        if expected_repo is not None:
            known = {name.casefold() for name in user.repositories}
            if expected_repo.casefold() not in known:
                if user.repositories:
                    raise OAuthRepoMismatchError(
                        "GitHub repository does not match the expected "
                        "repository"
                    )
                if access_token is None:
                    raise OAuthRepoMismatchError(
                        "GitHub repository binding cannot be verified"
                    )
                self.fetch_repository(access_token, expected_repo)
        return user

    check_binding = verify_identity
    check_membership = verify_identity
    check_org = verify_org

    def exchange_identity(
        self,
        code: object,
        code_verifier: object | None = None,
        *,
        repository: str | None = None,
    ) -> OAuthIdentity:
        token = self.exchange_code(code, code_verifier)
        user = self.fetch_user(token)
        organizations = user.organizations
        if self._expected_org is not None and not organizations:
            organizations = self.fetch_organizations(token)
        bound_repository = _repository(
            repository or self._expected_repo or self._repository,
            "expected_repo",
        )
        user = self.verify_identity(
            user,
            access_token=token,
            organizations=organizations,
            repository=bound_repository,
        )
        return OAuthIdentity(
            user=user,
            access_token=token,
            organizations=organizations,
            repository=bound_repository,
        )

    def complete_login(
        self,
        code: object,
        state: object,
        *,
        tenant_id: str | None = None,
        now: object | None = None,
        required_tenant: str | None = None,
        repository: str | None = None,
        user: GitHubUser | None = None,
    ) -> OAuthLoginResult:
        tenant = tenant_id or self._tenant_id or required_tenant
        callback = self.verify_callback(
            code,
            state,
            now=now,
            required_tenant=tenant if tenant is not None else required_tenant,
        )
        token = self.exchange_code(callback.code, callback.code_verifier or None)
        identity_user = user if user is not None else self.fetch_user(token)
        if (
            self._expected_operator is not None
            and identity_user.login.casefold()
            != self._expected_operator.casefold()
        ):
            raise OAuthBindingError(
                "GitHub account is not the expected operator"
            )
        organizations = identity_user.organizations
        if self._expected_org is not None and not organizations:
            organizations = self.fetch_organizations(token)
        identity_user = self.verify_identity(
            identity_user,
            access_token=token,
            organizations=organizations,
            repository=repository,
        )
        if tenant is None:
            raise OAuthBindingError("a tenant binding is required for a session")
        repo = _repository(
            repository
            or self._expected_repo
            or (
                identity_user.repositories[0]
                if identity_user.repositories
                else None
            ),
            "repository",
        )
        session_token = self.issue_session(
            identity_user.login,
            tenant,
            repo_id=repo,
            now=now,
        )
        session = self.verify_session(session_token, now=now)
        identity = OAuthIdentity(
            user=identity_user,
            access_token=token,
            organizations=organizations,
            repository=repo,
        )
        return OAuthLoginResult(
            identity=identity,
            session=session,
            session_token=session_token,
            callback=callback,
        )

    authenticate = complete_login
    callback = complete_login
    login = complete_login
    authorization_url = authorize_url
    build_authorize_url = authorize_url
    start_login = begin_login
    exchange_token = exchange_code
    get_user = fetch_user
    fetch_authenticated_user = fetch_user
    get_organizations = fetch_organizations
    exchange_and_fetch = exchange_identity

    # ------------------------------------------------------------------
    # Session boundary (delegates to the pure auth flow)
    # ------------------------------------------------------------------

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
        return self._flow.issue_session(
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
            csrf_token=csrf_token,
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
        return self._flow.verify_session(
            token,
            now=now,
            required_tenant=required_tenant,
            required_operator=required_operator,
            required_repo=required_repo,
            required_repository=required_repository,
        )

    def revoke_session(
        self,
        token: object,
        *,
        now: object | None = None,
        tenant_id: str | None = None,
    ) -> bool:
        return self._flow.revoke_session(token, now=now, tenant_id=tenant_id)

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
        return self._flow.rotate_session(
            token,
            now=now,
            required_tenant=required_tenant,
            required_operator=required_operator,
            required_repo=required_repo,
            required_repository=required_repository,
            ttl_seconds=ttl_seconds,
            csrf_token=csrf_token,
        )

    rotate = rotate_session
    issue_rotated_session = rotate_session

    def revoke_all_sessions(
        self,
        *,
        tenant_id: str | None = None,
        operator_id: str | None = None,
        now: object | None = None,
    ) -> int:
        return self._flow.revoke_all_sessions(
            tenant_id=tenant_id,
            operator_id=operator_id,
            now=now,
        )

    logout_all = revoke_all_sessions


def _form_document(body: bytes) -> Mapping[str, str]:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        raise OAuthExchangeError(
            "GitHub OAuth code exchange response is invalid"
        ) from None
    pairs = parse_qsl(text, keep_blank_values=True)
    if not pairs:
        raise OAuthExchangeError("GitHub OAuth code exchange response is invalid")
    return dict(pairs)


GitHubOAuthClient = GitHubOAuthAdapter
OAuthAdapter = GitHubOAuthAdapter
OAuthClient = GitHubOAuthAdapter
GitHubOAuthTransport = Transport
OAuthTransport = Transport
OAuthHTTPTransport = Transport
HTTPResponse = Response

__all__ = [
    "AccessToken",
    "Callback",
    "CallbackError",
    "ConfigurationError",
    "DEFAULT_SCOPE",
    "DEFAULT_TIMEOUT_SECONDS",
    "DEFAULT_USER_AGENT",
    "GITHUB_API_BASE",
    "GITHUB_API_VERSION",
    "GITHUB_AUTHORIZE_ENDPOINT",
    "GITHUB_TOKEN_ENDPOINT",
    "GitHubOAuthAdapter",
    "GitHubOAuthClient",
    "GitHubOAuthSettings",
    "GitHubOAuthTransport",
    "GitHubOAuthUser",
    "GitHubUser",
    "HTTPResponse",
    "LoginStart",
    "MAX_RESPONSE_BYTES",
    "OAuthAdapter",
    "OAuthAdapterError",
    "OAuthBindingError",
    "OAuthClient",
    "OAuthConfig",
    "OAuthError",
    "OAuthExchangeError",
    "OAuthIdentity",
    "OAuthIdentityError",
    "OAuthLoginResult",
    "OAuthOrgMismatchError",
    "OAuthRepoMismatchError",
    "OAuthResponse",
    "OAuthSettings",
    "OAuthHTTPTransport",
    "OAuthTransport",
    "OAuthTransportError",
    "OrgMismatchError",
    "PKCEPair",
    "PKCE_METHOD",
    "RepoMismatchError",
    "Response",
    "Session",
    "SessionError",
    "TokenExchangeError",
    "Transport",
    "TransportError",
    "UrllibTransport",
    "UserFetchError",
    "create_pkce",
]
