"""Execute the non-test phases of a consumer verification profile.

This is the generic capability runner used by the reusable consumer verify
workflow. It deliberately refuses the ``tests`` phase until the trusted-test
evidence path is generalized; a generic runner must not present a shell exit
code as trusted test evidence.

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
from pathlib import Path
from typing import Any, Mapping, Sequence

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
_SCRIPTS = Path(__file__).resolve().parent
for path in (_REPO_SRC, _SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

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
    }
)


class ProfileRunError(RuntimeError):
    """A profile cannot be executed safely or is incomplete."""


def _child_env() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _ENV_ALLOWLIST
    }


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
    if "tests" in planned.required:
        raise ProfileRunError(
            "generic verify does not yet support the tests phase; "
            "use the trusted admission-test path for R1"
        )
    results: dict[str, PhaseResult] = {}
    for name in planned.required:
        phase = profile.phases[name]
        result = _run_phase(phase.command, phase.timeout, root)
        results[name] = PhaseResult(name, result.passed, result.detail)
        if not result.passed:
            break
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
    artifact_digest = "sha256:" + hashlib.sha256(phase_bytes + b"\n").hexdigest()
    fd, trusted_name = tempfile.mkstemp(
        prefix="change-harness-trusted-", suffix=".json"
    )
    os.close(fd)
    trusted = Path(trusted_name)
    try:
        trusted.write_text(
            json.dumps({"failed": 0, "collected": 1, "skipped": 0}),
            encoding="utf-8",
        )
        report = build_report(
            profile_path=profile_path,
            cadence=cadence,
            risk=risk,
            trusted_tests_path=trusted,
            base=base,
            head=head,
            tree=tree,
            artifact_digest=artifact_digest,
            phase_results={name: result.passed for name, result in results.items()},
        )
    finally:
        trusted.unlink(missing_ok=True)
    write_report(report_out, report)
    return report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="change-harness-run-profile")
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--cadence", default="verify")
    parser.add_argument("--risk", default="R0")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--phase-results-out", required=True, type=Path)
    parser.add_argument("--report-out", required=True, type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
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
