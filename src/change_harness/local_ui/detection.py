"""Read-only repository detection for the local console.

The detection document answers "what is this checkout?" before onboarding:
repository identity, git branches and worktree state, language and test
command, the CI checks visible in local config/workflows, and the local Change
Harness setup state.

``verification`` describes what a runner would need for this project: the
runtime language and versions, dependency manager, lockfile digests, candidate
test/build/static commands, CI matrices and expanded check names. It follows
``change-harness/verification-requirements/v0.1`` and is built only from
repository files (``pyproject.toml``, ``.python-version``, CI workflow YAML,
lockfiles, and the local Change Harness profile/config). It never executes
project code, installs dependencies, or fetches the network, and it never
assumes the local UI host is the runner. ``verification.ready`` means the
detected requirements are sufficient to choose a runner, not that tests passed;
``verification.reason`` names the unknown or missing fields otherwise.

Safety rules:

* detection never writes, clones, fetches, or reads credentials;
* git is only run as local, read-only plumbing with optional locks disabled;
* a git failure degrades the affected field to ``null`` or ``[]`` instead of
  failing the request;
* the response carries the repository basename, never an absolute checkout
  path, a remote credential, or secret material;
* verification stores only root-relative lockfile paths and content digests,
  and every reported command/check is screened for absolute paths and secrets.

``next_action`` is ``start_setup`` until the local config and a parsed root
policy exist, then ``view_status``. ``change_harness.protected_branch`` is the
locally configured target branch; it is not a claim that the branch is
protected on the host.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Mapping
from urllib.parse import urlsplit

from ..cli import adoption as adoption_module
from ..hosts import consumer_config

if TYPE_CHECKING:
    from .api import UiContext
    from .workspace import RepoEntry

DETECTION_SCHEMA = "change-harness/repo-detection/v0.1"
VERIFICATION_SCHEMA = "change-harness/verification-requirements/v0.1"
_GIT_TIMEOUT_SECONDS = 5.0
_MAX_TEXT_BYTES = 256_000
_MAX_PROFILE_BYTES = 256_000
_MAX_TEST_COMMAND = 256
_MAX_CHECK_NAME = 200
_MAX_CHECKS = 50
_MAX_APPS = 50
_MAX_NAME = 100
_MAX_VERSIONS = 20
_MAX_LOCKFILE_BYTES = 64 * 1024 * 1024
_MAX_REASON = 500
_PYTHON_MATRIX_KEYS = ("python", "python-version", "python_version")
_LOCKFILES = (
    ("uv.lock", "uv"),
    ("poetry.lock", "poetry"),
    ("Pipfile.lock", "unknown"),
    ("pdm.lock", "unknown"),
)

_SEGMENT = re.compile(r"[A-Za-z0-9_.-]+")
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?")
_SCP_REMOTE = re.compile(
    r"^(?:(?P<user>[^@\s]+)@)?(?P<host>[A-Za-z0-9._-]+):(?P<path>\S+)$"
)
_BRANCH = re.compile(r"[A-Za-z0-9._/-]{1,200}")
_APP_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_ABSOLUTE_PATH = re.compile(r"(?<![\w.-])(?:[A-Za-z]:[\\/]|\\\\|/)[^\s'\"`]+")
_SECRET_LIKE = re.compile(
    r"(?:private\s+key|begin\s+[a-z0-9 ]*key|"
    r"gh[pousr]_[a-z0-9]{20,}|github_pat_[a-z0-9_]{20,}|"
    r"glpat-[a-z0-9_-]{10,}|xox[baprs]-[a-z0-9-]{10,}|"
    r"sk-[a-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)

# Verification requirements are inferred from files only. These patterns pick
# a command out of a human-written profile or CI run block; they never execute
# the command they match.
_VERSION = re.compile(r"[vV]?(\d+)(?:\.(\d+))?(?:\.\d+)?")
_VERSION_CLAUSE = re.compile(r"^(?:>=|>|==|~=|\^)?\s*[vV]?(\d+)(?:\.(\d+))?")
_CLASSIFIER_VERSION = re.compile(r"Python\s*::\s*(\d+)(?:\.(\d+))?")
_TEST_COMMAND = re.compile(
    r"(?:^|[\s;&|])(?:pytest|py\.test)\b|"
    r"python[0-9.]*\s+-m\s+(?:pytest|unittest)\b|"
    r"\b(?:tox|nox)\b|"
    r"\b(?:npm|yarn|pnpm)\s+(?:run\s+)?test\b|"
    r"\bgo\s+test\b|\bcargo\s+test\b|\bdotnet\s+test\b|"
    r"\bmvn\s+test\b|\bgradle\w*\s+test\b|bundle\s+exec\s+rspec\b",
    re.IGNORECASE,
)
_BUILD_COMMAND = re.compile(
    r"python[0-9.]*\s+-m\s+build\b|"
    r"\b(?:npm|yarn|pnpm)\s+run\s+build\b|"
    r"\bgo\s+build\b|\bcargo\s+build\b|\bdotnet\s+build\b|"
    r"\bmvn\s+(?:package|install)\b|\bgradle\w*\s+(?:build|assemble)\b|"
    r"\bmake\s+build\b|bundle\s+exec\s+rake\s+build\b",
    re.IGNORECASE,
)
_STATIC_COMMAND = re.compile(
    r"\bruff\b|\bmypy\b|\bflake8\b|\bblack\s+--check\b|"
    r"\bisort\s+--check\b|\beslint\b|\bprettier\s+--check\b|\btsc\b|"
    r"\b(?:npm|yarn|pnpm)\s+run\s+(?:lint|typecheck|type-check)\b|"
    r"\bshellcheck\b|\bclippy\b|\bgolangci-lint\b",
    re.IGNORECASE,
)
_INSTALL_COMMAND = re.compile(
    r"\b(?:pip[0-9.]*|uv\s+pip|python[0-9.]*\s+-m\s+pip|poetry|pipenv)"
    r"\s+install\b|"
    r"\b(?:npm|yarn|pnpm)\s+(?:ci|install|add)\b|"
    r"\b(?:apt-get|apk|brew)\s+install\b|"
    r"\b(?:go|cargo)\s+install\b",
    re.IGNORECASE,
)

_PYTHON_MANIFESTS = (
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "tox.ini",
    "pytest.ini",
    "requirements.txt",
    "Pipfile",
    "noxfile.py",
    "conftest.py",
    "manage.py",
)


@dataclass(frozen=True)
class _GitState:
    """The git facts one detection request needs, each nullable on error."""

    host: str | None
    remote_full_name: str | None
    default_branch: str | None
    current_branch: str | None
    dirty: bool | None


def _git_env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["LC_ALL"] = "C"
    return env


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    """Run one local, read-only git command; return ``None`` on any failure."""

    try:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
            env=_git_env(),
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _branch_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or text == "HEAD" or _BRANCH.fullmatch(text) is None:
        return None
    if ".." in text or text.startswith(("/", "-")) or text.endswith(("/", ".")):
        return None
    return text


def _safe_name(value: Any) -> str:
    if not isinstance(value, str):
        return "repo"
    # Split on both separators so a Windows path cannot leak as a basename
    # when the console is running on POSIX.
    name = value.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if char.isprintable() and char not in "\r\n")
    return name[:_MAX_NAME] or "repo"


def _clean_full_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    if any(char in value for char in "\r\n\0"):
        return None
    text = value.strip().rstrip("/")
    if not text or len(text) > 300:
        return None
    parts = text.split("/")
    if len(parts) < 2:
        return None
    for part in parts:
        if not part or part in {".", ".."} or part.startswith("-"):
            return None
        if _SEGMENT.fullmatch(part) is None:
            return None
    return "/".join(parts)


def _remote_identity(url: str | None) -> tuple[str | None, str | None]:
    """Return ``(host, owner/name)`` from a remote URL without credentials."""

    if not url:
        return None, None
    value = url.strip()
    if not value or any(char in value for char in "\r\n\0"):
        return None, None
    host: str | None = None
    raw_path: str | None = None
    if "://" in value:
        try:
            parsed = urlsplit(value)
        except ValueError:
            return None, None
        if parsed.scheme.lower() not in {"http", "https", "ssh", "git"}:
            return None, None
        host = (parsed.hostname or "").lower()
        raw_path = parsed.path
    else:
        match = _SCP_REMOTE.fullmatch(value)
        if match is not None:
            host = match.group("host").lower()
            raw_path = match.group("path")
    if not host or _HOST.fullmatch(host) is None or len(host) == 1:
        return None, None
    segments = [part for part in re.split(r"[\\/]+", raw_path or "") if part]
    if segments and segments[-1].lower().endswith(".git"):
        segments[-1] = segments[-1][:-4]
    full_name = _clean_full_name("/".join(segments))
    return host, full_name


def _remote_url(root: Path) -> str | None:
    remotes = _git(root, "remote")
    if remotes is None or remotes.returncode != 0:
        return None
    names = [line.strip() for line in remotes.stdout.splitlines() if line.strip()]
    if not names:
        return None
    name = "origin" if "origin" in names else (names[0] if len(names) == 1 else None)
    if name is None:
        return None
    completed = _git(root, "config", "--get", f"remote.{name}.url")
    if completed is None or completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def _current_branch(root: Path) -> str | None:
    completed = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD")
    if completed is None or completed.returncode != 0:
        return None
    return _branch_name(completed.stdout)


def _local_branches(root: Path) -> list[str]:
    completed = _git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads")
    if completed is None or completed.returncode != 0:
        return []
    names = [_branch_name(line) for line in completed.stdout.splitlines()]
    return [name for name in names if name]


def _default_branch(root: Path) -> str | None:
    completed = _git(
        root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD"
    )
    if completed is not None and completed.returncode == 0:
        value = completed.stdout.strip()
        if value.startswith("origin/"):
            branch = _branch_name(value[len("origin/"):])
            if branch is not None:
                return branch
    branches = _local_branches(root)
    if len(branches) == 1:
        return branches[0]
    return None


def _dirty(root: Path) -> bool | None:
    completed = _git(
        root, "status", "--porcelain=v1", "--untracked-files=normal"
    )
    if completed is None or completed.returncode != 0:
        return None
    return bool(completed.stdout.strip())


def _git_state(root: Path) -> _GitState:
    remote_url = _remote_url(root)
    host, remote_full_name = _remote_identity(remote_url)
    return _GitState(
        host=host,
        remote_full_name=remote_full_name,
        default_branch=_default_branch(root),
        current_branch=_current_branch(root),
        dirty=_dirty(root),
    )


def _read_text(path: Path, max_bytes: int = _MAX_TEXT_BYTES) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _package_document(root: Path) -> Mapping[str, Any] | None:
    text = _read_text(root / "package.json")
    if text is None:
        return None
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        return None
    return document if isinstance(document, Mapping) else None


def _package_has_dependency(package: Mapping[str, Any], name: str) -> bool:
    for section in (
        "dependencies",
        "devDependencies",
        "peerDependencies",
        "optionalDependencies",
    ):
        values = package.get(section)
        if isinstance(values, Mapping) and name in values:
            return True
    return False


def _glob_has_file(root: Path, pattern: str, limit: int = 25) -> bool:
    try:
        iterator = root.glob(pattern)
    except (OSError, ValueError):
        return False
    checked = 0
    for path in iterator:
        try:
            if path.is_file():
                return True
        except OSError:
            continue
        checked += 1
        if checked >= limit:
            break
    return False


def _has_python_source(root: Path) -> bool:
    if any((root / name).is_file() for name in _PYTHON_MANIFESTS):
        return True
    return any(
        _glob_has_file(root, pattern)
        for pattern in ("*.py", "src/*.py", "tests/*.py", "test/*.py")
    )


def _detect_language(
    root: Path, package: Mapping[str, Any] | None
) -> str | None:
    if _has_python_source(root):
        return "Python"
    if package is not None:
        if (root / "tsconfig.json").is_file() or _package_has_dependency(
            package, "typescript"
        ):
            return "TypeScript"
        return "JavaScript"
    markers: tuple[tuple[str, str], ...] = (
        ("go.mod", "Go"),
        ("Cargo.toml", "Rust"),
        ("Gemfile", "Ruby"),
        ("pom.xml", "Java"),
        ("build.gradle", "Java"),
        ("build.gradle.kts", "Java"),
        ("composer.json", "PHP"),
    )
    for name, language in markers:
        if (root / name).is_file():
            return language
    if _glob_has_file(root, "*.csproj") or _glob_has_file(root, "*.sln"):
        return "C#"
    return None


def _pytest_evidence(root: Path) -> bool:
    if (root / "pytest.ini").is_file() or (root / "conftest.py").is_file():
        return True
    for name in ("pyproject.toml", "tox.ini", "setup.cfg", "requirements.txt", "Pipfile"):
        text = _read_text(root / name)
        if text is not None and re.search(r"\bpytest\b", text, re.IGNORECASE):
            return True
    return any(
        _glob_has_file(root, pattern, limit=10)
        for pattern in ("tests/test_*.py", "test/test_*.py", "*_test.py")
    )


def _safe_command(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > _MAX_TEST_COMMAND:
        return None
    if any(char in text for char in "\r\n\0"):
        return None
    if _ABSOLUTE_PATH.search(text) or _SECRET_LIKE.search(text):
        return None
    return text


def _profile_path(context: UiContext) -> Path | None:
    profile = context.config.profile if context.config is not None else "auto"
    if profile not in (None, "auto"):
        candidate = Path(profile)
        path = candidate if candidate.is_absolute() else context.root / candidate
    else:
        path = context.root / "profiles" / "change-harness.json"
    try:
        path.resolve().relative_to(context.root.resolve())
    except (OSError, RuntimeError, ValueError):
        return None
    return path


def _profile_command(context: UiContext, phase: str) -> str | None:
    path = _profile_path(context)
    if path is None:
        return None
    text = _read_text(path, _MAX_PROFILE_BYTES)
    if text is None:
        return None
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(document, Mapping):
        return None
    phases = document.get("phases")
    if not isinstance(phases, Mapping):
        return None
    phase_command = phases.get(phase)
    if not isinstance(phase_command, Mapping):
        return None
    return _safe_command(phase_command.get("command"))


def _profile_test_command(context: UiContext) -> str | None:
    return _profile_command(context, "tests")


def _test_command(
    root: Path,
    context: UiContext,
    language: str | None,
    package: Mapping[str, Any] | None,
) -> str | None:
    profile_command = _profile_test_command(context)
    if profile_command is not None:
        return profile_command
    if language == "Python" and _pytest_evidence(root):
        return "python -m pytest"
    if language in {"JavaScript", "TypeScript"} and package is not None:
        scripts = package.get("scripts")
        if isinstance(scripts, Mapping):
            value = scripts.get("test")
            if isinstance(value, str) and value.strip():
                return _safe_command("npm test")
    return None


def _safe_check_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > _MAX_CHECK_NAME:
        return None
    if any(char in text for char in "\r\n\0"):
        return None
    if "${{" in text or _ABSOLUTE_PATH.search(text) or _SECRET_LIKE.search(text):
        return None
    return text


def _ci_checks(context: UiContext, root: Path) -> list[str]:
    checks: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        name = _safe_check_name(value)
        if name is not None and name not in seen:
            seen.add(name)
            checks.append(name)

    if context.config is not None:
        for configured in context.config.required_checks:
            add(configured)
    try:
        jobs: Iterable[adoption_module.WorkflowJob] = adoption_module.scan_repository(
            root
        )
    except Exception:  # noqa: BLE001 - unreadable workflows degrade to config only
        jobs = ()
    for job in jobs:
        add(job.name)
    return checks[:_MAX_CHECKS]


@dataclass(frozen=True)
class _WorkflowFacts:
    job_versions: tuple[tuple[str, tuple[str, ...]], ...]
    python_versions: tuple[str, ...]
    commands: tuple[str, ...]


def _version_text(match: re.Match[str]) -> str:
    major, minor = match.group(1), match.group(2)
    return f"{major}.{minor}" if minor is not None else major


def _versions_result(values: Iterable[str | None]) -> list[str]:
    versions: list[str] = []
    seen: set[str] = set()
    for value in values:
        if value is None or value in seen:
            continue
        seen.add(value)
        versions.append(value)
        if len(versions) >= _MAX_VERSIONS:
            break
    return versions


def _normalize_version(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = _VERSION.fullmatch(value.strip().strip("'\""))
    if match is None:
        return None
    return _version_text(match)


def _pyproject_document(root: Path) -> Mapping[str, Any] | None:
    text = _read_text(root / "pyproject.toml")
    if text is None:
        return None
    try:
        document = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, ValueError):
        return None
    return document if isinstance(document, Mapping) else None


def _mapping(document: Any, *keys: str) -> Mapping[str, Any] | None:
    value: Any = document
    for key in keys:
        if not isinstance(value, Mapping):
            return None
        value = value.get(key)
    return value if isinstance(value, Mapping) else None


def _pyproject_python_spec(document: Mapping[str, Any] | None) -> str | None:
    if document is None:
        return None
    project = _mapping(document, "project")
    if project is not None:
        value = project.get("requires-python")
        if isinstance(value, str) and value.strip():
            return value
    poetry = _mapping(document, "tool", "poetry")
    if poetry is not None:
        dependencies = poetry.get("dependencies")
        if isinstance(dependencies, Mapping):
            value = dependencies.get("python")
            if isinstance(value, str) and value.strip():
                return value
    return None


def _specifier_versions(value: str) -> list[str]:
    versions: list[str | None] = []
    for clause in value.split(","):
        match = _VERSION_CLAUSE.match(clause.strip())
        if match is not None:
            versions.append(_version_text(match))
    return _versions_result(versions)


def _classifier_versions(document: Mapping[str, Any] | None) -> list[str]:
    if document is None:
        return []
    versions: list[str | None] = []
    for section in (
        _mapping(document, "project"),
        _mapping(document, "tool", "poetry"),
    ):
        if section is None:
            continue
        values = section.get("classifiers")
        if not isinstance(values, (list, tuple)):
            continue
        for classifier in values:
            if not isinstance(classifier, str):
                continue
            match = _CLASSIFIER_VERSION.search(classifier)
            if match is not None and match.group(2) is not None:
                versions.append(_version_text(match))
    return _versions_result(versions)


def _dot_python_versions(root: Path) -> list[str]:
    text = _read_text(root / ".python-version")
    if text is None:
        return []
    versions: list[str | None] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        versions.append(_normalize_version(line.split("/", 1)[0].strip()))
    return _versions_result(versions)


def _yaml_values(value: str) -> list[str]:
    text = value.strip()
    if not text:
        return []
    if text.startswith("[") and text.endswith("]"):
        return [
            part.strip().strip("'\"")
            for part in text[1:-1].split(",")
            if part.strip()
        ]
    return [text.strip("'\"")]


def _python_matrix_versions(text: str) -> list[str]:
    versions: list[str] = []
    matrix_indent: int | None = None
    key_indent: int | None = None
    exclude_indent: int | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if matrix_indent is None:
            if stripped == "matrix:":
                matrix_indent = indent
            continue
        if indent <= matrix_indent:
            matrix_indent = None
            key_indent = None
            exclude_indent = None
            continue
        if exclude_indent is not None:
            if indent <= exclude_indent:
                exclude_indent = None
            else:
                continue
        if stripped.startswith("exclude:"):
            exclude_indent = indent
            key_indent = None
            continue
        candidate = stripped[2:].strip() if stripped.startswith("- ") else stripped
        matched = False
        for key in _PYTHON_MATRIX_KEYS:
            if candidate == f"{key}:":
                key_indent = indent
                matched = True
                break
            if candidate.startswith(f"{key}:"):
                key_indent = None
                for value in _yaml_values(candidate.split(":", 1)[1]):
                    version = _normalize_version(value)
                    if version is not None:
                        versions.append(version)
                matched = True
                break
        if matched:
            continue
        if key_indent is not None:
            if indent <= key_indent:
                key_indent = None
            elif stripped.startswith("- "):
                version = _normalize_version(stripped[2:])
                if version is not None:
                    versions.append(version)
    return _versions_result(versions)


def _workflow_job_versions(text: str) -> list[tuple[str, list[str]]]:
    jobs_indent: int | None = None
    job_indent: int | None = None
    current_name: str | None = None
    current_lines: list[str] = []
    jobs: list[tuple[str, list[str]]] = []

    def flush() -> None:
        nonlocal current_name, current_lines
        if current_name is not None:
            jobs.append(
                (current_name, _python_matrix_versions("\n".join(current_lines)))
            )
        current_name = None
        current_lines = []

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        indent = len(line) - len(line.lstrip(" "))
        if jobs_indent is None:
            if stripped == "jobs:":
                jobs_indent = indent
            continue
        if indent <= jobs_indent:
            flush()
            jobs_indent = None
            job_indent = None
            continue
        if job_indent is None:
            job_indent = indent
        if indent == job_indent:
            flush()
            current_name = stripped.split(":", 1)[0].strip().strip("'\"")
            current_lines = [line]
            continue
        if current_name is not None:
            current_lines.append(line)
            if indent == job_indent + 2 and stripped.startswith("name:"):
                value = stripped.split(":", 1)[1].strip().strip("'\"")
                if value:
                    current_name = value
    flush()
    return jobs


def _yaml_run_commands(text: str) -> list[str]:
    commands: list[str] = []
    run_indent: int | None = None
    for raw in text.splitlines():
        stripped = raw.strip()
        indent = len(raw) - len(raw.lstrip(" "))
        if run_indent is not None:
            if not stripped:
                continue
            if indent > run_indent:
                if not stripped.startswith("#"):
                    commands.append(stripped)
                continue
            run_indent = None
        if not stripped or stripped.startswith("#"):
            continue
        candidate = stripped[2:].strip() if stripped.startswith("- ") else stripped
        if not candidate.startswith("run:"):
            continue
        value = candidate.split(":", 1)[1].strip()
        if value.startswith(("|", ">")):
            run_indent = indent
            continue
        if value:
            commands.append(value.strip("'\""))
    return commands


def _workflow_facts(root: Path) -> list[_WorkflowFacts]:
    workflows = root / ".github" / "workflows"
    if not workflows.is_dir():
        return []
    try:
        paths = sorted(workflows.glob("*.y*ml"))
    except OSError:
        return []
    facts: list[_WorkflowFacts] = []
    for path in paths:
        text = _read_text(path)
        if text is None:
            continue
        jobs = _workflow_job_versions(text)
        versions = _versions_result(
            version for _name, job_versions in jobs for version in job_versions
        )
        commands = tuple(_yaml_run_commands(text))
        if jobs or commands:
            facts.append(
                _WorkflowFacts(
                    job_versions=tuple(
                        (name, tuple(job_versions)) for name, job_versions in jobs
                    ),
                    python_versions=tuple(versions),
                    commands=commands,
                )
            )
    return facts


def _sha256_file(path: Path) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > _MAX_LOCKFILE_BYTES:
            return None
        hasher = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                hasher.update(chunk)
    except OSError:
        return None
    return f"sha256:{hasher.hexdigest()}"


def _lockfiles(root: Path) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for name, _manager in _LOCKFILES:
        digest = _sha256_file(root / name)
        if digest is not None:
            found.append({"path": name, "digest": digest})
    return found


def _dependency_manager(
    root: Path,
    pyproject: Mapping[str, Any] | None,
    lockfiles: list[dict[str, str]],
) -> str:
    found = {item["path"] for item in lockfiles}
    for name, manager in _LOCKFILES:
        if name in found:
            return manager
    if pyproject is not None:
        if _mapping(pyproject, "tool", "poetry") is not None:
            return "poetry"
        if _mapping(pyproject, "tool", "uv") is not None:
            return "uv"
    for name in ("requirements.txt", "setup.py", "setup.cfg", "Pipfile"):
        if (root / name).is_file():
            return "pip"
    if pyproject is not None:
        return "pip"
    return "unknown"


def _verification_runtime(
    root: Path,
    language: str | None,
    pyproject: Mapping[str, Any] | None,
    matrix_versions: list[str],
) -> dict[str, Any]:
    versions: list[str] = []
    source = "unknown"
    if language == "Python":
        spec = _pyproject_python_spec(pyproject)
        if spec is not None:
            versions = _specifier_versions(spec)
        if not versions:
            versions = _classifier_versions(pyproject)
        if versions:
            source = "pyproject"
        else:
            versions = _dot_python_versions(root)
            if versions:
                source = "python-version"
            elif matrix_versions:
                versions = list(matrix_versions)
                source = "ci-matrix"
    return {
        "language": language.lower() if language else "unknown",
        "versions": versions,
        "source": source,
    }


def _pytest_command_evidence(root: Path) -> bool:
    if (root / "pytest.ini").is_file() or (root / "conftest.py").is_file():
        return True
    pyproject = _pyproject_document(root)
    if pyproject is not None and _mapping(pyproject, "tool", "pytest") is not None:
        return True
    setup_cfg = _read_text(root / "setup.cfg")
    if setup_cfg is not None and re.search(
        r"^\s*\[tool:pytest\]", setup_cfg, re.MULTILINE
    ):
        return True
    for name in ("tox.ini", "noxfile.py"):
        text = _read_text(root / name)
        if text is not None and re.search(r"\bpytest\b", text, re.IGNORECASE):
            return True
    return any(
        _glob_has_file(root, pattern, limit=10)
        for pattern in (
            "tests/test_*.py",
            "tests/**/test_*.py",
            "tests/**/*_test.py",
            "test/test_*.py",
            "test/**/test_*.py",
            "test/**/*_test.py",
            "test_*.py",
            "*_test.py",
        )
    )


def _project_test_command(
    root: Path,
    language: str | None,
    package: Mapping[str, Any] | None,
) -> str | None:
    if language == "Python" and _pytest_command_evidence(root):
        return "python -m pytest"
    if language in {"JavaScript", "TypeScript"} and package is not None:
        scripts = package.get("scripts")
        if isinstance(scripts, Mapping):
            value = scripts.get("test")
            if isinstance(value, str) and value.strip():
                return "npm test"
    return None


def _workflow_commands(facts: Iterable[_WorkflowFacts]) -> dict[str, str | None]:
    selected: dict[str, str | None] = {"test": None, "build": None, "static": None}
    patterns = (
        ("test", _TEST_COMMAND),
        ("build", _BUILD_COMMAND),
        ("static", _STATIC_COMMAND),
    )
    for fact in facts:
        for raw in fact.commands:
            if _INSTALL_COMMAND.search(raw):
                continue
            command = _safe_command(raw)
            if command is None:
                continue
            for name, pattern in patterns:
                if selected[name] is None and pattern.search(command):
                    selected[name] = command
    return selected


def _verification_ci_checks(
    context: UiContext, facts: Iterable[_WorkflowFacts]
) -> list[str]:
    checks: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        name = _safe_check_name(value)
        if name is not None and name not in seen:
            seen.add(name)
            checks.append(name)

    if context.config is not None:
        for configured in context.config.required_checks:
            add(configured)
    for fact in facts:
        for name, versions in fact.job_versions:
            if not versions or re.search(r" \([^()]+\)$", name):
                add(name)
                continue
            for version in versions:
                add(f"{name} ({version})")
    return checks[:_MAX_CHECKS]


def _verification_requirements(
    root: Path,
    context: UiContext,
    language: str | None,
    package: Mapping[str, Any] | None,
) -> dict[str, Any]:
    pyproject = _pyproject_document(root)
    facts = _workflow_facts(root)
    matrix_versions = _versions_result(
        version for fact in facts for version in fact.python_versions
    )
    runtime = _verification_runtime(root, language, pyproject, matrix_versions)
    lockfiles = _lockfiles(root)
    commands: dict[str, str | None] = {
        "test": _profile_command(context, "tests"),
        "build": _profile_command(context, "build"),
        "static": _profile_command(context, "static"),
    }
    for name, command in _workflow_commands(facts).items():
        if commands[name] is None:
            commands[name] = command
    if commands["test"] is None:
        commands["test"] = _project_test_command(root, language, package)

    reasons: list[str] = []
    if runtime["language"] == "unknown":
        reasons.append("unknown project language")
    elif runtime["language"] == "python" and not runtime["versions"]:
        reasons.append(
            "Python version not found in pyproject.toml, .python-version, or CI matrix"
        )
    elif runtime["source"] == "unknown":
        reasons.append("runtime version not found in project files")
    if commands["test"] is None:
        reasons.append(
            "no test command found in config, CI workflows, or project files"
        )

    ready = (
        runtime["language"] != "unknown"
        and runtime["source"] != "unknown"
        and commands["test"] is not None
    )

    return {
        "runtime": runtime,
        "dependency_manager": _dependency_manager(root, pyproject, lockfiles),
        "lockfiles": lockfiles,
        "commands": commands,
        "matrix": [{"python": version} for version in matrix_versions],
        "ci_checks": _verification_ci_checks(context, facts),
        "ready": ready,
        "reason": "; ".join(reasons)[:_MAX_REASON] or None,
    }


def _root_present(root: Path) -> bool:
    for name in ("lightweight-policy.json", "trust-policy.json"):
        text = _read_text(root / "root" / name)
        if text is None:
            continue
        try:
            document = json.loads(text)
        except json.JSONDecodeError:
            continue
        if isinstance(document, Mapping):
            return True
    return False


def _apps(root: Path) -> list[str]:
    text = _read_text(root / "root" / "apps.yaml")
    if text is None:
        return []
    apps: list[str] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("-"):
            line = line[1:].strip()
        if not line.startswith("slug:"):
            continue
        value = line.split(":", 1)[1].strip().strip("'\"")
        if _APP_SLUG.fullmatch(value) is None or value in seen:
            continue
        seen.add(value)
        apps.append(value)
        if len(apps) >= _MAX_APPS:
            break
    return apps


def _visibility(context: UiContext, root: Path | None = None) -> str:
    config = context.config
    detected = getattr(config, "detected", None) if config is not None else None
    if isinstance(detected, Mapping):
        value = detected.get("visibility")
        if value in {"public", "private"}:
            return str(value)
    if root is None or not _public_remote(root):
        return "unknown"
    return "public"


def _public_remote(root: Path) -> bool:
    """Probe read-only access without credentials.

    A successful ls-remote with prompts/credential helpers disabled proves
    public readability; failures stay unknown rather than guessing private.
    """
    remote = _remote_url(root)
    if not remote or any(char in remote for char in "\r\n\x00"):
        return False
    if "://" in remote:
        try:
            parsed = urlsplit(remote)
        except ValueError:
            return False
        if parsed.username or parsed.password:
            return False
    env = _git_env()
    env.update(
        {
            "GIT_ASKPASS": "/bin/false",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o ConnectTimeout=3",
        }
    )
    try:
        completed = subprocess.run(
            [
                "git",
                "-c",
                "credential.helper=",
                "-c",
                "core.fsmonitor=false",
                "-C",
                str(root),
                "ls-remote",
                "--heads",
                "--",
                remote,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=4,
            check=False,
            env=env,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0 and bool(completed.stdout.strip())


def _reviewer_count(context: UiContext) -> int:
    config = context.config
    if config is None:
        return 0
    return len(config.reviewers)


def _git_dirs(root: Path) -> tuple[Path | None, Path | None]:
    """Return ``(worktree_git_dir, common_git_dir)`` without running git."""

    dotgit = root / ".git"
    git_dir: Path | None = None
    if dotgit.is_dir():
        git_dir = dotgit
    elif dotgit.is_file():
        try:
            text = dotgit.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            text = ""
        if text.startswith("gitdir:"):
            target = Path(text[len("gitdir:"):].strip())
            if not target.is_absolute():
                target = root / target
            try:
                resolved = target.resolve()
            except OSError:
                resolved = None
            if resolved is not None and resolved.is_dir():
                git_dir = resolved
    if git_dir is None:
        return None, None
    common_dir = git_dir
    commondir = git_dir / "commondir"
    if commondir.is_file():
        try:
            text = commondir.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            text = ""
        if text:
            target = Path(text)
            if not target.is_absolute():
                target = git_dir / target
            try:
                resolved = target.resolve()
            except OSError:
                resolved = None
            if resolved is not None and resolved.is_dir():
                common_dir = resolved
    return git_dir, common_dir


def _loose_ref(base: Path, ref: str) -> str | None:
    try:
        value = (base / ref).read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    return value or None


def _symbolic_target(git_dir: Path, common_dir: Path, ref: str) -> str | None:
    for base in (git_dir, common_dir):
        value = _loose_ref(base, ref)
        if value is not None and value.startswith("ref: "):
            return value[len("ref: "):].strip()
    return None


def _packed_refs(common_dir: Path) -> set[str]:
    try:
        text = (common_dir / "packed-refs").read_text(
            encoding="utf-8", errors="replace"
        )
    except OSError:
        return set()
    refs: set[str] = set()
    for line in text.splitlines():
        if not line or line.startswith(("#", "^")):
            continue
        parts = line.split()
        if len(parts) >= 2:
            refs.add(parts[1])
    return refs


def _native_local_branches(git_dir: Path, common_dir: Path) -> list[str]:
    refs = set(_packed_refs(common_dir))
    heads = common_dir / "refs" / "heads"
    if heads.is_dir():
        try:
            refs.update(
                path.relative_to(common_dir).as_posix()
                for path in heads.rglob("*")
                if path.is_file()
            )
        except OSError:
            pass
    names = [
        _branch_name(ref[len("refs/heads/"):])
        for ref in refs
        if ref.startswith("refs/heads/")
    ]
    return [name for name in names if name is not None]


def _native_detected_branch(root: Path) -> str | None:
    """The default/then-current branch read from local ref files only.

    The setup action must not run any process, so this mirrors
    ``_default_branch``/``_current_branch`` without git. Detection's own
    document still uses git, which is the richer source.
    """

    git_dir, common_dir = _git_dirs(root)
    if git_dir is None or common_dir is None:
        return None
    target = _symbolic_target(
        git_dir, common_dir, "refs/remotes/origin/HEAD"
    )
    if target is not None and target.startswith("refs/remotes/origin/"):
        branch = _branch_name(target[len("refs/remotes/origin/"):])
        if branch is not None:
            return branch
    branches = _native_local_branches(git_dir, common_dir)
    if len(branches) == 1:
        return branches[0]
    head = _loose_ref(git_dir, "HEAD")
    if head is not None and head.startswith("ref: refs/heads/"):
        return _branch_name(head[len("ref: refs/heads/"):])
    return None


def _explicit_config_branch(root: Path) -> str | None:
    path = root / "change-harness.yaml"
    if not path.is_file():
        return None
    try:
        document = consumer_config.load_document(path)
    except consumer_config.ConsumerConfigError:
        return None
    if not isinstance(document, Mapping):
        return None
    return _branch_name(document.get("branch"))


def _configured_branch(context: UiContext, state: _GitState) -> str:
    """The protected branch: an explicit config value, then the detected one.

    ``ConsumerConfig.branch`` defaults to ``main`` whether or not the document
    said so, so it cannot distinguish "the adopter chose main" from "the key is
    absent". The raw document is consulted for the explicit key; an absent key
    follows the detected default branch and only then ``main``.
    """

    configured = _explicit_config_branch(context.root)
    if configured is not None:
        return configured
    return state.default_branch or state.current_branch or "main"


def protected_branch(context: UiContext) -> str:
    """The one protected branch the console should pre-fill without writing."""

    configured = _explicit_config_branch(context.root)
    if configured is not None:
        return configured
    return _native_detected_branch(context.root) or "main"


def _repository_full_name(
    context: UiContext, entry: RepoEntry, state: _GitState
) -> str:
    config = context.config
    candidates = (
        config.repository if config is not None else None,
        state.remote_full_name,
        entry.full_name,
    )
    for candidate in candidates:
        cleaned = _clean_full_name(candidate)
        if cleaned is not None:
            return cleaned
    return f"local/{_safe_name(entry.path)}"


def build_detection(context: UiContext, entry: RepoEntry) -> dict[str, Any]:
    """Build the read-only detection document for one workspace repository."""

    root = context.root
    state = _git_state(root)
    full_name = _repository_full_name(context, entry, state)
    package = _package_document(root)
    language = _detect_language(root, package)
    root_present = _root_present(root)
    configured = context.config is not None
    return {
        "schema": DETECTION_SCHEMA,
        "repo": {
            "id": entry.repo_id,
            "full_name": full_name,
            "path": _safe_name(entry.path),
            "source": "hosted" if state.host is not None else "local",
        },
        "host": state.host,
        "visibility": _visibility(context, root),
        "default_branch": state.default_branch,
        "current_branch": state.current_branch,
        "dirty": state.dirty,
        "language": language,
        "test_command": _test_command(root, context, language, package),
        "verification": _verification_requirements(root, context, language, package),
        "ci_checks": _ci_checks(context, root),
        "change_harness": {
            "configured": configured,
            "root": root_present,
            "reviewer_count": _reviewer_count(context),
            "apps": _apps(root),
            "protected_branch": _configured_branch(context, state),
        },
        "next_action": (
            "view_status" if configured and root_present else "start_setup"
        ),
    }


__all__ = [
    "DETECTION_SCHEMA",
    "VERIFICATION_SCHEMA",
    "build_detection",
    "protected_branch",
]
