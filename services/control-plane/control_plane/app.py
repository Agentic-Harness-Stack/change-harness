"""FastAPI server skeleton for the single-tenant control plane.

The skeleton exposes only ``GET /healthz`` and the three webhook receivers.
Handlers read the raw request bytes for signature verification and dispatch
through :func:`control_plane.webhooks.dispatch_webhook`; they never call a host
API, create a check/status/label, merge, or log secrets or request bodies.

FastAPI is optional.  Importing this module always succeeds; ``create_app``
raises :class:`FastAPIUnavailableError` when the ``server`` extra is missing so
the pure dispatch tests can run against the standard library alone.
"""

from __future__ import annotations

from typing import Any

from .settings import ConfigurationError, Settings
from .webhooks import dispatch_webhook

try:
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse
except ImportError:
    FastAPI = None  # type: ignore[assignment,misc]
    Request = None  # type: ignore[assignment,misc]
    JSONResponse = None  # type: ignore[assignment,misc]
    FASTAPI_AVAILABLE = False
else:
    FASTAPI_AVAILABLE = True

WEBHOOK_PROVIDERS = ("github", "gitlab", "gerrit")
_HEALTH_STATUS = {"status": "ok"}
_ERROR_STATUS = {
    "configuration_error": 500,
    "internal_error": 500,
    "unsupported_provider": 404,
}


class FastAPIUnavailableError(RuntimeError):
    """FastAPI is not installed, so no application can be created."""


def _error_status(result: dict[str, Any]) -> int:
    error = result.get("error")
    code = error.get("code") if isinstance(error, dict) else None
    return _ERROR_STATUS.get(code, 400)


def _webhook_handler(provider: str, settings: Settings) -> Any:
    async def handler(request: Request) -> JSONResponse:
        result = dispatch_webhook(
            provider,
            dict(request.headers),
            await request.body(),
            settings,
        )
        return JSONResponse(
            result,
            status_code=200 if result.get("ok") else _error_status(result),
        )

    handler.__name__ = f"{provider}_webhook"
    handler.__doc__ = f"Receive and verify a {provider} webhook."
    return handler


def create_app(settings: Settings | None = None) -> Any:
    """Build the FastAPI application with explicit, validated settings."""

    if not FASTAPI_AVAILABLE:
        raise FastAPIUnavailableError(
            "FastAPI is not installed; install "
            "change-harness-control-plane[server]"
        )
    config = Settings.from_env() if settings is None else settings
    if not isinstance(config, Settings):
        raise ConfigurationError("settings must be a Settings instance")
    config.validate()

    app = FastAPI(
        title="Change Harness control plane",
        version="0.1.0.dev0",
        description=(
            "Single-tenant, offline control-plane skeleton: webhook "
            "verification and status payloads only."
        ),
    )
    app.state.settings = config

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return dict(_HEALTH_STATUS)

    for provider in WEBHOOK_PROVIDERS:
        app.add_api_route(
            f"/webhooks/{provider}",
            _webhook_handler(provider, config),
            methods=["POST"],
            name=f"{provider}_webhook",
            response_model=None,
        )

    return app


__all__ = [
    "FASTAPI_AVAILABLE",
    "FastAPIUnavailableError",
    "WEBHOOK_PROVIDERS",
    "create_app",
    "dispatch_webhook",
]
