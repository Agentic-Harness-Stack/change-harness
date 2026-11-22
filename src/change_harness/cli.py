"""Minimal CLI surface for the design-stage skeleton."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .ledger import LocalLedger
from .report import build_report, write_report
from .signature import CosignVerifier
from .verify import verify_files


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
    verify.add_argument("--cosign", default="cosign")

    why = sub.add_parser("why", help="explain a decision")
    why.add_argument("change")

    observe = sub.add_parser("observe", help="run in observe-only mode")
    observe.add_argument("--repo", required=True)

    consume = sub.add_parser("consume", help="consume a permit in the local ledger")
    consume.add_argument("--permit", required=True, type=Path)
    consume.add_argument("--request-id", required=True)
    consume.add_argument("--ledger-dir", required=True, type=Path)

    sub.add_parser("version", help="print the version")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "verify":
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
        permit = json.loads(args.permit.read_text(encoding="utf-8"))
        errors = verify_files(args.bundle, args.permit)
        signatures_verified = False
        if args.signature_bundle:
            if not args.public_key:
                parser.error("--public-key is required with --signature-bundle")
            signature = CosignVerifier(args.public_key, args.cosign).verify(args.bundle, args.signature_bundle)
            signatures_verified = signature.ok
            if not signature.ok:
                errors.append(f"signature verification failed: {signature.detail}")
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
        permit = json.loads(args.permit.read_text(encoding="utf-8"))
        result = LocalLedger(args.ledger_dir).consume(permit, args.request_id)
        report = {
            "ok": result.ok,
            "state": result.state,
            "reason": result.reason,
            "record": result.record,
        }
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if result.ok else 1

    if args.command in {"why", "observe"}:
        parser.error(f"{args.command} is not implemented in the design-stage skeleton")

    print(__version__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
