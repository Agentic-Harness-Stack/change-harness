"""Compatibility shim for :mod:`change_harness.evidence.test_manifest`.

The canonical module moved into the ``evidence`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .evidence.test_manifest import (
    MANIFEST_SCHEMA,
    ManifestError,
    TestManifest,
    build_manifest,
    manifest_digest,
    missing_expected,
    unexpected_ids,
)

__all__ = [
    "MANIFEST_SCHEMA",
    "ManifestError",
    "TestManifest",
    "build_manifest",
    "manifest_digest",
    "missing_expected",
    "unexpected_ids",
]
