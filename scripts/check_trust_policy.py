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


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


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
    parser.add_argument("--trustees", required=True, type=Path)
    parser.add_argument("--now")
    args = parser.parse_args()
    repo = args.gates.resolve().parent.parent
    policy = json.loads(args.policy.read_text(encoding="utf-8"))
    gates = args.gates.read_text(encoding="utf-8")
    now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(UTC)
    valid_from = parse_time(str(policy["valid_from"]))
    valid_until = parse_time(str(policy["valid_until"]))
    if now < valid_from:
        raise SystemExit("trust policy is not yet valid")
    if valid_until <= now:
        raise SystemExit("trust policy is expired")
    evidence_digest = file_digest(args.evidence_pub)
    permit_digest = file_digest(args.permit_pub)
    if evidence_digest == permit_digest:
        raise SystemExit("evidence and permit keys must differ")
    trustees = args.trustees.read_text(encoding="utf-8")
    root_fingerprint = re.search(r"fingerprint:\s*\"?([0-9a-f:]+)\"?", trustees)
    schema_pins = {
        "change-contract": repo / "spec/v0.1/change-contract.schema.json",
        "evidence-bundle": repo / "spec/v0.1/evidence-bundle.schema.json",
        "merge-permit": repo / "spec/v0.1/merge-permit.schema.json",
        "policy-decision": repo / "spec/v0.1/policy-decision.schema.json",
        "receipt": repo / "spec/v0.1/receipt.schema.json",
        "root-approval": repo / "spec/v0.1/root-approval.schema.json",
    }
    checks = {
        "evidence-policy": evidence_digest == policy["evidence"]["digest"],
        "permit-policy": permit_digest == policy["permit"]["digest"],
        "evidence-gates": gate_digest(gates, "evidence_public_key_digest") == evidence_digest,
        "permit-gates": gate_digest(gates, "permit_public_key_digest") == permit_digest,
        "root-fingerprint": bool(root_fingerprint) and root_fingerprint.group(1) == policy["root_fingerprint"],
        "verifier-pin": gate_digest(gates, "verifier_digest") == file_digest(repo / "src/change_harness/verify.py"),
    }
    for name, path in schema_pins.items():
        checks[f"schema-{name}"] = gate_digest(gates, name) == file_digest(path)
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print(json.dumps({"ok": False, "failed": failed}, indent=2), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "evidence": evidence_digest, "permit": permit_digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
