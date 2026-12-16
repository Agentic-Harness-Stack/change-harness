"""Compatibility shim for :mod:`change_harness.review.review_policy`.

The canonical module moved into the ``review`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .review.review_policy import (
    ASSURANCE_LEVELS,
    ASSURANCE_SEAT_COUNTS,
    DIMENSIONS,
    SCHEMA,
    ReviewPolicy,
    ReviewPolicyError,
    ReviewRule,
    load_policy,
    parse_policy,
)

__all__ = [
    "ASSURANCE_LEVELS",
    "ASSURANCE_SEAT_COUNTS",
    "DIMENSIONS",
    "SCHEMA",
    "ReviewPolicy",
    "ReviewPolicyError",
    "ReviewRule",
    "load_policy",
    "parse_policy",
]
