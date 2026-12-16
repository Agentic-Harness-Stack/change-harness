"""Compatibility shim for :mod:`change_harness.review.r3_seats`.

The canonical module moved into the ``review`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .review.r3_seats import (
    ASSURANCE_SEAT_COUNTS,
    BINDING_FIELDS,
    DEFAULT_EPOCH,
    DEFAULT_REVIEW_RULES,
    DEFAULT_VERSION,
    DUAL_REVIEW_RULES,
    MINIMUM_SEATS,
    R3SeatsError,
    SEAT_REGISTRY_SCHEMA,
    STANDING_GRANT_SCHEMA,
    build_review_policy,
    build_seat_registry_candidate,
    build_standing_grant_candidate,
    validate_review_policy,
    validate_seat_registry_candidate,
    validate_standing_grant_candidate,
)

__all__ = [
    "ASSURANCE_SEAT_COUNTS",
    "BINDING_FIELDS",
    "DEFAULT_EPOCH",
    "DEFAULT_REVIEW_RULES",
    "DEFAULT_VERSION",
    "DUAL_REVIEW_RULES",
    "MINIMUM_SEATS",
    "R3SeatsError",
    "SEAT_REGISTRY_SCHEMA",
    "STANDING_GRANT_SCHEMA",
    "build_review_policy",
    "build_seat_registry_candidate",
    "build_standing_grant_candidate",
    "validate_review_policy",
    "validate_seat_registry_candidate",
    "validate_standing_grant_candidate",
]
