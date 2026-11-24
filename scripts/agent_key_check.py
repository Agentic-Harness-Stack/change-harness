"""Verify one detached signature against one public key.

Reviewer keys are generated inside each agent's own environment. The agent signs
a fixed payload there and returns only its ``.pub`` file and the base64
signature. This tool checks that pair locally and prints the key id that belongs
in the roster, so a broken or shared key is caught before the registry ceremony.

It never reads a private key and never writes one.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

Runner = Callable[..., object]


class KeyCheckError(RuntimeError):
    """The inputs are unreadable, unsafe, or malformed."""


def key_id(public_key: Path | str) -> str:
    """The roster key id: sha256 of the public-key bytes, lowercase hex."""

    data = Path(public_key).read_bytes()
    if b"PRIVATE KEY" in data:
        raise KeyCheckError("public key file contains private key material")
    if not data.strip():
        raise KeyCheckError("public key file is empty")
    return hashlib.sha256(data).hexdigest()


def load_signature(path: Path | str) -> bytes:
    text = Path(path).read_text(encoding="utf-8-sig").strip()
    try:
        raw = base64.b64decode(text, validate=True)
    except ValueError as exc:
        raise KeyCheckError("signature is not valid base64") from exc
    if not raw:
        raise KeyCheckError("signature is empty")
    return raw


def verify(
    *,
    public_key: Path | str,
    payload: Path | str,
    signature: Path | str,
    cosign: str = "cosign",
    runner: Runner | None = None,
) -> bool:
    payload_path = Path(payload)
    if not payload_path.is_file():
        raise KeyCheckError(f"payload does not exist: {payload_path}")
    key_id(public_key)
    raw = load_signature(signature)
    run = runner or subprocess.run
    with tempfile.TemporaryDirectory() as tmp:
        signature_path = Path(tmp) / "signature"
        signature_path.write_bytes(raw)
        completed = run(
            [
                cosign,
                "verify-blob",
                "--key",
                str(public_key),
                "--signature",
                str(signature_path),
                "--insecure-ignore-tlog=true",
                str(payload_path),
            ],
            capture_output=True,
            check=False,
        )
    return getattr(completed, "returncode", 1) == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-key-check")
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--payload", required=True, type=Path)
    parser.add_argument("--signature", required=True, type=Path)
    parser.add_argument("--cosign", default="cosign")
    args = parser.parse_args(argv)
    try:
        identifier = key_id(args.public_key)
        verified = verify(
            public_key=args.public_key,
            payload=args.payload,
            signature=args.signature,
            cosign=args.cosign,
        )
    except KeyCheckError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    except OSError as exc:
        print(json.dumps({"ok": False, "error": f"cannot read input: {exc}"}, indent=2), file=sys.stderr)
        return 2
    print(json.dumps({"ok": verified, "key_id": identifier}, indent=2))
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
