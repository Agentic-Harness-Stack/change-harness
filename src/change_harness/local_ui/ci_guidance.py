"""Read-only default-CI guidance for one consumer repository.

The guidance answers one question: what is the safe next step when a repository
has no CI, without change-harness inventing verification or enabling gates?

It is derived only from the local checkout and sanitized remote/config:
platform, existing CI candidates, detected runtime/commands, and repository
metadata. It never writes files, never reads a token or secret, never makes a
network call, and never claims protection or enables required checks. A
candidate workflow is returned only when the repository already evidences a
test command; otherwise the response explains why no candidate is available and
what can still be done (R0/shadow guidance, bind external CI, or wait).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, Mapping

from ..cli import adoption as adoption_module
from ..hosts import gerrit_remote
from . import detection as detection_module

if TYPE_CHECKING:
    from .api import UiContext
    from .workspace import RepoEntry

CI_GUIDANCE_SCHEMA = "change-harness/ci-guidance/v0.1"
PLATFORMS = ("github", "gitlab", "gerrit", "unknown")
STATUSES = ("existing", "missing", "unsupported")

_GITHUB_CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
_GITHUB_SETUP_PYTHON = (
    "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"
)
_GITLAB_FILES = (".gitlab-ci.yml", ".gitlab-ci.yaml")
_OTHER_CI_FILES = (
    "Jenkinsfile",
    ".zuul.yaml",
    ".zuul.yml",
    ".circleci/config.yml",
    ".circleci/config.yaml",
    ".buildkite/pipeline.yml",
    ".buildkite/pipeline.yaml",
    "azure-pipelines.yml",
    "azure-pipelines.yaml",
    ".travis.yml",
    "bitbucket-pipelines.yml",
)
_GITLAB_RESERVED = frozenset(
    {
        "after_script",
        "before_script",
        "cache",
        "default",
        "image",
        "include",
        "services",
        "spec",
        "stages",
        "types",
        "variables",
        "workflow",
    }
)
_VERSION_TEXT = re.compile(r"[0-9]+(?:\.[0-9]+)?\Z")
_GITHUB_PREREQUISITES = (
    "GitHub Actions is enabled for the repository",
    "A runner with the ubuntu-latest label is available",
    "Review the candidate workflow and commit it from a branch; the file does not enable required checks or protection",
)
_GITLAB_PREREQUISITES = (
    "A dedicated protected runner is locked to this project or group and tagged self-hosted and change-harness-protected",
    "Protected and masked variables hold credentials and never live in the repository",
    "An external status bot publishes change-harness/verdict for merge requests",
    "Review the candidate pipeline before committing it from the protected base branch; the file does not enable required checks or protection",
)
_REQUIRES = ("test command", "runner")


def _action(identifier: str, label: str, enabled: bool = True) -> dict[str, Any]:
    return {"id": identifier, "label": label, "enabled": enabled}


def _bind_action() -> dict[str, Any]:
    return _action("bind_external_ci", "Bind an external CI system instead")


def _later_action(label: str = "Continue later in R0/shadow") -> dict[str, Any]:
    return _action("later", label)


def _platform_from_host(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().lower().strip(".")
    if not text or any(char in text for char in "\r\n\0 \t"):
        return None
    if "github" in text:
        return "github"
    if "gitlab" in text:
        return "gitlab"
    if "gerrit" in text:
        return "gerrit"
    return None


def _platform_from_config(context: UiContext) -> str | None:
    config = context.config
    if config is None:
        return None
    detected = config.detected
    if not isinstance(detected, Mapping):
        return None
    for key in (
        "platform",
        "provider",
        "forge",
        "ci_platform",
        "host",
        "hostname",
        "remote_host",
    ):
        raw = detected.get(key)
        if not isinstance(raw, str):
            continue
        normalized = raw.strip().lower()
        if normalized in {"github", "gitlab", "gerrit"}:
            return normalized
        platform = _platform_from_host(normalized)
        if platform is not None:
            return platform
    if detected.get("github") is True:
        return "github"
    return None


def _resolve_platform(context: UiContext, root: Path) -> str:
    state = detection_module._git_state(root)
    platform = _platform_from_host(state.host)
    if platform is None:
        remote = detection_module._remote_url(root)
        if remote and gerrit_remote.looks_like_gerrit_remote(remote):
            platform = "gerrit"
    if platform is None:
        platform = _platform_from_config(context)
    return platform or "unknown"


def _regular_file(path: Path) -> bool:
    try:
        return not path.is_symlink() and path.is_file()
    except OSError:
        return False


def _contained(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError):
        return False
    return True


def _workflow_files(root: Path) -> list[Path]:
    directory = root / ".github" / "workflows"
    try:
        if not directory.is_dir() or directory.is_symlink():
            return []
        entries = sorted(directory.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    return [
        path
        for path in entries
        if path.suffix.lower() in {".yml", ".yaml"}
        and _regular_file(path)
        and _contained(root, path)
    ]


def _normalize_check_name(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if " (" in text and text.endswith(")"):
        text = text.split(" (", 1)[0].strip()
    return detection_module._safe_check_name(text)


def _github_checks(files: list[Path]) -> list[str]:
    checks: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        name = _normalize_check_name(value)
        if name is not None and name not in seen:
            seen.add(name)
            checks.append(name)

    for path in files:
        text = detection_module._read_text(path)
        names: list[Any] = []
        if text is not None:
            try:
                names = [
                    name
                    for name, _versions in detection_module._workflow_job_versions(
                        text
                    )
                ]
            except Exception:  # noqa: BLE001 - unreadable workflow degrades safely
                names = []
        if not names:
            try:
                names = [
                    job.name or job.job
                    for job in adoption_module.parse_workflow(path)
                ]
            except Exception:  # noqa: BLE001 - unreadable workflow degrades safely
                names = []
        for name in names:
            add(name)
    return checks


def _gitlab_checks(root: Path, relatives: list[str]) -> list[str]:
    checks: list[str] = []
    seen: set[str] = set()
    for relative in relatives:
        text = detection_module._read_text(root / relative)
        if text is None:
            continue
        for raw in text.splitlines():
            line = raw.lstrip("\ufeff").split("#", 1)[0].rstrip()
            if not line or line[0] in " \t-":
                continue
            if not line.endswith(":"):
                continue
            key = line[:-1].strip().strip("'\"")
            if not key or key.startswith(".") or key.lower() in _GITLAB_RESERVED:
                continue
            name = _normalize_check_name(key)
            if name is not None and name not in seen:
                seen.add(name)
                checks.append(name)
    return checks


def _existing_ci(context: UiContext, root: Path) -> tuple[bool, list[str]]:
    github_files = _workflow_files(root)
    gitlab_files = [
        relative
        for relative in _GITLAB_FILES
        if _regular_file(root / relative) and _contained(root, root / relative)
    ]
    other_files = [
        relative
        for relative in _OTHER_CI_FILES
        if _regular_file(root / relative) and _contained(root, root / relative)
    ]
    if not (github_files or gitlab_files or other_files):
        return False, []
    checks: list[str] = []
    if github_files:
        checks.extend(_github_checks(github_files))
    if gitlab_files:
        checks.extend(_gitlab_checks(root, gitlab_files))
    seen = set(checks)
    if not checks and context.config is not None:
        for configured in context.config.required_checks:
            name = _normalize_check_name(configured)
            if (
                name is not None
                and not name.startswith("change-harness/")
                and name not in seen
            ):
                seen.add(name)
                checks.append(name)
    return True, checks


def _verification(context: UiContext, root: Path) -> tuple[str | None, dict[str, Any]]:
    package = detection_module._package_document(root)
    language = detection_module._detect_language(root, package)
    verification = detection_module._verification_requirements(
        root, context, language, package
    )
    return language, verification


def _safe_command(value: Any) -> str | None:
    text = detection_module._safe_command(value)
    if text is None or "${{" in text or "REPLACE_WITH" in text:
        return None
    return text


def _commands(verification: Mapping[str, Any]) -> dict[str, str | None]:
    raw = verification.get("commands")
    if not isinstance(raw, Mapping):
        return {"test": None, "build": None, "static": None}
    return {
        key: _safe_command(raw.get(key))
        for key in ("test", "build", "static")
    }


def _python_versions(verification: Mapping[str, Any]) -> list[str]:
    raw_versions: list[Any] = []
    runtime = verification.get("runtime")
    if isinstance(runtime, Mapping) and runtime.get("language") == "python":
        values = runtime.get("versions")
        if isinstance(values, (list, tuple)):
            raw_versions.extend(values)
    matrix = verification.get("matrix")
    if isinstance(matrix, (list, tuple)):
        for item in matrix:
            if not isinstance(item, Mapping):
                continue
            for key in ("python", "python-version", "python_version"):
                value = item.get(key)
                if isinstance(value, str):
                    raw_versions.append(value)
    versions: list[str] = []
    seen: set[str] = set()
    for raw in raw_versions:
        if not isinstance(raw, str):
            continue
        value = raw.strip()
        if _VERSION_TEXT.fullmatch(value) is None:
            continue
        if detection_module._SECRET_LIKE.search(value):
            continue
        if value in seen:
            continue
        seen.add(value)
        versions.append(value)
        if len(versions) >= 10:
            break
    return versions


def _ordered_steps(commands: Mapping[str, str | None]) -> list[tuple[str, str]]:
    labels = (
        ("test", "Run tests"),
        ("build", "Run build"),
        ("static", "Run static checks"),
    )
    steps: list[tuple[str, str]] = []
    for key, label in labels:
        command = commands.get(key)
        if command is not None:
            steps.append((label, command))
    return steps


def _default_branch(context: UiContext) -> str:
    branch = detection_module.protected_branch(context)
    safe = detection_module._branch_name(branch)
    return safe or "main"


def _github_content(
    *,
    language: str | None,
    versions: list[str],
    commands: Mapping[str, str | None],
    branch: str,
) -> str:
    lines = [
        "name: change-harness-verify",
        "",
        "on:",
        "  pull_request:",
        "  push:",
        "    branches:",
        f"      - {branch}",
        "",
        "permissions:",
        "  contents: read",
        "",
        "jobs:",
        "  verify:",
        "    runs-on: ubuntu-latest",
    ]
    use_python = language == "Python" and bool(versions)
    if use_python:
        rendered = ", ".join(json.dumps(version) for version in versions)
        lines.extend(
            [
                "    strategy:",
                "      fail-fast: false",
                "      matrix:",
                f"        python-version: [{rendered}]",
            ]
        )
    lines.extend(
        [
            "    steps:",
            f"      - uses: {_GITHUB_CHECKOUT}",
        ]
    )
    if use_python:
        lines.extend(
            [
                f"      - uses: {_GITHUB_SETUP_PYTHON}",
                "        with:",
                '          python-version: "${{ matrix.python-version }}"',
            ]
        )
    for label, command in _ordered_steps(commands):
        lines.extend(
            [
                f"      - name: {label}",
                f"        run: {json.dumps(command)}",
            ]
        )
    return "\n".join(lines) + "\n"


def _gitlab_content(
    *,
    language: str | None,
    versions: list[str],
    commands: Mapping[str, str | None],
) -> str:
    lines = [
        "# Candidate GitLab CI verification pipeline; manual prerequisites apply.",
        "stages:",
        "  - test",
        "",
        "verify:",
        "  stage: test",
    ]
    if language == "Python" and versions:
        lines.append(f"  image: {json.dumps('python:' + versions[0])}")
    lines.extend(
        [
            "  tags:",
            "    - self-hosted",
            "    - change-harness-protected",
            "  rules:",
            "    - if: '$CI_PIPELINE_SOURCE == \"merge_request_event\"'",
            "  script:",
        ]
    )
    for _label, command in _ordered_steps(commands):
        lines.append(f"    - {json.dumps(command)}")
    return "\n".join(lines) + "\n"


def _content_is_safe(content: str, root: Path) -> bool:
    if detection_module._ABSOLUTE_PATH.search(content):
        return False
    if detection_module._SECRET_LIKE.search(content):
        return False
    candidates = {str(root)}
    try:
        candidates.add(str(root.resolve()))
    except OSError:
        pass
    try:
        candidates.add(str(Path.home()))
    except (OSError, RuntimeError):
        pass
    return not any(
        candidate and len(candidate) > 1 and candidate in content
        for candidate in candidates
    )


def _candidate(
    *,
    identifier: str,
    path: str,
    content: str,
    prerequisites: tuple[str, ...],
    write_supported: bool,
) -> dict[str, Any]:
    return {
        "id": identifier,
        "path": path,
        "content": content,
        "prerequisites": list(prerequisites),
        "requires": list(_REQUIRES),
        "write_supported": write_supported,
    }


def _no_test_reason() -> str:
    return (
        "no test command detected; candidate unavailable because "
        "change-harness does not invent a test command. R0/shadow setup is "
        "allowed; R2 is not ready until a test command exists."
    )


def _document(
    *,
    platform: str,
    status: str,
    existing_checks: list[str],
    candidate: dict[str, Any] | None,
    actions: list[dict[str, Any]],
    reason: str | None,
) -> dict[str, Any]:
    return {
        "schema": CI_GUIDANCE_SCHEMA,
        "platform": platform,
        "status": status,
        "existing_checks": existing_checks,
        "candidate": candidate,
        "actions": actions,
        "reason": reason,
    }


def build_ci_guidance(
    context: UiContext, entry: RepoEntry | None = None
) -> dict[str, Any]:
    """Build read-only CI guidance for one consumer repository."""

    root = Path(entry.path) if entry is not None else Path(context.root)
    platform = _resolve_platform(context, root)
    existing_present, existing_checks = _existing_ci(context, root)
    if existing_present:
        return _document(
            platform=platform,
            status="existing",
            existing_checks=existing_checks,
            candidate=None,
            actions=[
                _action(
                    "later",
                    "Keep existing CI checks; no workflow generation needed",
                )
            ],
            reason=None,
        )

    language, verification = _verification(context, root)
    commands = _commands(verification)
    test_command = commands.get("test")
    no_test_reason = _no_test_reason()
    no_test_later = "Continue later in R0/shadow; R2 is not ready without tests"

    if platform == "github":
        if test_command is None:
            return _document(
                platform=platform,
                status="missing",
                existing_checks=[],
                candidate=None,
                actions=[_bind_action(), _later_action(no_test_later)],
                reason=no_test_reason,
            )
        versions = _python_versions(verification)
        content = _github_content(
            language=language,
            versions=versions,
            commands=commands,
            branch=_default_branch(context),
        )
        if not _content_is_safe(content, root):
            reason = (
                "candidate workflow failed safety screening and was withheld; "
                "no unsafe verification workflow is returned."
            )
            return _document(
                platform=platform,
                status="missing",
                existing_checks=[],
                candidate=None,
                actions=[_bind_action(), _later_action()],
                reason=reason,
            )
        candidate = _candidate(
            identifier="github-verify",
            path=".github/workflows/change-harness-verify.yml",
            content=content,
            prerequisites=_GITHUB_PREREQUISITES,
            write_supported=True,
        )
        return _document(
            platform=platform,
            status="missing",
            existing_checks=[],
            candidate=candidate,
            actions=[
                _action("generate_ci", "Generate the candidate verification workflow"),
                _bind_action(),
                _later_action(),
            ],
            reason=None,
        )

    if platform == "gitlab":
        if test_command is None:
            return _document(
                platform=platform,
                status="missing",
                existing_checks=[],
                candidate=None,
                actions=[_bind_action(), _later_action(no_test_later)],
                reason=no_test_reason,
            )
        versions = _python_versions(verification)
        content = _gitlab_content(
            language=language,
            versions=versions,
            commands=commands,
        )
        if not _content_is_safe(content, root):
            reason = (
                "candidate pipeline failed safety screening and was withheld; "
                "no unsafe verification pipeline is returned."
            )
            return _document(
                platform=platform,
                status="missing",
                existing_checks=[],
                candidate=None,
                actions=[_bind_action(), _later_action()],
                reason=reason,
            )
        candidate = _candidate(
            identifier="gitlab-ci",
            path=".gitlab-ci.yml",
            content=content,
            prerequisites=_GITLAB_PREREQUISITES,
            write_supported=False,
        )
        return _document(
            platform=platform,
            status="missing",
            existing_checks=[],
            candidate=candidate,
            actions=[
                _action("generate_ci", "Generate the manual .gitlab-ci.yml candidate"),
                _bind_action(),
                _later_action(),
            ],
            reason=None,
        )

    if platform == "gerrit":
        reason = (
            "Gerrit is unsupported for generated default CI; bind an external "
            "CI system (for example Jenkins or Zuul), run the read-only "
            "gerrit preflight to confirm a Checks or Verified submit "
            "requirement, and publish change-harness/verdict from that CI. "
            "No fake default workflow is generated."
        )
        if test_command is None:
            reason = f"{reason} {no_test_reason}"
        return _document(
            platform=platform,
            status="unsupported",
            existing_checks=[],
            candidate=None,
            actions=[_bind_action(), _later_action()],
            reason=reason,
        )

    reason = (
        "无法从仓库 remote 或配置确定托管平台，因此未生成默认 CI；请改为绑定外部 CI 系统。"
    )
    if test_command is None:
        reason = f"{reason} {no_test_reason}"
    return _document(
        platform="unknown",
        status="unsupported",
        existing_checks=[],
        candidate=None,
        actions=[_bind_action(), _later_action()],
        reason=reason,
    )


__all__ = [
    "CI_GUIDANCE_SCHEMA",
    "PLATFORMS",
    "STATUSES",
    "build_ci_guidance",
]
