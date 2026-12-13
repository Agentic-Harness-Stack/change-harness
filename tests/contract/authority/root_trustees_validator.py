#!/usr/bin/env python3
"""Validate a proposed root trustees file before a root ceremony commit.

Read-only: it checks the public trustees document and public key files. It does
not read private keys, sign, or change authority. A 2-of-3 root must have three
distinct trustee/key/fingerprint tuples and three distinct public key files.
"""

from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

import yaml

PLACEHOLDERS = ("REPLACE", "TODO", "CHANGEME", "EXAMPLE")


def _fingerprint(path: Path) -> str:
    der = subprocess.check_output(
        ["openssl", "pkey", "-pubin", "-in", str(path), "-outform", "DER"],
        stderr=subprocess.DEVNULL,
    )
    raw = hashlib.sha256(der).hexdigest()
    return ":".join(raw[i : i + 2] for i in range(0, len(raw), 2))


def validate(trustees_path: Path, repo: Path) -> list[str]:
    errors: list[str] = []
    if not trustees_path.is_file():
        return [f"trustees file missing: {trustees_path}"]
    document = yaml.safe_load(trustees_path.read_text(encoding="utf-8")) or {}
    if document.get("schema") != "change-harness/root-trustees/v0.1":
        errors.append("schema must be change-harness/root-trustees/v0.1")
    if document.get("mode") != "threshold":
        errors.append("mode must be threshold for a 2-of-3 root")
    if document.get("threshold") != 2:
        errors.append("threshold must be 2 for a 2-of-3 root")
    trustees = document.get("trustees") or []
    if len(trustees) != 3:
        errors.append("exactly 3 trustees are required")
    seen_ids: set[str] = set()
    seen_keys: set[str] = set()
    seen_fingerprints: set[str] = set()
    seen_files: set[str] = set()
    for trustee in trustees:
        trustee_id = str(trustee.get("id", ""))
        key_id = str(trustee.get("key_id", ""))
        fingerprint = str(trustee.get("fingerprint", ""))
        public_file = str(trustee.get("public_key_file", ""))
        if not trustee_id or any(token in trustee_id.upper() for token in PLACEHOLDERS):
            errors.append("trustee id is missing or a placeholder")
        if not key_id or any(token in key_id.upper() for token in PLACEHOLDERS):
            errors.append(f"trustee {trustee_id or '?'} key_id is missing or a placeholder")
        if not fingerprint or any(token in fingerprint.upper() for token in PLACEHOLDERS):
            errors.append(f"trustee {trustee_id or '?'} fingerprint is missing or a placeholder")
        if not public_file:
            errors.append(f"trustee {trustee_id or '?'} has no public_key_file")
            continue
        if public_file in seen_files:
            errors.append(f"public_key_file is reused: {public_file}")
        seen_files.add(public_file)
        path = repo / public_file
        if not path.is_file():
            errors.append(f"public key file missing: {public_file}")
            continue
        actual = _fingerprint(path)
        if actual.lower() != fingerprint.lower():
            errors.append(
                f"fingerprint mismatch for {trustee_id or public_file}: "
                f"{actual} != {fingerprint}"
            )
        if trustee_id in seen_ids:
            errors.append(f"duplicate trustee id: {trustee_id}")
        if key_id in seen_keys:
            errors.append(f"duplicate key_id: {key_id}")
        if actual in seen_fingerprints:
            errors.append(f"duplicate public key/fingerprint: {actual}")
        seen_ids.add(trustee_id)
        seen_keys.add(key_id)
        seen_fingerprints.add(actual)
        roles = set(trustee.get("roles") or [])
        for role in ("root", "c0-approver", "revoker", "freeze"):
            if role not in roles:
                errors.append(f"trustee {trustee_id or '?'} lacks role {role}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trustees", type=Path, default=Path("root/trustees.yaml"))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    errors = validate(args.trustees, args.repo)
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1
    print("root trustees: OK (2-of-3, distinct public keys/fingerprints)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
