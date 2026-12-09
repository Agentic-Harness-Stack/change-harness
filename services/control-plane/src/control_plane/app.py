"""Compatibility shim: the service API moved to ``control_plane.api``."""

from __future__ import annotations

from .api import *  # noqa: F401,F403
from .api import __all__ as _API_ALL
from .api import app as _impl

__all__ = list(_API_ALL)


def __getattr__(name: str) -> object:
    return getattr(_impl, name)
