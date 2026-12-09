"""Compatibility shim for :mod:`change_harness.hosts.webhook`.

The canonical verification helpers moved into the core ``change_harness.hosts``
package. Import that path for new code; this module keeps the historical
service import path working.
"""

from __future__ import annotations

from change_harness.hosts.webhook import (
    GITHUB_SIGNATURE_HEADER,
    GITLAB_TOKEN_HEADER,
    WebhookVerificationError,
    header_value,
    secret_bytes,
    verify_github_signature,
    verify_gitlab_token,
)

__all__ = [
    "GITHUB_SIGNATURE_HEADER",
    "GITLAB_TOKEN_HEADER",
    "WebhookVerificationError",
    "header_value",
    "secret_bytes",
    "verify_github_signature",
    "verify_gitlab_token",
]
