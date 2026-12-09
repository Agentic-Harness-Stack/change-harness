"""Optional Remote UI auth, tenant, and read-route foundation.

The module is the single-tenant, injectable browser foundation for the control
plane.  It adds no real network I/O and no persistence: the GitHub code
exchange is supplied by the caller, the tenant is one exact
:class:`control_plane.tenants.TenantBinding`, config/evidence reads may use
injected readers, and login audit events use the existing hash-chained
:class:`control_plane.audit.AuditLog` when one is supplied.

Routes are registered only when :func:`control_plane.app.create_app` receives a
:class:`RemoteUI` (or a router factory), so an application without ``ui`` keeps
exactly its previous health and webhook routes.  The HTTP surface is a
foundation, not the versioned ``/v1`` service contract:

* ``GET /ui/login`` issues a single-use OAuth state and redirects to GitHub.
* ``GET /ui/callback`` verifies the state cookie and state token, exchanges the
  code through the injected callable, binds the session to the single tenant,
  audits the login, and sets the session cookie.
* ``GET /ui/``, ``GET /ui/config``, and ``GET /ui/evidence`` require a valid
  HMAC session for the bound tenant; a tenant mismatch is ``403``.
* ``POST /ui/logout`` requires a session-derived CSRF token and clears the
  session cookie.

Secrets, authorization codes, state values, session tokens, and CSRF tokens are
never rendered in a response body, an error message, or a redirect URL.  The
authorize URL necessarily carries the OAuth ``state``, as the protocol
requires.  Cookies use the ``__Host-`` prefix with ``Secure``, ``HttpOnly``,
``SameSite=Lax``, and ``Path=/``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import inspect
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from .audit import AuditError
from .auth import (
    Callback,
    CallbackError,
    GitHubOAuth,
    LoginStart,
    OAuthError,
    Session,
    SessionError,
    SessionInvalidError,
    SessionMismatchError,
    StateError,
    StateExpiredError,
    StateMismatchError,
    StateReplayError,
)
from .tenants import (
    CrossTenantError,
    OperatorMismatchError,
    ProviderMismatchError,
    RepositoryMismatchError,
    TenantAuthorizationError,
    TenantBinding,
    TenantError,
)

try:
    from fastapi import APIRouter, Request
    from fastapi.responses import JSONResponse, RedirectResponse
except ImportError:
    APIRouter = None  # type: ignore[assignment,misc]
    Request = None  # type: ignore[assignment,misc]
    JSONResponse = None  # type: ignore[assignment,misc]
    RedirectResponse = None  # type: ignore[assignment,misc]
    FASTAPI_AVAILABLE = False
else:
    FASTAPI_AVAILABLE = True

SESSION_COOKIE_NAME = "__Host-ch_session"
STATE_COOKIE_NAME = "__Host-ch_oauth_state"
CSRF_HEADER_NAME = "X-CSRF-Token"
POST_LOGIN_PATH = "/ui/"
CSRF_PURPOSE = b"change-harness/ui-csrf/v1"
CSRF_TOKEN_VERSION = "v1"

_OPERATOR_KEYS = ("operator_id", "operator", "login", "sub", "user")
_TENANT_KEYS = ("tenant_id", "tenant")
_PROVIDER_KEYS = ("provider",)
_TARGET_KEYS = ("repo", "repository", "project", "target")
_NO_STORE = "no-store"
_CSP = (
    "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'self'"
)
_GENERIC_ERROR = "the request could not be completed"


class WebUIError(RuntimeError):
    """Base class for Remote UI foundation failures; no secrets in messages."""


class WebUIConfigurationError(WebUIError):
    """The UI foundation was constructed with an invalid dependency."""


class WebUIUnavailableError(WebUIError):
    """FastAPI is not installed, so no UI router can be built."""


class UIExchangeError(WebUIError):
    """The injected OAuth code exchange failed or is not configured."""


class UIIdentityError(WebUIError):
    """The exchanged identity is missing or has an invalid shape."""


class UIAuditError(WebUIError):
    """The login audit event could not be recorded."""


class UICSRFError(WebUIError):
    """A state-changing request did not carry the session CSRF token."""


@dataclass(frozen=True)
class LoginResult:
    """The verified operator session and its browser-safe metadata."""

    session_token: str = field(repr=False)
    operator_id: str
    tenant_id: str
    target: str
    csrf_token: str = field(repr=False)

    def __repr__(self) -> str:
        return (
            f"LoginResult(operator_id={self.operator_id!r}, "
            f"tenant_id={self.tenant_id!r}, target={self.target!r})"
        )


def _secret_bytes(value: object, label: str) -> bytes:
    if isinstance(value, str):
        data = value.encode("utf-8")
    elif isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
    else:
        raise WebUIConfigurationError(f"{label} must be a string or bytes")
    if not data:
        raise WebUIConfigurationError(f"{label} is required")
    return data


def _identity_mapping(identity: object) -> Mapping[object, object] | None:
    if isinstance(identity, Mapping):
        return identity
    return None


def _identity_value(identity: object, keys: tuple[str, ...]) -> object | None:
    if isinstance(identity, str):
        return identity if keys == _OPERATOR_KEYS else None
    values = _identity_mapping(identity)
    if values is not None:
        for key in keys:
            if key in values and values[key] is not None:
                return values[key]
        return None
    for key in keys:
        try:
            value = getattr(identity, key)
        except AttributeError:
            continue
        if value is not None:
            return value
    return None


def _identity_text(
    identity: object,
    keys: tuple[str, ...],
    label: str,
) -> str | None:
    value = _identity_value(identity, keys)
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not value
        or value.strip() != value
        or any(character in value for character in ("\n", "\r", "\x00"))
    ):
        raise UIIdentityError(f"OAuth identity {label} is invalid")
    return value


async def _resolve(value: object) -> object:
    if inspect.isawaitable(value):
        return await value
    return value


class RemoteUI:
    """Single-tenant Remote UI routes plus their pure auth/tenant helpers."""

    def __init__(
        self,
        oauth: GitHubOAuth,
        tenant: TenantBinding,
        *,
        audit: Any = None,
        exchange_code: Callable[[str], object] | None = None,
        config_reader: Callable[[Session], object] | None = None,
        evidence_reader: Callable[[Session], object] | None = None,
        post_login_path: str = POST_LOGIN_PATH,
    ) -> None:
        if not isinstance(oauth, GitHubOAuth):
            raise WebUIConfigurationError(
                "oauth must be a GitHubOAuth instance"
            )
        if not isinstance(tenant, TenantBinding):
            raise WebUIConfigurationError(
                "tenant must be a TenantBinding instance"
            )
        if audit is not None and not callable(getattr(audit, "append", None)):
            raise WebUIConfigurationError("audit must provide append()")
        for label, value in (
            ("exchange_code", exchange_code),
            ("config_reader", config_reader),
            ("evidence_reader", evidence_reader),
        ):
            if value is not None and not callable(value):
                raise WebUIConfigurationError(f"{label} must be callable")
        if (
            not isinstance(post_login_path, str)
            or not post_login_path.startswith("/")
            or post_login_path.startswith("//")
            or any(
                character in post_login_path
                for character in ("\n", "\r", "\x00", "\\")
            )
        ):
            raise WebUIConfigurationError(
                "post_login_path must be an absolute local path"
            )
        secret = (
            oauth.config.session_secret
            if oauth.config.session_secret is not None
            else oauth.config.state_secret
        )
        self.oauth = oauth
        self.tenant = tenant
        self.audit = audit
        self.exchange_code = exchange_code
        self.config_reader = config_reader
        self.evidence_reader = evidence_reader
        self.post_login_path = post_login_path
        self._csrf_key = hmac.new(
            _secret_bytes(secret, "session secret"),
            CSRF_PURPOSE,
            hashlib.sha256,
        ).digest()

    def begin_login(self, *, now: object | None = None) -> LoginStart:
        """Issue a single-use OAuth state and build the authorize URL."""

        return self.oauth.begin_login(now=now)

    def verify_callback(
        self,
        code: object,
        state: object,
        *,
        state_cookie: object = None,
        now: object | None = None,
    ) -> Callback:
        """Bind the callback state to the browser cookie and consume it once."""

        if not isinstance(state_cookie, str) or not state_cookie:
            raise StateMismatchError("OAuth state cookie is missing")
        if not isinstance(state, str) or not state:
            raise StateMismatchError("OAuth state is missing")
        try:
            matches = hmac.compare_digest(state_cookie, state)
        except TypeError:
            matches = False
        if not matches:
            raise StateMismatchError("OAuth state cookie does not match")
        return self.oauth.verify_callback(code, state, now=now)

    async def exchange(self, callback: Callback) -> object:
        """Run the injected, network-free-by-default code exchange."""

        if self.exchange_code is None:
            raise UIExchangeError("OAuth code exchange is not configured")
        try:
            value = self.exchange_code(callback.code)
            return await _resolve(value)
        except WebUIError:
            raise
        except Exception:
            raise UIExchangeError("OAuth code exchange failed") from None

    def complete_login(self, callback: Callback, identity: object) -> LoginResult:
        """Bind the exchanged identity to the tenant, issue a session, audit.

        ``callback`` has already passed state validation; ``identity`` must
        carry an operator id and, when it carries tenant/provider/repository
        claims, they must equal the configured single-tenant binding.
        """

        operator = _identity_text(identity, _OPERATOR_KEYS, "operator id")
        if operator is None:
            raise UIIdentityError("OAuth identity has no operator id")
        self._authorize_identity(identity, operator)
        session_token = self.oauth.issue_session(
            operator, self.tenant.tenant_id
        )
        self._audit_login(operator)
        return LoginResult(
            session_token=session_token,
            operator_id=operator,
            tenant_id=self.tenant.tenant_id,
            target=self.tenant.target,
            csrf_token=self.csrf_token(session_token),
        )

    def _authorize_identity(self, identity: object, operator: str) -> None:
        tenant = _identity_text(identity, _TENANT_KEYS, "tenant id")
        if tenant is not None and tenant != self.tenant.tenant_id:
            raise CrossTenantError(
                "OAuth identity does not match the single-tenant binding"
            )
        provider = _identity_text(identity, _PROVIDER_KEYS, "provider")
        if (
            provider is not None
            and provider.casefold() != self.tenant.provider
        ):
            raise ProviderMismatchError(
                "OAuth identity provider does not match the binding"
            )
        for key in _TARGET_KEYS:
            value = _identity_value(identity, (key,))
            if value is None:
                continue
            if not isinstance(value, str) or not value:
                raise UIIdentityError("OAuth identity target is invalid")
            if value != self.tenant.target:
                raise RepositoryMismatchError(
                    "OAuth identity repository/project does not match "
                    "the binding"
                )
        if (
            self.tenant.operator_id is not None
            and operator != self.tenant.operator_id
        ):
            raise OperatorMismatchError(
                "OAuth identity is not the bound operator"
            )

    def _audit_login(self, operator: str) -> None:
        if self.audit is None:
            return
        try:
            self.audit.append(
                actor=operator,
                tenant=self.tenant.tenant_id,
                action="login",
                target=self.tenant.target,
                result="success",
            )
        except AuditError:
            raise UIAuditError("login audit could not be recorded") from None
        except Exception:
            raise UIAuditError("login audit could not be recorded") from None

    def _audit_logout(self, session: Session) -> None:
        if self.audit is None:
            return
        try:
            self.audit.append(
                actor=session.operator_id,
                tenant=self.tenant.tenant_id,
                action="logout",
                target=self.tenant.target,
                result="success",
            )
        except Exception:
            return

    def csrf_token(self, session_token: object) -> str:
        """Derive a per-session CSRF token from the signed session token."""

        if not isinstance(session_token, str) or not session_token:
            raise SessionInvalidError("session token is invalid")
        digest = hmac.new(
            self._csrf_key,
            CSRF_PURPOSE + b"." + session_token.encode("utf-8"),
            hashlib.sha256,
        ).digest()
        return (
            CSRF_TOKEN_VERSION
            + "."
            + base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        )

    def verify_csrf(self, session_token: object, token: object) -> bool:
        if not isinstance(token, str) or not token:
            return False
        try:
            expected = self.csrf_token(session_token)
        except (SessionError, UnicodeError, ValueError):
            return False
        try:
            return hmac.compare_digest(expected, token)
        except TypeError:
            return False

    def authenticate(self, session_token: object) -> Session:
        if session_token is None:
            raise SessionInvalidError("session cookie is missing")
        return self.oauth.verify_session(session_token)

    session_from_cookie = authenticate

    def authorize_session(
        self,
        session: Session,
        tenant: str | None = None,
    ) -> bool:
        """Require the session, query tenant, and bound operator to match."""

        if not isinstance(session, Session):
            raise SessionInvalidError("session is invalid")
        if session.tenant_id != self.tenant.tenant_id:
            raise SessionMismatchError(
                "session token is not valid for the required tenant"
            )
        if tenant is not None and tenant != self.tenant.tenant_id:
            raise SessionMismatchError(
                "session token is not valid for the required tenant"
            )
        if (
            self.tenant.operator_id is not None
            and session.operator_id != self.tenant.operator_id
        ):
            raise SessionMismatchError(
                "session token is not valid for the required operator"
            )
        return True

    def logout(self, session_token: object, csrf_token: object) -> Session:
        """Verify CSRF for a state-changing logout and return the session."""

        session = self.authenticate(session_token)
        self.authorize_session(session)
        if not self.verify_csrf(session_token, csrf_token):
            raise UICSRFError("CSRF token is invalid")
        self._audit_logout(session)
        return session

    def default_config(self) -> dict[str, object]:
        """Non-secret single-tenant metadata safe to render in the UI."""

        return {
            "tenant_id": self.tenant.tenant_id,
            "provider": self.tenant.provider,
            "target": self.tenant.target,
            "repo": self.tenant.repo,
            "project": self.tenant.project,
            "operator_id": self.tenant.operator_id,
        }

    async def read_config(self, session: Session) -> object:
        self.authorize_session(session)
        if self.config_reader is None:
            return self.default_config()
        return await _resolve(self.config_reader(session))

    async def read_evidence(self, session: Session) -> object:
        self.authorize_session(session)
        if self.evidence_reader is None:
            return []
        return await _resolve(self.evidence_reader(session))

    def router(self) -> Any:
        """Build the optional FastAPI router with ``/ui`` routes."""

        if not FASTAPI_AVAILABLE:
            raise WebUIUnavailableError(
                "FastAPI is not installed; install "
                "change-harness-control-plane[server]"
            )
        ui = self
        router = APIRouter()

        @router.get("/ui/login")
        async def ui_login() -> Any:
            try:
                start = ui.begin_login()
                _validate_authorize_url(start.authorize_url)
            except Exception:
                return _json_error(
                    500, "login_unavailable", "login could not be started"
                )
            response = RedirectResponse(start.authorize_url, status_code=303)
            _set_state_cookie(
                response,
                start.state,
                ui.oauth.config.state_ttl_seconds,
            )
            _security_headers(response)
            return response

        @router.get("/ui/callback")
        async def ui_callback(request: Request) -> Any:
            try:
                if request.query_params.get("error") is not None:
                    return _state_cleared(
                        _json_error(
                            400,
                            "oauth_denied",
                            "OAuth login was not completed",
                        )
                    )
                code = request.query_params.get("code")
                state = request.query_params.get("state")
                state_cookie = request.cookies.get(STATE_COOKIE_NAME)
                callback = ui.verify_callback(
                    code, state, state_cookie=state_cookie
                )
                identity = await ui.exchange(callback)
                result = ui.complete_login(callback, identity)
            except StateExpiredError:
                return _state_cleared(
                    _json_error(400, "state_expired", "OAuth state expired")
                )
            except StateReplayError:
                return _state_cleared(
                    _json_error(400, "state_replayed", "OAuth state was used")
                )
            except StateError:
                return _state_cleared(
                    _json_error(
                        400, "state_mismatch", "OAuth state was rejected"
                    )
                )
            except CallbackError:
                return _state_cleared(
                    _json_error(
                        400, "callback_invalid", "OAuth callback is invalid"
                    )
                )
            except SessionError:
                return _state_cleared(
                    _json_error(
                        500, "session_unavailable", "session was not issued"
                    )
                )
            except OAuthError:
                return _state_cleared(
                    _json_error(
                        400, "callback_invalid", "OAuth callback is invalid"
                    )
                )
            except UIExchangeError:
                return _state_cleared(
                    _json_error(
                        502, "exchange_failed", "OAuth code exchange failed"
                    )
                )
            except UIIdentityError:
                return _state_cleared(
                    _json_error(
                        502, "identity_invalid", "OAuth identity is invalid"
                    )
                )
            except TenantAuthorizationError:
                return _state_cleared(
                    _json_error(
                        403, "tenant_denied", "identity is not authorized"
                    )
                )
            except TenantError:
                return _state_cleared(
                    _json_error(
                        403, "tenant_denied", "identity is not authorized"
                    )
                )
            except UIAuditError:
                return _state_cleared(
                    _json_error(
                        500, "audit_unavailable", "login was not recorded"
                    )
                )
            except Exception:
                return _state_cleared(
                    _json_error(500, "internal_error", _GENERIC_ERROR)
                )
            response = RedirectResponse(
                ui.post_login_path, status_code=303
            )
            _set_session_cookie(
                response,
                result.session_token,
                ui.oauth.config.session_ttl_seconds,
            )
            _clear_state_cookie(response)
            _security_headers(response)
            return response

        @router.get("/ui/")
        async def ui_dashboard(request: Request) -> Any:
            token = request.cookies.get(SESSION_COOKIE_NAME)
            try:
                session = ui.authenticate(token)
                ui.authorize_session(
                    session, request.query_params.get("tenant")
                )
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _json_error(
                    403, "tenant_denied", "session is not authorized"
                )
            except SessionError:
                return _json_error(
                    401, "unauthenticated", "a session is required"
                )
            except Exception:
                return _json_error(500, "internal_error", _GENERIC_ERROR)
            return _json_ok(
                {
                    "operator": session.operator_id,
                    "operator_id": session.operator_id,
                    "tenant": session.tenant_id,
                    "tenant_id": session.tenant_id,
                    "provider": ui.tenant.provider,
                    "target": ui.tenant.target,
                    "repo": ui.tenant.repo,
                    "project": ui.tenant.project,
                    "csrf_token": csrf,
                    "expires_at": session.expires_at,
                }
            )

        @router.get("/ui/config")
        async def ui_config(request: Request) -> Any:
            token = request.cookies.get(SESSION_COOKIE_NAME)
            try:
                session = ui.authenticate(token)
                ui.authorize_session(
                    session, request.query_params.get("tenant")
                )
                config = await ui.read_config(session)
            except SessionMismatchError:
                return _json_error(
                    403, "tenant_denied", "session is not authorized"
                )
            except SessionError:
                return _json_error(
                    401, "unauthenticated", "a session is required"
                )
            except Exception:
                return _json_error(500, "internal_error", _GENERIC_ERROR)
            return _json_ok(
                {"tenant": session.tenant_id, "config": config}
            )

        @router.get("/ui/evidence")
        async def ui_evidence(request: Request) -> Any:
            token = request.cookies.get(SESSION_COOKIE_NAME)
            try:
                session = ui.authenticate(token)
                ui.authorize_session(
                    session, request.query_params.get("tenant")
                )
                evidence = await ui.read_evidence(session)
            except SessionMismatchError:
                return _json_error(
                    403, "tenant_denied", "session is not authorized"
                )
            except SessionError:
                return _json_error(
                    401, "unauthenticated", "a session is required"
                )
            except Exception:
                return _json_error(500, "internal_error", _GENERIC_ERROR)
            return _json_ok(
                {
                    "tenant": session.tenant_id,
                    "evidence": evidence,
                }
            )

        @router.post("/ui/logout")
        async def ui_logout(request: Request) -> Any:
            token = request.cookies.get(SESSION_COOKIE_NAME)
            csrf = await _csrf_from_request(request)
            try:
                ui.logout(token, csrf)
            except UICSRFError:
                return _json_error(
                    403, "csrf_invalid", "CSRF token is invalid"
                )
            except SessionMismatchError:
                return _json_error(
                    403, "tenant_denied", "session is not authorized"
                )
            except SessionError:
                return _json_error(
                    401, "unauthenticated", "a session is required"
                )
            except Exception:
                return _json_error(500, "internal_error", _GENERIC_ERROR)
            response = _json_ok({"logged_out": True})
            _clear_session_cookie(response)
            _clear_state_cookie(response)
            return response

        return router


ControlPlaneUI = RemoteUI
UI = RemoteUI


def build_router(ui: RemoteUI) -> Any:
    """Build the UI router from a :class:`RemoteUI` instance."""

    if not isinstance(ui, RemoteUI):
        raise WebUIConfigurationError("ui must be a RemoteUI instance")
    return ui.router()


create_ui_router = build_router


async def _csrf_from_request(request: Request) -> object:
    token = request.headers.get(CSRF_HEADER_NAME)
    if token:
        return token
    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type == "application/json":
        try:
            payload = await request.json()
        except Exception:
            return None
        if isinstance(payload, Mapping):
            return payload.get("csrf_token")
        return None
    if media_type == "application/x-www-form-urlencoded":
        try:
            form = await request.form()
        except Exception:
            return None
        return form.get("csrf_token")
    return None


def _security_headers(response: Any) -> None:
    response.headers.setdefault("Cache-Control", _NO_STORE)
    response.headers.setdefault("Pragma", "no-cache")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Content-Security-Policy", _CSP)


def _json_response(payload: Mapping[str, object], status_code: int) -> Any:
    try:
        body = dict(payload)
        json.dumps(body, allow_nan=False)
        response = JSONResponse(body, status_code=status_code)
    except (TypeError, ValueError):
        response = JSONResponse(
            {
                "ok": False,
                "error": {
                    "code": "internal_error",
                    "message": _GENERIC_ERROR,
                },
            },
            status_code=500,
        )
    _security_headers(response)
    return response


def _json_ok(payload: Mapping[str, object] | None = None) -> Any:
    body = dict(payload or {})
    body["ok"] = True
    return _json_response(body, 200)


def _json_error(status_code: int, code: str, message: str) -> Any:
    return _json_response(
        {"ok": False, "error": {"code": code, "message": message}},
        status_code,
    )


def _set_state_cookie(response: Any, state: str, ttl_seconds: int) -> None:
    response.set_cookie(
        STATE_COOKIE_NAME,
        state,
        max_age=ttl_seconds,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def _clear_state_cookie(response: Any) -> None:
    response.delete_cookie(
        STATE_COOKIE_NAME,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def _set_session_cookie(
    response: Any, session_token: str, ttl_seconds: int
) -> None:
    response.set_cookie(
        SESSION_COOKIE_NAME,
        session_token,
        max_age=ttl_seconds,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def _clear_session_cookie(response: Any) -> None:
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )


def _state_cleared(response: Any) -> Any:
    _clear_state_cookie(response)
    _security_headers(response)
    return response


def _validate_authorize_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise WebUIConfigurationError(
            "OAuth authorize URL must be an absolute http(s) URL"
        )
    return value


__all__ = [
    "CSRF_HEADER_NAME",
    "CSRF_PURPOSE",
    "ControlPlaneUI",
    "FASTAPI_AVAILABLE",
    "LoginResult",
    "POST_LOGIN_PATH",
    "RemoteUI",
    "SESSION_COOKIE_NAME",
    "STATE_COOKIE_NAME",
    "UI",
    "UIAuditError",
    "UICSRFError",
    "UIExchangeError",
    "UIIdentityError",
    "WebUIError",
    "WebUIConfigurationError",
    "WebUIUnavailableError",
    "build_router",
    "create_ui_router",
]
