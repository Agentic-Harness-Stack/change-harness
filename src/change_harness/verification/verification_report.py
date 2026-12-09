"""Validate verification reports against the profile, risk, and subject they claim.

The builder lives in ``scripts/verification_report.py`` so it stays passive and
never executes pull-request code.  This module holds the shared profile digest
and the fail-closed validator used by the CLI and by the trusted verifier.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from .signature import CosignVerifier
from .verification import VerificationProfile, plan
from .verify import digest

REPORT_SCHEMA = "change-harness/verification-report/v0.1"
PROFILE_SCHEMA = "change-harness/verification-profile/v0.1"
_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")


def profile_digest(profile: VerificationProfile) -> str:
    """Return a canonical digest of the normalized verification profile.

    The digest is independent of JSON formatting and file order, so a profile
    can be reformatted without invalidating reports while any semantic change
    (phases, cadences, risks, capability, ceiling, externally satisfied phases)
    changes the digest.
    """

    material = {
        "schema": PROFILE_SCHEMA,
        "project": profile.project,
        "phases": {
            name: {
                "command": phase.command,
                "timeout": phase.timeout,
                "junit": phase.junit,
            }
            for name, phase in profile.phases.items()
        },
        "cadences": {name: list(names) for name, names in profile.cadences.items()},
        "risks": {name: list(names) for name, names in profile.risks.items()},
        "capability": dict(profile.capability),
        "autonomy_ceiling": profile.autonomy_ceiling,
        # A profile that newly declares a phase external must produce a
        # different digest, or a report signed under the stricter profile would
        # verify against the looser one.
        "externally_satisfied": list(profile.externally_satisfied),
    }
    return digest(material)


def _dedupe(reasons: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            unique.append(reason)
    return unique


def _names(value: object) -> list[str] | None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return None
    return list(value)


def validate_report(
    report: object,
    *,
    profile: VerificationProfile,
    cadence: str,
    risk: str,
    base: str,
    head: str,
    tree: str,
    artifact_digest: str | None = None,
    require_artifact_digest: bool = False,
) -> list[str]:
    """Return every reason the report is not a valid, bound R1+ verification report.

    An empty list means the report is structurally valid, passed, non-authorizing,
    and bound to the requested profile, cadence, risk, base, head, tree, and
    artifact.  Any malformed or missing field fails closed.
    """

    if not isinstance(report, Mapping):
        return ["verification report must be a JSON object"]

    errors: list[str] = []
    if report.get("schema") != REPORT_SCHEMA:
        errors.append("verification report schema mismatch")

    try:
        planned = plan(profile, cadence, risk)
    except ValueError as exc:
        return [f"verification plan could not be computed: {exc}"]

    if report.get("risk") != risk:
        errors.append("verification report risk mismatch")
    if report.get("cadence") != cadence:
        errors.append("verification report cadence mismatch")
    if report.get("project") != profile.project:
        errors.append("verification report project does not match the profile")
    if report.get("profile") != profile.project:
        errors.append("verification report profile does not match the profile")

    expected_digest = profile_digest(profile)
    if "profile_digest" not in report:
        errors.append("verification report is missing profile_digest")
    elif report.get("profile_digest") != expected_digest:
        errors.append("verification report profile_digest does not match the profile")

    for name, expected in (("base_sha", base), ("head_sha", head), ("tree_sha", tree)):
        if name not in report:
            errors.append(f"verification report is missing {name}")
        elif report.get(name) != expected:
            errors.append(f"verification {name} does not match")

    if planned.blocked:
        errors.append("verification plan is blocked: " + (planned.reason or "unknown reason"))

    if report.get("passed") is not True:
        errors.append("verification report did not pass")
    if report.get("authorizes_merge") is not False:
        errors.append("verification report must not authorize merge")
    if report.get("blocked") is not False:
        errors.append("verification report is blocked")

    for name in ("missing", "failed"):
        value = report.get(name)
        if value is None:
            errors.append(f"verification report is missing {name}")
        elif _names(value) is None:
            errors.append(f"verification report {name} phases are malformed")
        elif value:
            errors.append(f"verification report has {name} phases")

    for phase_name, expected_phases in (
        ("required", planned.required),
        ("selected", planned.selected),
    ):
        value = report.get(phase_name)
        if value is None:
            errors.append(f"verification report is missing {phase_name} phases")
            continue
        names = _names(value)
        if names is None:
            errors.append(f"verification report {phase_name} phases are malformed")
        elif sorted(names) != sorted(expected_phases) or len(set(names)) != len(names):
            errors.append(
                f"verification report {phase_name} phases do not match the profile plan"
            )

    phase_results = report.get("phase_results")
    if not isinstance(phase_results, Mapping):
        errors.append("verification report is missing phase_results")
    else:
        # Only the risk-required phases are merge authority here. Phases the
        # cadence offers but the risk does not require (for example static or
        # docs for a tests-only R1 change) remain separate CI/R0 checks and may
        # be absent or advisory in the report.
        # A phase the profile declares externally satisfied is supplied by a
        # separate required CI job; this report legitimately omits it. The
        # subtraction is the same one evaluate() applies, so the builder and
        # the verifier cannot disagree about the authority set.
        external = set(profile.externally_satisfied)
        for name in planned.required:
            if name in external:
                # Omitted is fine: a separate required CI job supplies it.
                # Reported as failed is not. The same rule as evaluate(): the
                # declaration excuses a missing result, never a red one.
                entry = phase_results.get(name)
                if isinstance(entry, Mapping) and entry.get("passed") is not True:
                    errors.append(
                        f"verification report phase did not pass: {name}"
                    )
                continue
            entry = phase_results.get(name)
            if not isinstance(entry, Mapping):
                errors.append(f"verification report is missing phase result: {name}")
            elif entry.get("passed") is not True:
                errors.append(f"verification report phase did not pass: {name}")

    reported_artifact = report.get("artifact_digest")
    if reported_artifact is not None and (
        not isinstance(reported_artifact, str) or not _SHA256.fullmatch(reported_artifact)
    ):
        errors.append("verification report artifact_digest is invalid")
    if require_artifact_digest and reported_artifact is None:
        errors.append("verification report is missing artifact_digest")
    if artifact_digest is not None and reported_artifact != artifact_digest:
        errors.append("verification report artifact_digest does not match")

    return _dedupe(errors)


def load_report(path: Path | str) -> tuple[dict[str, Any] | None, list[str]]:
    """Load a report without trusting it; malformed or unreadable input fails closed."""

    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, [f"verification report invalid: {exc}"]
    if not isinstance(raw, dict):
        return None, ["verification report must be a JSON object"]
    return raw, []


def verify_report_signature(
    report_path: Path | str,
    *,
    signature_bundle: Path | str | None,
    public_key: Path | str | None,
    public_key_digest: str | None,
    cosign: str = "cosign",
) -> list[str]:
    """Verify a cosign bundle over the exact report bytes; any gap fails closed."""

    if not public_key:
        return ["verification report signature requires a public key"]
    if not public_key_digest:
        return ["verification report signature requires a trusted public key digest"]
    if not signature_bundle:
        return ["verification report signature bundle is missing"]
    verifier = CosignVerifier(
        Path(str(public_key)),
        cosign,
        expected_public_key_digest=public_key_digest,
    )
    result = verifier.verify(Path(str(report_path)), Path(str(signature_bundle)))
    if result.ok:
        return []
    return [f"verification report signature verification failed: {result.detail}"]


__all__ = [
    "PROFILE_SCHEMA",
    "REPORT_SCHEMA",
    "load_report",
    "profile_digest",
    "validate_report",
    "verify_report_signature",
]
