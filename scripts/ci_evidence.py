from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from change_harness.policy import classify, load_policy
from change_harness.verification.verify import digest

# One implementation of the summary parser. The gate and the evidence builder
# used to carry byte-identical copies of ``parse_tests``; the copies drifted
# apart once already (the skipped-ids loss, night board round 18), so this one
# imports the trusted module instead of restating it.
import deps_scripts
from subject_evidence import build_patch
from trusted_evidence import parse_tests

# One spelling for the reason this bundle is refused. It mirrors the message
# ``verify_documents`` uses for a C0 permit; a test pins the two together.
C0_ROOT_APPROVAL_REASON = "C0 change requires root approval"


def git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "-C", str(repo), *args], check=False, capture_output=True)
    if result.returncode != 0:
        raise SystemExit(result.stderr.decode("utf-8", errors="replace"))
    return result.stdout


def _absolutise_path_entry(raw: str, repo: Path) -> str:
    """Resolve one PYTHONPATH entry against the repository root.

    Relative entries keep their meaning only when the interpreter's working
    directory is the repository root. The evidence run deliberately moves the
    child into a different checkout (``--test-cwd``), so any relative entry is
    resolved here while the caller's intent (relative to the repository) is
    still knowable. Absolute entries are returned unchanged, and an empty entry
    stays empty so the caller can drop it rather than turning it into the
    working directory.
    """

    if not raw:
        return ""
    path = Path(raw)
    if path.is_absolute():
        return str(path)
    return str((repo / path).resolve())


def _resolve_deps_dir(raw: Path | None) -> Path | None:
    """Resolve an isolated dependency prefix; fail closed when it is missing.

    Mirrors ``trusted_tests._validate_deps_dir`` on purpose: the evidence run
    and the verdict run must measure the same suite through the same channel,
    so a prefix that does not exist is an installer bug to surface, never a
    silent fall back to whatever the runner image happens to ship (#295).
    """

    if raw is None or str(raw).strip() == "":
        return None
    resolved = raw if raw.is_absolute() else (Path.cwd() / raw).resolve()
    if not resolved.is_dir():
        raise SystemExit(f"deps dir does not exist: {resolved}")
    return resolved


def select_core_test_command(
    test_cwd: Path, external_entries: list[str]
) -> tuple[list[str], list[str]]:
    """Build an explicit, external-filtered unittest invocation.

    Returns the hardened argv and the extra PYTHONPATH entries (the tests
    directory). Reuses the same manifest partition as the verdict path so the
    preflight and verdict test scopes cannot drift apart.
    """
    import trusted_tests

    tests_dir = test_cwd / "tests"
    full_manifest = trusted_tests.build_expected_manifest(tests_dir, root=test_cwd)
    core_manifest, _ = trusted_tests._split_core_manifest(
        full_manifest, external_entries
    )
    command = shlex.split(
        trusted_tests._core_id_command(core_manifest), posix=(os.name != "nt")
    )
    # The helper renders a portable "python3" placeholder; run the interpreter
    # that is executing this script so Windows (no python3 alias) also works.
    command[0] = sys.executable
    return command, [str(tests_dir)]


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
    parser.add_argument(
        "--test-log",
        type=Path,
        help="Write the captured test runner output to this file as diagnostics. "
        "It is not part of the evidence bundle.",
    )
    parser.add_argument(
        "--deps-dir",
        type=Path,
        help="Isolated dependency prefix (a `pip install --target` directory). "
        "Appended to the child's PYTHONPATH and its console-script directory "
        "prepended to PATH through deps_scripts.script_dirs_for, the one place that "
        "answers where --target put them, so the evidence run and the verdict run "
        "given: a missing prefix would turn 'the installer never ran' into "
        "'the pull request broke imports'.",
    )
    parser.add_argument("--oidc-token-file", type=Path)
    parser.add_argument(
        "--external-tests",
        default="",
        help="Comma-separated test modules/case ids excluded from the gate; "
        "empty runs the supplied full command.",
    )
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
    # Reuse the subject patch builder: a second ``git diff`` here previously
    # omitted --binary, so binary files produced a mismatched patch_digest and
    # failed closed. One builder keeps the two measurements identical.
    patch = build_patch(args.repo, base, head)
    policy = load_policy(args.policy)
    try:
        decision = classify(paths, policy)
    except Exception as exc:  # fail closed: an unevaluated tree must never look green
        decision = {"risk": "unknown", "error": f"classification failed: {exc}"}
    test_files = [path for path in paths if path.startswith("tests/")]
    test_cwd = (args.test_cwd or args.repo).resolve()
    external_entries = [entry.strip() for entry in args.external_tests.split(",") if entry.strip()]
    extra_pythonpath: list[str] = []
    if external_entries:
        # Bound the preflight to the same external-filtered core set as the
        # verdict, so the zero-skip rule is measured over runnable tests only.
        command, extra_pythonpath = select_core_test_command(test_cwd, external_entries)
    else:
        # POSIX splitting strips backslashes, which breaks Windows interpreter
        # paths such as C:\...\python.exe into one mangled executable name.
        command = shlex.split(args.test_command, posix=(os.name != "nt"))
    # The hardened test command uses -P, so the working directory is never
    # implicitly trusted on sys.path. The repository root (and the tests
    # directory for explicit core ids) are supplied explicitly instead.
    #
    # The inherited PYTHONPATH is resolved against ``args.repo`` before it is
    # kept. The workflow exports a *relative* entry (``PYTHONPATH=src``) from
    # the checkout root, but the subprocess runs in ``--test-cwd`` (a separate
    # base-tree checkout), where that relative entry no longer names this
    # repository's ``src``. Left as-is it silently drops the source tree, the
    # suite stops importing ``change_harness``, and hundreds of import errors
    # are reported as if the pull request had broken them (#418/#414 evidence:
    # collected 2481 / passed 0 / failed 1 against a tree that runs green).
    child_env = {
        key: value
        for key, value in os.environ.items()
        # The job-level environment carries the onboarding App's private key
        # (consumer PR workflow, `env:` block). The raw suite runs pull request
        # code, and its output is now written to a log; a credential handed to
        # that process is one `print(os.environ)` away from an artifact. The
        # verdict path already runs behind an allowlist (trusted_tests); the
        # raw path keeps its inherited environment minus anything that names a
        # credential. A consumer whose tests need such a variable is asking the
        # pull request job to hold a secret, which is the thing to refuse.
        if not _CREDENTIAL_ENV.search(key)
    }
    existing_path = child_env.get("PYTHONPATH", "")
    inherited = [
        entry
        for entry in (_absolutise_path_entry(raw, args.repo) for raw in existing_path.split(os.pathsep))
        if entry
    ]
    deps_dir = _resolve_deps_dir(getattr(args, "deps_dir", None))
    deps_entries = [str(deps_dir)] if deps_dir is not None else []
    child_env["PYTHONPATH"] = os.pathsep.join(
        [str(test_cwd), *extra_pythonpath, *deps_entries, *inherited]
    )
    if deps_dir is not None:
        # The dirs that actually hold an executable, from the one place that
        # knows how ``pip --target`` lays them out. ``is_dir()`` alone answered
        # "did a directory exist": a self-hosted runner's reused temp directory
        # keeps a stale, empty ``bin/``, pip then writes the script to the
        # target root, and ``bin`` on PATH found nothing - the suite skipped and
        # the zero-skip rule failed the run.
        # No executable at all is not an error: the verdict path
        # (``trusted_tests._validate_deps_dir``) accepts any existing prefix, and
        # a consumer whose dependencies are libraries only has no console
        # scripts to put on PATH. The prefix still goes on PYTHONPATH; a tool a
        # test needs and cannot find surfaces as a skip the zero-skip rule fails.
        script_dirs = deps_scripts.script_dirs_for(deps_dir)
        runner_path = child_env.get("PATH", "")
        child_env["PATH"] = os.pathsep.join(
            [*script_dirs, *([runner_path] if runner_path else [])]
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
    test_output = test.stdout + test.stderr
    if args.test_log is not None:
        # The captured output is the only record of *why* the suite ended the
        # way it did. Kept nowhere, a FAIL read as "aborted after Ran N tests"
        # with nothing to tell a crash, a lost summary line and a real failure
        # apart (LegacyPilot #271/#292 raw evidence). The log is diagnostics, not
        # evidence: it never enters the bundle or a verdict. It is written from
        # the end, bounded, because a runaway suite can print without limit and
        # the result is always at the end.
        args.test_log.write_bytes(
            test_output.encode("utf-8", errors="replace")[-_TEST_LOG_MAX_BYTES:]
        )
    counts = parse_tests(test.stdout + test.stderr, test.returncode)
    # ``None`` means "the output did not say", which is not the same as zero and
    # must never be folded into a verdict as if it were (see parse_tests).
    tests_ok = (
        test.returncode == 0
        and counts["failed"] == 0
        and (counts["collected"] or 0) > 0
        # Zero-skip rule (issue #304): a skipped test asserts nothing, so a suite
        # that proves itself by skipping is not evidence of a green tree.
        and counts["skipped"] == 0
    )
    # A C0 change is a constitutional change: `verify_documents` refuses every
    # C0 permit outright ("C0 change requires root approval"), so no amount of
    # local test evidence can make this bundle admissible. Report the test facts
    # without dressing them up as a PASS the gate will never honour - the old
    # shape uploaded `verdict: PASS` for a C0 PR that the verdict job then
    # refused, which made a policy block look like a test or binding failure.
    policy_blocked = decision["risk"] == "C0"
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
        if counts["failed"] is not None and counts["failed"] > 0:
            reasons.append(f"{counts['failed']} failed")
        if counts["collected"] is None or counts["collected"] == 0:
            reasons.append("no tests collected")
        # Zero-skip rule (issue #304): a skipped test asserts nothing, so a suite
        # that proves itself by skipping is not evidence of a green tree.
        if counts["skipped"] is not None and counts["skipped"] > 0:
            reasons.append(f"{counts['skipped']} skipped")
        # An unknown count is named as unknown. "1 failed" used to stand in for
        # a crashed interpreter, an aborted run and a real single failure alike.
        unparsed = counts.get("reason")
        if unparsed:
            reasons.append(unparsed)
        if test.returncode != 0:
            reasons.append(f"tests failed (exit {test.returncode})")
        reasons = reasons or ["tests failed"]
    if policy_blocked and not reasons:
        # Name the actual blocker. Otherwise a green test run would produce a
        # PASS bundle for a C0 change and the refusal would only surface three
        # jobs later, looking like a binding failure instead of a policy block.
        reasons.append(C0_ROOT_APPROVAL_REASON)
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
            "verdict": "PASS" if tests_ok and not policy_blocked else "FAIL",
            "computed_at": now,
            "reasons": reasons,
        },
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "test_files_changed": bool(test_files),
            **counts,
        },
        "verdict": "PASS" if tests_ok and not policy_blocked else "FAIL",
        "signatures": [],
        "created_at": now,
        "limitations": "CI evidence generated from local test execution; signing is a separate step",
    }
    if policy_blocked:
        evidence["policy_block"] = {
            "risk_class": "C0",
            "reason": C0_ROOT_APPROVAL_REASON,
        }
    args.out.write_text(json.dumps(evidence, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({"ok": tests_ok, "risk": decision["risk"], "out": str(args.out)}, indent=2))
    if evidence["verdict"] != "PASS":
        _print_test_tail(test_output, test.returncode)
    return 0 if tests_ok and not policy_blocked else 1


_TEST_TAIL_LINES = 60
_TEST_TAIL_LINE_WIDTH = 400
_TEST_LOG_MAX_BYTES = 1024 * 1024
_CREDENTIAL_ENV = re.compile(
    r"PRIVATE_KEY|SECRET|TOKEN|PASSWORD|PASSPHRASE|CREDENTIAL", re.IGNORECASE
)


def _print_test_tail(test_output: str, returncode: int) -> None:
    """Echo the end of the captured test output to the job log.

    The evidence step ends with ``|| true``, so a FAIL is otherwise a one-line
    JSON summary whose ``reason`` cannot distinguish a crash from a lost result
    line. The tail is printed for the person reading the run; the gate keeps
    reading only the bundle.
    """
    lines = [line[:_TEST_TAIL_LINE_WIDTH] for line in test_output.splitlines()]
    tail = lines[-_TEST_TAIL_LINES:]
    print(
        f"\n--- raw evidence is not PASS: test runner exit {returncode}; "
        f"last {len(tail)} of {len(lines)} output lines ---",
        file=sys.stderr,
    )
    for line in tail:
        print(f"  | {line}", file=sys.stderr)
    print("--- end of test output tail ---", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
