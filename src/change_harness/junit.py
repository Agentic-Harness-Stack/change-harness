"""Compatibility shim for :mod:`change_harness.evidence.junit`.

The canonical module moved into the ``evidence`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .evidence.junit import (
    ERROR,
    FAILED,
    PASSED,
    SKIPPED,
    JunitError,
    JunitParseError,
    JunitReport,
    JunitValidationError,
    build_junit,
    build_junit_bytes,
    parse_junit,
)

__all__ = [
    "ERROR",
    "FAILED",
    "PASSED",
    "SKIPPED",
    "JunitError",
    "JunitParseError",
    "JunitReport",
    "JunitValidationError",
    "build_junit",
    "build_junit_bytes",
    "parse_junit",
]
