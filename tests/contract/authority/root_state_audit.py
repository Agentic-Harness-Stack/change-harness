#!/usr/bin/env python3
"""Read-only audit of the current root artifacts and their documented state.

This does not inspect private keys, sign anything, or change authority. It
checks public artifact consistency and reports whether the repository is on the
historical/no-active-root bootstrap path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]


def _fingerprint(public_key_path: Path) -> str:
    der = subprocess.check_output(
        ["openssl", "pkey", "-pubin", "-in", str(public_key_path), "-outform", "DER"],
        stderr=subprocess.DEVNULL,
    )
    raw = hashlib.sha256(der).hexdigest()
    return ":".join(raw[i : i + 2] for i in range(0, len(raw), 2))


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def build_report(repo: Path = REPO_ROOT) -> dict[str, object]:
    root = repo / "root"
    trustees_path = root / "trustees.yaml"
    public_path = root / "trustees.public.pem"
    policy_path = root / "trust-policy.json"
    bundle_path = root / "trust-policy.bundle"
    authority_path = root / "authority.yaml"
    c0_lock = root / "c0.lock"
    limitations = repo / "docs/operations/root/root-limitations.md"
    adr0037 = repo / "docs/adr/0037-no-root-reference-bootstrap.md"

    trustees = _load_yaml(trustees_path) if trustees_path.is_file() else {}
    policy = json.loads(policy_path.read_text()) if policy_path.is_file() else {}
    authority = _load_yaml(authority_path) if authority_path.is_file() else {}
    actual = _fingerprint(public_path) if public_path.is_file() else None
    declared = None
    if trustees.get("trustees"):
        declared = trustees["trustees"][0].get("fingerprint")
    policy_fp = policy.get("root_fingerprint")
    limitations_text = limitations.read_text(encoding="utf-8").lower() if limitations.is_file() else ""
    adr_text = adr0037.read_text(encoding="utf-8").lower() if adr0037.is_file() else ""
    signer_documented_unavailable = (
        "no active root private key" in adr_text
        or "no active root key" in limitations_text
    )

    errors: list[str] = []
    if not trustees_path.is_file():
        errors.append("root/trustees.yaml missing")
    if not public_path.is_file():
        errors.append("root/trustees.public.pem missing")
    if not policy_path.is_file():
        errors.append("root/trust-policy.json missing")
    if actual and declared and actual.lower() != str(declared).lower():
        errors.append("trustees.yaml fingerprint does not match public key")
    if actual and policy_fp and actual.lower() != str(policy_fp).lower():
        errors.append("trust-policy.json root_fingerprint does not match public key")
    if not bundle_path.is_file():
        errors.append("root/trust-policy.bundle missing")

    if not actual:
        state = "no-public-root"
    elif signer_documented_unavailable:
        state = "historical-root-no-active-signer"
    else:
        state = "public-root-present-signer-unverified"

    return {
        "schema": "change-harness/root-state-audit/v0.1",
        "state": state,
        "public_root_present": bool(actual),
        "trust_policy_signed_bundle_present": bundle_path.is_file(),
        "fingerprint": actual,
        "trustees_fingerprint": declared,
        "policy_root_fingerprint": policy_fp,
        "profile": {
            "mode": trustees.get("mode"),
            "threshold": trustees.get("threshold"),
            "trustees": len(trustees.get("trustees") or []),
        },
        "current_authority_mode": (authority.get("autonomy") or {}).get("current_mode"),
        "current_risk_ceiling": (authority.get("autonomy") or {}).get("current_risk_ceiling"),
        "c0_lock_present": c0_lock.is_file(),
        "external_anchor_present": False,
        "consumer_readoption_present": False,
        "signer_available": False if signer_documented_unavailable else None,
        "errors": errors,
        "notes": [
            "Read-only audit; it does not read private keys.",
            "This repository is not on a live root path if state is historical-root-no-active-signer.",
            "A new root after loss is a new deployment root, not an in-place recovery.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO_ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = build_report(args.repo)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"state: {report['state']}")
        print(f"fingerprint: {report['fingerprint']}")
        print(f"profile: {report['profile']}")
        print(f"authority: {report['current_authority_mode']} / {report['current_risk_ceiling']}")
        print(f"c0.lock: {report['c0_lock_present']} external-anchor: {report['external_anchor_present']}")
        print(f"signer-available: {report['signer_available']}")
        for error in report["errors"]:
            print(f"error: {error}", file=sys.stderr)
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
