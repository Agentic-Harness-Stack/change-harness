#!/usr/bin/env python3
"""Static Phase-0 checks for keyless gh-aw reviewer workflow sources.

This is intentionally not a YAML parser. It inspects the Markdown frontmatter
that gh-aw compiles and fails closed on write/merge/approve/signing features
that must not appear in a PR-triggered reviewer workflow.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


FORBIDDEN_KEYS = (
    "merge-pull-request",
    "merge_pull_request",
    "create-pull-request",
    "create_pull_request",
    "push-to-pull-request-branch",
    "push_to_pull_request_branch",
    "pull_request_target",
    "approve-workflow-run",
    "approve_workflow_run",
)
FORBIDDEN_WRITE_PERMS = (
    "contents: write",
    "pull-requests: write",
    "issues: write",
    "actions: write",
    "checks: write",
    "statuses: write",
    "packages: write",
    "security-events: write",
    "id-token: write",
)
FORBIDDEN_SECRET = re.compile(r"\bsecrets\.[A-Za-z0-9_]+")
FORBIDDEN_KEY_NAMES = ("REVIEWER_KEY", "CHANGE_HARNESS_APP_KEY", "CHANGE_HARNESS_EVIDENCE_KEY", "CHANGE_HARNESS_PERMIT_KEY")
REQUIRED_READ_PERMS = ("contents: read",)


def frontmatter(text: str) -> str:
    if not text.startswith("---"):
        return ""
    end = text.find("\n---", 3)
    if end < 0:
        return ""
    return text[3:end]


def check_source(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    fm = frontmatter(text)
    low = fm.lower()
    if not fm:
        return [f"{path}: missing YAML frontmatter"]
    if "strict: true" not in low:
        errors.append(f"{path}: frontmatter must set strict: true")
    if not all(perm in low for perm in REQUIRED_READ_PERMS):
        errors.append(f"{path}: frontmatter must include permissions: contents: read")
    if "network:" not in low or "allowed: []" not in low:
        errors.append(f"{path}: network.allowed must be [] for Phase 0 reviewer")
    for key in FORBIDDEN_KEYS:
        if key in low:
            errors.append(f"{path}: forbidden safe output/trigger: {key}")
    for perm in FORBIDDEN_WRITE_PERMS:
        if perm in low:
            errors.append(f"{path}: forbidden write permission: {perm}")
    if FORBIDDEN_SECRET.search(fm):
        errors.append(f"{path}: reviewer workflow must not reference secrets")
    for name in FORBIDDEN_KEY_NAMES:
        if name in fm:
            errors.append(f"{path}: reviewer workflow must not reference signing key {name}")
    if "submit-pull-request-review" in low and "approve" in low:
        errors.append(f"{path}: submit-pull-request-review must not use APPROVE")
    if 'target: "*"' in fm or "target: '*'" in fm:
        errors.append(f"{path}: target wildcard is forbidden")
    if "create-check-run:" in low:
        if "name: gh-aw-review-advisory" not in low:
            errors.append(f"{path}: create-check-run must use advisory name gh-aw-review-advisory")
        if "target: triggering" not in low:
            errors.append(f"{path}: create-check-run must target triggering")
        if "max: 1" not in low:
            errors.append(f"{path}: create-check-run must set max: 1")
    if "upload-artifact:" in low:
        if "allowed-paths:" not in low:
            errors.append(f"{path}: upload-artifact must set allowed-paths")
        if "max-uploads: 1" not in low:
            errors.append(f"{path}: upload-artifact must set max-uploads: 1")
        if "/tmp/" in fm:
            errors.append(f"{path}: upload-artifact must not use host /tmp paths")
    if "report-as-issue: true" in low or "create-issue: true" in low:
        errors.append(f"{path}: report-* issue writes must remain disabled")
    if "authorizes_merge" in fm:
        errors.append(f"{path}: frontmatter must not declare merge authority")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", default=["examples/gh-aw"])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    paths = [Path(p) for p in args.paths]
    files: list[Path] = []
    for p in paths:
        if p.is_dir():
            files.extend(sorted(p.glob("*.md")))
        else:
            files.append(p)
    errors: list[str] = []
    for f in files:
        if f.suffix.lower() == ".md":
            errors.extend(check_source(f))
    result = {"ok": not errors, "files": [str(f) for f in files], "errors": errors}
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for e in errors:
            print(e)
        print(f"checked {len(files)} file(s): {'ok' if not errors else 'FAILED'}")
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
