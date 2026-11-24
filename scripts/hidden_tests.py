"""Run main-controlled hidden tests against a PR head tree.

The hidden-test directory is supplied explicitly by the caller (normally from a
trusted main checkout) and is copied into a temporary extraction of the head
commit.  Tests that the pull request can edit, such as ``tests/``, are never
executed and the caller's checkout is not modified.

The expected test IDs come from
:func:`change_harness.test_manifest.build_manifest`; the verbose ``unittest``
run must report exactly those IDs.  Any missing, unexpected, empty, ambiguous,
timed-out, or failed run is reported as non-passing and never authorizes a
merge.  Hidden tests must use ``unittest.TestCase`` methods: module-level
``test_*`` functions appear in the manifest but are not discovered by
``unittest``, so they make the run fail closed as missing IDs.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

from change_harness.test_manifest import (
    TestManifest,
    build_manifest,
    manifest_digest,
    missing_expected,
    unexpected_ids,
)

REPORT_SCHEMA = "change-harness/hidden-tests/v0.1"
RESULTS_SCHEMA = "change-harness/hidden-test-results/v0.1"
_RUNNER_NAME = "_hidden_runner.py"
_RESULTS_NAME = "_hidden_results.json"
_ZERO_DIGEST = "sha256:" + "0" * 64
_RUN_DIR_NAME = ".hidden_tests"
_FORBIDDEN_TEST_ROOTS = frozenset({"tests", ".git"})
_RESULT_LINE = re.compile(
    r"^(?P<label>[^\s()]+)\s+\((?P<test_id>[^()\s]+)\)(?:\s+\.\.\..*)?$"
)
_RAN_LINE = re.compile(r"^Ran (?P<count>\d+) tests? in .*$", re.MULTILINE)
_SKIPPED_LINE = re.compile(r"\bskipped=(\d+)")
_FAILURES_LINE = re.compile(r"\bfailures=(\d+)")
_ERRORS_LINE = re.compile(r"\berrors=(\d+)")
_ENV_KEYS = frozenset(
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
    }
)


class HiddenTestsError(RuntimeError):
    """Raised when hidden tests cannot be run under the required policy."""


class OutputParseError(HiddenTestsError):
    """Verbose unittest output is empty, malformed, or ambiguous."""


def _valid_test_id(test_id: str) -> bool:
    parts = test_id.split(".")
    return len(parts) >= 2 and all(part.isidentifier() for part in parts)


def _looks_like_result_line(line: str) -> bool:
    if "(" not in line or ")" not in line or "..." not in line:
        return False
    return line.startswith(("test", "FAIL:", "ERROR:"))


def parse_actual_ids(output: str) -> list[str]:
    """Return the sorted IDs reported by a verbose unittest run.

    The reported ``Ran N tests`` summary must match the number of verbose result
    lines.  Empty, duplicated, malformed, and ambiguous result lines raise
    :class:`OutputParseError` so the caller fails closed.
    """

    ids: list[str] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("Ran ") or re.fullmatch(r"OK( \(.*\))?", line):
            continue
        if re.fullmatch(r"FAILED \(.*\)", line):
            continue
        match = _RESULT_LINE.match(line)
        if match is None:
            if _looks_like_result_line(line):
                raise OutputParseError(f"ambiguous unittest result line: {line!r}")
            continue
        test_id = match.group("test_id")
        if not _valid_test_id(test_id):
            raise OutputParseError(f"malformed unittest test id: {test_id!r}")
        ids.append(test_id)
    if not ids:
        raise OutputParseError("verbose unittest output did not contain any test ids")
    duplicates = sorted(item for item, count in Counter(ids).items() if count > 1)
    if duplicates:
        raise OutputParseError("duplicate test ids in verbose output: " + ", ".join(duplicates))
    counts = _RAN_LINE.findall(output)
    if len(counts) != 1:
        raise OutputParseError("unittest summary must contain exactly one 'Ran N tests' line")
    reported = int(counts[0])
    if reported != len(ids):
        raise OutputParseError(
            f"unittest reported {reported} tests but verbose output contained {len(ids)} ids"
        )
    return sorted(ids)


def _summary_counts(output: str) -> dict[str, int]:
    skipped = failures = errors = 0
    summary = [
        line.strip()
        for line in output.splitlines()
        if line.strip().startswith(("OK", "FAILED"))
    ]
    if summary:
        line = summary[-1]
        for pattern, key in (
            (_SKIPPED_LINE, "skipped"),
            (_FAILURES_LINE, "failures"),
            (_ERRORS_LINE, "errors"),
        ):
            match = pattern.search(line)
            if match is not None:
                value = int(match.group(1))
                if key == "skipped":
                    skipped = value
                elif key == "failures":
                    failures = value
                else:
                    errors = value
    return {"skipped": skipped, "failures": failures, "errors": errors}


def _ids_digest(ids: list[str]) -> str:
    if not ids:
        return ""
    manifest = TestManifest(
        ids=tuple(sorted(ids)),
        digest=_ZERO_DIGEST,
        file_count=0,
        files=(),
    )
    return manifest_digest(manifest)


def _digest_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _resolve_tests_dir(repo_root: Path, tests_dir: str | Path) -> tuple[Path, str]:
    candidate = Path(tests_dir)
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(repo_root)
    except ValueError as exc:
        raise HiddenTestsError(
            f"hidden tests directory is outside the provided root: {resolved}"
        ) from exc
    if relative == Path("."):
        raise HiddenTestsError("hidden tests directory must not be the repository root")
    first = relative.parts[0].casefold()
    if first in _FORBIDDEN_TEST_ROOTS:
        raise HiddenTestsError(
            "hidden tests directory must not be inside tests/ or .git/: "
            + relative.as_posix()
        )
    if not resolved.exists():
        raise HiddenTestsError(f"hidden tests directory does not exist: {resolved}")
    if not resolved.is_dir():
        raise HiddenTestsError(f"hidden tests path is not a directory: {resolved}")
    return resolved, relative.as_posix()


def _git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise HiddenTestsError(detail or f"git {' '.join(args)} failed")
    return result.stdout


def _head_sha(repo: Path, head: str) -> str:
    if not head or head.startswith("-"):
        raise HiddenTestsError(f"invalid head revision: {head!r}")
    raw = _git(repo, "rev-parse", "--verify", f"{head}^{{commit}}").decode(
        "utf-8", errors="replace"
    ).strip()
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", raw):
        raise HiddenTestsError(f"could not resolve head revision: {head!r}")
    return raw


def _child_env(worktree: Path) -> dict[str, str]:
    """Build a minimal environment for the hidden test subprocess.

    Only allowlisted variables are inherited so GitHub/Actions/Runner secrets
    and arbitrary parent variables never reach the extracted head tree. The
    head ``src`` directory is supplied explicitly through ``PYTHONPATH``.
    """

    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _ENV_KEYS
    }
    env["PYTHONPATH"] = str(worktree / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONHASHSEED"] = "0"
    return env


def _as_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _record_output(
    report: dict,
    output: str,
    returncode: int,
    manifest: TestManifest,
) -> None:
    try:
        actual = parse_actual_ids(output)
    except OutputParseError as exc:
        report.update(
            {
                "actual_ids": [],
                "actual_digest": "",
                "collected": 0,
                "passed": 0,
                "failed": 1,
                "skipped": 0,
                "missing_ids": list(manifest.ids),
                "unexpected_ids": [],
                "error": str(exc),
            }
        )
        report["reasons"].append(str(exc))
        return

    missing = list(missing_expected(actual, manifest))
    unexpected = list(unexpected_ids(actual, manifest))
    summary = _summary_counts(output)
    skipped = summary["skipped"]
    failed = 0 if returncode == 0 else max(summary["failures"] + summary["errors"], 1)
    if skipped > len(actual):
        report["error"] = "unittest reported more skipped tests than test ids"
        report["reasons"].append(report["error"])
        failed = max(failed, 1)
    if missing or unexpected:
        failed = max(failed, 1)
        passed = 0
    else:
        passed = max(len(actual) - skipped - failed, 0)
    report.update(
        {
            "actual_ids": actual,
            "actual_digest": _ids_digest(actual),
            "collected": len(actual),
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "missing_ids": missing,
            "unexpected_ids": unexpected,
        }
    )
    if missing:
        report["reasons"].append("missing hidden test ids: " + ", ".join(missing))
    if unexpected:
        report["reasons"].append("unexpected hidden test ids: " + ", ".join(unexpected))
    if returncode != 0:
        report["reasons"].append(f"unittest exited with code {returncode}")
    if skipped:
        report["reasons"].append(f"hidden tests skipped {skipped} case(s)")


def _execute(
    report: dict,
    *,
    repo_root: Path,
    head_input: str,
    tests_resolved: Path,
    tests_rel: str,
    python: str,
    timeout: float,
) -> None:
    report["tests_dir"] = tests_rel
    manifest = build_manifest(tests_resolved, root=repo_root)
    report["expected_ids"] = list(manifest.ids)
    report["expected_digest"] = manifest.digest

    head_sha = _head_sha(repo_root, head_input)
    report["head"] = head_sha

    with tempfile.TemporaryDirectory(prefix="change-harness-hidden-") as tmp:
        worktree = Path(tmp) / "head"
        worktree.mkdir()
        archive = _git(repo_root, "archive", "--format=tar", head_sha)
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            tar.extractall(worktree, filter="data")

        run_tests = worktree / _RUN_DIR_NAME
        shutil.copytree(
            tests_resolved,
            run_tests,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )

        runner = worktree / _RUNNER_NAME
        shutil.copyfile(Path(__file__).with_name("hidden_test_runner.py"), runner)
        results_path = worktree / _RESULTS_NAME
        argv = [
            python,
            "-I",
            "-B",
            _RUNNER_NAME,
            "--tests-dir",
            _RUN_DIR_NAME,
            "--out",
            _RESULTS_NAME,
        ]
        report["command"] = argv
        try:
            completed = subprocess.run(
                argv,
                cwd=worktree,
                env=_child_env(worktree),
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            output = _as_text(exc.stdout) + _as_text(exc.stderr)
            report["log_digest"] = _digest_text(output)
            report["passed"] = 0
            report["failed"] = 1
            report["error"] = f"hidden tests timed out after {timeout:g}s"
            report["reasons"].append(report["error"])
            return

        output = completed.stdout + completed.stderr
        report["log_digest"] = _digest_text(output)
        report["returncode"] = completed.returncode
        try:
            results = json.loads(results_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            report["passed"] = 0
            report["failed"] = 1
            report["error"] = f"hidden test results are missing or unreadable: {exc}"
            report["reasons"].append(report["error"])
            return
        _record_results(report, results, completed.returncode, manifest)


def _record_results(
    report: dict,
    results: object,
    returncode: int,
    manifest: TestManifest,
) -> None:
    """Judge the run from the runner's JSON, never from the child's stdout."""

    def fail(reason: str) -> None:
        report.update(
            {
                "actual_ids": [],
                "actual_digest": "",
                "collected": 0,
                "passed": 0,
                "failed": 1,
                "skipped": 0,
                "missing_ids": list(manifest.ids),
                "unexpected_ids": [],
                "error": reason,
            }
        )
        report["reasons"].append(reason)

    if not isinstance(results, dict):
        fail("hidden test results must be a JSON object")
        return
    if results.get("schema") != RESULTS_SCHEMA:
        fail("hidden test results schema mismatch")
        return
    if results.get("error"):
        fail(f"hidden test runner failed: {results['error']}")
        return
    ids = results.get("ids")
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        fail("hidden test results carry no test ids")
        return

    tampered = results.get("tampered") or []
    if not isinstance(tampered, list):
        fail("hidden test results tamper report is malformed")
        return
    if results.get("isolated") is not True:
        fail("hidden tests did not run in an isolated interpreter")
        return
    path_additions = results.get("path_additions") or []
    foreign_modules = results.get("foreign_modules") or []
    if path_additions or foreign_modules:
        fail(
            "hidden test environment changed: "
            + ", ".join(map(str, list(path_additions) + list(foreign_modules)))
        )
        return
    failures = sorted(str(item) for item in results.get("failures") or [])
    errors = sorted(str(item) for item in results.get("errors") or [])
    skipped_ids = sorted(str(item) for item in results.get("skipped") or [])
    actual = sorted(ids)
    missing = list(missing_expected(actual, manifest))
    unexpected = list(unexpected_ids(actual, manifest))
    failed = len(failures) + len(errors)
    if returncode != 0:
        failed = max(failed, 1)
    if tampered:
        failed = max(failed, 1)
    if skipped_ids:
        failed = max(failed, 1)
    if missing or unexpected:
        failed = max(failed, 1)
        passed = 0
    else:
        passed = max(len(actual) - len(skipped_ids) - failed, 0)
    report.update(
        {
            "actual_ids": actual,
            "actual_digest": _ids_digest(actual),
            "collected": len(actual),
            "passed": passed,
            "failed": failed,
            "skipped": len(skipped_ids),
            "missing_ids": missing,
            "unexpected_ids": unexpected,
            "tampered": [str(item) for item in tampered],
        }
    )
    if missing:
        report["reasons"].append("missing hidden test ids: " + ", ".join(missing))
    if unexpected:
        report["reasons"].append("unexpected hidden test ids: " + ", ".join(unexpected))
    if returncode != 0:
        report["reasons"].append(f"unittest exited with code {returncode}")
    if skipped_ids:
        report["reasons"].append("hidden tests skipped: " + ", ".join(skipped_ids))
    if tampered:
        report["reasons"].append("unittest machinery was modified: " + ", ".join(map(str, tampered)))


def _finalize(report: dict) -> None:
    report["authorizes_merge"] = False
    report["ok"] = bool(
        report["error"] is None
        and report["returncode"] == 0
        and report["failed"] == 0
        and report["skipped"] == 0
        and report["actual_ids"]
        and not report["missing_ids"]
        and not report["unexpected_ids"]
        and report["expected_digest"]
    )


def run_hidden_tests(
    *,
    repo: str | Path,
    head: str,
    out: str | Path,
    tests_dir: str | Path = "hidden_tests",
    python: str = sys.executable,
    timeout: float = 300.0,
) -> dict:
    """Run hidden tests for ``head`` and write a fail-closed JSON report.

    Only paths inside ``repo`` are accepted for ``tests_dir``, and the
    repository's PR-writable ``tests/`` tree is refused.  The head commit is
    extracted to a temporary directory; the caller's checkout is never mutated.
    """

    repo_root = Path(repo).resolve()
    timeout_seconds = float(timeout)
    report: dict = {
        "schema": REPORT_SCHEMA,
        "head": "",
        "head_input": str(head),
        "tests_dir": Path(tests_dir).as_posix(),
        "expected_ids": [],
        "expected_digest": "",
        "actual_ids": [],
        "actual_digest": "",
        "missing_ids": [],
        "unexpected_ids": [],
        "collected": 0,
        "passed": 0,
        "failed": 1,
        "skipped": 0,
        "returncode": None,
        "timeout_seconds": timeout_seconds,
        "log_digest": _digest_text(""),
        "command": [],
        "ok": False,
        "reasons": [],
        "authorizes_merge": False,
        "error": None,
    }
    try:
        if not repo_root.is_dir():
            raise HiddenTestsError(f"repository root is not a directory: {repo_root}")
        if timeout_seconds <= 0:
            raise HiddenTestsError("timeout must be greater than zero")
        if not python:
            raise HiddenTestsError("python executable must not be empty")
        tests_resolved, tests_rel = _resolve_tests_dir(repo_root, tests_dir)
        _execute(
            report,
            repo_root=repo_root,
            head_input=str(head),
            tests_resolved=tests_resolved,
            tests_rel=tests_rel,
            python=str(python),
            timeout=timeout_seconds,
        )
    except Exception as exc:  # fail closed on any execution or validation error
        report["passed"] = 0
        report["failed"] = max(int(report["failed"]), 1)
        report["error"] = str(exc) or exc.__class__.__name__
        report["reasons"].append(report["error"])
    _finalize(report)
    Path(out).write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hidden-tests")
    parser.add_argument(
        "--tests-dir",
        default="hidden_tests",
        help="main-controlled hidden test directory inside --repo",
    )
    parser.add_argument(
        "--repo",
        "--workdir",
        dest="repo",
        default=".",
        help="repository/workdir root that supplies the head and hidden tests",
    )
    parser.add_argument("--head", required=True, help="commit or revision to test")
    parser.add_argument("--out", required=True, type=Path, help="JSON report path")
    parser.add_argument(
        "--python",
        default=sys.executable,
        help="Python executable used to run unittest",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="seconds before the hidden test run is failed closed",
    )
    args = parser.parse_args(argv)

    try:
        report = run_hidden_tests(
            repo=args.repo,
            head=args.head,
            out=args.out,
            tests_dir=args.tests_dir,
            python=args.python,
            timeout=args.timeout,
        )
    except OSError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2
    print(json.dumps({"ok": report["ok"], "out": str(args.out)}, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
