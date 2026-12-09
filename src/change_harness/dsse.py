"""Compatibility shim for :mod:`change_harness.evidence.dsse`.

The canonical module moved into the ``evidence`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .evidence.dsse import (
    PAYLOAD_TYPE,
    create_envelope,
    envelope_digest,
    envelope_statement,
    pae,
    verify_envelope,
)

__all__ = [
    "PAYLOAD_TYPE",
    "create_envelope",
    "envelope_digest",
    "envelope_statement",
    "pae",
    "verify_envelope",
]
