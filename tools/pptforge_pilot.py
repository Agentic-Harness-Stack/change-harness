#!/usr/bin/env python
"""Read-only PPTForge pilot inspection harness.

The harness answers one question: if PPTForge were onboarded today, what would
the product see and what would still block R3?  It performs local file and git
reads only.  It never writes, never calls GitHub, never reads key material, and
never claims R3 is live.

The report contains:

* the current commit and commit date, when the tree is a git checkout;
* detected language, tooling, workflow matrices and existing required checks;
* an :mod:`change_harness.adoption` plan built from workflow declarations
  (required / retire / advisory / conflicts);
* the :mod:`change_harness.review.r3` offline preflight result and blockers;
* a dry-run checklist that classifies R0 docs, R1 tests, R2 source and a C0
  root/policy attempt with the product's policy engine.

Usage::

    python tools/pptforge_pilot.py --repo /path/to/repo
    python tools/pptforge_pilot.py --repo /path/to/repo --json
    python tools/pptforge_pilot.py --repo /path/to/repo --require-ready

Exit codes: ``0`` when inspection completed (even if R3 is blocked), ``1``
with ``--require-ready`` when R3 is not ready, ``2`` when the repository cannot
be inspected.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from change_harness import adoption, consumer_config, policy
from change_harness.review import r3

SCHEMA = "change-harness/pptforge-pilot-inspection/v0.1"
_MATRIX_KEYS = (
    "python-version",
    "python",
    "node-version",
    "node",
    "go",
    "rust",
    "java",
    "ruby",
)
_LANGUAGE_MARKERS = (
    ("python", ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt")),
    ("javascript", ("package.json", "tsconfig.json")),
    ("go", ("go.mod",)),
    ("rust", ("Cargo.toml",)),
    ("java", ("pom.xml", "build.gradle", "build.gradle.kts")),
    ("ruby", ("Gemfile",)),
    ("php", ("composer.json",)),
)
_TOOL_MARKERS: dict[str, tuple[str, ...]] = {
    "ruff": ("ruff",),
    "mypy": ("mypy",),
    "pytest": ("pytest",),
    "coverage": ("coverage",),
    "tox": ("tox",),
    "nox": ("nox",),
    "npm": ("npm ",),
    "yarn": ("yarn",),
    "pnpm": ("pnpm",),
    "cargo": ("cargo ",),
    "go": ("go test", "go build"),
    "make": ("make ",),
    "pptforge": ("pptforge ",),
    "hatch": ("hatch ",),
}
_CHECK_TOOLS = ("ruff", "mypy", "pytest", "coverage", "tox", "nox")
_KNOWN_TOOLS = frozenset(
    {
        *_CHECK_TOOLS,
        "black",
        "isort",
        "hatchling",
        "setuptools",
        "poetry",
        "uv",
        "pdm",
        "flit",
    }
)
_SCENARIOS = (
    ("R0", "docs-only change", ("docs/README.md",), "R0"),
    ("R1", "test-only change", ("tests/test_sample.py",), "R1"),
    ("R2", "ordinary source change", ("src/pptforge/sample.py",), "R2"),
    (
        "C0",
        "root/policy attempt",
        ("root/authority.yaml", "policies/change-harness.policy.json"),
        "C0",
    ),
)
_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "C0": 4}


class PilotInspectionError(ValueError):
    """The repository cannot be inspected."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _run_git(root: Path, *args: str) -> str | None:
    """Run one local, read-only git command. No network verbs are used."""

    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    value = completed.stdout.strip()
    return value or None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return None


def _load_pyproject(root: Path) -> dict[str, Any] | None:
    path = root / "pyproject.toml"
    text = _read_text(path)
    if text is None:
        return None
    try:
        document = tomllib.loads(text)
    except ValueError:
        return None
    return document if isinstance(document, dict) else None


def _load_consumer_config(
    root: Path,
) -> tuple[consumer_config.ConsumerConfig | None, str | None]:
    path = root / "change-harness.yaml"
    if not path.is_file():
        return None, None
    try:
        config = consumer_config.load_config(path, require_repository=False)
    except consumer_config.ConsumerConfigError as exc:
        return None, str(exc)
    return config, None


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-._")
    if not cleaned:
        return "repo"
    if not cleaned[0].isalnum():
        return f"repo-{cleaned}"
    return cleaned


def _identify_repo(
    root: Path, config: consumer_config.ConsumerConfig | None
) -> tuple[str, str]:
    remote = _run_git(root, "remote", "get-url", "origin")
    if remote is None:
        names = _run_git(root, "remote")
        if names:
            first = names.splitlines()[0].strip()
            if first:
                remote = _run_git(root, "remote", "get-url", first)
    if remote:
        parsed = consumer_config.parse_github_remote(remote)
        if parsed is not None:
            return parsed, "git-remote"
    if config is not None and config.repository:
        return config.repository, "change-harness.yaml"
    return f"local/{_slug(root.name)}", "directory-name"


def _current_branch(
    root: Path, config: consumer_config.ConsumerConfig | None
) -> str:
    if config is not None:
        return config.branch
    branch = _run_git(root, "symbolic-ref", "--short", "HEAD")
    return branch or "main"


def _commit(root: Path) -> dict[str, str] | None:
    sha = _run_git(root, "rev-parse", "--verify", "HEAD")
    if sha is None:
        return None
    date = _run_git(root, "log", "-1", "--format=%cI", "HEAD")
    item = {"sha": sha, "short": sha[:12]}
    if date is not None:
        item["date"] = date.replace("+00:00", "Z")
    return item


def _project_table(pyproject: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(pyproject, Mapping):
        return {}
    project = pyproject.get("project")
    return project if isinstance(project, Mapping) else {}


def _detect_language(
    root: Path, pyproject: Mapping[str, Any] | None
) -> dict[str, Any]:
    detected: list[str] = []
    evidence: list[str] = []
    for language, names in _LANGUAGE_MARKERS:
        for name in names:
            if (root / name).is_file():
                detected.append(language)
                evidence.append(name)
                break
    project = _project_table(pyproject)
    requires = project.get("requires-python")
    name = project.get("name")
    return {
        "primary": detected[0] if detected else "unknown",
        "detected": detected,
        "package": name if isinstance(name, str) else None,
        "requires_python": requires if isinstance(requires, str) else None,
        "evidence": sorted(set(evidence)),
        "has_source_directory": (root / "src").is_dir(),
        "has_tests_directory": (root / "tests").is_dir(),
    }


def _tools_in_commands(commands: Sequence[str]) -> set[str]:
    found: set[str] = set()
    for command in commands:
        lowered = command.lower()
        for name, needles in _TOOL_MARKERS.items():
            if any(needle in lowered for needle in needles):
                found.add(name)
    return found


def _dependency_names(values: Any) -> set[str]:
    names: set[str] = set()
    if not isinstance(values, (list, tuple)):
        return names
    for value in values:
        if not isinstance(value, str):
            continue
        base = re.split(r"[<>=!~\[ ;]", value.strip(), maxsplit=1)[0].lower()
        if base:
            names.add(base)
    return names


def _heredoc_marker(line: str) -> str | None:
    match = re.search(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", line)
    return match.group(2) if match else None


def _parse_workflow_commands(text: str) -> dict[str, list[str]]:
    """Extract job-level ``run`` lines, including ``- run:`` step entries."""

    commands: dict[str, list[str]] = {}
    job: str | None = None
    run_indent: int | None = None
    heredoc: str | None = None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if heredoc is not None:
            if stripped == heredoc:
                heredoc = None
            continue
        if indent == 2 and stripped.endswith(":") and not stripped.startswith("-"):
            job = stripped[:-1].strip()
            run_indent = None
            continue
        if job is None:
            continue
        if run_indent is not None and indent > run_indent:
            commands.setdefault(job, []).append(stripped)
            heredoc = _heredoc_marker(stripped)
            continue
        run_indent = None
        match = re.match(r"(?:-\s*)?run:\s*(.*)$", stripped)
        if match is None:
            continue
        remainder = match.group(1).strip()
        commands.setdefault(job, [])
        if remainder and remainder not in {"|", ">", "|-", ">-", "|+", ">+"}:
            commands[job].append(remainder)
            heredoc = _heredoc_marker(remainder)
        else:
            run_indent = indent
    return commands


def _workflow_commands(root: Path) -> dict[str, list[str]]:
    directory = root / ".github" / "workflows"
    result: dict[str, list[str]] = {}
    if not directory.is_dir():
        return result
    for path in sorted(directory.glob("*.y*ml")):
        text = _read_text(path)
        if text is None:
            continue
        for job, lines in _parse_workflow_commands(text).items():
            result.setdefault(job, []).extend(lines)
    return result


def _detect_tooling(
    jobs: Sequence[adoption.WorkflowJob],
    pyproject: Mapping[str, Any] | None,
    matrices: Mapping[str, Mapping[str, Sequence[str]]],
    commands: Mapping[str, Sequence[str]],
) -> dict[str, Any]:
    tools: set[str] = set()
    tool_table: Mapping[str, Any] = {}
    build_backend: str | None = None
    if isinstance(pyproject, Mapping):
        raw_tools = pyproject.get("tool")
        if isinstance(raw_tools, Mapping):
            tool_table = raw_tools
        raw_build = pyproject.get("build-system")
        if isinstance(raw_build, Mapping):
            backend = raw_build.get("build-backend")
            build_backend = backend if isinstance(backend, str) else None
            tools |= _dependency_names(raw_build.get("requires")) & _KNOWN_TOOLS
    for name in _CHECK_TOOLS:
        if name in tool_table:
            tools.add(name)
    project = _project_table(pyproject)
    tools |= _dependency_names(project.get("dependencies")) & _KNOWN_TOOLS
    optional = project.get("optional-dependencies")
    if isinstance(optional, Mapping):
        for values in optional.values():
            tools |= _dependency_names(values) & _KNOWN_TOOLS
    for raw in tool_table:
        if isinstance(raw, str):
            tools.add(raw.lower())

    workflow_tasks: list[dict[str, Any]] = []
    for job in jobs:
        found = _tools_in_commands(commands.get(job.job, ()))
        if not found:
            continue
        workflow_tasks.append(
            {
                "workflow": job.workflow,
                "job": job.job,
                "tools": sorted(found),
            }
        )
    return {
        "detected": sorted(tools),
        "build_backend": build_backend,
        "workflow_tasks": workflow_tasks,
        "workflow_matrices": {
            str(job): {key: list(values) for key, values in matrix.items()}
            for job, matrix in matrices.items()
        },
    }


def _flow_values(text: str) -> list[str]:
    raw = text.strip()
    if not raw:
        return []
    if raw.startswith("[") and raw.endswith("]"):
        items = raw[1:-1].split(",")
    else:
        items = [raw]
    values: list[str] = []
    for item in items:
        value = item.strip().strip("'\"")
        if value:
            values.append(value)
    return values


def _parse_workflow_matrices(text: str) -> dict[str, dict[str, list[str]]]:
    matrices: dict[str, dict[str, list[str]]] = {}
    job: str | None = None
    matrix_indent: int | None = None
    key_indent: int | None = None
    key: str | None = None

    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if indent == 2 and stripped.endswith(":") and not stripped.startswith("-"):
            job = stripped[:-1].strip()
            matrix_indent = None
            key_indent = None
            key = None
            continue
        if job is None:
            continue
        if stripped == "matrix:":
            matrix_indent = indent
            key_indent = None
            key = None
            continue
        if matrix_indent is None:
            continue
        if indent <= matrix_indent:
            matrix_indent = None
            key_indent = None
            key = None
            continue
        if key_indent is None:
            if ":" not in stripped:
                continue
            name, _, rest = stripped.partition(":")
            name = name.strip()
            if name not in _MATRIX_KEYS:
                continue
            key = name
            values = _flow_values(rest)
            if values:
                matrices.setdefault(job, {})[name] = values
            else:
                key_indent = indent
            continue
        if key is not None and indent > key_indent and stripped.startswith("-"):
            value = stripped[1:].strip().strip("'\"")
            if value:
                matrices.setdefault(job, {}).setdefault(key, []).append(value)
    return matrices


def _workflow_matrices(root: Path) -> dict[str, dict[str, list[str]]]:
    directory = root / ".github" / "workflows"
    result: dict[str, dict[str, list[str]]] = {}
    if not directory.is_dir():
        return result
    for path in sorted(directory.glob("*.y*ml")):
        text = _read_text(path)
        if text is None:
            continue
        for job, matrix in _parse_workflow_matrices(text).items():
            result.setdefault(job, {}).update(matrix)
    return result


def _declared_check_runs(
    root: Path, jobs: Sequence[adoption.WorkflowJob]
) -> tuple[adoption.CheckRun, ...]:
    """Declared workflow jobs as non-live check evidence for the dry-run plan."""

    matrices = _workflow_matrices(root)
    runs: list[adoption.CheckRun] = []
    seen: set[str] = set()
    for job in jobs:
        matrix = matrices.get(job.job) or matrices.get(job.name) or {}
        values: list[str] = []
        for key in _MATRIX_KEYS:
            if key in matrix:
                values = list(matrix[key])
                break
        if not values and matrix:
            first = next(iter(matrix.values()), [])
            values = list(first)
        names = [f"{job.name} ({value})" for value in values] if values else [job.name]
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            runs.append(adoption.CheckRun(name, "declared"))
    return tuple(runs)


def _detect_required_checks(
    root: Path, config: consumer_config.ConsumerConfig | None
) -> tuple[tuple[str, ...], list[str]]:
    checks: list[str] = []
    sources: list[str] = []

    def add(values: Sequence[str], source: str) -> None:
        added = False
        for value in values:
            text = value.strip()
            if text and text not in checks:
                checks.append(text)
                added = True
        if added:
            sources.append(source)

    protection_json = root / ".github" / "branch-protection.json"
    text = _read_text(protection_json)
    if text is not None:
        try:
            document = json.loads(text)
        except ValueError:
            document = None
        required = document.get("required_status_checks") if isinstance(document, dict) else None
        if isinstance(required, dict):
            names: list[str] = []
            raw_checks = required.get("checks")
            if isinstance(raw_checks, list):
                for item in raw_checks:
                    if isinstance(item, dict) and isinstance(item.get("context"), str):
                        names.append(item["context"])
                    elif isinstance(item, str):
                        names.append(item)
            raw_contexts = required.get("contexts")
            if isinstance(raw_contexts, list):
                names.extend(item for item in raw_contexts if isinstance(item, str))
            add(names, ".github/branch-protection.json")

    script = root / "ops" / "branch-protection.sh"
    script_text = _read_text(script)
    if script_text is not None:
        names = re.findall(r'"context"\s*:\s*"([^"]+)"', script_text)
        for group in re.findall(r'"contexts"\s*:\s*\[([^\]]*)\]', script_text):
            names.extend(re.findall(r'"([^"]+)"', group))
        add(names, "ops/branch-protection.sh")

    if config is not None:
        add(config.required_checks, "change-harness.yaml")
    return tuple(checks), sources


def _load_builtin_policy() -> dict[str, Any] | None:
    candidate = policy.BUILTIN_POLICY_DIR / "default.policy.json"
    if not candidate.is_file():
        return None
    try:
        return policy.load_policy(candidate)
    except (OSError, ValueError, policy.PolicyError):
        return None


def _fallback_risk(path: str) -> str:
    value = path.replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    if value.startswith(
        ("root/", "policies/", "profiles/", "keys/", "secrets/", ".github/")
    ):
        return "C0"
    if value in {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "Makefile",
        ".env",
    }:
        return "C0"
    if value.startswith("docs/") or value.endswith((".md", ".mdx", ".rst", ".txt")):
        return "R0"
    if value.startswith(("tests/", "test/")) or "/tests/" in value:
        return "R1"
    if value.startswith(("src/", "lib/", "app/", "scripts/")):
        return "R2"
    if value.startswith(("deploy/", "infra/", "release/", "ops/")):
        return "R3"
    return "C0"


def _fallback_classify(paths: Sequence[str]) -> dict[str, Any]:
    resolved = [(path, _fallback_risk(path)) for path in paths]
    risk = max((value for _, value in resolved), key=_RANK.__getitem__)
    return {
        "risk": risk,
        "c0": risk == "C0",
        "decision": "ESCALATE" if risk == "C0" else "ALLOW_POLICY_ONLY",
        "matched_paths": [path for path, value in resolved if value == risk],
    }


def _pilot_checklist() -> list[dict[str, Any]]:
    builtin = _load_builtin_policy()
    scenarios: list[dict[str, Any]] = []
    for identifier, description, paths, expected in _SCENARIOS:
        classification: Mapping[str, Any] | None = None
        source = "policy.classify(default.policy.json)"
        if builtin is not None:
            try:
                classification = policy.classify(list(paths), builtin)
            except (KeyError, ValueError, policy.PolicyError):
                classification = None
        if classification is None:
            classification = _fallback_classify(paths)
            source = "builtin fallback"
        risk = str(classification["risk"])
        c0 = risk == "C0"
        scenarios.append(
            {
                "id": identifier,
                "description": description,
                "sample_paths": list(paths),
                "expected_risk": expected,
                "risk": risk,
                "decision": classification["decision"],
                "matched_paths": list(classification["matched_paths"]),
                "status": "classified" if risk == expected else "unexpected",
                "outcome": "refused_without_root" if c0 else "would_proceed",
                "source": source,
                "note": "dry run only; no change is created",
            }
        )
    return scenarios


def _sanitize(value: Any, root: Path) -> Any:
    """Replace the inspected absolute root with a relative marker."""

    if isinstance(value, str):
        for prefix in {str(root), str(root.resolve())}:
            if prefix and prefix != os.sep:
                value = value.replace(prefix + os.sep, "").replace(prefix, ".")
        return value
    if isinstance(value, list):
        return [_sanitize(item, root) for item in value]
    if isinstance(value, tuple):
        return [_sanitize(item, root) for item in value]
    if isinstance(value, dict):
        return {str(key): _sanitize(item, root) for key, item in value.items()}
    return value


def inspect_pilot(repo: Path | str) -> dict[str, Any]:
    """Build a JSON-serializable, read-only pilot inspection report."""

    root = Path(repo).expanduser().resolve()
    if not root.is_dir():
        raise PilotInspectionError(f"repository path is not a directory: {repo}")

    pyproject = _load_pyproject(root)
    jobs = adoption.scan_repository(root)
    config, config_error = _load_consumer_config(root)
    repo_id, repo_source = _identify_repo(root, config)
    branch = _current_branch(root, config)
    required_checks, required_sources = _detect_required_checks(root, config)
    matrices = _workflow_matrices(root)

    plan = adoption.plan(
        adoption.AdoptionInput(
            repo=repo_id,
            branch=branch,
            required_checks=required_checks,
            check_runs=_declared_check_runs(root, jobs),
            workflow_jobs=jobs,
        )
    )
    preflight = r3.preflight(root, repo_id)

    report: dict[str, Any] = {
        "schema": SCHEMA,
        "repo": repo_id,
        "repo_source": repo_source,
        "root": root.name,
        "mode": "dry-run",
        "read_only": True,
        "writes": False,
        "network": False,
        "commit": _commit(root),
        "language": _detect_language(root, pyproject),
        "tooling": _detect_tooling(
            jobs, pyproject, matrices, _workflow_commands(root)
        ),
        "existing_required_checks": {
            "checks": list(required_checks),
            "sources": required_sources,
            "config_error": config_error,
            "note": (
                "ops/branch-protection.sh is detection evidence only; do not run "
                "it. The product-managed ruleset replaces it."
            ),
        },
        "adoption": {
            **plan,
            "evidence": {
                "check_runs": (
                    "declared workflow jobs; dry run only, not live GitHub check runs"
                ),
                "required_checks": required_sources,
            },
        },
        "r3": {
            "status": "READY" if preflight["ready"] else "BLOCKED",
            "ready": preflight["ready"],
            "expected": (
                "READY"
                if preflight["ready"]
                else "BLOCKED until the root kit and live canaries exist"
            ),
            "blocker_ids": [item["id"] for item in preflight["blockers"]],
            "blockers": preflight["blockers"],
            "checks": preflight["checks"],
            "note": preflight["note"],
        },
        "pilot_checklist": _pilot_checklist(),
        "generated_at": _now(),
        "note": (
            "Read-only pilot inspection only; it is not an onboarding, grant, or "
            "R3-live claim."
        ),
    }
    return _sanitize(report, root)


def _summary(report: Mapping[str, Any]) -> str:
    commit = report.get("commit") or {}
    head = commit.get("short") if isinstance(commit, Mapping) else None
    adoption_section = report["adoption"]
    required = [item["name"] for item in adoption_section["required"]]
    retire = [item["name"] for item in adoption_section["retire_from_required"]]
    advisory = [item["name"] for item in adoption_section["advisory"]]
    conflicts = [item["name"] for item in adoption_section["conflicts"]]
    language = report["language"]
    tooling = report["tooling"]
    lines = [
        f"pilot inspection: {report['repo']} @ {head or 'no commit'}",
        "mode: dry-run (read-only, no network, no writes)",
        (
            f"language: {language['primary']}"
            + (
                f" (requires-python {language['requires_python']})"
                if language.get("requires_python")
                else ""
            )
        ),
        f"tools: {', '.join(tooling['detected']) or 'none detected'}",
        f"existing required checks: {', '.join(report['existing_required_checks']['checks']) or 'none'}",
        f"adoption required: {', '.join(required) or 'none'}",
        f"adoption retire: {', '.join(retire) or 'none'}",
        f"adoption advisory: {', '.join(advisory) or 'none'}",
        f"adoption conflicts: {', '.join(conflicts) or 'none'}",
        (
            f"R3 preflight: {report['r3']['status']} "
            f"({len(report['r3']['blockers'])} blockers)"
        ),
    ]
    for blocker in report["r3"]["blockers"]:
        lines.append(f"  - {blocker['id']}: {blocker['detail']}")
    lines.append("pilot checklist:")
    for item in report["pilot_checklist"]:
        lines.append(
            f"  - {item['id']} {item['description']}: "
            f"{item['risk']} ({item['outcome']})"
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="repository path to inspect")
    parser.add_argument("--json", action="store_true", help="print the JSON report")
    parser.add_argument(
        "--require-ready",
        action="store_true",
        help="exit 1 unless the R3 offline preflight is ready",
    )
    args = parser.parse_args(argv)
    try:
        report = inspect_pilot(Path(args.repo))
    except PilotInspectionError as exc:
        print(f"pilot inspection failed: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_summary(report))
    if args.require_ready and not report["r3"]["ready"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
