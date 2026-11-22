"""Minimal CLI surface for the design-stage skeleton."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .ledger import LocalLedger
from .verify import verify_files


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ch")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    verify = sub.add_parser("verify", help="verify an evidence bundle and permit")
    verify.add_argument("--bundle", required=True, type=Path)
    verify.add_argument("--permit", required=True, type=Path)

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
        errors = verify_files(args.bundle, args.permit)
        report = {
            "ok": not errors,
            "scope": "structural-only; signatures are not cryptographically verified yet",
            "errors": errors,
        }
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if not errors else 1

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
