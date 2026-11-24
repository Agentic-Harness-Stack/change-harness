"""Structural verification for Change Harness evidence and permits."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_QUORUM_RISKS = frozenset({"R1", "R2", "R3"})


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


_LEGACY_AUTHORITY_SET_HASH = digest({"seats": ["author", "reviewer", "verifier"]})


def _risk_class(bundle: dict[str, Any], permit: dict[str, Any]) -> str:
    policy = bundle.get("policy")
    risk = policy.get("risk_class") if isinstance(policy, dict) else None
    if not risk:
        risk = permit.get("risk_class")
    return risk.strip().upper() if isinstance(risk, str) else ""


def _admission_records_authority(admission: dict[str, Any]) -> bool:
    """Whether the admission claims authority that must be hash-bound.

    An ``ok`` admission on a quorum risk implies an accepted quorum. Explicit
    accepted-principal/quorum fields are also honored for other producers.
    """

    if admission.get("ok") is True:
        return True
    return any(
        admission.get(key)
        for key in ("accepted_principals", "accepted_attestations", "quorum")
    )


def _admission_gate_authority(admission: dict[str, Any]) -> bool:
    """Whether an admission record carries real gate authority.

    Shadow records have an empty (or legacy placeholder) authority hash and do
    not prove a passed verification, so they can never satisfy this predicate
    for a non-R0 change.
    """

    authority = admission.get("authority_set_hash", "")
    return (
        isinstance(authority, str)
        and bool(authority)
        and authority != _LEGACY_AUTHORITY_SET_HASH
        and admission.get("verification_passed") is True
    )


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def verify_documents(
    bundle: dict[str, Any],
    permit: dict[str, Any],
    now: datetime | None = None,
) -> list[str]:
    errors: list[str] = []
    current = now or datetime.now(UTC)

    if bundle.get("schema") != "change-harness/evidence-bundle/v0.1":
        errors.append("bundle schema is not evidence-bundle/v0.1")
    if permit.get("schema") != "change-harness/merge-permit/v0.1":
        errors.append("permit schema is not merge-permit/v0.1")
    if bundle.get("verdict") != "PASS":
        errors.append("bundle verdict is not PASS")
    if bundle.get("gate_verdict", {}).get("verdict") != "PASS":
        errors.append("gate verdict is not PASS")

    subject = bundle.get("subject", {})
    tests = bundle.get("tests", {})
    if bundle.get("repo") != permit.get("repo"):
        errors.append("bundle repo does not match permit")
    if bundle.get("change_id") != permit.get("change_id"):
        errors.append("bundle change_id does not match permit")
    if subject.get("base_sha") != permit.get("base_sha"):
        errors.append("bundle base_sha does not match permit")
    if subject.get("head_sha") != permit.get("head_sha"):
        errors.append("bundle head_sha does not match permit")
    if subject.get("tree_sha") != permit.get("head_tree_sha"):
        errors.append("bundle tree_sha does not match permit")
    if bundle.get("contract_digest") != permit.get("contract_digest"):
        errors.append("bundle contract_digest does not match permit")
    if bundle.get("policy", {}).get("bundle_digest") != permit.get("policy_digest"):
        errors.append("bundle policy digest does not match permit")
    if bundle.get("policy", {}).get("risk_class") != permit.get("risk_class"):
        errors.append("bundle risk_class does not match permit")
    if bundle.get("ci_oidc") != permit.get("ci_oidc"):
        errors.append("bundle CI OIDC does not match permit")
    if bundle.get("test_set_digest") and bundle.get("test_set_digest") != permit.get("test_set_digest"):
        errors.append("bundle test_set_digest does not match permit")
    if bundle.get("verification"):
        verification = bundle["verification"]
        if not permit.get("verification_digest"):
            errors.append("permit has no verification_digest")
        if not permit.get("artifact_digest"):
            errors.append("permit has no artifact_digest")
        if verification.get("report_digest") != permit.get("verification_digest"):
            errors.append("bundle verification digest does not match permit")
        if verification.get("artifact_digest") != permit.get("artifact_digest"):
            errors.append("bundle artifact digest does not match permit")
    bundle_admission = bundle.get("admission")
    if bundle_admission is not None:
        if not isinstance(bundle_admission, dict):
            errors.append("bundle admission is not an object")
        else:
            if bundle_admission.get("ok") is not True:
                errors.append("bundle admission did not pass")
            if not permit.get("admission_digest"):
                errors.append("permit has no admission_digest")
            elif permit.get("admission_digest") != digest(bundle_admission):
                errors.append("bundle admission digest does not match permit")
            if permit.get("admission_ok") is not True:
                errors.append("permit admission_ok is not true")
            admission_authority = bundle_admission.get("authority_set_hash", "")
            if not isinstance(admission_authority, str):
                errors.append("bundle admission authority_set_hash is not a string")
            elif admission_authority:
                if _SHA256_RE.fullmatch(admission_authority) is None:
                    errors.append(
                        "bundle admission authority_set_hash is not "
                        "sha256:<64 lowercase hex>"
                    )
                else:
                    permit_authority = permit.get("authority_set_hash")
                    if not permit_authority:
                        errors.append("permit has no authority_set_hash")
                    elif permit_authority != admission_authority:
                        errors.append(
                            "bundle admission authority_set_hash does not "
                            "match permit"
                        )
    risk_class = _risk_class(bundle, permit)
    if risk_class in _QUORUM_RISKS:
        if bundle_admission is None:
            errors.append(f"{risk_class} change requires an admission object")
        elif isinstance(bundle_admission, dict):
            if bundle_admission.get("verification_passed") is not True:
                errors.append("bundle admission verification did not pass")
            if bundle_admission.get("ok") is True and not _admission_gate_authority(
                bundle_admission
            ):
                errors.append(
                    f"{risk_class} change requires a gate admission, not a "
                    "shadow admission"
                )
            if _admission_records_authority(bundle_admission):
                admission_authority = bundle_admission.get(
                    "authority_set_hash", ""
                )
                if isinstance(admission_authority, str):
                    if not admission_authority:
                        errors.append(
                            f"{risk_class} change requires a non-empty "
                            "admission authority_set_hash"
                        )
                    elif admission_authority == _LEGACY_AUTHORITY_SET_HASH:
                        errors.append(
                            f"{risk_class} change admission authority_set_hash "
                            "is the legacy placeholder"
                        )
    if permit.get("phase") != "consumption":
        errors.append("permit phase is not consumption")
    if permit.get("risk_class") == "C0":
        errors.append("C0 change requires root approval")
    if permit.get("evidence_bundle_digest") != digest(bundle):
        errors.append("permit evidence_bundle_digest does not match bundle")
    ci_oidc = bundle.get("ci_oidc", {})
    if ci_oidc.get("verified") is not True:
        errors.append("CI OIDC is not verified")
    else:
        if ci_oidc.get("issuer") != "https://token.actions.githubusercontent.com":
            errors.append("CI OIDC issuer is not GitHub Actions")
        if ci_oidc.get("repository") != bundle.get("repo"):
            errors.append("CI OIDC repository does not match bundle repo")
        if ci_oidc.get("event_name") != "workflow_run":
            errors.append("CI OIDC event is not workflow_run")
        if ci_oidc.get("ref") != "refs/heads/main":
            errors.append("CI OIDC ref is not the protected main ref")
        expected_workflow = f"{bundle.get('repo')}/.github/workflows/verdict.yml@refs/heads/main"
        if ci_oidc.get("workflow_ref") != expected_workflow:
            errors.append("CI OIDC workflow is not the main verdict workflow")

    if tests.get("ran_on_head") is not True:
        errors.append("tests did not run on the exact head")
    if tests.get("trusted_test_set") is not True:
        errors.append("tests are not from a trusted test set")
    if tests.get("failed") != 0:
        errors.append("tests report failures")
    if tests.get("skipped", 0) != 0:
        errors.append("tests report skipped cases")
    if not tests.get("collected"):
        errors.append("tests collected zero cases")
    total = tests.get("passed", 0) + tests.get("failed", 0) + tests.get("skipped", 0)
    if total != tests.get("collected"):
        errors.append("test counts are inconsistent")
    if tests.get("test_files_changed") is True:
        errors.append("test files changed in a behavior-bearing change")

    expires_at = permit.get("expires_at")
    if not expires_at:
        errors.append("permit has no expiry")
    else:
        try:
            if _parse_time(expires_at) <= current:
                errors.append("permit is expired")
        except ValueError:
            errors.append("permit expiry is not a valid timestamp")

    if not permit.get("result_tree_sha"):
        errors.append("permit has no result_tree_sha")
    if permit.get("phase") not in {"admission", "consumption"}:
        errors.append("permit phase is invalid")

    return errors


def verify_files(
    bundle_path: Path,
    permit_path: Path,
    now: datetime | None = None,
) -> list[str]:
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    permit = json.loads(permit_path.read_text(encoding="utf-8"))
    return verify_documents(bundle, permit, now=now)
