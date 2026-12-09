"""Execute a verification profile and emit a unified report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from ..evidence.artifact import collect_artifacts
from .runtime import is_placeholder_command, placeholder_error, run_runtime
from .verification import PhaseResult, VerificationProfile, evaluate, plan


def failure_errors(report: dict[str, Any]) -> list[str]:
    """Explain a failed verification report in operator terms.

    The report is the durable record; this is the same reason rendered for
    stdout so a reader does not have to open the JSON to learn why it failed.
    Every failing report gets at least one sentence: a ``passed: false`` with an
    empty list would be the ambiguous zero the repository rules forbid (the
    caller reports ``ok: false`` and the errors must say what failed).
    """
    errors: list[str] = []
    reason = report.get("reason")
    if isinstance(reason, str) and reason.strip():
        errors.append(f"blocked: {reason.strip()}")
    missing = report.get("missing") or []
    if missing:
        errors.append(
            "required phases not run: " + ", ".join(str(item) for item in missing)
        )
    failed = report.get("failed") or []
    for name in failed:
        detail = ""
        phase_results = report.get("phase_results")
        if isinstance(phase_results, dict):
            entry = phase_results.get(name)
            if isinstance(entry, dict):
                raw = entry.get("detail")
                if isinstance(raw, str):
                    detail = raw.strip()
        errors.append(
            f"phase '{name}' did not pass" + (f" ({detail})" if detail else "")
        )
    artifact_error = report.get("artifact_error")
    if isinstance(artifact_error, str) and artifact_error.strip():
        errors.append(f"artifact evidence rejected: {artifact_error.strip()}")
    if not report.get("passed") and not errors:
        # Fail closed on ambiguity: a red report must always explain itself.
        errors.append(
            "verification did not pass and the report states no reason; "
            "inspect the report for details"
        )
    return errors


def run_profile(
    profile: VerificationProfile,
    *,
    cadence: str,
    risk: str,
    workdir: Path | str = ".",
    head_sha: str | None = None,
    out: Path,
    phase_dir: Path | None = None,
    artifacts: Iterable[Path | str] = (),
    profile_path: Path | str | None = None,
) -> dict[str, Any]:
    planned = plan(profile, cadence, risk)
    if not planned.ok:
        report = evaluate(profile, planned, {})
        report["phase_results"] = {}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        return report

    evidence_dir = phase_dir or out.parent / "phases"
    results: dict[str, PhaseResult] = {}
    raw: dict[str, Any] = {}
    # A generator placeholder is a to-do, not a command. Executing it reports a
    # shell error that reads like a broken build, so a first verify was always
    # red and never said why. The whole plan is checked BEFORE the first phase
    # runs: with a real ``static`` and a placeholder ``tests``, the old per-phase
    # check ran static first, wrote evidence, and only then failed -- while the
    # message claimed "Nothing was executed". Fail closed on the full selected
    # set, name every unfilled field at once, and let nothing run.
    placeholders = [
        (name, profile.phases[name].command)
        for name in planned.selected
        if is_placeholder_command(profile.phases[name].command)
    ]
    if placeholders:
        raise ValueError(
            " ".join(
                placeholder_error(name, command, Path(profile_path or "<profile>"))
                for name, command in placeholders
            )
        )
    evidence_dir.mkdir(parents=True, exist_ok=True)
    for name in planned.selected:
        phase = profile.phases[name]
        result = run_runtime(
            phase.command,
            out=evidence_dir / f"{name}.json",
            cwd=workdir,
            timeout=phase.timeout,
            head_sha=head_sha,
            junit=Path(workdir) / phase.junit if phase.junit else None,
        )
        passed = bool(result["passed"])
        detail = "" if passed else f"exit={result['exit_code']} timed_out={result['timed_out']}"
        results[name] = PhaseResult(name, passed, detail)
        raw[name] = result

    artifact_error = ""
    try:
        artifact_manifest = collect_artifacts(
            artifacts,
            head_sha=head_sha,
        )
    except ValueError as exc:
        artifact_manifest = None
        artifact_error = str(exc)
    report = evaluate(profile, planned, results)
    if artifact_manifest is not None:
        report["artifact_manifest"] = artifact_manifest.to_dict()
        report["artifact_digest"] = artifact_manifest.digest
    else:
        report["artifact_error"] = artifact_error
        report["passed"] = False
    report["phase_results"] = {
        name: {"passed": result.passed, "detail": result.detail} for name, result in results.items()
    }
    report["runtime"] = raw
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
    return report
