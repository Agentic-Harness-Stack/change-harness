from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


# Gate-relevant files pinned by `root/gates.lock`. Keep this allowlist explicit
# and in one place: adding a new gate script or workflow must be a deliberate
# update here plus a regenerated lock value.
GATE_SCRIPT_FILES = (
    "scripts/attach_oidc.py",
    "scripts/check_plan.py",
    "scripts/check_trust_policy.py",
    "scripts/ci_evidence.py",
    "scripts/diff_paths.py",
    "scripts/inspect_artifact.py",
    "scripts/permit_issue.py",
    "scripts/permit_sign.py",
    "scripts/permit_verify.py",
    "scripts/policy_parity.py",
    "scripts/policy_report.py",
    "scripts/policy_verify_report.py",
    "scripts/publish_check.py",
    "scripts/shadow.py",
    "scripts/shadow_compare.py",
    "scripts/shadow_github.py",
    "scripts/trusted_evidence.py",
    "scripts/trusted_tests.py",
    "scripts/check_run.mjs",
    "scripts/merge_pr.mjs",
    "scripts/root_decrypt_key.mjs",
    "scripts/root_keygen.mjs",
    "scripts/verify_oidc.mjs",
    "src/change_harness/__init__.py",
    "src/change_harness/admission.py",
    "src/change_harness/artifact.py",
    "src/change_harness/attestation.py",
    "src/change_harness/cli.py",
    "src/change_harness/forge.py",
    "src/change_harness/dsse.py",
    "src/change_harness/github_forge.py",
    "src/change_harness/intoto.py",
    "src/change_harness/gitlab_forge.py",
    "src/change_harness/grants.py",
    "src/change_harness/identity.py",
    "src/change_harness/ledger.py",
    "src/change_harness/merge_queue.py",
    "src/change_harness/permit.py",
    "src/change_harness/policy.py",
    "src/change_harness/report.py",
    "src/change_harness/roles.py",
    "src/change_harness/runtime.py",
    "src/change_harness/signature.py",
    "src/change_harness/verification.py",
    "src/change_harness/verify.py",
    "src/change_harness/test_manifest.py",
    "src/change_harness/verify_profile.py",
    "profiles/change-harness.json",
)

GATE_WORKFLOW_FILES = (
    ".github/workflows/ci.yml",
    ".github/workflows/evidence.yml",
    ".github/workflows/policy-shadow.yml",
    ".github/workflows/verdict.yml",
)

# A new tracked file matching these patterns is gate-relevant and must be added
# to the explicit allowlist above (and the lock regenerated); otherwise the
# check fails. Untracked local files are ignored because they are not part of
# the committed tree that CI checks out.
# Patterns list both flat and recursive forms. git pathspec `*` already spans
# `/` but `**` then requires at least one nested directory, while
# `pathlib.Path.glob` `*` stops at `/` and `**` covers zero or more
# directories. Listing both keeps tracked-file discovery (CI) and the non-git
# fallback fail-closed as ADR 0001 introduces scripts/{ci,dev,ops/root},
# layered src/change_harness packages, and gate/github.
GATE_SCRIPT_PATTERNS = (
    "scripts/*.py",
    "scripts/**/*.py",
    "scripts/*.mjs",
    "scripts/**/*.mjs",
    "src/change_harness/*.py",
    "src/change_harness/**/*.py",
    "gate/*",
    "gate/**/*",
)
GATE_WORKFLOW_PATTERNS = (
    ".github/workflows/*.yml",
    ".github/workflows/**/*.yml",
)


def file_digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def directory_digest(repo: Path, files: tuple[str, ...]) -> str:
    """Deterministic digest over sorted repo-relative paths and file contents.

    The path (POSIX form, never absolute) is hashed before a NUL separator and
    the CRLF-normalized content, so equal trees hash equally on every platform.
    """
    hasher = hashlib.sha256()
    for relative in sorted(files):
        hasher.update(relative.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update((repo / relative).read_bytes().replace(b"\r\n", b"\n"))
    return "sha256:" + hasher.hexdigest()


def missing_files(repo: Path, files: tuple[str, ...]) -> list[str]:
    return [relative for relative in sorted(files) if not (repo / relative).is_file()]


def _tracked_files(repo: Path, patterns: tuple[str, ...]) -> set[str] | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-z", "--", *patterns],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return {item for item in result.stdout.decode("utf-8", "surrogateescape").split("\0") if item}


def extra_gate_files(repo: Path, patterns: tuple[str, ...], allowlist: tuple[str, ...]) -> list[str]:
    """Return gate-relevant tracked files that are missing from the allowlist.

    Inside a git worktree only tracked files can be merged and executed by CI,
    so untracked scratch files from a shared checkout are not gate-relevant.
    Outside git (for example a copied test fixture) every matching file counts.
    """
    allowed = set(allowlist)
    tracked = _tracked_files(repo, patterns)
    if tracked is None:
        tracked = {
            path.relative_to(repo).as_posix()
            for pattern in patterns
            for path in repo.glob(pattern)
            if path.is_file()
        }
    return sorted(tracked - allowed)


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

    scripts_missing = missing_files(repo, GATE_SCRIPT_FILES)
    workflows_missing = missing_files(repo, GATE_WORKFLOW_FILES)
    scripts_extra = extra_gate_files(repo, GATE_SCRIPT_PATTERNS, GATE_SCRIPT_FILES)
    workflows_extra = extra_gate_files(repo, GATE_WORKFLOW_PATTERNS, GATE_WORKFLOW_FILES)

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
        "gate-scripts-present": not scripts_missing,
        "gate-workflows-present": not workflows_missing,
        "gate-scripts-extra": not scripts_extra,
        "gate-workflows-extra": not workflows_extra,
        "gate-scripts": not scripts_missing
        and gate_digest(gates, "gate_scripts_digest") == directory_digest(repo, GATE_SCRIPT_FILES),
        "gate-workflows": not workflows_missing
        and gate_digest(gates, "gate_workflows_digest") == directory_digest(repo, GATE_WORKFLOW_FILES),
    }
    for name, path in schema_pins.items():
        checks[f"schema-{name}"] = gate_digest(gates, name) == file_digest(path)
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print(
            json.dumps(
                {
                    "ok": False,
                    "failed": failed,
                    "missing": scripts_missing + workflows_missing,
                    "extra": scripts_extra + workflows_extra,
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "evidence": evidence_digest,
                "permit": permit_digest,
                "gate_scripts": directory_digest(repo, GATE_SCRIPT_FILES),
                "gate_workflows": directory_digest(repo, GATE_WORKFLOW_FILES),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())