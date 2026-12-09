"""Change Harness control plane package.

This package contains the provider-neutral webhook/status foundation plus the
service-authority boundaries: ``api``, ``remote_ui``, ``auth``, ``tenancy``,
``audit``, ``webhooks``, ``persistence``, ``signer_client``, and
``publication_requests``. App-key signing lives in the separate
``change-harness-signer`` distribution; this package holds no App private key.
"""

from __future__ import annotations

from change_harness.host_contract import (
    CHECK_NAME,
    Decision,
    HostEvent,
    body_digest,
    document_digest,
)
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

from .settings import ConfigurationError, Settings
from .webhooks import dispatch_webhook

__version__ = "0.1.0.dev0"

__all__ = [
    "CHECK_NAME",
    "ConfigurationError",
    "Decision",
    "GerritHostAdapter",
    "GerritWebhookError",
    "GitHubHostAdapter",
    "GitHubWebhookError",
    "GitLabHostAdapter",
    "GitLabWebhookError",
    "HostAdapter",
    "HostEvent",
    "Settings",
    "WebhookVerificationError",
    "body_digest",
    "dispatch_webhook",
    "document_digest",
]
