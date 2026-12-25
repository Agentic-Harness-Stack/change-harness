#!/usr/bin/env python3
"""Read-only Gerrit preflight for private deployments.

The tool resolves a gitweb URL, clone remote, or ``.gitreview`` into a
canonical project and probes only read endpoints: authenticated account,
project config, labels, submit requirements, and the Checks plugin.  It never
votes, comments, submits, or writes repository files, and it never prints
credentials or response bodies.

Usage::

    PYTHONPATH=src python3 tools/gerrit_preflight.py \\
        --web-url 'https://gerrit.example.test/gitweb?p=team%2Fproject.git;a=summary' \\
        --json

Credentials are read from ``CHANGE_HARNESS_GERRIT_USERNAME`` and
``CHANGE_HARNESS_GERRIT_HTTP_PASSWORD`` (or ``--username-env`` /
``--password-env``).  Exit codes: ``0`` no blockers, ``1`` blockers reported,
``2`` input or transport failure.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from change_harness.hosts.gerrit_preflight import (
    REPORT_SCHEMA,
    UrllibGerritTransport,
    preflight_document,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only Gerrit capability preflight"
    )
    parser.add_argument("--web-url", help="Gerrit Web or gitweb URL")
    parser.add_argument("--remote", help="Gerrit clone remote (HTTPS/SSH/scp)")
    parser.add_argument("--project", help="Explicit Gerrit project path")
    parser.add_argument(
        "--repo",
        help="Checkout directory containing .gitreview (default: cwd)",
    )
    parser.add_argument("--base-url", help="Explicit Gerrit origin URL")
    parser.add_argument("--change", help="Optional change number to inspect")
    parser.add_argument(
        "--label", default="Verified", help="Configured verdict label"
    )
    parser.add_argument(
        "--checker-uuid",
        default=None,
        help="Configured Gerrit Checks checker UUID (SCHEME:ID)",
    )
    parser.add_argument(
        "--username-env",
        default="CHANGE_HARNESS_GERRIT_USERNAME",
        help="Environment variable holding the Gerrit username",
    )
    parser.add_argument(
        "--password-env",
        default="CHANGE_HARNESS_GERRIT_HTTP_PASSWORD",
        help="Environment variable holding the Gerrit HTTP password",
    )
    parser.add_argument("--ca-bundle", help="Private CA bundle path")
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit stable JSON (the default output is also JSON)",
    )
    return parser


def preflight(args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    root = Path(args.repo).expanduser() if args.repo else Path.cwd()
    remote_value = args.web_url or args.remote
    try:
        transport = UrllibGerritTransport(
            timeout=args.timeout, ca_bundle=args.ca_bundle
        )
    except ValueError as exc:
        return 2, {
            "schema": REPORT_SCHEMA,
            "read_only": True,
            "ok": False,
            "error": {"code": "preflight_failed", "message": str(exc)},
        }
    return preflight_document(
        remote_value=remote_value,
        root=root,
        project=args.project,
        web_base_url=args.base_url,
        transport=transport,
        username=_env_value(args.username_env),
        http_password=_env_value(args.password_env),
        label=args.label,
        checker_uuid=args.checker_uuid,
        change_id=args.change,
    )


def _env_value(name: str) -> str | None:
    value = os.environ.get(name)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    status, document = preflight(args)
    document.setdefault("ok", status == 0)
    print(
        json.dumps(
            document,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    return status


if __name__ == "__main__":
    raise SystemExit(main())
