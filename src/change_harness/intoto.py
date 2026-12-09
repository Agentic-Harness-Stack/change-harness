"""Compatibility shim for :mod:`change_harness.evidence.intoto`.

The canonical module moved into the ``evidence`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .evidence.intoto import (
    BUNDLE_SCHEMA,
    PREDICATE_TYPE,
    STATEMENT_TYPE,
    canonical_statement,
    statement_digest,
    to_statement,
)

__all__ = [
    "BUNDLE_SCHEMA",
    "PREDICATE_TYPE",
    "STATEMENT_TYPE",
    "canonical_statement",
    "statement_digest",
    "to_statement",
]
