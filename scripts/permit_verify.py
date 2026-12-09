from __future__ import annotations

import argparse
import json
from pathlib import Path

from change_harness.verification.signature import CosignVerifier, public_key_digest


def main() -> int:
    parser = argparse.ArgumentParser(prog="permit-verify")
    parser.add_argument("--permit", required=True, type=Path)
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument("--public-key-digest", required=True)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--cosign", default="cosign")
    args = parser.parse_args()
    result = CosignVerifier(args.public_key, args.cosign, args.public_key_digest).verify(args.permit, args.bundle)
    print(json.dumps({"ok": result.ok, "detail": result.detail, "key_digest": public_key_digest(args.public_key)}, indent=2))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
