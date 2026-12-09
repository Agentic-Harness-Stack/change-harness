"""Local repository console for Change Harness.

The console is a client of the same local modules the CLI uses: ``onboard`` for
the setup plan, ``doctor`` for readiness, ``protection`` for the observation
snapshot, and ``audit.observe_repo`` for read-only risk classification. It never
reads a GitHub token, never creates Apps/secrets/root, and never authorizes a
merge. The only repository write is an explicitly previewed local scaffold; the
HTTP API is versioned so the same documents can later be served by an optional
read-only control plane.
"""

from .server import create_server, serve

__all__ = ["create_server", "serve"]
