"""Signer client boundary: short-lived installation tokens only, no App key."""

from __future__ import annotations

from .client import (
    DEFAULT_SIGNER_TIMEOUT_SECONDS,
    DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS,
    SIGNER_TOKEN_PATH,
    SignerClient,
    SignerClientError,
    SignerToken,
    Transport,
    UrllibTransport,
)
from .credentials import (
    CredentialError,
    InstallationTokenProvider,
    TokenSource,
)

__all__ = [
    "CredentialError",
    "DEFAULT_SIGNER_TIMEOUT_SECONDS",
    "DEFAULT_TOKEN_SAFETY_MARGIN_SECONDS",
    "InstallationTokenProvider",
    "SIGNER_TOKEN_PATH",
    "SignerClient",
    "SignerClientError",
    "SignerToken",
    "TokenSource",
    "Transport",
    "UrllibTransport",
]
