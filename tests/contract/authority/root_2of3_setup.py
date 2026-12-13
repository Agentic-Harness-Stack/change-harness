#!/usr/bin/env python3
"""Interactive offline helper to create three root keys and a 2-of-3 candidate.

Run on the trusted/offline host, not in CI. It generates three cosign root
keypairs outside the repository, writes three distinct public keys and a
candidate trustees YAML, validates the public candidate, and never signs a
policy/manifest or replaces the old root.

The owner must review and commit only the public files in a C0 change.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
VALIDATOR = REPO_ROOT / "tests/contract/authority/root_trustees_validator.py"
KEYGEN = REPO_ROOT / "scripts/ceremony/root_keygen.mjs"


def _fingerprint(path: Path) -> str:
    der = subprocess.check_output(
        ["openssl", "pkey", "-pubin", "-in", str(path), "-outform", "DER"],
        stderr=subprocess.DEVNULL,
    )
    raw = hashlib.sha256(der).hexdigest()
    return ":".join(raw[i : i + 2] for i in range(0, len(raw), 2))


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _build_document(public_names: list[str], fingerprints: list[str], key_ids: list[str], trustee_ids: list[str]) -> dict:
    return {
        "schema": "change-harness/root-trustees/v0.1",
        "mode": "threshold",
        "threshold": 2,
        "trustees": [
            {
                "id": trustee_id,
                "kind": "human",
                "key_id": key_id,
                "public_key_file": f"root/{public_name}",
                "fingerprint": fingerprint,
                "key_custody": "offline-hardware",
                "backup": "encrypted-offline",
                "roles": ["root", "c0-approver", "revoker", "freeze"],
            }
            for trustee_id, public_name, fingerprint, key_id in zip(
                trustee_ids, public_names, fingerprints, key_ids
            )
        ],
        "notes": "Generated offline by root_2of3_setup.py; review before committing. Private keys stay outside the repository.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO_ROOT)
    parser.add_argument("--key-dir", type=Path, required=True, help="outside repo; three private keys")
    parser.add_argument("--out-dir", type=Path, default=Path("root"), help="repo-relative public output dir")
    parser.add_argument("--candidate", type=Path, default=Path("root/trustees.2of3.yaml"))
    parser.add_argument("--trustee", action="append", required=True, help="three trustee ids, e.g. --trustee alice --trustee bob --trustee carol")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    key_dir = args.key_dir.resolve()
    if len(args.trustee) != 3:
        parser.error("exactly three --trustee ids are required")
    if len(set(args.trustee)) != 3:
        parser.error("trustee ids must be distinct")
    if _inside(key_dir, repo):
        parser.error("--key-dir must be outside the repository")
    out_dir = repo / args.out_dir
    candidate = repo / args.candidate
    public_names = [f"trustees.{name}.pub" for name in args.trustee]
    public_paths = [out_dir / name for name in public_names]
    key_paths = [key_dir / f"{name}.key" for name in args.trustee]
    key_ids = [f"root-2026-{name}" for name in args.trustee]

    print("Root 2-of-3 plan")
    print(f"  repo:      {repo}")
    print(f"  key dir:   {key_dir} (outside repo)")
    print(f"  trustee:   {', '.join(args.trustee)}")
    for key, public in zip(key_paths, public_paths):
        print(f"  key:       {key} -> {public.relative_to(repo)}")
    print(f"  candidate: {candidate.relative_to(repo)}")
    if args.dry_run:
        print("dry run: no key generated, no file written")
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    if candidate.exists() or any(path.exists() for path in public_paths):
        parser.error("refusing to overwrite existing candidate/public keys")
    key_dir.mkdir(parents=True, exist_ok=True, mode=0o700)

    fingerprints: list[str] = []
    for trustee_id, key_path, public_path in zip(args.trustee, key_paths, public_paths):
        passphrase = getpass.getpass(f"root key passphrase for {trustee_id} (>=16 chars, not echoed): ")
        if len(passphrase) < 16:
            print("passphrase must be at least 16 characters", file=sys.stderr)
            return 1
        cmd = [
            "node",
            str(KEYGEN),
            "--passphrase-stdin",
            "--key-out",
            str(key_path),
            "--public-out",
            str(public_path),
        ]
        result = subprocess.run(cmd, input=passphrase + "\n", text=True, capture_output=True)
        if result.returncode != 0:
            print((result.stderr or result.stdout or "root_keygen failed").strip(), file=sys.stderr)
            return 1
        fingerprint = _fingerprint(public_path)
        fingerprints.append(fingerprint)
        print(f"  {trustee_id}: {fingerprint}")

    document = _build_document(public_names, fingerprints, key_ids, args.trustee)
    candidate.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    validate = subprocess.run(
        [
            sys.executable,
            str(VALIDATOR),
            "--trustees",
            str(candidate),
            "--repo",
            str(repo),
        ],
        text=True,
        capture_output=True,
    )
    if validate.returncode != 0:
        print(validate.stderr or validate.stdout, file=sys.stderr)
        return 1
    print(validate.stdout.strip())
    print("\nCandidate written. Do not commit yet:")
    print("1. Archive the old root public/fingerprint as historical evidence.")
    print("2. Review the three public keys and candidate trustees file.")
    print("3. Replace root/trustees.yaml in one C0 change, then sign the new trust policy/manifest with 2-of-3.")
    print("4. Never copy private keys or passphrases into the repository/CI/agent context.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
