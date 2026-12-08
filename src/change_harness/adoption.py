"""Adoption plan for existing CI required checks.

The product owns one gate check, ``change-harness/verdict``.  A consumer may
already have CI jobs and required checks.  This module analyzes the repository's
workflows and recent check runs, then produces one transparent plan:

* always require the gate check;
* preserve existing required checks unless they are provably orphaned or
  continue-on-error;
* recommend multi-version/matrix and other hard consumer checks as required;
* keep advisory/automation checks advisory;
* never delete a workflow;
* leave ambiguous checks in ``conflicts`` instead of guessing.

The plan is a proposal.  Applying it is a separate, confirmed action.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping

SCHEMA = "change-harness/adoption-plan/v0.1"
GATE_CHECK = "change-harness/verdict"
_AUTOMATION_NAMES = {
    "failure-ticket",
    "close-ticket",
    "ticket",
    "notify",
    "cleanup",
}
_AUTOMATION_MARKERS = ("ticket", "工单", "notify", "cleanup")


class AdoptionError(ValueError):
    """The adoption plan cannot be built from the supplied evidence."""


@dataclass(frozen=True)
class WorkflowJob:
    workflow: str
    job: str
    name: str
    continue_on_error: bool = False
    commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class CheckRun:
    name: str
    conclusion: str
    status: str = "completed"


@dataclass(frozen=True)
class AdoptionInput:
    repo: str
    required_checks: tuple[str, ...] = ()
    check_runs: tuple[CheckRun, ...] = ()
    workflow_jobs: tuple[WorkflowJob, ...] = ()
    branch: str = "main"
    profile_digest: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _base_check_name(name: str) -> str:
    """Strip GitHub's matrix suffix: ``quality (3.12)`` -> ``quality``."""

    return name.split(" (", 1)[0].strip()


def _is_matrix(name: str) -> bool:
    return " (" in name and name.rstrip().endswith(")")


def _is_automation(name: str) -> bool:
    lower = _base_check_name(name).lower()
    if lower in _AUTOMATION_NAMES:
        return True
    return any(marker in lower for marker in _AUTOMATION_MARKERS)


def _job_index(jobs: Iterable[WorkflowJob]) -> dict[str, WorkflowJob]:
    index: dict[str, WorkflowJob] = {}
    for job in jobs:
        index.setdefault(_base_check_name(job.job), job)
        index.setdefault(_base_check_name(job.name), job)
    return index


def _check_index(runs: Iterable[CheckRun]) -> dict[str, CheckRun]:
    index: dict[str, CheckRun] = {}
    for run in runs:
        index.setdefault(run.name, run)
    return index


def _entry(
    name: str,
    *,
    source: str,
    reason: str,
    job: WorkflowJob | None = None,
    check: CheckRun | None = None,
    evidence: str | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "name": name,
        "source": source,
        "reason": reason,
    }
    if job is not None:
        item["workflow"] = job.workflow
        item["job"] = job.job
        item["continue_on_error"] = job.continue_on_error
    if check is not None:
        item["conclusion"] = check.conclusion
        item["status"] = check.status
    if evidence:
        item["evidence"] = evidence
    return item


def plan(data: AdoptionInput) -> dict[str, Any]:
    """Build a transparent adoption plan from local workflows and checks."""

    if not data.repo or "/" not in data.repo:
        raise AdoptionError("repo must be owner/name")
    jobs = _job_index(data.workflow_jobs)
    checks = _check_index(data.check_runs)
    required: list[dict[str, Any]] = [
        {
            "name": GATE_CHECK,
            "source": "gate",
            "reason": "change-harness owns the admission verdict",
        }
    ]
    retire: list[dict[str, Any]] = []
    advisory: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    preserved_workflows: set[str] = set()
    seen_required: set[str] = {GATE_CHECK}

    existing_required = [
        name for name in data.required_checks if name != GATE_CHECK
    ]
    for name in existing_required:
        job = jobs.get(_base_check_name(name))
        check = checks.get(name)
        if _is_automation(name):
            retire.append(
                _entry(
                    name,
                    source="existing",
                    reason="automation/ticket check is not a merge-quality gate",
                    job=job,
                    check=check,
                )
            )
            continue
        if job is not None and job.continue_on_error:
            retire.append(
                _entry(
                    name,
                    source="existing",
                    reason="required check is continue-on-error in its workflow",
                    job=job,
                    check=check,
                )
            )
            continue
        if job is None and check is None:
            retire.append(
                _entry(
                    name,
                    source="existing",
                    reason="no workflow job or recent check produces this required check",
                )
            )
            continue
        required.append(
            _entry(
                name,
                source="existing",
                reason="existing required check is preserved",
                job=job,
                check=check,
            )
        )
        seen_required.add(name)
        if job is not None:
            preserved_workflows.add(job.workflow)

    for name, check in checks.items():
        if name == GATE_CHECK or name in seen_required or _is_automation(name):
            continue
        job = jobs.get(_base_check_name(name))
        if job is not None and job.continue_on_error:
            advisory.append(
                _entry(
                    name,
                    source="workflow",
                    reason="continue-on-error: keep as advisory",
                    job=job,
                    check=check,
                )
            )
            if job.workflow not in preserved_workflows:
                advisory[-1]["workflow"] = job.workflow
            continue
        if check.status != "completed" or check.conclusion in {"skipped", "neutral"}:
            advisory.append(
                _entry(
                    name,
                    source="check-run",
                    reason=f"not a blocking result ({check.conclusion})",
                    job=job,
                    check=check,
                )
            )
            continue
        if job is None:
            conflicts.append(
                _entry(
                    name,
                    source="check-run",
                    reason="active check has no matching workflow job in this tree",
                    check=check,
                )
            )
            continue
        required.append(
            _entry(
                name,
                source="matrix" if _is_matrix(name) else "workflow",
                reason=(
                    "multi-version/matrix coverage is consumer-specific"
                    if _is_matrix(name)
                    else "active non-advisory PR check is consumer-specific"
                ),
                job=job,
                check=check,
            )
        )
        seen_required.add(name)
        preserved_workflows.add(job.workflow)

    return {
        "schema": SCHEMA,
        "repo": data.repo,
        "branch": data.branch,
        "gate_check": GATE_CHECK,
        "required": required,
        "retire_from_required": retire,
        "advisory": advisory,
        "conflicts": conflicts,
        "preserved_workflows": sorted(preserved_workflows),
        "profile_digest": data.profile_digest,
        "generated_at": _now(),
        "note": "Plan only; applying required checks requires one explicit confirmation.",
    }


def parse_workflow(path: Path) -> list[WorkflowJob]:
    """Heuristically extract job names and job-level continue-on-error.

    GitHub workflow YAML is too rich for the consumer-config parser (expressions,
    block scalars, reusable-workflow jobs).  The adoption planner only needs job
    names, matrix check bases, continue-on-error and optional run commands; this
    line-oriented scanner is deliberately conservative: unknown shapes become
    jobs without continue-on-error and are left for the plan/confirmation.
    """

    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise AdoptionError(f"cannot read workflow {path}: {exc}") from exc
    jobs: list[WorkflowJob] = []
    in_jobs = False
    current: dict[str, Any] | None = None
    current_indent = 0
    run_indent: int | None = None
    run_lines: list[str] = []

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        commands = tuple(line.strip() for line in run_lines if line.strip())
        jobs.append(
            WorkflowJob(
                workflow=str(path),
                job=str(current["job"]),
                name=str(current.get("name") or current["job"]),
                continue_on_error=bool(current.get("continue_on_error")),
                commands=commands,
            )
        )
        current = None

    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if stripped == "jobs:":
            in_jobs = True
            continue
        if not in_jobs:
            continue
        if indent == 0 and stripped != "jobs:":
            flush()
            break
        if indent == 2 and stripped.endswith(":"):
            flush()
            current = {"job": stripped[:-1]}
            current_indent = indent
            run_indent = None
            run_lines = []
            continue
        if current is None:
            continue
        if indent <= current_indent:
            continue
        if stripped.startswith("name:") and indent == 4:
            current["name"] = stripped.split(":", 1)[1].strip().strip("'\"")
            continue
        if stripped.startswith("continue-on-error:") and indent == 4:
            value = stripped.split(":", 1)[1].strip().lower()
            current["continue_on_error"] = value in {"true", "yes", "1"}
            continue
        if stripped.startswith("run:"):
            run_indent = indent
            remainder = stripped.split(":", 1)[1].strip()
            if remainder and remainder not in {"|", ">"}:
                run_lines.append(remainder)
            continue
        if run_indent is not None and indent > run_indent:
            run_lines.append(stripped)
            continue
        run_indent = None
    flush()
    return jobs


def scan_repository(root: Path | str) -> tuple[WorkflowJob, ...]:
    root = Path(root)
    workflows_dir = root / ".github" / "workflows"
    if not workflows_dir.is_dir():
        return ()
    jobs: list[WorkflowJob] = []
    for path in sorted(workflows_dir.glob("*.y*ml")):
        jobs.extend(parse_workflow(path))
    return tuple(jobs)


def load_plan(path: Path | str) -> dict[str, Any]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AdoptionError(f"cannot read adoption plan: {exc}") from exc
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise AdoptionError("not a change-harness adoption plan")
    return document
