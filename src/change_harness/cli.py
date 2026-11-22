"""Minimal CLI surface for the design-stage skeleton."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ch")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")

    verify = sub.add_parser("verify", help="verify an evidence bundle and permit")
    verify.add_argument("--bundle", required=True)
    verify.add_argument("--permit", required=True)
    verify.add_argument("--repo")

    why = sub.add_parser("why", help="explain a decision")
    why.add_argument("change")

    observe = sub.add_parser("observe", help="run in observe-only mode")
    observe.add_argument("--repo", required=True)

    sub.add_parser("version", help="print the version")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in {"verify", "why", "observe"}:
        parser.error(f"{args.command} is not implemented in the design-stage skeleton")
    print(__version__)
    return 0
