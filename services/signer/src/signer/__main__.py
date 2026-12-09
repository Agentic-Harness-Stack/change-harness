"""Standalone entrypoint for the Change Harness signer."""

from __future__ import annotations

import argparse
import json
import sys

from . import (
    DEFAULT_GITHUB_API_BASE,
    SignerConfigError,
    build_from_env,
    serve,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="change-harness-signer",
        description="App-key signer for the Change Harness control plane",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate configuration without binding a socket",
    )
    args = parser.parse_args(argv)
    try:
        service, host, port = build_from_env()
    except SignerConfigError as error:
        print(
            json.dumps(
                {"ok": False, "error": {"code": "configuration_error"}},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        print(str(error), file=sys.stderr)
        return 2
    if args.check:
        print(
            json.dumps(
                {
                    "ok": True,
                    "app_id": service.app_id,
                    "api_base": DEFAULT_GITHUB_API_BASE,
                    "host": host,
                    "port": port,
                },
                sort_keys=True,
            )
        )
        return 0
    serve(service, host, port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
