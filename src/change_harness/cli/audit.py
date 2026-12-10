"""Read-only decision explainability and observe-only dry runs.

``ch why`` recomputes policy classification for a change and reports stable,
machine-readable reasons.  ``ch observe`` inspects a local git worktree and
summarises the current gate/profile/status without merging or acting.

Both paths are deliberately read-only: they never sign, never write, never
consume a permit, and always report ``authorizes_merge: false``.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

from ..policy import PolicyError, classify, evaluate_git, load_policy
from ..verification.verification import load_profile, plan as plan_verification
from ..verification.verify import digest, verify_documents

WHY_SCHEMA = "change-harness/why/v0.1"
OBSERVE_SCHEMA = "change-harness/observe/v0.1"

_SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}
_RISK_RANK = {"R0": 0, "R1": 1, "R2": 2, "R3": 3, "C0": 4}


class AuditError(RuntimeError):
    """Invalid input for a read-only audit command."""


def _reason(code: str, severity: str, message: str) -> dict[str, str]:
    if severity not in _SEVERITY_ORDER:
        raise ValueError(f"unknown reason severity: {severity}")
    return {"code": code, "severity": severity, "message": message}


def _sorted_reasons(reasons: Iterable[dict[str, str]]) -> list[dict[str, str]]:
    return sorted(
        reasons,
        key=lambda item: (
            _SEVERITY_ORDER[item["severity"]],
            item["code"],
            item["message"],
        ),
    )


def _load_json(path: Path | str, label: str) -> dict[str, Any]:
    target = Path(path)
    try:
        raw = target.read_bytes()
    except FileNotFoundError as exc:
        raise AuditError(f"{label} not found: {target}") from exc
    except OSError as exc:
        raise AuditError(f"{label} cannot be read: {target}: {exc}") from exc
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuditError(f"{label} is not valid JSON: {target}: {exc}") from exc
    if not isinstance(value, dict):
        raise AuditError(f"{label} must be a JSON object: {target}")
    return value


def _load_policy(path: Path | str) -> dict[str, Any]:
    try:
        return load_policy(path)
    except FileNotFoundError as exc:
        raise AuditError(f"policy not found: {path}") from exc
    except OSError as exc:
        raise AuditError(f"policy cannot be read: {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise AuditError(f"policy is not valid JSON: {path}: {exc}") from exc
    except (PolicyError, ValueError) as exc:
        raise AuditError(f"policy is invalid: {path}: {exc}") from exc


def _load_profile(path: Path | str) -> Any:
    try:
        return load_profile(path)
    except FileNotFoundError as exc:
        raise AuditError(f"verification profile not found: {path}") from exc
    except OSError as exc:
        raise AuditError(
            f"verification profile cannot be read: {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise AuditError(
            f"verification profile is not valid JSON: {path}: {exc}"
        ) from exc
    except ValueError as exc:
        raise AuditError(
            f"verification profile is invalid: {path}: {exc}"
        ) from exc


def _as_datetime(value: str | datetime | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AuditError(f"now is not a valid ISO-8601 timestamp: {value}") from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed


def _bundle_risk(bundle: dict[str, Any] | None) -> str | None:
    if bundle is None:
        return None
    policy = bundle.get("policy")
    if not isinstance(policy, dict):
        return None
    risk = policy.get("risk_class")
    if isinstance(risk, str) and risk.strip():
        return risk.strip().upper()
    return None


def _permit_risk(permit: dict[str, Any] | None) -> str | None:
    if permit is None:
        return None
    risk = permit.get("risk_class")
    if isinstance(risk, str) and risk.strip():
        return risk.strip().upper()
    return None


def _collect_paths(
    paths: Iterable[str],
    *,
    repo: Path | str | None,
    base: str | None,
    head: str | None,
    policy: dict[str, Any],
) -> list[str]:
    collected = [str(path) for path in paths]
    provided = [value is not None for value in (repo, base, head)]
    if any(provided) and not all(provided):
        raise AuditError("--repo, --base and --head must be provided together")
    if repo is not None:
        repo_path = Path(str(repo))
        if not repo_path.is_dir():
            raise AuditError(f"repository path not found: {repo_path}")
        try:
            diff = evaluate_git(repo_path, str(base), str(head), policy)
        except (AttributeError, TypeError, KeyError) as exc:
            raise AuditError(f"policy is malformed: {exc}") from exc
        collected.extend(str(path) for path in diff["paths"])
    if not collected:
        raise AuditError(
            "no changed paths: pass --path or --repo/--base/--head"
        )
    return sorted({path for path in collected})


def _plan(
    profile: Any, risk: str, cadence: str = "merge"
) -> tuple[Any | None, str | None]:
    try:
        return plan_verification(profile, cadence, risk), None
    except ValueError as exc:
        return None, str(exc)


def _profile_summary(
    path: Path | str,
    profile: Any,
    risk: str,
    planned: Any,
    cadence: str,
) -> dict[str, Any]:
    return {
        "path": Path(str(path)).as_posix(),
        "available": True,
        "project": profile.project,
        "cadence": cadence,
        "risk": risk,
        "selected": list(planned.selected),
        "required": list(planned.required),
        "missing": list(planned.missing),
        "blocked": planned.blocked,
        "reason": planned.reason,
        "autonomy_ceiling": profile.autonomy_ceiling,
    }


def _document_errors(
    change_id: str,
    bundle: dict[str, Any] | None,
    permit: dict[str, Any] | None,
    now: datetime | None,
    reasons: list[dict[str, str]],
) -> tuple[bool, list[str]]:
    """Compare the supplied artefacts with the requested change.

    ``change_id`` mismatches and structural verification errors are appended
    to the caller's ``reasons`` list, preserving the original reason chain.
    The returned flags drive the advisory result; nothing else is mutated.
    """
    document_error = False
    for label, document in (("bundle", bundle), ("permit", permit)):
        if document is None:
            continue
        if document.get("change_id") != change_id:
            document_error = True
            reasons.append(
                _reason(
                    "document.change_mismatch",
                    "error",
                    f"{label} change_id {document.get('change_id')!r} "
                    f"does not match requested change {change_id!r}",
                )
            )

    structural_errors: list[str] = []
    if bundle is not None and permit is not None:
        try:
            structural_errors = verify_documents(bundle, permit, now=now)
        except (AttributeError, TypeError, KeyError) as exc:
            raise AuditError(
                f"evidence bundle or permit is malformed: {exc}"
            ) from exc
    for message in structural_errors:
        reasons.append(_reason("verify.error", "error", message))
    return document_error, structural_errors


def _profile_plan(
    path: Path | str,
    profile: Any,
    risk: str,
    reasons: list[dict[str, str]],
) -> tuple[dict[str, Any] | None, bool]:
    """Plan verification for one profile and append its reasons.

    ``explain_decision`` and ``observe_repo`` used to carry this block twice,
    verbatim. The surrounding presence/availability checks stay in the callers;
    this helper owns only the plan, its summary and its blocked/missing reasons.
    """
    planned, unavailable = _plan(profile, risk)
    if planned is None:
        profile_summary: dict[str, Any] | None = {
            "path": Path(str(path)).as_posix(),
            "available": False,
            "reason": unavailable,
        }
        reasons.append(
            _reason("profile.plan_unavailable", "warning", unavailable or "")
        )
        return profile_summary, False
    profile_summary = _profile_summary(path, profile, risk, planned, "merge")
    profile_blocked = False
    if planned.blocked:
        profile_blocked = True
        reasons.append(_reason("profile.plan_blocked", "error", planned.reason))
    elif planned.missing:
        profile_blocked = True
        reasons.append(
            _reason(
                "profile.plan_missing",
                "error",
                "missing required phases: " + ", ".join(planned.missing),
            )
        )
    return profile_summary, profile_blocked


def explain_decision(
    change: str,
    *,
    policy_path: Path | str,
    bundle_path: Path | str | None = None,
    permit_path: Path | str | None = None,
    paths: Iterable[str] = (),
    repo: Path | str | None = None,
    base: str | None = None,
    head: str | None = None,
    profile_path: Path | str | None = None,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Explain a decision by recomputing policy risk from first principles.

    The returned document is advisory only.  It never authorizes a merge and
    is derived solely from the caller-supplied artefacts plus read-only git.
    """

    change_id = (change or "").strip()
    if not change_id:
        raise AuditError("change id is required")

    policy = _load_policy(policy_path)
    bundle = _load_json(bundle_path, "evidence bundle") if bundle_path else None
    permit = _load_json(permit_path, "merge permit") if permit_path else None
    current = _as_datetime(now)
    reasons: list[dict[str, str]] = []

    document_error, structural_errors = _document_errors(
        change_id, bundle, permit, current, reasons
    )

    bundle_risk = _bundle_risk(bundle)
    permit_risk = _permit_risk(permit)
    declared = {
        source: risk
        for source, risk in (("bundle", bundle_risk), ("permit", permit_risk))
        if risk is not None
    }

    source_paths = _collect_paths(
        paths, repo=repo, base=base, head=head, policy=policy
    )
    if repo is not None:
        reasons.append(
            _reason(
                "paths.git_diff",
                "info",
                f"resolved changed paths from {base}..{head} in {repo}",
            )
        )
    try:
        decision = classify(source_paths, policy)
    except (AttributeError, TypeError, KeyError) as exc:
        raise AuditError(f"policy is malformed: {exc}") from exc
    recomputed = decision["risk"]

    mismatched = sorted(
        source for source, risk in declared.items() if risk != recomputed
    )
    if not declared:
        reasons.append(
            _reason(
                "policy.declared_missing",
                "warning",
                "no declared risk_class in the supplied bundle or permit",
            )
        )
    elif mismatched:
        reasons.append(
            _reason(
                "policy.risk_mismatch",
                "error",
                "declared risk "
                f"{', '.join(f'{source}={declared[source]}' for source in mismatched)} "
                f"does not match recomputed {recomputed}",
            )
        )
    else:
        reasons.append(
            _reason(
                "policy.risk_match",
                "info",
                f"declared and recomputed risk agree on {recomputed}",
            )
        )
    reasons.append(
        _reason(
            "policy.decision",
            "info",
            f"recomputed {recomputed}: {decision['decision']}",
        )
    )

    profile_summary: dict[str, Any] | None = None
    profile_blocked = False
    if profile_path is not None:
        profile = _load_profile(profile_path)
        profile_summary, blocked = _profile_plan(
            profile_path, profile, recomputed, reasons
        )
        profile_blocked = blocked

    if mismatched:
        result = "MISMATCH"
    elif structural_errors or document_error:
        result = "INVALID"
    elif profile_blocked:
        result = "BLOCKED"
    else:
        result = "EXPLAINED"

    reasons.append(
        _reason(
            "merge.not_authorized",
            "info",
            "explainability output does not authorize a merge",
        )
    )
    exit_code = 0 if result == "EXPLAINED" else 1
    return {
        "schema": WHY_SCHEMA,
        "mode": "explain",
        "change": change_id,
        "ok": result == "EXPLAINED",
        "result": result,
        "read_only": True,
        "authorizes_merge": False,
        "inputs": {
            "bundle": str(bundle_path) if bundle_path is not None else None,
            "permit": str(permit_path) if permit_path is not None else None,
            "policy": str(policy_path),
            "profile": str(profile_path) if profile_path is not None else None,
            "bundle_digest": digest(bundle) if bundle is not None else None,
            "permit_digest": digest(permit) if permit is not None else None,
            "policy_digest": decision["policy_digest"],
        },
        "declared": {
            "bundle_risk": bundle_risk,
            "permit_risk": permit_risk,
        },
        "policy": {
            "risk": recomputed,
            "risk_matches_declared": not mismatched and bool(declared),
            "c0": decision["c0"],
            "decision": decision["decision"],
            "profile": decision.get("profile"),
            "autonomy": decision.get("autonomy"),
            "paths": decision["paths"],
            "matched_paths": decision["matched_paths"],
            "policy_digest": decision["policy_digest"],
        },
        "verification": {
            "structural_checked": bundle is not None and permit is not None,
            "structural_ok": not structural_errors,
            "errors": list(structural_errors),
        },
        "profile": profile_summary,
        "reasons": _sorted_reasons(reasons),
        "exit_code": exit_code,
    }


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit={result.returncode}"
        raise AuditError(f"git {' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def _git_optional(repo: Path, *args: str) -> str | None:
    try:
        return _git(repo, *args)
    except AuditError:
        return None


def _working_tree_changed(repo: Path, *args: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode not in (0, 1):
        detail = result.stderr.strip() or f"exit={result.returncode}"
        raise AuditError(f"git {' '.join(args)} failed: {detail}")
    return result.returncode == 1


def _discover_policy(repo: Path) -> Path | None:
    preferred = repo / "policies" / "change-harness.policy.json"
    if preferred.is_file():
        return preferred
    directory = repo / "policies"
    if directory.is_dir():
        candidates = sorted(directory.glob("*.policy.json"))
        if len(candidates) == 1:
            return candidates[0].resolve()
    return None


def _safe_profile_path(repo: Path, name: str) -> Path | None:
    """Resolve a policy-named profile without allowing it outside profiles/."""

    value = name.strip()
    if not value or value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", value):
        return None
    if ":" in value:
        return None
    parts = re.split(r"[\\/]+", value)
    if any(part in {"", ".", ".."} for part in parts):
        return None
    try:
        base = (repo / "profiles").resolve()
        candidate = (base / f"{value}.json").resolve()
        candidate.relative_to(base)
    except (OSError, ValueError):
        return None
    return candidate if candidate.is_file() else None


def _discover_profile(
    repo: Path, policy: dict[str, Any] | None
) -> Path | None:
    name = policy.get("profile") if isinstance(policy, dict) else None
    if isinstance(name, str) and name.strip():
        candidate = _safe_profile_path(repo, name)
        if candidate is not None:
            return candidate
    preferred = repo / "profiles" / "change-harness.json"
    if preferred.is_file():
        return preferred.resolve()
    directory = repo / "profiles"
    if directory.is_dir():
        candidates = sorted(
            path
            for path in directory.glob("*.json")
            if not path.name.endswith(".example.json")
        )
        if len(candidates) == 1:
            return candidates[0].resolve()
    return None


def _observe_git(
    repo: Path | str,
    *,
    base: str | None,
    head: str | None,
) -> tuple[Path, str, str, bool, str | None, str | None]:
    """Collect the read-only git facts for an observe run.

    Behaviour-preserving extraction of the first concern of ``observe_repo``:
    worktree validation, head/branch/dirty detection, and base resolution.
    The commands, their order, and every failure message are unchanged.
    """
    repo_path = Path(str(repo))
    if not repo_path.is_dir():
        raise AuditError(f"repository path not found: {repo_path}")
    if _git_optional(repo_path, "rev-parse", "--is-inside-work-tree") != "true":
        raise AuditError(f"not a git worktree: {repo_path}")

    head_sha = _git_optional(
        repo_path, "rev-parse", "--verify", head or "HEAD"
    )
    if head_sha is None:
        raise AuditError(f"head ref cannot be resolved: {head or 'HEAD'}")
    branch = _git_optional(repo_path, "rev-parse", "--abbrev-ref", "HEAD") or ""
    dirty = (
        _working_tree_changed(repo_path, "diff", "--quiet", "--")
        or _working_tree_changed(repo_path, "diff", "--cached", "--quiet", "--")
        or bool(
            _git_optional(repo_path, "ls-files", "--others", "--exclude-standard")
        )
    )

    base_ref = base
    base_sha: str | None = None
    if base_ref is None:
        for candidate in ("origin/main", "main"):
            resolved = _git_optional(repo_path, "rev-parse", "--verify", candidate)
            if resolved:
                base_ref = candidate
                base_sha = resolved
                break
    else:
        base_sha = _git_optional(repo_path, "rev-parse", "--verify", base_ref)
        if base_sha is None:
            raise AuditError(f"base ref cannot be resolved: {base_ref}")

    return repo_path, head_sha, branch, dirty, base_ref, base_sha


def _observe_policy(
    repo_path: Path,
    base_sha: str | None,
    head_sha: str,
    policy_file: Path | None,
    reasons: list[dict[str, str]],
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
    list[str],
    dict[str, Any] | None,
    str | None,
    bool,
]:
    """Behaviour-preserving extraction: load the policy and recompute risk."""
    if policy_file is None:
        reasons.append(
            _reason(
                "policy.missing",
                "warning",
                "no policy specified and none discovered in the repository",
            )
        )
        return None, None, [], None, None, False

    policy = _load_policy(policy_file)
    changed_paths: list[str] = []
    try:
        if base_sha is not None:
            decision = evaluate_git(repo_path, base_sha, head_sha, policy)
            changed_paths = list(decision["paths"])
        else:
            decision = classify([], policy)
    except (AttributeError, TypeError, KeyError) as exc:
        raise AuditError(f"policy is malformed: {exc}") from exc
    risk = decision["risk"]
    ceiling = policy.get("risk_ceiling")
    over_ceiling = (
        isinstance(ceiling, str)
        and ceiling in _RISK_RANK
        and _RISK_RANK.get(risk, 0) > _RISK_RANK[ceiling]
    )
    policy_summary = {
        "path": str(policy_file),
        "profile": decision.get("profile"),
        "autonomy": decision.get("autonomy"),
        "risk_ceiling": ceiling,
        "risk": risk,
        "over_ceiling": over_ceiling,
        "c0": decision["c0"],
        "decision": decision["decision"],
        "paths": decision["paths"],
        "matched_paths": decision["matched_paths"],
        "policy_digest": decision["policy_digest"],
    }
    reasons.append(
        _reason(
            "policy.recomputed",
            "info",
            f"recomputed {risk}: {decision['decision']}",
        )
    )
    return policy, decision, changed_paths, policy_summary, risk, over_ceiling


def _observe_profile(
    repo_path: Path,
    policy: dict[str, Any] | None,
    risk: str | None,
    profile_path: Path | str | None,
    reasons: list[dict[str, str]],
    policy_summary: dict[str, Any] | None,
    over_ceiling: bool,
) -> tuple[dict[str, Any] | None, bool, bool]:
    """Behaviour-preserving extraction: discover the profile and plan it."""
    profile_file = (
        Path(profile_path)
        if profile_path is not None
        else _discover_profile(repo_path, policy)
    )
    if profile_file is None:
        reasons.append(
            _reason(
                "profile.missing",
                "warning",
                "no verification profile specified or discovered",
            )
        )
        return None, False, over_ceiling
    if risk is None:
        reasons.append(
            _reason(
                "profile.unavailable",
                "warning",
                "verification profile needs a policy risk",
            )
        )
        return None, False, over_ceiling
    profile = _load_profile(profile_file)
    # The profile's autonomy_ceiling is this execution subject's grant
    # bound. It is independent of whether a phase set is defined for the
    # risk, so it must be evaluated before the plan lookup: a risk missing
    # from ``profile.risks`` must not bypass the grant ceiling (the
    # ``risk is not defined`` path below is only a warning, not a block).
    profile_ceiling = getattr(profile, "autonomy_ceiling", None)
    if (
        risk != "C0"
        and isinstance(profile_ceiling, str)
        and profile_ceiling in _RISK_RANK
        and _RISK_RANK.get(risk, 0) > _RISK_RANK[profile_ceiling]
    ):
        over_ceiling = True
        if policy_summary is not None:
            policy_summary["over_ceiling"] = True
    profile_summary, blocked = _profile_plan(
        profile_file, profile, risk, reasons
    )
    return profile_summary, blocked, over_ceiling


def _observe_reasons(
    reasons: list[dict[str, str]],
    policy: dict[str, Any] | None,
    risk: str | None,
    over_ceiling: bool,
    base_sha: str | None,
) -> None:
    """Behaviour-preserving extraction: append the fixed status reasons."""
    if risk == "C0":
        reasons.append(
            _reason(
                "policy.c0",
                "error",
                "recomputed risk C0 requires root approval",
            )
        )
    if over_ceiling:
        # over_ceiling is only set in the branch that successfully loaded the
        # policy. Check it explicitly: `assert` is stripped by `python -O`,
        # which would turn a broken invariant into a silent None dereference.
        if policy is None:
            raise AuditError("risk ceiling check requires a loaded policy")
        reasons.append(
            _reason(
                "policy.risk_over_ceiling",
                "error",
                f"recomputed risk {risk} exceeds policy risk ceiling "
                f"{policy.get('risk_ceiling')}",
            )
        )
    if base_sha is None:
        reasons.append(
            _reason(
                "git.base_missing",
                "warning",
                "no base ref resolved; changed paths were not computed",
            )
        )
    reasons.append(
        _reason(
            "merge.not_performed",
            "info",
            "observe mode does not execute a merge or external action",
        )
    )


def observe_repo(
    repo: Path | str,
    *,
    policy_path: Path | str | None = None,
    profile_path: Path | str | None = None,
    base: str | None = None,
    head: str | None = None,
) -> dict[str, Any]:
    """Summarise a local worktree in observe-only mode.

    Only read-only git commands and file reads are used.  No merge, permit,
    signature, ledger, or network action is performed.
    """

    repo_path, head_sha, branch, dirty, base_ref, base_sha = _observe_git(
        repo, base=base, head=head
    )

    reasons: list[dict[str, str]] = []
    policy_file = (
        Path(policy_path) if policy_path is not None else _discover_policy(repo_path)
    )

    policy, decision, changed_paths, policy_summary, risk, over_ceiling = (
        _observe_policy(repo_path, base_sha, head_sha, policy_file, reasons)
    )
    profile_summary, profile_blocked, over_ceiling = _observe_profile(
        repo_path, policy, risk, profile_path, reasons, policy_summary, over_ceiling
    )
    _observe_reasons(reasons, policy, risk, over_ceiling, base_sha)

    blocked = risk == "C0" or profile_blocked or over_ceiling
    attention = (
        policy_summary is None
        or profile_summary is None
        or base_sha is None
        or not profile_summary.get("available", False)
    )
    status = "BLOCKED" if blocked else ("ATTENTION" if attention else "OK")
    profile_ok = bool(
        profile_summary
        and profile_summary.get("available")
        and not profile_summary.get("blocked")
        and not profile_summary.get("missing")
    )
    return {
        "schema": OBSERVE_SCHEMA,
        "mode": "observe",
        "repo": str(repo_path),
        "read_only": True,
        "authorizes_merge": False,
        "executes_merge": False,
        "external_actions": False,
        "status": status,
        "status_reasons": _sorted_reasons(reasons),
        "git": {
            "head_sha": head_sha,
            "branch": branch,
            "dirty": dirty,
            "base_ref": base_ref,
            "base_sha": base_sha,
            "diff_checked": base_sha is not None and policy is not None,
            "changed_paths": changed_paths,
            "changed_count": len(changed_paths),
        },
        "policy": policy_summary,
        "profile": profile_summary,
        "gate": {
            "policy_risk": risk,
            "policy_decision": decision.get("decision") if decision else None,
            "risk_ceiling": policy.get("risk_ceiling") if policy else None,
            "over_ceiling": over_ceiling,
            "profile_ok": profile_ok,
            "requires_root": risk == "C0",
            "authorizes_merge": False,
            "executes_merge": False,
        },
        "exit_code": 1 if status == "BLOCKED" else 0,
    }


def error_document(command: str, message: str) -> dict[str, Any]:
    """Deterministic JSON error document for malformed/missing input."""

    return {
        "schema": WHY_SCHEMA if command == "why" else OBSERVE_SCHEMA,
        "mode": command,
        "ok": False,
        "result": "INVALID_INPUT",
        "status": "ERROR",
        "read_only": True,
        "authorizes_merge": False,
        "executes_merge": False,
        "external_actions": False,
        "errors": [message],
        "exit_code": 2,
    }