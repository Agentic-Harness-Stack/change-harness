"""Compatibility shim: tenant bindings moved to ``control_plane.tenancy``."""

from __future__ import annotations

from . import tenancy as _impl
from .tenancy import *  # noqa: F401,F403


def __getattr__(name: str) -> object:
    return getattr(_impl, name)
