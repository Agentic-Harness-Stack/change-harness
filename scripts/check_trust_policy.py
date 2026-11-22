from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path


def file_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def gate_digest(text: str, name: str) -> str:
    match = re.search(rf"^\s*{re.escape(name)}:\s*(\S+)\s*$", text, re.MULTILINE)
    if not match:
        raise SystemExit(f"missing {name} in gates.lock")
    return match.group(1)


def main() -> int:
    parser = argparse.ArgumentParser(prog="check-trust-policy")
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--gates", required=True, type=Path)
    parser.add_argument("--evidence-pub", required=True, type=Path)
    parser.add_argument("--permit-pub", required=True, type=Path)
    parser.add_argument("--now")
    args = parser.parse_args()
    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    gates = args.gates.read_text(encoding="utf-8")
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(UTC)
    valid_until = datetime.fromisoformat(str(policy["valid_until"]).replace("Z", "+00:00"))
    if valid_until <= now:
        raise SystemExit("trust policy is expired")
    evidence_digest = file_digest(args.evidence_pub)
    permit_digest = file_digest(args.permit_pub)
    if evidence_digest == permit_digest:
        raise SystemExit("evidence and permit keys must differ")
    checks = {
        "evidence-policy": evidence_digest == policy["evidence"]["digest"],
        "permit-policy": permit_digest == policy["permit"]["digest"],
        "evidence-gates": gate_digest(gates, "evidence_public_key_digest") == evidence_digest,
        "permit-gates": gate_digest(gates, "permit_public_key_digest") == permit_digest,
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print(json.dumps({"ok": False, "failed": failed}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "evidence": evidence_digest, "permit": permit_digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
