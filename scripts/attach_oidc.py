from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(prog="attach-oidc")
    parser.add_argument("--in", dest="source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--token-file", required=True, type=Path)
    args = parser.parse_args()
    evidence = json.loads(args.source.read_text(encoding="utf-8-sig"))
    if evidence.get("schema") != "change-harness/evidence-bundle/v0.1":
        raise SystemExit("unexpected evidence schema")
    if not isinstance(evidence.get("ci_oidc"), dict):
        raise SystemExit("evidence has no ci_oidc object")
    token = args.token_file.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit("empty OIDC token")
    evidence["ci_oidc"]["token"] = token
    evidence["ci_oidc"].pop("verified", None)
    args.out.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
