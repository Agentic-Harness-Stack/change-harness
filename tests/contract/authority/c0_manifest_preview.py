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

C0_C_LITERALS = (
    # Root trust/authority files; do not treat root docs/examples as C0-C.
    "root/trust-policy.json",
    "root/trust-policy.bundle",
    "root/trustees.yaml",
    "root/trustees.public.pem",
    "root/apps.yaml",
    "root/authority.yaml",
    "root/revocations.json",
    "root/gates.lock",
    "root/self-hosted.json",
    # Merge/verdict actuators only; CI is R2.
    ".github/workflows/verdict.yml",
    ".github/workflows/change-harness-enforce.yml",
    ".github/workflows/change-harness-verdict.yml",
    ".github/workflows/change-harness-merge-group.yml",
    # Gate kernel/actuator.
    "gate/github/check_run.mjs",
    "gate/github/merge_pr.mjs",
    "gate/github/verify_oidc.mjs",
    # Hidden oracle.
    "gate/admission-tests/test_invariants.py",
    "gate/admission-tests/test_r1_guards.py",
    # Verifier kernel and authority-bearing code.
    "src/change_harness/verification/verify.py",
    "src/change_harness/verification/admission.py",
    "src/change_harness/verification/permit.py",
    "src/change_harness/verification/attestation.py",
    "src/change_harness/verification/signature.py",
    "src/change_harness/verification/ledger.py",
    "src/change_harness/verification/root_approval.py",
    "src/change_harness/verification/verification.py",
    "src/change_harness/verification/verification_report.py",
    "src/change_harness/verification/hidden_evidence.py",
    "src/change_harness/verification/hidden_tests.py",
    "src/change_harness/verification/runtime.py",
    "src/change_harness/verification/trust_policy.py",
    "src/change_harness/policy/policy.py",
    "src/change_harness/policy/roles.py",
    "src/change_harness/review/r3.py",
    "src/change_harness/review/review_policy.py",
    "src/change_harness/review/r3_seats.py",
    "src/change_harness/root/grants.py",
    "src/change_harness/root/grant_authority.py",
    "src/change_harness/custody/root_approval_upload.py",
    # Trusted entrypoints invoked by the gate/workflow.
    "scripts/check_trust_policy.py",
    "scripts/trusted_evidence.py",
    "scripts/ci_evidence.py",
    "scripts/run_admission_tests.py",
)
C0_S_PATTERNS = (
    "policies/*.json",
    "profiles/*.json",
    "spec/**/*.json",
    "spec/**/*.yaml",
    "spec/**/*.yml",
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
        if path in C0_C_LITERALS:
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
        "missing": sorted(
            path for path in C0_C_LITERALS if not (repo / path).is_file()
        ),
        "notes": [
            "Preview only: not root-signed and not authority.",
            "C0-C is candidate root/kernel/merge/oracle scope; docs/examples/tests/product are excluded.",
            "C0-S is candidate policy/schema data, not a delegated C0 route; README/docs are excluded.",
            "Missing C0-C candidates fail the preview manifest.",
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
