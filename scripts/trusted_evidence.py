from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from change_harness.admission import AdmissionRequest, admit_with_policy
from change_harness.test_manifest import (
    TestManifest,
    manifest_digest,
    missing_expected,
    unexpected_ids,
)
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


_TEST_EVIDENCE_FIELDS = (
    "ran_on_head",
    "trusted_test_set",
    "collected",
    "passed",
    "failed",
    "skipped",
    "junit_digest",
    "log_digest",
    "test_files_changed",
)


def evidence_tests_payload(tests: dict) -> dict:
    """Copy only the test fields allowed by the evidence-bundle schema."""

    payload = {
        "ran_on_head": True,
        "trusted_test_set": True,
        "test_files_changed": False,
    }
    for key in _TEST_EVIDENCE_FIELDS:
        if key in tests:
            payload[key] = tests[key]
    return payload


def _id_list(tests: dict, key: str, errors: list[str]) -> list[str] | None:
    if key not in tests:
        errors.append(f"trusted test evidence is missing {key}")
        return None
    value = tests[key]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(f"trusted test evidence {key} must be a list of strings")
        return None
    return list(value)


def _expected_manifest(ids: list[str]) -> TestManifest:
    return TestManifest(
        ids=tuple(ids),
        digest="sha256:" + "0" * 64,
        file_count=0,
        files=(),
    )


HIDDEN_TESTS_SCHEMA = "change-harness/hidden-tests/v0.1"


def _ids_digest(ids: list[str]) -> str:
    if not ids:
        return ""
    return manifest_digest(_expected_manifest(sorted(set(ids))))


def _hidden_id_list(
    hidden: dict,
    key: str,
    errors: list[str],
    *,
    required: bool = True,
) -> list[str] | None:
    if key not in hidden:
        if required:
            errors.append(f"hidden test evidence is missing {key}")
        return None
    value = hidden[key]
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(f"hidden test evidence {key} must be a list of strings")
        return None
    if len(set(value)) != len(value):
        errors.append(f"hidden test evidence {key} must not contain duplicates")
        return None
    return list(value)


def validate_hidden_tests(hidden: dict, *, head: str) -> list[str]:
    """Reject hidden-test evidence that is not a clean pass on the exact head.

    Self-reported missing/unexpected IDs are never trusted: both are recomputed
    from the expected/actual ID sets, and the ID digests are recomputed rather
    than accepted from the report.
    """

    errors: list[str] = []
    if not isinstance(hidden, dict):
        return ["hidden test evidence is not a JSON object"]
    if "schema" in hidden and hidden.get("schema") != HIDDEN_TESTS_SCHEMA:
        errors.append("hidden test evidence schema mismatch")
    if hidden.get("ok") is not True:
        errors.append("hidden test evidence is not ok")
    if hidden.get("authorizes_merge") is not False:
        errors.append("hidden test evidence must not authorize merge")
    if hidden.get("head") != head:
        errors.append("hidden test evidence head mismatch")
    if hidden.get("failed") != 0:
        errors.append("hidden tests failed")
    if hidden.get("skipped") != 0:
        errors.append("hidden tests skipped cases")
    collected = hidden.get("collected")
    if not isinstance(collected, int) or isinstance(collected, bool) or collected <= 0:
        errors.append("hidden tests collected no cases")
        collected = None

    expected_ids = _hidden_id_list(hidden, "expected_ids", errors)
    actual_ids = _hidden_id_list(hidden, "actual_ids", errors)
    reported_missing = _hidden_id_list(hidden, "missing_ids", errors, required=False)
    reported_unexpected = _hidden_id_list(hidden, "unexpected_ids", errors, required=False)
    if expected_ids is None or actual_ids is None:
        return errors
    if not expected_ids:
        errors.append("hidden test evidence has no expected ids")
    if not actual_ids:
        errors.append("hidden test evidence has no actual ids")
    if not expected_ids or not actual_ids:
        return errors

    expected_set = set(expected_ids)
    actual_set = set(actual_ids)
    missing = sorted(expected_set - actual_set)
    unexpected = sorted(actual_set - expected_set)
    if missing:
        errors.append("hidden tests missing expected ids: " + ", ".join(missing))
    if unexpected:
        errors.append("hidden tests reported unexpected ids: " + ", ".join(unexpected))
    if reported_missing is not None and sorted(reported_missing) != missing:
        errors.append("hidden test evidence missing_ids mismatch")
    if reported_unexpected is not None and sorted(reported_unexpected) != unexpected:
        errors.append("hidden test evidence unexpected_ids mismatch")
    if collected is not None and collected != len(actual_ids):
        errors.append("hidden test evidence collected count does not match actual ids")

    expected_digest = _ids_digest(expected_ids)
    actual_digest = _ids_digest(actual_ids)
    reported_expected_digest = hidden.get("expected_digest")
    if (
        isinstance(reported_expected_digest, str)
        and reported_expected_digest
        and reported_expected_digest != expected_digest
    ):
        errors.append("hidden test evidence expected_digest does not match expected_ids")
    reported_actual_digest = hidden.get("actual_digest")
    if (
        isinstance(reported_actual_digest, str)
        and reported_actual_digest
        and reported_actual_digest != actual_digest
    ):
        errors.append("hidden test evidence actual_digest does not match actual_ids")
    return errors


def _string_ids(hidden: dict, key: str) -> list[str]:
    value = hidden.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _hidden_count(hidden: dict, key: str) -> int:
    value = hidden.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def hidden_tests_payload(hidden: dict, *, head: str) -> dict:
    """Return the schema-pinned hidden-test summary with recomputed digests."""

    collected = _hidden_count(hidden, "collected")
    failed = _hidden_count(hidden, "failed")
    skipped = _hidden_count(hidden, "skipped")
    passed = _hidden_count(hidden, "passed")
    if "passed" not in hidden:
        passed = max(collected - failed - skipped, 0)
    return {
        "report_digest": digest(hidden),
        "head_sha": head,
        "collected": collected,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "expected_digest": _ids_digest(_string_ids(hidden, "expected_ids")),
        "actual_digest": _ids_digest(_string_ids(hidden, "actual_ids")),
    }


def hidden_tests_required(environ: dict[str, str] | None = None) -> bool:
    """Return True when the current environment must supply hidden-test evidence."""

    env = os.environ if environ is None else environ
    if env.get("CHANGE_HARNESS_REQUIRE_HIDDEN_TESTS", "").lower() in {"1", "true", "yes"}:
        return True
    return env.get("GITHUB_ACTIONS", "").lower() == "true" or env.get(
        "CI", ""
    ).lower() in {"1", "true", "yes"}


def load_hidden_tests(
    path: Path | str | None,
    *,
    head: str,
    required: bool = True,
) -> tuple[list[str], dict | None]:
    """Load hidden-test evidence and fail closed when CI requires it."""

    if path is None:
        if required:
            return ["hidden test evidence is required in CI but was not provided"], None
        return [], None
    try:
        hidden = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [f"hidden test evidence invalid: {exc}"], None
    errors = validate_hidden_tests(hidden, head=head)
    if errors:
        return errors, None
    return [], hidden


def validate_test_evidence(test_evidence: dict, *, base: str, head: str) -> list[str]:
    """Reject test evidence whose expected and actual test IDs do not match."""

    errors: list[str] = []
    if not isinstance(test_evidence, dict):
        return ["trusted test evidence is not a JSON object"]
    if test_evidence.get("base_sha") != base or test_evidence.get("head_sha") != head:
        errors.append("trusted test evidence base/head mismatch")
    tests = test_evidence.get("tests")
    if not isinstance(tests, dict):
        errors.append("trusted test evidence tests block is missing")
        return errors
    if tests.get("ran_on_head") is not True or tests.get("trusted_test_set") is not True:
        errors.append("trusted test evidence is not bound to head")
    if tests.get("failed") or tests.get("collected", 0) == 0:
        errors.append("trusted tests failed")
    if tests.get("skipped", 0):
        errors.append("trusted tests skipped cases")

    expected_ids = _id_list(tests, "expected_ids", errors)
    actual_ids = _id_list(tests, "actual_ids", errors)
    reported_missing = _id_list(tests, "missing_ids", errors)
    reported_unexpected = _id_list(tests, "unexpected_ids", errors)
    expected_digest = tests.get("expected_digest")
    if not isinstance(expected_digest, str) or not expected_digest:
        errors.append("trusted test evidence is missing expected_digest")
        expected_digest = None

    if expected_ids is None or actual_ids is None:
        return errors
    if not expected_ids:
        errors.append("trusted test evidence has no expected ids")
        return errors
    if not actual_ids:
        errors.append("trusted test evidence has no actual ids")
        return errors

    expected_canonical = expected_ids == sorted(set(expected_ids))
    if not expected_canonical:
        errors.append("trusted test expected_ids must be sorted and unique")
    if actual_ids != sorted(set(actual_ids)):
        errors.append("trusted test actual_ids must be sorted and unique")
    if not expected_canonical:
        return errors

    manifest = _expected_manifest(expected_ids)
    if expected_digest is not None:
        computed = manifest_digest(manifest)
        if expected_digest != computed:
            errors.append("trusted test expected_digest does not match expected_ids")

    missing = list(missing_expected(actual_ids, manifest))
    unexpected = list(unexpected_ids(actual_ids, manifest))
    if missing:
        errors.append("trusted tests missing expected ids: " + ", ".join(missing))
    if unexpected:
        errors.append("trusted tests reported unexpected ids: " + ", ".join(unexpected))
    if reported_missing is not None and reported_missing != missing:
        errors.append("trusted test evidence missing_ids mismatch")
    if reported_unexpected is not None and reported_unexpected != unexpected:
        errors.append("trusted test evidence unexpected_ids mismatch")
    if tests.get("collected") != len(expected_ids):
        errors.append("trusted test evidence collected count does not match expected ids")
    return errors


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
    parser.add_argument("--hidden-tests", type=Path)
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
        if not isinstance(test_evidence, dict):
            raise ValueError("trusted test evidence must be a JSON object")
        tests = test_evidence.get("tests", {})
        if not isinstance(tests, dict):
            tests = {}
        command = test_evidence.get("command", "")
        if not isinstance(command, str):
            command = ""
        errors.extend(validate_test_evidence(test_evidence, base=args.base, head=args.head))
    except (OSError, ValueError) as exc:
        tests, command = {"collected": 0, "passed": 0, "failed": 1, "skipped": 0}, ""
        errors.append(f"trusted test evidence invalid: {exc}")

    hidden: dict | None = None
    hidden_errors, hidden = load_hidden_tests(
        args.hidden_tests,
        head=args.head,
        required=hidden_tests_required(),
    )
    errors.extend(hidden_errors)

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
                    "exit_code": 0 if tests.get("failed", 1) == 0 else 1,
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
        "test_set_digest": tests.get("expected_digest", ""),
        "tests": evidence_tests_payload(tests),
        "verdict": "PASS",
        "signatures": [],
        "created_at": now,
    }
    if verification is not None:
        evidence["verification"] = verification
    if hidden is not None:
        evidence["hidden_tests"] = hidden_tests_payload(hidden, head=args.head)
    args.out_evidence.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": True, "risk": decision["risk"], "out": str(args.out_evidence)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
