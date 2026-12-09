"""Compatibility shim: the Remote UI moved to ``control_plane.remote_ui``."""

from __future__ import annotations

from .remote_ui import *  # noqa: F401,F403
from .remote_ui import __all__ as _REMOTE_UI_ALL
from .remote_ui import web as _impl

__all__ = list(_REMOTE_UI_ALL)


def __getattr__(name: str) -> object:
    return getattr(_impl, name)
