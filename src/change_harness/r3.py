"""Compatibility shim for :mod:`change_harness.review.r3`.

The canonical module moved into the ``review`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .review.r3 import (
    HIDDEN_EVIDENCE_FILE,
    HIDDEN_SCHEMA,
    SCHEMA,
    VERIFICATION_FILE,
    VERIFICATION_PROVIDERS,
    VERIFICATION_SCHEMA,
    preflight,
)

__all__ = [
    "HIDDEN_EVIDENCE_FILE",
    "HIDDEN_SCHEMA",
    "SCHEMA",
    "VERIFICATION_FILE",
    "VERIFICATION_PROVIDERS",
    "VERIFICATION_SCHEMA",
    "preflight",
]
