"""Minimal CLI surface for the design-stage skeleton."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .audit import AuditError, error_document, explain_decision, observe_repo
from .ledger import LocalLedger
from .policy import PolicyError
from .report import build_report, write_report
from .runtime import run_runtime
from .signature import CosignVerifier
from .verification import load_profile, plan as plan_verification
from .verify_profile import run_profile
from .verify import verify_documents


def _read(path: Path) -> tuple[bytes, dict]:
    data = path.read_bytes()
    return data, json.loads(data.decode("utf-8-sig"))


def _verify_signature(
    payload: bytes,
    bundle: Path | None,
    public_key: Path | None,
    key_digest: str | None,
    cosign: str,
    label: str,
) -> tuple[bool, list[str]]:
    if bundle is None:
        return False, []
    if public_key is None:
        return False, [f"{label} signature bundle requires a public key"]
    if not key_digest:
        return False, [f"{label} signature bundle requires a trusted public key digest"]
    result = CosignVerifier(public_key, cosign, key_digest).verify_bytes(payload, bundle)
    if result.ok:
        return True, []
    return False, [f"{label} signature verification failed: {result.detail}"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ch")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    verify = sub.add_parser("verify", help="verify an evidence bundle and permit")
    verify.add_argument("--bundle", required=True, type=Path)
    verify.add_argument("--permit", required=True, type=Path)
    verify.add_argument("--report-out", type=Path)
    verify.add_argument("--ledger-dir", type=Path)
    verify.add_argument("--request-id")
    verify.add_argument("--signature-bundle", type=Path)
    verify.add_argument("--public-key", type=Path)
    verify.add_argument("--public-key-digest")
    verify.add_argument("--permit-signature-bundle", type=Path)
    verify.add_argument("--permit-public-key", type=Path)
    verify.add_argument("--permit-public-key-digest")
    verify.add_argument("--cosign", default="cosign")

    why = sub.add_parser(
        "why", help="explain a decision without authorizing a merge"
    )
    why.add_argument("change")
    why.add_argument("--bundle", type=Path)
    why.add_argument("--permit", type=Path)
    why.add_argument("--policy", required=True, type=Path)
    why.add_argument("--profile", type=Path)
    why.add_argument(
        "--path", "--paths", dest="paths", action="append", default=[]
    )
    why.add_argument("--repo", type=Path)
    why.add_argument("--base")
    why.add_argument("--head")
    why.add_argument("--now")

    observe = sub.add_parser(
        "observe", help="run a read-only observe-only dry run"
    )
    observe.add_argument("--repo", required=True, type=Path)
    observe.add_argument("--policy", type=Path)
    observe.add_argument("--profile", type=Path)
    observe.add_argument("--base")
    observe.add_argument("--head")

    runtime = sub.add_parser("runtime", help="collect adopter runtime evidence")
    runtime.add_argument("--command", dest="runtime_command", required=True)
    runtime.add_argument("--out", required=True, type=Path)
    runtime.add_argument("--cwd", default=".")
    runtime.add_argument("--timeout", type=int, default=600)
    runtime.add_argument("--head")
    runtime.add_argument("--junit", type=Path)

    profile = sub.add_parser("profile", help="plan a verification profile")
    profile.add_argument("--file", required=True, type=Path)
    profile.add_argument("--cadence", required=True)
    profile.add_argument("--risk", required=True)

    execute = sub.add_parser("verify-profile", help="execute a verification profile")
    execute.add_argument("--file", required=True, type=Path)
    execute.add_argument("--cadence", required=True)
    execute.add_argument("--risk", required=True)
    execute.add_argument("--workdir", default=".")
    execute.add_argument("--head")
    execute.add_argument("--out", required=True, type=Path)
    execute.add_argument("--artifact", action="append", default=[], type=Path)

    consume = sub.add_parser("consume", help="verify and consume a permit")
    consume.add_argument("--bundle", required=True, type=Path)
    consume.add_argument("--permit", required=True, type=Path)
    consume.add_argument("--request-id", required=True)
    consume.add_argument("--ledger-dir", required=True, type=Path)
    consume.add_argument("--signature-bundle", required=True, type=Path)
    consume.add_argument("--public-key", required=True, type=Path)
    consume.add_argument("--public-key-digest", required=True)
    consume.add_argument("--permit-signature-bundle", required=True, type=Path)
    consume.add_argument("--permit-public-key", required=True, type=Path)
    consume.add_argument("--permit-public-key-digest", required=True)
    consume.add_argument("--cosign", default="cosign")

    sub.add_parser("version", help="print the version")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "verify":
        bundle_bytes, bundle = _read(args.bundle)
        permit_bytes, permit = _read(args.permit)
        errors = verify_documents(bundle, permit)
        evidence_ok, evidence_errors = _verify_signature(
            bundle_bytes,
            args.signature_bundle,
            args.public_key,
            args.public_key_digest,
            args.cosign,
            "evidence",
        )
        permit_ok, permit_errors = _verify_signature(
            permit_bytes,
            args.permit_signature_bundle,
            args.permit_public_key,
            args.permit_public_key_digest,
            args.cosign,
            "permit",
        )
        errors.extend(evidence_errors)
        errors.extend(permit_errors)
        signatures_verified = evidence_ok and permit_ok
        consumption = None
        if args.ledger_dir:
            if not args.request_id:
                parser.error("--request-id is required with --ledger-dir")
            result = LocalLedger(args.ledger_dir).lookup(permit, args.request_id)
            consumption = {
                "checked": True,
                "state": result.state,
                "consumed": result.ok and result.state == "CONSUMED",
            }
        report = build_report(
            bundle,
            permit,
            errors,
            consumption=consumption,
            signatures_verified=signatures_verified,
        )
        if args.report_out:
            write_report(args.report_out, report)
        print(json.dumps(report, indent=2, sort_keys=True))
        return report["exit_code"]

    if args.command == "consume":
        bundle_bytes, bundle = _read(args.bundle)
        permit_bytes, permit = _read(args.permit)
        errors = verify_documents(bundle, permit)
        if permit.get("phase") != "consumption":
            errors.append("permit phase is not consumption")
        evidence_ok, evidence_errors = _verify_signature(
            bundle_bytes,
            args.signature_bundle,
            args.public_key,
            args.public_key_digest,
            args.cosign,
            "evidence",
        )
        permit_ok, permit_errors = _verify_signature(
            permit_bytes,
            args.permit_signature_bundle,
            args.permit_public_key,
            args.permit_public_key_digest,
            args.cosign,
            "permit",
        )
        errors.extend(evidence_errors)
        errors.extend(permit_errors)
        if errors or not (evidence_ok and permit_ok):
            print(json.dumps({"ok": False, "state": "REFUSED", "errors": errors}, indent=2, sort_keys=True))
            return 1
        result = LocalLedger(args.ledger_dir).consume(permit, args.request_id)
        print(
            json.dumps(
                {"ok": result.ok, "state": result.state, "reason": result.reason, "record": result.record},
                indent=2,
                sort_keys=True,
            )
        )
        return 0 if result.ok else 1

    if args.command == "profile":
        try:
            planned = plan_verification(load_profile(args.file), args.cadence, args.risk)
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 2
        print(json.dumps({
            "ok": planned.ok,
            "cadence": planned.cadence,
            "risk": planned.risk,
            "selected": list(planned.selected),
            "required": list(planned.required),
            "missing": list(planned.missing),
            "blocked": planned.blocked,
            "reason": planned.reason,
        }, indent=2))
        return 0 if planned.ok else 1

    if args.command == "verify-profile":
        try:
            report = run_profile(
                load_profile(args.file),
                cadence=args.cadence,
                risk=args.risk,
                workdir=args.workdir,
                head_sha=args.head,
                out=args.out,
                artifacts=args.artifact,
            )
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 2
        print(json.dumps({"ok": report["passed"], "out": str(args.out)}, indent=2))
        return 0 if report["passed"] else 1

    if args.command == "runtime":
        try:
            result = run_runtime(
                args.runtime_command,
                out=args.out,
                cwd=args.cwd,
                timeout=args.timeout,
                head_sha=args.head,
                junit=args.junit,
            )
        except (OSError, ValueError) as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 2
        print(json.dumps({"ok": True, "passed": result["passed"], "out": str(args.out)}, indent=2))
        return 0 if result["passed"] else 1

    if args.command == "why":
        try:
            result = explain_decision(
                args.change,
                policy_path=args.policy,
                bundle_path=args.bundle,
                permit_path=args.permit,
                paths=args.paths,
                repo=args.repo,
                base=args.base,
                head=args.head,
                profile_path=args.profile,
                now=args.now,
            )
        except (OSError, ValueError, PolicyError, AuditError) as exc:
            failed = error_document("why", str(exc))
            print(json.dumps(failed, indent=2, sort_keys=True))
            return 2
        print(json.dumps(result, indent=2, sort_keys=True))
        return int(result["exit_code"])

    if args.command == "observe":
        try:
            result = observe_repo(
                args.repo,
                policy_path=args.policy,
                profile_path=args.profile,
                base=args.base,
                head=args.head,
            )
        except (OSError, ValueError, PolicyError, AuditError) as exc:
            failed = error_document("observe", str(exc))
            print(json.dumps(failed, indent=2, sort_keys=True))
            return 2
        print(json.dumps(result, indent=2, sort_keys=True))
        return int(result["exit_code"])

    print(__version__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
