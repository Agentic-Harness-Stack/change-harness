#!/usr/bin/env python3
"""Diff two GitHub ruleset snapshots offline for #672.

The diff is the review step between ``required_check_audit.py`` (what is
configured now) and ``ruleset_plan.py`` (what should be configured). It reads
two JSON snapshots, reports added/removed/changed checks, App bindings, bypass
actors, merge queue, strict policy, and enforcement, and fails closed on
changes that would weaken the verdict/root-approval protection.

This is a read-only review tool. It never calls GitHub, never reads a token or
private key, never writes a ruleset, and never applies a change. Output is
deterministic JSON with sorted keys and contains no paths, timestamps,
environment values, or secrets.

Examples::

    python3 tools/ruleset_diff.py \
        --current /tmp/main-protection.json \
        --desired /tmp/main-protection-plan.json \
        --json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

DIFF_SCHEMA = "change-harness/ruleset-diff/v0.1"
VERDICT_CHECK = "change-harness/verdict"
ROOT_APPROVAL_CHECK = "change-harness/root-approval"
ROOT_APPROVAL_CHECKS = (ROOT_APPROVAL_CHECK, "root-approval")
APP_BOUND_CHECKS = frozenset((VERDICT_CHECK, *ROOT_APPROVAL_CHECKS))
SPEC_KEYS = frozenset(
    {
        "branch",
        "bypass_actors",
        "merge_queue",
        "name",
        "remove_bypass_actors",
        "required_apps",
        "required_checks",
        "strict",
    }
)
RULESET_MARKERS = ("rules", "required_status_checks", "enforce_admins")


class DiffError(RuntimeError):
    """Input cannot be parsed or a diff cannot be produced."""

    def __init__(self, message: str, code: str = "INVALID_DIFF") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class RulesetState:
    checks: dict[str, dict[str, Any]]
    bypass_actors: tuple[dict[str, Any], ...]
    merge_queue: dict[str, Any] | None
    strict_policy: bool | None
    enforcement: str | None


def _load_sibling(module_name: str, filename: str) -> ModuleType:
    path = Path(__file__).resolve().with_name(filename)
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise DiffError(
            f"{filename} cannot be loaded; refusing to diff",
            "DEPENDENCY_UNAVAILABLE",
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=1)
def _audit_module() -> ModuleType:
    return _load_sibling(
        "change_harness_required_check_audit_for_diff", "required_check_audit.py"
    )


@lru_cache(maxsize=1)
def _plan_module() -> ModuleType:
    return _load_sibling("change_harness_ruleset_plan_for_diff", "ruleset_plan.py")


def _is_plan_spec(document: Mapping[str, Any]) -> bool:
    if any(key in document for key in RULESET_MARKERS):
        return False
    return bool(set(document) & SPEC_KEYS)


def _read_json(path: Path, label: str) -> Any:
    if not path.is_file():
        raise DiffError(
            f"{label} input JSON is missing or is not a file",
            f"{label.upper()}_UNREADABLE",
        )
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise DiffError(
            f"{label} input JSON cannot be read: {exc.__class__.__name__}",
            f"{label.upper()}_UNREADABLE",
        ) from None
    if not text.strip():
        raise DiffError(f"{label} input JSON is empty", "MALFORMED_JSON")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise DiffError(
            f"{label} input is not valid JSON: {exc.msg} "
            f"at line {exc.lineno} column {exc.colno}",
            "MALFORMED_JSON",
        ) from None


def _check_payload(check: Any) -> dict[str, Any]:
    return {
        "app_id": check.app_id,
        "app_name": check.app_name,
        "app_slug": check.app_slug,
        "status": check.status,
        "conclusion": check.conclusion,
        "state": check.state,
    }


def _load_state(
    document: Any,
    label: str,
    *,
    allow_spec: bool,
) -> tuple[RulesetState, Mapping[str, Any]]:
    if not isinstance(document, Mapping):
        raise DiffError(
            f"{label} input must be a JSON object", "MALFORMED_INPUT"
        )
    if allow_spec and _is_plan_spec(document):
        plan_tool = _plan_module()
        try:
            document = plan_tool.plan_from_document(document, validate=False)
        except plan_tool.PlanError as exc:
            raise DiffError(f"{label} plan input: {exc}", exc.code) from None

    audit = _audit_module()
    try:
        snapshot = audit.parse_snapshot(document)
    except audit.AuditError as exc:
        raise DiffError(f"{label} input: {exc}", exc.code) from None

    checks: dict[str, dict[str, Any]] = {}
    for check in snapshot.checks:
        if check.name in checks:
            raise DiffError(
                f"{label} input has duplicate required check '{check.name}'",
                "DUPLICATE_REQUIRED_NAME",
            )
        checks[check.name] = _check_payload(check)

    actors = tuple(dict(actor) for actor in snapshot.bypass_actors)
    merge_queue = (
        dict(snapshot.merge_queue) if snapshot.merge_queue is not None else None
    )
    state = RulesetState(
        checks=checks,
        bypass_actors=actors,
        merge_queue=merge_queue,
        strict_policy=snapshot.strict_policy,
        enforcement=snapshot.enforcement,
    )
    return state, document


def _actor_key(actor: Mapping[str, Any]) -> tuple[str, int]:
    return (str(actor["actor_type"]), int(actor["actor_id"]))


def _diff_actors(
    current: Sequence[Mapping[str, Any]],
    desired: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    current_by_key = {_actor_key(actor): dict(actor) for actor in current}
    desired_by_key = {_actor_key(actor): dict(actor) for actor in desired}
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    for key in sorted(desired_by_key):
        if key not in current_by_key:
            added.append(desired_by_key[key])
        elif current_by_key[key] != desired_by_key[key]:
            changed.append(
                {
                    "current": current_by_key[key],
                    "desired": desired_by_key[key],
                }
            )
    for key in sorted(current_by_key):
        if key not in desired_by_key:
            removed.append(current_by_key[key])
    return added, removed, changed


def _check_entry(name: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    return {"name": name, **payload}


def _diff_checks(
    current: Mapping[str, Mapping[str, Any]],
    desired: Mapping[str, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    current_names = set(current)
    desired_names = set(desired)
    added = [
        _check_entry(name, desired[name]) for name in sorted(desired_names - current_names)
    ]
    removed = [
        _check_entry(name, current[name]) for name in sorted(current_names - desired_names)
    ]
    changed: list[dict[str, Any]] = []
    for name in sorted(current_names & desired_names):
        if current[name] != desired[name]:
            changed.append(
                {
                    "name": name,
                    "current": dict(current[name]),
                    "desired": dict(desired[name]),
                }
            )
    return added, removed, changed


def _app_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "app_id": payload["app_id"],
        "app_name": payload["app_name"],
        "app_slug": payload["app_slug"],
    }


def _has_app(payload: Mapping[str, Any]) -> bool:
    return any(
        payload[key] is not None for key in ("app_id", "app_name", "app_slug")
    )


def _diff_apps(
    current: Mapping[str, Mapping[str, Any]],
    desired: Mapping[str, Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    current_names = set(current)
    desired_names = set(desired)
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    for name in sorted(desired_names - current_names):
        if _has_app(desired[name]):
            added.append({"check": name, **_app_payload(desired[name])})
    for name in sorted(current_names - desired_names):
        if _has_app(current[name]):
            removed.append({"check": name, **_app_payload(current[name])})
    for name in sorted(current_names & desired_names):
        before = _app_payload(current[name])
        after = _app_payload(desired[name])
        if before != after:
            changed.append({"check": name, "current": before, "desired": after})
    return {"added": added, "removed": removed, "changed": changed}


def _root_name(checks: Mapping[str, Any]) -> str | None:
    for name in ROOT_APPROVAL_CHECKS:
        if name in checks:
            return name
    return None


def _expected_app(current: RulesetState) -> Any:
    audit = _audit_module()
    app_ids: set[int] = set()
    name: str | None = None
    for check_name in (VERDICT_CHECK, *ROOT_APPROVAL_CHECKS):
        check = current.checks.get(check_name)
        if check is None or check["app_id"] is None:
            continue
        app_ids.add(int(check["app_id"]))
        observed_name = check["app_name"] or check["app_slug"]
        if observed_name is not None:
            name = str(observed_name)
    if len(app_ids) != 1:
        return None
    return audit.ExpectedApp(name=name or "app", app_id=next(iter(app_ids)))


def _coerce_expected_app(value: Any) -> Any:
    """Normalize a caller-supplied expected App binding.

    Accepts an ``ExpectedApp``, a mapping with an id field, an integer App id,
    or the ``NAME/ID`` spelling used by the audit CLI. A malformed override is
    a review error, not a silent fall-back to the current snapshot.
    """

    audit = _audit_module()
    if isinstance(value, audit.ExpectedApp):
        return value
    if not isinstance(value, Mapping) and hasattr(value, "app_id"):
        name = getattr(value, "name", None)
        app_id = getattr(value, "app_id")
        if isinstance(app_id, int) and not isinstance(app_id, bool) and app_id > 0:
            return audit.ExpectedApp(name=str(name or "app"), app_id=app_id)
    if isinstance(value, Mapping):
        name = value.get("name") or value.get("slug")
        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise DiffError(
                "expected_app name must be a non-empty string",
                "INVALID_EXPECTED_APP",
            )
        for key in ("id", "app_id", "integration_id"):
            raw = value.get(key)
            if raw is None:
                continue
            if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
                raise DiffError(
                    "expected_app id must be a positive integer",
                    "INVALID_EXPECTED_APP",
                )
            return audit.ExpectedApp(name=str(name or "app"), app_id=raw)
        raise DiffError(
            "expected_app must carry an id, app_id, or integration_id",
            "INVALID_EXPECTED_APP",
        )
    if isinstance(value, bool):
        raise DiffError(
            "expected_app must be NAME/ID, an App id, or an object",
            "INVALID_EXPECTED_APP",
        )
    if isinstance(value, int):
        if value <= 0:
            raise DiffError(
                "expected_app id must be a positive integer",
                "INVALID_EXPECTED_APP",
            )
        return audit.ExpectedApp(name="app", app_id=value)
    if isinstance(value, str):
        name, separator, identifier = value.rpartition("/")
        if not separator:
            name, identifier = "app", value
        if not name or not identifier.isdigit() or int(identifier) <= 0:
            raise DiffError(
                "expected_app must be NAME/ID with a positive integer id",
                "INVALID_EXPECTED_APP",
            )
        return audit.ExpectedApp(name=name, app_id=int(identifier))
    raise DiffError(
        "expected_app must be NAME/ID, an App id, or an object",
        "INVALID_EXPECTED_APP",
    )


def _desired_audit(
    current: RulesetState,
    desired: RulesetState,
    desired_document: Mapping[str, Any],
    expected_app: Any = None,
) -> dict[str, Any]:
    audit = _audit_module()
    root_name = _root_name(desired.checks) or _root_name(current.checks)
    expected = {VERDICT_CHECK}
    if root_name is not None:
        expected.add(root_name)
    try:
        snapshot = audit.parse_snapshot(desired_document)
    except audit.AuditError as exc:
        return {
            "ok": False,
            "expected_checks": sorted(expected),
            "errors": [{"code": exc.code, "message": str(exc)}],
        }
    binding = _expected_app(current) if expected_app is None else expected_app
    findings = audit.audit(snapshot, tuple(sorted(expected)), binding)
    ordered = sorted(findings, key=lambda finding: (finding.code, finding.message))
    return {
        "ok": not ordered,
        "expected_checks": sorted(expected),
        "errors": [finding.as_dict() for finding in ordered],
    }


def _unsafe_findings(
    current: RulesetState,
    desired: RulesetState,
    *,
    added_actors: Sequence[Mapping[str, Any]],
    changed_actors: Sequence[Mapping[str, Any]],
    strict_policy: Mapping[str, Any],
    merge_queue: Mapping[str, Any],
) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    removed = set(current.checks) - set(desired.checks)

    if VERDICT_CHECK in current.checks and VERDICT_CHECK in removed:
        findings.append(
            {
                "code": "UNSAFE_REMOVE_VERDICT",
                "message": f"required check '{VERDICT_CHECK}' would be removed",
            }
        )
    current_root = _root_name(current.checks)
    if current_root is not None and _root_name(desired.checks) is None:
        findings.append(
            {
                "code": "UNSAFE_REMOVE_ROOT_APPROVAL",
                "message": f"required check '{current_root}' would be removed",
            }
        )

    for actor in added_actors:
        findings.append(
            {
                "code": "UNSAFE_ADD_BYPASS_ACTOR",
                "message": "bypass actor "
                f"{actor['actor_type']} {actor['actor_id']} "
                f"('{actor['bypass_mode']}') would be added",
            }
        )
    for change in changed_actors:
        before = change["current"]
        after = change["desired"]
        findings.append(
            {
                "code": "UNSAFE_CHANGE_BYPASS_ACTOR",
                "message": "bypass actor "
                f"{after['actor_type']} {after['actor_id']} would change "
                f"from '{before['bypass_mode']}' to '{after['bypass_mode']}'",
            }
        )

    if strict_policy["disabled"]:
        findings.append(
            {
                "code": "UNSAFE_STRICT_CHECKS_DISABLED",
                "message": "strict required status checks would be disabled",
            }
        )
    if merge_queue["removed"]:
        findings.append(
            {
                "code": "UNSAFE_MERGE_QUEUE_REMOVED",
                "message": "the merge queue rule would be removed",
            }
        )
    if current.enforcement == "active" and desired.enforcement != "active":
        observed = desired.enforcement or "missing"
        findings.append(
            {
                "code": "UNSAFE_ENFORCEMENT_INACTIVE",
                "message": f"active enforcement would become '{observed}'",
            }
        )

    for name in sorted(set(current.checks) & set(desired.checks)):
        if name not in APP_BOUND_CHECKS:
            continue
        current_app = current.checks[name]["app_id"]
        desired_app = desired.checks[name]["app_id"]
        if current_app is not None and desired_app != current_app:
            observed = "missing" if desired_app is None else str(desired_app)
            findings.append(
                {
                    "code": "UNSAFE_APP_BINDING_DRIFT",
                    "message": f"required check '{name}' App binding would change "
                    f"from {current_app} to {observed}",
                }
            )

    findings.sort(key=lambda finding: (finding["code"], finding["message"]))
    return findings


def diff_ruleset(
    current: Any,
    desired: Any,
    *,
    expected_app: Any = None,
) -> dict[str, Any]:
    """Return a deterministic review of ``desired`` relative to ``current``.

    Both sides accept an exported GitHub ruleset or classic branch-protection
    snapshot. ``desired`` may also be a ``ruleset_plan.py`` spec object; it is
    rendered into a candidate ruleset without applying anything.
    ``expected_app`` overrides the App binding inferred from the current
    snapshot, so a reviewer can pin the adjudicator even when the current
    ruleset has no mandatory-check binding yet.
    """

    binding = None if expected_app is None else _coerce_expected_app(expected_app)
    current_state, _ = _load_state(current, "current", allow_spec=False)
    desired_state, desired_document = _load_state(
        desired, "desired", allow_spec=True
    )

    added_checks, removed_checks, changed_checks = _diff_checks(
        current_state.checks, desired_state.checks
    )
    apps = _diff_apps(current_state.checks, desired_state.checks)
    added_actors, removed_actors, changed_actors = _diff_actors(
        current_state.bypass_actors, desired_state.bypass_actors
    )

    current_queue = current_state.merge_queue is not None
    desired_queue = desired_state.merge_queue is not None
    merge_queue: dict[str, Any] = {
        "current": current_queue,
        "desired": desired_queue,
        "changed": current_state.merge_queue != desired_state.merge_queue,
        "added": desired_queue and not current_queue,
        "removed": current_queue and not desired_queue,
    }
    if current_queue and desired_queue:
        merge_queue["parameters_changed"] = (
            current_state.merge_queue != desired_state.merge_queue
        )

    strict_policy: dict[str, Any] = {
        "current": current_state.strict_policy,
        "desired": desired_state.strict_policy,
        "changed": current_state.strict_policy != desired_state.strict_policy,
        "disabled": desired_state.strict_policy is False
        or (
            current_state.strict_policy is True
            and desired_state.strict_policy is not True
        ),
    }
    enforcement = {
        "current": current_state.enforcement,
        "desired": desired_state.enforcement,
        "changed": current_state.enforcement != desired_state.enforcement,
    }

    unsafe = _unsafe_findings(
        current_state,
        desired_state,
        added_actors=added_actors,
        changed_actors=changed_actors,
        strict_policy=strict_policy,
        merge_queue=merge_queue,
    )
    desired_audit = _desired_audit(
        current_state, desired_state, desired_document, binding
    )

    return {
        "schema": DIFF_SCHEMA,
        "ok": not unsafe and desired_audit["ok"],
        "current": {
            "enforcement": current_state.enforcement,
            "merge_queue": current_queue,
            "strict_policy": current_state.strict_policy,
        },
        "desired": {
            "enforcement": desired_state.enforcement,
            "merge_queue": desired_queue,
            "strict_policy": desired_state.strict_policy,
        },
        "checks": {
            "added": added_checks,
            "removed": removed_checks,
            "changed": changed_checks,
        },
        "added_checks": added_checks,
        "removed_checks": removed_checks,
        "changed_checks": changed_checks,
        "apps": apps,
        "bypass_actors": {
            "added": added_actors,
            "removed": removed_actors,
            "changed": changed_actors,
        },
        "merge_queue": merge_queue,
        "strict_policy": strict_policy,
        "enforcement": enforcement,
        "unsafe": unsafe,
        "desired_audit": desired_audit,
    }


def run_diff_paths(
    current_path: Path,
    desired_path: Path,
    *,
    expected_app: Any = None,
) -> dict[str, Any]:
    current = _read_json(current_path, "current")
    desired = _read_json(desired_path, "desired")
    return diff_ruleset(current, desired, expected_app=expected_app)


def render_text(report: Mapping[str, Any]) -> str:
    lines = [f"ruleset diff: {'PASS' if report.get('ok') else 'FAIL'}"]
    for key, label in (
        ("added_checks", "added checks"),
        ("removed_checks", "removed checks"),
        ("changed_checks", "changed checks"),
    ):
        entries = report.get(key, [])
        names = ", ".join(
            str(entry.get("name")) for entry in entries if isinstance(entry, Mapping)
        )
        lines.append(f"{label}: {names or 'none'}")
    unsafe = report.get("unsafe", [])
    if unsafe:
        lines.append("unsafe changes:")
        for finding in unsafe:
            if isinstance(finding, Mapping):
                lines.append(
                    f"  - {finding.get('code')}: {finding.get('message')}"
                )
    audit = report.get("desired_audit", {})
    if isinstance(audit, Mapping):
        lines.append(f"desired audit: {'PASS' if audit.get('ok') else 'FAIL'}")
        for finding in audit.get("errors", []):
            if isinstance(finding, Mapping):
                lines.append(
                    f"  - {finding.get('code')}: {finding.get('message')}"
                )
    return "\n".join(lines) + "\n"


def _error_report(error: DiffError) -> dict[str, Any]:
    return {
        "schema": DIFF_SCHEMA,
        "ok": False,
        "unsafe": [],
        "desired_audit": {"ok": False, "expected_checks": [], "errors": []},
        "errors": [{"code": error.code, "message": str(error)}],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--desired", type=Path, required=True)
    parser.add_argument(
        "--expected-app",
        help="pin the adjudicator App binding as NAME/ID or a positive id",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        report = run_diff_paths(
            args.current, args.desired, expected_app=args.expected_app
        )
    except DiffError as exc:
        if args.json:
            sys.stdout.write(
                json.dumps(_error_report(exc), indent=2, sort_keys=True) + "\n"
            )
        else:
            sys.stdout.write(f"ruleset diff: FAIL ({exc.code}): {exc}\n")
        return 1

    output = (
        json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.json
        else render_text(report)
    )
    sys.stdout.write(output)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
