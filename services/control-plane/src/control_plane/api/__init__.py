"""Versioned API surface for the control-plane service."""

from __future__ import annotations

from .app import *  # noqa: F401,F403
from .app import SERVICE_API_VERSION, SERVICE_NAME, SERVICE_VERSION
from .app import __all__ as _APP_ALL

__all__ = [
    *_APP_ALL,
    "SERVICE_API_VERSION",
    "SERVICE_NAME",
    "SERVICE_VERSION",
]
