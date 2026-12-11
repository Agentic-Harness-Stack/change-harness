#!/usr/bin/env python3
"""Report the effective C0 surface without changing policy or authority.

C0 is currently defined by more than one mechanism: self-policy, the consumer
floor, the gate pin set, and the non-delegable grant barrier. This tool makes
that union visible and checks the mechanical invariants that can be checked
without a root-signed manifest.

It is intentionally read-only. It does not rewrite policy, pins, or C0.
"""

from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "src"))

from change_harness.policy.policy import classify, load_policy  # noqa: E402
from change_harness.root.grants import hard_protected_reason  # noqa: E402

SELF_POLICY = "policies/change-harness.policy.json"
UNIVERSAL_POLICY = "policies/universal.policy.json"
CHECK_SCRIPT = "scripts/check_trust_policy.py"


def _load_check_script() -> Any:
    path = REPO_ROOT / CHECK_SCRIPT
    spec = importlib.util.spec_from_file_location("_c0_effective_check_policy", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {CHECK_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tracked(repo: Path) -> list[str]:
    raw = subprocess.check_output(
        ["git", "-C", str(repo), "ls-files", "-z"],
        stderr=subprocess.DEVNULL,
    )
    return sorted(item.decode("utf-8") for item in raw.split(b"\0") if item)


def _matches_any(path: str, patterns: tuple[str, ...] | list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def _risk(policy: dict[str, Any], path: str) -> tuple[str, bool]:
    result = classify([path], policy)
    return str(result["risk"]), path in result.get("matched_paths", [])


def build_map(repo: Path = REPO_ROOT) -> dict[str, Any]:
    self_policy = load_policy(repo / SELF_POLICY)
    universal = load_policy(repo / UNIVERSAL_POLICY)
    check = _load_check_script()

    script_files = set(check.GATE_SCRIPT_FILES)
    workflow_files = set(check.GATE_WORKFLOW_FILES)
    script_allowlist = set(check.GATE_R2_ALLOWLIST) | set(check.GATE_UNPINNED_DEV)
    script_patterns = tuple(check.GATE_SCRIPT_PATTERNS)
    workflow_patterns = tuple(check.GATE_WORKFLOW_PATTERNS)

    paths = _tracked(repo)
    records: list[dict[str, Any]] = []
    for path in paths:
        self_risk, self_explicit = _risk(self_policy, path)
        universal_risk, universal_explicit = _risk(universal, path)
        protected = hard_protected_reason(path)
        script_declared = path in script_files
        workflow_declared = path in workflow_files
        script_pattern = _matches_any(path, script_patterns)
        workflow_pattern = _matches_any(path, workflow_patterns)
        pin_declared = script_declared or workflow_declared
        pin_pattern = script_pattern or workflow_pattern
        allowlisted = path in script_allowlist
        pin_gap = pin_pattern and not pin_declared and not allowlisted
        if pin_gap and path.startswith(("tools/", "scripts/ops/")):
            # Match check_trust_policy.py: documentation/data under these
            # broad discovery globs are not executable gate candidates.
            pin_gap = bool(check._tool_script_candidate(path))

        sources: list[str] = []
        if self_risk == "C0":
            sources.append("policy-c0" if self_explicit else "default-c0")
        if universal_risk == "C0" and universal_explicit:
            sources.append("universal-c0")
        if protected is not None:
            sources.append("protected")
        if pin_declared:
            sources.append("pin")

        effective = bool(sources)
        hidden = effective and self_risk != "C0"
        records.append(
            {
                "path": path,
                "policy_risk": self_risk,
                "policy_explicit": self_explicit,
                "universal_risk": universal_risk,
                "universal_explicit": universal_explicit,
                "protected": protected,
                "pin_declared": pin_declared,
                "pin_pattern": pin_pattern,
                "allowlisted": allowlisted,
                "pin_gap": pin_gap,
                "sources": sorted(set(sources)),
                "effective_c0": effective,
                "hidden_c0": hidden,
            }
        )

    effective = [r for r in records if r["effective_c0"]]
    hidden = [r for r in effective if r["hidden_c0"]]
    default = [r for r in records if r["policy_risk"] == "C0" and not r["policy_explicit"]]
    gaps = [r for r in records if r["pin_gap"]]
    pin_coupled_r2 = [
        r["path"]
        for r in records
        if r["pin_declared"] and r["policy_risk"] != "C0"
    ]
    protected_r2 = [
        r["path"]
        for r in records
        if r["protected"] is not None and r["policy_risk"] != "C0"
    ]
    universal_only = [
        r["path"]
        for r in records
        if r["sources"] == ["universal-c0"]
    ]
    missing_pins = sorted(
        path
        for path in script_files | workflow_files
        if not (repo / path).is_file()
    )

    # A small, explicit closure watch list. These are the paths ADR 0036 calls
    # out as executable/install surfaces that are not yet fully pinned.
    hook_patterns = (
        "**/conftest.py",
        "**/setup.py",
        "**/setup.cfg",
        "**/*.pth",
        "**/sitecustomize*.py",
        "**/usercustomize*.py",
        "**/pytest.ini",
        "**/tox.ini",
    )
    hooks = [
        r["path"]
        for r in records
        if _matches_any(r["path"], hook_patterns) and not r["effective_c0"]
    ]

    summary: dict[str, Any] = {
        "schema": "change-harness/c0-effective/v0.1",
        "repo": str(repo),
        "tracked_files": len(records),
        "effective_c0": len(effective),
        "hidden_c0": len(hidden),
        "default_c0": len(default),
        "pin_gaps": len(gaps),
        "pin_coupled_r2": len(pin_coupled_r2),
        "protected_r2": len(protected_r2),
        "universal_only": len(universal_only),
        "unpinned_hooks": len(hooks),
        "sources": {
            source: sum(1 for r in effective if source in r["sources"])
            for source in ("policy-c0", "default-c0", "universal-c0", "protected", "pin")
        },
    }
    return {
        "summary": summary,
        "effective_paths": [r["path"] for r in effective],
        "hidden_c0": [
            {
                "path": r["path"],
                "policy_risk": r["policy_risk"],
                "sources": r["sources"],
            }
            for r in hidden
        ],
        "default_c0": [r["path"] for r in default],
        "pin_gaps": [r["path"] for r in gaps],
        "pin_coupled_r2": pin_coupled_r2,
        "protected_r2": protected_r2,
        "universal_only": universal_only,
        "unpinned_hooks": hooks,
        "missing_pins": missing_pins,
    }


def check(report: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    summary = report["summary"]
    if report["missing_pins"]:
        errors.append("missing pinned files: " + ", ".join(report["missing_pins"]))
    if report["pin_gaps"]:
        errors.append("pin pattern matches without a declaration/allowlist: " + ", ".join(report["pin_gaps"]))
    if not report["hidden_c0"]:
        errors.append("expected the current conservative configuration to expose hidden C0; got none")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO_ROOT)
    parser.add_argument("--json", action="store_true", help="print the full report")
    parser.add_argument("--check", action="store_true", help="fail on mechanical map errors")
    parser.add_argument("--limit", type=int, default=20, help="summary sample size")
    args = parser.parse_args(argv)

    report = build_map(args.repo)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        summary = report["summary"]
        print(
            "effective C0: {effective_c0} / {tracked_files} tracked"
            " (hidden={hidden_c0}, default={default_c0}, pin_gaps={pin_gaps},"
            " unpinned_hooks={unpinned_hooks})".format(**summary)
        )
        for path in report["hidden_c0"][: args.limit]:
            print("  hidden C0: {path} [{sources}] (policy={policy_risk})".format(**path))
        if len(report["hidden_c0"]) > args.limit:
            print(f"  ... {len(report['hidden_c0']) - args.limit} more hidden C0")
        if report["pin_coupled_r2"]:
            print(f"pin-coupled R2: {len(report['pin_coupled_r2'])} (lock-split candidates)")
        if report["protected_r2"]:
            print(f"protected R2: {len(report['protected_r2'])} (barrier-overreach candidates)")
        if report["universal_only"]:
            print(f"universal-only C0: {len(report['universal_only'])}")
        if report["pin_gaps"]:
            print("pin gaps:")
            for path in report["pin_gaps"]:
                print(f"  {path}")
        if report["unpinned_hooks"]:
            print("unpinned executable hooks:")
            for path in report["unpinned_hooks"]:
                print(f"  {path}")

    if args.check:
        errors = check(report)
        if errors:
            for error in errors:
                print(f"error: {error}", file=sys.stderr)
            return 1
        print("c0-effective check: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
