"""One-click consumer bootstrap for Change Harness.

The bootstrap is intentionally narrow. It detects the consumer's toolchain,
writes thin reusable-workflow callers, records onboarding intent in
``change-harness.yaml``, scaffolds a verification profile when none exists, and
proposes ownership candidates. It never copies gate logic, never reads or writes
key material, never calls GitHub, and never changes repository settings.

Run it from the consumer repository root::

    python3 scripts/consumer_init.py --dry-run
    python3 scripts/consumer_init.py

``--repo`` is inferred from the git remote when omitted. ``--author`` is
optional; when omitted the PR principal is the author at runtime. ``--ref``
pins the reusable-workflow callers to an audited commit SHA or ref; when
omitted it reuses ``change-harness.yaml``, then the source checkout HEAD, then
``main``. Use ``--dry-run`` to print the plan without writing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

SCHEMA_CONFIG = "change-harness/consumer/v0.1"
SCHEMA_PROFILE = "change-harness/verification-profile/v0.1"
SCHEMA_OWNERSHIP = "change-harness/ownership-candidates/v0.1"
# The two root layouts (ADR 0032). ``layout`` names which root/ files a tree
# carries; it is orthogonal to ``mode`` (shadow|enforce), which only decides
# whether the gate blocks. Lightweight is the default because bootstrap has
# always told a fresh shadow adopter to scaffold the lightweight layout.
LAYOUTS = ("full", "lightweight")
DEFAULT_LAYOUT = "lightweight"
UPSTREAM_REPO = "Agentic-Harness-Stack/change-harness"


def _distribution_repo(args: argparse.Namespace) -> str:
    return getattr(args, "distribution_repo", None) or UPSTREAM_REPO


def _distribution_ref(args: argparse.Namespace) -> str:
    return getattr(args, "distribution_ref", None) or args.ref


def _mechanism_secret_lines(args: argparse.Namespace) -> list[str]:
    """The private-source token is not part of the public Action path."""

    if getattr(args, "public_action", False):
        return []
    return [
        "    secrets:",
        "      mechanism_token: ${{ secrets.MECHANISM_TOKEN }}",
    ]
_ENFORCE_SECRET_NAMES = (
    "CHANGE_HARNESS_APP_ID",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_INSTALLATION_ID",
    "CHANGE_HARNESS_MERGER_APP_ID",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
    "CHANGE_HARNESS_EVIDENCE_KEY",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD",
    "CHANGE_HARNESS_PERMIT_KEY",
    "CHANGE_HARNESS_PERMIT_PASSWORD",
)


def _enforce_secret_lines(args: argparse.Namespace) -> list[str]:
    """Explicit secret contract for enforce calls; ``secrets: inherit`` is forbidden."""

    lines = ["    secrets:"]
    if not getattr(args, "public_action", False):
        lines.append("      mechanism_token: ${{ secrets.MECHANISM_TOKEN }}")
    for name in _ENFORCE_SECRET_NAMES:
        lines.append(f"      {name}: ${{{{ secrets.{name} }}}}")
    return lines


def _workflow_input_value(text: str, name: str) -> str:
    match = re.search(rf"^\s*{re.escape(name)}:\s*([^\s#]+)\s*$", text, re.MULTILINE)
    if match is None:
        return ""
    value = match.group(1).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value


PIN_PLACEHOLDER = "REPLACE_WITH_PINNED_COMMIT_SHA"
DEFAULT_HARNESS_REF = "main"
REF_ENV = "CHANGE_HARNESS_REF"
DEFAULT_PROFILE = "profiles/change-harness.json"
# The approval builder reads a risk policy, not the verification profile:
# they answer different questions and use different schemas. A consumer that
# has one but not the other cannot produce a C0 approval at all.
POLICY_OVERLAY_FILE = "policies/consumer.policy.json"
# Used only by a --dry-run whose repo could not be inferred: the preview must
# still render the same file set, so the slug-shaped name is visible as a
# placeholder rather than guessed.
REPO_SLUG_PLACEHOLDER = "<repo-name>"
CONFIG_FILE = "change-harness.yaml"
OWNERSHIP_FILE = "change-harness.ownership.yaml"
PR_WORKFLOW = ".github/workflows/change-harness-pr.yml"
WORKFLOW_TEMPLATE_VERSION = "2027-01-01.1"
VERDICT_WORKFLOW = ".github/workflows/change-harness-verdict.yml"
CODEOWNERS_CANDIDATE = ".github/CODEOWNERS"
DEPENDABOT_FILE = ".github/dependabot.yml"
PR_TEMPLATE_FILE = ".github/PULL_REQUEST_TEMPLATE.md"
ISSUE_TEMPLATE_DIR = ".github/ISSUE_TEMPLATE"

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SELF_HOSTED_RE = re.compile(r"^self-hosted:[^\s,]+$")
MAKE_TARGET_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:(?!=)")
YAML_SAFE_RE = re.compile(r"^[A-Za-z0-9_./:@+-]+$")
YAML_RESERVED = {"true", "false", "null", "yes", "no", "on", "off", "~"}

PYTHON_MARKERS = ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile")
MAKE_FILES = ("GNUmakefile", "makefile", "Makefile")
# Optional extras that wire external framework/runtime integrations. Their
# tests are written to skip when the integration is absent, so the default
# trusted environment does not install them; an explicit --python-extras
# overrides this.
INTEGRATION_EXTRAS = frozenset({"adapters", "adapter", "integrations", "integration"})
TRUTH_PATHS = (
    "root",
    "spec",
    "policies",
    ".github",
    "docs/adr",
    "docs/process",
    "docs/reviews",
    "docs/status.md",
    "docs/program-status.md",
    "docs/PROJECT-PANORAMA.md",
    "docs/roadmap.md",
    "MAINTAINERS.md",
    "GOVERNANCE.md",
    "SECURITY.md",
    "CONTRIBUTING.md",
    "README.md",
    "CHANGELOG.md",
    "Makefile",
    "pyproject.toml",
)
ROOT_OWNED_PATHS = {"root", ".github", "spec", "policies", "Makefile", "pyproject.toml"}
GENERATED_CODEOWNERS_MARKER = "# Generated ownership candidates by change-harness consumer_init.py."
GENERATED_WORKFLOWS = {"change-harness-pr.yml", "change-harness-verdict.yml"}
HARNESS_REPO_ROOT = Path(__file__).resolve().parents[1]
# The shipped root templates a consumer copies from. Kept as an explicit path
# so the bootstrap next-steps can print a command the operator can run as-is
# instead of saying "the templates exist somewhere".
ROOT_TEMPLATE_DIR = HARNESS_REPO_ROOT / "root"
ROOT_SCAFFOLD_SCRIPT = "scripts/init_consumer_root.py"
# Directory names probed for "this is ignored, do not sweep it for sources".
IGNORED_PROBE_NAMES = (".venv", "venv", "env")
# Exit statuses ``git check-ignore --stdin`` may legitimately return.
CHECK_IGNORE_OK_CODES = (0, 1)
# Optional-dependency extra names arrive from a consumer's pyproject.toml / the
# --python-extras flag and are embedded in generated workflow inputs: accept only
# plain names (letters, digits, ``_``, ``-``, ``.`` plus an optional ``/`` path
# form that pip also allows).
PYTHON_EXTRA_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)?$")
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")


class BootstrapError(Exception):
    """A refusal that must not write any file."""


@dataclass
class Detection:
    languages: tuple[str, ...]
    tools: dict[str, bool]
    package_managers: tuple[str, ...]
    make_targets: tuple[str, ...]
    github: bool
    workflows: tuple[str, ...]
    codeowners: str | None
    truth_paths: tuple[str, ...]
    source_paths: tuple[str, ...]
    test_paths: tuple[str, ...]
    python_extras: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "languages": list(self.languages),
            "tools": dict(self.tools),
            "package_managers": list(self.package_managers),
            "make_targets": list(self.make_targets),
            "github": self.github,
            "workflows": list(self.workflows),
            "codeowners": self.codeowners,
            "truth_paths": list(self.truth_paths),
            "source_paths": list(self.source_paths),
            "test_paths": list(self.test_paths),
            "python_extras": list(self.python_extras),
        }


GITHUB_REMOTE_RE = re.compile(
    r"^(?:https?://(?:[^@/]+@)?github\.com/"
    r"|ssh://(?:[^@/]+@)?github\.com/"
    r"|git@github\.com:)"
    r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$"
)


def parse_github_remote(url: str) -> str | None:
    """Return owner/name for a github.com HTTPS, ssh://, or scp-like URL."""
    value = url.strip().rstrip("/")
    if value.endswith(".git"):
        value = value[:-4]
    match = GITHUB_REMOTE_RE.fullmatch(value)
    if match is None:
        return None
    owner, name = match.groups()
    return f"{owner}/{name}"


def _redact_url(url: str) -> str:
    return re.sub(r"^(https?://)[^/@]+@", r"\1<redacted>@", url)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise BootstrapError(
            "cannot infer --repo: git is not available; pass --repo owner/name"
        ) from exc


def _git_remotes(root: Path) -> list[str]:
    result = _git(root, "remote")
    if result.returncode != 0:
        raise BootstrapError(
            "cannot infer --repo: not a git repository; pass --repo owner/name"
        )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _git_remote_url(root: Path, name: str) -> str:
    result = _git(root, "remote", "get-url", name)
    if result.returncode != 0 or not result.stdout.strip():
        raise BootstrapError(f"cannot infer --repo: could not read git remote {name!r}")
    return result.stdout.strip()


def infer_repo(root: Path) -> str:
    """Infer owner/name from git remotes without touching the network."""
    remotes = _git_remotes(root)
    if not remotes:
        raise BootstrapError("cannot infer --repo: no git remote; pass --repo owner/name")
    if "origin" in remotes:
        url = _git_remote_url(root, "origin")
        repo = parse_github_remote(url)
        if repo is None:
            raise BootstrapError(
                "cannot infer --repo: origin is not a GitHub URL "
                f"({_redact_url(url)}); pass --repo owner/name"
            )
        return repo
    if len(remotes) == 1:
        name = remotes[0]
        url = _git_remote_url(root, name)
        repo = parse_github_remote(url)
        if repo is None:
            raise BootstrapError(
                f"cannot infer --repo: remote {name!r} is not a GitHub URL "
                f"({_redact_url(url)}); pass --repo owner/name"
            )
        return repo
    raise BootstrapError(
        "cannot infer --repo: multiple git remotes and no origin; pass --repo owner/name"
    )


def _unquote(text: str) -> str:
    value = text.strip()
    if not value:
        return value
    if value.startswith('"') and value.endswith('"'):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    return value


ABBREVIATED_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,39}$")


def _is_valid_ref(value: str) -> bool:
    if not value or value == PIN_PLACEHOLDER:
        return False
    if value.startswith("/") or value.endswith("/") or ".." in value:
        return False
    if ABBREVIATED_SHA_RE.fullmatch(value):
        return False
    return REF_RE.fullmatch(value) is not None


def _is_immutable_ref(value: str) -> bool:
    return COMMIT_SHA_RE.fullmatch(value) is not None


def _existing_ref(root: Path) -> str | None:
    text = _read_text(root / CONFIG_FILE)
    in_reuse = False
    reuse_indent = 0
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if stripped == "reuse:":
            in_reuse = True
            reuse_indent = indent
            continue
        if not in_reuse:
            continue
        if indent <= reuse_indent:
            in_reuse = False
            continue
        if stripped.startswith("ref:"):
            value = _unquote(stripped.split(":", 1)[1])
            if _is_valid_ref(value):
                return value
    return None


def _source_head_ref() -> str | None:
    if not (HARNESS_REPO_ROOT / "src" / "change_harness" / "cli" / "__init__.py").is_file():
        return None
    try:
        result = _git(HARNESS_REPO_ROOT, "rev-parse", "HEAD")
    except BootstrapError:
        return None
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value if _is_immutable_ref(value) else None


def _resolve_ref(root: Path, value: str | None) -> tuple[str, str]:
    if value is not None:
        ref = value.strip()
        if ABBREVIATED_SHA_RE.fullmatch(ref):
            raise BootstrapError(
                f"--ref short commit prefix {ref!r} is not allowed; pass the full 40-hex commit SHA"
            )
        if not _is_valid_ref(ref):
            raise BootstrapError(
                "--ref must be a Git commit SHA or ref name, not a placeholder"
            )
        return ref, "flag"
    existing = _existing_ref(root)
    if existing is not None:
        return existing, "config"
    env = os.environ.get(REF_ENV, "").strip()
    if env:
        if ABBREVIATED_SHA_RE.fullmatch(env):
            raise BootstrapError(
                f"{REF_ENV} short commit prefix {env!r} is not allowed; pass the full 40-hex commit SHA"
            )
        if not _is_valid_ref(env):
            raise BootstrapError(
                f"{REF_ENV} must be a Git commit SHA or ref name, not a placeholder"
            )
        return env, "env"
    head = _source_head_ref()
    if head is not None:
        return head, "source"
    return DEFAULT_HARNESS_REF, "default"


def _runner_labels(value: str) -> list[str]:
    if value == "github-hosted":
        return ["ubuntu-latest"]
    if value.startswith("self-hosted:"):
        return ["self-hosted", value.split(":", 1)[1]]
    return [value]


def _runner_input_from_labels(labels: Sequence[str]) -> str:
    # Single-quoted YAML scalar: double any apostrophe the JSON text carries so
    # a self-hosted label cannot terminate the scalar early.
    encoded = json.dumps(list(labels)).replace("'", "''")
    return "'" + encoded + "'"


def _runner_input(value: str) -> str:
    return _runner_input_from_labels(_runner_labels(value))


def _strip_yaml_comment(value: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    i = 0
    while i < len(value):
        ch = value[i]
        if in_double:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_double = False
        elif in_single:
            if ch == "'":
                if i + 1 < len(value) and value[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
        elif ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "#" and (i == 0 or value[i - 1].isspace()):
            return value[:i].rstrip()
        i += 1
    return value.rstrip()


def _parse_runner_scalar(raw: str) -> list[str] | None:
    text = _strip_yaml_comment(raw).strip()
    if not text:
        return None
    if text.startswith("'") and text.endswith("'") and len(text) >= 2:
        inner = text[1:-1].replace("''", "'")
    elif text.startswith('"') and text.endswith('"') and len(text) >= 2:
        try:
            inner = json.loads(text)
        except ValueError:
            return None
    else:
        inner = text
    try:
        labels = json.loads(inner)
    except ValueError:
        return None
    if isinstance(labels, list) and labels and all(isinstance(item, str) and item for item in labels):
        return labels
    return None


def _runner_value_from_labels(labels: Sequence[str] | None) -> str:
    if not labels:
        return ""
    if list(labels) == ["ubuntu-latest"]:
        return "github-hosted"
    if len(labels) == 2 and labels[0] == "self-hosted":
        return "self-hosted:" + labels[1]
    return json.dumps(list(labels))


def _parse_caller_jobs(text: str) -> dict[str, dict[str, str]]:
    jobs: dict[str, dict[str, str]] = {}
    in_jobs = False
    current: str | None = None
    in_with = False
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = _strip_yaml_comment(raw).strip()
        if not stripped:
            continue
        if not in_jobs:
            if indent == 0 and stripped == "jobs:":
                in_jobs = True
            continue
        if indent == 0:
            break
        if indent == 2 and stripped.endswith(":") and not stripped.startswith("-"):
            current = stripped[:-1].strip()
            jobs[current] = {}
            in_with = False
            continue
        if current is None:
            continue
        if indent == 4:
            in_with = stripped == "with:"
            continue
        if in_with and indent == 6 and ":" in stripped:
            key, value = stripped.split(":", 1)
            key = key.strip()
            if key and not key.startswith("#"):
                jobs[current][key] = value.strip()
    return jobs


def _job_runner_labels(
    job: dict[str, str] | None,
    key: str,
    *,
    strict: bool,
    job_name: str = "change-harness-enforce",
) -> list[str] | None:
    if not isinstance(job, dict) or key not in job:
        return None
    raw = job[key]
    value = _strip_yaml_comment(raw).strip()
    if not value or value in ("''", '""'):
        return None
    labels = _parse_runner_scalar(value)
    if labels:
        return labels
    if strict:
        raise BootstrapError(
            f"the existing {job_name} job has an invalid {key} selector; "
            "fix it or pass --trusted-runner same/--trusted-runner ... to replace it"
        )
    return None


def _existing_caller_jobs(root: Path) -> dict[str, dict[str, str]]:
    return _parse_caller_jobs(_read_text(root / VERDICT_WORKFLOW))


def _existing_trusted_runner(root: Path, *, strict: bool = True) -> list[str] | None:
    jobs = _existing_caller_jobs(root)
    return _job_runner_labels(
        jobs.get("change-harness-enforce"), "trusted_runner", strict=strict
    )


def _existing_upload_selection(
    root: Path, *, strict: bool
) -> tuple[list[str] | None, list[str] | None]:
    jobs = _existing_caller_jobs(root)
    upload = jobs.get("root-approval-upload")
    if not isinstance(upload, dict):
        return None, None
    return (
        _job_runner_labels(upload, "runner", strict=strict, job_name="root-approval-upload"),
        _job_runner_labels(
            upload, "trusted_runner", strict=strict, job_name="root-approval-upload"
        ),
    )


def _resolve_trusted_runner(root: Path, raw: Any) -> list[str] | None:
    if raw is None:
        return _existing_trusted_runner(root, strict=True)
    value = str(raw).strip()
    if not value:
        raise BootstrapError(
            "--trusted-runner must not be empty; pass --trusted-runner same to "
            "explicitly fall back to --runner"
        )
    if value == "same":
        return None
    if value == "github-hosted":
        return ["ubuntu-latest"]
    if SELF_HOSTED_RE.fullmatch(value):
        return ["self-hosted", value.split(":", 1)[1]]
    raise BootstrapError(
        "--trusted-runner must be github-hosted, self-hosted:LABEL, or same"
    )


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return ""


def _first_existing(root: Path, names: Sequence[str]) -> Path | None:
    for name in names:
        candidate = root / name
        if candidate.is_file():
            return candidate
    return None


def _gitignored_top_level(root: Path) -> frozenset[str]:
    """Top-level directories a repository does not track.

    Probed only through ``git check-ignore``. Two empty-set cases are not
    errors: git is missing/not a repository, or nothing probed matched -- there
    is then nothing to skip, so detection degrades to scanning everything rather
    than silently dropping real source. Any other git failure raises, because a
    syntactic mistake in this probe (it shipped with ``-z`` and no ``--stdin``,
    which exits 128 and produced an empty set forever) must never look like
    "nothing is ignored". Virtualenv contents are the usual way a
    ``*.py`` sweep finds hundreds of unrelated files, so they must be excluded
    before a repository is judged to be a Python project.
    """
    # ``-z`` is only valid together with ``--stdin``; passing paths as arguments
    # made git exit 128 ("fatal: -z only makes sense with --stdin") and the empty
    # stdout was read as "nothing is ignored". Both the argument list and the
    # return code are now checked: a non-zero exit raises instead of degrading to
    # the empty set, so a broken probe can never silently sweep .venv again.
    try:
        completed = subprocess.run(
            ["git", "check-ignore", "--no-index", "-z", "--stdin"],
            cwd=root,
            input="\0".join(IGNORED_PROBE_NAMES) + "\0",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BootstrapError(
            f"git check-ignore probe failed in {root}: {exc}"
        ) from exc
    # check-ignore: 0 = at least one path matched, 1 = none matched, other = error.
    # 128 is git's "not a git repository": the consumer has not run ``git init``
    # yet, so there is no ignore state to read and the probe is genuinely empty.
    # Any other status is a broken invocation and fails loudly -- silently
    # returning the empty set is how the ``-z`` misuse went unnoticed.
    if completed.returncode == 128:
        return frozenset()
    if completed.returncode not in CHECK_IGNORE_OK_CODES:
        detail = (completed.stderr or "").strip()[:200]
        raise BootstrapError(
            f"git check-ignore exited {completed.returncode} in {root}: {detail}"
        )
    ignored: set[str] = set()
    for item in completed.stdout.split("\0"):
        # ``removeprefix``, not ``lstrip``: lstrip("./") strips a character set,
        # so "./.venv" lost its leading dot and became "venv" -- the probe then
        # never matched the very directory it was run to find.
        name = _strip_rel_prefix(item)
        if name:
            ignored.add(name)
    return frozenset(ignored)


def _strip_rel_prefix(raw: str) -> str:
    """Normalize one ``git check-ignore`` output path to its relative name.

    ``removeprefix``/``removesuffix`` instead of ``strip("/")``: the latter
    removes repeatable characters from both ends, so ``"/src/"`` and ``"src"``
    stay distinct names only by accident. A checker for ".venv" must never lose
    the leading dot.
    """
    name = raw.strip()
    while name.startswith("./"):
        name = name.removeprefix("./")
    return name.removesuffix("/")


def _root_python_files(root: Path) -> list[str]:
    """Python modules at the repository top level.

    Only ``root/*.py`` files are considered, so a file directly in the root is
    never inside an ignored directory. The filter is kept for callers that grow
    this sweep, but detection no longer depends on it (``path.parent.name`` for
    ``<root>/x.py`` is the root's own name and can never equal an entry of
    ``ignored`` -- the old condition was dead code).
    """""
    ignored = _gitignored_top_level(root)
    try:
        files = sorted(root.glob("*.py"))
    except OSError:
        return []
    return [
        path.relative_to(root).as_posix()
        for path in files
        if path.is_file() and path.parent.name not in ignored
    ]


def _has_python(root: Path) -> bool:
    if any((root / marker).is_file() for marker in PYTHON_MARKERS):
        return True
    # A single top-level module (``hello.py``) is a Python project too. Before
    # this, only ``src/``, ``tests/`` and ``packages/`` were swept, so a fresh
    # repository whose whole program is one ``.py`` file was detected as
    # "no languages" and every profile command became a placeholder.
    #
    # Not a recursive sweep: the old ``rglob`` walked the whole checkout
    # (including a local ``.venv``) on every call. A project whose sources sit
    # under ``src/package/`` is already recognised by its pyproject.toml marker.
    return bool(_root_python_files(root))


def _has_node(root: Path) -> bool:
    candidates = [root / "package.json", *root.glob("packages/*/package.json")]
    return any(path.is_file() for path in candidates)


def _has_go(root: Path) -> bool:
    candidates = [root / "go.mod", *root.glob("packages/*/go.mod")]
    return any(path.is_file() for path in candidates)


def _detect_make_targets(root: Path) -> tuple[str, ...]:
    makefile = _first_existing(root, MAKE_FILES)
    if makefile is None:
        return ()
    targets: list[str] = []
    for line in _read_text(makefile).splitlines():
        if not line or line[0].isspace() or line.lstrip().startswith("#"):
            continue
        match = MAKE_TARGET_RE.match(line)
        if match:
            targets.append(match.group(1))
    return tuple(dict.fromkeys(targets))


def _top_level_package(raw: str) -> str | None:
    """Normalize a declared package name/path to its top-level directory."""
    cleaned = _strip_rel_prefix(str(raw).replace("\\", "/"))
    if not cleaned:
        return None
    top = cleaned.split("/", 1)[0].split(".", 1)[0]
    if not top or not top.isidentifier():
        return None
    return top


def _pyproject_source_paths(root: Path) -> list[str]:
    """Read declared package directories from pyproject.toml, when available."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return []
    try:
        import tomllib

        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []

    tool = data.get("tool", {})
    wheel = (
        tool.get("hatch", {})
        .get("build", {})
        .get("targets", {})
        .get("wheel", {})
    )
    declared: list[str] = []

    def remember(values: Any) -> None:
        for value in values or []:
            if isinstance(value, str):
                top = _top_level_package(value)
                if top is not None and top not in declared:
                    declared.append(top)

    remember(wheel.get("packages"))
    remember(wheel.get("only-include"))
    remember(tool.get("setuptools", {}).get("packages"))
    for item in tool.get("poetry", {}).get("packages", []) or []:
        if isinstance(item, dict):
            remember([item.get("include")])
    return declared


def _flat_package_paths(root: Path) -> list[str]:
    """Find top-level import packages when no other source layout is declared."""
    found: list[str] = []
    for child in sorted(root.iterdir()):
        if (
            child.is_dir()
            and child.name.isidentifier()
            and child.name not in ("tests", "test")
            and (child / "__init__.py").is_file()
        ):
            found.append(child.name)
    return found


def _optional_python_extras(root: Path) -> tuple[str, ...]:
    """List optional-dependency extra names declared in pyproject.toml."""
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return ()
    try:
        import tomllib

        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return ()
    optional = data.get("project", {}).get("optional-dependencies", {})
    if not isinstance(optional, dict):
        return ()
    # Package extras come from the consumer's own pyproject.toml and are echoed
    # into generated workflow inputs, so only plain identifier-shaped names are
    # accepted -- the same filter as the --python-extras flag.
    return tuple(
        sorted(
            name
            for name in optional
            if isinstance(name, str) and PYTHON_EXTRA_NAME_RE.fullmatch(name)
        )
    )


def _is_python_extra_name(name: str) -> bool:
    """Whether ``name`` is a dependency-extra name safe to emit verbatim."""
    return bool(PYTHON_EXTRA_NAME_RE.fullmatch(name or ""))


def _resolve_python_extras(raw: str, available: tuple[str, ...]) -> tuple[str, ...]:
    """Resolve the extras to install; auto omits external integration extras."""
    value = (raw or "").strip()
    if not value or value.lower() == "auto":
        return tuple(name for name in available if name not in INTEGRATION_EXTRAS)
    selected: list[str] = []
    for item in value.split(","):
        name = item.strip()
        if not name:
            continue
        if not _is_python_extra_name(name):
            raise BootstrapError(f"invalid python extra name: {name!r}")
        if name not in available:
            raise BootstrapError(
                f"python extra {name!r} is not declared in pyproject optional-dependencies"
            )
        if name not in selected:
            selected.append(name)
    return tuple(selected)


def _detect_paths(root: Path) -> tuple[tuple[str, ...], tuple[str, ...]]:
    source: list[str] = []
    tests: list[str] = []
    for path in _pyproject_source_paths(root):
        if path not in source:
            source.append(path)
    patterns = (
        ("packages/*/src", source),
        ("packages/*/tests", tests),
        ("packages/*/test", tests),
        ("src", source),
        ("tests", tests),
        ("test", tests),
        ("lib", source),
        ("cmd", source),
        ("pkg", source),
    )
    for pattern, bucket in patterns:
        for path in sorted(root.glob(pattern)):
            if path.is_dir():
                relative = path.relative_to(root).as_posix()
                if relative not in bucket:
                    bucket.append(relative)
    if not source:
        for path in _flat_package_paths(root):
            if path not in source:
                source.append(path)
    if not source and _root_python_files(root):
        # A single-module project has no package directory; its source is the
        # repository root. "defaults to src" already covered the consumers of
        # an empty source list, so declaring "." keeps the rendered workflows
        # and ownership candidates accurate instead of pointing at src/.
        source.append(".")
    return tuple(sorted(source)), tuple(sorted(tests))


def _detect_truth_paths(
    root: Path,
    github: bool,
    planned: Sequence[str] | None = None,
) -> tuple[str, ...]:
    """Truth paths for the tree this run is about to produce.

    A path counts as present when it already exists on disk *or* when this run is
    planning to write something under it. Reading only the disk made the output
    depend on whether bootstrap had been run before: the second run saw the
    `policies/` directory the first run created and added it to `truth_paths`, so
    `change-harness.yaml` no longer matched and was reported as skipped.
    """

    planned_dirs = {entry.split("/", 1)[0] for entry in planned or ()}
    planned_rel = set(planned or ())

    def planned_has(path: str) -> bool:
        if path in planned_rel or path in planned_dirs:
            return True
        prefix = path.rstrip("/") + "/"
        return any(entry.startswith(prefix) for entry in planned_rel)

    paths = []
    for path in TRUTH_PATHS:
        if path == ".github":
            if github:
                paths.append(path)
        elif (root / path).exists() or planned_has(path):
            paths.append(path)
    return tuple(paths)


def _detect_codeowners(root: Path) -> str | None:
    for name in (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS"):
        candidate = root / name
        if candidate.is_file():
            if name == CODEOWNERS_CANDIDATE and _read_text(candidate).startswith(
                GENERATED_CODEOWNERS_MARKER
            ):
                continue
            return name
    return None


def _github_has_custom_content(root: Path) -> bool:
    github = root / ".github"
    if not github.is_dir():
        return False
    for path in github.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if path.name in GENERATED_WORKFLOWS:
            continue
        if relative == CODEOWNERS_CANDIDATE and _read_text(path).startswith(
            GENERATED_CODEOWNERS_MARKER
        ):
            continue
        return True
    return False


def _detect_workflows(root: Path) -> tuple[str, ...]:
    workflow_dir = root / ".github" / "workflows"
    if not workflow_dir.is_dir():
        return ()
    names = [
        path.name
        for path in workflow_dir.iterdir()
        if path.is_file()
        and path.suffix in {".yml", ".yaml"}
        and path.name not in GENERATED_WORKFLOWS
    ]
    return tuple(sorted(names))


def _detect_package_managers(
    root: Path, python: bool, node: bool, go: bool
) -> tuple[bool, tuple[str, ...]]:
    pyproject = root / "pyproject.toml"
    pyproject_text = _read_text(pyproject) if pyproject.is_file() else ""
    uv = (root / "uv.lock").is_file() or "[tool.uv" in pyproject_text
    managers: list[str] = []
    if uv:
        managers.append("uv")
    elif python:
        managers.append("pip")
    if node:
        if (root / "pnpm-lock.yaml").is_file():
            managers.append("pnpm")
        elif (root / "yarn.lock").is_file():
            managers.append("yarn")
        else:
            managers.append("npm")
    if go:
        managers.append("go")
    return uv, tuple(managers)


def detect_repository(
    root: Path, planned: Sequence[str] | None = None
) -> Detection:
    """Detect toolchains, make targets, ownership candidates and source paths.

    ``planned`` is the set of paths this run intends to write. Detection uses it
    so the output describes the tree being produced rather than the tree that
    happens to exist, which is what made a second bootstrap disagree with the
    first.
    """
    python = _has_python(root)
    node = _has_node(root)
    go = _has_go(root)
    makefile = _first_existing(root, MAKE_FILES) is not None
    make_targets = _detect_make_targets(root)
    uv, managers = _detect_package_managers(root, python, node, go)
    languages = tuple(
        name
        for name, present in (("python", python), ("node", node), ("go", go))
        if present
    )
    source_paths, test_paths = _detect_paths(root)
    available_extras = _optional_python_extras(root)
    python_extras = _resolve_python_extras("auto", available_extras)
    workflows = _detect_workflows(root)
    github = bool(workflows) or _github_has_custom_content(root)
    return Detection(
        languages=languages,
        tools={"python": python, "uv": uv, "node": node, "go": go, "make": makefile},
        package_managers=managers,
        make_targets=make_targets,
        github=github,
        workflows=workflows,
        codeowners=_detect_codeowners(root),
        truth_paths=_detect_truth_paths(root, github, planned),
        source_paths=source_paths,
        test_paths=test_paths,
        python_extras=python_extras,
    )


def _make_command(targets: Sequence[str], names: Sequence[str]) -> str | None:
    for name in names:
        if name in targets:
            return f"make {name}"
    return None


def _uv_build_command(root: Path) -> str:
    pyproject = root / "pyproject.toml"
    text = _read_text(pyproject) if pyproject.is_file() else ""
    if "[tool.uv.workspace]" in text or any((root / "packages").glob("*/pyproject.toml")):
        return "uv build --all-packages"
    return "uv build"


def _python_invocation() -> str:
    """Name an interpreter that exists here, or the most portable fallback.

    The commands this module prints are run by the consumer on the consumer's
    machine, so the choice has to reflect that machine rather than the one that
    generated the text. `python` is right on Windows and absent on a clean Linux
    install (measured: exit 127, ``/bin/sh: python: command not found``); `python3`
    is the reverse. Earlier revisions picked `python` and reasoned only about the
    Windows case, which is how five consumer tests passed on Windows and failed on
    Linux.

    The Windows store stub is skipped: it exists on PATH and does nothing useful.
    """

    for candidate in ("python3", "python"):
        found = shutil.which(candidate)
        if not found:
            continue
        if "windowsapps" in found.replace("\\", "/").lower():
            continue
        return candidate
    return "python"


def _static_command(root: Path, detection: Detection) -> str:
    command = _make_command(detection.make_targets, ("lint", "type", "check", "static"))
    if command:
        return command
    target = "src" if (root / "src").is_dir() else "."
    if detection.tools["uv"] and detection.tools["python"]:
        return f"uv run {_python_invocation()} -m compileall -q {target}"
    if detection.tools["python"]:
        return f"{_python_invocation()} -m compileall -q {target}"
    if detection.tools["node"]:
        return "npm run lint --if-present"
    if detection.tools["go"]:
        return "go vet ./..."
    return "REPLACE_WITH_STATIC_COMMAND"


def _build_command(root: Path, detection: Detection) -> str | None:
    command = _make_command(detection.make_targets, ("build", "compile", "dist"))
    if command:
        return command
    if detection.tools["uv"]:
        return _uv_build_command(root)
    if detection.tools["node"]:
        return "npm run build --if-present"
    if detection.tools["go"]:
        return "go build ./..."
    return None


_RECIPE_INTERPRETER = re.compile(r"\b(python3(?:\.\d+)?|python)\b")


def _recipe_interpreter_missing(root: Path, target: str) -> str | None:
    """Name the interpreter a Makefile recipe needs but this host lacks.

    ``_make_command`` only proves a target *name* exists.  A Makefile can define
    ``test:`` and still be impossible to run here -- the common case is a recipe
    that calls ``python3`` on a Windows host where only ``python`` exists, which
    surfaces as ``phase 'tests' did not pass (exit=2)`` with no hint that the
    interpreter was the missing piece.

    Only the recipe text is inspected.  Running the target would prove the same
    thing far more slowly, and would turn "does an interpreter exist" into "do
    this project's tests pass", which is not this decision's question.

    Returns ``None`` when every interpreter the recipe names is available, or
    when the Makefile cannot be read -- an unreadable file is not evidence of a
    broken recipe.
    """

    makefile = root / "Makefile"
    try:
        text = makefile.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    lines = text.splitlines()
    body: list[str] = []
    collecting = False
    for line in lines:
        if re.match(r"^%s\s*:" % re.escape(target), line):
            collecting = True
            continue
        if collecting:
            if line.startswith(("\t", "    ")):
                body.append(line)
            elif line.strip():
                break

    for name in _RECIPE_INTERPRETER.findall("\n".join(body)):
        if shutil.which(name) is None:
            return name
    return None


def _tests_command(detection: Detection, root: Path | None = None) -> str:
    command = _make_command(detection.make_targets, ("test", "tests", "unit", "check"))
    if command:
        # A declared target is intent, not proof.  When the caller gives us the
        # tree we can check, prefer a Makefile recipe only if it really runs
        # here; otherwise fall through to the interpreter-specific fallback,
        # which is honest about the local platform.
        if root is None or _recipe_interpreter_missing(root, command.split()[-1]) is None:
            return command
    if detection.tools["uv"] and detection.tools["python"]:
        return f"uv run {_python_invocation()} -m unittest discover -s tests"
    if detection.tools["python"]:
        # Prefer pytest when the project is laid out for it. unittest discovery
        # exits 5 when it collects no tests, which the profile runner reports as
        # a failed phase -- so a pytest project silently gets "0 tests ran"
        # instead of "pytest never ran". `_uses_pytest` inspects the markers.
        if _uses_pytest(detection):
            return f"{_python_invocation()} -m pytest -q"
        if not detection.test_paths:
            # unittest discovery exits 5 ("no tests ran") for a repository that
            # has no test directory, which the profile runner reports as a
            # failed phase. A flat project still has its module to import.
            # Double quotes, not single: ``shell=True`` is cmd.exe on Windows
            # and sh on CI, and cmd.exe does not strip single quotes, so
            # ``python -c 'import unittest'`` died with a SyntaxError there.
            return f'{_python_invocation()} -c "import unittest"'
        return f"{_python_invocation()} -m unittest discover -s tests"
    if detection.tools["node"]:
        return "npm test"
    if detection.tools["go"]:
        return "go test ./..."
    return "REPLACE_WITH_TEST_COMMAND"


def _uses_pytest(detection: Detection) -> bool:
    """Heuristically decide whether the project is a pytest project.

    Signal, in order of confidence: an explicit pytest dependency marker in
    pyproject.toml / requirements*.txt, or a conftest.py at the root, or test
    files following a pytest-friendly layout (tests/test_*.py with a
    test_*.py-style function). We do not import the project; this must work on
    a bare checkout with no environment set up.
    """

    if not detection.test_paths:
        return False
    root = Path(detection.source_paths[0]).parent if detection.source_paths else Path(".")
    # An explicit declaration wins either way.
    for marker_name in ("pyproject.toml", "requirements.txt", "requirements-dev.txt"):
        marker = root / marker_name
        if not marker.is_file():
            continue
        try:
            text = marker.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        if "pytest" in text:
            return True
    return False


def _docs_command(detection: Detection) -> str | None:
    command = _make_command(detection.make_targets, ("docs-check", "docs", "validate"))
    if command:
        return command
    if "check" in detection.make_targets:
        return "make check"
    return None


def build_profile(
    root: Path,
    repo: str,
    detection: Detection,
    autonomy: str,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Build a valid verification-profile skeleton from detected commands.

    ``dry_run`` keeps a preview renderable when the repo could not be
    inferred; ``project`` falls back to a visible placeholder rather than an
    empty string, so the preview never claims a project name it does not know.
    A real run always passes an inferred or flag-supplied repo.
    """
    project = repo.split("/", 1)[1] if "/" in repo else "REPLACE_WITH_PROJECT"
    phases: dict[str, dict[str, Any]] = {
        "static": {"command": _static_command(root, detection), "timeout": 300},
    }
    build = _build_command(root, detection)
    if build:
        phases["build"] = {"command": build, "timeout": 600}
    phases["tests"] = {"command": _tests_command(detection, root), "timeout": 900}
    docs = _docs_command(detection)
    if docs:
        phases["docs"] = {"command": docs, "timeout": 300}
    order = list(phases)
    return {
        "schema": SCHEMA_PROFILE,
        "project": project,
        "phases": phases,
        "cadences": {
            "verify": order,
            "merge": list(order),
            "daily": ["merge"],
            "weekly": ["daily"],
        },
        "risks": {"R0": ["docs"] if "docs" in phases else [], "R1": list(order)},
        "capability": {
            "build": "build" in phases,
            "tests": "tests" in phases,
            "docs": "docs" in phases,
            "e2e": False,
            "nonfunctional": False,
        },
        "autonomy_ceiling": autonomy,
    }

def _yaml_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if YAML_SAFE_RE.fullmatch(text) and text.lower() not in YAML_RESERVED:
        return text
    return json.dumps(text, ensure_ascii=False)


def _emit_mapping(mapping: dict[str, Any], indent: int, lines: list[str]) -> None:
    pad = "  " * indent
    for key, value in mapping.items():
        if isinstance(value, dict):
            lines.append(f"{pad}{key}:")
            _emit_mapping(value, indent + 1, lines)
        elif isinstance(value, (list, tuple)):
            if not value:
                lines.append(f"{pad}{key}: []")
            elif all(not isinstance(item, (dict, list, tuple)) for item in value):
                lines.append(f"{pad}{key}:")
                for item in value:
                    lines.append(f"{pad}  - {_yaml_scalar(item)}")
            else:
                lines.append(f"{pad}{key}:")
                _emit_list(value, indent + 1, lines)
        else:
            lines.append(f"{pad}{key}: {_yaml_scalar(value)}")


def _emit_list(items: Sequence[Any], indent: int, lines: list[str]) -> None:
    pad = "  " * indent
    for item in items:
        if isinstance(item, dict):
            first = True
            for key, value in item.items():
                if first:
                    if isinstance(value, dict):
                        lines.append(f"{pad}- {key}:")
                        _emit_mapping(value, indent + 2, lines)
                    elif isinstance(value, (list, tuple)):
                        if not value:
                            lines.append(f"{pad}- {key}: []")
                        else:
                            lines.append(f"{pad}- {key}:")
                            _emit_list(value, indent + 2, lines)
                    else:
                        lines.append(f"{pad}- {key}: {_yaml_scalar(value)}")
                    first = False
                else:
                    if isinstance(value, dict):
                        lines.append(f"{pad}  {key}:")
                        _emit_mapping(value, indent + 2, lines)
                    elif isinstance(value, (list, tuple)):
                        if not value:
                            lines.append(f"{pad}  {key}: []")
                        else:
                            lines.append(f"{pad}  {key}:")
                            _emit_list(value, indent + 2, lines)
                    else:
                        lines.append(f"{pad}  {key}: {_yaml_scalar(value)}")
        elif isinstance(item, (list, tuple)):
            lines.append(f"{pad}-")
            _emit_list(item, indent + 1, lines)
        else:
            lines.append(f"{pad}- {_yaml_scalar(item)}")


def _yaml_dump(data: dict[str, Any], comments: Sequence[str] = ()) -> str:
    lines = [f"# {comment}" for comment in comments]
    _emit_mapping(data, 0, lines)
    return "\n".join(lines) + "\n"


def _ownership_candidates(
    root: Path, args: argparse.Namespace, detection: Detection
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for path in detection.truth_paths:
        if path in seen:
            continue
        seen.add(path)
        candidates.append(
            {
                "path": path,
                "reason": _ownership_reason(path),
                "owners": _owners_for(path, args),
            }
        )
    for path in detection.source_paths:
        if path in seen:
            continue
        seen.add(path)
        candidates.append(
            {
                "path": path,
                "reason": "detected source path",
                "owners": [args.author or "REPLACE_WITH_AUTHOR_AGENT"],
            }
        )
    for path in detection.test_paths:
        if path in seen:
            continue
        seen.add(path)
        candidates.append(
            {
                "path": path,
                "reason": "detected test path",
                "owners": [args.author or "REPLACE_WITH_AUTHOR_AGENT"],
            }
        )
    return candidates


def _ownership_reason(path: str) -> str:
    if path == "root":
        return "constitutional trust root"
    if path == ".github":
        return "CI, gate wiring, and ownership"
    if path == "spec":
        return "contracts and schemas"
    if path == "policies":
        return "policy bundles"
    if path == "docs/reviews":
        return "active findings and review records"
    if path.startswith("docs/"):
        return "project truth and process documentation"
    if path in {"Makefile", "pyproject.toml"}:
        return "build and tool configuration"
    return "detected truth path"


def _owners_for(path: str, args: argparse.Namespace) -> list[str]:
    fallback = args.author or "REPLACE_WITH_AUTHOR_AGENT"
    if path in ROOT_OWNED_PATHS:
        return ["REPLACE_WITH_ROOT_PRINCIPAL"]
    if path.startswith("docs/"):
        return list(args.reviewers) or [fallback]
    return [fallback]


def render_config(
    args: argparse.Namespace,
    detection: Detection,
    profile_rel: str,
    root_mode: str,
    app_mode: str,
    layout: str,
) -> str:
    data: dict[str, Any] = {
        "schema": SCHEMA_CONFIG,
        "repo": args.repo,
        # ``mode`` is the gate policy (does the gate block) and nothing else;
        # ``layout`` is which root/ files the tree carries. ADR 0032 keeps the
        # two orthogonal, so a reader of the tree can tell them apart.
        "mode": args.mode,
        "layout": layout,
        "autonomy": args.autonomy,
    }
    if args.author:
        data["author"] = args.author
    data.update(
        {
            "reviewers": list(args.reviewers),
            "runner": args.runner,
            "root": root_mode,
            "app": app_mode,
            "profile": profile_rel,
            "reuse": {"repo": _distribution_repo(args), "ref": _distribution_ref(args)},
            "detected": detection.as_dict(),
            "ownership": {
                "candidates": OWNERSHIP_FILE,
                "codeowners": detection.codeowners or CODEOWNERS_CANDIDATE,
            },
        }
    )
    comments = [
        "Generated by scripts/consumer_init.py.",
        "This records onboarding intent only: no secrets, no GitHub settings, no network.",
    ]
    if not args.author:
        comments.append(
            "Author is omitted; the PR principal becomes the author at runtime."
        )
    return _yaml_dump(data, comments=comments)


def render_ownership(args: argparse.Namespace, detection: Detection, root: Path) -> str:
    data = {
        "schema": SCHEMA_OWNERSHIP,
        "repo": args.repo,
        "codeowners": detection.codeowners or CODEOWNERS_CANDIDATE,
        "reviewers": list(args.reviewers),
        "candidates": _ownership_candidates(root, args, detection),
        "truth_paths": list(detection.truth_paths),
        "source_paths": list(detection.source_paths),
        "test_paths": list(detection.test_paths),
    }
    return _yaml_dump(
        data,
        comments=(
            "Ownership candidates generated by scripts/consumer_init.py.",
            "Review every path and replace placeholder owners before relying on this file.",
        ),
    )


def _handle(owner: str) -> str:
    return owner if owner.startswith("@") else f"@{owner}"


def render_codeowners(args: argparse.Namespace, detection: Detection, root: Path) -> str:
    lines = [
        "# Generated ownership candidates by change-harness consumer_init.py.",
        "# Replace every placeholder handle before relying on this file.",
    ]
    for candidate in _ownership_candidates(root, args, detection):
        path = candidate["path"]
        pattern = f"/{path}"
        if (root / path).is_dir() and not pattern.endswith("/"):
            pattern += "/"
        owners = " ".join(_handle(owner) for owner in candidate["owners"])
        lines.append(f"{pattern} {owners}")
    return "\n".join(lines) + "\n"


def render_dependabot(detection: Detection) -> str | None:
    ecosystems = []
    for manager in detection.package_managers:
        if manager in {"uv", "pip"}:
            ecosystem = manager
        elif manager in {"npm", "pnpm", "yarn"}:
            ecosystem = "npm"
        elif manager == "go":
            ecosystem = "gomod"
        else:
            continue
        if ecosystem not in ecosystems:
            ecosystems.append(ecosystem)
    if not ecosystems:
        return None
    lines = [
        "# Generated by scripts/consumer_init.py.",
        "version: 2",
        "updates:",
    ]
    for ecosystem in ecosystems:
        lines.extend(
            [
                f'  - package-ecosystem: "{ecosystem}"',
                '    directory: "/"',
                '    schedule:',
                '      interval: "weekly"',
                "    groups:",
                "      minor-patch:",
                '        patterns: ["*"]',
                '        update-types: ["minor", "patch"]',
            ]
        )
    return "\n".join(lines) + "\n"


def render_policy_overlay(repo: str) -> str:
    """Render the consumer-side policy overlay the approval builder reads.

    It extends the floor by name, the same way the shipped doc-harness example
    extends `default`: the resolver looks in the overlay's own directory, the
    working directory and the package's built-in policies, and tries
    `<name>.policy.json`. A path here would be wrong - a relative path resolves
    inside this file's own directory (so the overlay extends itself) and an
    absolute path from the machine that ran bootstrap means nothing on the
    consumer's runner.

    Only the fields a consumer owns are set - the floor keeps the classification,
    and `demotions` is empty because nothing is being loosened. A consumer that
    wants a looser classification adds it here, where a reviewer sees it, per
    ADR 0014.
    """
    name = repo.split("/", 1)[1] if "/" in repo else "REPLACE_WITH_PROJECT"
    return json.dumps(
        {
            "schema": "change-harness/policy-overlay/v0.1",
            "profile": name,
            "extends": "universal",
            "demotions": [],
            "risk_overrides": {
                "src/**": "R2",
                "scripts/**": "R2",
                "profiles/**": "R2",
                "tests/**": "R1",
                "pyproject.toml": "R2",
                "Makefile": "R2",
                ".change-harness/**": "R1",
            },
        },
        indent=2,
    ) + "\n"


def render_pr_template() -> str:
    return "\n".join(
        [
            "# Generated by scripts/consumer_init.py.",
            "",
            "## What changed",
            "",
            "## Why",
            "",
            "## Verification",
            "",
            "- [ ] tests",
            "- [ ] docs / lint / build",
            "- [ ] evidence and verdict reviewed",
            "",
            "## Process",
            "",
            "- [ ] one issue / one concern",
            "- [ ] commits have `Signed-off-by`",
            "- [ ] no secrets or private material",
            "",
        ]
    )


def render_issue_template(title: str, label: str) -> str:
    return "\n".join(
        [
            "name: " + title,
            "description: " + title + " report",
            "title: \"[ " + title + " ] \"",
            "labels: [\"" + label + "\"]",
            "body:",
            "  - type: textarea",
            "    id: summary",
            "    attributes:",
            "      label: Summary",
            "      description: What happened or what should change?",
            "    validations:",
            "      required: true",
            "  - type: textarea",
            "    id: context",
            "    attributes:",
            "      label: Context",
            "      description: Links, logs, or reproduction details.",
            "    validations:",
            "      required: false",
            "",
        ]
    )


def render_issue_config() -> str:
    return "\n".join(
        [
            "# Generated by scripts/consumer_init.py.",
            "blank_issues_enabled: true",
            "",
        ]
    )


def render_verify_setup(detection: Detection) -> str:
    extras = ",".join(detection.python_extras)
    if "uv" in detection.package_managers:
        extra_flags = " ".join(f"--extra {name}" for name in detection.python_extras)
        suffix = f" {extra_flags}" if extra_flags else ""
        return (
            f"{_python_invocation()} -m pip install --disable-pip-version-check "
            f"--quiet uv && uv sync{suffix}"
        )
    if "pip" in detection.package_managers:
        target = f".[{extras}]" if extras else "."
        return (
            f"{_python_invocation()} -m pip install --disable-pip-version-check "
            f"-e {target}"
        )
    if any(manager in detection.package_managers for manager in ("npm", "pnpm", "yarn")):
        return "npm ci"
    if "go" in detection.package_managers:
        return "go mod download"
    return ""


def render_pr_workflow(
    args: argparse.Namespace,
    profile_rel: str,
    detection: Detection,
    setup: str = "",
    profile_external_tests: Sequence[str] = (),
) -> str:
    external_tests = ",".join(
        _merge_external_tests(profile_external_tests, args.external_tests)
    )
    lines = [
        "# Generated by scripts/consumer_init.py. Thin caller only: no gate logic lives here.",
        f"# change-harness-template: {WORKFLOW_TEMPLATE_VERSION}",
        "# uses: is pinned to the audited change-harness ref selected by --ref.",
        "name: change-harness-pr",
        "",
        "on:",
        "  pull_request:",
        "    types: [opened, synchronize, reopened, ready_for_review]",
        "",
        "concurrency:",
        "  group: change-harness-pr-${{ github.event.pull_request.number }}",
        "  cancel-in-progress: true",
        "",
        "permissions:",
        "  contents: read",
        "  pull-requests: read",
        "",
        "jobs:",
        "  change-harness-pr:",
        "    if: github.event.pull_request.draft == false",
        f"    uses: {_distribution_repo(args)}/.github/workflows/change-harness-pr.yml@{_distribution_ref(args)}",
        "    with:",
        f"      mode: {_yaml_scalar(args.mode)}",
        f"      autonomy: {_yaml_scalar(args.autonomy)}",
        f"      profile: {_yaml_scalar(profile_rel)}",
        f"      runner: {_runner_input(args.runner)}",
        f"      python_extras: {_yaml_scalar(','.join(detection.python_extras))}",
        *(
            [f"      risk_policy: {_yaml_scalar(args.risk_policy)}"]
            if args.risk_policy
            else []
        ),
        f"      external_tests: {_yaml_scalar(external_tests)}",
        *(
            [f"      test_mode: {_yaml_scalar(args.test_mode)}"]
            if getattr(args, "test_mode", "")
            else []
        ),
        *_mechanism_secret_lines(args),
        "  change-harness-verify:",
        "    if: github.event.pull_request.draft == false",
        f"    uses: {_distribution_repo(args)}/.github/workflows/change-harness-verify.yml@{_distribution_ref(args)}",
        "    with:",
        f"      profile: {_yaml_scalar(profile_rel)}",
        f"      runner: {_runner_input(args.runner)}",
        f"      risk: {_yaml_scalar(args.autonomy)}",
        f"      harness-ref: {_yaml_scalar(_distribution_ref(args))}",
        f"      setup: {_yaml_scalar(setup)}",
        *_mechanism_secret_lines(args),
    ]
    return "\n".join(lines) + "\n"


def _merge_external_tests(profile_entries: Sequence[str], raw_flag: str) -> list[str]:
    """Union profile entries with an explicit ``--external-tests`` override.

    Order is stable and duplicates collapse, so a re-run of the bootstrap on an
    unchanged tree produces a byte-identical workflow. Neither source can add a
    test that does not exist: the gate re-derives the real manifest and fails
    closed on any unknown entry.
    """
    merged: list[str] = []
    seen: set[str] = set()
    candidates = list(profile_entries) + [item.strip() for item in raw_flag.split(",")]
    for item in candidates:
        text = item.strip()
        if not text or text in seen:
            continue
        seen.add(text)
        merged.append(text)
    return merged


def _quorum_caller_comment() -> list[str]:
    """What a bootstrapped consumer must set before an R1+ change can pass.

    The reusable enforce workflow reads the quorum inputs from repository
    *variables* (every value is a repository-relative path to a committed
    file, never a secret), and fails closed naming the missing ones. Rendering
    the names here means a consumer generated by this script learns where to
    put them in the caller it already owns, instead of discovering the
    variables from a workflow failure. Nothing is set by this script: an R0
    consumer needs none of them, and guessing paths would turn a missing
    artifact into a wrong one.
    """
    return [
        "    # R1/R2/R3 refuse without these six repository variables; the",
        "    # reusable workflow names any that are absent and fails closed.",
        "    # Each is a repository-relative path to a committed file:",
        "    #   CHANGE_HARNESS_SEAT_REGISTRY             (e.g. root/seat-registry.json)",
        "    #   CHANGE_HARNESS_SEAT_REGISTRY_BUNDLE      (its signature bundle)",
        "    #   CHANGE_HARNESS_SEAT_REGISTRY_PUBLIC_KEY  (root public key)",
        "    #   CHANGE_HARNESS_ATTESTATIONS              (reviewer attestations)",
        "    #   CHANGE_HARNESS_QUORUM_POLICY             (required_seats + independence)",
        "    #   CHANGE_HARNESS_ATTESTATION_KEYS_DIR      (directory of agent .pub keys)",
        "    #   CHANGE_HARNESS_REQUIRED_SEATS            (integer quorum size)",
    ]


def render_verdict_workflow(
    args: argparse.Namespace,
    profile_rel: str,
    detection: Detection,
    profile_external_tests: Sequence[str] = (),
) -> str:
    source_paths = ",".join(detection.source_paths) or "src"
    python_extras = ",".join(detection.python_extras)
    # The profile is the adopter-owned contract; the CLI flag stays as an
    # explicit override for the case where the profile is not ours to edit.
    # Profile entries come first so the rendered list is stable across runs.
    external_tests = ",".join(
        _merge_external_tests(profile_external_tests, args.external_tests)
    )
    enforce_ref = f"{_distribution_repo(args)}/.github/workflows/change-harness-enforce.yml@{_distribution_ref(args)}"
    trusted_labels = getattr(args, "trusted_runner_labels", None)
    if trusted_labels is None and getattr(args, "trusted_runner", ""):
        trusted_labels = _runner_labels(args.trusted_runner)
    upload_runner_labels = getattr(args, "upload_runner_labels", None)
    upload_trusted_labels = getattr(args, "upload_trusted_runner_labels", None)
    if (
        not hasattr(args, "upload_trusted_runner_labels")
        and upload_trusted_labels is None
        and getattr(args, "trusted_runner", "")
    ):
        # Direct renderer callers (tests) that only set trusted_runner pass it
        # to both jobs; bootstrap sets upload_* explicitly.
        upload_runner_labels = _runner_labels(args.runner)
        upload_trusted_labels = trusted_labels
    lines = [
        "# Generated by scripts/consumer_init.py. Thin caller only: no gate logic lives here.",
        f"# change-harness-template: {WORKFLOW_TEMPLATE_VERSION}",
        "# uses: is pinned to the audited change-harness ref selected by --ref.",
        "name: change-harness-enforce",
        "",
        "on:",
        "  workflow_run:",
        '    workflows: ["change-harness-pr", "reviewer-evidence"]',
        "    types: [completed]",
        "",
        "  # ADR 0013 §6 upload half, caller form. A reusable workflow cannot itself",
        "  # carry workflow_dispatch, so this caller owns the trigger. The owner",
        "  # dispatches it with the signed root-approval pair; the reusable enforce",
        "  # workflow's root-approval-upload job mints the root-approval artifact the",
        "  # workflow_run verdict downloads by name. The dispatch carries bytes, not",
        "  # authority: the pair still verifies against the PR's live base/head/tree.",
        "  workflow_dispatch:",
        "    inputs:",
        "      pr:",
        '        description: "PR number whose root-approval artifact is being published"',
        "        required: true",
        "        type: string",
        "      root_approval_b64:",
        '        description: "base64 of root-approval.json (see `ch root upload-approval`)"',
        "        required: true",
        "        type: string",
        "      root_approval_bundle_b64:",
        '        description: "base64 of root-approval.json.bundle"',
        "        required: true",
        "        type: string",
        "",
        "concurrency:",
        "  # A PR push fires both change-harness-pr and reviewer-evidence, so keying",
        "  # only by PR let the two workflow_run events cancel each other (issue",
        "  # #1358). Key by PR + head and never cancel: stale heads are rejected by",
        "  # the merge live-head check instead. The upload fallback keeps a dispatch",
        "  # in its own run-scoped group, so evidence runs cannot cancel it.",
        "  group: change-harness-verdict-${{ github.event.workflow_run.pull_requests[0].number || github.event.workflow_run.id || format('upload-{0}', github.run_id) }}-${{ github.event.workflow_run.head_sha || github.run_id }}",
        "  cancel-in-progress: false",
        "",
        "permissions:",
        "  contents: read",
        "  actions: read",
        "  checks: write",
        "  pull-requests: write",
        "  id-token: write",
        "",
        "jobs:",
        "  change-harness-enforce:",
        "    if: github.event_name == 'workflow_run' && (github.event.workflow_run.conclusion == 'success' || (github.event.workflow_run.name == 'reviewer-evidence' && github.event.workflow_run.conclusion == 'failure'))",
        f"    uses: {enforce_ref}",
        "    with:",
        f"      mode: {_yaml_scalar(args.mode)}",
        f"      autonomy: {_yaml_scalar(args.autonomy)}",
        f"      profile: {_yaml_scalar(profile_rel)}",
        f"      runner: {_runner_input(args.runner)}",
        *(
            [f"      trusted_runner: {_runner_input_from_labels(trusted_labels)}"]
            if trusted_labels
            else []
        ),
        f"      source_paths: {_yaml_scalar(source_paths)}",
        f"      python_extras: {_yaml_scalar(python_extras)}",
        f"      external_tests: {_yaml_scalar(external_tests)}",
        f"      test_mode: {_yaml_scalar(getattr(args, 'test_mode', '') or 'profile')}",
        *(
            [f"      risk_policy: {_yaml_scalar(args.risk_policy)}"]
            if args.risk_policy
            else []
        ),
        *_enforce_secret_lines(args),
        *_quorum_caller_comment(),
        "",
        "  root-approval-upload:",
        "    if: github.event_name == 'workflow_dispatch'",
        f"    uses: {enforce_ref}",
        "    with:",
        *(
            [f"      runner: {_runner_input_from_labels(upload_runner_labels)}"]
            if upload_runner_labels
            else []
        ),
        *(
            [f"      trusted_runner: {_runner_input_from_labels(upload_trusted_labels)}"]
            if upload_trusted_labels
            else []
        ),
        "      root_approval_upload: true",
        "      upload_pr: ${{ inputs.pr }}",
        "      root_approval_b64: ${{ inputs.root_approval_b64 }}",
        "      root_approval_bundle_b64: ${{ inputs.root_approval_bundle_b64 }}",
        *_enforce_secret_lines(args),
    ]
    return "\n".join(lines) + "\n"

def _ensure_inside(root: Path, path: Path) -> None:
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise BootstrapError("--profile must resolve inside the repository root") from exc


def _resolve_profile(root: Path, repo: str, value: str) -> Path:
    if value != "auto":
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = root / candidate
        candidate = candidate.resolve()
        _ensure_inside(root, candidate)
        if candidate.is_dir():
            raise BootstrapError(f"--profile must be a file, not a directory: {candidate}")
        return candidate
    # An unresolved repo only reaches here on --dry-run; the preview still
    # shows the profile path a run would write, using the generic name.
    name = repo.split("/", 1)[1] if "/" in repo else REPO_SLUG_PLACEHOLDER
    candidates = (
        root / "profiles" / f"{name}.json",
        root / "profiles" / "change-harness.json",
        root / "change-harness.profile.json",
        root / ".change-harness" / "profile.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return (root / DEFAULT_PROFILE).resolve()


def _has_root_authority(root: Path) -> bool:
    root_dir = root / "root"
    return (
        (root_dir / "trust-policy.json").is_file()
        or (root_dir / "gates.lock").is_file()
        or (root_dir / "lightweight-policy.json").is_file()
    )


def _existing_root_layout(root: Path) -> str:
    """Name the layout already on disk: 'existing' is not a layout.

    ``root_mode == "existing"`` only says somebody laid a root down; it does not
    say which. Every live root with an authority document carries exactly one of
    ``lightweight-policy.json`` (lightweight) or a ``trust-policy.json``/
    ``gates.lock`` pair (full), so that file names the layout.
    """
    return (
        "lightweight"
        if (root / "root" / "lightweight-policy.json").is_file()
        else "full"
    )


def _root_authority_documents(root: Path) -> list[str]:
    """The live policy documents this ``root/`` already carries, sorted.

    ``gates.lock`` is a full-layout document even without a
    ``trust-policy.json``: it is the signed gate pins, so a tree that holds only
    ``gates.lock`` and no ``lightweight-policy.json`` is full, never lightweight.
    """
    present = [
        name
        for name in ("trust-policy.json", "gates.lock", "lightweight-policy.json")
        if (root / "root" / name).is_file()
    ]
    return present


def _read_config_layout(root: Path) -> str | None:
    """The ``layout:`` value recorded in an existing ``change-harness.yaml``.

    Read with the package's own strict loader when it can be imported -- the
    script also runs from a bare checkout where ``src`` is not on ``sys.path``
    -- and from a minimal top-level scan otherwise. Only the one key is read:
    bootstrap must not fail on a config whose other fields the adopter is still
    filling. ``None`` means the tree predates ADR 0032 and carries no key.
    """
    path = root / CONFIG_FILE
    if not path.is_file():
        return None
    try:
        from change_harness.consumer_config import load_document

        document = load_document(path)
        value = document.get("layout") if isinstance(document, dict) else None
        return value if isinstance(value, str) else None
    except Exception:  # noqa: BLE001 - any loader problem falls back to the scan
        pass
    for line in _read_text(path).splitlines():
        if line.startswith("layout:"):
            value = line.split(":", 1)[1].strip().strip("'\"")
            return value or None
    return None


def _effective_layout(root: Path, requested: str | None) -> str:
    """Resolve the layout bootstrap records, refusing to paper over a conflict.

    ADR 0032: the layout is an explicit input. This is the single resolver both
    ``render_config`` and the next-steps text read, so the key they write and
    the document they name cannot disagree.

    * ``--layout`` given: it wins, but the tree on disk is the fact -- an
      explicit request that contradicts what ``root/`` already carries is a
      hard error naming both sides, never a silent overwrite of either.
    * no ``--layout``: reuse the ``layout:`` key the tree already records. A
      tree with no key is not guessed at; it is told how to set one.
    """
    present = _root_authority_documents(root)
    existing = None if not present else (
        "lightweight" if "lightweight-policy.json" in present else "full"
    )
    if requested is not None:
        if existing is not None and existing != requested:
            raise BootstrapError(
                f"--layout {requested} contradicts the root already on disk: "
                f"root/ carries {', '.join(present)}, the {existing} layout. "
                "Delete the other layout's files (or set layout: to match) "
                "and re-run; bootstrap will not let two policy documents stand "
                "as equal authority (ADR 0032)."
            )
        return requested
    recorded = _read_config_layout(root)
    if recorded is not None:
        if recorded not in LAYOUTS:
            raise BootstrapError(
                f"{CONFIG_FILE} records layout: {recorded!r}, which is neither "
                f"{' nor '.join(sorted(LAYOUTS))}; fix the key or re-run "
                "ch bootstrap --layout full|lightweight"
            )
        if existing is not None and existing != recorded:
            raise BootstrapError(
                f"{CONFIG_FILE} says layout: {recorded} but root/ carries "
                f"{', '.join(present)}, the {existing} layout. Decide which "
                "one you mean, set layout: to match it, and delete the other "
                "layout's files (ADR 0032)."
            )
        return recorded
    if existing is not None:
        raise BootstrapError(
            f"root/ already carries the {existing} layout ({', '.join(present)}) "
            f"but {CONFIG_FILE} has no layout: key. Add `layout: {existing}` by "
            "hand; bootstrap does not write the key into a tree it does not "
            "own (ADR 0032)."
        )
    # Nothing on disk, no key, no flag: this is a brand-new tree, and the
    # documented default layout (lightweight) is what bootstrap has always told
    # a fresh adopter to scaffold. It is recorded explicitly under ``layout:``
    # so the tree carries its own answer from here on (ADR 0032).
    return DEFAULT_LAYOUT


def _resolve_root_mode(root: Path, value: str | None) -> tuple[str, str]:
    if value is not None:
        return value, "flag"
    if _has_root_authority(root):
        return "existing", "detected"
    return "create", "detected"


def _resolve_app_mode(root: Path, value: str | None) -> tuple[str, str]:
    if value is not None:
        return value, "flag"
    apps = root / "root" / "apps.yaml"
    if apps.is_file() and "REPLACE_WITH" not in _read_text(apps):
        return "existing", "detected"
    return "create", "detected"


def _plan_file(root: Path, relative: str, content: str, force: bool) -> dict[str, Any]:
    target = root / relative
    if target.exists():
        if target.is_dir():
            raise BootstrapError(f"refusing to overwrite directory: {relative}")
        if _read_text(target) == content:
            return {"path": relative, "action": "unchanged"}
        if force:
            return {"path": relative, "action": "update"}
        return {
            "path": relative,
            "action": "skip",
            "reason": "existing file differs; use --force to overwrite",
        }
    return {"path": relative, "action": "create"}


def _apply(root: Path, contents: dict[str, str], plans: Sequence[dict[str, Any]]) -> None:
    for plan in plans:
        if plan["action"] not in {"create", "update"}:
            continue
        target = root / plan["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(contents[plan["path"]], encoding="utf-8", newline="\n")


def _validate_args(
    args: argparse.Namespace, root: Path
) -> tuple[str, str, str | None, tuple[str, ...], str, str | None]:
    """Resolve repo/author/reviewers/runner, and a warning when repo is unknown.

    A ``--dry-run`` is an inspection of a local tree: it writes nothing and
    calls nothing, so an unresolvable repo must not stop it. The plan is
    still exact about the omission -- ``repo`` becomes ``None``,
    ``repo_source`` becomes ``"unknown"``, and a warning names the one flag
    that fixes it. A real run stays fail closed: it always raises, because
    every generated file records the repository.
    """
    raw_repo = (args.repo or "").strip()
    repo_warning: str | None = None
    if raw_repo:
        repo = raw_repo
        repo_source = "flag"
    else:
        try:
            repo = infer_repo(root)
            repo_source = "git"
        except BootstrapError as exc:
            if not getattr(args, "dry_run", False):
                raise
            repo = ""
            repo_source = "unknown"
            repo_warning = (
                f"{exc}. The plan below is what a run would write; the repo field "
                "is left empty in the preview. Add a GitHub remote (git remote add "
                "origin https://github.com/owner/name.git) or pass --repo "
                "owner/name, then rerun this command without --dry-run."
            )
    if repo_warning is None and not REPO_RE.fullmatch(repo):
        # An unresolved repo under --dry-run is handled above; this branch is
        # reached only for an explicitly passed, malformed --repo.
        raise BootstrapError("--repo must be owner/name")
    raw_author = (args.author or "").strip()
    if "\n" in raw_author or "\r" in raw_author:
        raise BootstrapError("--author must not contain newlines")
    author = raw_author or None
    raw_reviewers = args.reviewers
    if isinstance(raw_reviewers, str):
        raw_reviewers = raw_reviewers.split(",")
    reviewers = tuple(
        dict.fromkeys(item.strip() for item in raw_reviewers if item and item.strip())
    )
    if any("\n" in item or "\r" in item for item in reviewers):
        raise BootstrapError("--reviewers must not contain newlines")
    # Reviewers are an autonomy (human-in-the-loop) requirement, not a mode
    # requirement. R0 is allowed to merge with zero reviewers; R1 always needs
    # at least one registered reviewer regardless of shadow/enforce mode.
    if args.autonomy == "R1" and not reviewers:
        raise BootstrapError(
            "--reviewers is required when --autonomy is R1"
        )
    runner = (args.runner or "").strip()
    if runner != "github-hosted" and not SELF_HOSTED_RE.fullmatch(runner):
        raise BootstrapError("--runner must be github-hosted or self-hosted:LABEL")
    return repo, repo_source, author, reviewers, runner, repo_warning


def _profile_is_usable(path: Path) -> bool:
    """Preserve an existing profile only when it is a usable contract.

    A forced bootstrap may change mode/autonomy, but it must not replace a
    real profile with a detected skeleton containing placeholders.
    """
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
    except (OSError, ValueError):
        return False
    if "REPLACE_WITH_" in text:
        return False
    if data.get("schema") != SCHEMA_PROFILE:
        return False
    phases = data.get("phases")
    if not isinstance(phases, dict) or not phases:
        return False
    for phase in phases.values():
        if not isinstance(phase, dict):
            return False
        command = phase.get("command")
        if not isinstance(command, str) or not command.strip():
            return False
    for key in ("cadences", "risks", "autonomy_ceiling"):
        if key not in data:
            return False
    if "external_tests" in data and not _external_tests_list(data["external_tests"]):
        return False
    return True


def _external_tests_list(value: Any) -> list[str] | None:
    """Return the profile's external test list, or None when it is malformed.

    ``tests.external_tests`` (top level in the profile document) declares which
    tests need an external environment and are therefore excluded from the
    trusted-tests gate. Only the shape is checked here; whether each entry
    names a test that exists is decided fail-closed by
    ``scripts/trusted_tests.py`` at gate time, which is the only place that
    sees the real manifest.
    """
    if not isinstance(value, list):
        return None
    entries: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            return None
        entries.append(item.strip())
    return entries


def _profile_external_tests(path: Path) -> list[str]:
    """Read ``external_tests`` from an existing profile, keeping it in the gate.

    A profile the bootstrap preserves is the adopter's contract; its external
    list must still reach the generated verdict caller, otherwise the gate
    would run those tests with zero tolerance and fail every PR.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = _external_tests_list(data.get("external_tests") or [])
    return entries or []


def _warnings(
    root: Path,
    detection: Detection,
    root_mode: str,
    app_mode: str,
    profile_rel: str,
    profile_preserved: bool,
    external_tests: Sequence[str] = (),
    cli_external_tests: Sequence[str] = (),
) -> list[str]:
    warnings: list[str] = []
    if not detection.languages:
        warnings.append(
            "no Python, Node, or Go project detected; review the profile skeleton before enabling enforce"
        )
    if not detection.make_targets and not detection.languages:
        warnings.append("no build or test command detected; the profile contains placeholders")
    if root_mode == "existing" and not _has_root_authority(root):
        warnings.append(
            "--root existing but no root authority (trust-policy.json, gates.lock, or lightweight-policy.json) is present; use --root create or finish the root ceremony"
        )
    apps = root / "root" / "apps.yaml"
    if app_mode == "existing" and (not apps.is_file() or "REPLACE_WITH" in _read_text(apps)):
        warnings.append(
            "--app existing but root/apps.yaml is missing or still has placeholders; use --app create"
        )
    if profile_preserved:
        warnings.append(f"existing verification profile used as-is: {profile_rel}")
    if external_tests:
        warnings.append(
            f"{len(external_tests)} external test entry(ies) from {profile_rel} are "
            "excluded from the trusted-tests gate; make sure a dedicated job still runs them"
        )
    only_in_cli = [
        entry for entry in cli_external_tests if entry not in set(external_tests)
    ]
    if only_in_cli:
        warnings.append(
            "--external-tests entries not present in the profile are only in the "
            f"generated workflow; add them to {profile_rel} so re-running the bootstrap keeps them: "
            + ", ".join(only_in_cli)
        )
    if detection.codeowners:
        warnings.append(f"existing {detection.codeowners} preserved; review {OWNERSHIP_FILE}")
    else:
        warnings.append(f"no existing CODEOWNERS; generated {CODEOWNERS_CANDIDATE} from candidates")
    return warnings


def _ceiling_raise_command(
    args: argparse.Namespace,
    profile_rel: str,
    detection: Detection,
) -> str | None:
    """Return the one command that lifts an R0 ceiling, or None.

    Every shipped risk map puts a file-changing plan in R1 and keeps R0 for
    documentation-only changes, so a generated profile stamped ``R0`` cannot
    select the tests phase at all: ``ch verify-profile --risk R1`` is refused
    with "risk R1 exceeds autonomy ceiling R0" before any phase runs. A fresh
    consumer therefore has no green path that does not start by editing the
    profile by hand.

    Bootstrap stays at R0 by default: raising a ceiling is the consumer's
    decision, not a widening this script performs silently. What was missing
    is the command that decision requires, printed where the operator already
    looks. It is printed only for the default ceiling; an explicit
    ``--autonomy R1`` already made the choice.
    """

    if args.autonomy != "R0":
        return None
    # The profile lives in the JSON file the consumer owns, so the portable
    # step is the same stdlib call the next_commands list already uses: no
    # harness checkout, no ``jq``, and it keeps the file LF-terminated UTF-8.
    # Written through write_bytes, not write_text(newline=...): that keyword is
    # Python 3.10+, and the interpreter running this on a consumer's machine may
    # be much older - measured on Anolis OS 8.8, whose /usr/bin/python3 is 3.6.8
    # and raised `TypeError: write_text() got an unexpected keyword argument
    # 'newline'`. Bytes also make the line endings identical on every platform,
    # which is what the encoding baseline requires.
    return (
        f"{_python_invocation()} -c \"import json,pathlib;p=pathlib.Path('{profile_rel}');"
        "d=json.loads(p.read_text(encoding='utf-8'));"
        "d['autonomy_ceiling']='R1';"
        "p.write_bytes((json.dumps(d,indent=2)+chr(10)).encode('utf-8'))\""
    )


def _ceiling_step(
    args: argparse.Namespace, profile_rel: str, detection: Detection
) -> str | None:
    """Explain the ceiling before the operator pastes the command."""

    if args.autonomy != "R0":
        return None
    return (
        "The generated profile records autonomy_ceiling R0, but every risk map puts "
        "a file-changing plan in R1, so `ch verify-profile --risk R1` is refused "
        "(risk R1 exceeds autonomy ceiling R0) until the ceiling is raised. "
        "Rerun bootstrap with --autonomy R1 --reviewers <a,b>, or run the printed "
        f"command that sets autonomy_ceiling to R1 in {profile_rel}. "
        "The default is unchanged: R0 stays the ceiling until that choice is made."
    )


def _next_commands(
    args: argparse.Namespace,
    plans: Sequence[dict[str, Any]],
    profile_rel: str,
    root_mode: str,
    app_mode: str,
    detection: Detection,
    *,
    profile_preserved: bool = False,
    root: Path | None = None,
    layout: str = "lightweight",
) -> tuple[list[str], list[str]]:
    created_or_updated = [
        plan["path"]
        for plan in plans
        if plan["action"] in {"create", "update", "unchanged"}
    ]
    # Every entry here is copied verbatim into a shell by the consumer, so each
    # one must work from the repository root with no harness checkout on disk
    # and no posix-only syntax: ``python3 -m json.tool a.json > /dev/null`` fails
    # on cmd.exe (no /dev/null, and ``python3`` often does not exist) and a bare
    # ``python`` may be a stub that only opens the Microsoft Store. The profile
    # is a JSON file the consumer owns, so the portable check is json.tool's
    # exit status on Windows and posix alike.
    commands = [
        "git add " + " ".join(created_or_updated),
        'git commit -s -m "chore(change-harness): bootstrap consumer wiring"',
        "git push",
        f"{_python_invocation()} -m json.tool {profile_rel}",
    ]
    # Only a profile this run wrote can be the one the operator is being
    # told to edit; a preserved profile is theirs and already reviewed.
    if not profile_preserved:
        raised_ceiling = _ceiling_raise_command(args, profile_rel, detection)
        if raised_ceiling is not None:
            commands.append(raised_ceiling)
    if _is_immutable_ref(args.ref):
        pinned = f"Reusable workflows are pinned to {args.ref} ({args.ref_source})."
    else:
        pinned = (
            f"Reusable workflows follow the {args.ref!r} ref ({args.ref_source}); pin them "
            "with `--ref <audited-commit-sha>` before enforcing."
        )
    steps = [pinned]
    if not profile_preserved:
        ceiling_step = _ceiling_step(args, profile_rel, detection)
        if ceiling_step is not None:
            steps.append(ceiling_step)
    if args.author is None:
        steps.append(
            "Author is omitted from change-harness.yaml; the PR principal becomes the author at runtime, or set author explicitly."
        )
    if detection.codeowners:
        steps.append(
            f"Review {OWNERSHIP_FILE} and merge the accepted candidates into the existing {detection.codeowners}."
        )
    else:
        steps.append(
            f"Review {CODEOWNERS_CANDIDATE} and replace every placeholder owner with a real GitHub user or team."
        )
    # ``ch onboard`` writes no scripts/ directory, so the scaffold is a
    # harness-side step (run against this repo as --out). The layout it will
    # produce is the one bootstrap recorded under ``layout:`` -- never derived
    # from ``--mode``, which is the gate policy (ADR 0032).
    if root_mode == "create":
        # Both the scaffold flag and the sentence that names the document to
        # sign come from the same resolved layout, so they cannot disagree.
        scaffold_mode_flag = " --mode lightweight" if layout == "lightweight" else ""
        root_layout = (
            "This is the lightweight layout: sign root/lightweight-policy.json; "
            "the full layout (root/gates.lock + root/trust-policy.json) is the "
            "other choice, selected with "
            "--layout full."
            if layout == "lightweight"
            else "This is the full layout (root/gates.lock + "
            "root/trust-policy.json): sign root/trust-policy.json; the "
            "lightweight layout (root/lightweight-policy.json) is the other "
            "choice, selected with --layout lightweight."
        )
        root_scaffold = (
            "Run the root scaffold from a change-harness checkout with this "
            f"repository as its target: python {HARNESS_REPO_ROOT / ROOT_SCAFFOLD_SCRIPT} --out .{scaffold_mode_flag} "
            f"(run that command from the change-harness repository, not from here; "
            f"templates: {ROOT_TEMPLATE_DIR / '*.example.*'}, "
            "docs: docs/operations/start/consumer-root.md). "
            f"{root_layout} "
            "This scaffold copies placeholders only: no key, trust policy, or signed artifact is produced."
        )
        steps.append(root_scaffold)
        steps.append(
            "The scaffold does not create your root of trust. The private key and the root signing "
            "ceremony are per deployment and run offline by your root principal (ADR 0007); "
            "this script wrote no keys."
        )
    else:
        # "existing" used to be answered with "confirm trust-policy.json OR
        # lightweight-policy.json", which is not an instruction: a newcomer who
        # ran the shadow scaffold (which writes no trust-policy.json at all)
        # was left to guess which of the two documents the signer reads.
        document = (
            "root/lightweight-policy.json"
            if layout == "lightweight"
            else "root/trust-policy.json"
        )
        steps.append(
            f"Confirm the root authority your tree already carries and root/apps.yaml belong to "
            f"this repository. It is the {layout} layout: {document} is the document "
            "`ch root sign` signs."
        )
    if app_mode == "create":
        steps.append(
            "Create your adjudicator and merger GitHub Apps and record their ids in root/apps.yaml; the separate apply task owns GitHub settings."
        )
    else:
        steps.append(
            f"Confirm the App ids in root/apps.yaml match the Apps installed on {args.repo}."
        )
    steps.append(
        "Configure required checks, rulesets, and the admission environment in GitHub separately; this script never calls GitHub."
    )
    if args.mode == "shadow":
        steps.append(
            "Keep --mode shadow until shadow reports look right, then rerun with --mode enforce --force."
        )
    steps.append(
        "Do not put secrets in change-harness.yaml or the generated workflows; secrets belong in the admission environment."
    )
    return commands, steps


def bootstrap(args: argparse.Namespace) -> dict[str, Any]:
    root = Path.cwd().resolve()
    if not root.is_dir():
        raise BootstrapError(f"working directory is not a directory: {root}")
    repo, repo_source, author, reviewers, runner, repo_warning = _validate_args(args, root)
    raw_trusted = getattr(args, "trusted_runner", None)
    # Read the existing selector leniently so an explicit replacement or
    # `--trusted-runner same` can recover from a malformed caller.
    existing_trusted = _existing_trusted_runner(root, strict=False)
    existing_upload_runner, existing_upload_trusted = _existing_upload_selection(
        root, strict=raw_trusted is None
    )
    trusted_labels = _resolve_trusted_runner(root, raw_trusted)
    ref, ref_source = _resolve_ref(root, getattr(args, "ref", None))
    trusted_explicit = raw_trusted is not None and str(raw_trusted).strip() not in ("", "same")
    distribution_ref_explicit = bool(getattr(args, "distribution_ref", None))
    if (
        trusted_explicit
        and ref_source in ("config", "env")
        and not existing_trusted
        and not distribution_ref_explicit
    ):
        raise BootstrapError(
            "--trusted-runner requires an explicit --ref or --distribution-ref pinned "
            "to a change-harness commit that includes trusted_runner; the preserved "
            f"ref {ref!r} may predate it"
        )
    if raw_trusted is None:
        upload_runner_labels = existing_upload_runner
        upload_trusted_labels = existing_upload_trusted
    elif str(raw_trusted).strip() == "same":
        upload_runner_labels = None
        upload_trusted_labels = None
    else:
        upload_runner_labels = _runner_labels(runner)
        upload_trusted_labels = trusted_labels
    args.repo = repo
    args.repo_source = repo_source
    args.author = author
    args.reviewers = reviewers
    args.runner = runner
    args.trusted_runner_labels = trusted_labels
    args.trusted_runner = _runner_value_from_labels(trusted_labels)
    args.upload_runner_labels = upload_runner_labels
    args.upload_trusted_runner_labels = upload_trusted_labels
    args.ref = ref
    args.ref_source = ref_source

    # The policy overlay is always part of the plan (unless preserved), and
    # detection must not infer it from the disk: doing so made the second run
    # disagree with the first about `truth_paths`.
    detection = detect_repository(root, planned=(POLICY_OVERLAY_FILE,))
    detection.python_extras = _resolve_python_extras(
        getattr(args, "python_extras", "auto"), _optional_python_extras(root)
    )
    profile_path = _resolve_profile(root, repo, args.profile)
    profile_rel = profile_path.relative_to(root).as_posix()
    root_mode, root_source = _resolve_root_mode(root, args.root_mode)
    app_mode, app_source = _resolve_app_mode(root, args.app_mode)
    # One resolver for the layout (ADR 0032): ``render_config`` records its
    # answer and the next-steps text names the same layout's document. ``--layout``
    # is the input; a tree that already states a layout or carries root/ files
    # is a fact the request must agree with, never a value to derive.
    layout = _effective_layout(root, args.layout)

    profile_exists = profile_path.is_file()
    profile_preserved = profile_exists and _profile_is_usable(profile_path)
    # The external test list lives in the profile when it is preserved; a
    # regenerated skeleton has no external list, so only the CLI flag applies.
    profile_external_tests = (
        _profile_external_tests(profile_path) if profile_preserved else []
    )

    contents: dict[str, str] = {
        PR_WORKFLOW: render_pr_workflow(
            args,
            profile_rel,
            detection,
            render_verify_setup(detection),
            profile_external_tests,
        ),
        VERDICT_WORKFLOW: render_verdict_workflow(
            args, profile_rel, detection, profile_external_tests
        ),
        CONFIG_FILE: render_config(
            args, detection, profile_rel, root_mode, app_mode, layout
        ),
        OWNERSHIP_FILE: render_ownership(args, detection, root),
    }
    generated_profile = json.dumps(
        build_profile(root, repo, detection, args.autonomy, dry_run=args.dry_run),
        indent=2,
    ) + "\n"
    if not profile_preserved:
        contents[profile_rel] = generated_profile
    # Without this file the builder refuses the tree (it needs a policy, not a
    # profile), so a fresh consumer cannot get as far as signing an approval.
    contents.setdefault(POLICY_OVERLAY_FILE, render_policy_overlay(repo))
    if not detection.codeowners:
        contents[CODEOWNERS_CANDIDATE] = render_codeowners(args, detection, root)
    dependabot = render_dependabot(detection)
    if dependabot is not None:
        contents[DEPENDABOT_FILE] = dependabot
    contents[PR_TEMPLATE_FILE] = render_pr_template()
    contents[f"{ISSUE_TEMPLATE_DIR}/bug.yml"] = render_issue_template(
        "Bug", "bug"
    )
    contents[f"{ISSUE_TEMPLATE_DIR}/feature.yml"] = render_issue_template(
        "Feature", "enhancement"
    )
    contents[f"{ISSUE_TEMPLATE_DIR}/config.yml"] = render_issue_config()

    plans = [
        _plan_file(root, relative, content, args.force)
        for relative, content in contents.items()
    ]
    if profile_preserved:
        plans.append(
            {
                "path": profile_rel,
                "action": "unchanged",
                "reason": "existing verification profile preserved",
            }
        )

    warnings = _warnings(
        root,
        detection,
        root_mode,
        app_mode,
        profile_rel,
        profile_preserved,
        profile_external_tests,
        _merge_external_tests([], args.external_tests),
    )
    profile_text = contents.get(profile_rel, _read_text(profile_path) if profile_exists else "")
    if repo_warning is not None:
        warnings.insert(0, repo_warning)
    if "REPLACE_WITH_" in profile_text:
        warnings.append(f"profile {profile_rel} contains placeholder commands; edit it before enforce")

    if not args.dry_run:
        _apply(root, contents, plans)

    counts: dict[str, int] = {"create": 0, "update": 0, "skip": 0, "unchanged": 0}
    for plan in plans:
        counts[plan["action"]] = counts.get(plan["action"], 0) + 1
    summary = (
        f"{args.mode} bootstrap for {repo or '<repo not set>'}: "
        f"{counts['create']} create, {counts['update']} update, "
        f"{counts['skip']} skip, {counts['unchanged']} unchanged"
    )
    next_commands, next_steps = _next_commands(
        args,
        plans,
        profile_rel,
        root_mode,
        app_mode,
        detection,
        profile_preserved=profile_preserved,
        root=root,
        layout=layout,
    )
    # No scaffold command is prepended: bootstrap writes no scripts/ directory,
    # so ``python scripts/init_consumer_root.py`` could not run in a consumer
    # checkout. The scaffold is a harness-side step and lives in next_steps,
    # where it says which repository it must be run from.
    return {
        "ok": True,
        "dry_run": bool(args.dry_run),
        "root": str(root),
        "repo": repo or None,
        "repo_source": repo_source,
        "ref": ref,
        "ref_source": ref_source,
        "mode": args.mode,
        "layout": layout,
        "autonomy": args.autonomy,
        "author": author,
        "reviewers": list(reviewers),
        "runner": runner,
        "trusted_runner": args.trusted_runner,
        "profile": profile_rel,
        "resolved": {
            "root": root_mode,
            "root_source": root_source,
            "app": app_mode,
            "app_source": app_source,
        },
        "detected": detection.as_dict(),
        "files": plans,
        "warnings": warnings,
        "summary": summary,
        "next_commands": next_commands,
        "next_steps": next_steps,
    }


WORKFLOW_UPGRADE_SCHEMA = "change-harness/workflow-upgrade/v0.1"
OBSOLETE_WORKFLOW_FILES = (
    "change-harness-pr-reusable.yml",
    "change-harness-verify-reusable.yml",
    "change-harness-verdict-reusable.yml",
    "change-harness-enforce-reusable.yml",
    "base-ref-reusable.yml",
)


def _upgrade_config(root: Path) -> dict[str, Any]:
    path = root / CONFIG_FILE
    if not path.is_file():
        raise BootstrapError(f"missing {CONFIG_FILE}; run bootstrap before checking upgrades")
    try:
        from change_harness.consumer_config import load_document
    except Exception:  # noqa: BLE001 - standalone checkout fallback
        try:
            sys.path.insert(0, str(HARNESS_REPO_ROOT / "src"))
            from change_harness.consumer_config import load_document
        except Exception as exc:  # noqa: BLE001
            raise BootstrapError(f"cannot load consumer config parser: {exc}") from exc
    try:
        document = load_document(path)
    except Exception as exc:  # noqa: BLE001
        raise BootstrapError(f"cannot read {CONFIG_FILE}: {exc}") from exc
    if not isinstance(document, dict):
        raise BootstrapError(f"{CONFIG_FILE} must be a mapping")
    return document


def _upgrade_args(root: Path, config: dict[str, Any], *, ref_override: str | None = None):
    reuse = config.get("reuse") if isinstance(config.get("reuse"), dict) else {}
    ref = ref_override or reuse.get("ref") or DEFAULT_HARNESS_REF
    existing_pr = root / PR_WORKFLOW
    existing_text = _read_text(existing_pr) if existing_pr.is_file() else ""
    existing_verdict = root / VERDICT_WORKFLOW
    existing_verdict_text = (
        _read_text(existing_verdict) if existing_verdict.is_file() else ""
    )
    existing_risk_policy = _workflow_input_value(existing_text, "risk_policy") or _workflow_input_value(
        existing_verdict_text, "risk_policy"
    )
    existing_test_mode = _workflow_input_value(existing_text, "test_mode")
    reviewers = config.get("reviewers") or []
    if isinstance(reviewers, list):
        reviewers_value = [str(item) for item in reviewers if isinstance(item, str)]
    else:
        reviewers_value = []
    return argparse.Namespace(
        repo=str(config.get("repo") or ""),
        mode=str(config.get("mode") or "shadow"),
        autonomy=str(config.get("autonomy") or "R0"),
        author=config.get("author") if isinstance(config.get("author"), str) else None,
        reviewers=reviewers_value,
        runner=str(config.get("runner") or "github-hosted"),
        profile=str(config.get("profile") or "auto"),
        external_tests="",
        risk_policy=str(config.get("risk_policy") or existing_risk_policy or ""),
        test_mode=str(config.get("test_mode") or existing_test_mode or ""),
        public_action="MECHANISM_TOKEN" not in existing_text,
        distribution_repo=str(reuse.get("repo") or "") or None,
        distribution_ref=ref,
        ref=ref,
        trusted_runner="",
        trusted_runner_labels=None,
        upload_runner_labels=None,
        upload_trusted_runner_labels=None,
    )


def _workflow_digest(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def plan_workflow_upgrade(root: Path, *, ref_override: str | None = None) -> dict[str, Any]:
    """Build a preview-only workflow upgrade plan (no writes)."""

    root = root.resolve()
    config = _upgrade_config(root)
    args = _upgrade_args(root, config, ref_override=ref_override)
    profile_rel = args.profile if args.profile not in ("", "auto") else "profiles/change-harness.json"
    profile_path = root / profile_rel
    profile_external_tests = _profile_external_tests(profile_path) if profile_path.is_file() else []
    detection = detect_repository(root)
    detection.python_extras = _resolve_python_extras(
        "auto", _optional_python_extras(root)
    )
    contents = {
        PR_WORKFLOW: render_pr_workflow(
            args,
            profile_rel,
            detection,
            render_verify_setup(detection),
            profile_external_tests,
        ),
        VERDICT_WORKFLOW: render_verdict_workflow(
            args, profile_rel, detection, profile_external_tests
        ),
    }
    changes: list[dict[str, Any]] = []
    for relative, content in contents.items():
        target = root / relative
        payload = content.encode("utf-8")
        after = _workflow_digest(payload)
        if not target.is_file():
            changes.append({"path": relative, "action": "create", "before_digest": None, "after_digest": after})
            continue
        before_bytes = target.read_bytes()
        before = _workflow_digest(before_bytes)
        if before == after and target.read_bytes() == payload:
            changes.append({"path": relative, "action": "unchanged", "before_digest": before, "after_digest": after})
        else:
            changes.append({"path": relative, "action": "update", "before_digest": before, "after_digest": after})
    obsolete = [
        name
        for name in OBSOLETE_WORKFLOW_FILES
        if (root / ".github" / "workflows" / name).is_file()
    ]
    for name in obsolete:
        relative = f".github/workflows/{name}"
        target = root / relative
        changes.append(
            {
                "path": relative,
                "action": "delete",
                "before_digest": _workflow_digest(target.read_bytes()),
                "after_digest": None,
            }
        )
    change_count = sum(1 for item in changes if item["action"] != "unchanged")
    return {
        "schema": WORKFLOW_UPGRADE_SCHEMA,
        "state": "up_to_date" if change_count == 0 else "upgrade_available",
        "current_template_version": WORKFLOW_TEMPLATE_VERSION,
        "ref": args.ref,
        "changes": changes,
        "change_count": change_count,
        "notes": [
            "Only generated thin-caller workflow files are created/replaced; obsolete inline/reusable workflow files are removed.",
            "consumer-owned profile, config, root, App IDs, secrets, and ruleset settings are not modified.",
            "Apply writes locally only; protected repositories must commit through a normal PR (C0 root approval if workflow policy requires it).",
        ],
        "next_action": "none" if change_count == 0 else "apply_upgrade",
    }


def apply_workflow_upgrade(root: Path, *, ref_override: str | None = None) -> dict[str, Any]:
    """Apply a workflow upgrade plan to workflow files only; idempotent."""

    root = root.resolve()
    plan = plan_workflow_upgrade(root, ref_override=ref_override)
    if plan["state"] == "up_to_date":
        result = dict(plan)
        result["applied"] = False
        result["written"] = []
        return result
    config = _upgrade_config(root)
    args = _upgrade_args(root, config, ref_override=ref_override)
    profile_rel = args.profile if args.profile not in ("", "auto") else "profiles/change-harness.json"
    profile_path = root / profile_rel
    profile_external_tests = _profile_external_tests(profile_path) if profile_path.is_file() else []
    detection = detect_repository(root)
    detection.python_extras = _resolve_python_extras(
        "auto", _optional_python_extras(root)
    )
    contents = {
        PR_WORKFLOW: render_pr_workflow(
            args,
            profile_rel,
            detection,
            render_verify_setup(detection),
            profile_external_tests,
        ),
        VERDICT_WORKFLOW: render_verdict_workflow(
            args, profile_rel, detection, profile_external_tests
        ),
    }
    written: list[str] = []
    all_allowed = set(contents) | {
        f".github/workflows/{name}" for name in OBSOLETE_WORKFLOW_FILES
    }
    for change in plan["changes"]:
        relative = change["path"]
        if relative not in all_allowed:
            raise BootstrapError(f"refusing workflow upgrade path outside allowlist: {relative}")
        target = (root / relative).resolve()
        if root not in target.parents and target != root:
            raise BootstrapError(f"refusing workflow path outside repository: {relative}")
        if change["action"] == "delete":
            if target.is_file():
                target.unlink()
                written.append(relative)
        elif change["action"] in ("create", "update"):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents[relative], encoding="utf-8", newline="\n")
            written.append(relative)
    result = dict(plan)
    result["state"] = "up_to_date"
    result["applied"] = True
    result["written"] = written
    result["next_action"] = "none"
    return result


def _workflow_upgrade_cli(args: argparse.Namespace) -> dict[str, Any]:
    root = Path.cwd().resolve()
    if args.apply_upgrade and args.check_upgrade:
        raise BootstrapError("--check-upgrade and --apply-upgrade are mutually exclusive")
    if args.apply_upgrade:
        return apply_workflow_upgrade(root, ref_override=getattr(args, "ref", None))
    return plan_workflow_upgrade(root, ref_override=getattr(args, "ref", None))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="consumer-init", description=__doc__)
    parser.add_argument(
        "--repo",
        default=None,
        help="GitHub repository, owner/name (default: infer from git remote)",
    )
    parser.add_argument(
        "--mode",
        choices=("shadow", "enforce"),
        default="shadow",
        help="gate policy: start advisory (shadow, default) or blocking (enforce)",
    )
    parser.add_argument(
        "--layout",
        choices=LAYOUTS,
        default=None,
        help=(
            "root layout: which root/ files the tree carries (lightweight: "
            "lightweight-policy.json; full: gates.lock + trust-policy.json). "
            "Independent of --mode. Omitted on a fresh tree with no layout: "
            "key is a hard error and a tree that already carries a root/ or a "
            "layout: key must agree with it. With --layout omitted on a brand-"
            "new tree, the default is lightweight"
        ),
    )
    parser.add_argument(
        "--autonomy",
        choices=("R0", "R1"),
        default="R0",
        help="autonomy ceiling to record (default: R0)",
    )
    parser.add_argument(
        "--author",
        default=None,
        help="author agent identity (default: omit and use the PR principal)",
    )
    parser.add_argument(
        "--reviewers",
        default="",
        help="comma-separated reviewer identities (required for R1)",
    )
    parser.add_argument(
        "--profile",
        default="auto",
        help="auto-detect an existing profile, or write a skeleton at this path",
    )
    parser.add_argument(
        "--root",
        dest="root_mode",
        choices=("existing", "create"),
        default=None,
        help="record an existing root or intent to create one (default: detect)",
    )
    parser.add_argument(
        "--app",
        dest="app_mode",
        choices=("existing", "create"),
        default=None,
        help="record existing Apps or intent to create them (default: detect)",
    )
    parser.add_argument(
        "--runner",
        default="github-hosted",
        help="github-hosted (default) or self-hosted:LABEL",
    )
    parser.add_argument(
        "--trusted-runner",
        default=None,
        help=(
            "optional github-hosted or self-hosted:LABEL for trusted inspect/verify/merge jobs; "
            "omit to preserve an existing selection, or pass same to explicitly fall back to --runner"
        ),
    )
    parser.add_argument(
        "--python-extras",
        default="auto",
        help=(
            "comma-separated optional extras for the test environment "
            "(default: auto, omits external integration extras such as adapters)"
        ),
    )
    parser.add_argument(
        "--ref",
        default=None,
        help=(
            "audited change-harness commit SHA or ref for the reusable workflow callers "
            "(default: reuse change-harness.yaml, else the source HEAD, else main)"
        ),
    )
    parser.add_argument(
        "--distribution-repo",
        default=None,
        help=(
            "public owner/name for the reusable Action distribution "
            "(default: the private harness source repository)"
        ),
    )
    parser.add_argument(
        "--distribution-ref",
        default=None,
        help="ref/SHA for the distribution repo (default: --ref)",
    )
    parser.add_argument(
        "--public-action",
        action="store_true",
        help=(
            "generate callers for the public Action without a MECHANISM_TOKEN "
            "secret; the reusable workflow falls back to github.token"
        ),
    )
    parser.add_argument(
        "--external-tests",
        default="",
        help=(
            "comma-separated modules/case ids excluded from the gate and covered by "
            "dedicated jobs; recorded in the root-signed policy, never auto-detected"
        ),
    )
    parser.add_argument(
        "--risk-policy",
        default="",
        help=(
            "repository-relative path to a consumer policy overlay binding the consumer's "
            "own paths to risk classes; empty uses the factory policy"
        ),
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan and write nothing")
    parser.add_argument("--force", action="store_true", help="overwrite existing generated files")
    parser.add_argument(
        "--check-upgrade",
        action="store_true",
        help="preview generated workflow template upgrade without writing",
    )
    parser.add_argument(
        "--apply-upgrade",
        action="store_true",
        help="apply generated workflow-only upgrade (old inline/reusable files removed)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.check_upgrade or args.apply_upgrade:
            result = _workflow_upgrade_cli(args)
        else:
            result = bootstrap(args)
    except BootstrapError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1
    except OSError as exc:
        print(
            json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, indent=2),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
