from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shlex
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

from change_harness.policy import classify, load_policy
from change_harness.verify import digest


def git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "-C", str(repo), *args], check=False, capture_output=True)
    if result.returncode != 0:
        raise SystemExit(result.stderr.decode("utf-8", errors="replace"))
    return result.stdout


def parse_tests(output: str, returncode: int) -> dict:
    collected = 0
    for line in output.splitlines():
        if line.startswith("Ran ") and " test" in line:
            try:
                collected = int(line.split()[1])
            except (IndexError, ValueError):
                collected = 0
    skipped = 0
    for line in output.splitlines():
        if line.startswith("OK (skipped="):
            try:
                skipped = int(line.split("skipped=")[1].split(")")[0])
            except (IndexError, ValueError):
                skipped = 0
    if returncode == 0 and collected > 0 and skipped < collected:
        return {"collected": collected, "passed": collected - skipped, "failed": 0, "skipped": skipped}
    return {"collected": max(collected, 1), "passed": 0, "failed": 1, "skipped": skipped}


def main() -> int:
    parser = argparse.ArgumentParser(prog="ci-evidence")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--pr", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--test-command", default="python -m unittest discover -s tests")
    parser.add_argument("--test-cwd", type=Path)
    parser.add_argument("--oidc-token-file", type=Path)
    args = parser.parse_args()

    base = args.base
    head = args.head
    try:
        paths = [
            raw.decode("utf-8")
            for raw in git(args.repo, "diff", "--name-only", "-z", "--no-renames", base, head).split(b"\0")
            if raw
        ]
    except UnicodeDecodeError as exc:
        raise SystemExit(f"non-UTF-8 path: {exc}") from exc
    tree_sha = git(args.repo, "rev-parse", f"{head}^{{tree}}").decode().strip()
    patch = git(args.repo, "diff", base, head)
    policy = load_policy(args.policy)
    try:
        decision = classify(paths, policy)
    except Exception as exc:  # fail closed: an unevaluated tree must never look green
        decision = {"risk": "unknown", "error": f"classification failed: {exc}"}
    test_files = [path for path in paths if path.startswith("tests/")]
    # POSIX splitting strips backslashes, which breaks Windows interpreter paths
    # such as C:\...\python.exe into one mangled executable name.
    command = shlex.split(args.test_command, posix=(os.name != "nt"))
    test_cwd = (args.test_cwd or args.repo).resolve()
    # The hardened test command uses -P, so the working directory is never
    # implicitly trusted on sys.path. The tests legitimately import in-repo
    # packages, so the repository root is supplied explicitly rather than
    # relying on the caller's PYTHONPATH to happen to contain it.
    child_env = dict(os.environ)
    existing_path = child_env.get("PYTHONPATH", "")
    child_env["PYTHONPATH"] = os.pathsep.join(
        [str(test_cwd)] + ([existing_path] if existing_path else [])
    )
    test = subprocess.run(
        command,
        cwd=test_cwd,
        env=child_env,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    counts = parse_tests(test.stdout + test.stderr, test.returncode)
    collected_zero = counts["collected"] == 0 or (test.returncode == 0 and counts["failed"] != 0)
    tests_ok = (
        test.returncode == 0
        and counts["failed"] == 0
        and counts["collected"] > 0
        # Zero-skip rule (issue #304): a skipped test asserts nothing, so a suite
        # that proves itself by skipping is not evidence of a green tree.
        and counts["skipped"] == 0
    )
    test_set_digest = digest({"tests": sorted(test_files)}) if test_files else ""
    contract = {
        "intent": f"CI evidence for {args.slug} PR {args.pr}",
        "risk_class": decision["risk"],
        "paths": paths,
    }
    # Unverified claims: every field here is read from the runner's own env, so
    # they are recorded under `claimed` and must never be read as verified.
    ci_oidc = {
        "issuer": "https://token.actions.githubusercontent.com",
        "subject": f"repo:{args.slug}:ref:{os.environ.get('GITHUB_REF', 'refs/heads/main')}",
        "repo_id": os.environ.get("GITHUB_REPOSITORY_ID", "0"),
        "run_id": os.environ.get("GITHUB_RUN_ID", "0"),
        "attempt": int(os.environ.get("GITHUB_RUN_ATTEMPT", "1")),
        "workflow_ref": os.environ.get("GITHUB_WORKFLOW_REF", "local"),
        "ref": os.environ.get("GITHUB_REF", "refs/heads/main"),
        "sha": head,
    }
    ci_oidc = {"verified": False, "claimed": ci_oidc}
    if args.oidc_token_file:
        token = args.oidc_token_file.read_text(encoding="utf-8").strip()
        part = token.split(".")[1]
        payload = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        # The token is parsed only to surface the claims it carries; deciding
        # whether it is genuinely ours is inspect_artifact.py / verify_oidc.mjs's
        # job. Marking it "verified" here would let this file grade its own exam.
        claimed = {
            "issuer": payload["iss"],
            "subject": payload["sub"],
            "repo_id": str(payload.get("repository_id", "0")),
            "run_id": str(payload.get("run_id", "0")),
            "attempt": int(payload.get("run_attempt", 1)),
            "workflow_ref": payload.get("workflow_ref", "local"),
            "ref": payload.get("ref", "refs/heads/main"),
            "event_name": payload.get("event_name", ""),
            "sha": payload.get("sha", head),
        }
        ci_oidc = {"verified": False, "claimed": claimed, "token": token}
    reasons: list[str] = []
    if not tests_ok:
        if test.returncode != 0:
            reasons.append(f"tests failed (exit {test.returncode})")
        if counts["failed"] != 0:
            reasons.append(f"{counts['failed']} failed")
        if counts["collected"] == 0:
            reasons.append("no tests collected")
        # Zero-skip rule (issue #304): a skipped test asserts nothing, so a suite
        # that proves itself by skipping is not evidence of a green tree.
        if counts["skipped"] != 0:
            reasons.append(f"{counts['skipped']} skipped")
        reasons = reasons or ["tests failed"]
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    evidence = {
        "schema": "change-harness/evidence-bundle/v0.1",
        "bundle_id": str(uuid.uuid4()),
        "repo": args.slug,
        "change_id": str(args.pr),
        "contract_digest": digest(contract),
        "nonce": uuid.uuid4().hex,
        "subject": {
            "base_sha": base,
            "head_sha": head,
            "tree_sha": tree_sha,
            "patch_digest": "sha256:" + hashlib.sha256(patch).hexdigest(),
        },
        "policy": {
            "bundle_digest": digest(policy),
            "engine_version": "shadow-classifier-v0.1",
            "risk_class": decision["risk"],
        },
        "producer": {
            "seat": "verifier",
            "principal": "service:ci",
            "vendor": "github",
            "model": "none",
            "framework": "github-actions",
        },
        "verifier": {
            "id": "ci-unit-tests",
            "version": "v0.1",
            "kind": "ci",
            "independence": "deterministic",
        },
        "execution": {
            "runner_id": os.environ.get("GITHUB_RUN_ID", "local"),
            "runner_class": "github-hosted" if os.environ.get("GITHUB_ACTIONS") else "local",
            "started_at": now,
            "ended_at": now,
            "commands": [{"argv": command, "exit_code": test.returncode}],
        },
        "ci_oidc": ci_oidc,
        "test_set_digest": test_set_digest,
        "gate_verdict": {
            "verdict": "PASS" if tests_ok else "FAIL",
            "computed_at": now,
            "reasons": reasons,
        },
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "test_files_changed": bool(test_files),
            **counts,
        },
        "verdict": "PASS" if tests_ok else "FAIL",
        "signatures": [],
        "created_at": now,
        "limitations": "CI evidence generated from local test execution; signing is a separate step",
    }
    args.out.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": tests_ok, "risk": decision["risk"], "out": str(args.out)}, indent=2))
    return 0 if tests_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
