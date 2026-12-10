"""Custody domain: root-approval upload, root policy drafting, and registries.

The modules that carry root-approval documents out of the tree, draft an
adopter's first policy, and verify the seat registry moved from the flat
``change_harness`` package into ``change_harness.custody``. This package may
import ``verification`` and ``root``; it never imports the CLI, the local UI,
the control-plane service, FastAPI, or a forge SDK.
"""

from __future__ import annotations

__all__ = ["registry", "root_approval_upload", "root_policy"]
