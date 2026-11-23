"""Execute a verification profile and emit a unified report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from .artifact import collect_artifacts
from .runtime import run_runtime
from .verification import PhaseResult, VerificationProfile, evaluate, plan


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
) -> dict[str, Any]:
    planned = plan(profile, cadence, risk)
    if not planned.ok:
        report = evaluate(profile, planned, {})
        report["phase_results"] = {}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        return report

    evidence_dir = phase_dir or out.parent / "phases"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, PhaseResult] = {}
    raw: dict[str, Any] = {}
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
