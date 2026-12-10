"""Verification domain: profiles, admission, evidence checks, and permits.

The modules that decide whether a change is admissible moved from the flat
``change_harness`` package into ``change_harness.verification``. This package
imports only lower domains (``evidence``, ``policy``, ``root``) and the standard
library; it never imports ``custody``, the CLI, the local UI, the control-plane
service, FastAPI, or a forge SDK.

The historical ``change_harness.verification`` import path is this package. It
re-exports the verification-profile surface from
:mod:`change_harness.verification.verification`, so existing imports such as
``from change_harness.verification import load_profile`` keep working.
"""

from __future__ import annotations

from .verification import (
    CADENCES,
    CEILINGS,
    NEVER_EXTERNAL,
    RISKS,
    SCHEMA,
    Plan,
    Phase,
    PhaseResult,
    VerificationProfile,
    _RISK_RANK,
    _is_never_external,
    evaluate,
    load_profile,
    plan,
)

__all__ = [
    "CADENCES",
    "_RISK_RANK",
    "_is_never_external",
    "CEILINGS",
    "NEVER_EXTERNAL",
    "RISKS",
    "SCHEMA",
    "Plan",
    "Phase",
    "PhaseResult",
    "VerificationProfile",
    "evaluate",
    "load_profile",
    "plan",
]
