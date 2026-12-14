"""Read-only repository detection for the local console.

The detection document answers "what is this checkout?" before onboarding:
repository identity, git branches and worktree state, language and test
command, the CI checks visible in local config/workflows, and the local Change
Harness setup state.

Safety rules:

* detection never writes, clones, fetches, or reads credentials;
* git is only run as local, read-only plumbing with optional locks disabled;
* a git failure degrades the affected field to ``null`` or ``[]`` instead of
  failing the request;
* the response carries the repository basename, never an absolute checkout
  path, a remote credential, or secret material.

``next_action`` is ``start_setup`` until the local config and a parsed root
policy exist, then ``view_status``. ``change_harness.protected_branch`` is the
locally configured target branch; it is not a claim that the branch is
protected on the host.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Mapping
from urllib.parse import urlsplit

from ..cli import adoption as adoption_module

if TYPE_CHECKING:
    from .api import UiContext
    from .workspace import RepoEntry

DETECTION_SCHEMA = "change-harness/repo-detection/v0.1"
_GIT_TIMEOUT_SECONDS = 5.0
_MAX_TEXT_BYTES = 256_000
_MAX_PROFILE_BYTES = 256_000
_MAX_TEST_COMMAND = 256
_MAX_CHECK_NAME = 200
_MAX_CHECKS = 50
_MAX_APPS = 50
_MAX_NAME = 100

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


def _profile_test_command(context: UiContext) -> str | None:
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
    tests = phases.get("tests")
    if not isinstance(tests, Mapping):
        return None
    return _safe_command(tests.get("command"))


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


def _visibility(context: UiContext) -> str:
    config = context.config
    detected = getattr(config, "detected", None) if config is not None else None
    if isinstance(detected, Mapping):
        value = detected.get("visibility")
        if value in {"public", "private"}:
            return str(value)
    return "unknown"


def _reviewer_count(context: UiContext) -> int:
    config = context.config
    if config is None:
        return 0
    return len(config.reviewers)


def _configured_branch(context: UiContext, state: _GitState) -> str:
    config = context.config
    configured = _branch_name(getattr(config, "branch", None))
    if configured is not None:
        return configured
    return state.default_branch or state.current_branch or "main"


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
        "visibility": _visibility(context),
        "default_branch": state.default_branch,
        "current_branch": state.current_branch,
        "dirty": state.dirty,
        "language": language,
        "test_command": _test_command(root, context, language, package),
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


__all__ = ["DETECTION_SCHEMA", "build_detection"]
