"""Compatibility shim for :mod:`change_harness.hosts.gitlab`.

The canonical adapter moved into the core ``change_harness.hosts`` package.
Import that path for new code; this module keeps the historical service import
path working.
"""

from __future__ import annotations

from change_harness.hosts.gitlab import (
    COMMIT_STATUS_NAME,
    GITLAB_EVENT_HEADER,
    MERGE_REQUEST_KIND,
    GitLabHostAdapter,
    GitLabWebhookError,
    build_commit_status,
    parse_event,
)

__all__ = [
    "COMMIT_STATUS_NAME",
    "GITLAB_EVENT_HEADER",
    "MERGE_REQUEST_KIND",
    "GitLabHostAdapter",
    "GitLabWebhookError",
    "build_commit_status",
    "parse_event",
]
