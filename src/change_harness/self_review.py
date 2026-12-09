"""Compatibility shim for :mod:`change_harness.review.self_review`.

The canonical module moved into the ``review`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .review.self_review import (
    AgentEmailMap,
    Finding,
    SelfReviewReport,
    check_self_review,
    load_agent_email_map,
)

__all__ = [
    "AgentEmailMap",
    "Finding",
    "SelfReviewReport",
    "check_self_review",
    "load_agent_email_map",
]
