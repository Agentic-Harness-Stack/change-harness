from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

from change_harness.test_manifest import (
    ManifestError,
    TestManifest,
    build_manifest,
    manifest_digest,
    missing_expected,
    unexpected_ids,
)
from trusted_evidence import parse_tests

_RESULT_LINE = re.compile(
    r"^(?P<label>[^\s()]+)\s+\((?P<test_id>[^()\s]+)\)(?:\s+\.\.\..*)?$"
)
_RAN_LINE = re.compile(r"^Ran (?P<count>\d+) tests? in .*$", re.MULTILINE)
_RESULT_LINE_WITH_SUFFIX = re.compile(
    r"^(?P<label>[^\s()]+)\s+\((?P<test_id>[^()\s]+)\)\s+\.\.\.\s*(?P<suffix>.*)$"
)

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
    }
)
_PYTHON_EXECUTABLE = re.compile(
    r"^(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?$", re.IGNORECASE
)


class TrustedTestsError(RuntimeError):
    """Raised when trusted test evidence cannot be produced safely."""


class TestOutputError(TrustedTestsError):
    """Verbose unittest output is empty, malformed, or ambiguous."""


def ensure_verbose(command: str) -> str:
    argv = shlex.split(command, posix=os.name != "nt")
    if not argv:
        raise TrustedTestsError("trusted test command is empty")
    if "unittest" not in argv:
        raise TrustedTestsError("trusted test command must run unittest")
    if "-v" not in argv and "--verbose" not in argv:
        argv.append("-v")
    if os.name == "nt":
        return " ".join(argv)
    return shlex.join(argv)


def _child_env(src_dir: Path) -> dict[str, str]:
    """Build a minimal environment for the trusted test subprocess.

    Only allowlisted variables are inherited so GitHub/Actions/Runner secrets
    and arbitrary parent variables never reach PR-controlled test code. The
    head ``src`` directory is supplied explicitly through ``PYTHONPATH``.
    """

    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _ENV_ALLOWLIST
    }
    env["PYTHONPATH"] = str(src_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONHASHSEED"] = "0"
    return env


def _harden_argv(argv: list[str]) -> list[str]:
    """Force ``-S`` so head ``sitecustomize``/``usercustomize`` never runs.

    ``-P`` (where the caller uses it) keeps the working directory off
    ``sys.path``; ``-S`` additionally stops the interpreter from importing a
    ``sitecustomize`` module that a pull request could place on
    ``PYTHONPATH``. Existing interpreter flags are preserved.
    """

    if not argv:
        raise TrustedTestsError("trusted test command is empty")
    executable = argv[0].strip("'\"")
    if not _PYTHON_EXECUTABLE.fullmatch(Path(executable).name):
        raise TrustedTestsError(
            "trusted test command must start with a python interpreter"
        )
    if "-S" not in argv[1:]:
        argv = [argv[0], "-S", *argv[1:]]
    return argv


def _join_argv(argv: list[str]) -> str:
    if os.name == "nt":
        return " ".join(argv)
    return shlex.join(argv)


def _valid_test_id(test_id: str) -> bool:
    parts = test_id.split(".")
    return len(parts) >= 2 and all(part.isidentifier() for part in parts)


def _looks_like_result_line(line: str) -> bool:
    if "(" not in line or ")" not in line or "..." not in line:
        return False
    return line.startswith(("test", "FAIL:", "ERROR:"))


def parse_verbose_test_ids(output: str) -> list[str]:
    ids: list[str] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _RESULT_LINE.match(line)
        if match is None:
            if _looks_like_result_line(line):
                raise TestOutputError(f"ambiguous unittest result line: {line!r}")
            continue
        test_id = match.group("test_id")
        if not _valid_test_id(test_id):
            raise TestOutputError(f"malformed unittest test id: {test_id!r}")
        ids.append(test_id)
    if not ids:
        raise TestOutputError("verbose unittest output did not contain any test ids")
    duplicates = sorted(item for item, count in Counter(ids).items() if count > 1)
    if duplicates:
        raise TestOutputError("duplicate test ids in verbose output: " + ", ".join(duplicates))
    return sorted(ids)


def parse_skipped_ids(output: str) -> list[str]:
    """Names of tests that reported a skip, so a blocked run is diagnosable."""

    skipped: list[str] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        match = _RESULT_LINE_WITH_SUFFIX.match(line)
        if match is None:
            continue
        if match.group("suffix").startswith("skipped"):
            skipped.append(match.group("test_id"))
    return sorted(skipped)


def parse_reported_count(output: str) -> int:
    counts = _RAN_LINE.findall(output)
    if len(counts) != 1:
        raise TestOutputError("unittest summary must contain exactly one 'Ran N tests' line")
    return int(counts[0])


def parse_actual_test_ids(output: str) -> list[str]:
    actual = parse_verbose_test_ids(output)
    reported = parse_reported_count(output)
    if reported != len(actual):
        raise TestOutputError(
            f"unittest reported {reported} tests but verbose output contained {len(actual)} ids"
        )
    return actual


def _module_name(relative: Path, tests_dir: Path) -> str:
    parts = list(relative.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts.pop()
    if not parts:
        parts = [tests_dir.name]
    if not all(part.isidentifier() for part in parts):
        raise ManifestError(f"malformed test module path: {relative.as_posix()}")
    return ".".join(parts)


def _unittest_discoverable_ids(tests_dir: Path, manifest: TestManifest) -> list[str]:
    classes_by_module: dict[str, set[str]] = {}
    for relative in manifest.files:
        path = tests_dir / relative
        try:
            tree = ast.parse(path.read_bytes(), filename=relative)
        except OSError as exc:
            raise ManifestError(f"cannot read test file: {relative}: {exc}") from exc
        except (SyntaxError, ValueError) as exc:
            raise ManifestError(
                f"malformed test file: {relative}: {exc}",
                malformed=(relative,),
            ) from exc
        module = _module_name(Path(relative), tests_dir)
        if module in classes_by_module:
            raise ManifestError(f"duplicate test module: {module}")
        classes_by_module[module] = {
            node.name for node in tree.body if isinstance(node, ast.ClassDef)
        }

    expected: list[str] = []
    for test_id in manifest.ids:
        matches = [module for module in classes_by_module if test_id.startswith(module + ".")]
        if not matches:
            raise ManifestError(f"cannot map test id to a test module: {test_id}")
        module = max(matches, key=len)
        suffix = test_id[len(module) + 1 :]
        parts = suffix.split(".")
        if len(parts) == 2 and parts[0] in classes_by_module[module]:
            expected.append(test_id)
        elif len(parts) == 1:
            # unittest discovery loads TestCase classes, not module-level functions.
            continue
        else:
            raise ManifestError(f"ambiguous test id shape: {test_id}")
    return sorted(expected)


def build_expected_manifest(
    tests_dir: str | Path, *, root: str | Path | None = None
) -> TestManifest:
    tests_path = Path(tests_dir)
    manifest = build_manifest(tests_path, root=root)
    expected_ids = _unittest_discoverable_ids(tests_path, manifest)
    if not expected_ids:
        raise ManifestError(f"no unittest-discoverable test ids under: {tests_path}")
    placeholder = TestManifest(
        ids=tuple(expected_ids),
        digest="sha256:" + "0" * 64,
        file_count=manifest.file_count,
        files=manifest.files,
    )
    digest = manifest_digest(placeholder)
    return TestManifest(
        ids=placeholder.ids,
        digest=digest,
        file_count=placeholder.file_count,
        files=placeholder.files,
    )


def run_trusted_tests(
    base: str,
    head: str,
    command: str,
    *,
    repo_root: str | Path | None = None,
    timeout: int = 300,
) -> tuple[dict, str]:
    root = Path(repo_root) if repo_root is not None else Path.cwd()
    verbose_command = ensure_verbose(command)
    argv = _harden_argv(shlex.split(verbose_command, posix=os.name != "nt"))
    executed_command = _join_argv(argv)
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
                shutil.rmtree(src_dir)
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                tar.extractall(worktree, filter="data")
            expected_manifest = build_expected_manifest(worktree / "tests", root=worktree)
            expected_ids = list(expected_manifest.ids)
            expected_digest = manifest_digest(expected_manifest)
            result = subprocess.run(
                argv,
                cwd=worktree,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=_child_env(src_dir),
            )
            output = result.stdout + result.stderr
            counts = parse_tests(output, result.returncode)
            counts["skipped_ids"] = parse_skipped_ids(output)
            counts["log_digest"] = "sha256:" + hashlib.sha256(output.encode("utf-8")).hexdigest()
            counts["expected_ids"] = expected_ids
            counts["expected_digest"] = expected_digest
            try:
                actual_ids = parse_actual_test_ids(output)
            except TestOutputError as exc:
                counts.update(
                    {
                        "actual_ids": [],
                        "missing_ids": expected_ids,
                        "unexpected_ids": [],
                        "failed": max(int(counts.get("failed") or 0), 1),
                        "passed": 0,
                        "parse_error": str(exc),
                    }
                )
                return counts, executed_command
            missing = list(missing_expected(actual_ids, expected_manifest))
            unexpected = list(unexpected_ids(actual_ids, expected_manifest))
            counts.update(
                {
                    "actual_ids": actual_ids,
                    "missing_ids": missing,
                    "unexpected_ids": unexpected,
                }
            )
            if missing or unexpected:
                counts["failed"] = max(int(counts.get("failed") or 0), 1)
                counts["passed"] = 0
            return counts, executed_command
        finally:
            subprocess.run(
                ["git", "-C", str(root), "worktree", "remove", "--force", str(worktree)],
                check=False,
                capture_output=True,
                text=True,
            )


def main() -> int:
    parser = argparse.ArgumentParser(prog="trusted-tests")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--test-command", default="python3 -P -m unittest discover -s tests")
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()

    try:
        tests, command = run_trusted_tests(
            args.base, args.head, args.test_command, timeout=args.timeout
        )
    except (ManifestError, TrustedTestsError, OSError, subprocess.SubprocessError) as exc:
        tests = {
            "collected": 0,
            "passed": 0,
            "failed": 1,
            "skipped": 0,
            "expected_ids": [],
            "expected_digest": "",
            "actual_ids": [],
            "missing_ids": [],
            "unexpected_ids": [],
            "error": str(exc),
        }
        command = args.test_command

    tests.update({"ran_on_head": True, "trusted_test_set": True, "test_files_changed": False})
    args.out.write_text(
        json.dumps(
            {"base_sha": args.base, "head_sha": args.head, "command": command, "tests": tests},
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"ok": not tests.get("failed"), "out": str(args.out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
