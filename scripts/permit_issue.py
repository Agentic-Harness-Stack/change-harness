from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from change_harness.permit import build_permit
from change_harness.verify import admission_quorum_errors, digest

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_LEGACY_AUTHORITY_SET_HASH = digest({"seats": ["author", "reviewer", "verifier"]})


def _risk_class(bundle: dict) -> str:
    policy = bundle.get("policy")
    risk = policy.get("risk_class") if isinstance(policy, dict) else None
    return risk.strip().upper() if isinstance(risk, str) else ""


def validate_gate_bundle(bundle: dict) -> list[str]:
    """Fail closed when an R1+ bundle lacks real gate authority.

    R0 keeps the legacy evidence shape. For every other risk the bundle must
    carry a passing admission with a non-empty, non-placeholder authority hash
    and a passing verification report with bound verification/artifact digests.
    """

    risk = _risk_class(bundle)
    if risk == "R0":
        return []
    if not risk:
        return ["bundle policy risk_class is required for a non-R0 permit"]
    errors: list[str] = []
    admission = bundle.get("admission")
    if not isinstance(admission, dict):
        return [f"{risk} change requires an admission object"]
    if admission.get("ok") is not True:
        errors.append(f"{risk} change admission did not pass")
    if admission.get("verification_passed") is not True:
        errors.append(f"{risk} change admission verification did not pass")
    authority = admission.get("authority_set_hash")
    if not isinstance(authority, str) or not _SHA256_RE.fullmatch(authority):
        errors.append(
            f"{risk} change requires a non-empty admission authority_set_hash"
        )
    elif authority == _LEGACY_AUTHORITY_SET_HASH:
        errors.append(
            f"{risk} change admission authority_set_hash is the legacy placeholder"
        )
    verification = bundle.get("verification")
    if not isinstance(verification, dict):
        errors.append(f"{risk} change requires a verification report")
    else:
        for key in ("report_digest", "artifact_digest"):
            if not isinstance(verification.get(key), str) or not verification.get(key):
                errors.append(f"{risk} change verification report is missing {key}")

    quorum = bundle.get("admission_quorum")
    if quorum is not None:
        errors.extend(
            admission_quorum_errors(quorum, risk_class=risk, admission=admission)
        )
    else:
        accepted = admission.get("accepted_principals")
        required = admission.get("required_seats")
        if not isinstance(accepted, list) or not accepted:
            errors.append(
                f"{risk} change requires admission_quorum or an equivalent "
                "gate admission"
            )
        elif (
            isinstance(required, bool)
            or not isinstance(required, int)
            or required < 1
        ):
            errors.append(f"{risk} change admission has no positive required_seats")
        elif len(set(accepted)) < required:
            errors.append(
                f"{risk} change admission accepted principals do not meet "
                "required seats"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(prog="permit-issue")
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--ttl-seconds", type=int, default=600)
    parser.add_argument("--merge-group-ref")
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8-sig"))

    errors = validate_gate_bundle(bundle)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1

    risk = _risk_class(bundle)
    kwargs: dict[str, object] = {}
    if risk != "R0":
        admission = bundle["admission"]
        verification = bundle["verification"]
        kwargs["authority_set_hash"] = admission["authority_set_hash"]
        kwargs["verification_digest"] = verification["report_digest"]
        kwargs["artifact_digest"] = verification["artifact_digest"]
    permit = build_permit(
        bundle,
        ttl_seconds=args.ttl_seconds,
        merge_group_ref=args.merge_group_ref,
        **kwargs,
    )
    args.out.write_text(json.dumps(permit, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "permit_id": permit["permit_id"], "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
