"""Pure evidence domain: packet models and canonical encodings.

This package owns the evidence primitives that verification consumes:
artifact manifests, DSSE envelopes, in-toto statements, JUnit reports, test
manifests, and the canonical JSON bytes/digest form. Modules here are pure:
they use the standard library only and never import verification, custody, CLI,
host, or gate authority.
"""

from __future__ import annotations

from . import artifact, canonical, dsse, intoto, junit, test_manifest

__all__ = ["artifact", "canonical", "dsse", "intoto", "junit", "test_manifest"]
