"""Verify report and conclusion mapping."""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .verification.verify import digest

REPORT_SCHEMA = "change-harness/verify-report/v0.1"


def _permit_c0_approval_digest(permit: dict[str, Any]) -> str | None:
    direct = permit.get("c0_approval_digest")
    if isinstance(direct, str) and direct:
        return direct
    approval = permit.get("c0_approval")
    if isinstance(approval, dict):
        payload = approval.get("payload_digest")
        if isinstance(payload, str) and payload:
            return payload
    return None


def _external_id(inputs: dict[str, Any]) -> str:
    material = "|".join(
        str(inputs.get(key, ""))
        for key in (
            "repo",
            "base_sha",
            "head_sha",
            "head_tree_sha",
            "result_tree_sha",
            "permit_id",
            "permit_digest",
            "bundle_digest",
            "verdict",
            "app_id",
            "installation_id",
        )
    )
    return "chv1:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


def conclusion_for(
    *,
    errors: list[str],
    signatures_verified: bool,
    consumed: bool,
) -> tuple[str, str, int]:
    if errors:
        return "FAIL", "failure", 1
    if not signatures_verified:
        return "INCOMPLETE", "action_required", 3
    if not consumed:
        return "PASS", "action_required", 4
    return "PASS", "success", 0


def build_report(
    bundle: dict[str, Any],
    permit: dict[str, Any],
    errors: list[str],
    *,
    consumed: bool = False,
    consumption: dict[str, Any] | None = None,
    signatures_verified: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.now(UTC)
    if consumption is None:
        consumption = {
            "checked": False,
            "state": "CONSUMED" if consumed else "NOT_CHECKED",
            "consumed": consumed,
        }
    else:
        consumed = bool(consumption.get("consumed", consumed))
    verdict, conclusion, exit_code = conclusion_for(
        errors=errors,
        signatures_verified=signatures_verified,
        consumed=consumed,
    )
    inputs = {
        "repo": permit.get("repo"),
        "change_id": permit.get("change_id"),
        "permit_id": permit.get("permit_id"),
        "permit_digest": digest(permit),
        "bundle_digest": digest(bundle),
        "base_sha": permit.get("base_sha"),
        "head_sha": permit.get("head_sha"),
        "head_tree_sha": permit.get("head_tree_sha"),
        "result_tree_sha": permit.get("result_tree_sha"),
        "contract_digest": permit.get("contract_digest"),
        "policy_digest": permit.get("policy_digest"),
        "gate_digest": permit.get("gate_digest"),
        "evidence_bundle_digest": permit.get("evidence_bundle_digest"),
        "authority_set_hash": permit.get("authority_set_hash"),
        "epoch": permit.get("epoch"),
        "revocation_digest": permit.get("revocation_digest"),
        "nonce": permit.get("nonce"),
        "app_id": permit.get("app_id"),
        "installation_id": permit.get("installation_id"),
        "root_key_id": permit.get("root_key_id"),
        "c0_approval_digest": _permit_c0_approval_digest(permit),
        "verdict": verdict,
        "conclusion": conclusion,
    }
    report = {
        "schema": REPORT_SCHEMA,
        "report_id": str(uuid.uuid4()),
        "generated_at": current.isoformat().replace("+00:00", "Z"),
        "tool": {"name": "change-harness", "version": __version__},
        "inputs": inputs,
        "verification": {
            "scope": "structural-only",
            "structural_ok": not errors,
            "signatures_verified": signatures_verified,
            "errors": errors,
        },
        "consumption": consumption,
        "verdict": verdict,
        "conclusion": conclusion,
        "exit_code": exit_code,
        "external_id": _external_id(inputs),
        "authorizes_merge": False,
        "check_run": None,
    }
    digest_input = dict(report)
    digest_input.pop("report_digest", None)
    report["report_digest"] = digest(digest_input)
    return report


def write_report(path: Path | str, report: dict[str, Any]) -> None:
    target = Path(path)
    payload = json.dumps(report, indent=2, sort_keys=True).encode("utf-8")
    temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, payload)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(temp, target)
