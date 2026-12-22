"""Policy domain: classification, identity, and role routing.

The classifier moved from the historical flat ``change_harness.policy`` module
into :mod:`change_harness.policy.policy`. This package keeps the historical
import path working by re-exporting the classifier's public surface, including
``_matches`` because ``scripts/policy_parity.py`` imports it for the rule-level
parity corpus. ``identity`` and ``roles`` are canonical modules here; the flat
``change_harness.identity`` and ``change_harness.roles`` paths remain
compatibility shims.
"""

from __future__ import annotations

from .policy import (
    BUILTIN_POLICY_DIR,
    C0_PROFILE_ALIASES,
    C0_PROFILES,
    OVERLAY_SCHEMA,
    POLICY_SCHEMA,
    RANK_TO_RISK,
    RISK_LABELS,
    RISK_ORDER,
    RISK_RANK,
    SUPPORTED_SCHEMAS,
    PolicyError,
    _matches,
    classify,
    evaluate_git,
    load_policy,
    normalize_c0_profile,
    normalize_paths,
)

__all__ = [
    "BUILTIN_POLICY_DIR",
    "C0_PROFILE_ALIASES",
    "C0_PROFILES",
    "OVERLAY_SCHEMA",
    "POLICY_SCHEMA",
    "RANK_TO_RISK",
    "RISK_LABELS",
    "RISK_ORDER",
    "RISK_RANK",
    "SUPPORTED_SCHEMAS",
    "PolicyError",
    "_matches",
    "classify",
    "evaluate_git",
    "load_policy",
    "normalize_c0_profile",
    "normalize_paths",
]
