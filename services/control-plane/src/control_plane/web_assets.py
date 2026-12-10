"""Compatibility shim: static UI assets moved to ``control_plane.remote_ui``."""

from __future__ import annotations

from .remote_ui import assets as _impl
from .remote_ui.assets import *  # noqa: F401,F403


def __getattr__(name: str) -> object:
    return getattr(_impl, name)
