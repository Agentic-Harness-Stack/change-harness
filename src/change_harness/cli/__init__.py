"""Compatibility surface for the :mod:`change_harness.cli` package.

The command implementation moved from the historical flat
``change_harness.cli`` module into :mod:`change_harness.cli.main`. This package
initializer keeps the historical import path working: ``change_harness.cli:main``
(the console script and ``python -m change_harness.cli``) resolves here, and
every other historical module attribute is forwarded to the canonical module.
"""

from __future__ import annotations

from importlib import import_module

from .main import build_parser, main

__all__ = ["build_parser", "main"]


def _canonical() -> object:
    return import_module(f"{__name__}.main")


def __getattr__(name: str) -> object:
    return getattr(_canonical(), name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(dir(_canonical())))
