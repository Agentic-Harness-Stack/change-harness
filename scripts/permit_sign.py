from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path


def _refuse(message: str) -> int:
    """Report an unusable input or tool as exit 2, without a traceback.

    Exit 1 already means "the signature, payload, or digest is wrong"
    (docs/operations/r1/r1-root-agent.md). A missing password, an unavailable
    cosign, or a cosign whose output cannot be decoded is a different class:
    the signer could not run. Collapsing it into exit 1 makes an environment
    failure look like a signing verdict. An unexpected exception (a programming
    error) still propagates; only the input/tooling boundary is translated.
    """

    print(json.dumps({"ok": False, "error": message}, indent=2), file=sys.stderr)
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(prog="permit-sign")
    parser.add_argument("--permit", required=True, type=Path)
    parser.add_argument("--key", required=True, type=Path)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--signing-config", required=True, type=Path)
    parser.add_argument("--cosign", default="cosign")
    args = parser.parse_args()
    if not os.environ.get("COSIGN_PASSWORD"):
        return _refuse("COSIGN_PASSWORD is required")
    try:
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
    except (OSError, UnicodeError) as exc:
        # FileNotFoundError (cosign absent) is an OSError; a cosign whose
        # stdout/stderr is not UTF-8 raises UnicodeDecodeError (UnicodeError).
        # Both mean "the signer could not run", never a verdict about the
        # permit. Unexpected exceptions still propagate.
        return _refuse(f"signing could not run: {exc}")
    if result.returncode != 0:
        raise SystemExit((result.stderr or result.stdout).strip()[:1000])
    print(json.dumps({"ok": True, "permit": str(args.permit), "bundle": str(args.bundle)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
