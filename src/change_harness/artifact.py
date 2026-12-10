"""Compatibility shim for :mod:`change_harness.evidence.artifact`.

The canonical module moved into the ``evidence`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .evidence.artifact import (
    SCHEMA,
    Artifact,
    ArtifactManifest,
    collect_artifacts,
    write_manifest,
)

__all__ = [
    "SCHEMA",
    "Artifact",
    "ArtifactManifest",
    "collect_artifacts",
    "write_manifest",
]
