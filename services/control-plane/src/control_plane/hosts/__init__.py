"""Compatibility shims for the host adapters now in ``change_harness.hosts``.

The pure adapters moved into the core ``change_harness.hosts`` package. Import
that path for new code; this package keeps the historical service import paths
working. Webhook dispatch, settings, and outbound clients stay in the service.
"""

from __future__ import annotations

from change_harness.hosts import (
    GerritHostAdapter,
    GerritWebhookError,
    GitHubHostAdapter,
    GitHubWebhookError,
    GitLabHostAdapter,
    GitLabWebhookError,
    HostAdapter,
    WebhookVerificationError,
)

from . import gerrit, github, gitlab, webhook

__all__ = [
    "GerritHostAdapter",
    "GerritWebhookError",
    "GitHubHostAdapter",
    "GitHubWebhookError",
    "GitLabHostAdapter",
    "GitLabWebhookError",
    "HostAdapter",
    "WebhookVerificationError",
    "gerrit",
    "github",
    "gitlab",
    "webhook",
]
