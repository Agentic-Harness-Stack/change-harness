"""Initialize or migrate the control-plane store schema.

The service entrypoint opens the store lazily during application startup. A
deployment upgrade needs the schema step to finish before the new pods roll
out, so this module is the separate, non-server process the Helm migration Job
runs with the same image.

It performs no network I/O, starts no server, and reads no secret material. The
store path comes from ``--store`` or the same environment names the service
accepts.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .persistence import Store

STORE_ENV = (
    "CHANGE_HARNESS_STORE",
    "CHANGE_HARNESS_STORE_PATH",
    "CONTROL_PLANE_STORE",
)


def _configured_store() -> str:
    for name in STORE_ENV:
        value = os.environ.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="change-harness-control-plane-migrate",
        description="Initialize or migrate the control-plane SQLite store.",
    )
    parser.add_argument(
        "--store",
        default="",
        help=(
            "store database path; defaults to CHANGE_HARNESS_STORE, "
            "CHANGE_HARNESS_STORE_PATH, or CONTROL_PLANE_STORE"
        ),
    )
    args = parser.parse_args(argv)
    path = args.store.strip() or _configured_store()
    if not path:
        print(
            json.dumps(
                {
                    "ok": False,
                    "action": "migrate",
                    "error": "a store path is required",
                }
            ),
            file=sys.stderr,
        )
        return 2
    try:
        with Store(path) as store:
            store.initialize()
            schema_version = store.schema_version
    except Exception:
        print(
            json.dumps(
                {
                    "ok": False,
                    "action": "migrate",
                    "error": "store initialization failed",
                }
            ),
            file=sys.stderr,
        )
        return 2
    print(
        json.dumps(
            {
                "ok": True,
                "action": "migrate",
                "schema_version": schema_version,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
