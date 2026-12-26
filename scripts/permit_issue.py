from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

from change_harness.custody import registry as _registry
from change_harness.root.root_sign import cosign_verifier
from change_harness.verification.ledger import (
    check_ledger_text,
    parse_events,
    parse_trusted_keys,
)
from change_harness.verification.permit import build_permit
from change_harness.verification.r1_pilot import build_r1_pilot_permit
from change_harness.verification import root_approval as approval_module
from change_harness.verification.verify import (
    _c0_approval_errors,
    admission_quorum_errors,
    digest,
)

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
REVOCATIONS_SCHEMA = "change-harness/revocations/v0.1"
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
    if risk == "R0" or risk == "C0":
        # C0's authority is the root approval, not an R1+ admission/quorum.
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


def load_r1_pilot_registry(
    registry_path: Path, public_key: Path, cosign: str
) -> object:
    """Load a root-signed seat registry for an R1 pilot permit."""
    return _registry.load_seat_registry(
        registry_path,
        cosign_verifier(cosign, public_key),
        require_signature=True,
    )


def _r1_pilot_argument_errors(args: argparse.Namespace) -> list[str]:
    errors: list[str] = []
    if not args.changed_path:
        errors.append("--r1-pilot requires at least one --changed-path")
    if args.seat_registry is None:
        errors.append("--r1-pilot requires --seat-registry")
    if args.seat_registry_public_key is None:
        errors.append("--r1-pilot requires --seat-registry-public-key")
    if not args.reviewer_seat:
        errors.append("--r1-pilot requires --reviewer-seat")
    if not args.candidate_tree_sha:
        errors.append("--r1-pilot requires --candidate-tree-sha")
    if not args.decision_receipt_digest:
        errors.append("--r1-pilot requires --decision-receipt-digest")
    return errors


def max_permit_ttl(path: Path) -> int:
    """Read the permit TTL ceiling from the live trust policy.

    The ceiling is a trust-anchor value, not a CLI default: a signer must not
    be able to widen its replay window by omitting the policy file. Python
    (issuer) and Node (merger) both read the same constraint, and
    ``check_trust_policy.py`` pins it to the value the merger enforces.
    """

    if not path.is_file():
        raise ValueError(f"trust policy not found: {path}")
    try:
        policy = json.loads(path.read_text(encoding="utf-8-sig"))
        value = policy["constraints"]["max_permit_ttl_seconds"]
    except (KeyError, TypeError, ValueError, OSError) as exc:
        raise ValueError(f"invalid max_permit_ttl_seconds in {path}: {exc}") from exc
    if not isinstance(value, int) or isinstance(value, bool) or not (1 <= value <= 86400):
        raise ValueError(f"invalid max_permit_ttl_seconds in {path}: {value!r}")
    return value


def _gates_digest(path: Path) -> str | None:
    if not path.is_file():
        return None
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _gates_epoch(path: Path) -> int | None:
    if not path.is_file():
        return None
    match = re.search(
        r"^epoch:\s*(\d+)\s*$",
        path.read_text(encoding="utf-8-sig"),
        re.MULTILINE,
    )
    return int(match.group(1)) if match else None


def load_revocations(path: Path, *, required: bool) -> tuple[list[str], str | None]:
    """Validate the revocation list and return its digest.

    An absent list is refused for a non-R0 permit: a permit must state which
    revocations it was issued against, and "no file" is not "no revocations".
    """

    if not path.is_file():
        if required:
            return [f"revocation list is required but missing: {path}"], None
        return [], None
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [f"revocation list is unreadable: {exc}"], None
    if not isinstance(document, dict):
        return ["revocation list must be a JSON object"], None
    if document.get("schema") != REVOCATIONS_SCHEMA:
        return [f"revocation list schema must be {REVOCATIONS_SCHEMA}"], None
    revoked = document.get("revoked")
    if not isinstance(revoked, list):
        return ["revocation list must carry a revoked array"], None
    errors: list[str] = []
    for index, entry in enumerate(revoked):
        if not isinstance(entry, dict):
            errors.append(f"revocation {index} must be an object")
            continue
        for key in ("key_id", "reason", "revoked_at"):
            value = entry.get(key)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"revocation {index} is missing {key}")
    if errors:
        return errors, None
    return [], digest(document)


def next_ledger_seq(
    path: Path, trusted_keys: dict[str, str] | None = None
) -> int:
    """Return the sequence the next append will take, from a verified ledger.

    ``ledger_seq`` on a permit stays advisory: the merger assigns the real
    sequence. Deriving it from a chain-verified events file makes the advisory
    value a prediction of this ledger rather than a caller's unchecked number.
    """

    if not path.is_file():
        raise ValueError(f"ledger events file not found: {path}")
    try:
        text = path.read_bytes().decode("utf-8")
    except OSError as exc:
        raise ValueError(f"ledger events file is unreadable: {exc}") from exc
    if not text.strip():
        return 1
    errors, _legacy = check_ledger_text(text, trusted_keys=trusted_keys)
    if errors:
        raise ValueError(
            "ledger events file does not validate: " + "; ".join(errors[:3])
        )
    events = parse_events(text)
    return max(seq for seq, _event, _line in events) + 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="permit-issue")
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--ttl-seconds", type=int, default=600)
    parser.add_argument("--trust-policy", type=Path, default=Path("root/trust-policy.json"))
    parser.add_argument("--merge-group-ref")
    parser.add_argument("--candidate-tree-sha")
    parser.add_argument(
        "--require-candidate-tree",
        action="store_true",
        help="refuse a legacy v0.1 permit and require a v0.2 candidate/landing tree",
    )
    parser.add_argument("--decision-receipt-digest")
    parser.add_argument(
        "--require-decision-receipt",
        action="store_true",
        help="require a DSSE DecisionReceipt digest bound into the permit",
    )
    parser.add_argument(
        "--r1-pilot",
        action="store_true",
        help="issue an R1 pilot permit bound to a verified seat registry and candidate tree",
    )
    parser.add_argument(
        "--changed-path",
        action="append",
        default=[],
        help="changed path for R1 pilot scope validation (repeatable)",
    )
    parser.add_argument("--seat-registry", type=Path)
    parser.add_argument("--seat-registry-public-key", type=Path)
    parser.add_argument("--reviewer-seat")
    parser.add_argument("--reviewer-key-id")
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument(
        "--root-approval",
        type=Path,
        help="C0 root-approval document to validate and bind into the permit",
    )
    parser.add_argument(
        "--root-approval-bundle",
        type=Path,
        help="root-approval signature bundle sidecar for --root-approval",
    )
    parser.add_argument("--root-key-id")
    parser.add_argument("--base-tree", type=Path)
    parser.add_argument("--root-approval-policy", type=Path)
    parser.add_argument("--root-approval-schema", type=Path)
    parser.add_argument("--root-approval-pr")
    parser.add_argument("--root-public-key", type=Path, default=Path("root/trustees.public.pem"))
    parser.add_argument("--root-approval-paths", action="append", default=[])
    parser.add_argument("--app-id", type=int)
    parser.add_argument("--installation-id", type=int)
    parser.add_argument("--check-run-id", type=int, default=0)
    parser.add_argument("--gates", type=Path, default=Path("root/gates.lock"))
    parser.add_argument("--revocations", type=Path, default=Path("root/revocations.json"))
    parser.add_argument("--epoch", type=int)
    parser.add_argument("--gate-digest")
    parser.add_argument("--revocation-digest")
    parser.add_argument("--ledger-seq", type=int)
    parser.add_argument(
        "--ledger-events",
        type=Path,
        help="validated ledger events file used to derive the advisory ledger_seq",
    )
    parser.add_argument(
        "--ledger-trusted-key",
        action="append",
        default=[],
        metavar="KEY_ID=BASE64",
        help="trusted ledger signing key used to validate --ledger-events",
    )
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8-sig"))

    errors = validate_gate_bundle(bundle)
    if errors:
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1

    risk = _risk_class(bundle)
    r1_registry = None
    if args.r1_pilot:
        r1_errors = _r1_pilot_argument_errors(args)
        if r1_errors:
            print(json.dumps({"ok": False, "errors": r1_errors}, indent=2))
            return 1
        try:
            r1_registry = load_r1_pilot_registry(
                args.seat_registry, args.seat_registry_public_key, args.cosign
            )
        except (OSError, ValueError) as exc:
            print(
                json.dumps(
                    {"ok": False, "errors": [f"seat registry invalid: {exc}"]},
                    indent=2,
                )
            )
            return 1
    gate_digest = args.gate_digest or _gates_digest(args.gates)
    epoch = args.epoch if args.epoch is not None else _gates_epoch(args.gates)
    revocation_errors, revocation_digest = load_revocations(
        args.revocations,
        required=risk not in ("R0", "C0") and args.revocation_digest is None,
    )
    if revocation_errors:
        print(json.dumps({"ok": False, "errors": revocation_errors}, indent=2))
        return 1
    ledger_seq = args.ledger_seq
    if args.ledger_events is not None:
        try:
            trusted_keys = (
                parse_trusted_keys(args.ledger_trusted_key)
                if args.ledger_trusted_key
                else None
            )
            derived_seq = next_ledger_seq(args.ledger_events, trusted_keys)
        except ValueError as exc:
            print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2))
            return 1
        if ledger_seq is not None and ledger_seq != derived_seq:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "errors": [
                            f"--ledger-seq {ledger_seq} does not match the next "
                            f"ledger position {derived_seq}"
                        ],
                    },
                    indent=2,
                )
            )
            return 1
        ledger_seq = derived_seq
    elif args.ledger_trusted_key:
        print(
            json.dumps(
                {
                    "ok": False,
                    "errors": ["--ledger-trusted-key requires --ledger-events"],
                },
                indent=2,
            )
        )
        return 1
    kwargs: dict[str, object] = {
        "app_id": args.app_id,
        "installation_id": args.installation_id,
        "check_run_id": args.check_run_id,
        "gate_digest": gate_digest,
        "epoch": epoch,
        "revocation_digest": args.revocation_digest or revocation_digest,
        "ledger_seq": ledger_seq,
    }
    if risk not in ("R0", "C0"):
        admission = bundle["admission"]
        verification = bundle["verification"]
        kwargs["authority_set_hash"] = admission["authority_set_hash"]
        kwargs["verification_digest"] = verification["report_digest"]
        kwargs["artifact_digest"] = verification["artifact_digest"]
    try:
        max_ttl = max_permit_ttl(args.trust_policy)
        if args.r1_pilot:
            permit = build_r1_pilot_permit(
                bundle,
                changed_paths=args.changed_path,
                reviewer_seat=args.reviewer_seat,
                seat_registry=r1_registry,
                reviewer_key_id=args.reviewer_key_id,
                candidate_tree_sha=args.candidate_tree_sha,
                decision_receipt_digest=args.decision_receipt_digest,
                ttl_seconds=args.ttl_seconds,
                max_ttl_seconds=max_ttl,
                merge_group_ref=args.merge_group_ref,
                audit_required=risk != "R0",
                **kwargs,
            )
        else:
            permit = build_permit(
                bundle,
                ttl_seconds=args.ttl_seconds,
                max_ttl_seconds=max_ttl,
                merge_group_ref=args.merge_group_ref,
                audit_required=risk != "R0",
                candidate_tree_sha=args.candidate_tree_sha,
                require_candidate_tree=args.require_candidate_tree,
                decision_receipt_digest=args.decision_receipt_digest,
                require_decision_receipt=args.require_decision_receipt,
                **kwargs,
            )
    except ValueError as exc:
        print(json.dumps({"ok": False, "errors": [str(exc)]}, indent=2))
        return 1

    if (
        risk == "C0"
        and getattr(args, "root_approval", None) is not None
        and args.root_approval.is_file()
    ):
        approval_path = args.root_approval
        bundle_path = getattr(args, "root_approval_bundle", None)
        binding_errors: list[str] = []
        document: dict | None = None
        envelope: dict | None = None
        try:
            document = approval_module.read_document(approval_path)
        except approval_module.RootApprovalError as exc:
            binding_errors.append(f"root approval is unreadable: {exc}")
        if bundle_path is None or not bundle_path.is_file():
            binding_errors.append("root-approval signature bundle is missing")
        else:
            try:
                envelope = json.loads(bundle_path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as exc:
                binding_errors.append(f"root-approval signature bundle is unreadable: {exc}")
        verifier = None
        if args.root_public_key is None or not args.root_public_key.is_file():
            binding_errors.append("root public key is missing")
        elif shutil.which(args.cosign) is None and not Path(args.cosign).exists():
            binding_errors.append("cosign is unavailable")
        else:
            verifier = cosign_verifier(args.cosign, args.root_public_key)

        policy_doc = None
        try:
            if getattr(args, "root_approval_policy", None) is not None:
                policy_doc = approval_module.load_policy_from_path(
                    args.root_approval_policy
                )
            elif getattr(args, "base_tree", None) is not None:
                policy_doc = approval_module.load_policy_from_tree(args.base_tree)
        except approval_module.RootApprovalError as exc:
            binding_errors.append(f"root approval policy is unreadable: {exc}")
        profile = policy_doc.get("c0_profile") if isinstance(policy_doc, dict) else None
        if profile in ("minimal", "single-owner"):
            allow_single_owner = True
        elif profile == "threshold":
            allow_single_owner = False
        elif profile == "multi-custodian" or profile is None:
            allow_single_owner = False
        else:
            allow_single_owner = False

        revoked_ids: list[str] = []
        try:
            if getattr(args, "revocations", None) is not None and args.revocations.is_file():
                revocation_doc = json.loads(args.revocations.read_text(encoding="utf-8-sig"))
                if isinstance(revocation_doc, dict) and isinstance(
                    revocation_doc.get("revoked"), list
                ):
                    revoked_ids = [
                        str(entry.get("key_id"))
                        for entry in revocation_doc["revoked"]
                        if isinstance(entry, dict) and entry.get("key_id")
                    ]
        except (OSError, ValueError):
            revoked_ids = []

        approval_epoch = (
            args.epoch if args.epoch is not None else _gates_epoch(args.gates)
        )
        if document is not None and envelope is not None and verifier is not None:
            binding_errors.extend(
                _c0_approval_errors(
                    bundle,
                    permit,
                    now=datetime.now(UTC),
                    root_approval=document,
                    root_approval_bundle=envelope,
                    root_cosign_verifier=verifier,
                    root_key_id=args.root_key_id,
                    root_approval_paths=list(args.root_approval_paths or []) or None,
                    base_tree=args.base_tree,
                    root_approval_schema=None,
                    root_approval_policy=None,
                    root_approval_classify=None,
                    root_approval_schema_path=args.root_approval_schema,
                    root_approval_policy_path=args.root_approval_policy,
                    root_approval_epoch=approval_epoch,
                    root_approval_pr=args.root_approval_pr,
                    root_approval_artifact_pr=approval_module.read_pr_binding(
                        approval_path.parent / approval_module.PR_BINDING_NAME
                    ),
                    revoked_key_ids=revoked_ids,
                    allow_single_owner=allow_single_owner,
                )
            )
        if binding_errors:
            print(
                json.dumps(
                    {"ok": False, "errors": binding_errors}, indent=2
                )
            )
            return 1
        assert document is not None
        permit["root_key_id"] = document.get("root_key_id")
        permit["c0_approval_digest"] = approval_module.approval_payload_digest(
            document
        )

    args.out.write_text(json.dumps(permit, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "permit_id": permit["permit_id"], "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
