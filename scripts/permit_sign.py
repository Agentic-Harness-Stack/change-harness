from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(prog="permit-sign")
    parser.add_argument("--permit", required=True, type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--signing-config", required=True, type=Path)
    parser.add_argument("--cosign", default="cosign")
    args = parser.parse_args()
    if not os.environ.get("COSIGN_PASSWORD"):
        raise SystemExit("COSIGN_PASSWORD is required")
    result = subprocess.run(
        [
            args.cosign,
            "sign-blob",
            "--key",
            str(args.key),
            "--bundle",
            str(args.bundle),
            "--signing-config",
            str(args.signing_config),
            str(args.permit),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise SystemExit((result.stderr or result.stdout).strip()[:1000])
    print(json.dumps({"ok": True, "permit": str(args.permit), "bundle": str(args.bundle)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
