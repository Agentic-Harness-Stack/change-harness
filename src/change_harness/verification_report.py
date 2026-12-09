"""Compatibility shim for :mod:`change_harness.verification.verification_report`.

The canonical module moved into the ``verification`` domain package. Import that
path for new code; this module keeps the historical import path working,
including private helpers other modules historically imported.
"""

from __future__ import annotations

from .verification import verification_report as _canonical


def __getattr__(name: str) -> object:
    return getattr(_canonical, name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(dir(_canonical)))
