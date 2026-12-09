"""Compatibility shim for :mod:`change_harness.review.merge_queue`.

The canonical module moved into the ``review`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .review.merge_queue import (
    CandidateTreeCheck,
    MergeQueuePort,
    QueueDecision,
    QueueEntry,
    SerialMergeQueue,
    verify_candidate_tree,
)

__all__ = [
    "CandidateTreeCheck",
    "MergeQueuePort",
    "QueueDecision",
    "QueueEntry",
    "SerialMergeQueue",
    "verify_candidate_tree",
]
