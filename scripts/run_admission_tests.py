"""Run main-controlled hidden tests against a PR head tree.

The hidden-test directory is supplied explicitly by the caller (normally from a
trusted main checkout) and is copied into a temporary extraction of the head
commit.  Tests that the pull request can edit, such as ``tests/``, are never
executed and the caller's checkout is not modified.

Every expected ID is executed in its own fresh Python subprocess by a
main-controlled reporter.  The reporter sends its structured result over a
private file whose path and per-run nonce are delivered on stdin before any
head code is imported, so ordinary stdout/stderr forging, ``sys.exit`` from
head code, and replacement of ``unittest.TestResult`` do not influence the
verdict.  The parent never parses unittest stdout for the verdict.

This is a stronger oracle than a single discovery process, but it is not an
OS-level sandbox: head code still executes in the same interpreter as the
main-controlled reporter.  A deliberately hostile module that inspects live
interpreter state could tamper with the reporter.  Closing that residual gap
requires a sandbox or a separate non-head execution boundary; both are recorded
as explicit limits in the report.

The expected test IDs come from
:func:`change_harness.evidence.test_manifest.build_manifest`
over the main-controlled hidden test files; the run must report exactly those
IDs.  Any missing, unexpected, empty, ambiguous, timed-out, failed, or skipped
run is reported as non-passing and never authorizes a merge.  Hidden tests must
use ``unittest.TestCase`` methods: module-level ``test_*`` functions appear in
the manifest but are not discoverable by ``unittest``, so they make the run fail
closed as missing IDs.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from collections import Counter
from pathlib import Path

from change_harness.evidence.test_manifest import (
    TestManifest,
    build_manifest,
    manifest_digest,
    missing_expected,
    unexpected_ids,
)

REPORT_SCHEMA = "change-harness/hidden-tests/v0.1"
TRUSTED_POLICY_ENV = "CHANGE_HARNESS_POLICY_FILE"
_ZERO_DIGEST = "sha256:" + "0" * 64
_RUN_DIR_NAME = ".admission-tests"
_FORBIDDEN_TEST_ROOTS = frozenset({"tests", ".git"})
_RESULT_LINE = re.compile(
    r"^(?P<label>[^\s()]+)\s+\((?P<test_id>[^()\s]+)\)(?:\s+\.\.\..*)?$"
)
_RAN_LINE = re.compile(r"^Ran (?P<count>\d+) tests? in .*$", re.MULTILINE)
_SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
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
_RESIDUAL_LIMITS = (
    "head code executes in the same interpreter as the main-controlled reporter;"
    " an adversary that inspects live interpreter state can tamper with it",
    "true isolation from head code requires an OS sandbox or a separate"
    " non-head execution boundary, which this runner does not provide",
    "the hidden tests are readable by the head tree; only main-controlled"
    " copies and expected IDs are trusted",
    "a compromised main checkout or Python interpreter is outside this oracle",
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

    This remains available for diagnostics and compatibility.  The trusted
    orchestrator below does not use parsed stdout for its verdict: it consumes
    a nonce-bound structured record written by the main-controlled reporter.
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


def _resolve_trusted_src(repo_root: Path, trusted_src: str | Path | None) -> str | None:
    """Resolve the trusted framework package directory inside ``repo_root``.

    The hidden tests import the ``change_harness`` framework, which is trusted
    main-controlled code and must be loaded from the privileged checkout rather
    than from the untrusted head tree.
    """

    if trusted_src is None:
        return None
    candidate = Path(trusted_src)
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(repo_root)
    except ValueError as exc:
        raise HiddenTestsError(
            f"trusted framework src is outside the provided root: {resolved}"
        ) from exc
    if relative == Path("."):
        raise HiddenTestsError("trusted framework src must not be the repository root")
    if not resolved.is_dir():
        raise HiddenTestsError(f"trusted framework src is not a directory: {resolved}")
    if not (resolved / "change_harness").is_dir():
        raise HiddenTestsError(
            f"trusted framework src does not contain change_harness: {resolved}"
        )
    return resolved.as_posix()


POLICY_FILE_REL = Path("policies") / "change-harness.policy.json"


def _resolve_trusted_policy(repo_root: Path, trusted_policy: str | Path | None) -> str | None:
    """Resolve the trusted change-harness policy file inside ``repo_root``."""

    if trusted_policy is None:
        return None
    candidate = Path(trusted_policy)
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(repo_root)
    except ValueError as exc:
        raise HiddenTestsError(
            f"trusted policy file is outside the provided root: {resolved}"
        ) from exc
    if not resolved.is_file():
        raise HiddenTestsError(f"trusted policy file does not exist: {resolved}")
    return resolved.as_posix()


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
    if not _SHA_RE.fullmatch(raw):
        raise HiddenTestsError(f"could not resolve head revision: {head!r}")
    return raw


def _tree_sha(repo: Path, head_sha: str) -> str:
    raw = _git(repo, "rev-parse", "--verify", f"{head_sha}^{{tree}}").decode(
        "utf-8", errors="replace"
    ).strip()
    if not _SHA_RE.fullmatch(raw):
        raise HiddenTestsError(f"could not resolve head tree: {head_sha!r}")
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
    # Head src is appended to sys.path by the reporter after stdlib imports so
    # a head module named ``unittest``/``json``/etc. cannot shadow the reporter.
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


def _module_name(relative: Path) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    if not parts:
        raise HiddenTestsError(f"malformed hidden test module path: {relative.as_posix()}")
    if not all(part.isidentifier() for part in parts):
        raise HiddenTestsError(f"malformed hidden test module path: {relative.as_posix()}")
    return ".".join(parts)


def _module_for_test_id(test_id: str, manifest: TestManifest) -> str:
    modules = sorted(
        {_module_name(Path(relative)) for relative in manifest.files},
        key=len,
        reverse=True,
    )
    for module in modules:
        if test_id == module or test_id.startswith(module + "."):
            return module
    raise HiddenTestsError(f"cannot map hidden test id to a module: {test_id}")


# The reporter is main-controlled code, not part of the head tree.  It is
# passed with ``-c`` so no reporter file exists for head code to replace before
# the process starts.  Critical functions/classes are captured before any head
# module is imported; ordinary monkeypatching of ``unittest.TestResult``,
# ``print``, or stdout cannot fake the verdict.  The result is written to a
# nonce-bound file whose path is delivered on stdin and is never placed in
# argv or the child environment.
_REPORTER_SOURCE = r'''
from __future__ import annotations

import builtins
import importlib
import json
import os
import sys
import unittest

_JSON_DUMPS = json.dumps
_IMPORT_MODULE = importlib.import_module
_OPEN = open
_TEST_RESULT = unittest.TestResult
_TEST_SUITE = unittest.TestSuite
_TEST_LOADER = unittest.TestLoader
_TEST_CASE_RUN = unittest.TestCase.run
_CAPTURED = {
    "TestCase.run": unittest.TestCase.run,
    "TestResult.startTest": unittest.TestResult.startTest,
    "TestResult.addSuccess": unittest.TestResult.addSuccess,
    "TestResult.addFailure": unittest.TestResult.addFailure,
    "TestResult.addError": unittest.TestResult.addError,
    "TestLoader.discover": unittest.TestLoader.discover,
    "builtins.__import__": builtins.__import__,
    "sys.exit": sys.exit,
}
_BASELINE_PATH = tuple(sys.path)
_BASELINE_MODULES = frozenset(sys.modules)


def _current():
    return {
        "TestCase.run": unittest.TestCase.run,
        "TestResult.startTest": unittest.TestResult.startTest,
        "TestResult.addSuccess": unittest.TestResult.addSuccess,
        "TestResult.addFailure": unittest.TestResult.addFailure,
        "TestResult.addError": unittest.TestResult.addError,
        "TestLoader.discover": unittest.TestLoader.discover,
        "builtins.__import__": builtins.__import__,
        "sys.exit": sys.exit,
    }


def _tampered():
    current = _current()
    return [name for name, original in _CAPTURED.items() if current[name] is not original]


def _path_additions(run_dir, head_src, trusted_src):
    expected = {run_dir, head_src}
    if trusted_src:
        expected.add(trusted_src)
    return [
        entry
        for entry in sys.path
        if entry not in _BASELINE_PATH and entry not in expected
    ]


def _foreign_modules():
    return sorted(
        name
        for name in set(sys.modules) - _BASELINE_MODULES
        if name in {"sitecustomize", "usercustomize"}
    )


def _flatten(suite):
    for item in suite:
        if isinstance(item, _TEST_SUITE):
            yield from _flatten(item)
        else:
            yield item


def _write_report(path, payload):
    with _OPEN(path, "w", encoding="utf-8") as handle:
        handle.write(_JSON_DUMPS(payload, sort_keys=True))
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


def _failure_detail(exc):
    return type(exc).__name__ + ": " + str(exc)


def main():
    bootstrap = json.loads(sys.stdin.read())
    try:
        sys.stdin.close()
    except Exception:
        pass
    report_path = bootstrap["report_path"]
    expected_id = bootstrap["test_id"]
    module_name = bootstrap["module"]
    run_dir = bootstrap["run_dir"]
    head_src = bootstrap["head_src"]
    trusted_src = bootstrap.get("trusted_src")
    trusted_policy = bootstrap.get("trusted_policy")
    if trusted_policy:
        os.environ["CHANGE_HARNESS_POLICY_FILE"] = trusted_policy
    record = {
        "nonce": bootstrap["nonce"],
        "test_id": expected_id,
        "module": module_name,
        "module_ids": [],
        "executed_id": "",
        "outcome": "error",
        "tests_run": 0,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "expected_failures": 0,
        "unexpected_successes": 0,
        "detail": "",
        "isolated": bool(sys.flags.isolated),
        "tampered": [],
        "path_additions": [],
        "foreign_modules": [],
    }
    try:
        if run_dir not in sys.path:
            sys.path.insert(0, run_dir)
        # The trusted framework package is inserted ahead of the head tree so a
        # PR cannot supply a same-named ``change_harness`` package to shadow it.
        if trusted_src and trusted_src not in sys.path:
            sys.path.append(trusted_src)
        if head_src not in sys.path:
            sys.path.append(head_src)
        loader = _TEST_LOADER()
        module = _IMPORT_MODULE(module_name)
        discovered = loader.loadTestsFromModule(module)
        record["module_ids"] = sorted({case.id() for case in _flatten(discovered)})
        suite = loader.loadTestsFromName(expected_id)
        cases = list(_flatten(suite))
        if len(cases) != 1:
            raise AssertionError(
                "expected exactly one test case for "
                + expected_id
                + ", found "
                + str(len(cases))
            )
        case = cases[0]
        record["executed_id"] = case.id()
        if case.id() != expected_id:
            raise AssertionError(
                "loaded test id mismatch: " + case.id() + " != " + expected_id
            )
        result = _TEST_RESULT()
        suite.run(result)
        record.update(
            {
                "tests_run": result.testsRun,
                "failures": len(result.failures),
                "errors": len(result.errors),
                "skipped": len(result.skipped),
                "expected_failures": len(result.expectedFailures),
                "unexpected_successes": len(result.unexpectedSuccesses),
            }
        )
        if result.testsRun == 1 and not (
            result.failures
            or result.errors
            or result.skipped
            or result.expectedFailures
            or result.unexpectedSuccesses
        ):
            record["outcome"] = "passed"
        elif result.skipped and not (
            result.failures
            or result.errors
            or result.expectedFailures
            or result.unexpectedSuccesses
        ):
            record["outcome"] = "skipped"
        else:
            record["outcome"] = "failed"
            details = []
            for label, items in (
                ("failure", result.failures),
                ("error", result.errors),
                ("expected failure", result.expectedFailures),
                ("unexpected success", result.unexpectedSuccesses),
            ):
                if items:
                    details.append(label + ": " + str(len(items)))
            if result.testsRun != 1:
                details.append("tests_run=" + str(result.testsRun))
            record["detail"] = "; ".join(details)
    except BaseException as exc:
        record["outcome"] = "error"
        record["detail"] = _failure_detail(exc)
    record["tampered"] = _tampered()
    record["path_additions"] = _path_additions(run_dir, head_src, trusted_src)
    record["foreign_modules"] = _foreign_modules()
    _write_report(report_path, record)
    return 0 if record["outcome"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _validate_case_report(payload: object, *, nonce: str, test_id: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return ["hidden reporter result is not a JSON object"]
    if payload.get("nonce") != nonce:
        errors.append("hidden reporter nonce mismatch")
    if payload.get("test_id") != test_id:
        errors.append("hidden reporter test id mismatch")
    if payload.get("module") is not None and not isinstance(payload.get("module"), str):
        errors.append("hidden reporter module is invalid")
    outcome = payload.get("outcome")
    if outcome not in {"passed", "failed", "skipped", "error"}:
        errors.append("hidden reporter outcome is invalid")
    if payload.get("isolated") is not True:
        errors.append("hidden reporter did not run in an isolated interpreter")
    for key in ("tampered", "path_additions", "foreign_modules"):
        value = payload.get(key, [])
        if not isinstance(value, list) or not all(
            isinstance(item, str) and item for item in value
        ):
            errors.append(f"hidden reporter {key} is invalid")
    module_ids = payload.get("module_ids")
    if not isinstance(module_ids, list) or not all(
        isinstance(item, str) and _valid_test_id(item) for item in module_ids
    ):
        errors.append("hidden reporter module_ids is invalid")
        module_ids = []
    if len(set(module_ids)) != len(module_ids):
        errors.append("hidden reporter module_ids contains duplicates")
    for key in (
        "tests_run",
        "failures",
        "errors",
        "skipped",
        "expected_failures",
        "unexpected_successes",
    ):
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            errors.append(f"hidden reporter {key} is invalid")
    if outcome == "passed":
        if payload.get("executed_id") != test_id:
            errors.append("hidden reporter executed id mismatch")
        if test_id not in module_ids:
            errors.append("hidden reporter did not enumerate the expected id")
        if payload.get("tests_run") != 1:
            errors.append("hidden reporter did not run exactly one test")
        for key in (
            "failures",
            "errors",
            "skipped",
            "expected_failures",
            "unexpected_successes",
        ):
            if payload.get(key) != 0:
                errors.append(f"passed hidden report has non-zero {key}")
    if outcome == "skipped" and (payload.get("skipped") or 0) < 1:
        errors.append("skipped hidden report did not record a skip")
    return errors


def _run_case(
    *,
    python: str,
    worktree: Path,
    report_dir: Path,
    nonce: str,
    test_id: str,
    module: str,
    timeout: float,
    trusted_src: str | None,
    trusted_policy: str | None,
) -> dict:
    report_path = report_dir / f"{nonce}.json"
    bootstrap = {
        "nonce": nonce,
        "test_id": test_id,
        "module": module,
        "run_dir": str(worktree / _RUN_DIR_NAME),
        "head_src": str(worktree / "src"),
        "trusted_src": trusted_src,
        "trusted_policy": trusted_policy,
        "report_path": str(report_path),
    }
    argv = [python, "-I", "-S", "-B", "-P", "-c", _REPORTER_SOURCE, test_id]
    try:
        completed = subprocess.run(
            argv,
            cwd=worktree,
            env=_child_env(worktree),
            input=json.dumps(bootstrap, sort_keys=True),
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "report": None,
            "output": _as_text(exc.stdout) + _as_text(exc.stderr),
            "returncode": None,
            "error": f"hidden tests timed out after {timeout:g}s",
            "fatal": True,
        }
    except OSError as exc:
        return {
            "report": None,
            "output": "",
            "returncode": None,
            "error": str(exc),
            "fatal": True,
        }

    output = completed.stdout + completed.stderr
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {
            "report": None,
            "output": output,
            "returncode": completed.returncode,
            "error": f"hidden reporter produced no valid result: {exc}",
            "fatal": False,
        }
    validation = _validate_case_report(payload, nonce=nonce, test_id=test_id)
    if validation:
        return {
            "report": None,
            "output": output,
            "returncode": completed.returncode,
            "error": "; ".join(validation),
            "fatal": False,
        }
    return {
        "report": payload,
        "output": output,
        "returncode": completed.returncode,
        "error": None,
        "fatal": False,
    }


def _execute(
    report: dict,
    *,
    repo_root: Path,
    head_input: str,
    tests_resolved: Path,
    tests_rel: str,
    python: str,
    timeout: float,
    trusted_src: str | None,
    trusted_policy: str | None,
) -> None:
    report["tests_dir"] = tests_rel
    report["trusted_src"] = trusted_src
    report["trusted_policy"] = trusted_policy
    manifest = build_manifest(tests_resolved, root=repo_root)
    report["expected_ids"] = list(manifest.ids)
    report["expected_digest"] = manifest.digest

    head_sha = _head_sha(repo_root, head_input)
    report["head"] = head_sha
    report["tree"] = _tree_sha(repo_root, head_sha)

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

        report_dir = Path(tmp) / "reports"
        report_dir.mkdir()
        report["command"] = [python, "-I", "-S", "-B", "-P", "-c", "<hidden-reporter>"]
        report["per_test_subprocesses"] = len(manifest.ids)
        deadline = time.monotonic() + timeout
        discovered: set[str] = set()
        logs: list[str] = []
        returncodes: list[int] = []
        tampered: set[str] = set()
        path_additions: set[str] = set()
        foreign_modules: set[str] = set()
        passed = 0
        failed = 0
        skipped = 0
        errors: list[str] = []
        report_invalid = False

        for test_id in manifest.ids:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                message = f"hidden tests timed out after {timeout:g}s"
                errors.append(message)
                failed = max(failed, 1)
                break
            module = _module_for_test_id(test_id, manifest)
            outcome = _run_case(
                python=python,
                worktree=worktree,
                report_dir=report_dir,
                nonce=secrets.token_hex(16),
                test_id=test_id,
                module=module,
                timeout=remaining,
                trusted_src=trusted_src,
                trusted_policy=trusted_policy,
            )
            logs.append(outcome["output"])
            if outcome["returncode"] is not None:
                returncodes.append(outcome["returncode"])
            if outcome["fatal"]:
                errors.append(outcome["error"] or "hidden reporter failed")
                failed = max(failed, 1)
                break
            payload = outcome["report"]
            if payload is None:
                errors.append(outcome["error"] or "hidden reporter result missing")
                report_invalid = True
                failed = max(failed, 1)
                continue
            discovered.update(payload["module_ids"])
            tampered.update(payload.get("tampered") or [])
            path_additions.update(payload.get("path_additions") or [])
            foreign_modules.update(payload.get("foreign_modules") or [])
            if payload["outcome"] == "passed":
                if (
                    payload.get("executed_id") == test_id
                    and test_id in payload["module_ids"]
                ):
                    passed += 1
                else:
                    errors.append(f"hidden test {test_id} did not execute as expected")
                    failed = max(failed, 1)
            elif payload["outcome"] == "skipped":
                skipped += max(int(payload.get("skipped") or 1), 1)
            else:
                detail = payload.get("detail") or payload["outcome"]
                errors.append(f"hidden test {test_id} {detail}")
                failed = max(failed, 1)

        actual = sorted(discovered)
        missing = list(missing_expected(actual, manifest))
        unexpected = list(unexpected_ids(actual, manifest))
        if missing or unexpected:
            failed = max(failed, 1)
            passed = 0
        if missing:
            errors.append("missing hidden test ids: " + ", ".join(missing))
        if unexpected:
            errors.append("unexpected hidden test ids: " + ", ".join(unexpected))
        if skipped:
            errors.append(f"hidden tests skipped {skipped} case(s)")
        if path_additions or foreign_modules:
            errors.append(
                "hidden test environment changed: "
                + ", ".join(sorted(path_additions | foreign_modules))
            )
            failed = max(failed, 1)
        if tampered:
            errors.append(
                "unittest machinery was modified: " + ", ".join(sorted(tampered))
            )
            failed = max(failed, 1)
        nonzero = next((code for code in returncodes if code != 0), None)
        if nonzero is not None:
            errors.append(f"hidden test process exited with code {nonzero}")
        if report_invalid:
            returncode: int | None = 1
        elif returncodes and len(returncodes) == len(manifest.ids):
            returncode = 0 if all(code == 0 for code in returncodes) else 1
        elif returncodes:
            returncode = 1
        else:
            returncode = None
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
                "tampered": sorted(tampered),
                "path_additions": sorted(path_additions),
                "foreign_modules": sorted(foreign_modules),
                "returncode": returncode,
                "log_digest": _digest_text("\n".join(logs)),
                "reasons": errors,
                "error": errors[0] if errors else None,
            }
        )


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
        and not report["tampered"]
        and not report["path_additions"]
        and not report["foreign_modules"]
        and report["expected_digest"]
    )


def run_hidden_tests(
    *,
    repo: str | Path,
    head: str,
    out: str | Path,
    tests_dir: str | Path = "gate/admission-tests",
    python: str = sys.executable,
    timeout: float = 300.0,
    trusted_src: str | Path | None = None,
    trusted_policy: str | Path | None = None,
) -> dict:
    """Run hidden tests for ``head`` and write a fail-closed JSON report.

    Only paths inside ``repo`` are accepted for ``tests_dir``, and the
    repository's PR-writable ``tests/`` tree is refused.  The head commit is
    extracted to a temporary directory; the caller's checkout is never mutated.
    Each expected test runs in a fresh subprocess whose verdict is read from a
    nonce-bound structured report, never from PR-controlled stdout.
    """

    repo_root = Path(repo).resolve()
    timeout_seconds = float(timeout)
    report: dict = {
        "schema": REPORT_SCHEMA,
        "head": "",
        "head_input": str(head),
        "tree": "",
        "tests_dir": Path(tests_dir).as_posix(),
        "trusted_src": None,
        "trusted_policy": None,
        "expected_ids": [],
        "expected_digest": "",
        "actual_ids": [],
        "actual_digest": "",
        "missing_ids": [],
        "unexpected_ids": [],
        "tampered": [],
        "path_additions": [],
        "foreign_modules": [],
        "collected": 0,
        "passed": 0,
        "failed": 1,
        "skipped": 0,
        "returncode": None,
        "timeout_seconds": timeout_seconds,
        "log_digest": _digest_text(""),
        "command": [],
        "per_test_subprocesses": 0,
        "oracle": {
            "kind": "main-controlled-per-test-subprocess",
            "stdout_trusted": False,
            "verdict_channel": "stdin-bootstrap-nonce-report",
        },
        "residual_limits": list(_RESIDUAL_LIMITS),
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
        trusted_resolved = _resolve_trusted_src(repo_root, trusted_src)
        policy_resolved = _resolve_trusted_policy(repo_root, trusted_policy)
        _execute(
            report,
            repo_root=repo_root,
            head_input=str(head),
            tests_resolved=tests_resolved,
            tests_rel=tests_rel,
            python=str(python),
            timeout=timeout_seconds,
            trusted_src=trusted_resolved,
            trusted_policy=policy_resolved,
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
        default="gate/admission-tests",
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
        help="Python executable used to run each hidden test",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=300.0,
        help="seconds before the hidden test run is failed closed",
    )
    parser.add_argument(
        "--trusted-src",
        dest="trusted_src",
        default=None,
        help=(
            "trusted directory inside --repo that contains the change_harness"
            " framework package (the privileged checkout)"
        ),
    )
    parser.add_argument(
        "--trusted-policy",
        dest="trusted_policy",
        default=None,
        help="trusted change-harness policy file inside --repo",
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
            trusted_src=args.trusted_src,
            trusted_policy=args.trusted_policy,
        )
    except OSError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 2
    print(json.dumps({"ok": report["ok"], "out": str(args.out)}, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())