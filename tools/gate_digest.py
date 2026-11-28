#!/usr/bin/env python3
"""Recompute a directory digest exactly as scripts/check_trust_policy.py does.

Why this exists
---------------
``root/gates.lock`` records ``gate_scripts_digest`` and ``gate_workflows_digest``
over two file sets. Editing a pinned file necessarily changes the digest, so the
lock must be regenerated on the final tree. This is the same algorithm as
``check_trust_policy.directory_digest`` (path, NUL, CRLF-normalized bytes, in
sorted order) written out so the value can be checked independently of the gate
script it is meant to protect.

Usage
-----
    python3 tools/gate_digest.py --root . workflows
    python3 tools/gate_digest.py --root . scripts
    python3 tools/gate_digest.py --root . workflows --expect sha256:efaa...
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

GATE_WORKFLOW_FILES = (
    ".github/workflows/change-harness-pr.yml",
    ".github/workflows/change-harness-verify.yml",
    ".github/workflows/change-harness-verdict.yml",
    ".github/workflows/change-harness-enforce.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/evidence.yml",
    ".github/workflows/policy-shadow.yml",
    ".github/workflows/verdict.yml",
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def gate_script_files() -> tuple[str, ...]:
    """Read the script set from the gate script so the two cannot disagree."""
    import importlib.util

    path = REPO_ROOT / "scripts" / "check_trust_policy.py"
    spec = importlib.util.spec_from_file_location("check_trust_policy_digest", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise SystemExit(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return tuple(module.GATE_SCRIPT_FILES)


def directory_digest(root: Path, files: tuple[str, ...]) -> str:
    hasher = hashlib.sha256()
    for relative in sorted(files):
        target = root / relative
        if not target.is_file():
            raise SystemExit(f"missing pinned file: {relative}")
        hasher.update(relative.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(target.read_bytes().replace(b"\r\n", b"\n"))
    return "sha256:" + hasher.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("set", choices=("workflows", "scripts"))
    parser.add_argument(
        "--expect",
        default=None,
        help="compare against this digest; exit 1 on mismatch",
    )
    args = parser.parse_args(argv)
    root = args.root.resolve()
    files = GATE_WORKFLOW_FILES if args.set == "workflows" else gate_script_files()
    digest = directory_digest(root, files)
    print(digest)
    if args.expect is not None and args.expect != digest:
        print(f"expected {args.expect}, got {digest}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
