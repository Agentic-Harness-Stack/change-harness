from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shlex
import subprocess
import sys
import tarfile
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from change_harness.admission import AdmissionRequest, admit_with_policy
from change_harness.policy import classify, load_policy
from change_harness.verification import VerificationProfile, load_profile, plan
from change_harness.verify import digest

ADMISSION_SCHEMA = "change-harness/admission-shadow/v0.1"
DEFAULT_ADMISSION_PROFILE = (
    Path(__file__).resolve().parents[1] / "profiles" / "change-harness.json"
)
SHADOW_AUTHOR = "service:change-harness"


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


def run_trusted_tests(base: str, head: str, command: str) -> tuple[dict, str]:
    root = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        worktree = Path(tmp) / "base-tests"
        subprocess.run(
            ["git", "-C", str(root), "worktree", "add", "--detach", str(worktree), base],
            check=True,
            capture_output=True,
            text=True,
        )
        try:
            archive = subprocess.run(
                ["git", "-C", str(root), "archive", head, "src"],
                check=True,
                capture_output=True,
            ).stdout
            src_dir = worktree / "src"
            if src_dir.exists():
                import shutil

                shutil.rmtree(src_dir)
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(worktree)
            result = subprocess.run(
                shlex.split(command, posix=os.name != "nt"),
                cwd=worktree,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                env={**os.environ, "PYTHONPATH": str(src_dir)},
            )
            output = result.stdout + result.stderr
            counts = parse_tests(output, result.returncode)
            counts["log_digest"] = "sha256:" + hashlib.sha256(output.encode("utf-8")).hexdigest()
            return counts, " ".join(shlex.split(command, posix=os.name != "nt"))
        finally:
            subprocess.run(
                ["git", "-C", str(root), "worktree", "remove", "--force", str(worktree)],
                check=False,
                capture_output=True,
                text=True,
            )


def failure_report(repo: str, head: str, base: str, errors: list[str]) -> dict:
    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    external = "chf:" + digest({"repo": repo, "base": base, "head": head})[7:39]
    report = {
        "schema": "change-harness/verify-report/v0.1",
        "report_id": str(uuid.uuid4()),
        "generated_at": now,
        "tool": {"name": "change-harness", "version": "0.1.0.dev0"},
        "inputs": {"repo": repo, "base_sha": base, "head_sha": head},
        "verification": {
            "scope": "trusted-verifier",
            "structural_ok": False,
            "signatures_verified": False,
            "errors": errors,
        },
        "consumption": {"checked": False, "state": "NOT_CHECKED", "consumed": False},
        "verdict": "FAIL",
        "conclusion": "failure",
        "exit_code": 1,
        "external_id": external,
        "authorizes_merge": False,
        "check_run": None,
    }
    digest_input = dict(report)
    digest_input.pop("report_digest", None)
    report["report_digest"] = digest(digest_input)
    return report


def _shadow_error(risk: str, exc: BaseException) -> dict:
    return {
        "schema": ADMISSION_SCHEMA,
        "ok": False,
        "risk": str(risk).upper(),
        "selected": [],
        "required": [],
        "missing": [],
        "reasons": [f"admission shadow could not be computed: {exc}"],
        "authorizes_merge": False,
        "authority_set_hash": "",
        "verification_passed": False,
    }


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def admission_shadow(
    *,
    profile_path: Path | str,
    risk: str,
    repo: str,
    change_id: str,
    base: str,
    head: str,
    tree: str,
    paths: list[str],
    policy: dict,
    now: datetime | str,
) -> dict:
    """Record the policy-derived admission decision as a non-authorizing shadow.

    The shadow is fail-closed: a profile load, admission, or verification-plan
    error becomes an explicit ``ok: false`` record. It never authorizes a merge
    and never grants authority, so callers must treat it as evidence only.
    """
    try:
        profile: VerificationProfile = load_profile(profile_path)
        request = AdmissionRequest(
            risk=risk,
            author=SHADOW_AUTHOR,
            base_sha=base,
            head_sha=head,
            tree_sha=tree,
            policy_digest=digest(policy),
            evidence_bundle_digest=digest(
                {
                    "repo": repo,
                    "change_id": change_id,
                    "base_sha": base,
                    "head_sha": head,
                    "tree_sha": tree,
                    "paths": list(paths),
                }
            ),
        )
        decision = admit_with_policy(
            request,
            paths=paths,
            policy=policy,
            available_reviewers=(),
            attestations=(),
            quorum_policy=None,
            registry=None,
            signature_verifier=None,
            grant_verifier=None,
            now=now,
            profile=profile,
        )
    except Exception as exc:  # fail closed on any shadow computation error
        return _shadow_error(risk, exc)

    selected: list[str] = []
    required: list[str] = []
    missing: list[str] = []
    plan_ok = False
    plan_reasons: list[str] = []
    try:
        planned = plan(profile, "verify", risk)
    except ValueError as exc:
        plan_reasons.append(f"verification plan could not be computed: {exc}")
    else:
        selected = list(planned.selected)
        required = list(planned.required)
        missing = list(planned.missing)
        plan_ok = planned.ok
        if planned.reason:
            plan_reasons.append(planned.reason)
        plan_reasons.extend(
            f"verify cadence is missing required phase: {name}" for name in planned.missing
        )

    reasons = _unique([*decision.reasons, *plan_reasons])
    return {
        "schema": ADMISSION_SCHEMA,
        "ok": decision.ok and plan_ok,
        "risk": decision.role_plan.risk,
        "selected": selected,
        "required": required,
        "missing": missing,
        "reasons": reasons,
        "authorizes_merge": False,
        "authority_set_hash": decision.authority_set_hash,
        "verification_passed": decision.verification_passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(prog="trusted-evidence")
    parser.add_argument("--raw", required=True, type=Path)
    parser.add_argument("--files", required=True, type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--policy", required=True, type=Path)
    parser.add_argument("--test-evidence", required=True, type=Path)
    parser.add_argument("--verification-report", type=Path)
    parser.add_argument("--admission-profile", type=Path)
    parser.add_argument("--out-evidence", required=True, type=Path)
    parser.add_argument("--out-report", required=True, type=Path)
    args = parser.parse_args()

    raw = json.loads(args.raw.read_text(encoding="utf-8-sig"))
    files = json.loads(args.files.read_text(encoding="utf-8-sig"))
    paths = []
    for item in files:
        if item.get("filename"):
            paths.append(item["filename"])
        if item.get("previous_filename"):
            paths.append(item["previous_filename"])
    errors: list[str] = []
    subject = raw.get("subject", {})
    if raw.get("repo") != args.repo:
        errors.append("raw evidence repo mismatch")
    if subject.get("base_sha") != args.base or subject.get("head_sha") != args.head:
        errors.append("raw evidence base/head mismatch")
    if raw.get("verdict") != "PASS":
        errors.append("raw evidence verdict is not PASS")
    if raw.get("change_id") != args.pr:
        errors.append("raw evidence change_id mismatch")
    oidc = raw.get("ci_oidc", {})
    if oidc.get("verified") is not True:
        errors.append("raw evidence lacks verified OIDC provenance")
    elif oidc.get("repository") != args.repo:
        errors.append("raw evidence OIDC repository mismatch")
    try:
        actual_tree = subprocess.run(
            ["git", "rev-parse", f"{args.head}^{{tree}}"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        actual_tree = ""
    if not actual_tree:
        errors.append("trusted verifier could not resolve the head tree")
    try:
        actual_patch = "sha256:" + hashlib.sha256(
            subprocess.run(
                ["git", "diff", "--binary", args.base, args.head],
                check=True,
                capture_output=True,
            ).stdout
        ).hexdigest()
    except (OSError, subprocess.CalledProcessError):
        actual_patch = ""
        errors.append("trusted verifier could not compute the patch digest")
    policy = load_policy(args.policy)
    decision = classify(paths, policy)
    if decision["risk"] != "R0":
        errors.append(f"{decision['risk']} change requires review")
    if any(path.startswith("tests/") for path in paths):
        errors.append("test files changed in a behavior-bearing change")
    verification = None
    if args.verification_report:
        try:
            report = json.loads(args.verification_report.read_text(encoding="utf-8-sig"))
            if report.get("schema") != "change-harness/verification-report/v0.1":
                errors.append("verification report schema mismatch")
            if report.get("risk") != decision["risk"]:
                errors.append("verification report risk mismatch")
            if report.get("passed") is not True:
                errors.append("verification report is not passing")
            if report.get("authorizes_merge") is not False:
                errors.append("verification report must not authorize merge")
            verification = {
                "report_digest": digest(report),
                "cadence": report.get("cadence"),
                "risk": report.get("risk"),
                "passed": report.get("passed"),
                "artifact_digest": report.get("artifact_digest", ""),
            }
        except (OSError, ValueError) as exc:
            errors.append(f"verification report invalid: {exc}")
    try:
        test_evidence = json.loads(args.test_evidence.read_text(encoding="utf-8-sig"))
        if test_evidence.get("base_sha") != args.base or test_evidence.get("head_sha") != args.head:
            errors.append("trusted test evidence base/head mismatch")
        tests = test_evidence.get("tests", {})
        command = test_evidence.get("command", "")
        if tests.get("ran_on_head") is not True or tests.get("trusted_test_set") is not True:
            errors.append("trusted test evidence is not bound to head")
        if tests.get("failed") or tests.get("collected", 0) == 0:
            errors.append("trusted tests failed")
        if tests.get("skipped", 0):
            errors.append("trusted tests skipped cases")
    except (OSError, ValueError) as exc:
        tests, command = {"collected": 0, "passed": 0, "failed": 1, "skipped": 0}, ""
        errors.append(f"trusted test evidence invalid: {exc}")

    now = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    admission = None
    if not errors:
        admission = admission_shadow(
            profile_path=args.admission_profile or DEFAULT_ADMISSION_PROFILE,
            risk=decision["risk"],
            repo=args.repo,
            change_id=args.pr,
            base=args.base,
            head=args.head,
            tree=actual_tree,
            paths=paths,
            policy=policy,
            now=now,
        )
        if admission["ok"] is not True:
            detail = "; ".join(admission["reasons"]) or "no reasons recorded"
            errors.append(f"admission shadow did not pass: {detail}")

    if errors:
        report = failure_report(args.repo, args.head, args.base, errors)
        args.out_report.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps({"ok": False, "errors": errors}, indent=2))
        return 1

    evidence = {
        "schema": "change-harness/evidence-bundle/v0.1",
        "bundle_id": str(uuid.uuid4()),
        "nonce": uuid.uuid4().hex,
        "repo": args.repo,
        "change_id": args.pr,
        "contract_digest": digest({"intent": f"CI evidence for {args.pr}", "risk_class": decision["risk"], "paths": paths}),
        "subject": {
            "base_sha": args.base,
            "head_sha": args.head,
            "tree_sha": actual_tree,
            "patch_digest": actual_patch,
        },
        "policy": {
            "bundle_digest": digest(policy),
            "engine_version": "trusted-policy-v0.1",
            "risk_class": decision["risk"],
        },
        "producer": {
            "seat": "verifier",
            "principal": "service:change-harness",
            "vendor": "change-harness",
            "model": "trusted-evidence",
            "framework": "change-harness",
        },
        "verifier": {
            "id": "trusted-evidence",
            "version": "0.1",
            "kind": "ci",
            "independence": "main-controlled",
        },
        "execution": {
            "runner_id": "main-verifier",
            "started_at": now,
            "ended_at": now,
            "commands": [
                {
                    "argv": shlex.split(command, posix=os.name != "nt"),
                    "exit_code": 0 if tests["failed"] == 0 else 1,
                }
            ],
        },
        "ci_oidc": {
            key: oidc.get(key)
            for key in (
                "issuer",
                "subject",
                "repo_id",
                "run_id",
                "attempt",
                "workflow_ref",
                "ref",
                "sha",
                "repository",
                "event_name",
                "verified",
            )
        },
        "gate_verdict": {"verdict": "PASS", "computed_at": now},
        "admission": admission,
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "test_files_changed": False,
            **tests,
        },
        "verdict": "PASS",
        "signatures": [],
        "created_at": now,
    }
    if verification is not None:
        evidence["verification"] = verification
    args.out_evidence.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "risk": decision["risk"], "out": str(args.out_evidence)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
