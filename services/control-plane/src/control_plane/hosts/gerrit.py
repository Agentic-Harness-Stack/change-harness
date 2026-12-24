"""Compatibility shim for :mod:`change_harness.hosts.gerrit`.

The canonical adapter moved into the core ``change_harness.hosts`` package.
Import that path for new code; this module keeps the historical service import
path working.
"""

from __future__ import annotations

from change_harness.hosts.gerrit import (
    CHANGE_ABANDONED,
    CHANGE_MERGED,
    CHANGE_RESTORED,
    CHECK_NAME,
    CHECK_STATES,
    PATCHSET_CREATED,
    REF_UPDATED,
    REVIEW_TAG,
    SUPPORTED_EVENTS,
    VERIFIED_LABEL,
    GerritHostAdapter,
    GerritObservation,
    GerritWebhookError,
    build_checks_input,
    build_verified_label,
    parse_event,
    parse_observation,
)

__all__ = [
    "CHANGE_ABANDONED",
    "CHANGE_MERGED",
    "CHANGE_RESTORED",
    "CHECK_NAME",
    "CHECK_STATES",
    "GerritHostAdapter",
    "GerritObservation",
    "GerritWebhookError",
    "PATCHSET_CREATED",
    "REF_UPDATED",
    "REVIEW_TAG",
    "SUPPORTED_EVENTS",
    "VERIFIED_LABEL",
    "build_checks_input",
    "build_verified_label",
    "parse_event",
    "parse_observation",
]
