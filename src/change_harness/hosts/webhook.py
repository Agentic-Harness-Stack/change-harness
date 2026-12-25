"""Webhook authenticity checks shared by the control-plane host adapters.

Only the standard library is used.  Signatures and tokens are compared with
:func:`hmac.compare_digest`; rejected input raises
:class:`WebhookVerificationError`.  Nothing in this module logs, formats, or
returns a secret, and a failed check never includes the expected value.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from collections.abc import Mapping

GITHUB_SIGNATURE_HEADER = "X-Hub-Signature-256"
GITLAB_TOKEN_HEADER = "X-Gitlab-Token"
GERRIT_GATEWAY_TOKEN_HEADER = "X-Change-Harness-Gateway-Token"

_SIGNATURE_ALGORITHM = "sha256"
_HEX_SHA256 = re.compile(r"[0-9a-fA-F]{64}")


class WebhookVerificationError(ValueError):
    """A webhook signature or token is missing, malformed, or wrong."""


def header_value(headers: Mapping[str, str], name: str) -> str | None:
    """Return a header value with case-insensitive lookup.

    Missing headers return ``None`` so the caller can fail closed.  A present
    non-string value is a malformed request rather than an absent header.
    """

    if not isinstance(headers, Mapping):
        raise WebhookVerificationError("webhook headers must be a mapping")
    target = name.casefold()
    for key, value in headers.items():
        if isinstance(key, str) and key.casefold() == target:
            if not isinstance(value, str):
                raise WebhookVerificationError(f"{name} must be a string")
            return value
    return None


def secret_bytes(secret: str | bytes, name: str = "webhook secret") -> bytes:
    """Normalize and validate a shared secret without exposing it."""

    if isinstance(secret, str):
        value = secret.encode("utf-8")
    elif isinstance(secret, (bytes, bytearray, memoryview)):
        value = bytes(secret)
    else:
        raise WebhookVerificationError(f"{name} must be a string or bytes")
    if not value:
        raise WebhookVerificationError(f"{name} must not be empty")
    return value


def verify_github_signature(
    secret: str | bytes, body: bytes, signature: str
) -> None:
    """Verify GitHub's ``X-Hub-Signature-256`` HMAC over the raw body."""

    key = secret_bytes(secret, "GitHub webhook secret")
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise WebhookVerificationError("webhook body must be raw bytes")
    if not isinstance(signature, str):
        raise WebhookVerificationError("GitHub signature must be a string")
    candidate = signature.strip()
    if "=" not in candidate:
        raise WebhookVerificationError(
            "GitHub signature must use the sha256=<hex> form"
        )
    algorithm, _, supplied = candidate.partition("=")
    if algorithm.casefold() != _SIGNATURE_ALGORITHM:
        raise WebhookVerificationError(
            "GitHub signature must use the sha256=<hex> form"
        )
    if _HEX_SHA256.fullmatch(supplied) is None:
        raise WebhookVerificationError("GitHub signature is not a SHA-256 hex digest")
    expected = hmac.new(key, bytes(body), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, supplied.casefold()):
        raise WebhookVerificationError("GitHub signature does not match")


def verify_gitlab_token(secret: str | bytes, token: str) -> None:
    """Verify GitLab's plain ``X-Gitlab-Token`` value in constant time."""

    key = secret_bytes(secret, "GitLab webhook token")
    if not isinstance(token, str):
        raise WebhookVerificationError("GitLab token must be a string")
    if not token:
        raise WebhookVerificationError("GitLab token must not be empty")
    if not hmac.compare_digest(key, token.encode("utf-8")):
        raise WebhookVerificationError("GitLab token does not match")


def verify_gateway_token(secret: str | bytes, token: str) -> None:
    """Verify a trusted ingress gateway token in constant time.

    Gerrit itself does not send a shared-secret header.  A private deployment
    can place an authenticated gateway in front of the push route and have it
    inject ``X-Change-Harness-Gateway-Token``; this check verifies that token
    before any event parsing.  The token never leaves the deployment.
    """

    key = secret_bytes(secret, "Gerrit gateway token")
    if not isinstance(token, str):
        raise WebhookVerificationError("gateway token must be a string")
    if not token:
        raise WebhookVerificationError("gateway token must not be empty")
    if not hmac.compare_digest(key, token.encode("utf-8")):
        raise WebhookVerificationError("gateway token does not match")


__all__ = [
    "GERRIT_GATEWAY_TOKEN_HEADER",
    "GITHUB_SIGNATURE_HEADER",
    "GITLAB_TOKEN_HEADER",
    "WebhookVerificationError",
    "header_value",
    "secret_bytes",
    "verify_gateway_token",
    "verify_github_signature",
    "verify_gitlab_token",
]
