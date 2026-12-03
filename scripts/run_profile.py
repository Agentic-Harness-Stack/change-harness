"""Execute a consumer verification profile.

The non-test phases run directly. A tests phase must declare a JUnit path in
the profile; the runner parses that report into the trusted-test counts consumed
by the verification report. A shell exit code alone is never accepted as test
evidence.

The command runs with a minimal environment. It never reads secrets and never
writes a merge permit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Mapping, Sequence

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
_SCRIPTS = Path(__file__).resolve().parent
for path in (_REPO_SRC, _SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from change_harness.runtime import is_placeholder_command, placeholder_error
from change_harness.verification import PhaseResult, load_profile, plan
from change_harness.verification_report import REPORT_SCHEMA
from verification_report import build_report, write_report

_ENV_ALLOWLIST = frozenset(
    {
        "PATH",
        "HOME",
        "USERPROFILE",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "VIRTUAL_ENV",
        "UV_CACHE_DIR",
        "UV_INDEX_URL",
        "DEPS_DIR",
        "RUNNER_TEMP",
    }
)


class ProfileRunError(RuntimeError):
    """A profile cannot be executed safely or is incomplete."""


def _child_env() -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _ENV_ALLOWLIST
    }
    deps = env.get("DEPS_DIR", "").strip()
    if deps:
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = deps + (os.pathsep + existing if existing else "")
    runner_temp = env.get("RUNNER_TEMP", "").strip()
    if runner_temp:
        uv_bin = Path(runner_temp) / "uv-tool" / "bin"
        if uv_bin.is_dir():
            env["PATH"] = str(uv_bin) + os.pathsep + env.get("PATH", "")
    return env


def _run_phase(command: str, timeout: int, root: Path) -> PhaseResult:
    try:
        result = subprocess.run(
            command,
            cwd=root,
            env=_child_env(),
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return PhaseResult("phase", False, str(exc))
    detail = (result.stderr or result.stdout or "").strip()[:800]
    return PhaseResult("phase", result.returncode == 0, detail)


def _junit_counts(path: Path) -> dict[str, int]:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ProfileRunError(f"cannot read JUnit report: {exc}") from exc
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    if not suites:
        raise ProfileRunError("JUnit report contains no testsuite")
    tests = failures = errors = skipped = 0
    for suite in suites:
        tests += int(suite.get("tests", "0"))
        failures += int(suite.get("failures", "0"))
        errors += int(suite.get("errors", "0"))
        skipped += int(suite.get("skipped", "0"))
    return {
        "collected": tests,
        "failed": failures + errors,
        "skipped": skipped,
    }


def run_profile(
    *,
    root: Path,
    profile_path: Path,
    cadence: str,
    risk: str,
    base: str,
    head: str,
    tree: str,
    phase_results_out: Path,
    report_out: Path,
) -> dict[str, Any]:
    profile = load_profile(profile_path)
    planned = plan(profile, cadence, risk)
    if not planned.ok:
        raise ProfileRunError(planned.reason or "verification plan is blocked")
    # Sweep every selected phase before running any of them. A placeholder is a
    # to-do left by the profile generator, and the previous per-phase check only
    # noticed it when its turn came: a real ``static`` command ran and wrote
    # its output before ``tests`` was rejected, so a half-executed run reported
    # "Nothing was executed". Nothing may run once any selected phase is unfilled.
    unfilled = [
        (name, profile.phases[name].command)
        for name in planned.required
        if is_placeholder_command(profile.phases[name].command)
    ]
    if unfilled:
        raise ProfileRunError(
            " ".join(
                placeholder_error(name, command, Path(profile_path))
                for name, command in unfilled
            )
        )
    results: dict[str, PhaseResult] = {}
    for name in planned.required:
        if name == "tests":
            continue
        phase = profile.phases[name]
        result = _run_phase(phase.command, phase.timeout, root)
        results[name] = PhaseResult(name, result.passed, result.detail)
        if not result.passed:
            break

    trusted_payload: dict[str, Any] = {
        "base_sha": base,
        "head_sha": head,
        "failed": 0,
        "collected": 1,
        "skipped": 0,
    }
    if "tests" in planned.required:
        phase = profile.phases["tests"]
        if phase.junit is None:
            raise ProfileRunError("tests phase must declare a junit path")
        result = _run_phase(phase.command, phase.timeout, root)
        junit_path = root / phase.junit
        if not junit_path.is_file():
            raise ProfileRunError(f"tests phase did not produce {junit_path}")
        counts = _junit_counts(junit_path)
        trusted_payload.update(counts)
        tests_passed = (
            result.passed
            and counts["failed"] == 0
            and counts["collected"] > 0
            and counts["skipped"] == 0
        )
        detail = result.detail or f"JUnit: {counts}"
        results["tests"] = PhaseResult("tests", tests_passed, detail)

    phase_payload = {
        "schema": "change-harness/profile-results/v0.1",
        "cadence": cadence,
        "risk": risk,
        "phases": {
            name: {"passed": result.passed, "detail": result.detail}
            for name, result in results.items()
        },
    }
    phase_bytes = json.dumps(phase_payload, sort_keys=True).encode("utf-8")
    phase_results_out.write_bytes(phase_bytes + b"\n")
    trusted_bytes = json.dumps(trusted_payload, sort_keys=True).encode("utf-8")
    artifact_digest = "sha256:" + hashlib.sha256(phase_bytes + trusted_bytes).hexdigest()
    fd, trusted_name = tempfile.mkstemp(
        prefix="change-harness-trusted-", suffix=".json"
    )
    os.close(fd)
    trusted = Path(trusted_name)
    try:
        trusted.write_bytes(trusted_bytes)
        report = build_report(
            profile_path=profile_path,
            cadence=cadence,
            risk=risk,
            trusted_tests_path=trusted,
            base=base,
            head=head,
            tree=tree,
            artifact_digest=artifact_digest,
            phase_results={
                name: result.passed
                for name, result in results.items()
                if name != "tests"
            },
        )
    finally:
        trusted.unlink(missing_ok=True)
    write_report(report_out, report)
    return report


def run_tests_only(
    *,
    root: Path,
    profile_path: Path,
    base: str,
    head: str,
    trusted_tests_out: Path,
) -> bool:
    """Run the profile tests phase and write trusted-test counts.

    This is the profile-based counterpart of ``trusted_tests.py`` for projects
    whose tests already emit JUnit (for example pytest). It intentionally runs
    only the tests phase; the caller runs the hidden/admission tests separately.
    """
    profile = load_profile(profile_path)
    planned = plan(profile, "verify", "R1")
    if not planned.ok:
        raise ProfileRunError(planned.reason or "verification plan is blocked")
    if "tests" not in planned.required:
        raise ProfileRunError("R1 profile does not require the tests phase")
    phase = profile.phases["tests"]
    if phase.junit is None:
        raise ProfileRunError("tests phase must declare a junit path")
    result = _run_phase(phase.command, phase.timeout, root)
    junit_path = root / phase.junit
    if not junit_path.is_file():
        raise ProfileRunError(f"tests phase did not produce {junit_path}")
    counts = _junit_counts(junit_path)
    payload = {
        "base_sha": base,
        "head_sha": head,
        **counts,
    }
    trusted_tests_out.write_text(
        json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8"
    )
    return (
        result.passed
        and counts["failed"] == 0
        and counts["collected"] > 0
        and counts["skipped"] == 0
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="change-harness-run-profile")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--cadence", default="verify")
    parser.add_argument("--risk", default="R0")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--tree")
    parser.add_argument("--phase-results-out", type=Path)
    parser.add_argument("--report-out", type=Path)
    parser.add_argument("--tests-only", action="store_true")
    parser.add_argument("--trusted-tests-out", type=Path)
    parser.add_argument(
        "--print-summary",
        action="store_true",
        help="Print a unittest-style summary so ci_evidence.py can parse profile tests.",
    )
    return parser


def _print_test_summary(path: Path, passed: bool) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    collected = int(payload.get("collected", 0))
    failed = int(payload.get("failed", 0))
    skipped = int(payload.get("skipped", 0))
    print(f"Ran {collected} tests in 0.000s")
    if passed:
        print(f"OK (skipped={skipped})" if skipped else "OK")
        return
    if failed == 0:
        failed = 1
    print(f"FAILED (failures={failed}, skipped={skipped})")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.tests_only:
            if args.trusted_tests_out is None:
                raise ProfileRunError("--tests-only requires --trusted-tests-out")
            passed = run_tests_only(
                root=args.root.resolve(),
                profile_path=args.profile,
                base=args.base,
                head=args.head,
                trusted_tests_out=args.trusted_tests_out,
            )
            if args.print_summary:
                _print_test_summary(args.trusted_tests_out, bool(passed))
            print(
                json.dumps(
                    {
                        "ok": bool(passed),
                        "trusted_tests": str(args.trusted_tests_out),
                    },
                    sort_keys=True,
                )
            )
            return 0 if passed else 1
        if not args.tree or args.phase_results_out is None or args.report_out is None:
            raise ProfileRunError(
                "normal profile execution requires --tree, --phase-results-out, and --report-out"
            )
        report = run_profile(
            root=args.root.resolve(),
            profile_path=args.profile,
            cadence=args.cadence,
            risk=args.risk,
            base=args.base,
            head=args.head,
            tree=args.tree,
            phase_results_out=args.phase_results_out,
            report_out=args.report_out,
        )
    except (OSError, ValueError, ProfileRunError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "ok": bool(report.get("passed")),
                "report": str(args.report_out),
                "schema": REPORT_SCHEMA,
            },
            sort_keys=True,
        )
    )
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
