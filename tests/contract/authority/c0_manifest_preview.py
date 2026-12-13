#!/usr/bin/env python3
"""Read-only preview of the C0-C manifest and C0-S policy scope.

This does not write root/c0.lock or change authority. It is a design aid for
Phase 2: it lists the candidate C0-C paths (root/kernel/merge/oracle) and the
candidate C0-S policy/schema paths, with hashes and duplicate detection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

C0_C_PATTERNS = (
    "root/**",
    ".github/workflows/**",
    "gate/**",
    "src/change_harness/verification/**",
    "src/change_harness/root/**",
    "src/change_harness/policy/**",
    "src/change_harness/review/**",
    "src/change_harness/evidence/**",
    "src/change_harness/custody/**",
    "scripts/check_trust_policy.py",
    "scripts/trusted_evidence.py",
    "scripts/ci_evidence.py",
    "scripts/run_admission_tests.py",
)
C0_S_PATTERNS = (
    "policies/**",
    "profiles/**",
    "spec/**",
)


def _tracked(repo: Path) -> list[str]:
    raw = subprocess.check_output(
        ["git", "-C", str(repo), "ls-files", "-z"],
        stderr=subprocess.DEVNULL,
    )
    return sorted(item.decode("utf-8") for item in raw.split(b"\0") if item)


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    import fnmatch

    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def build_preview(repo: Path = REPO_ROOT) -> dict[str, object]:
    c0_c = []
    c0_s = []
    for path in _tracked(repo):
        if _matches(path, C0_C_PATTERNS):
            c0_c.append({"path": path, "sha256": _sha256(repo / path)})
        elif _matches(path, C0_S_PATTERNS):
            c0_s.append({"path": path, "sha256": _sha256(repo / path)})
    paths_c = {item["path"] for item in c0_c}
    paths_s = {item["path"] for item in c0_s}
    return {
        "schema": "change-harness/c0-manifest-preview/v0.1",
        "c0_c": c0_c,
        "c0_s": c0_s,
        "overlap": sorted(paths_c & paths_s),
        "counts": {"c0_c": len(c0_c), "c0_s": len(c0_s)},
        "notes": [
            "Preview only: not root-signed and not authority.",
            "C0-C is candidate root/kernel/merge/oracle scope.",
            "C0-S is candidate policy/schema scope, not a delegated C0 route.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO_ROOT)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = build_preview(args.repo)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(
            "C0-C candidates: {c0_c}; C0-S candidates: {c0_s}; overlap: {overlap}".format(
                **report["counts"], overlap=len(report["overlap"])
            )
        )
        for item in report["c0_c"]:
            print(f"  C0-C {item['path']}")
        for item in report["c0_s"]:
            print(f"  C0-S {item['path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
