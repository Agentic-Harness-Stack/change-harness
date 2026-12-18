"""Merge permit construction for the A1 path."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from .. import __version__
from .verify import digest

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_TREE_RE = re.compile(r"^[0-9a-f]{40}$")
_LEGACY_AUTHORITY_SET_HASH = digest({"seats": ["author", "reviewer", "verifier"]})


def _sha256(value: str, name: str) -> str:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{name} must be sha256:<64 lowercase hex>")
    return value


def _tree_sha(value: str, name: str) -> str:
    if not isinstance(value, str) or _TREE_RE.fullmatch(value) is None:
        raise ValueError(f"{name} must be 40 lowercase hex characters")
    return value


def _non_negative_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _validate_ttl(ttl_seconds: int, max_ttl_seconds: int) -> None:
    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool):
        raise ValueError("ttl_seconds must be an int")
    if not isinstance(max_ttl_seconds, int) or isinstance(max_ttl_seconds, bool) or max_ttl_seconds < 1:
        raise ValueError("max_ttl_seconds must be a positive int")
    if not (1 <= ttl_seconds <= max_ttl_seconds):
        raise ValueError(
            f"ttl_seconds must be in [1, {max_ttl_seconds}], got {ttl_seconds}"
        )


def _audit_identity(
    *,
    audit_required: bool,
    risk_class: str,
    app_id: int | None,
    installation_id: int | None,
    gate_digest: str | None,
    epoch: int | None,
) -> tuple[int, int]:
    if audit_required and risk_class != "R0":
        missing = [
            name
            for name, value in (
                ("app_id", app_id),
                ("installation_id", installation_id),
                ("gate_digest", gate_digest),
                ("epoch", epoch),
            )
            if value is None
        ]
        if missing:
            raise ValueError(
                "non-R0 permits require explicit " + ", ".join(missing)
            )
    effective_app_id = 0 if app_id is None else _non_negative_int(app_id, "app_id")
    effective_installation_id = (
        0
        if installation_id is None
        else _non_negative_int(installation_id, "installation_id")
    )
    return effective_app_id, effective_installation_id


def _admission_authority_hash(bundle_admission: dict[str, Any] | None) -> str:
    if bundle_admission is None:
        return ""
    admission_authority = bundle_admission.get("authority_set_hash", "")
    if not isinstance(admission_authority, str):
        raise ValueError("bundle admission authority_set_hash must be a string")
    if admission_authority:
        return _sha256(admission_authority, "bundle admission authority_set_hash")
    return ""


def _matching_digest(
    name: str, provided: str | None, bundled: Any
) -> str:
    if provided is not None:
        if bundled is not None and bundled != provided:
            raise ValueError(f"{name} does not match bundle verification {name}")
        return provided
    return bundled if bundled is not None else ""


def _effective_authority(
    admission_authority_set_hash: str, authority_set_hash: str | None
) -> str:
    if admission_authority_set_hash:
        if authority_set_hash is not None:
            provided_authority = _sha256(authority_set_hash, "authority_set_hash")
            if provided_authority != admission_authority_set_hash:
                raise ValueError(
                    "authority_set_hash does not match bundle admission "
                    "authority_set_hash"
                )
        return admission_authority_set_hash
    if authority_set_hash is not None:
        return _sha256(authority_set_hash, "authority_set_hash")
    return _LEGACY_AUTHORITY_SET_HASH


def _effective_non_negative(value: int | None, name: str, default: int = 1) -> int:
    return _non_negative_int(value, name) if value is not None else default


def _root_key_id(bundle: dict[str, Any]) -> str | None:
    value = bundle.get("root_key_id")
    if value is not None and not isinstance(value, str):
        raise ValueError("root_key_id must be a string or None")
    return value


def _permit_document(
    *,
    bundle: dict[str, Any],
    policy: dict[str, Any],
    subject: dict[str, Any],
    change_id: str,
    current: datetime,
    expires: datetime,
    merge_group_ref: str | None,
    effective_authority_set_hash: str,
    effective_root_key_id: str | None,
    effective_epoch: int,
    effective_revocation_digest: str,
    effective_ledger_seq: int,
    effective_gate_digest: str,
    effective_app_id: int,
    effective_installation_id: int,
    check_run_id: int,
    effective_verification_digest: str,
    effective_artifact_digest: str,
    candidate_tree_sha: str | None,
    decision_receipt_digest: str | None,
) -> dict[str, Any]:
    permit = {
        "schema": (
            "change-harness/merge-permit/v0.2"
            if candidate_tree_sha is not None
            else "change-harness/merge-permit/v0.1"
        ),
        "permit_id": str(uuid.uuid4()),
        "phase": "consumption",
        "nonce": uuid.uuid4().hex,
        "repo": bundle["repo"],
        "change_id": change_id,
        "contract_digest": bundle["contract_digest"],
        "base_sha": subject["base_sha"],
        "head_sha": subject["head_sha"],
        "head_tree_sha": subject["tree_sha"],
        "result_tree_sha": (
            candidate_tree_sha
            if candidate_tree_sha is not None
            else subject["tree_sha"]
        ),
        "merge_group_ref": merge_group_ref or f"refs/heads/gh-readonly-queue/main/pr-{change_id}",
        "policy_digest": policy["bundle_digest"],
        "gate_digest": effective_gate_digest,
        "evidence_bundle_digest": digest(bundle),
        "authority_set_hash": effective_authority_set_hash,
        "root_key_id": effective_root_key_id,
        "risk_class": policy["risk_class"],
        "epoch": effective_epoch,
        "revocation_digest": effective_revocation_digest,
        "ledger_seq": effective_ledger_seq,
        "issued_at": current.isoformat().replace("+00:00", "Z"),
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
        "consumption_slot": uuid.uuid4().hex,
        "app_id": effective_app_id,
        "installation_id": effective_installation_id,
        "check_run_id": check_run_id,
        "ci_oidc": bundle["ci_oidc"],
        "verification_digest": effective_verification_digest,
        "artifact_digest": effective_artifact_digest,
        "test_set_digest": bundle.get("test_set_digest", ""),
        "signatures": [],
    }
    if candidate_tree_sha is not None:
        permit["candidate_tree_sha"] = candidate_tree_sha
    if decision_receipt_digest is not None:
        permit["decision_receipt_digest"] = decision_receipt_digest
    return permit


def _bundle_sections(bundle: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
    verification = bundle.get("verification") or {}
    if not isinstance(verification, dict):
        raise ValueError("bundle verification must be an object")
    admission = bundle.get("admission")
    if admission is not None and not isinstance(admission, dict):
        raise ValueError("bundle admission must be an object")
    quorum = bundle.get("admission_quorum")
    if quorum is not None and not isinstance(quorum, dict):
        raise ValueError("bundle admission_quorum must be an object")
    return verification, admission, quorum


def _effective_digests(
    *,
    risk_class: str,
    bundle_verification: dict[str, Any],
    verification_digest: str | None,
    artifact_digest: str | None,
) -> tuple[str, str]:
    effective_verification_digest = _matching_digest(
        "verification_digest",
        verification_digest,
        bundle_verification.get("report_digest"),
    )
    effective_artifact_digest = _matching_digest(
        "artifact_digest",
        artifact_digest,
        bundle_verification.get("artifact_digest"),
    )
    if risk_class != "R0":
        if effective_verification_digest:
            _sha256(effective_verification_digest, "verification_digest")
        if effective_artifact_digest:
            _sha256(effective_artifact_digest, "artifact_digest")
    return effective_verification_digest, effective_artifact_digest


def _attach_admission(
    permit: dict[str, Any],
    *,
    bundle_admission: dict[str, Any] | None,
    bundle_quorum: dict[str, Any] | None,
    risk_class: str,
    admission_authority_set_hash: str,
) -> None:
    if bundle_admission is not None:
        permit["admission_digest"] = digest(bundle_admission)
        admission_ok = bundle_admission.get("ok") is True
        if risk_class != "R0":
            gate_authority = bool(
                admission_authority_set_hash
                and admission_authority_set_hash != _LEGACY_AUTHORITY_SET_HASH
                and bundle_admission.get("verification_passed") is True
            )
            admission_ok = admission_ok and gate_authority
        permit["admission_ok"] = admission_ok
    if bundle_quorum is not None:
        permit["admission_quorum_digest"] = digest(bundle_quorum)


def _effective_values(
    *,
    admission_authority_set_hash: str,
    authority_set_hash: str | None,
    epoch: int | None,
    ledger_seq: int | None,
    revocation_digest: str | None,
    gate_digest: str | None,
) -> tuple[str, int, int, str, str]:
    effective_authority_set_hash = _effective_authority(
        admission_authority_set_hash, authority_set_hash
    )
    effective_epoch = _effective_non_negative(epoch, "epoch")
    effective_ledger_seq = _effective_non_negative(ledger_seq, "ledger_seq")
    effective_revocation_digest = (
        revocation_digest if revocation_digest is not None else digest({"revoked": []})
    )
    effective_gate_digest = (
        gate_digest
        if gate_digest is not None
        else digest({"gate": "change-harness", "version": __version__})
    )
    return (
        effective_authority_set_hash,
        effective_epoch,
        effective_ledger_seq,
        effective_revocation_digest,
        effective_gate_digest,
    )



def _ttl_context(
    now: datetime | None, ttl_seconds: int, max_ttl_seconds: int
) -> tuple[datetime, datetime]:
    _validate_ttl(ttl_seconds, max_ttl_seconds)
    current = now or datetime.now(UTC)
    return current, current + timedelta(seconds=ttl_seconds)


def _bundle_context(
    bundle: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], str, str]:
    policy = bundle["policy"]
    return (
        bundle["subject"],
        policy,
        str(bundle["change_id"]),
        str(policy.get("risk_class", "")).strip().upper(),
    )

def build_permit(
    bundle: dict[str, Any],
    *,
    now: datetime | None = None,
    ttl_seconds: int = 600,
    max_ttl_seconds: int = 600,
    merge_group_ref: str | None = None,
    app_id: int | None = None,
    installation_id: int | None = None,
    check_run_id: int = 0,
    authority_set_hash: str | None = None,
    verification_digest: str | None = None,
    artifact_digest: str | None = None,
    epoch: int | None = None,
    revocation_digest: str | None = None,
    ledger_seq: int | None = None,
    gate_digest: str | None = None,
    audit_required: bool = False,
    candidate_tree_sha: str | None = None,
    require_candidate_tree: bool = False,
    decision_receipt_digest: str | None = None,
    require_decision_receipt: bool = False,
) -> dict[str, Any]:
    candidate = (
        _tree_sha(candidate_tree_sha, "candidate_tree_sha")
        if candidate_tree_sha is not None
        else None
    )
    if candidate is None and require_candidate_tree:
        raise ValueError("candidate_tree_sha is required for this permit")
    if decision_receipt_digest is None and require_decision_receipt:
        raise ValueError("decision_receipt_digest is required for this permit")
    if decision_receipt_digest is not None:
        decision_receipt_digest = _sha256(
            decision_receipt_digest, "decision_receipt_digest"
        )
    current, expires = _ttl_context(now, ttl_seconds, max_ttl_seconds)
    subject, policy, change_id, risk_class = _bundle_context(bundle)
    effective_app_id, effective_installation_id = _audit_identity(
        audit_required=audit_required,
        risk_class=risk_class,
        app_id=app_id,
        installation_id=installation_id,
        gate_digest=gate_digest,
        epoch=epoch,
    )
    bundle_verification, bundle_admission, bundle_quorum = _bundle_sections(bundle)
    admission_authority_set_hash = _admission_authority_hash(bundle_admission)
    effective_verification_digest, effective_artifact_digest = _effective_digests(
        risk_class=risk_class,
        bundle_verification=bundle_verification,
        verification_digest=verification_digest,
        artifact_digest=artifact_digest,
    )
    (
        effective_authority_set_hash,
        effective_epoch,
        effective_ledger_seq,
        effective_revocation_digest,
        effective_gate_digest,
    ) = _effective_values(
        admission_authority_set_hash=admission_authority_set_hash,
        authority_set_hash=authority_set_hash,
        epoch=epoch,
        ledger_seq=ledger_seq,
        revocation_digest=revocation_digest,
        gate_digest=gate_digest,
    )
    permit = _permit_document(
        bundle=bundle,
        policy=policy,
        subject=subject,
        change_id=change_id,
        current=current,
        expires=expires,
        merge_group_ref=merge_group_ref,
        effective_authority_set_hash=effective_authority_set_hash,
        effective_root_key_id=_root_key_id(bundle),
        effective_epoch=effective_epoch,
        effective_revocation_digest=effective_revocation_digest,
        effective_ledger_seq=effective_ledger_seq,
        effective_gate_digest=effective_gate_digest,
        effective_app_id=effective_app_id,
        effective_installation_id=effective_installation_id,
        check_run_id=check_run_id,
        effective_verification_digest=effective_verification_digest,
        effective_artifact_digest=effective_artifact_digest,
        candidate_tree_sha=candidate,
        decision_receipt_digest=decision_receipt_digest,
    )
    _attach_admission(
        permit,
        bundle_admission=bundle_admission,
        bundle_quorum=bundle_quorum,
        risk_class=risk_class,
        admission_authority_set_hash=admission_authority_set_hash,
    )
    return permit
