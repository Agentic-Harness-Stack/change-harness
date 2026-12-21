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
from urllib.parse import parse_qs, unquote, urlsplit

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
_RENDERABLE_CONFIG_KEYS = frozenset(
    {
        "tenant_id",
        "tenant",
        "provider",
        "target",
        "repo",
        "repository",
        "project",
        "operator_id",
        "operator",
        "check_name",
        "reviewer_status",
        "reviewer",
        "grant_status",
        "grant",
        "verification_status",
        "verification",
        "default_branch",
        "policy_digest",
        "evidence_digest",
        "permit_digest",
        "trust_mode",
        "trust_root",
        "trust_policy",
        "trust_status",
        "review_policy",
        "review_status",
        "root_status",
        "root_policy",
        "app_id",
        "app_slug",
        "app_installation_id",
        "app_status",
        "credential_status",
        "credential_type",
        "environment",
        "environment_name",
        "mode",
        "read_only",
        "enabled",
        "version",
        "schema_version",
        "status",
        "state",
    }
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
_URL_USERINFO_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s?#]*@)")
_QUOTED_PATH_RE = re.compile(
    r"(?P<quote>[\"'])(?P<path>(?:[A-Za-z]:[\\/]|/(?!/))[^\"']*)"
    r"(?P=quote)"
)
_DELIMITED_PATH_RE = re.compile(
    r"(?P<prefix>(?:^|[\s=:,;(\"']))"
    r"(?P<path>(?:[A-Za-z]:[\\/]|/(?!/))[^\s\"'<>;,)]*)"
)
_SHELL_CREDENTIAL_RE = re.compile(
    r"(?i)(?P<name>\b(?:password|passwd|secret|token|access[_-]?token"
    r"|api[_-]?key|private[_-]?key|credential|authorization)\s*=\s*)"
    r"(?P<value>[^\s,;]+)"
)
_SENSITIVE_HREF_KEYS = frozenset(
    {
        "access_token",
        "auth",
        "authorization",
        "api_key",
        "apikey",
        "client_secret",
        "credential",
        "credentials",
        "id_token",
        "key",
        "password",
        "passwd",
        "private_key",
        "privatekey",
        "refresh_token",
        "sas",
        "secret",
        "sig",
        "signature",
        "token",
        "x-amz-credential",
        "x-amz-security-token",
        "x-amz-signature",
        "x-goog-signature",
    }
)
_HREF_SECRET_MARKERS = (
    "token",
    "secret",
    "password",
    "passwd",
    "private_key",
    "privatekey",
    "signature",
    "credential",
    "api_key",
    "apikey",
    "access_key",
)
_RETRY_PAGE_PATHS = frozenset(
    {
        "/ui/",
        "/ui/config",
        "/ui/setup",
        "/ui/trust",
        "/ui/evidence",
        "/ui/audit",
        "/ui/publication",
        "/ui/help",
    }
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
    fresh: bool | None = None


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


def _redacted_path(match: re.Match[str]) -> str:
    return match.group("prefix") + "[redacted]"


def _redacted_quoted_path(match: re.Match[str]) -> str:
    quote = match.group("quote")
    return quote + "[redacted]" + quote


def _redact_sensitive_value(value: str) -> str:
    """Redact credentials and absolute paths that are embedded in a value."""

    if _href_has_secret(value):
        return "[redacted]"
    value = _PRIVATE_KEY_RE.sub("[redacted]", value)
    value = _TOKEN_VALUE_RE.sub("[redacted]", value)
    value = _FILE_URI_RE.sub("[redacted]", value)
    value = _URL_USERINFO_RE.sub(r"\1[redacted]@", value)
    value = _QUOTED_PATH_RE.sub(_redacted_quoted_path, value)
    value = _DELIMITED_PATH_RE.sub(_redacted_path, value)
    value = _SHELL_CREDENTIAL_RE.sub(r"\g<name>[redacted]", value)
    return value


def _href_has_secret(candidate: str) -> bool:
    """Return true for known token material or a sensitive query/fragment."""

    if _PRIVATE_KEY_RE.search(candidate) or _TOKEN_VALUE_RE.search(candidate):
        return True
    decoded = unquote(candidate)
    if _PRIVATE_KEY_RE.search(decoded) or _TOKEN_VALUE_RE.search(decoded):
        return True
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return True
    for raw in (parts.query, parts.fragment):
        if not raw:
            continue
        for chunk in re.split(r"[&;]", unquote(raw)):
            name, _, raw_value = chunk.partition("=")
            key = name.strip().casefold().replace("-", "_")
            if key in _SENSITIVE_HREF_KEYS or any(
                marker in key for marker in _HREF_SECRET_MARKERS
            ):
                return True
            value = unquote(raw_value)
            if value and (
                _PRIVATE_KEY_RE.search(value)
                or _TOKEN_VALUE_RE.search(value)
            ):
                return True
    return False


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
    text = _redact_sensitive_value(text)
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
    if _href_has_secret(candidate):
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
        if lowered not in _RENDERABLE_CONFIG_KEYS:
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
            rendered = _redact_sensitive_value(
                text(item, max_length=500)
            )
        else:
            continue
        rows.append((key, rendered or "none"))
        if len(rows) >= _MAX_CONFIG_ROWS:
            break
    return tuple(rows)


def _fresh_flag(
    candidate: Mapping[object, object],
    status: str,
) -> bool | None:
    fresh = candidate.get("fresh")
    if isinstance(fresh, bool):
        return fresh
    if isinstance(fresh, str):
        lowered = fresh.strip().casefold()
        if lowered in {"true", "yes", "fresh", "valid"}:
            return True
        if lowered in {"false", "no", "stale", "expired", "invalid"}:
            return False
    for key in ("stale", "expired"):
        flag = candidate.get(key)
        if flag is not None and str(flag).strip().casefold() in {
            "true",
            "yes",
            "1",
        }:
            return False
    if status.strip().casefold() in {"expired", "stale"}:
        return False
    return None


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
                UIEvidence(title=title or "证据", href=href)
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
        status = (
            text(_status_text(status_raw), max_length=120) or _UNKNOWN
        )
        items.append(
            UIEvidence(
                title=text(title_raw, max_length=300) or "证据",
                href=_safe_href(href_raw),
                status=status,
                digest=text(digest_raw, max_length=200),
                fresh=_fresh_flag(candidate, status),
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
                    "fresh": item.fresh,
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
                title="登录",
                subtitle="单租户远程控制面",
                body=web_assets.login_body(),
            )

        @router.get("/ui/login/start")
        async def ui_login_start(request: Request) -> Any:
            if not ui.check_origin(request, required=False):
                return _html_error(
                    403,
                    "请求被拒绝",
                    "请求来源不受允许。",
                    code="origin_rejected",
                )
            try:
                start = ui.begin_login()
                _validate_authorize_url(start.authorize_url)
            except Exception:
                return _html_error(
                    500,
                    "登录暂不可用",
                    "无法启动登录流程。",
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
                    "请求被拒绝",
                    "请求来源不受允许。",
                    code="origin_rejected",
                    clear_state=True,
                )
            try:
                if request.query_params.get("error") is not None:
                    return _html_error(
                        400,
                        "登录未完成",
                        "OAuth 登录未完成。",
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
                    "登录已过期",
                    "OAuth 状态已过期，请重新登录。",
                    code="state_expired",
                    clear_state=True,
                )
            except StateReplayError:
                return _html_error(
                    400,
                    "登录状态已使用",
                    "OAuth 状态已被使用，请重新登录。",
                    code="state_replayed",
                    clear_state=True,
                )
            except StateError:
                return _html_error(
                    400,
                    "登录被拒绝",
                    "OAuth 状态无效，请重新登录。",
                    code="state_mismatch",
                    clear_state=True,
                )
            except CallbackError:
                return _html_error(
                    400,
                    "登录被拒绝",
                    "OAuth 回调无效。",
                    code="callback_invalid",
                    clear_state=True,
                )
            except SessionError:
                return _html_error(
                    500,
                    "登录失败",
                    "无法签发会话。",
                    code="session_unavailable",
                    clear_state=True,
                )
            except OAuthError:
                return _html_error(
                    400,
                    "登录被拒绝",
                    "OAuth 回调无效。",
                    code="callback_invalid",
                    clear_state=True,
                )
            except UIExchangeError:
                return _html_error(
                    502,
                    "登录失败",
                    "OAuth 凭证交换失败。",
                    code="exchange_failed",
                    clear_state=True,
                )
            except UIIdentityError:
                return _html_error(
                    502,
                    "登录失败",
                    "OAuth 身份无效。",
                    code="identity_invalid",
                    clear_state=True,
                )
            except TenantAuthorizationError:
                return _html_error(
                    403,
                    "未获授权",
                    "此身份无权访问该部署。",
                    code="tenant_denied",
                    clear_state=True,
                )
            except TenantError:
                return _html_error(
                    403,
                    "未获授权",
                    "此身份无权访问该部署。",
                    code="tenant_denied",
                    clear_state=True,
                )
            except UIAuditError:
                return _html_error(
                    500,
                    "登录失败",
                    "无法记录登录事件。",
                    code="audit_unavailable",
                    clear_state=True,
                )
            except Exception:
                return _html_error(
                    500,
                    "登录失败",
                    "无法完成请求。",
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
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            snapshot = view.snapshot
            body = _dashboard_body(view)
            return _html_page(
                title="仓库保护概览",
                eyebrow="概览",
                subtitle="确认当前保护结论、状态依据与唯一下一步。",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="dashboard",
                tenant=snapshot.tenant_id,
                repository=snapshot.repo,
                operator=session.operator_id,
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
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            snapshot = view.snapshot
            body = _config_body(view)
            return _html_page(
                title="仓库配置",
                eyebrow="配置",
                subtitle="只读展示当前仓库的受控配置与状态。",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="config",
                tenant=snapshot.tenant_id,
                repository=snapshot.repo,
                operator=session.operator_id,
            )

        @router.get("/ui/setup")
        async def ui_setup(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                view = await ui.page_view(session)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            snapshot = view.snapshot
            return _html_page(
                title="接入状态",
                eyebrow="接入",
                subtitle="只读查看当前接入进度；写入与敏感交接仍在本地完成。",
                body=_setup_body(view),
                nav=True,
                csrf_token=csrf,
                active="setup",
                tenant=snapshot.tenant_id,
                repository=snapshot.repo,
                operator=session.operator_id,
            )

        @router.get("/ui/trust")
        async def ui_trust(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                view = await ui.page_view(session)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            snapshot = view.snapshot
            return _html_page(
                title="仓库信任",
                eyebrow="信任",
                subtitle="只读查看评审、授权、信任配置与证据。",
                body=_trust_body(view),
                nav=True,
                csrf_token=csrf,
                active="trust",
                tenant=snapshot.tenant_id,
                repository=snapshot.repo,
                operator=session.operator_id,
            )

        @router.get("/ui/help")
        async def ui_help(request: Request) -> Any:
            try:
                session, token = _session_for(ui, request)
                csrf = ui.csrf_token(token)
            except SessionMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            return _html_page(
                title="帮助与术语",
                eyebrow="帮助",
                subtitle="只读远程控制台的术语、入口与安全边界。",
                body=_help_body(),
                nav=True,
                csrf_token=csrf,
                active="help",
                tenant=ui.tenant.tenant_id,
                repository=ui.tenant.target,
                operator=session.operator_id,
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
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            snapshot = view.snapshot
            body = _evidence_body(view)
            return _html_page(
                title="证据与验证",
                eyebrow="证据",
                subtitle="查看支撑当前保护结论的证据、摘要与新鲜度。",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="evidence",
                tenant=snapshot.tenant_id,
                repository=snapshot.repo,
                operator=session.operator_id,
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
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            body = _audit_body(events)
            return _html_page(
                title="租户审计",
                eyebrow="审计",
                subtitle="查看当前租户范围内的只读审计事件。",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="audit",
                tenant=ui.tenant.tenant_id,
                repository=ui.tenant.target,
                operator=session.operator_id,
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
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "查看此页面需要有效会话。",
                    code="unauthenticated",
                )
            except StoreMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
                    code="internal_error",
                )
            snapshot = view.snapshot
            body = _publication_body(view)
            return _html_page(
                title="发布与证据",
                eyebrow="发布",
                subtitle="查看发布请求、发布方结果与裁决摘要。",
                body=body,
                nav=True,
                csrf_token=csrf,
                active="publication",
                tenant=snapshot.tenant_id,
                repository=snapshot.repo,
                operator=session.operator_id,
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
                    "退出被拒绝",
                    "CSRF 令牌无效。",
                    code="csrf_invalid",
                )
            except SessionMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "退出登录需要有效会话。",
                    code="unauthenticated",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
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
                    "退出被拒绝",
                    "CSRF 令牌无效。",
                    code="csrf_invalid",
                )
            except SessionMismatchError:
                return _html_error(
                    403,
                    "未获授权",
                    "此会话无权访问该部署。",
                    code="tenant_denied",
                )
            except SessionError:
                return _html_error(
                    401,
                    "需要登录",
                    "退出登录需要有效会话。",
                    code="unauthenticated",
                )
            except StoreError:
                return _html_error(
                    503,
                    "服务暂不可用",
                    "控制面存储暂不可用。",
                    code="store_unavailable",
                    retry_path=request.url.path,
                )
            except Exception:
                return _html_error(
                    500,
                    "服务暂不可用",
                    "无法完成请求。",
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
        "请求被拒绝",
        "请求来源不受允许。",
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


_PUBLICATION_REASON_LABELS = {
    "gate evidence verified": "门禁证据已验证",
    "publication verified": "发布结果已验证",
}

_CONFIG_MODE_LABELS = {
    "shadow": "影子模式",
    "enforce": "强制执行",
    "active": "强制执行",
}


def _display_reasons(reasons: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        _PUBLICATION_REASON_LABELS.get(reason.strip().casefold(), reason)
        for reason in reasons
    )


def _display_config_rows(
    rows: Sequence[tuple[str, str]],
) -> tuple[tuple[str, str], ...]:
    rendered: list[tuple[str, str]] = []
    for key, value in rows:
        if key == "mode" and isinstance(value, str):
            value = _CONFIG_MODE_LABELS.get(value.strip().casefold(), value)
        rendered.append((key, value))
    return tuple(rendered)


def _publication_requests_html(
    requests: Sequence[UIPublicationRequest],
) -> str:
    if not requests:
        return '<p class="empty">暂无发布请求。</p>'
    blocks: list[str] = []
    for item in requests:
        rows = [
            (label, value)
            for label, value in (
                ("交付", item.delivery_id),
                ("提供方", item.provider),
                ("仓库", item.repo),
                ("变更", item.change_id),
                ("基线 SHA", item.base_sha),
                ("头部 SHA", item.head_sha),
                ("树 SHA", item.tree_sha),
                ("策略摘要", item.policy_digest),
                ("证据摘要", item.evidence_digest),
                ("许可摘要", item.permit_digest),
                ("记录时间", web_assets.display_timestamp(item.created_at)),
            )
            if value
        ]
        blocks.append(
            '<div class="panel">'
            + web_assets.badges((("状态", item.state),))
            + web_assets.config_table(rows)
            + "</div>"
        )
    return "".join(blocks)


def _publisher_outcome_html(outcome: UIPublisherOutcome | None) -> str:
    if outcome is None:
        return '<p class="empty">暂无发布方结果。</p>'
    rows = [
        (label, value)
        for label, value in (
            ("检查", outcome.check_name),
            ("证据摘要", outcome.evidence_digest),
            ("许可摘要", outcome.permit_digest),
        )
        if value
    ]
    return (
        '<div class="panel">'
        + web_assets.badges(
            (
                ("已发布", "yes" if outcome.published else "no"),
                ("状态", outcome.status),
            )
        )
        + web_assets.config_table(rows)
        + "<h3>原因</h3>"
        + web_assets.reasons_list(
            _display_reasons(outcome.reasons),
            empty_text="暂无发布方原因记录。",
        )
        + "</div>"
    )


def _digest_html(view: UIPublicationView) -> str:
    rows = [
        (label, value)
        for label, value in (
            ("证据摘要", view.evidence_digest),
            ("许可摘要", view.permit_digest),
        )
        if value
    ]
    if not rows:
        return '<p class="empty">暂无证据或许可摘要。</p>'
    return web_assets.config_table(rows)


def _decisions_html(decisions: Sequence[UIDecision]) -> str:
    if not decisions:
        return '<p class="empty">暂无最近裁决。</p>'
    blocks: list[str] = []
    for item in decisions:
        rows = [
            (label, value)
            for label, value in (
                ("序号", item.seq),
                ("时间", web_assets.display_timestamp(item.timestamp)),
                ("操作员", item.actor),
                ("操作", web_assets.action_label(item.action)),
                ("风险", item.risk),
                ("检查", item.check_name),
                ("对象", item.target),
                ("证据摘要", item.evidence_digest),
                ("许可摘要", item.permit_digest),
            )
            if value
        ]
        content = web_assets.badges((("裁决", item.verdict or _UNKNOWN),))
        if rows:
            content += web_assets.config_table(rows)
        if item.reasons:
            content += "<h3>原因</h3>" + web_assets.reasons_list(
                _display_reasons(item.reasons)
            )
        blocks.append(f'<div class="panel">{content}</div>')
    return "".join(blocks)


def _publication_summary_html(view: UIPublicationView) -> str:
    latest = view.latest
    outcome = view.outcome
    return web_assets.badges(
        (
            (
                "发布请求",
                latest.state if latest is not None else _UNKNOWN,
            ),
            (
                "发布方",
                outcome.status if outcome is not None else _UNKNOWN,
            ),
        )
    )


_UNSET_STATUSES = frozenset({"", "none", "n/a", "unknown"})


def _evidence_supports(item: UIEvidence) -> bool:
    return web_assets.tone(item.status) == "good" and item.fresh is True


def _evidence_blocks(item: UIEvidence) -> bool:
    return web_assets.tone(item.status) == "bad" or item.fresh is False


def _protection_state(
    snapshot: UISnapshot,
    evidence: tuple[UIEvidence, ...] | None = None,
) -> tuple[str, str, str]:
    """Derive the product protection state from the status values and evidence.

    Green is only rendered when every required status is positive and at least
    one piece of evidence still supports the conclusion.  Missing evidence, a
    failed or expired record, or an unknown status never counts as protected.
    """

    statuses = (
        snapshot.reviewer_status,
        snapshot.grant_status,
        snapshot.verification_status,
    )
    normalized = [value.strip().casefold() for value in statuses]
    evidence = snapshot.evidence if evidence is None else evidence
    if all(value in _UNSET_STATUSES for value in normalized) and not evidence:
        return (
            "未配置",
            "muted",
            "尚未接入 Change Harness，且没有证据记录；请从配置页面确认当前状态。",
        )
    tones = [web_assets.tone(value) for value in statuses]
    if "bad" in tones:
        return (
            "需要处理",
            "danger",
            "存在失败、过期或被拒绝的保护条件，请查看阻塞原因与证据。",
        )
    if not evidence:
        return (
            "待验证",
            "warn",
            "尚无证据记录，无法确认保护已生效；请补充并核对证据。",
        )
    if any(_evidence_blocks(item) for item in evidence):
        return (
            "需要处理",
            "danger",
            "证据存在失败或过期记录，保护尚未生效；请查看证据页面。",
        )
    if all(value == "good" for value in tones) and any(
        _evidence_supports(item) for item in evidence
    ):
        return (
            "保护已生效",
            "ok",
            "评审、授权与验证均通过，且存在可查看的新鲜证据。",
        )
    if not any(_evidence_supports(item) for item in evidence):
        return (
            "待验证",
            "warn",
            "证据缺少新鲜度证明，无法确认保护已生效；请重新采集并核对证据。",
        )
    return (
        "待验证",
        "warn",
        "配置已存在，但保护快照尚未完整；请核对评审、授权、验证状态与证据。",
    )


def _status_badges(snapshot: UISnapshot) -> str:
    return web_assets.badges(
        (
            ("评审", snapshot.reviewer_status),
            ("授权", snapshot.grant_status),
            ("验证", snapshot.verification_status),
        )
    )


def _section_title(title: str) -> str:
    return f'<h2 class="section-title">{web_assets.esc(title)}</h2>'


def _boundary_card() -> str:
    return web_assets.rail_card(
        title="安全边界",
        body=(
            '<ul class="note-list">'
            "<li>仅展示状态、配置与证据。</li>"
            "<li>不显示密钥、访问令牌或绝对路径。</li>"
            "<li>不执行写入、审批或合并操作。</li>"
            "<li>错误只返回固定说明与参考编号。</li>"
            "</ul>"
        ),
        quiet=True,
    )


_PROTECTION_HEADLINES = {
    "保护已生效": "这个仓库受 Change Harness 保护",
    "待验证": "保护状态尚未确认",
    "需要处理": "保护状态需要处理",
    "未配置": "这个仓库尚未受保护",
}


def _dashboard_body(view: UIView) -> str:
    snapshot = view.snapshot
    label, tone_value, reason = _protection_state(snapshot, view.evidence)
    actions = (
        '<a class="button" href="/ui/evidence">查看证据</a>'
        '<a class="button secondary" href="/ui/config">查看配置</a>'
    )
    main = (
        web_assets.hero(
            label=label,
            headline=_PROTECTION_HEADLINES.get(label, label),
            value=tone_value,
            reason=reason,
            actions=actions,
        )
        + web_assets.panel(
            title="状态判定",
            description="评审、授权与验证三项状态共同决定保护结论。",
            body=_status_badges(snapshot),
        )
        + web_assets.panel(
            title="发布摘要",
            description="只读展示最近一次发布请求与发布方结果。",
            body=(
                _publication_summary_html(view.publication)
                + '<p class="muted"><a href="/ui/publication">'
                "查看发布详情</a></p>"
            ),
        )
        + web_assets.panel(
            title="证据摘要",
            description="证据仅在存在新鲜证明时支持保护结论。",
            body=(
                _evidence_html(
                    view.evidence, empty_text="暂无证据记录。"
                )
                + '<p class="muted"><a href="/ui/evidence">'
                "查看全部证据</a></p>"
            ),
        )
    )
    rail = (
        web_assets.rail_card(
            title="下一步",
            body=(
                "<p>核对状态判定与证据摘要；如需追溯操作记录，请查看"
                "租户审计。</p>"
                '<p><a href="/ui/audit">查看审计事件</a></p>'
            ),
        )
        + _boundary_card()
    )
    return web_assets.content_grid(main, rail)


def _config_body(view: UIView) -> str:
    main = (
        web_assets.readonly_note()
        + web_assets.panel(
            title="配置值",
            description="仅展示白名单内的非敏感配置。",
            body=web_assets.config_table(
                _display_config_rows(view.config), empty_text="暂无配置值。"
            ),
        )
    )
    rail = (
        web_assets.rail_card(
            title="状态判定",
            body=_status_badges(view.snapshot),
        )
        + web_assets.rail_card(
            title="审计",
            body='<p><a href="/ui/audit">查看审计事件</a></p>',
            quiet=True,
        )
    )
    return web_assets.content_grid(main, rail)


def _setup_body(view: UIView) -> str:
    snapshot = view.snapshot
    main = (
        web_assets.readonly_note()
        + web_assets.panel(
            title="接入状态",
            description="评审、授权与验证状态共同反映当前接入进度；远程界面只读。",
            body=_status_badges(snapshot),
        )
        + web_assets.panel(
            title="当前配置快照",
            description="只展示白名单内的非敏感配置；完整接入写入在本地控制台或终端完成。",
            body=web_assets.config_table(
                _display_config_rows(view.config),
                empty_text="暂无远程可见的配置值。",
            ),
        )
    )
    rail = (
        web_assets.rail_card(
            title="远程边界",
            body=(
                "<p>本页不安装 App、不导入公钥、不生成 root，也不执行"
                "复用或写入。</p>"
                '<p><a href="/ui/config">查看完整配置</a></p>'
                '<p><a href="/ui/help">查看帮助与本地接入说明</a></p>'
            ),
        )
        + _boundary_card()
    )
    return web_assets.content_grid(main, rail)


def _trust_body(view: UIView) -> str:
    snapshot = view.snapshot
    markers = ("review", "trust", "root", "policy", "app", "credential", "environment")
    trust_rows = tuple(
        (key, value)
        for key, value in view.config
        if any(marker in key.casefold() for marker in markers)
    )
    main = (
        web_assets.readonly_note()
        + web_assets.panel(
            title="评审与授权",
            description="只读查看当前评审、授权与验证状态。",
            body=_status_badges(snapshot),
        )
        + web_assets.panel(
            title="信任配置",
            description="仅展示非敏感配置键；密钥、令牌和私钥不会出现在远程界面。",
            body=web_assets.config_table(
                trust_rows, empty_text="暂无远程可见的信任配置。"
            ),
        )
        + web_assets.panel(
            title="信任证据",
            description="证据仅在存在新鲜证明时支持信任判断。",
            body=_evidence_html(
                view.evidence, empty_text="暂无信任证据记录。"
            ),
        )
    )
    rail = (
        web_assets.rail_card(
            title="阅读方式",
            body=(
                "<p>评审席位、Root 与策略的写入仍通过本地控制台或"
                "终端交接完成。</p>"
                '<p><a href="/ui/evidence">查看全部证据</a></p>'
                '<p><a href="/ui/help">查看帮助与本地接入说明</a></p>'
            ),
        )
        + _boundary_card()
    )
    return web_assets.content_grid(main, rail)


def _help_body() -> str:
    glossary = web_assets.config_table(
        (
            ("租户", "当前控制面实例隔离的授权边界。"),
            ("仓库", "当前查看的仓库；租户与仓库共同定位上下文。"),
            ("操作员", "当前登录并执行只读查看的身份。"),
            ("证据", "支持状态判断的记录、摘要或链接；没有新鲜证据不显示绿色。"),
            ("评审", "Reviewer 对变更作出裁决的状态。"),
            ("授权", "发布或许可是否具备条件的只读状态。"),
            ("验证", "证据、签名或 canary 是否通过并保持新鲜。"),
            ("只读", "远程界面不提供写入、审批、合并或发布操作。"),
        ),
        empty_text="暂无术语。",
    )
    main = (
        web_assets.panel(
            title="只读远程控制台",
            description="远程界面用于跨租户查看保护状态、证据与审计，不替代本地接入。",
            body=(
                "<p>需要安装 App、导入公钥、更新 Root、修复策略或运行 "
                "canary 时，请回到本地控制台或终端。</p>"
                + web_assets.reasons_list(
                    (
                        "远程界面不接收密钥、令牌或私钥。",
                        "远程界面不写入配置、审批、合并或发布。",
                        "错误只返回固定说明与参考编号。",
                    )
                )
            ),
        )
        + web_assets.panel(
            title="术语",
            description="用于理解远程只读页面的核心词汇。",
            body=glossary,
        )
        + web_assets.panel(
            title="安全边界",
            description="远程界面的权限边界是产品约束，不是可配置项。",
            body=web_assets.reasons_list(
                (
                    "只展示当前租户与仓库的只读数据。",
                    "租户、仓库与操作员上下文在每页常驻。",
                    "不显示密钥、访问令牌、绝对路径或原始异常。",
                )
            ),
        )
    )
    rail = (
        web_assets.rail_card(
            title="从哪里开始",
            body=(
                "<p>先看概览确认保护结论，再查看证据和审计追踪依据。</p>"
                '<p><a href="/ui/">返回概览</a></p>'
            ),
        )
        + _boundary_card()
    )
    return web_assets.content_grid(main, rail)


def _evidence_body(view: UIView) -> str:
    snapshot = view.snapshot
    cards = (
        web_assets.summary_card(
            title="裁决",
            label=snapshot.reviewer_status,
            value=web_assets.tone(snapshot.reviewer_status),
            description="评审状态决定裁决是否具备依据。",
        ),
        web_assets.summary_card(
            title="就绪",
            label=snapshot.grant_status,
            value=web_assets.tone(snapshot.grant_status),
            description="授权状态反映发布条件是否就绪。",
        ),
        web_assets.summary_card(
            title="信任",
            label=snapshot.verification_status,
            value=web_assets.tone(snapshot.verification_status),
            description="验证状态反映证据是否新鲜可用。",
        ),
    )
    main = (
        web_assets.summary_grid(cards)
        + web_assets.panel(
            title="证据记录",
            description="按记录查看证明、状态与摘要。",
            body=_evidence_html(
                view.evidence, empty_text="暂无证据记录。"
            ),
        )
        + web_assets.panel(
            title="发布与证据摘要",
            description="只读展示证据与许可摘要。",
            body=(
                _digest_html(view.publication)
                + '<p class="muted"><a href="/ui/publication">'
                "查看发布详情</a></p>"
            ),
        )
    )
    rail = (
        web_assets.rail_card(
            title="状态说明",
            body=web_assets.legend(
                (
                    ("已验证", "ok", "有新鲜证明"),
                    ("需注意", "warn", "存在缺口或过期"),
                    ("未验证", "muted", "尚未执行或不可用"),
                )
            ),
        )
        + web_assets.rail_card(
            title="边界",
            body="<p>界面展示证据，不替代账本、签名和 root 验证。</p>",
            quiet=True,
        )
    )
    return web_assets.content_grid(main, rail)


def _audit_body(events: Sequence[UIAuditEvent]) -> str:
    main = _section_title("审计事件") + _audit_html(events)
    rail = (
        web_assets.rail_card(
            title="只读模式",
            body="<p>审计事件仅在其所属租户范围内展示。</p>",
        )
        + _boundary_card()
    )
    return web_assets.content_grid(main, rail)


def _publication_body(view: UIView) -> str:
    publication = view.publication
    main = (
        web_assets.publication_note()
        + _section_title("发布请求")
        + _publication_requests_html(publication.requests)
        + _section_title("发布方结果")
        + _publisher_outcome_html(publication.outcome)
        + _section_title("证据与许可")
        + _digest_html(publication)
        + _section_title("最近裁决")
        + _decisions_html(publication.decisions)
    )
    rail = (
        web_assets.rail_card(
            title="只读模式",
            body="<p>本页不能签名、签发许可、授权合并或更改主机状态。</p>",
        )
        + _boundary_card()
    )
    return web_assets.content_grid(main, rail)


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
                ("序号", event.seq),
                ("时间", web_assets.display_timestamp(event.timestamp)),
                ("操作员", event.actor),
                ("操作", web_assets.action_label(event.action)),
                ("对象", event.target),
                ("结果", web_assets.status_label(event.result)),
                ("摘要", event.digest),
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
        return '<p class="empty">暂无审计事件。</p>'
    return "".join(blocks)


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
    eyebrow: str = "",
    tenant: str = "",
    repository: str = "",
    operator: str = "",
    read_only: bool = True,
) -> Any:
    html = web_assets.page_shell(
        title=title,
        body=body,
        subtitle=subtitle,
        nav=nav,
        csrf_token=csrf_token,
        active=active,
        eyebrow=eyebrow,
        tenant=tenant,
        repository=repository,
        operator=operator,
        read_only=read_only,
    )
    response = HTMLResponse(html, status_code=status_code)
    _security_headers(response)
    return response


def _safe_retry_path(value: object) -> str:
    if not isinstance(value, str):
        return ""
    candidate = value.strip()
    if not candidate.startswith("/ui/") or candidate.startswith("//"):
        return ""
    if any(
        character in candidate
        for character in ("?", "#", "\n", "\r", "\x00", "\\")
    ):
        return ""
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return ""
    if parts.scheme or parts.netloc or parts.query or parts.fragment:
        return ""
    if any(segment in {".", ".."} for segment in parts.path.split("/")):
        return ""
    if candidate not in _RETRY_PAGE_PATHS:
        return ""
    return candidate


def _html_error(
    status_code: int,
    title: str,
    message: str,
    *,
    code: str = "",
    clear_state: bool = False,
    login_link: bool = True,
    help_link: bool | None = None,
    retry_path: object = None,
) -> Any:
    if help_link is None:
        help_link = code in {"tenant_denied", "store_unavailable"}
    response = _html_page(
        title=title,
        body=web_assets.error_body(
            message=message,
            code=code,
            login_link=login_link,
            help_link=help_link,
            retry_href=_safe_retry_path(retry_path),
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
