"""Optional Remote UI pages, auth, tenant, and read-only data layer.

The module is the single-tenant, injectable browser UI for the control plane.
It adds no real network I/O and no persistence: the GitHub code exchange is
supplied by the caller, the tenant is one exact
:class:`control_plane.tenancy.TenantBinding`, dashboard/config/evidence data may
come from an injected provider, and login audit events use the existing
hash-chained :class:`control_plane.audit.AuditLog` when one is supplied.

Routes are registered only when :func:`control_plane.api.app.create_app` receives a
:class:`RemoteUI` (or a router factory), or when the deployment explicitly
enables the environment-built UI, so an application without ``ui`` keeps
exactly its previous health and webhook routes.  The HTTP surface is a
foundation, not the versioned ``/v1`` service contract:

* ``GET /ui/login`` renders the login landing page (a valid session redirects
  to the dashboard).
* ``GET /ui/login/start`` issues a single-use OAuth state and redirects to
  GitHub.
* ``GET /ui/callback`` verifies the state cookie and state token, exchanges the
  code through the injected callable, binds the session to the single tenant,
  audits the login, and sets the session cookie.  Failures render an HTML error
  page with a fixed, non-secret message.
* ``GET /ui/``, ``GET /ui/config``, and ``GET /ui/evidence`` require a valid
  HMAC session for the bound tenant; a tenant mismatch is ``403``.  They render
  read-only HTML from the tenant binding plus the injected data provider.
* ``GET /ui/publication`` and ``GET /ui/api/publication`` require the same
  session and render only injected publication data: request state, one
  publisher/check outcome, format-checked evidence/permit digests, and recent
  decision summaries.  The JSON view fixes ``authorizes_merge: false``.  No
  publication provider is created implicitly, and neither route writes to a
  host or grants authority.
* ``POST /ui/logout`` requires a session-derived CSRF token (header, JSON body,
  or HTML form field) and clears the session cookie.
* ``GET /ui/assets/app.css`` serves the one inline stylesheet.

Secrets, authorization codes, state values, session tokens, and filesystem
paths are never rendered in a response body, an error message, or a redirect
URL.  The authorize URL necessarily carries the OAuth ``state``, as the
protocol requires.  Cookies use the ``__Host-`` prefix with ``Secure``,
``HttpOnly``, ``SameSite=Lax``, and ``Path=/``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import inspect
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

from . import assets as web_assets
from .publication import (
    UIDecision,
    UIPublicationRequest,
    UIPublicationView,
    UIPublisherOutcome,
    build_publication_view,
)
from ..audit import AuditError
from ..auth import (
    Callback,
    CallbackError,
    GitHubOAuth,
    LoginStart,
    OAuthError,
    Session,
    SessionError,
    SessionInvalidError,
    SessionMismatchError,
    SessionStoreError,
    StateError,
    StateExpiredError,
    StateMismatchError,
    StateReplayError,
)
from ..oauth import (
    GitHubOAuthAdapter,
    OAuthAdapterError,
    OAuthBindingError,
    OAuthExchangeError,
    OAuthIdentityError,
    OAuthTransportError,
)
from ..persistence import StoreError, StoreMismatchError, StoreViewProvider
from ..tenancy import (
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
    from fastapi.responses import HTMLResponse, RedirectResponse, Response
except ImportError:
    APIRouter = None  # type: ignore[assignment,misc]
    Request = None  # type: ignore[assignment,misc]
    HTMLResponse = None  # type: ignore[assignment,misc]
    RedirectResponse = None  # type: ignore[assignment,misc]
    Response = None  # type: ignore[assignment,misc]
    FASTAPI_AVAILABLE = False
else:
    FASTAPI_AVAILABLE = True

SESSION_COOKIE_NAME = "__Host-ch_session"
STATE_COOKIE_NAME = "__Host-ch_oauth_state"
CSRF_HEADER_NAME = "X-CSRF-Token"
LOGIN_PATH = "/ui/login"
POST_LOGIN_PATH = "/ui/"
CSRF_PURPOSE = b"change-harness/ui-csrf/v1"
CSRF_TOKEN_VERSION = "v1"

_OPERATOR_KEYS = ("operator_id", "operator", "login", "sub", "user")
_TENANT_KEYS = ("tenant_id", "tenant")
_PROVIDER_KEYS = ("provider",)
_TARGET_KEYS = ("repo", "repository", "project", "target")
_REVIEWER_KEYS = ("reviewer_status", "reviewer", "review")
_GRANT_KEYS = ("grant_status", "grant", "permit_status", "permit")
_VERIFICATION_KEYS = (
    "verification_status",
    "verification",
    "verified",
)
_CONFIG_KEYS = ("config", "configuration")
_EVIDENCE_KEYS = ("evidence", "items", "evidence_items")
_SECRET_KEY_MARKERS = (
    "secret",
    "token",
    "password",
    "credential",
    "private_key",
    "authorization",
    "cookie",
)
_NO_STORE = "no-store"
_CSP = (
    "default-src 'none'; script-src 'none'; style-src 'self'; "
    "img-src 'self'; connect-src 'none'; font-src 'none'; "
    "object-src 'none'; media-src 'none'; frame-src 'none'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_CLEAR_SITE_DATA = '"cache", "cookies", "storage"'
_GENERIC_ERROR = "the request could not be completed"
_UNKNOWN = "unknown"
_PATH_RE = re.compile(r"[A-Za-z]:[\\/]")
_FILE_URI_RE = re.compile(r"(?i)\bfile:(?://)?\S*")
_EMBEDDED_PATH_RE = re.compile(r"(?<!\S)(?:[A-Za-z]:[\\/]|/(?!/))\S+")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_TOKEN_VALUE_RE = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})"
)
_PUBLICATION_METHOD_GROUPS = (
    (
        ("publication", "publication_request", "publication_status"),
        "publication",
    ),
    (
        ("publisher", "publisher_outcome", "check_outcome"),
        "publisher",
    ),
    (
        ("decisions", "recent_decisions", "decision_history"),
        "decisions",
    ),
)
_MAX_EVIDENCE = 50
_MAX_AUDIT = 50
_MAX_CONFIG_ROWS = 100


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

    session_token: str
    operator_id: str
    tenant_id: str
    target: str
    csrf_token: str

    def __repr__(self) -> str:
        return (
            f"LoginResult(operator_id={self.operator_id!r}, "
            f"tenant_id={self.tenant_id!r}, target={self.target!r})"
        )


@dataclass(frozen=True)
class UIEvidence:
    """One read-only evidence link or record shown in the UI."""

    title: str
    href: str | None = None
    status: str = _UNKNOWN
    digest: str = ""


@dataclass(frozen=True)
class UIAuditEvent:
    """One read-only audit event shown in the UI."""

    seq: str = ""
    timestamp: str = ""
    actor: str = ""
    action: str = ""
    target: str = ""
    result: str = ""
    digest: str = ""


@dataclass(frozen=True)
class UISnapshot:
    """The single-tenant status snapshot rendered by the UI."""

    tenant_id: str
    repo: str
    reviewer_status: str = _UNKNOWN
    grant_status: str = _UNKNOWN
    verification_status: str = _UNKNOWN
    evidence: tuple[UIEvidence, ...] = ()
    config: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class UIView:
    """One fully sanitized view for a dashboard, config, or evidence page."""

    snapshot: UISnapshot
    config: tuple[tuple[str, str], ...]
    evidence: tuple[UIEvidence, ...]
    publication: UIPublicationView = field(default_factory=UIPublicationView)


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


def _secret_text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        try:
            return bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return ""
    return ""


def _origin_value(value: object) -> str | None:
    """Normalize an Origin/Referer value to ``scheme://host[:port]``.

    Malformed values, ``null`` origins, non-http(s) schemes, and userinfo are
    rejected.  Paths are ignored so a Referer can be compared by origin.
    """

    if not isinstance(value, str) or not value:
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    if parts.username or parts.password or parts.fragment:
        return None
    host = parts.hostname.casefold()
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if parts.scheme == "https" else 80
    if port is not None and port != default_port:
        host = f"{host}:{port}"
    return f"{parts.scheme.casefold()}://{host}"


def _normalize_origins(values: object) -> tuple[str, ...]:
    if values is None:
        return ()
    if isinstance(values, str):
        candidates: Sequence[object] = (values,)
    elif isinstance(values, Sequence):
        candidates = values
    else:
        raise WebUIConfigurationError(
            "allowed_origins must be a sequence of absolute origins"
        )
    origins: list[str] = []
    for candidate in candidates:
        origin = _origin_value(candidate)
        if origin is None:
            raise WebUIConfigurationError(
                "allowed_origins must contain absolute http(s) origins"
            )
        if origin not in origins:
            origins.append(origin)
    return tuple(origins)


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


def _raw_value(source: object, keys: tuple[str, ...]) -> object | None:
    if isinstance(source, Mapping):
        for key in keys:
            if key in source and source[key] is not None:
                return source[key]
        return None
    for key in keys:
        try:
            value = getattr(source, key)
        except AttributeError:
            continue
        if value is not None:
            return value
    return None


def _looks_like_path(value: str) -> bool:
    if value.startswith(("/", "\\")):
        return True
    if value.casefold().startswith("file:"):
        return True
    if _PATH_RE.match(value):
        return True
    return "\\" in value


def _safe_text(value: object, *, max_length: int = 200) -> str:
    """Normalize one value into bounded, path-free HTML text."""

    if value is None:
        return ""
    if isinstance(value, bool):
        text = "yes" if value else "no"
    elif isinstance(value, (int, float)):
        text = str(value)
    elif isinstance(value, str):
        text = value
    else:
        return ""
    text = "".join(
        " " if ord(character) < 32 or ord(character) == 127 else character
        for character in text
    )
    text = " ".join(text.split())
    text = _FILE_URI_RE.sub("[redacted]", text)
    text = _EMBEDDED_PATH_RE.sub("[redacted]", text)
    if len(text) > max_length:
        text = text[: max_length - 1].rstrip() + "\u2026"
    if _looks_like_path(text):
        return "[redacted]"
    return text


def _status_text(value: object) -> str:
    if isinstance(value, Mapping):
        for key in ("status", "state", "result", "value"):
            candidate = value.get(key)
            if candidate is not None:
                value = candidate
                break
        else:
            return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (str, int, float)):
        return str(value)
    return ""


def _safe_href(value: object) -> str | None:
    """Accept only http(s) links or app-local ``/ui/`` links."""

    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate or len(candidate) > 2048:
        return None
    if any(character in candidate for character in (" ", "\t", "\n", "\r", "\x00", "\\")):
        return None
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return None
    if candidate.startswith("/"):
        if not candidate.startswith("/ui/") or candidate.startswith("//"):
            return None
        if parts.scheme or parts.netloc or parts.query or parts.fragment:
            return None
        if any(segment in {".", ".."} for segment in parts.path.split("/")):
            return None
        return candidate
    if parts.scheme.casefold() not in {"http", "https"} or not parts.netloc:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return candidate


def _config_rows(
    value: object,
    text: Callable[..., str],
) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, Mapping):
        return ()
    rows: list[tuple[str, str]] = []
    for raw_key in sorted(value, key=lambda key: str(key)):
        key = _safe_text(raw_key, max_length=100)
        if not key or key == "[redacted]":
            continue
        lowered = key.casefold()
        if any(marker in lowered for marker in _SECRET_KEY_MARKERS):
            continue
        item = value[raw_key]
        if isinstance(item, Mapping) or isinstance(
            item, (list, tuple, set, frozenset)
        ):
            continue
        if isinstance(item, bool):
            rendered = "true" if item else "false"
        elif item is None:
            rendered = "none"
        elif isinstance(item, (int, float)):
            rendered = str(item)
        elif isinstance(item, str):
            rendered = text(item, max_length=500)
        else:
            continue
        rows.append((key, rendered or "none"))
        if len(rows) >= _MAX_CONFIG_ROWS:
            break
    return tuple(rows)


def _evidence_items(
    value: object,
    text: Callable[..., str],
) -> tuple[UIEvidence, ...]:
    if value is None:
        return ()
    if isinstance(value, Mapping) or isinstance(value, str):
        candidates: Sequence[object] = (value,)
    elif isinstance(value, (list, tuple)):
        candidates = value[:_MAX_EVIDENCE]
    else:
        return ()
    items: list[UIEvidence] = []
    for candidate in candidates:
        if isinstance(candidate, str):
            title = text(candidate, max_length=300)
            href = _safe_href(candidate)
            if not title and not href:
                continue
            items.append(
                UIEvidence(title=title or "Evidence", href=href)
            )
            continue
        if not isinstance(candidate, Mapping):
            continue
        title_raw = (
            candidate.get("title")
            or candidate.get("label")
            or candidate.get("name")
            or candidate.get("summary")
        )
        href_raw = (
            candidate.get("href")
            or candidate.get("url")
            or candidate.get("link")
        )
        status_raw = (
            candidate.get("status")
            or candidate.get("result")
            or candidate.get("state")
        )
        digest_raw = (
            candidate.get("digest")
            or candidate.get("sha256")
            or candidate.get("evidence_digest")
        )
        items.append(
            UIEvidence(
                title=text(title_raw, max_length=300) or "Evidence",
                href=_safe_href(href_raw),
                status=text(_status_text(status_raw), max_length=120)
                or _UNKNOWN,
                digest=text(digest_raw, max_length=200),
            )
        )
    return tuple(items)


def _audit_events(
    value: object,
    text: Callable[..., str],
) -> tuple[UIAuditEvent, ...]:
    if value is None:
        return ()
    if isinstance(value, Mapping):
        candidates: Sequence[object] = (value,)
    elif isinstance(value, (list, tuple)):
        candidates = value[:_MAX_AUDIT]
    else:
        return ()
    items: list[UIAuditEvent] = []
    for candidate in candidates:
        if not isinstance(candidate, Mapping) and not (
            hasattr(candidate, "action") or hasattr(candidate, "result")
        ):
            continue
        items.append(
            UIAuditEvent(
                seq=text(
                    _raw_value(candidate, ("seq", "sequence")),
                    max_length=32,
                ),
                timestamp=text(
                    _raw_value(
                        candidate, ("timestamp", "time", "created_at")
                    ),
                    max_length=80,
                ),
                actor=text(
                    _raw_value(
                        candidate, ("actor", "operator_id", "operator")
                    ),
                    max_length=120,
                ),
                action=text(
                    _raw_value(candidate, ("action", "event")),
                    max_length=120,
                ),
                target=text(
                    _raw_value(
                        candidate,
                        ("target", "repo", "repository", "project"),
                    ),
                    max_length=200,
                ),
                result=text(
                    _raw_value(candidate, ("result", "status", "outcome")),
                    max_length=120,
                ),
                digest=text(
                    _raw_value(candidate, ("digest", "chain_digest")),
                    max_length=200,
                ),
            )
        )
    return tuple(items)


def _combine_sources(primary: object, fallback: object) -> object:
    """Merge two provider values without letting the fallback win."""

    if isinstance(primary, Mapping):
        if isinstance(fallback, Mapping):
            merged = dict(fallback)
            merged.update(primary)
            return merged
        return primary
    return fallback if primary is None else primary


def _publication_readers(provider: object) -> dict[str, object]:
    """Resolve the read-only methods of an injected publication provider.

    A plain callable returns one combined publication view.  An object may
    provide any of ``publication``/``publication_request``,
    ``publisher``/``publisher_outcome``, or ``decisions``/
    ``recent_decisions``; every method receives the verified session.
    """

    if provider is None:
        return {}
    if callable(provider):
        return {"publication": provider}
    readers: dict[str, object] = {}
    for names, label in _PUBLICATION_METHOD_GROUPS:
        for name in names:
            method = getattr(provider, name, None)
            if callable(method):
                readers[label] = method
                break
    if not readers:
        raise WebUIConfigurationError(
            "publication_provider must be callable or provide "
            "publication(), publisher_outcome(), or decisions()"
        )
    return readers


def _build_snapshot(
    raw: object,
    binding: TenantBinding,
    text: Callable[..., str],
) -> UISnapshot:
    if isinstance(raw, UISnapshot):
        source: object = {
            "tenant_id": raw.tenant_id,
            "repo": raw.repo,
            "reviewer_status": raw.reviewer_status,
            "grant_status": raw.grant_status,
            "verification_status": raw.verification_status,
            "evidence": [
                {
                    "title": item.title,
                    "href": item.href,
                    "status": item.status,
                    "digest": item.digest,
                }
                for item in raw.evidence
            ],
            "config": dict(raw.config),
        }
    else:
        source = {} if raw is None else raw
    tenant_raw = _raw_value(source, _TENANT_KEYS)
    if tenant_raw is not None and (
        not isinstance(tenant_raw, str)
        or tenant_raw != binding.tenant_id
    ):
        raise WebUIConfigurationError(
            "UI data does not match the tenant binding"
        )
    target_raw = _raw_value(source, _TARGET_KEYS)
    if target_raw is not None and (
        not isinstance(target_raw, str) or target_raw != binding.target
    ):
        raise WebUIConfigurationError(
            "UI data does not match the tenant binding"
        )
    reviewer = (
        text(
            _status_text(_raw_value(source, _REVIEWER_KEYS)),
            max_length=120,
        )
        or _UNKNOWN
    )
    grant = (
        text(_status_text(_raw_value(source, _GRANT_KEYS)), max_length=120)
        or _UNKNOWN
    )
    verification = (
        text(
            _status_text(_raw_value(source, _VERIFICATION_KEYS)),
            max_length=120,
        )
        or _UNKNOWN
    )
    return UISnapshot(
        tenant_id=text(binding.tenant_id, max_length=120),
        repo=text(binding.target, max_length=200),
        reviewer_status=reviewer,
        grant_status=grant,
        verification_status=verification,
        evidence=_evidence_items(
            _raw_value(source, _EVIDENCE_KEYS), text
        ),
        config=_config_rows(_raw_value(source, _CONFIG_KEYS), text),
    )


class RemoteUI:
    """Single-tenant Remote UI pages plus their pure auth/tenant helpers."""

    def __init__(
        self,
        oauth: GitHubOAuth | GitHubOAuthAdapter,
        tenant: TenantBinding,
        *,
        audit: Any = None,
        exchange_code: Callable[[str], object] | None = None,
        data_provider: object = None,
        config_reader: Callable[[Session], object] | None = None,
        evidence_reader: Callable[[Session], object] | None = None,
        audit_reader: Callable[[Session], object] | None = None,
        publication_reader: Callable[[Session], object] | None = None,
        publisher_reader: Callable[[Session], object] | None = None,
        decision_reader: Callable[[Session], object] | None = None,
        publication_provider: object = None,
        store: Any = None,
        store_provider: Any = None,
        post_login_path: str = POST_LOGIN_PATH,
        allowed_origins: Sequence[str] | None = None,
    ) -> None:
        if not isinstance(oauth, (GitHubOAuth, GitHubOAuthAdapter)):
            raise WebUIConfigurationError(
                "oauth must be a GitHubOAuth or GitHubOAuthAdapter instance"
            )
        if not isinstance(tenant, TenantBinding):
            raise WebUIConfigurationError(
                "tenant must be a TenantBinding instance"
            )
        if store is not None and store_provider is not None:
            raise WebUIConfigurationError(
                "store and store_provider are mutually exclusive"
            )
        if store_provider is None and store is not None:
            try:
                store_provider = StoreViewProvider(
                    store, tenant.tenant_id, tenant.target
                )
            except StoreError:
                raise WebUIConfigurationError("store is invalid") from None
        if store_provider is not None:
            for name in ("snapshot", "config", "evidence", "audit"):
                if not callable(getattr(store_provider, name, None)):
                    raise WebUIConfigurationError(
                        "store_provider must provide snapshot(), config(), "
                        "evidence(), and audit()"
                    )
            data_provider = store_provider.snapshot
            config_reader = store_provider.config
            evidence_reader = store_provider.evidence
            audit_reader = store_provider.audit
        if store is not None:
            attach_oauth_store = getattr(oauth, "attach_store", None)
            if not callable(attach_oauth_store):
                raise WebUIConfigurationError(
                    "oauth does not support durable state"
                )
            try:
                attach_oauth_store(
                    store,
                    tenant_id=tenant.tenant_id,
                    repository=tenant.target,
                )
            except Exception:
                raise WebUIConfigurationError("store is invalid") from None
        if audit is not None and not callable(getattr(audit, "append", None)):
            raise WebUIConfigurationError("audit must provide append()")
        if data_provider is not None and not callable(data_provider):
            if not callable(getattr(data_provider, "snapshot", None)) and not (
                callable(getattr(data_provider, "view", None))
            ):
                raise WebUIConfigurationError(
                    "data_provider must be callable or provide snapshot()"
                )
        provider_readers = _publication_readers(publication_provider)
        if publication_reader is None:
            publication_reader = provider_readers.get("publication")  # type: ignore[assignment]
        if publisher_reader is None:
            publisher_reader = provider_readers.get("publisher")  # type: ignore[assignment]
        if decision_reader is None:
            decision_reader = provider_readers.get("decisions")  # type: ignore[assignment]
        for label, value in (
            ("exchange_code", exchange_code),
            ("config_reader", config_reader),
            ("evidence_reader", evidence_reader),
            ("audit_reader", audit_reader),
            ("publication_reader", publication_reader),
            ("publisher_reader", publisher_reader),
            ("decision_reader", decision_reader),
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
        config = oauth.config
        secret = (
            config.session_secret
            if config.session_secret is not None
            else config.state_secret
        )
        self.oauth = oauth
        self.tenant = tenant
        self.audit = audit
        self.exchange_code = exchange_code
        self.data_provider = data_provider
        self.config_reader = config_reader
        self.evidence_reader = evidence_reader
        self.audit_reader = audit_reader
        self.publication_reader = publication_reader
        self.publisher_reader = publisher_reader
        self.decision_reader = decision_reader
        self.store = store
        self.store_provider = store_provider
        self.post_login_path = post_login_path
        self.allowed_origins = _normalize_origins(allowed_origins)
        self._configured_origin = _origin_value(config.redirect_uri)
        self._csrf_key = hmac.new(
            _secret_bytes(secret, "session secret"),
            CSRF_PURPOSE,
            hashlib.sha256,
        ).digest()
        self._redactions = tuple(
            candidate
            for candidate in (
                _secret_text(config.client_secret),
                _secret_text(config.state_secret),
                _secret_text(config.session_secret),
            )
            if candidate
        )

    def begin_login(self, *, now: object | None = None) -> LoginStart:
        """Issue a single-use OAuth state and build the authorize URL."""

        return self.oauth.begin_login(
            now=now,
            tenant_id=self.tenant.tenant_id,
            repository=self.tenant.target,
        )

    def _origin_allowed(self, origin: str, request: Any) -> bool:
        if origin in self.allowed_origins:
            return True
        if self._configured_origin is not None and origin == self._configured_origin:
            return True
        for candidate in (
            getattr(request, "base_url", None),
            getattr(request, "url", None),
        ):
            if candidate is not None and _origin_value(str(candidate)) == origin:
                return True
        return False

    def check_origin(
        self, request: Any, *, required: bool | None = None
    ) -> bool:
        """Validate Origin/Referer for a state-changing UI request.

        ``Origin`` wins when present, otherwise ``Referer`` is used.  Unsafe
        HTTP methods require one of them; a missing value fails closed.  Safe
        methods accept a request with neither unless ``Sec-Fetch-Site``
        explicitly says ``cross-site`` (browser-enforced login CSRF hint).
        """

        method = str(getattr(request, "method", "GET")).upper()
        must_match = method in _UNSAFE_METHODS if required is None else required
        headers = request.headers
        origin_header = headers.get("origin")
        if origin_header is None:
            referer = headers.get("referer")
            if referer is None:
                if must_match:
                    return False
                return headers.get("sec-fetch-site") != "cross-site"
            origin = _origin_value(referer)
        else:
            origin = _origin_value(origin_header)
        if origin is None:
            return False
        return self._origin_allowed(origin, request)

    origin_allowed = check_origin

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
        return self.oauth.verify_callback(
            code,
            state,
            now=now,
            required_tenant=self.tenant.tenant_id,
        )

    async def exchange(self, callback: Callback) -> object:
        """Run the injected or live-adapter code exchange.

        An injected ``exchange_code`` keeps the historical network-free test
        hook.  With a live :class:`GitHubOAuthAdapter` and no injected
        exchange, the adapter performs the token/user/org/repo exchange
        through its configured transport.  Every failure becomes a fixed UI
        error and never includes a token, code, state, or path.
        """

        if self.exchange_code is not None:
            try:
                value = self.exchange_code(callback.code)
                return await _resolve(value)
            except WebUIError:
                raise
            except Exception:
                raise UIExchangeError("OAuth code exchange failed") from None
        exchange_identity = getattr(self.oauth, "exchange_identity", None)
        if not callable(exchange_identity):
            raise UIExchangeError("OAuth code exchange is not configured")
        configured_repo = getattr(self.oauth.config, "expected_repo", None)
        if (
            isinstance(configured_repo, str)
            and configured_repo
            and configured_repo.casefold() != self.tenant.target.casefold()
        ):
            raise TenantAuthorizationError(
                "OAuth identity does not match the single-tenant binding"
            )
        try:
            value = exchange_identity(
                callback.code,
                getattr(callback, "code_verifier", None) or None,
                repository=self.tenant.target,
            )
            return await _resolve(value)
        except TenantAuthorizationError:
            raise
        except OAuthBindingError:
            raise TenantAuthorizationError(
                "OAuth identity does not match the single-tenant binding"
            ) from None
        except OAuthIdentityError:
            raise UIIdentityError("OAuth identity is invalid") from None
        except (OAuthExchangeError, OAuthTransportError):
            raise UIExchangeError("OAuth code exchange failed") from None
        except OAuthAdapterError:
            raise UIExchangeError("OAuth code exchange failed") from None
        except Exception:
            raise UIExchangeError("OAuth code exchange failed") from None

    def complete_login(
        self,
        callback: Callback,
        identity: object,
        *,
        previous_session_token: object = None,
        previous_session: object = None,
    ) -> LoginResult:
        """Bind the exchanged identity to the tenant, issue a session, audit.

        ``callback`` has already passed state validation; ``identity`` must
        carry an operator id and, when it carries tenant/provider/repository
        claims, they must equal the configured single-tenant binding.  A
        pre-existing browser session is revoked after the replacement is
        issued, so a stolen pre-login cookie cannot be replayed.
        """

        operator = _identity_text(identity, _OPERATOR_KEYS, "operator id")
        if operator is None:
            raise UIIdentityError("OAuth identity has no operator id")
        self._authorize_identity(identity, operator)
        session_token = self.oauth.issue_session(
            operator,
            self.tenant.tenant_id,
            repo_id=self.tenant.target,
        )
        self._audit_login(operator)
        if previous_session_token is None:
            previous_session_token = previous_session
        if previous_session_token is not None:
            self._revoke_previous_session(previous_session_token)
        return LoginResult(
            session_token=session_token,
            operator_id=operator,
            tenant_id=self.tenant.tenant_id,
            target=self.tenant.target,
            csrf_token=self.csrf_token(session_token),
        )

    def _revoke_previous_session(self, session_token: object) -> None:
        if not isinstance(session_token, str) or not session_token:
            return
        try:
            self.authenticate(session_token)
        except SessionMismatchError:
            return
        except SessionError:
            return
        except StoreError:
            raise SessionStoreError("session store is unavailable") from None
        try:
            self.oauth.revoke_session(
                session_token, tenant_id=self.tenant.tenant_id
            )
        except SessionError:
            raise
        except Exception:
            raise SessionStoreError("session store is unavailable") from None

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
        try:
            return self.oauth.verify_session(
                session_token,
                required_tenant=self.tenant.tenant_id,
                required_operator=self.tenant.operator_id,
            )
        except SessionStoreError:
            raise StoreError("session store is unavailable") from None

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
        """Verify CSRF, revoke the session durably, and return the session."""

        session = self.authenticate(session_token)
        self.authorize_session(session)
        if not self.verify_csrf(session_token, csrf_token):
            raise UICSRFError("CSRF token is invalid")
        self.oauth.revoke_session(
            session_token,
            tenant_id=self.tenant.tenant_id,
        )
        self._audit_logout(session)
        return session

    def logout_all(
        self,
        session_token: object,
        csrf_token: object,
        *,
        tenant_wide: bool = False,
    ) -> int:
        """Verify CSRF and revoke all sessions for the operator or tenant.

        ``tenant_wide`` also revokes sessions of other operators in the bound
        tenant.  The returned count is the number of newly revoked durable
        records; an in-memory store reports one generation invalidation.
        """

        session = self.authenticate(session_token)
        self.authorize_session(session)
        if not self.verify_csrf(session_token, csrf_token):
            raise UICSRFError("CSRF token is invalid")
        try:
            count = self.oauth.revoke_all_sessions(
                tenant_id=self.tenant.tenant_id,
                operator_id=None if tenant_wide else session.operator_id,
            )
        except SessionError:
            raise
        except Exception:
            raise SessionStoreError("session store is unavailable") from None
        self._audit_logout(session)
        return int(count)

    revoke_all_sessions = logout_all

    def rotate_session(
        self,
        session_token: object,
        *,
        required_tenant: str | None = None,
        required_repo: str | None = None,
    ) -> tuple[Session, str]:
        """Rotate a live session and return its verified replacement."""

        replacement = self.oauth.rotate_session(
            session_token,
            required_tenant=(
                self.tenant.tenant_id
                if required_tenant is None
                else required_tenant
            ),
            required_repo=required_repo,
        )
        return self.authenticate(replacement), replacement

    rotate = rotate_session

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

    def _text(self, value: object, *, max_length: int = 200) -> str:
        text = _safe_text(value, max_length=max_length)
        for secret in self._redactions:
            if secret in text:
                text = text.replace(secret, "[redacted]")
        if _PRIVATE_KEY_RE.search(text) or _TOKEN_VALUE_RE.search(text):
            return "[redacted]"
        return text

    async def _provider_value(self, session: Session) -> object:
        provider = self.data_provider
        if provider is None:
            return {}
        if callable(provider):
            value = provider(session)
        else:
            method = getattr(provider, "snapshot", None)
            if not callable(method):
                method = getattr(provider, "view", None)
            if not callable(method):
                raise WebUIConfigurationError(
                    "data_provider must provide snapshot()"
                )
            value = method(session)
        return await _resolve(value)

    async def snapshot(self, session: Session) -> UISnapshot:
        """Return the sanitized single-tenant status snapshot."""

        self.authorize_session(session)
        raw = await self._provider_value(session)
        return _build_snapshot(raw, self.tenant, self._text)

    async def _publication_view(
        self, session: Session, raw: object = None
    ) -> UIPublicationView:
        if raw is None:
            raw = await self._provider_value(session)
        publication_source = raw
        if self.publication_reader is not None:
            publication_source = await _resolve(
                self.publication_reader(session)
            )
        if self.publisher_reader is not None:
            publisher_source = await _resolve(
                self.publisher_reader(session)
            )
        else:
            publisher_source = _combine_sources(publication_source, raw)
        if self.decision_reader is not None:
            decision_source = await _resolve(self.decision_reader(session))
        else:
            decision_source = _combine_sources(publication_source, raw)
        return build_publication_view(
            publication_source,
            publisher_source,
            decision_source,
            tenant_id=self.tenant.tenant_id,
            repo=self.tenant.target,
            text=self._text,
        )

    async def publication_view(self, session: Session) -> UIPublicationView:
        """Return sanitized publication, publisher, and decision data."""

        self.authorize_session(session)
        return await self._publication_view(session)

    async def page_view(self, session: Session) -> UIView:
        """Return sanitized dashboard/config/evidence data in one pass."""

        self.authorize_session(session)
        raw = await self._provider_value(session)
        snapshot = _build_snapshot(raw, self.tenant, self._text)
        if self.config_reader is not None:
            config = _config_rows(
                await _resolve(self.config_reader(session)), self._text
            )
        elif snapshot.config:
            config = snapshot.config
        else:
            config = _config_rows(self.default_config(), self._text)
        if self.evidence_reader is not None:
            evidence = _evidence_items(
                await _resolve(self.evidence_reader(session)), self._text
            )
        elif snapshot.evidence:
            evidence = snapshot.evidence
        else:
            evidence = ()
        publication = await self._publication_view(session, raw)
        return UIView(
            snapshot=snapshot,
            config=config,
            evidence=evidence,
            publication=publication,
        )

    async def read_config(self, session: Session) -> object:
        self.authorize_session(session)
        if self.config_reader is not None:
            return await _resolve(self.config_reader(session))
        snapshot = await self.snapshot(session)
        if snapshot.config:
            return dict(snapshot.config)
        return self.default_config()

    async def read_evidence(self, session: Session) -> object:
        self.authorize_session(session)
        if self.evidence_reader is not None:
            return await _resolve(self.evidence_reader(session))
        snapshot = await self.snapshot(session)
        return [
            {
                "title": item.title,
                "href": item.href,
                "status": item.status,
                "digest": item.digest,
            }
            for item in snapshot.evidence
        ]

    async def read_publication(self, session: Session) -> dict[str, object]:
        """Return the sanitized publication view as JSON-ready data."""

        return (await self.publication_view(session)).to_dict()

    async def audit_view(self, session: Session) -> tuple[UIAuditEvent, ...]:
        """Return sanitized tenant-scoped audit events."""

        self.authorize_session(session)
        if self.audit_reader is None:
            return ()
        return _audit_events(
            await _resolve(self.audit_reader(session)), self._text
        )

    async def read_audit(self, session: Session) -> object:
        self.authorize_session(session)
        if self.audit_reader is None:
            return []
        return await _resolve(self.audit_reader(session))

    def attach_publication_provider(self, provider: object) -> None:
        """Bind an injected read-only publication/publisher provider."""

        readers = _publication_readers(provider)
        if "publication" in readers:
            self.publication_reader = readers["publication"]  # type: ignore[assignment]
        if "publisher" in readers:
            self.publisher_reader = readers["publisher"]  # type: ignore[assignment]
        if "decisions" in readers:
            self.decision_reader = readers["decisions"]  # type: ignore[assignment]

    def attach_publication_readers(
        self,
        *,
        publication_reader: Callable[[Session], object] | None = None,
        publisher_reader: Callable[[Session], object] | None = None,
        decision_reader: Callable[[Session], object] | None = None,
    ) -> None:
        """Bind individual read-only publication readers."""

        for label, value in (
            ("publication_reader", publication_reader),
            ("publisher_reader", publisher_reader),
            ("decision_reader", decision_reader),
        ):
            if value is not None and not callable(value):
                raise WebUIConfigurationError(f"{label} must be callable")
        if publication_reader is not None:
            self.publication_reader = publication_reader
        if publisher_reader is not None:
            self.publisher_reader = publisher_reader
        if decision_reader is not None:
            self.decision_reader = decision_reader

    def attach_store(self, store: Any) -> None:
        """Bind a store for page reads, OAuth state, and session revocation."""

        try:
            provider = StoreViewProvider(
                store, self.tenant.tenant_id, self.tenant.target
            )
        except StoreError:
            raise WebUIConfigurationError("store is invalid") from None
        attach_oauth_store = getattr(self.oauth, "attach_store", None)
        if not callable(attach_oauth_store):
            raise WebUIConfigurationError(
                "oauth does not support durable state"
            )
        try:
            attach_oauth_store(
                store,
                tenant_id=self.tenant.tenant_id,
                repository=self.tenant.target,
            )
        except Exception:
            raise WebUIConfigurationError("store is invalid") from None
        self.store = store
        self.store_provider = provider
        self.data_provider = provider.snapshot
        self.config_reader = provider.config
        self.evidence_reader = provider.evidence
        self.audit_reader = provider.audit

    def router(self) -> Any:
        """Build the optional FastAPI router with ``/ui`` routes."""

        if not FASTAPI_AVAILABLE:
            raise WebUIUnavailableError(
                "FastAPI is not installed; install "
                "change-harness-control-plane[server]"
            )
        ui = self
        router = APIRouter()

        @router.get("/ui/assets/app.css", include_in_schema=False)
        async def ui_stylesheet() -> Any:
            response = Response(web_assets.STYLESHEET, media_type="text/css")
            _security_headers(response)
            response.headers["Cache-Control"] = "public, max-age=300"
            return response

        @router.get("/ui/login")
        async def ui_login(request: Request) -> Any:
            token = request.cookies.get(SESSION_COOKIE_NAME)
            if token:
                try:
                    session = ui.authenticate(token)
                    ui.authorize_session(
                        session, request.query_params.get("tenant")
                    )
                except (SessionError, StoreError):
                    pass
                else:
                    return _redirect(ui.post_login_path)
            return _html_page(
                title="Sign in",
                subtitle="Single-tenant control plane",
                body=web_assets.login_body(),
            )

        @router.get("/ui/login/start")
        async def ui_login_start(request: Request) -> Any:
            if not ui.check_origin(request, required=False):
                return _html_error(
                    403,
                    "Request rejected",
                    "The request origin is not allowed.",
                    code="origin_rejected",
                )
            try:
                start = ui.begin_login()
                _validate_authorize_url(start.authorize_url)
            except Exception:
                return _html_error(
                    500,
                    "Sign-in unavailable",
                    "Sign-in could not be started.",
                    code="login_unavailable",
                )
            response = _redirect(start.authorize_url)
            _set_state_cookie(
                response,
                start.state,
                ui.oauth.config.state_ttl_seconds,
            )
            return response

        @router.get("/ui/callback")
        async def ui_callback(request: Request) -> Any:
            if request.headers.get("origin") is not None and not ui.check_origin(
                request
            ):
                return _html_error(
                    403,
                    "Request rejected",
                    "The request origin is not allowed.",
                    code="origin_rejected",
                    clear_state=True,
                )
            try:
                if request.query_params.get("error") is not None:
                    return _html_error(
                        400,
                        "Sign-in not completed",
                        "OAuth login was not completed.",
                        code="oauth_denied",
                        clear_state=True,
                    )
                code = request.query_params.get("code")
                state = request.query_params.get("state")
                state_cookie = request.cookies.get(STATE_COOKIE_NAME)
                previous_session = request.cookies.get(SESSION_COOKIE_NAME)
                callback = ui.verify_callback(
                    code, state, state_cookie=state_cookie
                )
                identity = await ui.exchange(callback)
                result = ui.complete_login(
                    callback,
                    identity,
                    previous_session_token=previous_session,
                )
            except StateExpiredError:
                return _html_error(
                    400,
                    "Sign-in expired",
                    "OAuth state expired. Start sign-in again.",
                    code="state_expired",
                    clear_state=True,
                )
            except StateReplayError:
                return _html_error(
                    400,
                    "Sign-in already used",
                    "OAuth state was already used. Start sign-in again.",
                    code="state_replayed",
                    clear_state=True,
                )
            except StateError:
                return _html_error(
                    400,
                    "Sign-in rejected",
                    "OAuth state was rejected. Start sign-in again.",
                    code="state_mismatch",
                    clear_state=True,
                )
            except CallbackError:
                return _html_error(
                    400,
                    "Sign-in rejected",
                    "OAuth callback is invalid.",
                    code="callback_invalid",
                    clear_state=True,
                )
            except SessionError:
                return _html_error(
                    500,
                    "Sign-in failed",
                    "A session could not be issued.",
                    code="session_unavailable",
                    clear_state=True,
                )
            except OAuthError:
                return _html_error(
                    400,
                    "Sign-in rejected",
                    "OAuth callback is invalid.",
                    code="callback_invalid",
                    clear_state=True,
                )
            except UIExchangeError:
                return _html_error(
                    502,
                    "Sign-in failed",
                    "OAuth code exchange failed.",
                    code="exchange_failed",
                    clear_state=True,
                )
            except UIIdentityError:
                return _html_error(
                    502,
                    "Sign-in failed",
                    "OAuth identity is invalid.",
                    code="identity_invalid",
                    clear_state=True,
                )
            except TenantAuthorizationError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This identity is not authorized for the deployment.",
                    code="tenant_denied",
                    clear_state=True,
                )
            except TenantError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This identity is not authorized for the deployment.",
                    code="tenant_denied",
                    clear_state=True,
                )
            except UIAuditError:
                return _html_error(
                    500,
                    "Sign-in failed",
                    "The login could not be recorded.",
                    code="audit_unavailable",
                    clear_state=True,
                )
            except Exception:
                return _html_error(
                    500,
                    "Sign-in failed",
                    "The request could not be completed.",
                    code="internal_error",
                    clear_state=True,
                )
            response = _redirect(ui.post_login_path)
            _set_session_cookie(
                response,
                result.session_token,
                ui.oauth.config.session_ttl_seconds,
            )
            _clear_state_cookie(response)
            return response

        @router.get("/ui/")
        async def ui_dashboard(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                view = await ui.page_view(session)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "Sign in required",
                    "A valid session is required to view this page.",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "Unavailable",
                    "The control-plane store is unavailable.",
                    code="store_unavailable",
                )
            except Exception:
                return _html_error(
                    500,
                    "Unavailable",
                    "The request could not be completed.",
                    code="internal_error",
                )
            snapshot = view.snapshot
            body = (
                web_assets.facts(
                    (
                        ("Tenant", snapshot.tenant_id),
                        ("Repository", snapshot.repo),
                        ("Operator", session.operator_id),
                    )
                )
                + _audit_link()
                + "<h2>Status</h2>"
                + web_assets.badges(
                    (
                        ("Reviewer", snapshot.reviewer_status),
                        ("Grant", snapshot.grant_status),
                        ("Verification", snapshot.verification_status),
                    )
                )
                + "<h2>Publication</h2>"
                + _publication_summary_html(view.publication)
                + '<p><a href="/ui/publication">View publication details</a></p>'
                + "<h2>Evidence</h2>"
                + _evidence_html(
                    view.evidence,
                    empty_text="No evidence is recorded yet.",
                )
            )
            return _html_page(
                title="Dashboard",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="dashboard",
            )

        @router.get("/ui/config")
        async def ui_config(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                view = await ui.page_view(session)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "Sign in required",
                    "A valid session is required to view this page.",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "Unavailable",
                    "The control-plane store is unavailable.",
                    code="store_unavailable",
                )
            except Exception:
                return _html_error(
                    500,
                    "Unavailable",
                    "The request could not be completed.",
                    code="internal_error",
                )
            snapshot = view.snapshot
            body = (
                web_assets.facts(
                    (
                        ("Tenant", snapshot.tenant_id),
                        ("Repository", snapshot.repo),
                        ("Operator", session.operator_id),
                    )
                )
                + _audit_link()
                + web_assets.readonly_note()
                + "<h2>Configuration</h2>"
                + web_assets.config_table(view.config)
            )
            return _html_page(
                title="Configuration",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="config",
            )

        @router.get("/ui/evidence")
        async def ui_evidence(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                view = await ui.page_view(session)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "Sign in required",
                    "A valid session is required to view this page.",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "Unavailable",
                    "The control-plane store is unavailable.",
                    code="store_unavailable",
                )
            except Exception:
                return _html_error(
                    500,
                    "Unavailable",
                    "The request could not be completed.",
                    code="internal_error",
                )
            snapshot = view.snapshot
            body = (
                web_assets.facts(
                    (
                        ("Tenant", snapshot.tenant_id),
                        ("Repository", snapshot.repo),
                        ("Operator", session.operator_id),
                    )
                )
                + _audit_link()
                + "<h2>Verification</h2>"
                + web_assets.badges(
                    (
                        ("Reviewer", snapshot.reviewer_status),
                        ("Grant", snapshot.grant_status),
                        ("Verification", snapshot.verification_status),
                    )
                )
                + "<h2>Publication</h2>"
                + _publication_summary_html(view.publication)
                + _digest_html(view.publication)
                + '<p><a href="/ui/publication">View publication details</a></p>'
                + "<h2>Evidence</h2>"
                + _evidence_html(
                    view.evidence,
                    empty_text="No evidence is recorded yet.",
                )
            )
            return _html_page(
                title="Evidence",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="evidence",
            )

        @router.get("/ui/audit")
        async def ui_audit(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                events = await ui.audit_view(session)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "Sign in required",
                    "A valid session is required to view this page.",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "Unavailable",
                    "The control-plane store is unavailable.",
                    code="store_unavailable",
                )
            except Exception:
                return _html_error(
                    500,
                    "Unavailable",
                    "The request could not be completed.",
                    code="internal_error",
                )
            body = (
                web_assets.facts(
                    (
                        ("Tenant", ui.tenant.tenant_id),
                        ("Repository", ui.tenant.target),
                        ("Operator", session.operator_id),
                    )
                )
                + "<h2>Audit events</h2>"
                + _audit_html(events)
            )
            return _html_page(
                title="Audit",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="audit",
            )

        @router.get("/ui/publication")
        async def ui_publication(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                view = await ui.page_view(session)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "Sign in required",
                    "A valid session is required to view this page.",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "Unavailable",
                    "The control-plane store is unavailable.",
                    code="store_unavailable",
                )
            except Exception:
                return _html_error(
                    500,
                    "Unavailable",
                    "The request could not be completed.",
                    code="internal_error",
                )
            snapshot = view.snapshot
            publication = view.publication
            body = (
                web_assets.facts(
                    (
                        ("Tenant", snapshot.tenant_id),
                        ("Repository", snapshot.repo),
                        ("Operator", session.operator_id),
                    )
                )
                + web_assets.publication_note()
                + "<h2>Publication requests</h2>"
                + _publication_requests_html(publication.requests)
                + "<h2>Publisher outcome</h2>"
                + _publisher_outcome_html(publication.outcome)
                + "<h2>Evidence and permit</h2>"
                + _digest_html(publication)
                + "<h2>Recent decisions</h2>"
                + _decisions_html(publication.decisions)
                + _audit_link()
            )
            return _html_page(
                title="Publication",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="publication",
            )

        async def _publication_api(request: Request) -> Any:
            try:
                session, _ = _session_for(ui, request)
                view = await ui.page_view(session)
                audit = await ui.audit_view(session)
            except (SessionMismatchError, StoreMismatchError):
                return _json_error(403, "tenant_denied")
            except SessionError:
                return _json_error(401, "unauthenticated")
            except StoreError:
                return _json_error(503, "store_unavailable")
            except Exception:
                return _json_error(500, "internal_error")
            return _json_response(
                _publication_payload(view.publication, audit, ui.tenant)
            )

        @router.get("/ui/api/publication")
        @router.get("/ui/api/publications", include_in_schema=False)
        async def ui_api_publication(request: Request) -> Any:
            return await _publication_api(request)

        @router.post("/ui/logout")
        async def ui_logout(request: Request) -> Any:
            rejected = _origin_rejection(ui, request)
            if rejected is not None:
                return rejected
            token = request.cookies.get(SESSION_COOKIE_NAME)
            csrf = await _csrf_from_request(request)
            try:
                ui.logout(token, csrf)
            except UICSRFError:
                return _html_error(
                    403,
                    "Sign-out rejected",
                    "The CSRF token is invalid.",
                    code="csrf_invalid",
                )
            except SessionMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "Sign in required",
                    "A valid session is required to sign out.",
                    code="unauthenticated",
                )
            except StoreError:
                return _html_error(
                    503,
                    "Unavailable",
                    "The control-plane store is unavailable.",
                    code="store_unavailable",
                )
            except Exception:
                return _html_error(
                    500,
                    "Unavailable",
                    "The request could not be completed.",
                    code="internal_error",
                )
            return _logout_response()

        @router.post("/ui/logout/all")
        async def ui_logout_all(request: Request) -> Any:
            rejected = _origin_rejection(ui, request)
            if rejected is not None:
                return rejected
            token = request.cookies.get(SESSION_COOKIE_NAME)
            csrf = await _csrf_from_request(request)
            try:
                ui.logout_all(token, csrf)
            except UICSRFError:
                return _html_error(
                    403,
                    "Sign-out rejected",
                    "The CSRF token is invalid.",
                    code="csrf_invalid",
                )
            except SessionMismatchError:
                return _html_error(
                    403,
                    "Not authorized",
                    "This session is not authorized for the deployment.",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "Sign in required",
                    "A valid session is required to sign out.",
                    code="unauthenticated",
                )
            except StoreError:
                return _html_error(
                    503,
                    "Unavailable",
                    "The control-plane store is unavailable.",
                    code="store_unavailable",
                )
            except Exception:
                return _html_error(
                    500,
                    "Unavailable",
                    "The request could not be completed.",
                    code="internal_error",
                )
            return _logout_response()

        return router


ControlPlaneUI = RemoteUI
UI = RemoteUI


def build_router(ui: RemoteUI) -> Any:
    """Build the UI router from a :class:`RemoteUI` instance."""

    if not isinstance(ui, RemoteUI):
        raise WebUIConfigurationError("ui must be a RemoteUI instance")
    return ui.router()


create_ui_router = build_router


def _origin_rejection(ui: RemoteUI, request: Request) -> Any | None:
    if ui.check_origin(request):
        return None
    return _html_error(
        403,
        "Request rejected",
        "The request origin is not allowed.",
        code="origin_rejected",
    )


def _logout_response() -> Any:
    response = _redirect(LOGIN_PATH)
    _clear_session_cookie(response)
    _clear_state_cookie(response)
    response.headers["Clear-Site-Data"] = _CLEAR_SITE_DATA
    return response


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
            body = await request.body()
            if len(body) > 16384:
                return None
            form = parse_qs(
                body.decode("utf-8"),
                keep_blank_values=True,
                strict_parsing=False,
            )
        except (UnicodeDecodeError, ValueError):
            return None
        values = form.get("csrf_token")
        return values[0] if values else None
    return None


def _session_for(ui: RemoteUI, request: Request) -> tuple[Session, str]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    session = ui.authenticate(token)
    ui.authorize_session(session, request.query_params.get("tenant"))
    requested_repo = None
    for name in ("repo", "repository", "project", "target"):
        value = request.query_params.get(name)
        if value:
            requested_repo = value
            break
    if requested_repo is not None and requested_repo != ui.tenant.target:
        raise SessionMismatchError(
            "session token is not valid for the requested repository"
        )
    if not isinstance(token, str) or not token:
        raise SessionInvalidError("session cookie is missing")
    return session, token


def _evidence_html(
    evidence: Sequence[UIEvidence],
    *,
    empty_text: str,
) -> str:
    return web_assets.evidence_list(
        [
            (item.title, item.href, item.status, item.digest)
            for item in evidence
        ],
        empty_text=empty_text,
    )


def _publication_requests_html(
    requests: Sequence[UIPublicationRequest],
) -> str:
    if not requests:
        return '<p class="empty">No publication requests are recorded yet.</p>'
    blocks: list[str] = []
    for item in requests:
        rows = [
            (label, value)
            for label, value in (
                ("Delivery", item.delivery_id),
                ("Provider", item.provider),
                ("Repository", item.repo),
                ("Change", item.change_id),
                ("Base SHA", item.base_sha),
                ("Head SHA", item.head_sha),
                ("Tree SHA", item.tree_sha),
                ("Policy digest", item.policy_digest),
                ("Evidence digest", item.evidence_digest),
                ("Permit digest", item.permit_digest),
                ("Recorded", item.created_at),
            )
            if value
        ]
        blocks.append(
            '<div class="panel">'
            + web_assets.badges((("State", item.state),))
            + web_assets.config_table(rows)
            + "</div>"
        )
    return "".join(blocks)


def _publisher_outcome_html(outcome: UIPublisherOutcome | None) -> str:
    if outcome is None:
        return '<p class="empty">No publisher outcome is recorded yet.</p>'
    rows = [
        (label, value)
        for label, value in (
            ("Check", outcome.check_name),
            ("Evidence digest", outcome.evidence_digest),
            ("Permit digest", outcome.permit_digest),
        )
        if value
    ]
    return (
        '<div class="panel">'
        + web_assets.badges(
            (
                ("Published", "yes" if outcome.published else "no"),
                ("Status", outcome.status),
            )
        )
        + web_assets.config_table(rows)
        + "<h3>Reasons</h3>"
        + web_assets.reasons_list(
            outcome.reasons,
            empty_text="No publisher reasons are recorded.",
        )
        + "</div>"
    )


def _digest_html(view: UIPublicationView) -> str:
    rows = [
        (label, value)
        for label, value in (
            ("Evidence digest", view.evidence_digest),
            ("Permit digest", view.permit_digest),
        )
        if value
    ]
    if not rows:
        return '<p class="empty">No evidence or permit digest is recorded yet.</p>'
    return web_assets.config_table(rows)


def _decisions_html(decisions: Sequence[UIDecision]) -> str:
    if not decisions:
        return '<p class="empty">No recent decisions are recorded yet.</p>'
    blocks: list[str] = []
    for item in decisions:
        rows = [
            (label, value)
            for label, value in (
                ("Sequence", item.seq),
                ("Time", item.timestamp),
                ("Actor", item.actor),
                ("Action", item.action),
                ("Risk", item.risk),
                ("Check", item.check_name),
                ("Target", item.target),
                ("Evidence digest", item.evidence_digest),
                ("Permit digest", item.permit_digest),
            )
            if value
        ]
        content = web_assets.badges((("Verdict", item.verdict or _UNKNOWN),))
        if rows:
            content += web_assets.config_table(rows)
        if item.reasons:
            content += "<h3>Reasons</h3>" + web_assets.reasons_list(
                item.reasons
            )
        blocks.append(f'<div class="panel">{content}</div>')
    return "".join(blocks)


def _publication_summary_html(view: UIPublicationView) -> str:
    latest = view.latest
    outcome = view.outcome
    return web_assets.badges(
        (
            (
                "Publication",
                latest.state if latest is not None else _UNKNOWN,
            ),
            (
                "Publisher",
                outcome.status if outcome is not None else _UNKNOWN,
            ),
        )
    )


def _publication_payload(
    view: UIPublicationView,
    audit: Sequence[UIAuditEvent],
    binding: TenantBinding,
) -> dict[str, object]:
    return {
        "tenant_id": binding.tenant_id,
        "repository": binding.target,
        "read_only": True,
        "authorizes_merge": False,
        "merge": "not_performed",
        **view.to_dict(),
        "audit": [
            {
                "seq": event.seq,
                "timestamp": event.timestamp,
                "actor": event.actor,
                "action": event.action,
                "target": event.target,
                "result": event.result,
                "digest": event.digest,
            }
            for event in audit
        ],
    }


def _json_response(payload: object, status_code: int = 200) -> Any:
    response = Response(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ),
        status_code=status_code,
        media_type="application/json",
    )
    _security_headers(response)
    return response


def _json_error(status_code: int, code: str) -> Any:
    return _json_response(
        {"ok": False, "read_only": True, "error": {"code": code}},
        status_code=status_code,
    )


def _audit_html(events: Sequence[UIAuditEvent]) -> str:
    blocks: list[str] = []
    for event in events:
        rows = [
            (label, value)
            for label, value in (
                ("Sequence", event.seq),
                ("Time", event.timestamp),
                ("Actor", event.actor),
                ("Action", event.action),
                ("Target", event.target),
                ("Result", event.result),
                ("Digest", event.digest),
            )
            if value
        ]
        if rows:
            blocks.append(
                '<div class="panel">'
                + web_assets.config_table(rows)
                + "</div>"
            )
    if not blocks:
        return '<p class="empty">No audit events are recorded yet.</p>'
    return "".join(blocks)


def _audit_link() -> str:
    return '<p><a href="/ui/audit">View audit log</a></p>'


def _security_headers(response: Any) -> None:
    response.headers.setdefault("Cache-Control", _NO_STORE)
    response.headers.setdefault("Pragma", "no-cache")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-XSS-Protection", "0")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Content-Security-Policy", _CSP)
    response.headers.setdefault(
        "Strict-Transport-Security",
        "max-age=31536000; includeSubDomains",
    )
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=(), interest-cohort=()",
    )


def _html_page(
    *,
    title: str,
    body: str,
    subtitle: str = "",
    nav: bool = False,
    csrf_token: str | None = None,
    active: str = "",
    status_code: int = 200,
) -> Any:
    html = web_assets.page_shell(
        title=title,
        body=body,
        subtitle=subtitle,
        nav=nav,
        csrf_token=csrf_token,
        active=active,
    )
    response = HTMLResponse(html, status_code=status_code)
    _security_headers(response)
    return response


def _html_error(
    status_code: int,
    title: str,
    message: str,
    *,
    code: str = "",
    clear_state: bool = False,
    login_link: bool = True,
) -> Any:
    response = _html_page(
        title=title,
        body=web_assets.error_body(
            message=message,
            code=code,
            login_link=login_link,
        ),
        status_code=status_code,
    )
    if clear_state:
        _clear_state_cookie(response)
    return response


def _redirect(location: str, status_code: int = 303) -> Any:
    response = RedirectResponse(location, status_code=status_code)
    _security_headers(response)
    return response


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
    "LOGIN_PATH",
    "LoginResult",
    "POST_LOGIN_PATH",
    "RemoteUI",
    "SESSION_COOKIE_NAME",
    "STATE_COOKIE_NAME",
    "UI",
    "UIAuditError",
    "UIAuditEvent",
    "UICSRFError",
    "UIDecision",
    "UIEvidence",
    "UIExchangeError",
    "UIIdentityError",
    "UIPublicationRequest",
    "UIPublicationView",
    "UIPublisherOutcome",
    "UISnapshot",
    "UIView",
    "WebUIError",
    "WebUIConfigurationError",
    "WebUIUnavailableError",
    "build_router",
    "create_ui_router",
]
