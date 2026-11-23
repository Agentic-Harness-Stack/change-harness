"""Merge permit construction for the A1 path."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from .verify import digest


def build_permit(
    bundle: dict[str, Any],
    *,
    now: datetime | None = None,
    ttl_seconds: int = 600,
    merge_group_ref: str | None = None,
    app_id: int = 5871655,
    installation_id: int = 184585264,
    check_run_id: int = 0,
) -> dict[str, Any]:
    current = now or datetime.now(UTC)
    subject = bundle["subject"]
    policy = bundle["policy"]
    change_id = str(bundle["change_id"])
    expires = current + timedelta(seconds=ttl_seconds)
    return {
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
        "gate_digest": digest({"gate": "change-harness", "version": "0.1.0.dev0"}),
        "evidence_bundle_digest": digest(bundle),
        "authority_set_hash": digest({"seats": ["author", "reviewer", "verifier"]}),
        "risk_class": policy["risk_class"],
        "epoch": 1,
        "revocation_digest": digest({"revoked": []}),
        "ledger_seq": 1,
        "issued_at": current.isoformat().replace("+00:00", "Z"),
        "expires_at": expires.isoformat().replace("+00:00", "Z"),
        "consumption_slot": uuid.uuid4().hex,
        "app_id": app_id,
        "installation_id": installation_id,
        "check_run_id": check_run_id,
        "ci_oidc": bundle["ci_oidc"],
        "verification_digest": bundle.get("verification", {}).get("report_digest", ""),
        "artifact_digest": bundle.get("verification", {}).get("artifact_digest", ""),
        "test_set_digest": bundle.get("test_set_digest", ""),
        "signatures": [],
    }
