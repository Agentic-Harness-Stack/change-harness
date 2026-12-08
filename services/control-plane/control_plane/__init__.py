"""Change Harness control plane package.

This package currently contains the host-neutral webhook/status foundation:
pure parsers for GitHub, GitLab, and Gerrit plus deterministic request-payload
builders.  Remote UI, durable state, authentication, and outbound host writes
are future work; no server entrypoint is implemented yet.
"""

from __future__ import annotations

from change_harness.host_contract import (
    CHECK_NAME,
    Decision,
    HostEvent,
    body_digest,
    document_digest,
)

from .hosts import (
    GerritHostAdapter,
    GerritWebhookError,
    GitHubHostAdapter,
    GitHubWebhookError,
    GitLabHostAdapter,
    GitLabWebhookError,
    HostAdapter,
    WebhookVerificationError,
)

__version__ = "0.1.0.dev0"

__all__ = [
    "CHECK_NAME",
    "Decision",
    "GerritHostAdapter",
    "GerritWebhookError",
    "GitHubHostAdapter",
    "GitHubWebhookError",
    "GitLabHostAdapter",
    "GitLabWebhookError",
    "HostAdapter",
    "HostEvent",
    "WebhookVerificationError",
    "body_digest",
    "document_digest",
]
