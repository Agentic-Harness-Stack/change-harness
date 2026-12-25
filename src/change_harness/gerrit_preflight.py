"""Compatibility shim for :mod:`change_harness.hosts.gerrit_preflight`."""

from __future__ import annotations

from .hosts import gerrit_preflight as _canonical


def __getattr__(name: str) -> object:
    return getattr(_canonical, name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(dir(_canonical)))
