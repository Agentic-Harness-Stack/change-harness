"""Remote UI package for the single-tenant control plane."""

from __future__ import annotations

from . import assets
from .web import *  # noqa: F401,F403
from .web import __all__ as _WEB_ALL

__all__ = [*_WEB_ALL, "assets"]
