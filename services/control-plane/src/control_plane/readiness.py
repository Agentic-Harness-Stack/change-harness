"""Readiness validation for the environment-configured Remote UI.

The check is pure: OAuth and tenant settings validate through their own
dataclasses, and the store path is only shape-checked.  It never opens SQLite,
creates a directory or file, or calls GitHub.  The server still opens the store
and binds the OAuth transport at startup.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from .auth import GitHubOAuthConfig
from .persistence.store import validate_store_path
from .settings import ConfigurationError, STORE_ENV, remote_ui_enabled
from .tenancy import TenantBinding


def _store_path(environ: Mapping[str, str]) -> str | None:
    for name in STORE_ENV:
        value = environ.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def remote_ui_readiness(
    environ: Mapping[str, str] | None = None,
) -> dict[str, bool]:
    """Validate the Remote UI environment without network or filesystem writes.

    Returns ``{"enabled": False}`` when the deployment did not enable the UI.
    A missing or malformed OAuth, tenant, or store setting raises
    :class:`ConfigurationError` with a fixed message that carries no value.
    """

    env = os.environ if environ is None else environ
    if not remote_ui_enabled(env):
        return {"enabled": False}
    try:
        GitHubOAuthConfig.from_env(env)
        TenantBinding.from_env(env)
    except Exception:
        raise ConfigurationError(
            "Remote UI is enabled but its OAuth/tenant configuration is "
            "incomplete or invalid"
        ) from None
    store_path = _store_path(env)
    if store_path is None:
        raise ConfigurationError(
            "Remote UI is enabled but no store is configured; set "
            "CHANGE_HARNESS_STORE"
        )
    try:
        validate_store_path(store_path)
    except Exception:
        raise ConfigurationError(
            "the Remote UI store path is invalid or unavailable"
        ) from None
    return {"enabled": True, "oauth": True, "tenant": True, "store": True}


__all__ = ["remote_ui_readiness"]
