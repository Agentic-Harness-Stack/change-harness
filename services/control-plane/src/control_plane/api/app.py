"""FastAPI server skeleton for the single-tenant control plane.

The skeleton exposes ``GET /healthz`` and the webhook receivers for the
providers the deployment enables.  An
optional Remote UI page layer from :mod:`control_plane.web` is registered only
when :func:`create_app` receives a ``ui`` object or router factory, or when the
deployment explicitly enables it with ``CHANGE_HARNESS_REMOTE_UI`` (and the
OAuth/tenant environment).  Without either the routes are unchanged.  Handlers
read the raw request bytes for signature verification and dispatch through
:func:`control_plane.webhooks.dispatch_webhook`; they never call a host API,
create a check/status/label, merge, or log secrets or request bodies.

FastAPI is optional.  Importing this module always succeeds; ``create_app``
raises :class:`FastAPIUnavailableError` when the ``server`` extra is missing so
the pure dispatch tests can run against the standard library alone.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlsplit

from ..audit import AuditLog
from ..auth import GitHubOAuth, GitHubOAuthConfig
from ..oauth import GitHubOAuthAdapter
from ..persistence import Store
from ..remote_ui import RemoteUI, WebUIConfigurationError
from ..service import ControlPlaneService
from ..settings import ConfigurationError, Settings
from ..tenancy import TenantBinding
from ..webhooks import dispatch_webhook

try:
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse, PlainTextResponse
except ImportError:
    FastAPI = None  # type: ignore[assignment,misc]
    Request = None  # type: ignore[assignment,misc]
    JSONResponse = None  # type: ignore[assignment,misc]
    PlainTextResponse = None  # type: ignore[assignment,misc]
    FASTAPI_AVAILABLE = False
else:
    FASTAPI_AVAILABLE = True

SERVICE_NAME = "change-harness-control-plane"
SERVICE_VERSION = "0.1.0.dev0"
SERVICE_API_VERSION = "v1"
WEBHOOK_PROVIDERS = ("github", "gitlab", "gerrit")
REMOTE_UI_ENV = (
    "CHANGE_HARNESS_REMOTE_UI",
    "CONTROL_PLANE_REMOTE_UI",
)
REMOTE_UI_AUDIT_LOG_ENV = (
    "CHANGE_HARNESS_REMOTE_UI_AUDIT_LOG",
    "CHANGE_HARNESS_AUDIT_LOG",
    "CONTROL_PLANE_AUDIT_LOG",
)
REMOTE_UI_TRUSTED_ORIGINS_ENV = (
    "CHANGE_HARNESS_REMOTE_UI_TRUSTED_ORIGINS",
    "CONTROL_PLANE_REMOTE_UI_TRUSTED_ORIGINS",
)
STORE_ENV = (
    "CHANGE_HARNESS_STORE",
    "CHANGE_HARNESS_STORE_PATH",
    "CONTROL_PLANE_STORE",
)
_ENABLED_VALUES = frozenset({"1", "true", "yes", "on"})
_DISABLED_VALUES = frozenset({"", "0", "false", "no", "off"})
_HEALTH_STATUS = {"status": "ok"}
_ERROR_STATUS = {
    "configuration_error": 500,
    "internal_error": 500,
    "unsupported_provider": 404,
}


class FastAPIUnavailableError(RuntimeError):
    """FastAPI is not installed, so no application can be created."""


def _lookup(environ: Mapping[str, str], names: tuple[str, ...]) -> str | None:
    for name in names:
        value = environ.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def remote_ui_enabled(
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Return whether the deployment explicitly enabled the Remote UI.

    An absent flag keeps the previous application surface.  Recognized true
    and false values are accepted; any other value fails closed with a fixed
    message that carries no configuration values.
    """

    env = os.environ if environ is None else environ
    for name in REMOTE_UI_ENV:
        value = env.get(name)
        if value is None:
            continue
        normalized = value.strip().casefold()
        if normalized in _ENABLED_VALUES:
            return True
        if normalized in _DISABLED_VALUES:
            return False
        raise ConfigurationError(
            "the Remote UI enable flag must be one of "
            "1/0, true/false, yes/no, or on/off"
        )
    return False


def _oauth_transport(
    transport: object = None,
    exchange_transport: object = None,
    oauth_transport: object = None,
) -> object | None:
    for candidate in (transport, exchange_transport, oauth_transport):
        if candidate is not None:
            return candidate
    return None


def _trusted_origins(environ: Mapping[str, str]) -> tuple[str, ...]:
    raw = _lookup(environ, REMOTE_UI_TRUSTED_ORIGINS_ENV)
    if raw is None:
        return ()
    origins: list[str] = []
    for entry in raw.split(","):
        candidate = entry.strip()
        if not candidate:
            continue
        try:
            parts = urlsplit(candidate)
            parts.port
        except ValueError:
            raise ConfigurationError(
                "Remote UI trusted origins must be absolute http(s) origins"
            ) from None
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.path not in {"", "/"}
            or parts.query
            or parts.fragment
        ):
            raise ConfigurationError(
                "Remote UI trusted origins must be absolute http(s) origins"
            )
        if candidate not in origins:
            origins.append(candidate)
    return tuple(origins)


def build_remote_ui(
    environ: Mapping[str, str] | None = None,
    *,
    exchange_code: Callable[[str], object] | None = None,
    transport: object = None,
    exchange_transport: object = None,
    oauth_transport: object = None,
    data_provider: object = None,
    audit: Any = None,
    store: Store | None = None,
    publication_provider: object = None,
    publication_reader: Callable[[object], object] | None = None,
    publisher_reader: Callable[[object], object] | None = None,
    decision_reader: Callable[[object], object] | None = None,
    clock: Callable[[], object] | None = None,
    random_bytes: Callable[[int], bytes] | None = None,
) -> RemoteUI:
    """Build the environment-configured single-tenant Remote UI.

    The OAuth client id/redirect URI/state secret and the tenant binding come
    from the same environment names that :mod:`control_plane.auth` and
    :mod:`control_plane.tenants` already use.  By default the UI uses
    :class:`control_plane.oauth.GitHubOAuthAdapter` (with a durable ``store``
    when supplied, otherwise an in-memory state store); tests inject a fake
    ``transport`` and store so no socket is opened.  A deployment that keeps
    the previous hook supplies ``exchange_code`` instead.  An optional ``store``
    also makes the pages read tenant-scoped configuration, evidence, and audit
    data from SQLite.  A ``publication_provider`` (or the individual
    ``publication_reader``/``publisher_reader``/``decision_reader`` callables)
    supplies the read-only publication page and JSON view; it is never created
    implicitly and never receives a write path.  Errors are fixed messages and
    never include a secret or a path.
    """

    env = os.environ if environ is None else environ
    selected_transport = _oauth_transport(
        transport, exchange_transport, oauth_transport
    )
    use_adapter = selected_transport is not None or exchange_code is None
    try:
        config = GitHubOAuthConfig.from_env(env)
        tenant = TenantBinding.from_env(env)
        if use_adapter:
            adapter_options: dict[str, object] = {
                "tenant_id": tenant.tenant_id,
                "repository": tenant.target,
                "clock": clock,
                "random_bytes": random_bytes,
            }
            if selected_transport is not None:
                adapter_options["transport"] = selected_transport
            if config.expected_repo is None:
                adapter_options["expected_repo"] = tenant.target
            if config.expected_operator is None and tenant.operator_id:
                adapter_options["expected_operator"] = tenant.operator_id
            oauth: GitHubOAuth | GitHubOAuthAdapter = GitHubOAuthAdapter(
                config,
                store=store,
                **adapter_options,  # type: ignore[arg-type]
            )
        else:
            oauth = GitHubOAuth(
                config,
                store=store,
                tenant_id=tenant.tenant_id,
                repository=tenant.target,
                clock=clock,
                random_bytes=random_bytes,
            )
    except Exception:
        raise ConfigurationError(
            "Remote UI is enabled but its OAuth/tenant configuration is "
            "incomplete or invalid"
        ) from None
    if audit is None:
        audit_path = _lookup(env, REMOTE_UI_AUDIT_LOG_ENV)
        if audit_path is not None:
            audit = AuditLog(audit_path)
    return RemoteUI(
        oauth,
        tenant,
        audit=audit,
        exchange_code=exchange_code,
        data_provider=data_provider,
        publication_provider=publication_provider,
        publication_reader=publication_reader,
        publisher_reader=publisher_reader,
        decision_reader=decision_reader,
        store=store,
        allowed_origins=_trusted_origins(env),
    )


def _error_status(result: dict[str, Any]) -> int:
    error = result.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    return _ERROR_STATUS.get(code, 400)


def _webhook_handler(
    provider: str,
    settings: Settings,
    service: ControlPlaneService | None = None,
) -> Any:
    async def handler(request: Request) -> JSONResponse:
        headers = dict(request.headers)
        body = await request.body()
        if service is None:
            result = dispatch_webhook(provider, headers, body, settings)
        else:
            result = service.handle_webhook(provider, headers, body)
        return JSONResponse(
            result,
            status_code=200 if result.get("ok") else _error_status(result),
        )

    handler.__name__ = f"{provider}_webhook"
    handler.__doc__ = f"Receive and verify a {provider} webhook."
    return handler


def create_app(
    settings: Settings | None = None,
    service: ControlPlaneService | None = None,
    ui: RemoteUI | Callable[[], Any] | None = None,
    store: Store | None = None,
    *,
    exchange_code: Callable[[str], object] | None = None,
    transport: object = None,
    exchange_transport: object = None,
    oauth_transport: object = None,
    publication_provider: object = None,
    publication_reader: Callable[[object], object] | None = None,
    publisher_reader: Callable[[object], object] | None = None,
    decision_reader: Callable[[object], object] | None = None,
    clock: Callable[[], object] | None = None,
    random_bytes: Callable[[int], bytes] | None = None,
) -> Any:
    """Build the FastAPI application with explicit, validated settings.

    Without ``service`` the routes keep the pure dispatch behavior.  When a
    service is installed, each route delegates verification, gating, and
    outbound publication to it.  Without ``ui`` no Remote UI route is
    registered unless the deployment sets ``CHANGE_HARNESS_REMOTE_UI`` (or
    ``CONTROL_PLANE_REMOTE_UI``) to a true value; a :class:`RemoteUI` instance
    or a zero-argument router factory adds the optional ``/ui`` page layer.

    ``store`` is optional.  Supplying it attaches a tenant/repository-scoped
    read provider and the durable OAuth/session stores to the Remote UI (or
    builds an environment-configured UI around it), so dashboard/config/
    evidence/audit pages read only from that SQLite store and logged-out
    sessions stay revoked across a restart.  ``publication_provider`` and the
    individual publication readers are attached to an explicit ``RemoteUI`` or
    passed to an environment-built one, so the publication page reads only
    injected data and never writes to a host.  The environment-built UI uses the
    GitHub OAuth adapter by default; a live ``transport`` (or
    ``exchange_transport``/``oauth_transport`` alias) is used without opening a
    socket until a callback arrives, and tests inject a fake transport.  An
    injected ``exchange_code`` keeps the previous network-free hook.  An
    application with no UI and no store keeps its previous health/webhook
    surface.
    """

    if not FASTAPI_AVAILABLE:
        raise FastAPIUnavailableError(
            "FastAPI is not installed; install "
            "change-harness-control-plane[server]"
        )
    if settings is None and service is not None:
        candidate = getattr(service, "settings", None)
        if isinstance(candidate, Settings):
            settings = candidate
    config = Settings.from_env() if settings is None else settings
    if not isinstance(config, Settings):
        raise ConfigurationError("settings must be a Settings instance")
    if service is not None and not callable(
        getattr(service, "handle_webhook", None)
    ):
        raise ConfigurationError("service must provide handle_webhook()")
    if ui is not None and not isinstance(ui, RemoteUI) and not callable(ui):
        raise ConfigurationError("ui must be a RemoteUI or a router factory")
    if store is not None and not isinstance(store, Store):
        raise ConfigurationError("store must be a Store instance")
    if store is not None and callable(ui) and not isinstance(ui, RemoteUI):
        raise ConfigurationError(
            "a router factory cannot be combined with store; pass a RemoteUI"
        )
    publication_inputs = (
        publication_provider,
        publication_reader,
        publisher_reader,
        decision_reader,
    )
    if (
        any(value is not None for value in publication_inputs)
        and callable(ui)
        and not isinstance(ui, RemoteUI)
    ):
        raise ConfigurationError(
            "a router factory cannot be combined with publication providers; "
            "pass a RemoteUI"
        )
    config.validate()
    if store is None and remote_ui_enabled():
        store_path = _lookup(os.environ, STORE_ENV)
        if store_path is not None:
            try:
                store = Store(store_path)
            except Exception:
                raise ConfigurationError(
                    "the Remote UI store path is invalid or unavailable"
                ) from None
    if isinstance(ui, RemoteUI) and store is not None:
        ui.attach_store(store)
    if isinstance(ui, RemoteUI):
        try:
            if publication_provider is not None:
                ui.attach_publication_provider(publication_provider)
            ui.attach_publication_readers(
                publication_reader=publication_reader,
                publisher_reader=publisher_reader,
                decision_reader=decision_reader,
            )
        except WebUIConfigurationError:
            raise ConfigurationError(
                "publication provider is invalid"
            ) from None
    if ui is None and (store is not None or remote_ui_enabled()):
        ui = build_remote_ui(
            store=store,
            exchange_code=exchange_code,
            transport=transport,
            exchange_transport=exchange_transport,
            oauth_transport=oauth_transport,
            publication_provider=publication_provider,
            publication_reader=publication_reader,
            publisher_reader=publisher_reader,
            decision_reader=decision_reader,
            clock=clock,
            random_bytes=random_bytes,
        )

    app = FastAPI(
        title="Change Harness control plane",
        version="0.1.0.dev0",
        description=(
            "Single-tenant control-plane skeleton: webhook verification, "
            "fail-closed gating, and status publication."
        ),
    )
    app.state.settings = config
    app.state.service = service
    app.state.ui = ui
    app.state.store = store

    counts = {"requests_total": 0, "server_errors_total": 0}
    app.state.metrics = counts

    def store_ready() -> bool:
        return store is None or store.ping()

    @app.middleware("http")
    async def count_requests(request: Any, call_next: Any) -> Any:
        response = await call_next(request)
        counts["requests_total"] += 1
        if response.status_code >= 500:
            counts["server_errors_total"] += 1
        return response

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return dict(_HEALTH_STATUS)

    @app.get("/version")
    async def version() -> dict[str, str]:
        return {
            "name": SERVICE_NAME,
            "version": SERVICE_VERSION,
            "api_version": SERVICE_API_VERSION,
        }

    @app.get("/readyz")
    async def readyz() -> Any:
        if not store_ready():
            return JSONResponse({"status": "not_ready"}, status_code=503)
        return {"status": "ready"}

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Any:
        ready = 1 if store_ready() else 0
        body = "\n".join(
            [
                "# HELP change_harness_http_requests_total Total HTTP requests.",
                "# TYPE change_harness_http_requests_total counter",
                f"change_harness_http_requests_total {counts['requests_total']}",
                "# HELP change_harness_http_server_errors_total 5xx responses.",
                "# TYPE change_harness_http_server_errors_total counter",
                f"change_harness_http_server_errors_total {counts['server_errors_total']}",
                "# HELP change_harness_ready Store-backed readiness.",
                "# TYPE change_harness_ready gauge",
                f"change_harness_ready {ready}",
                "",
            ]
        )
        return PlainTextResponse(body, media_type="text/plain")

    for provider in config.enabled_providers():
        app.add_api_route(
            f"/webhooks/{provider}",
            _webhook_handler(provider, config, service),
            methods=["POST"],
            name=f"{provider}_webhook",
            response_model=None,
        )

    if ui is not None:
        router = ui.router() if isinstance(ui, RemoteUI) else ui()
        app.include_router(router)

    return app


__all__ = [
    "FASTAPI_AVAILABLE",
    "FastAPIUnavailableError",
    "REMOTE_UI_AUDIT_LOG_ENV",
    "REMOTE_UI_ENV",
    "REMOTE_UI_TRUSTED_ORIGINS_ENV",
    "SERVICE_API_VERSION",
    "SERVICE_NAME",
    "SERVICE_VERSION",
    "STORE_ENV",
    "WEBHOOK_PROVIDERS",
    "build_remote_ui",
    "create_app",
    "dispatch_webhook",
    "remote_ui_enabled",
]
