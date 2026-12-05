"""Merge permit construction for the A1 path."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from .verify import digest

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_LEGACY_AUTHORITY_SET_HASH = digest({"seats": ["author", "reviewer", "verifier"]})


def _sha256(value: str, name: str) -> str:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{name} must be sha256:<64 lowercase hex>")
    return value


def _non_negative_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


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
) -> dict[str, Any]:
    if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool):
        raise ValueError("ttl_seconds must be an int")
    if not isinstance(max_ttl_seconds, int) or isinstance(max_ttl_seconds, bool) or max_ttl_seconds < 1:
        raise ValueError("max_ttl_seconds must be a positive int")
    if not (1 <= ttl_seconds <= max_ttl_seconds):
        raise ValueError(
            f"ttl_seconds must be in [1, {max_ttl_seconds}], got {ttl_seconds}"
        )
    current = now or datetime.now(UTC)
    subject = bundle["subject"]
    policy = bundle["policy"]
    change_id = str(bundle["change_id"])
    risk_class = str(policy.get("risk_class", "")).strip().upper()
    expires = current + timedelta(seconds=ttl_seconds)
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

    bundle_verification = bundle.get("verification") or {}
    if not isinstance(bundle_verification, dict):
        raise ValueError("bundle verification must be an object")

    bundle_admission = bundle.get("admission")
    if bundle_admission is not None and not isinstance(bundle_admission, dict):
        raise ValueError("bundle admission must be an object")

    bundle_quorum = bundle.get("admission_quorum")
    if bundle_quorum is not None and not isinstance(bundle_quorum, dict):
        raise ValueError("bundle admission_quorum must be an object")

    admission_authority_set_hash = ""
    if bundle_admission is not None:
        admission_authority = bundle_admission.get("authority_set_hash", "")
        if not isinstance(admission_authority, str):
            raise ValueError("bundle admission authority_set_hash must be a string")
        if admission_authority:
            # A non-empty admission authority is the only admission-derived
            # authority the permit may carry; validate it before reuse.
            admission_authority_set_hash = _sha256(
                admission_authority, "bundle admission authority_set_hash"
            )

    if verification_digest is not None:
        bundle_verification_digest = bundle_verification.get("report_digest")
        if (
            bundle_verification_digest is not None
            and bundle_verification_digest != verification_digest
        ):
            raise ValueError(
                "verification_digest does not match bundle verification report_digest"
            )
        effective_verification_digest = verification_digest
    else:
        effective_verification_digest = bundle_verification.get("report_digest", "")

    if artifact_digest is not None:
        bundle_artifact_digest = bundle_verification.get("artifact_digest")
        if bundle_artifact_digest is not None and bundle_artifact_digest != artifact_digest:
            raise ValueError(
                "artifact_digest does not match bundle verification artifact_digest"
            )
        effective_artifact_digest = artifact_digest
    else:
        effective_artifact_digest = bundle_verification.get("artifact_digest", "")

    if risk_class != "R0":
        if effective_verification_digest:
            _sha256(effective_verification_digest, "verification_digest")
        if effective_artifact_digest:
            _sha256(effective_artifact_digest, "artifact_digest")

    if admission_authority_set_hash:
        if authority_set_hash is not None:
            provided_authority = _sha256(authority_set_hash, "authority_set_hash")
            if provided_authority != admission_authority_set_hash:
                raise ValueError(
                    "authority_set_hash does not match bundle admission "
                    "authority_set_hash"
                )
        effective_authority_set_hash = admission_authority_set_hash
    elif authority_set_hash is not None:
        effective_authority_set_hash = _sha256(authority_set_hash, "authority_set_hash")
    else:
        # R0 shadow admission carries no authority; keep the legacy placeholder
        # but never treat it as admission-derived authority.
        effective_authority_set_hash = digest(
            {"seats": ["author", "reviewer", "verifier"]}
        )

    if epoch is not None:
        effective_epoch = _non_negative_int(epoch, "epoch")
    else:
        effective_epoch = 1

    if ledger_seq is not None:
        effective_ledger_seq = _non_negative_int(ledger_seq, "ledger_seq")
    else:
        effective_ledger_seq = 1

    effective_revocation_digest = (
        revocation_digest if revocation_digest is not None else digest({"revoked": []})
    )
    effective_gate_digest = (
        gate_digest
        if gate_digest is not None
        else digest({"gate": "change-harness", "version": "0.1.0.dev0"})
    )

    # Which root authorized this change, if any. Copied from the verified
    # root-approval document, never from the bundle's own say-so: a bundle can
    # claim any key id, and only the approval document is signature-checked
    # against the trustees record (root_approval.py:495).
    #
    # None is a statement in its own right - "no root was involved" - and is
    # different from "this permit predates the field". A permit that needs a
    # root and carries None must be refused downstream; that decision does not
    # belong here, where nothing is known about what the change touches.
    effective_root_key_id = bundle.get("root_key_id")
    if effective_root_key_id is not None and not isinstance(effective_root_key_id, str):
        raise ValueError("root_key_id must be a string or None")

    permit = {
        "schema": "change-harness/merge-permit/v0.1",
        "permit_id": str(uuid.uuid4()),
        "phase": "consumption",
        "nonce": uuid.uuid4().hex,
        "repo": bundle["repo"],
        "change_id": change_id,
        "contract_digest": bundle["contract_digest"],
        "base_sha": subject["base_sha"],
        "head_sha": subject["head_sha"],
        "head_tree_sha": subject["tree_sha"],
        "result_tree_sha": subject["tree_sha"],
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
    if bundle_admission is not None:
        permit["admission_digest"] = digest(bundle_admission)
        admission_ok = bundle_admission.get("ok") is True
        if risk_class != "R0":
            # A shadow admission never carries quorum authority or a passed
            # verification, so it can never be recorded as gate success.
            gate_authority = bool(
                admission_authority_set_hash
                and admission_authority_set_hash != _LEGACY_AUTHORITY_SET_HASH
                and bundle_admission.get("verification_passed") is True
            )
            admission_ok = admission_ok and gate_authority
        permit["admission_ok"] = admission_ok
    if bundle_quorum is not None:
        permit["admission_quorum_digest"] = digest(bundle_quorum)
    return permit
