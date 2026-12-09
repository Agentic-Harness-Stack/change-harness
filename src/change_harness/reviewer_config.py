"""Compatibility shim for :mod:`change_harness.review.reviewer_config`.

The canonical module moved into the ``review`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .review.reviewer_config import (
    INDEPENDENCE_DIMENSIONS,
    Reviewer,
    ReviewerConfig,
    ReviewerConfigError,
    ReviewersConfig,
    ReviewerSpec,
    load_reviewer_config,
    load_reviewers_config,
)

__all__ = [
    "INDEPENDENCE_DIMENSIONS",
    "Reviewer",
    "ReviewerConfig",
    "ReviewerConfigError",
    "ReviewersConfig",
    "ReviewerSpec",
    "load_reviewer_config",
    "load_reviewers_config",
]
