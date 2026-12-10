"""Compatibility shim for :mod:`change_harness.evidence.canonical`.

The canonical module moved into the ``evidence`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .evidence.canonical import canonical_bytes, digest

__all__ = ["canonical_bytes", "digest"]
