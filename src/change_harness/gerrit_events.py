"""Compatibility shim for :mod:`change_harness.hosts.gerrit_events`."""

from __future__ import annotations

from .hosts import gerrit_events as _canonical


def __getattr__(name: str) -> object:
    return getattr(_canonical, name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(dir(_canonical)))
