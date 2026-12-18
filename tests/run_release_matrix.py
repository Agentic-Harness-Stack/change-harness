"""Run and parse the four release suites with expected-skip checks."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROOT_ENV = {"PYTHONPATH": os.pathsep.join((str(REPO / "src"), str(REPO / "scripts")))}
SERVICE_ENV = {
    "PYTHONPATH": os.pathsep.join(
        (
            str(REPO / "services" / "control-plane" / "src"),
            str(REPO / "services" / "signer" / "src"),
            str(REPO / "services" / "publisher" / "src"),
            str(REPO / "services" / "merger" / "src"),
        )
    )
}
ROOT_SKIPS = 4
SERVICE_SKIPS = 1
SUITE_ORDER = ("root", "service", "node", "hidden")
SKIP_PROFILES: dict[str, dict[str, int]] = {
    "local": {"root": ROOT_SKIPS, "service": SERVICE_SKIPS},
    "ci": {"root": ROOT_SKIPS, "service": 0},
    "acceptance": {"root": 14, "service": 2},
}
DEFAULT_SKIP_PROFILE = "local"
SKIP_SUITE_NAMES = ("root", "service")
EVIDENCE_SCHEMA = "change-harness/release-test-matrix/v1"
NO_COLOR_ENV = {
    "NO_COLOR": "1",
    "FORCE_COLOR": "0",
    "CLICOLOR": "0",
    "CLICOLOR_FORCE": "0",
}
_ANSI_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\)|[@-_])"
)


def _parse_unittest(output: str) -> tuple[int, int]:
    ran = re.search(r"^Ran (\d+) tests?", output, re.M)
    if not ran:
        raise ValueError("unittest output has no 'Ran N tests' line")
    skipped_match = re.search(r"^OK(?: \(skipped=(\d+)\))?", output, re.M)
    if not skipped_match:
        raise ValueError("unittest output is not OK")
    skipped = int(skipped_match.group(1) or 0)
    return int(ran.group(1)), skipped


def _parse_node(output: str) -> tuple[int, int]:
    passed = re.search(r"(?:ℹ|i) pass (\d+)", output)
    failed = re.search(r"(?:ℹ|i) fail (\d+)", output)
    if not passed or not failed:
        raise ValueError("node test output has no pass/fail summary")
    return int(passed.group(1)), int(failed.group(1))


def _strip_ansi(output: str) -> str:
    return _ANSI_RE.sub("", output)


@dataclass(frozen=True)
class RunResult:
    returncode: int
    output: str


@dataclass(frozen=True)
class SuiteSpec:
    name: str
    command: Callable[[], list[str]]
    env: Mapping[str, str]
    parser: Callable[[str], tuple[int, int]]
    kind: str
    checks_skips: bool = False


def _python_unittest(*args: str) -> list[str]:
    return [sys.executable, "-m", "unittest", "discover", *args]


SUITES: dict[str, SuiteSpec] = {
    "root": SuiteSpec(
        name="root",
        command=lambda: _python_unittest("-s", "tests"),
        env=ROOT_ENV,
        parser=_parse_unittest,
        kind="unittest",
        checks_skips=True,
    ),
    "service": SuiteSpec(
        name="service",
        command=lambda: _python_unittest(
            "-s",
            "services/control-plane/tests",
            "-t",
            "services/control-plane/tests",
        ),
        env=SERVICE_ENV,
        parser=_parse_unittest,
        kind="unittest",
        checks_skips=True,
    ),
    "node": SuiteSpec(
        name="node",
        command=lambda: ["npm", "--prefix", "gate/github", "test"],
        env={},
        parser=_parse_node,
        kind="node",
    ),
    "hidden": SuiteSpec(
        name="hidden",
        command=lambda: _python_unittest("-s", "gate/admission-tests"),
        env=ROOT_ENV,
        parser=_parse_unittest,
        kind="unittest",
    ),
}


class MatrixFailure(Exception):
    def __init__(
        self,
        suite: str,
        check: str,
        message: str,
        *,
        output: str = "",
        entry: Mapping[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.suite = suite
        self.check = check
        self.message = message
        self.output = output
        self.entry = dict(entry or {})


def _parse_expected_skips(value: str) -> dict[str, int]:
    if not value.strip():
        raise ValueError("expected-skips must be a comma-separated list of suite=count")
    parsed: dict[str, int] = {}
    for item in value.split(","):
        name, separator, raw = item.partition("=")
        name = name.strip()
        raw = raw.strip()
        if not separator or not name or not raw:
            raise ValueError(f"invalid expected-skips entry {item!r}; use suite=count")
        if name not in SKIP_SUITE_NAMES:
            allowed = ", ".join(SKIP_SUITE_NAMES)
            raise ValueError(
                f"expected-skips does not support {name!r}; choose from {allowed}"
            )
        try:
            count = int(raw)
        except ValueError:
            raise ValueError(
                f"expected-skips for {name} must be an integer, got {raw!r}"
            ) from None
        if count < 0:
            raise ValueError(f"expected-skips for {name} must be >= 0, got {count}")
        parsed[name] = count
    return parsed


def _expected_skips_arg(value: str) -> dict[str, int]:
    try:
        return _parse_expected_skips(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _parse_suites(values: Sequence[str]) -> tuple[str, ...]:
    names: list[str] = []
    for value in values:
        names.extend(part.strip() for part in value.split(","))
    if not names or any(not name for name in names):
        raise ValueError("suite selection contains an empty name")
    unknown = sorted(set(names) - set(SUITE_ORDER))
    if unknown:
        raise ValueError(
            f"unknown suite(s): {', '.join(unknown)}; choose from {', '.join(SUITE_ORDER)}"
        )
    selected = set(names)
    return tuple(name for name in SUITE_ORDER if name in selected)


def _resolve_expected_skips(
    profile: str, overrides: Mapping[str, int] | None
) -> dict[str, int]:
    if profile not in SKIP_PROFILES:
        allowed = ", ".join(SKIP_PROFILES)
        raise ValueError(f"unknown skip profile {profile!r}; choose from {allowed}")
    expected = dict(SKIP_PROFILES[profile])
    if overrides:
        expected.update(overrides)
    return expected


def _run(command: list[str], env: Mapping[str, str]) -> RunResult:
    resolved = dict(os.environ)
    resolved.update(env)
    resolved.update(NO_COLOR_ENV)
    result = subprocess.run(
        command,
        cwd=REPO,
        env=resolved,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    return RunResult(result.returncode, _strip_ansi(result.stdout + result.stderr))


def _git_sha() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError:
        return "unknown"
    sha = result.stdout.strip()
    return sha if result.returncode == 0 and sha else "unknown"


def _write_log(log_dir: Path, suite: str, output: str) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / f"{suite}.log"
    text = output if output.endswith("\n") else output + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def _write_evidence(path: Path, evidence: Mapping[str, object]) -> str | None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(evidence, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        return f"cannot write {path}: {exc}"
    return None


def _execute_suite(
    spec: SuiteSpec,
    expected_skips: Mapping[str, int],
    log_dir: Path | None,
) -> dict[str, object]:
    command = spec.command()
    entry: dict[str, object] = {"status": "passed", "command": command}
    try:
        result = _run(command, spec.env)
    except OSError as exc:
        raise MatrixFailure(
            spec.name,
            "start",
            f"could not start {command[0]}: {exc}",
            entry=entry,
        ) from None
    if log_dir is not None:
        try:
            entry["log"] = str(_write_log(log_dir, spec.name, result.output))
        except OSError as exc:
            raise MatrixFailure(
                spec.name,
                "log",
                f"could not write log: {exc}",
                output=result.output,
                entry=entry,
            ) from None
    if result.returncode != 0:
        raise MatrixFailure(
            spec.name,
            "command",
            f"command failed (exit {result.returncode})",
            output=result.output,
            entry=entry,
        )
    try:
        first, second = spec.parser(result.output)
    except ValueError as exc:
        raise MatrixFailure(
            spec.name,
            "parse",
            str(exc),
            output=result.output,
            entry=entry,
        ) from None
    if spec.kind == "node":
        entry.update(passed=first, failed=second)
        if second:
            raise MatrixFailure(
                spec.name,
                "failures",
                f"failed {second} tests",
                output=result.output,
                entry=entry,
            )
        return entry
    entry.update(tests=first, skipped=second)
    expected = expected_skips.get(spec.name) if spec.checks_skips else None
    if expected is not None:
        entry["expected_skips"] = expected
        if second != expected:
            raise MatrixFailure(
                spec.name,
                "skips",
                f"skipped {second}, expected {expected}",
                output=result.output,
                entry=entry,
            )
    return entry


def _report_failure(
    evidence: dict[str, object],
    evidence_path: Path | None,
    failure: MatrixFailure,
) -> int:
    evidence["status"] = "failed"
    entry = dict(failure.entry)
    entry.update(status="failed", check=failure.check, error=failure.message)
    if failure.output:
        entry["output"] = failure.output
    evidence[failure.suite] = entry

    write_error = _write_evidence(evidence_path, evidence) if evidence_path else None
    print(
        f"release-matrix: {failure.suite} ({failure.check}): {failure.message}",
        file=sys.stderr,
    )
    if evidence_path:
        if write_error:
            print(f"release-matrix: evidence: {write_error}", file=sys.stderr)
        else:
            print(f"release-matrix: evidence: {evidence_path}", file=sys.stderr)
    log = entry.get("log")
    if isinstance(log, str):
        print(f"release-matrix: log: {log}", file=sys.stderr)
    if (not evidence_path or write_error) and not log and failure.output:
        print(failure.output, file=sys.stderr, end="" if failure.output.endswith("\n") else "\n")
    return 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--root-only",
        action="store_true",
        help="run only the root suite (same as --suites root)",
    )
    selection.add_argument(
        "--suites",
        nargs="+",
        metavar="SUITE",
        help="suites to run: root, service, node, hidden (space or comma separated)",
    )
    parser.add_argument(
        "--skip-profile",
        choices=tuple(SKIP_PROFILES),
        default=DEFAULT_SKIP_PROFILE,
        help="expected-skip profile: local root=4/service=1, ci root=4/service=0, acceptance root=14/service=2",
    )
    parser.add_argument(
        "--expected-skips",
        type=_expected_skips_arg,
        action="append",
        default=None,
        metavar="SUITE=COUNT",
        help="override profile skip counts, e.g. root=4,service=0; may be repeated",
    )
    parser.add_argument(
        "--evidence",
        type=Path,
        default=None,
        help="write JSON evidence here (also written when a suite fails)",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=None,
        help="write full ANSI-free <suite>.log output files in this directory",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.root_only:
        suites = ("root",)
    elif args.suites is None:
        suites = SUITE_ORDER
    else:
        try:
            suites = _parse_suites(args.suites)
        except ValueError as exc:
            parser.error(str(exc))

    overrides: dict[str, int] = {}
    for values in args.expected_skips or ():
        overrides.update(values)
    try:
        expected_skips = _resolve_expected_skips(args.skip_profile, overrides or None)
    except ValueError as exc:
        parser.error(str(exc))

    evidence: dict[str, object] = {
        "schema": EVIDENCE_SCHEMA,
        "sha": _git_sha(),
        "skip_profile": args.skip_profile,
        "expected_skips": expected_skips,
        "suites": list(suites),
        "status": "passed",
    }

    for name in suites:
        try:
            evidence[name] = _execute_suite(SUITES[name], expected_skips, args.log_dir)
        except MatrixFailure as failure:
            return _report_failure(evidence, args.evidence, failure)

    write_error = _write_evidence(args.evidence, evidence) if args.evidence else None
    if write_error:
        print(f"release-matrix: evidence: {write_error}", file=sys.stderr)
        return 1
    print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
