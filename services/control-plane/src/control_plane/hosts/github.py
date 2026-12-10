"""Compatibility shim for :mod:`change_harness.hosts.github`.

The canonical adapter moved into the core ``change_harness.hosts`` package.
Import that path for new code; this module keeps the historical service import
path working.
"""

from __future__ import annotations

from change_harness.hosts.github import (
    CHECK_RUN_NAME,
    GITHUB_EVENT_HEADER,
    MERGE_GROUP_EVENT,
    PULL_REQUEST_EVENT,
    GitHubHostAdapter,
    GitHubWebhookError,
    build_check_run,
    parse_event,
)

__all__ = [
    "CHECK_RUN_NAME",
    "GITHUB_EVENT_HEADER",
    "MERGE_GROUP_EVENT",
    "PULL_REQUEST_EVENT",
    "GitHubHostAdapter",
    "GitHubWebhookError",
    "build_check_run",
    "parse_event",
]
