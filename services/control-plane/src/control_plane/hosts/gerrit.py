"""Compatibility shim for :mod:`change_harness.hosts.gerrit`.

The canonical adapter moved into the core ``change_harness.hosts`` package.
Import that path for new code; this module keeps the historical service import
path working.
"""

from __future__ import annotations

from change_harness.hosts.gerrit import (
    CHECK_NAME,
    PATCHSET_CREATED,
    REVIEW_TAG,
    VERIFIED_LABEL,
    GerritHostAdapter,
    GerritWebhookError,
    build_verified_label,
    parse_event,
)

__all__ = [
    "CHECK_NAME",
    "GerritHostAdapter",
    "GerritWebhookError",
    "PATCHSET_CREATED",
    "REVIEW_TAG",
    "VERIFIED_LABEL",
    "build_verified_label",
    "parse_event",
]
