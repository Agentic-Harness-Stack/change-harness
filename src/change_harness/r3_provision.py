"""Compatibility shim for :mod:`change_harness.review.r3_provision`.

The canonical module moved into the ``review`` domain package. Import that
path for new code; this module keeps the historical import path working.
"""

from __future__ import annotations

from .review.r3_provision import (
    DEFAULT_VERIFICATION,
    KIT_FILES,
    KIT_SCHEMA,
    PREVIEW_SCHEMA,
    REVIEW_POLICY_FILE,
    SEAT_REGISTRY_FILE,
    STANDING_GRANT_FILE,
    VERIFICATION_FILE,
    VERIFICATION_PROVIDERS,
    VERIFICATION_SCHEMA,
    WRITE_SCHEMA,
    ProvisionError,
    R3ProvisionError,
    build_kit,
    build_verification_provider,
    preview_kit,
    validate_kit,
    validate_verification_provider,
    write_kit,
)

__all__ = [
    "DEFAULT_VERIFICATION",
    "KIT_FILES",
    "KIT_SCHEMA",
    "PREVIEW_SCHEMA",
    "REVIEW_POLICY_FILE",
    "SEAT_REGISTRY_FILE",
    "STANDING_GRANT_FILE",
    "VERIFICATION_FILE",
    "VERIFICATION_PROVIDERS",
    "VERIFICATION_SCHEMA",
    "WRITE_SCHEMA",
    "ProvisionError",
    "R3ProvisionError",
    "build_kit",
    "build_verification_provider",
    "preview_kit",
    "validate_kit",
    "validate_verification_provider",
    "write_kit",
]
