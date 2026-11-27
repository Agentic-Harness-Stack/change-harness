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


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _quorum_principal_errors(
    risk_class: str,
    accepted: object,
    required: object,
    *,
    source: str,
) -> list[str]:
    """Validate the durable quorum summary: distinct principals and seats."""

    errors: list[str] = []
    if (
        not isinstance(accepted, list)
        or not accepted
        or not all(isinstance(item, str) and item.strip() for item in accepted)
    ):
        errors.append(f"{risk_class} change {source} has no accepted principals")
        return errors
    unique = set(accepted)
    if len(unique) != len(accepted):
        errors.append(
            f"{risk_class} change {source} has duplicate accepted principals"
        )
    if (
        isinstance(required, bool)
        or not isinstance(required, int)
        or required < 1
    ):
        errors.append(f"{risk_class} change {source} has no positive required_seats")
    elif len(unique) < required:
        errors.append(
            f"{risk_class} change {source} accepted {len(unique)} principals "
            f"for {required} required seats"
        )
    return errors


def admission_quorum_errors(
    quorum: object,
    *,
    risk_class: str,
    admission: dict[str, Any] | None = None,
    permit: dict[str, Any] | None = None,
) -> list[str]:
    """Validate a bound ``admission_quorum`` summary.

    ``permit`` is optional so the permit issuer can validate the quorum record
    before it builds the permit that binds its digest.
    """

    if not isinstance(quorum, dict):
        return [f"{risk_class} change admission_quorum is not an object"]
    errors: list[str] = []
    for name in (
        "verdict_digest",
        "authority_set_hash",
        "attestation_set_digest",
        "registry_digest",
    ):
        if not _is_sha256(quorum.get(name)):
            errors.append(
                f"{risk_class} change admission_quorum {name} is not "
                "sha256:<64 lowercase hex>"
            )

    authority = quorum.get("authority_set_hash")
    if isinstance(authority, str):
        if not authority:
            errors.append(
                f"{risk_class} change admission_quorum authority_set_hash is empty"
            )
        elif authority == _LEGACY_AUTHORITY_SET_HASH:
            errors.append(
                f"{risk_class} change admission_quorum authority_set_hash is the "
                "legacy placeholder"
            )
        if isinstance(admission, dict):
            if admission.get("authority_set_hash") != authority:
                errors.append(
                    f"{risk_class} change admission_quorum authority_set_hash "
                    "does not match admission"
                )
        if isinstance(permit, dict):
            permit_authority = permit.get("authority_set_hash")
            if not permit_authority:
                errors.append("permit has no authority_set_hash")
            elif permit_authority != authority:
                errors.append(
                    f"{risk_class} change admission_quorum authority_set_hash "
                    "does not match permit"
                )

    errors.extend(
        _quorum_principal_errors(
            risk_class,
            quorum.get("accepted_principals"),
            quorum.get("required_seats"),
            source="admission_quorum",
        )
    )
    for name in ("registry_version", "registry_epoch"):
        value = quorum.get(name)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value < 0
        ):
            errors.append(
                f"{risk_class} change admission_quorum {name} is not a "
                "non-negative integer"
            )
    key_id = quorum.get("registry_signature_key_id")
    if key_id is not None and (not isinstance(key_id, str) or not key_id.strip()):
        errors.append(
            f"{risk_class} change admission_quorum registry_signature_key_id "
            "is invalid"
        )

    if isinstance(permit, dict):
        bound_digest = permit.get("admission_quorum_digest")
        if not bound_digest:
            errors.append("permit has no admission_quorum_digest")
        elif bound_digest != digest(quorum):
            errors.append("bundle admission_quorum digest does not match permit")
    return errors


def _verification_errors(
    verification: object,
    permit: dict[str, Any],
    *,
    risk_class: str,
    required: bool,
) -> list[str]:
    """Validate the verification block and its permit bindings."""

    if verification is None:
        if required:
            return [f"{risk_class} change requires a verification block"]
        return []
    if not isinstance(verification, dict):
        return ["bundle verification block is not an object"]

    errors: list[str] = []
    report_digest = verification.get("report_digest")
    artifact_digest = verification.get("artifact_digest")
    if required:
        if not _is_sha256(report_digest):
            errors.append(
                f"{risk_class} change verification report_digest is not "
                "sha256:<64 lowercase hex>"
            )
        if not _is_sha256(artifact_digest):
            errors.append(
                f"{risk_class} change verification artifact_digest is not "
                "sha256:<64 lowercase hex>"
            )
        if verification.get("passed") is not True:
            errors.append("bundle verification did not pass")
        risk = verification.get("risk")
        if not isinstance(risk, str) or risk.strip().upper() != risk_class:
            errors.append("bundle verification risk does not match risk_class")

    if not permit.get("verification_digest"):
        errors.append("permit has no verification_digest")
    if not permit.get("artifact_digest"):
        errors.append("permit has no artifact_digest")
    if report_digest != permit.get("verification_digest"):
        errors.append("bundle verification digest does not match permit")
    if artifact_digest != permit.get("artifact_digest"):
        errors.append("bundle artifact digest does not match permit")
    return errors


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


def load_live_bindings(gates_path: Path, revocations_path: Path) -> dict[str, Any]:
    """Read the live trust anchors a permit must still match at consumption.

    Fails closed: without readable anchors a permit cannot be shown to be
    current, and the caller must treat that as a verification error. The
    digests here deliberately match ``scripts/permit_issue.py`` so the value
    signed into the permit and the value checked at the gate are identical.
    """

    if not gates_path.is_file():
        raise ValueError(f"live gates lock is missing: {gates_path}")
    raw_gates = gates_path.read_bytes()
    try:
        gates_text = raw_gates.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"live gates lock is not UTF-8: {gates_path}") from exc
    epoch_match = re.search(r"^epoch:\s*(\d+)\s*$", gates_text, re.MULTILINE)
    if epoch_match is None:
        raise ValueError(f"live gates lock has no epoch: {gates_path}")
    if not revocations_path.is_file():
        raise ValueError(f"live revocation list is missing: {revocations_path}")
    try:
        revocations = json.loads(revocations_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"live revocation list is unreadable: {exc}") from exc
    return {
        "epoch": int(epoch_match.group(1)),
        "gate_digest": "sha256:" + hashlib.sha256(raw_gates).hexdigest(),
        "revocation_digest": digest(revocations),
    }


def load_live_bindings_lightweight(policy_path: Path) -> dict[str, Any]:
    """Read the live anchors for a consumer's root-signed lightweight policy.

    The lightweight layout has no gates.lock and no standalone revocation list:
    the signed policy is the single trust anchor. Its file hash is the gate
    digest, its epoch is the policy epoch, and the absence of a revocation
    document means the empty revocation set whose digest ``permit_issue`` also
    writes. Fails closed if the policy is missing or unreadable, so a changed
    or re-signed policy still invalidates every permit issued against the old
    one.
    """

    if not policy_path.is_file():
        raise ValueError(f"live lightweight policy is missing: {policy_path}")
    raw = policy_path.read_bytes()
    try:
        policy = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"live lightweight policy is unreadable: {exc}") from exc
    epoch = policy.get("epoch")
    if not isinstance(epoch, int) or isinstance(epoch, bool):
        raise TypeError(
            f"live lightweight policy has no valid epoch: {policy_path}"
        )
    return {
        "epoch": int(epoch),
        "gate_digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "revocation_digest": digest({"revoked": []}),
    }


def live_binding_errors(
    permit: dict[str, Any], bindings: dict[str, Any] | None
) -> list[str]:
    """Reject a permit whose audit fields no longer match the live anchors.

    ``permit_issue.py`` copies epoch / revocation_digest / gate_digest from the
    trust anchors at signing time. Without this comparison, advancing an epoch
    or revoking a key cannot invalidate an already-signed permit.
    """

    if bindings is None:
        return []
    if not isinstance(bindings, dict):
        return ["live trust bindings are not an object"]
    errors: list[str] = []
    for field in ("epoch", "revocation_digest", "gate_digest"):
        expected = bindings.get(field)
        if expected is None:
            errors.append(f"live {field} is unavailable")
        elif permit.get(field) != expected:
            errors.append(f"permit {field} does not match the live trust anchor")
    return errors


def verify_documents(
    bundle: dict[str, Any],
    permit: dict[str, Any],
    now: datetime | None = None,
    live_bindings: dict[str, Any] | None = None,
    expected_workflow_path: str = ".github/workflows/verdict.yml",
) -> list[str]:
    errors: list[str] = []
    errors.extend(live_binding_errors(permit, live_bindings))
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
    risk_class = _risk_class(bundle, permit)
    verification = bundle.get("verification")
    errors.extend(
        _verification_errors(
            verification,
            permit,
            risk_class=risk_class,
            required=risk_class in _QUORUM_RISKS,
        )
    )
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
            admission_authority = bundle_admission.get("authority_set_hash", "")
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

            quorum = bundle.get("admission_quorum")
            if quorum is not None:
                errors.extend(
                    admission_quorum_errors(
                        quorum,
                        risk_class=risk_class,
                        admission=bundle_admission,
                        permit=permit,
                    )
                )
            elif (
                isinstance(bundle_admission.get("accepted_principals"), list)
                and bundle_admission.get("accepted_principals")
            ):
                errors.extend(
                    _quorum_principal_errors(
                        risk_class,
                        bundle_admission.get("accepted_principals"),
                        bundle_admission.get("required_seats"),
                        source="admission",
                    )
                )
            else:
                errors.append(
                    f"{risk_class} change requires admission_quorum or an "
                    "equivalent gate admission"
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
        expected_workflow = (
            f"{bundle.get('repo')}/{expected_workflow_path}@refs/heads/main"
        )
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
    live_bindings: dict[str, Any] | None = None,
) -> list[str]:
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    permit = json.loads(permit_path.read_text(encoding="utf-8"))
    return verify_documents(bundle, permit, now=now, live_bindings=live_bindings)
