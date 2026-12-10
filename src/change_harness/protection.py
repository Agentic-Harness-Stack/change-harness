"""Compatibility shim for :mod:`change_harness.cli.protection`.

The canonical module moved into the ``cli`` domain package. Import that path
for new code; this module keeps the historical import path working, including
private helpers other modules historically imported.
"""

from __future__ import annotations

from .cli import protection as _canonical


def __getattr__(name: str) -> object:
    return getattr(_canonical, name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(dir(_canonical)))
