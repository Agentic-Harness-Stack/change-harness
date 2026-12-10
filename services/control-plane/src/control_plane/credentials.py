"""Compatibility shim: credentials moved to ``control_plane.signer_client``.

The control plane no longer contains an App-key signer. Importing
``GitHubAppCredentials`` from this shim fails with a fixed, key-free error so an
old deployment cannot silently start signing in-process again.
"""

from __future__ import annotations

from .signer_client import (
    DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS,
    CredentialError,
    InstallationTokenProvider,
    SignerClient,
    SignerClientError,
    SignerToken,
    TokenSource,
    Transport,
    UrllibTransport,
)


class GitHubAppCredentials:
    """Removed: App-key signing belongs to ``services/signer``."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        raise CredentialError(
            "App-key signing is not available in the control plane; "
            "use the signer service and a short-lived installation token"
        )


__all__ = [
    "CredentialError",
    "DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS",
    "GitHubAppCredentials",
    "InstallationTokenProvider",
    "SignerClient",
    "SignerClientError",
    "SignerToken",
    "TokenSource",
    "Transport",
    "UrllibTransport",
]
