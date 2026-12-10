"""Compatibility shim: persistence moved to ``control_plane.persistence``."""

from __future__ import annotations

from .persistence import store as _impl
from .persistence.store import *  # noqa: F401,F403


def __getattr__(name: str) -> object:
    return getattr(_impl, name)
