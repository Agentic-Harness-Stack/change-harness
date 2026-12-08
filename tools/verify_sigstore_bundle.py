#!/usr/bin/env python3
"""Verify a cosign/Sigstore blob bundle in an explicit transparency mode.

The mode is not cosmetic:

- ``offline`` accepts a signed blob without a transparency-log inclusion proof
  (cosign ``--insecure-ignore-tlog=true``).
- ``online`` requires the bundle's Rekor inclusion proof; the flag is omitted.

The tool never lowers the mode silently and never becomes an admission authority.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence


class VerifyError(RuntimeError):
    """The verification could not be run."""


def _binary(path: str) -> str:
    found = shutil.which(path)
    if found is not None:
        return found
    candidate = Path(path)
    if candidate.is_file():
        return str(candidate)
    raise VerifyError(f"cosign binary not found: {path}")


def verify(
    cosign: str,
    *,
    input_path: Path,
    key: Path,
    bundle: Path,
    mode: str,
    timeout: int = 60,
) -> None:
    if mode not in ("offline", "online"):
        raise VerifyError("mode must be offline or online")
    for path, label in ((input_path, "input"), (key, "public key"), (bundle, "bundle")):
        if not path.is_file():
            raise VerifyError(f"{label} not found: {path}")
    command = [_binary(cosign), "verify-blob", "--key", str(key), "--bundle", str(bundle)]
    if mode == "offline":
        command.append("--insecure-ignore-tlog=true")
    command.append(str(input_path))
    completed = subprocess.run(
        command, capture_output=True, text=True, check=False, timeout=timeout
    )
    if completed.returncode != 0:
        message = (completed.stderr or completed.stdout or "cosign verification failed").strip()
        raise VerifyError(message.splitlines()[0][:500])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--mode", choices=("offline", "online"), required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        verify(
            args.cosign,
            input_path=args.input,
            key=args.key,
            bundle=args.bundle,
            mode=args.mode,
        )
    except (VerifyError, OSError, subprocess.SubprocessError) as exc:
        if args.json:
            sys.stdout.write(
                json.dumps(
                    {
                        "ok": False,
                        "mode": args.mode,
                        "input": str(args.input),
                        "error": str(exc),
                    },
                    indent=2,
                    sort_keys=True,
                )
                + "\n"
            )
        else:
            sys.stderr.write(f"sigstore verify: {exc}\n")
        return 1 if isinstance(exc, VerifyError) and "verification failed" in str(exc) else 2
    document = {"ok": True, "mode": args.mode, "input": str(args.input), "error": ""}
    if args.json:
        sys.stdout.write(json.dumps(document, indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write(f"sigstore verify ok ({args.mode}): {args.input}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
