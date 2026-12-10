"""Review domain: seats, quorum policy, R3 provisioning, and merge queue.

This package owns the modules that describe and operate the review half of a
change: reviewer configuration and execution, review policy, the advisory
self-review check, the offline R3 readiness/provisioning kit, and the
provider-neutral serial merge queue. Admission remains in ``admission`` and
``verify``; nothing here decides a verdict or merges a change.
"""

from __future__ import annotations

from . import (
    merge_queue,
    r3,
    r3_provision,
    r3_seats,
    review_policy,
    reviewer_config,
    reviewer_onboarding,
    reviewers,
    self_review,
)

__all__ = [
    "merge_queue",
    "r3",
    "r3_provision",
    "r3_seats",
    "review_policy",
    "reviewer_config",
    "reviewer_onboarding",
    "reviewers",
    "self_review",
]
