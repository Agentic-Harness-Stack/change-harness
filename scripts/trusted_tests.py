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
import sys
import tarfile
import tempfile
import textwrap
from collections import Counter
from pathlib import Path

from change_harness.evidence.test_manifest import (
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
# A parameterised test announces its parameters between the id and the status:
#
#   test_x (mod.Cls.test_x) (module='tests.test_y') ... ok
#
# unittest prints ``str(self.params)`` there, so the shape is not restricted to
# one parenthesised group and the contents may repeat the test id. The id is the
# only contract the manifest cares about, so the tail is matched as a whole
# instead of being rejected as ambiguous. See `_parameterised_id_match`.
# The parameter list must be the whole tail before the status: a line that
# keeps going after it (`... test_y (a.B.d) ... ok`) is two results glued
# together, not one parameterised run.
_PARAMETERISED_RESULT_LINE = re.compile(
    r"^(?P<label>[^\s()]+)\s+\((?P<test_id>[^()\s]+)\)"
    r"\s+(?P<params>(?:\([^()]*\)\s+)+)\.\.\.\s*\S[^.]*$"
)
_PARAMETER_GROUP = re.compile(r"\(([^()]*)\)")
_RAN_LINE = re.compile(r"^Ran (?P<count>\d+) tests? in .*$", re.MULTILINE)
_RESULT_LINE_WITH_SUFFIX = re.compile(
    r"^(?P<label>[^\s()]+)\s+\((?P<test_id>[^()\s]+)\)\s+\.\.\.\s*(?P<suffix>.*)$"
)
# An ASCII identifier part. ``str.isidentifier()`` accepts any script and the
# words ``FAIL``/``ERROR``, so it cannot tell a dotted test id from the run
# status word; a gate that has to separate the two needs one spelling, and this
# is it: dotted ids and single parts are both checked against the same rule.
_IDENTIFIER_PART = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# A bare test id: two or more identifier parts joined by dots.
_TEST_ID_LINE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+$"
)
# The final unittest status line ("OK", "OK (skipped=1)", "FAILED (errors=1)",
# ...). Its single-token parenthesised form would otherwise look like a result
# line and yield a malformed id, so it is recognised and skipped explicitly.
_SUMMARY_LINE = re.compile(r"^(?:OK|FAILED)(?:\s*\(.*\))?$")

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

# The setup hook is the consumer's own install step. It runs in the same
# sanitized, key-free environment as the tests, so it may use a package manager
# (`python -m pip`, `uv`, `pip install -e .`) but may never be an arbitrary
# program: accepting a shell or a bare script path would let the profile run
# code in the trusted step before the manifest is even built.
_SETUP_EXECUTABLES = _PYTHON_EXECUTABLE
# After the interpreter the first argument must name an installer/tool. Listing
# them explicitly keeps the accepted surface small and auditable.
_SETUP_MODULES = (
    "pip",
    "uv",
    "poetry",
    "pdm",
    "hatch",
    "pipx",
    "build",
    "tox",
    "nox",
)
_STDERR_TAIL_LIMIT = 4000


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


def _child_env(
    pythonpath_entries: list[Path], deps_dir: Path | None = None
) -> dict[str, str]:
    """Build a minimal environment for the trusted test subprocess.

    Only allowlisted variables are inherited so GitHub/Actions/Runner secrets
    and arbitrary parent variables never reach PR-controlled test code. The
    import path is supplied explicitly through ``PYTHONPATH``.

    An isolated ``deps_dir`` is named explicitly in ``CH_DEPS_BIN``. Importing a
    module and executing a tool are different needs: ``PYTHONPATH`` covers the
    first, but a test that runs ``ruff`` or an installed console script has to
    know where that executable lives. Widening ``PATH`` would answer that by
    handing PR-controlled code every directory the parent had, so the single
    directory is named instead and tests resolve an absolute path from it.

    ``CH_DEPS_PATH_EXTRA`` is a search list, not a ``PATH`` entry: it carries
    only the deps directories, joined the way the platform joins ``PATH``, so a
    test can look one up without the child ever resolving an arbitrary tool
    from it. Without it, a test guarding a tool installed only into ``deps``
    skipped on every runner and the zero-skip verdict could never pass.
    """

    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() in _ENV_ALLOWLIST
    }
    env["PYTHONPATH"] = os.pathsep.join(str(entry) for entry in pythonpath_entries)
    if deps_dir is not None:
        env["CH_DEPS_BIN"] = str(deps_dir / "bin")
        env["CH_DEPS_SCRIPTS"] = str(deps_dir / "Scripts")
        env["CH_DEPS_PATH_EXTRA"] = os.pathsep.join(
            [str(deps_dir / "bin"), str(deps_dir / "Scripts")]
        )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONHASHSEED"] = "0"
    return env


def _validate_source_path(raw: str) -> str:
    """Validate a repository-relative import path; fail closed on traversal."""

    if not raw:
        raise TrustedTestsError("source path is empty")
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        raise TrustedTestsError(
            f"source path must stay inside the repository: {raw!r}"
        )
    if not path.parts or not all(part.isidentifier() for part in path.parts):
        raise TrustedTestsError(f"source path has an unsafe segment: {raw!r}")
    return path.as_posix()


def _trusted_site_packages() -> list[Path]:
    """Return existing interpreter site-package dirs, excluding user site.

    The child runs with ``-S``, so site never runs and third-party packages are
    not added automatically. Publishing the system site directories explicitly
    keeps dependencies importable without re-enabling sitecustomize.
    """

    import site

    resolved: list[Path] = []
    for raw in site.getsitepackages():
        path = Path(raw)
        if path.is_dir() and path not in resolved:
            resolved.append(path)
    return resolved


def _validate_deps_dir(raw: str | Path) -> Path:
    """Resolve an isolated dependency directory; fail closed when missing.

    ``--deps-dir`` is how a consumer on an externally managed runner gets its
    dependencies importable without writing into the runner's system
    site-packages (which the hosted runner user does not own). The directory is
    populated by the caller, so it must already exist: silently dropping a
    missing path would turn "the installer never ran" into "the pull request
    broke imports" (#295).
    """

    path = Path(raw)
    if not path.is_absolute():
        path = Path.cwd() / path
    path = path.resolve()
    if not path.is_dir():
        raise TrustedTestsError(
            f"deps dir does not exist or is not a directory: {raw!r}"
        )
    return path


def _refresh_gates_lock(worktree: Path, source_paths: list[str], head: str) -> None:
    """Recompute the assembled tree's ``gates.lock`` pins from the gate itself.

    The assembled worktree is the base commit with the head ``src/`` (and
    whatever else is overlaid) on top. If the pull request adds a pinned file
    -- ``scripts/ci/prepare_test_deps.sh`` is the case that exposed this -- the
    head gate pins N files while the base ``gates.lock`` was written for N-1.
    The suite then compares base pins against head code, ``test_live_pins``
    fails, and the ``unittest`` output no longer parses, so the evidence bundle
    reports zero actual ids instead of a real failure. The pins are not test
    behaviour, so recompute them from the assembled tree's own gate module.

    Only trees that actually carry the pin tooling are refreshed: a consumer
    tree or a fixture without ``scripts/check_trust_policy.py`` has no pins to
    recompute, and otherwise identical-only pin lines are left untouched.
    When the module is present but the recomputation fails, this fails closed.
    """

    if "scripts" not in source_paths:
        source_paths = ["scripts", *source_paths]
    gate_module = worktree / "scripts" / "check_trust_policy.py"
    lock = worktree / "root" / "gates.lock"
    if not gate_module.exists() or not lock.exists():
        return
    script = textwrap.dedent(
        """
        import json
        import sys
        from pathlib import Path

        root = Path.cwd()
        sys.path.insert(0, str(root / "scripts"))
        import check_trust_policy as gate

        pins = {}
        for key, files in (
            ("gate_scripts_digest", gate.GATE_SCRIPT_FILES),
            ("gate_workflows_digest", gate.GATE_WORKFLOW_FILES),
        ):
            pins[key] = gate.directory_digest(root, files)
        print(json.dumps(pins))
        """
    )
    completed = subprocess.run(
        [sys.executable, "-S", "-P", "-c", script],
        cwd=worktree,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        env=_child_env(_pythonpath_entries(worktree, source_paths)),
    )
    if completed.returncode != 0:
        raise TrustedTestsError(
            "could not recompute the assembled tree's gates.lock pins: "
            + (completed.stderr or completed.stdout)[-2000:]
        )
    try:
        pins = json.loads(completed.stdout)
    except ValueError as exc:
        raise TrustedTestsError(
            "gates.lock pin recomputation did not return JSON: %s" % exc
        ) from exc
    lock = worktree / "root" / "gates.lock"
    text = lock.read_text(encoding="utf-8-sig")
    for key, digest in pins.items():
        if not isinstance(digest, str) or not digest:
            raise TrustedTestsError(
                "gates.lock pin recomputation returned no digest for %s" % key
            )
        text, replaced = re.subn(
            r"^(\s*%s:\s*)sha256:[0-9a-f]{64}\s*$" % re.escape(key),
            lambda match, digest=digest: "%ssha256:%s" % (match.group(1), digest.split("sha256:")[-1]),
            text,
            flags=re.MULTILINE,
        )
        if replaced != 1:
            raise TrustedTestsError(
                "assembled tree's gates.lock does not declare %s exactly once" % key
            )
    lock.write_bytes(text.replace("\r\n", "\n").rstrip("\n").encode("utf-8") + b"\n")


def _pythonpath_entries(
    worktree: Path,
    source_paths: list[str],
    deps_dir: Path | None = None,
) -> list[Path]:
    """Resolve the import path for both src and flat layouts.

    An isolated ``deps_dir`` (if any) is placed after the repository source but
    before the system site directories, so a consumer's pinned dependencies win
    over whatever the runner image already ships while the base worktree still
    wins over both.
    """

    entries = [worktree]
    if "src" in source_paths:
        entries.append(worktree / "src")
    if deps_dir is not None and deps_dir not in entries:
        entries.append(deps_dir)
    entries.extend(_trusted_site_packages())
    return entries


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


def _normalize_setup(command: str | None) -> list[str] | None:
    """Validate the consumer-supplied setup command; fail closed on anything odd.

    The setup hook exists so a consumer can install its own dependencies into the
    interpreter before the trusted suite runs (issue #295). It executes in the
    assembled base worktree with the same allowlisted environment as the tests,
    so it cannot see signing keys or runner secrets.
    """

    if command is None:
        return None
    if not isinstance(command, str) or not command.strip():
        raise TrustedTestsError("setup command is empty")
    argv = shlex.split(command, posix=os.name != "nt")
    if not argv:
        raise TrustedTestsError("setup command is empty")
    executable = argv[0].strip("'\"")
    if not _SETUP_EXECUTABLES.fullmatch(Path(executable).name):
        raise TrustedTestsError(
            "setup command must start with a python interpreter "
            "(for example: python3 -m pip install -e .); got: "
            f"{argv[0]!r}"
        )
    rest = argv[1:]
    # Accept the documented `python -m <installer> ...` shape only. A bare
    # `python script.py` would let a script named in the profile run arbitrary
    # code inside the trusted step's process tree before the manifest exists,
    # so it is rejected outright.
    if len(rest) < 2 or rest[0] not in {"-m", "--module"}:
        raise TrustedTestsError(
            "setup command must use `python -m <installer> ...` "
            "(for example: python3 -m pip install -e .)"
        )
    module = rest[1]
    if module not in _SETUP_MODULES:
        raise TrustedTestsError(
            "setup command module must be one of "
            + ", ".join(_SETUP_MODULES)
            + f"; got: {module!r}"
        )
    return list(argv)


def _timeout_stream_text(value: str | bytes | None) -> str:
    """Coerce a captured stream fragment from a killed subprocess to text.

    ``subprocess.run`` attaches partial output to ``TimeoutExpired`` in mixed
    types on CPython (str stdout, bytes stderr, either None when empty). A
    caller that joins first and checks ``isinstance`` afterwards never runs the
    check: the concatenation itself raises. Coerce per piece here.
    """
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def _tail(text: str) -> str:
    text = text.strip()
    if len(text) <= _STDERR_TAIL_LIMIT:
        return text
    return text[-_STDERR_TAIL_LIMIT:]


def run_setup_command(
    argv: list[str] | None,
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: int = 300,
) -> dict | None:
    """Run the dependency-install hook and record what happened.

    Returns ``None`` when no hook was configured, so a consumer that already has
    its dependencies provisioned keeps the previous evidence shape. When a hook
    is configured, the returned record always carries ``ok`` plus the exit code
    and the tail of stderr, which is what makes a failure diagnosable from the
    uploaded evidence instead of an empty log section (issue #295).
    """

    if argv is None:
        return None
    record: dict = {
        "command": _join_argv(argv),
        "exit_code": None,
        "ok": False,
    }
    try:
        completed = subprocess.run(
            argv,
            cwd=cwd,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        record["error"] = f"setup command timed out after {timeout}s"
        record["stderr_tail"] = _tail(
            str(exc.stderr or "") + str(exc.stdout or "")
        )
        return record
    except OSError as exc:
        record["error"] = f"setup command could not start: {exc}"
        return record
    record["exit_code"] = completed.returncode
    record["ok"] = completed.returncode == 0
    combined = (completed.stderr or "") + (completed.stdout or "")
    # Always present the tail key: an empty output is a fact worth recording, and
    # its absence would make "no output" indistinguishable from "field dropped".
    record["stderr_tail"] = _tail(combined)
    return record


def _valid_test_id(test_id: str) -> bool:
    parts = test_id.split(".")
    return len(parts) >= 2 and all(_IDENTIFIER_PART.match(part) for part in parts)


def _looks_like_result_line(line: str) -> bool:
    if "(" not in line or ")" not in line or "..." not in line:
        return False
    return line.startswith(("test", "FAIL:", "ERROR:"))


def _parameterised_id_match(line: str) -> re.Match[str] | None:
    """The id of a parameterised result line, or ``None`` when it is ambiguous.

    unittest prints ``test (mod.Cls.test) (params) ... ok``; a stale two-id
    line prints ``test (mod.Cls.test) (mod.Cls.other) ... ok``. Both end in a
    well-known status word, so the two are not told apart by the tail at all:
    a parameter list never repeats an id that the manifest already knows, and a
    second ``(a.B.c)`` group whose body is another dotted id is exactly the
    stale shape the parser has always refused.
    """

    match = _PARAMETERISED_RESULT_LINE.match(line)
    if match is None:
        return None
    # A parameter list is ``(key=value)`` or a literal; a second bare dotted id
    # is the two-id shape that has always been refused.
    for group in _PARAMETER_GROUP.findall(match.group("params")):
        if _TEST_ID_LINE.match(group.strip()) is not None:
            return None
    return match


def parse_verbose_test_ids(output: str) -> list[str]:
    ids: list[str] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _SUMMARY_LINE.match(line):
            continue
        match = _RESULT_LINE.match(line)
        if match is None:
            match = _parameterised_id_match(line)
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


def _module_for_file(relative: str) -> str:
    return _module_name(Path(relative), Path("tests"))


def _normalise_external_entry(raw: str) -> str:
    """Normalise one external entry; accept a module or a full case id.

    Both ``test_x``/``tests.test_x`` (module level) and a full dotted case id
    (method level) are accepted; the real module name carries no ``tests.``
    prefix because discovery puts the tests directory on the import path.
    """

    return raw[len("tests."):] if raw.startswith("tests.") else raw


def _is_excluded(test_id: str, entry: str, known_modules: set[str]) -> bool:
    if test_id == entry:
        return True
    if entry in known_modules and test_id.startswith(entry + "."):
        return True
    return False


def _split_core_manifest(
    full: TestManifest, external_tests: list[str]
) -> tuple[TestManifest, list[str]]:
    """Partition the full manifest into a core manifest and excluded IDs.

    Every external entry must name a real module or a real case id from the
    full manifest, and the core set must remain non-empty. Both invariants
    fail closed rather than letting a typo silently shrink the trusted set.
    """

    entries = {_normalise_external_entry(raw) for raw in external_tests}
    known_modules = {_module_for_file(relative) for relative in full.files}
    known_ids = set(full.ids)
    unknown = sorted(
        entry
        for entry in entries
        if entry not in known_modules and entry not in known_ids
    )
    if unknown:
        raise ManifestError(
            "external_tests name unknown modules/ids: " + ", ".join(unknown)
        )
    core_ids = [
        test_id
        for test_id in full.ids
        if not any(_is_excluded(test_id, entry, known_modules) for entry in entries)
    ]
    if not core_ids:
        raise ManifestError("core test set is empty after applying external_tests")
    core_modules = {test_id.split(".")[0] for test_id in core_ids}
    core_files = tuple(
        relative
        for relative in full.files
        if _module_for_file(relative) in core_modules
    )
    placeholder = TestManifest(
        ids=tuple(core_ids),
        digest="sha256:" + "0" * 64,
        file_count=len(core_files),
        files=core_files,
    )
    core_manifest = TestManifest(
        ids=placeholder.ids,
        digest=manifest_digest(placeholder),
        file_count=placeholder.file_count,
        files=placeholder.files,
    )
    excluded_ids = sorted(set(full.ids) - set(core_ids))
    return core_manifest, excluded_ids


def _core_id_command(core_manifest: TestManifest) -> str:
    """Build an explicit unittest invocation for every core case id."""

    return "python3 -P -m unittest " + " ".join(core_manifest.ids)


def _test_module_names(manifest: TestManifest) -> list[tuple[str, str]]:
    return [
        (_module_name(Path(relative), Path("tests")), relative)
        for relative in manifest.files
    ]


def _test_node(tree: ast.Module, suffix: list[str]) -> ast.AST | None:
    if len(suffix) == 1:
        for node in tree.body:
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == suffix[0]
            ):
                return node
        return None
    if len(suffix) == 2:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == suffix[0]:
                for child in node.body:
                    if (
                        isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and child.name == suffix[1]
                    ):
                        return child
        return None
    return None


def _assertion_count(node: ast.AST) -> int:
    count = 0
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            count += 1
        elif isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Attribute) and (
                func.attr.startswith("assert")
                or func.attr in {"fail", "failIf", "failUnless"}
            ):
                count += 1
            elif isinstance(func, ast.Name) and func.id in {"fail"}:
                count += 1
    return count


def _assertion_counts(
    tests_dir: Path, manifest: TestManifest
) -> dict[str, int]:
    """Return a conservative per-test oracle-strength count from source AST."""

    modules = _test_module_names(manifest)
    trees: dict[str, ast.Module] = {}
    for module, relative in modules:
        try:
            trees[module] = ast.parse(
                (tests_dir / relative).read_bytes(), filename=relative
            )
        except OSError as exc:
            raise ManifestError(f"cannot read test file: {relative}: {exc}") from exc
        except (SyntaxError, ValueError) as exc:
            raise ManifestError(
                f"malformed test file: {relative}: {exc}",
                malformed=(relative,),
            ) from exc

    counts: dict[str, int] = {}
    for test_id in manifest.ids:
        matches = [
            module
            for module, _ in modules
            if test_id == module or test_id.startswith(module + ".")
        ]
        if not matches:
            counts[test_id] = 0
            continue
        module = max(matches, key=len)
        suffix = test_id[len(module) + 1 :].split(".") if test_id != module else []
        node = _test_node(trees[module], suffix)
        counts[test_id] = _assertion_count(node) if node is not None else 0
    return counts


def _head_test_integrity(
    root: Path,
    head: str,
    base_ids: list[str],
    base_counts: dict[str, int],
    tmp: Path,
) -> tuple[list[str], list[str], list[str], str | None]:
    """Compare head tests with the base oracle using AST only.

    A head change may add tests, but may not remove or rename a base test ID or
    reduce its assertion count. This is a guard against test deletion and
    weakening, not a proof that a rewritten assertion is equivalent; the
    main-controlled hidden tests remain the independent oracle for behavior.
    """

    head_root = tmp / "head-tests"
    head_root.mkdir()
    archive = subprocess.run(
        ["git", "-C", str(root), "archive", head, "tests"],
        check=False,
        capture_output=True,
    )
    if archive.returncode != 0:
        return [], list(base_ids), [], "tests directory is missing at head"
    try:
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(head_root, filter="data")
        head_manifest = build_expected_manifest(head_root / "tests", root=head_root)
        head_counts = _assertion_counts(head_root / "tests", head_manifest)
    except (ManifestError, OSError) as exc:
        return [], list(base_ids), [], str(exc)

    head_ids = list(head_manifest.ids)
    head_set = set(head_ids)
    removed = sorted(set(base_ids) - head_set)
    weakened = sorted(
        test_id
        for test_id in base_ids
        if test_id in head_set
        and head_counts.get(test_id, 0) < base_counts.get(test_id, 0)
    )
    return head_ids, removed, weakened, None


def _setup_only_command(setup_evidence: dict) -> str:
    """The command string to report when the run stopped at the setup hook."""

    return str(setup_evidence.get("command") or "")


def run_trusted_tests(
    base: str,
    head: str,
    command: str,
    *,
    source_paths: list[str] | None = None,
    external_tests: list[str] | None = None,
    repo_root: str | Path | None = None,
    timeout: int = 300,
    setup_command: str | None = None,
    setup_timeout: int = 300,
    deps_dir: str | Path | None = None,
) -> tuple[dict, str]:
    root = Path(repo_root) if repo_root is not None else Path.cwd()
    resolved_deps = _validate_deps_dir(deps_dir) if deps_dir is not None else None
    resolved_paths = [
        _validate_source_path(path) for path in (source_paths or ["src"])
    ]
    external = external_tests or []
    with tempfile.TemporaryDirectory() as tmp:
        worktree = Path(tmp) / "base-tests"
        subprocess.run(
            ["git", "-C", str(root), "worktree", "add", "--detach", str(worktree), base],
            check=True,
            capture_output=True,
            text=True,
        )
        try:
            for source_path in resolved_paths:
                archive = subprocess.run(
                    ["git", "-C", str(root), "archive", head, source_path],
                    check=True,
                    capture_output=True,
                ).stdout
                target_dir = worktree / source_path
                if target_dir.exists():
                    shutil.rmtree(target_dir)
                with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
                    tar.extractall(worktree, filter="data")
            _refresh_gates_lock(worktree, resolved_paths, head)
            pythonpath_entries = _pythonpath_entries(
                worktree, resolved_paths, resolved_deps
            )
            setup = _normalize_setup(setup_command)
            setup_evidence = run_setup_command(
                setup,
                cwd=worktree,
                env=_child_env(pythonpath_entries, resolved_deps),
                timeout=setup_timeout,
            )
            if setup_evidence is not None and not setup_evidence["ok"]:
                # Fail closed under a distinct reason. A runner that cannot
                # install the consumer's dependencies is not the same fact as
                # "the pull request is broken" (issue #295), so it must never be
                # reported as `tests failed` and must never run any test code.
                return (
                    {
                        "collected": 0,
                        "passed": 0,
                        "failed": 1,
                        "skipped": 0,
                        "setup_failed": True,
                        "setup": setup_evidence,
                        "error": "setup command failed",
                        "expected_ids": [],
                        "expected_digest": "",
                        "actual_ids": [],
                        "missing_ids": [],
                        "unexpected_ids": [],
                        "skipped_ids": [],
                        "base_test_ids": [],
                        "head_test_ids": [],
                        "removed_test_ids": [],
                        "weakened_test_ids": [],
                        "test_files_changed": False,
                    },
                    _setup_only_command(setup_evidence),
                )
            full_manifest = build_expected_manifest(worktree / "tests", root=worktree)
            if external:
                core_manifest, excluded_ids = _split_core_manifest(full_manifest, external)
                selected_command = _core_id_command(core_manifest)
                tests_entry = worktree / "tests"
                if tests_entry not in pythonpath_entries:
                    pythonpath_entries = [
                        pythonpath_entries[0],
                        tests_entry,
                        *pythonpath_entries[1:],
                    ]
            else:
                core_manifest = full_manifest
                excluded_ids = []
                selected_command = command
            verbose_command = ensure_verbose(selected_command)
            argv = _harden_argv(shlex.split(verbose_command, posix=os.name != "nt"))
            executed_command = _join_argv(argv)
            expected_ids = list(core_manifest.ids)
            expected_digest = manifest_digest(core_manifest)
            full_ids = list(full_manifest.ids)
            base_counts = _assertion_counts(worktree / "tests", full_manifest)
            head_ids, removed_ids, weakened_ids, integrity_error = _head_test_integrity(
                root, head, full_ids, base_counts, Path(tmp)
            )
            try:
                result = subprocess.run(
                    argv,
                    cwd=worktree,
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    env=_child_env(pythonpath_entries, resolved_deps),
                )
            except subprocess.TimeoutExpired as exc:
                # A timeout is a distinct outcome, not a generic subprocess
                # failure. Without this branch it fell through to the caller's
                # `except subprocess.SubprocessError`, which reports `failed: 1`
                # and a ParseError - so an artifact could not tell "the suite
                # timed out" apart from "a test failed", and the one fact an
                # operator needs was the one missing from the record.
                # CPython quirk (bpo-39012-ish, still true on 3.12): with
                # capture_output+text=True, TimeoutExpired.stdout is str but
                # .stderr is raw bytes from _check_timeout. Joining them as-is
                # raises TypeError - str + bytes - which is not in main()'s
                # `except subprocess.SubprocessError` net, so a timed-out suite
                # died with an empty stdout instead of reporting anything
                # (observed on CI: exit 1, no JSON). Decode each piece, never
                # the joined result.
                partial = _timeout_stream_text(
                    exc.stdout
                ) + _timeout_stream_text(exc.stderr)
                counts = {
                    "collected": None,
                    "passed": None,
                    "failed": None,
                    "skipped": None,
                    "summary_seen": False,
                    "timed_out": True,
                    "timeout_seconds": timeout,
                    "reason": f"test run exceeded the {timeout}s timeout and was killed",
                    "output_tail": _tail(partial),
                }
                return counts, executed_command
            output = result.stdout + result.stderr
            counts = parse_tests(output, result.returncode)
            if setup_evidence is not None:
                # Recorded even on success so a consumer can tell "installed
                # fine" apart from "no hook configured" (#295).
                counts["setup"] = setup_evidence
            # `skipped` and `skipped_ids` used to be two fields with two
            # meanings: the count came from the `OK (skipped=N)` summary line,
            # the ids from per-test `... skipped '...'` lines. A summary line
            # that is absent (or a harness that suppresses it) left
            # `skipped: 0` next to 27 populated `skipped_ids`, so a gate reading
            # only the count saw "nothing skipped" -- one value, two meanings.
            # The ids are the only source of truth now, and the count is derived
            # from them, so the two can never disagree again.
            counts["skipped_ids"] = parse_skipped_ids(output)
            counts["skipped"] = len(counts["skipped_ids"])
            counts["log_digest"] = "sha256:" + hashlib.sha256(output.encode("utf-8")).hexdigest()
            counts["expected_ids"] = expected_ids
            counts["expected_digest"] = expected_digest
            counts["base_test_ids"] = full_ids
            counts["excluded_ids"] = excluded_ids
            counts["head_test_ids"] = head_ids
            counts["removed_test_ids"] = removed_ids
            counts["weakened_test_ids"] = weakened_ids
            counts["test_files_changed"] = False
            if integrity_error:
                counts["integrity_error"] = integrity_error
            if removed_ids or weakened_ids:
                counts["failed"] = max(int(counts.get("failed") or 0), 1)
                counts["passed"] = 0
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
            missing = list(missing_expected(actual_ids, core_manifest))
            unexpected = list(unexpected_ids(actual_ids, core_manifest))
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
    parser.add_argument(
        "--source-paths",
        default="",
        help="Comma-separated repository-relative import paths; empty defaults to src.",
    )
    parser.add_argument(
        "--external-tests",
        default="",
        help="Comma-separated test modules excluded from the gate and covered by dedicated jobs.",
    )
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument(
        "--setup-command",
        default="",
        help=(
            "Optional dependency-install hook, run in the assembled base worktree "
            "with the sanitized child environment before the trusted tests. Only "
            "`python -m <pip|uv|poetry|pdm|hatch|pipx|build|tox|nox> ...` is "
            "accepted. It never receives signing keys. Empty disables the hook."
        ),
    )
    parser.add_argument(
        "--setup-timeout",
        type=int,
        default=300,
        help="Timeout in seconds for --setup-command.",
    )
    parser.add_argument(
        "--deps-dir",
        default="",
        help=(
            "Optional directory of pre-installed dependencies (for example a "
            "`pip install --target` prefix). Appended to PYTHONPATH so imports "
            "resolve without installing into the runner's system "
            "site-packages. Must exist when given."
        ),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Return a non-zero exit code when any test fails or an error occurs.",
    )
    args = parser.parse_args()
    source_paths = [path for path in args.source_paths.split(",") if path]
    external_tests = [path for path in args.external_tests.split(",") if path]

    try:
        tests, command = run_trusted_tests(
            args.base,
            args.head,
            args.test_command,
            source_paths=source_paths,
            external_tests=external_tests,
            timeout=args.timeout,
            setup_command=args.setup_command or None,
            setup_timeout=args.setup_timeout,
            deps_dir=args.deps_dir or None,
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
            "base_test_ids": [],
            "excluded_ids": [],
            "head_test_ids": [],
            "removed_test_ids": [],
            "weakened_test_ids": [],
            "test_files_changed": False,
            "error": str(exc),
        }
        command = args.test_command
        if args.setup_command:
            # A malformed/unsafe setup command is a setup failure, not a test
            # failure: the suite never ran, so reporting `tests failed` would
            # blame the pull request for the runner's configuration (#295).
            tests["setup_failed"] = True
            tests["setup"] = {
                "command": args.setup_command,
                "exit_code": None,
                "ok": False,
                "error": str(exc),
            }

    tests.update({"ran_on_head": True, "trusted_test_set": True, "test_files_changed": False})
    args.out.write_text(
        json.dumps(
            {"base_sha": args.base, "head_sha": args.head, "command": command, "tests": tests},
            indent=2,
            sort_keys=True,
        ),
        encoding="utf-8",
    )
    # A timeout is a failed run, not an unknown count. `bool(None)` is False, so
    # reading only `failed` reported a timed-out suite as ok:true / exit 0 -- the
    # exact fail-open this file exists to prevent. `timed_out` is an explicit
    # fact, so it is consulted explicitly rather than inferred from a count that
    # the timeout path deliberately leaves None.
    #
    # Scope: a timeout always exits non-zero, because a killed suite can never be
    # evidence that the tree is good. Every other outcome keeps the previous
    # contract exactly -- `--strict` decides whether a plain test failure is
    # escalated -- so this change does not alter verdict.yml's non-strict call,
    # which still writes its verification report on an ordinary failure.
    timed_out = bool(tests.get("timed_out"))
    failed = bool(tests.get("failed"))
    print(
        json.dumps(
            {"ok": not (failed or timed_out), "timed_out": timed_out, "out": str(args.out)},
            indent=2,
        )
    )
    if timed_out:
        return 1
    if args.strict and failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
