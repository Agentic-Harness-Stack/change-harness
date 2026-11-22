from __future__ import annotations

import argparse
import json
from pathlib import Path

from change_harness.permit import build_permit


def main() -> int:
    parser = argparse.ArgumentParser(prog="permit-issue")
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--ttl-seconds", type=int, default=600)
    parser.add_argument("--merge-group-ref")
    args = parser.parse_args()
    bundle = json.loads(args.bundle.read_text(encoding="utf-8-sig"))
    permit = build_permit(
        bundle,
        ttl_seconds=args.ttl_seconds,
        merge_group_ref=args.merge_group_ref,
    )
    args.out.write_text(json.dumps(permit, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "permit_id": permit["permit_id"], "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
