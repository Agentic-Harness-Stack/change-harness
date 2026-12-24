#!/usr/bin/env python3
"""Rehearse, review, and refuse a live GitHub ruleset update for #672.

This is the reviewed apply path between ``ruleset_diff.py`` and a live C0
change. It has three modes:

- ``--check`` validates that the desired ruleset keeps the verdict and
  root-approval checks required and App-bound, keeps strict status checks and
  the merge queue, has no bypass actors, and stays actively enforced. It also
  refuses any diff that would weaken those protections.
- ``--package`` exports a deterministic review package: the current and desired
  digests, the diff, the audit, the would-be update request, and a rollback
  plan. It contains no paths, timestamps, environment values, or secrets.
- ``--apply`` builds a request only after the same check passes and requires
  ``--github-repo``, ``--ruleset-id``, ``--token-env``, and ``--confirm``. It
  then sends the request through ``GitHubRulesetAdapter`` from
  ``scripts/ops/github_ruleset_adapter.py``. The token is read only from the named
  environment variable, never printed, and never placed in a URL. A caller can
  still inject an adapter programmatically with ``main(..., adapter=...)``;
  ``apply_ruleset()`` itself never creates an adapter or reads a token.

``build_apply_request(current, desired, confirm=True)`` returns the
deterministic GitHub ruleset update body (``name``, ``target``,
``enforcement``, ``conditions``, ``bypass_actors``, ``rules``) after the same
check passes. ``confirm`` must be ``True`` exactly, so a write-shaped request
cannot be produced by accident.

Examples::

    python3 scripts/ops/ruleset_apply.py \
        --current /tmp/main-protection.json \
        --desired /tmp/main-protection-plan.json \
        --check --json

    python3 scripts/ops/ruleset_apply.py \
        --current /tmp/main-protection.json \
        --desired /tmp/main-protection-plan.json \
        --package /tmp/review-package.json

    python3 scripts/ops/ruleset_apply.py \
        --current /tmp/main-protection.json \
        --desired /tmp/main-protection-plan.json \
        --apply --confirm \
        --github-repo owner/repo \
        --ruleset-id 27826412 \
        --token-env GH_RULESET_TOKEN
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import json
import os
import sys
from collections.abc import Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

CHECK_SCHEMA = "change-harness/ruleset-apply-check/v0.1"
PACKAGE_SCHEMA = "change-harness/ruleset-review-package/v0.1"
APPLY_SCHEMA = "change-harness/ruleset-apply-result/v0.1"
VERDICT_CHECK = "change-harness/verdict"
ROOT_APPROVAL_CHECK = "change-harness/root-approval"
SINGLE_OWNER_PROFILE = "single-owner"
MULTI_CUSTODIAN_PROFILE = "multi-custodian"
# Internal legacy names remain aliases of the canonical profile values.
MINIMAL_PROFILE = SINGLE_OWNER_PROFILE
THRESHOLD_PROFILE = MULTI_CUSTODIAN_PROFILE
ROOT_APPROVAL_CHECKS = (ROOT_APPROVAL_CHECK, "root-approval")
PLAN_SPEC_KEYS = frozenset(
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
RULESET_MARKERS = ("rules", "required_status_checks", "enforcement")
ROLLBACK_STEPS = (
    "Re-export the live ruleset and confirm its digest matches current_digest.",
    "Obtain C0 root approval for the ruleset change before any live write.",
    "If the update must be reverted, PUT the captured current body through the "
    "same reviewed adapter.",
    "Re-export the ruleset and re-run required_check_audit with --expected-app; "
    "record the rollback evidence.",
)


class ApplyError(RuntimeError):
    """The change cannot be checked, packaged, or applied safely."""

    def __init__(self, message: str, code: str = "INVALID_APPLY") -> None:
        super().__init__(message)
        self.code = code


_TOOLS_DIR = Path(__file__).resolve().parents[2] / "tools"


def _load_sibling(module_name: str, filename: str) -> ModuleType:
    """Load a helper from this operator directory or the read-only tools tree."""
    candidates = (
        Path(__file__).resolve().with_name(filename),
        _TOOLS_DIR / filename,
    )
    for path in candidates:
        if not path.is_file():
            continue
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            break
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module
    raise ApplyError(
        f"{filename} cannot be loaded; refusing to apply",
        "DEPENDENCY_UNAVAILABLE",
    )


@lru_cache(maxsize=1)
def _audit_module() -> ModuleType:
    return _load_sibling(
        "change_harness_required_check_audit_for_apply", "required_check_audit.py"
    )


@lru_cache(maxsize=1)
def _plan_module() -> ModuleType:
    return _load_sibling(
        "change_harness_ruleset_plan_for_apply", "ruleset_plan.py"
    )


@lru_cache(maxsize=1)
def _diff_module() -> ModuleType:
    return _load_sibling("change_harness_ruleset_diff_for_apply", "ruleset_diff.py")


@lru_cache(maxsize=1)
def _adapter_module() -> ModuleType:
    return _load_sibling(
        "change_harness_github_ruleset_adapter_for_apply",
        "github_ruleset_adapter.py",
    )


def _is_plan_spec(document: Mapping[str, Any]) -> bool:
    if any(key in document for key in RULESET_MARKERS):
        return False
    return bool(set(document) & PLAN_SPEC_KEYS)


def _read_json(path: Path, label: str) -> Any:
    if not path.is_file():
        raise ApplyError(
            f"{label} input JSON is missing or is not a file",
            f"{label.upper()}_UNREADABLE",
        )
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ApplyError(
            f"{label} input JSON cannot be read: {exc.__class__.__name__}",
            f"{label.upper()}_UNREADABLE",
        ) from None
    if not text.strip():
        raise ApplyError(f"{label} input JSON is empty", "MALFORMED_JSON")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ApplyError(
            f"{label} input is not valid JSON: {exc.msg} "
            f"at line {exc.lineno} column {exc.colno}",
            "MALFORMED_JSON",
        ) from None


def _render_desired(document: Any) -> Mapping[str, Any]:
    if not isinstance(document, Mapping):
        raise ApplyError(
            "desired input must be a JSON object", "MALFORMED_DESIRED"
        )
    if not _is_plan_spec(document):
        return document
    plan = _plan_module()
    try:
        return plan.plan_from_document(document, validate=False)
    except plan.PlanError as exc:
        raise ApplyError(f"desired plan input: {exc}", exc.code) from None


def _parse_ruleset(document: Any, label: str) -> Any:
    audit = _audit_module()
    try:
        snapshot = audit.parse_snapshot(document)
    except audit.AuditError as exc:
        raise ApplyError(f"{label} input: {exc}", exc.code) from None
    if snapshot.source != "ruleset":
        raise ApplyError(
            f"{label} input must be an exported GitHub ruleset, not classic "
            "branch protection; a ruleset update request cannot roll that back",
            f"{label.upper()}_NOT_RULESET",
        )
    return snapshot


def _writable_body(document: Mapping[str, Any], label: str) -> dict[str, Any]:
    plan = _plan_module()
    try:
        return plan.writable_ruleset(document)
    except plan.PlanError as exc:
        raise ApplyError(f"{label} input: {exc}", exc.code) from None


def _normalize_expected_app(value: Any) -> Any:
    audit = _audit_module()
    if value is None:
        return None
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
            raise ApplyError(
                "expected app name must be a non-empty string",
                "INVALID_EXPECTED_APP",
            )
        for key in ("id", "app_id", "integration_id"):
            raw = value.get(key)
            if raw is None:
                continue
            if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
                raise ApplyError(
                    "expected app id must be a positive integer",
                    "INVALID_EXPECTED_APP",
                )
            return audit.ExpectedApp(name=str(name or "app"), app_id=raw)
        raise ApplyError(
            "expected app must carry an id, app_id, or integration_id",
            "INVALID_EXPECTED_APP",
        )
    if isinstance(value, bool):
        raise ApplyError(
            "expected app must be NAME/ID, an App id, or an object",
            "INVALID_EXPECTED_APP",
        )
    if isinstance(value, int):
        if value <= 0:
            raise ApplyError(
                "expected app id must be a positive integer",
                "INVALID_EXPECTED_APP",
            )
        return audit.ExpectedApp(name="app", app_id=value)
    if isinstance(value, str):
        name, separator, identifier = value.rpartition("/")
        if not separator:
            name, identifier = "app", value
        # isdigit() accepts non-ASCII digits ('²' raises in int(), '１' coerces
        # to 1). Only ASCII decimal ids are valid; refuse the rest fail closed.
        if (
            not name
            or not identifier.isascii()
            or not identifier.isdigit()
            or int(identifier) <= 0
        ):
            raise ApplyError(
                "expected app must be NAME/ID with a positive integer id",
                "INVALID_EXPECTED_APP",
            )
        return audit.ExpectedApp(name=name, app_id=int(identifier))
    raise ApplyError(
        "expected app must be NAME/ID, an App id, or an object",
        "INVALID_EXPECTED_APP",
    )


def _ruleset_id(document: Mapping[str, Any]) -> int | None:
    value = document.get("id")
    if value is None:
        return None
    if isinstance(value, str) and value.isascii() and value.isdigit():
        # Only ASCII decimal strings are valid ids; non-ASCII digits such as
        # '１' would be coerced by int() and '²' would raise. Leave them as-is
        # so the type check below refuses them fail closed.
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ApplyError(
            "current ruleset id must be a positive integer when present",
            "INVALID_RULESET_ID",
        )
    return value


def _rule(body: Mapping[str, Any], rule_type: str) -> Mapping[str, Any] | None:
    rules = body.get("rules")
    if not isinstance(rules, list):
        return None
    for rule in rules:
        if isinstance(rule, Mapping) and rule.get("type") == rule_type:
            return rule
    return None


def _conditions(body: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    conditions = body.get("conditions")
    if not isinstance(conditions, Mapping):
        return (), ()
    ref_name = conditions.get("ref_name")
    if not isinstance(ref_name, Mapping):
        return (), ()
    include = ref_name.get("include")
    exclude = ref_name.get("exclude")
    if not isinstance(include, list):
        include = []
    if not isinstance(exclude, list):
        exclude = []
    return (
        tuple(sorted(value for value in include if isinstance(value, str))),
        tuple(sorted(value for value in exclude if isinstance(value, str))),
    )


def _target_changed(
    current_body: Mapping[str, Any], desired_body: Mapping[str, Any]
) -> bool:
    """Refuse only an explicit retarget to a different branch.

    ``~DEFAULT_BRANCH`` and ``~ALL`` are symbolic, so a snapshot that names a
    concrete branch and a plan that names the default branch describe the same
    protection often enough that refusing would be a false positive. An
    explicit branch replaced by a different explicit branch is a change.
    """

    current_include, _ = _conditions(current_body)
    desired_include, _ = _conditions(desired_body)
    if not current_include or not desired_include:
        return False
    current_refs = set(current_include)
    desired_refs = set(desired_include)
    if current_refs & desired_refs:
        return False
    flexible = {"~DEFAULT_BRANCH", "~ALL"}
    return not (current_refs | desired_refs) & flexible


def _desired_profile(desired_snapshot: Any, desired_body: Mapping[str, Any]) -> tuple[str, str | None]:
    desired_by_name = {check.name: check for check in desired_snapshot.checks}
    root_name = next(
        (name for name in ROOT_APPROVAL_CHECKS if name in desired_by_name), None
    )
    if root_name is not None:
        return THRESHOLD_PROFILE, root_name
    pull = _rule(desired_body, "pull_request")
    params = pull.get("parameters") if pull is not None else None
    if isinstance(params, Mapping) and "required_approving_review_count" in params:
        return MINIMAL_PROFILE, None
    return THRESHOLD_PROFILE, None


def _binding_findings(
    desired_snapshot: Any,
    current_snapshot: Any,
    override: Any,
    *,
    profile: str = THRESHOLD_PROFILE,
    root_name: str | None = None,
) -> tuple[Any, str | None, list[dict[str, str]]]:
    audit = _audit_module()
    desired_by_name = {check.name: check for check in desired_snapshot.checks}
    current_by_name = {check.name: check for check in current_snapshot.checks}
    verdict = desired_by_name.get(VERDICT_CHECK)
    findings: list[dict[str, str]] = []
    if verdict is None:
        return override, root_name, findings
    if profile == MINIMAL_PROFILE:
        if verdict.app_id is None:
            findings.append(
                {
                    "code": "APP_BINDING_MISSING",
                    "message": f"required check '{VERDICT_CHECK}' has no app binding",
                }
            )
        binding = override
        if binding is None and verdict.app_id is not None:
            observed_name = verdict.app_name or verdict.app_slug
            if observed_name is None:
                current_verdict = current_by_name.get(VERDICT_CHECK)
                if current_verdict is not None:
                    observed_name = current_verdict.app_name or current_verdict.app_slug
            binding = audit.ExpectedApp(
                name=str(observed_name or "change-harness-adjudicator"),
                app_id=verdict.app_id,
            )
        current_verdict = current_by_name.get(VERDICT_CHECK)
        if current_verdict is not None and current_verdict.app_id is not None:
            if verdict.app_id is None or verdict.app_id != current_verdict.app_id:
                observed = (
                    "missing" if verdict.app_id is None else str(verdict.app_id)
                )
                findings.append(
                    {
                        "code": "APP_BINDING_MISMATCH",
                        "message": f"required check '{VERDICT_CHECK}' would "
                        f"change its App binding from {current_verdict.app_id} to "
                        f"{observed}",
                    }
                )
        return binding, None, findings
    root = desired_by_name.get(root_name) if root_name is not None else None
    if root is None:
        return override, root_name, findings

    if verdict.app_id is None:
        findings.append(
            {
                "code": "APP_BINDING_MISSING",
                "message": f"required check '{VERDICT_CHECK}' has no app binding",
            }
        )
    if root.app_id is None:
        findings.append(
            {
                "code": "APP_BINDING_MISSING",
                "message": f"required check '{root.name}' has no app binding",
            }
        )
    if (
        verdict.app_id is not None
        and root.app_id is not None
        and verdict.app_id != root.app_id
    ):
        findings.append(
            {
                "code": "APP_BINDING_MISMATCH",
                "message": "the verdict and root-approval checks must be bound "
                "to the same adjudicator App; observed "
                f"{verdict.app_id} and {root.app_id}",
            }
        )

    binding = override
    if binding is None and verdict.app_id is not None and verdict.app_id == root.app_id:
        observed_name = (
            verdict.app_name
            or verdict.app_slug
            or root.app_name
            or root.app_slug
        )
        if observed_name is None:
            current_verdict = current_by_name.get(VERDICT_CHECK)
            current_root = current_by_name.get(root_name)
            observed_name = None
            for check in (current_verdict, current_root):
                if check is not None and (check.app_name or check.app_slug):
                    observed_name = check.app_name or check.app_slug
                    break
        binding = audit.ExpectedApp(
            name=str(observed_name or "change-harness-adjudicator"),
            app_id=verdict.app_id,
        )

    for desired_check in (verdict, root):
        current_check = current_by_name.get(desired_check.name)
        if current_check is None or current_check.app_id is None:
            continue
        if (
            desired_check.app_id is None
            or desired_check.app_id != current_check.app_id
        ):
            observed = (
                "missing"
                if desired_check.app_id is None
                else str(desired_check.app_id)
            )
            findings.append(
                {
                    "code": "APP_BINDING_MISMATCH",
                    "message": f"required check '{desired_check.name}' would "
                    f"change its App binding from {current_check.app_id} to "
                    f"{observed}",
                }
            )
    return binding, root_name, findings


def _ledger_ref(document: Any) -> bool:
    if not isinstance(document, Mapping):
        return False
    conditions = document.get("conditions")
    ref_name = conditions.get("ref_name") if isinstance(conditions, Mapping) else None
    include = ref_name.get("include") if isinstance(ref_name, Mapping) else None
    return isinstance(include, list) and "refs/heads/ledger" in include


def _check_ledger_ruleset_change(
    current: Any,
    desired_document: Mapping[str, Any],
    *,
    expected_merger_app: int | None = None,
) -> dict[str, Any]:
    plan = _plan_module()
    audit = _audit_module()
    desired_body = _writable_body(desired_document, "desired")
    current_body: dict[str, Any] | None = None
    current_id: int | None = None
    current_snapshot = None
    if current is not None:
        if not isinstance(current, Mapping):
            raise ApplyError("current input must be a ruleset object", "INVALID_CURRENT")
        if current:
            current_snapshot = _parse_ruleset(current, "current")
            current_id = _ruleset_id(current)
            current_body = _writable_body(current, "current")
            if not _ledger_ref(current_body):
                raise ApplyError(
                    "target change: current ruleset does not target refs/heads/ledger",
                    "TARGET_CHANGED",
                )
            for actor in current_body.get("bypass_actors", []) if isinstance(current_body.get("bypass_actors"), list) else []:
                if isinstance(actor, Mapping) and actor.get("actor_type") == "Integration":
                    actor_id = actor.get("actor_id")
                    if expected_merger_app is None and isinstance(actor_id, int):
                        expected_merger_app = actor_id
                    break
    report = audit.audit_ledger_document(
        desired_body,
        expected_merger_app_id=expected_merger_app,
        branch="ledger",
    )
    errors = _dedupe_sorted(finding.as_dict() for finding in report.errors)
    desired_plan = None
    _ = desired_plan
    request = {
        "method": "POST" if current is None else "PUT",
        "ruleset_id": current_id,
        "body": desired_body,
        "body_digest": plan.ruleset_digest(desired_body),
    }
    rollback = None
    if current_body is not None:
        rollback = {
            "schema": "change-harness/ruleset-rollback/v0.1",
            "method": "PUT",
            "ruleset_id": current_id,
            "body": current_body,
            "body_digest": plan.ruleset_digest(current_body),
            "steps": list(ROLLBACK_STEPS),
        }
    return {
        "schema": CHECK_SCHEMA,
        "kind": "ledger",
        "ok": report.ok,
        "current_digest": plan.ruleset_digest(current_body) if current_body else None,
        "desired_digest": plan.ruleset_digest(desired_body),
        "ruleset_id": current_id,
        "diff": {"ok": report.ok, "changes": [], "unsafe": []},
        "audit": report.as_dict(),
        "request": request,
        "rollback": rollback,
        "errors": errors,
    }


def _structural_findings(
    current_body: Mapping[str, Any],
    desired_body: Mapping[str, Any],
    profile: str = THRESHOLD_PROFILE,
) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []

    if desired_body.get("target") != "branch":
        findings.append(
            {
                "code": "INVALID_TARGET",
                "message": "the desired ruleset target must be 'branch'",
            }
        )
    if desired_body.get("enforcement") != "active":
        findings.append(
            {
                "code": "ENFORCEMENT_INACTIVE",
                "message": "the desired ruleset enforcement must be 'active'",
            }
        )
    actors = desired_body.get("bypass_actors")
    if not isinstance(actors, list) or actors:
        findings.append(
            {
                "code": "BYPASS_ACTORS",
                "message": "the desired ruleset must not carry bypass actors",
            }
        )

    status = _rule(desired_body, "required_status_checks")
    parameters = status.get("parameters") if status is not None else None
    if (
        not isinstance(parameters, Mapping)
        or parameters.get("strict_required_status_checks_policy") is not True
    ):
        findings.append(
            {
                "code": "STRICT_CHECKS_DISABLED",
                "message": "strict required status checks must be enabled",
            }
        )
    if profile != MINIMAL_PROFILE and _rule(desired_body, "merge_queue") is None:
        findings.append(
            {
                "code": "MISSING_MERGE_QUEUE_RULE",
                "message": "the desired ruleset must keep the merge queue rule",
            }
        )
    if _target_changed(current_body, desired_body):
        findings.append(
            {
                "code": "TARGET_CHANGED",
                "message": "the desired ruleset would retarget protection "
                "from one explicit branch to another",
            }
        )
    return findings


def _dedupe_sorted(
    findings: Sequence[Mapping[str, Any]],
) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    ordered: list[dict[str, str]] = []
    for finding in findings:
        code = str(finding.get("code", "INVALID_APPLY"))
        message = str(finding.get("message", ""))
        key = (code, message)
        if key in seen:
            continue
        seen.add(key)
        ordered.append({"code": code, "message": message})
    ordered.sort(key=lambda finding: (finding["code"], finding["message"]))
    return ordered


def check_ruleset_change(
    current: Any,
    desired: Any,
    *,
    expected_app: Any = None,
    expected_merger_app: int | None = None,
) -> dict[str, Any]:
    """Validate a desired ruleset update without touching the network.

    Returns a deterministic report carrying the current/desired digests, the
    diff, the desired audit, the would-be update request, and a rollback plan.
    ``ok`` is true only when the desired document is a strict, actively
    enforced, merge-queue ruleset with no bypass actors and App-bound verdict
    and root-approval checks, and the diff weakens none of that.
    """

    if not isinstance(desired, Mapping):
        raise ApplyError(
            "desired input must be a JSON object", "MALFORMED_DESIRED"
        )
    if _ledger_ref(desired) or (isinstance(current, Mapping) and _ledger_ref(current)):
        return _check_ledger_ruleset_change(
            current,
            desired,
            expected_merger_app=expected_merger_app,
        )
    desired_document = _render_desired(desired)
    desired_body_probe = _writable_body(desired_document, "desired")
    current_snapshot = _parse_ruleset(current, "current")
    desired_snapshot = _parse_ruleset(desired_document, "desired")
    current_body = _writable_body(current, "current")
    desired_body = desired_body_probe

    override = _normalize_expected_app(expected_app)
    profile, root_name = _desired_profile(desired_snapshot, desired_body)
    binding, root_name, binding_findings = _binding_findings(
        desired_snapshot,
        current_snapshot,
        override,
        profile=profile,
        root_name=root_name,
    )

    diff = _diff_module()
    diff_binding = override or binding
    diff_expected: Any = None
    if diff_binding is not None:
        diff_expected = {
            "name": diff_binding.name,
            "app_id": diff_binding.app_id,
        }
    try:
        diff_report = diff.diff_ruleset(
            current, desired_document, expected_app=diff_expected
        )
    except diff.DiffError as exc:
        raise ApplyError(f"ruleset diff: {exc}", exc.code) from None

    audit = _audit_module()
    if profile == MINIMAL_PROFILE:
        expected_checks = (VERDICT_CHECK,)
    else:
        expected_checks = (
            (root_name,) if root_name is not None else (ROOT_APPROVAL_CHECK,)
        )
    audit_report = audit.audit_document(desired_body, expected_checks, binding)

    plan = _plan_module()
    expected_apps = None
    if binding is not None:
        expected_apps = {VERDICT_CHECK: binding.app_id}
        if root_name is not None:
            expected_apps[root_name] = binding.app_id
    plan_findings: list[dict[str, str]] = []
    try:
        plan.validate_ruleset_plan(
            desired_body,
            expected_checks=expected_checks,
            expected_apps=expected_apps,
            require_merge_queue=profile != MINIMAL_PROFILE,
            profile=profile,
        )
    except plan.PlanError as exc:
        plan_findings.append({"code": exc.code, "message": str(exc)})

    findings: list[dict[str, str]] = []
    findings.extend(dict(finding) for finding in diff_report.get("unsafe", []))
    findings.extend(binding_findings)
    findings.extend(_structural_findings(current_body, desired_body, profile))
    findings.extend(finding.as_dict() for finding in audit_report.errors)
    findings.extend(plan_findings)
    errors = _dedupe_sorted(findings)

    diff_ok = bool(diff_report.get("ok"))
    ok = diff_ok and audit_report.ok and not errors
    if not diff_ok and not errors:
        errors = [
            {
                "code": "UNSAFE_DIFF",
                "message": "the desired ruleset diff is not safe to apply",
            }
        ]

    plan_tool = _plan_module()
    current_digest = plan_tool.ruleset_digest(current_body)
    desired_digest = plan_tool.ruleset_digest(desired_body)
    ruleset_id = _ruleset_id(current)

    request = {
        "method": "PUT",
        "ruleset_id": ruleset_id,
        "body": desired_body,
        "body_digest": desired_digest,
    }
    rollback = {
        "schema": "change-harness/ruleset-rollback/v0.1",
        "method": "PUT",
        "ruleset_id": ruleset_id,
        "body": current_body,
        "body_digest": current_digest,
        "steps": list(ROLLBACK_STEPS),
    }
    return {
        "schema": CHECK_SCHEMA,
        "ok": ok,
        "current_digest": current_digest,
        "desired_digest": desired_digest,
        "ruleset_id": ruleset_id,
        "diff": diff_report,
        "audit": audit_report.as_dict(),
        "request": request,
        "rollback": rollback,
        "errors": errors,
    }


def build_apply_request(
    current: Any,
    desired: Any,
    *,
    confirm: bool,
    expected_app: Any = None,
    expected_merger_app: int | None = None,
) -> dict[str, Any]:
    """Return the deterministic GitHub ruleset update body.

    ``confirm`` must be exactly ``True``. Anything else raises
    ``CONFIRMATION_REQUIRED`` before the request can be built. An unsafe diff
    or failed audit raises ``ApplyError`` with the first sorted finding code and
    a message naming every finding.
    """

    if confirm is not True:
        raise ApplyError(
            "building an apply request requires confirm=True after reviewing "
            "the diff and audit",
            "CONFIRMATION_REQUIRED",
        )
    report = check_ruleset_change(
        current,
        desired,
        expected_app=expected_app,
        expected_merger_app=expected_merger_app,
    )
    if not report["ok"]:
        errors = report["errors"]
        detail = "; ".join(
            f"{finding['code']}: {finding['message']}" for finding in errors
        )
        code = errors[0]["code"] if errors else "UNSAFE_DIFF"
        raise ApplyError(detail or "the reviewed ruleset change is unsafe", code)
    return copy.deepcopy(report["request"]["body"])


def build_review_package(
    current: Any,
    desired: Any,
    *,
    expected_app: Any = None,
    expected_merger_app: int | None = None,
) -> dict[str, Any]:
    """Export the reviewed evidence for a desired ruleset update."""

    report = check_ruleset_change(
        current,
        desired,
        expected_app=expected_app,
        expected_merger_app=expected_merger_app,
    )
    return {
        "schema": PACKAGE_SCHEMA,
        "ok": report["ok"],
        "ruleset_id": report["ruleset_id"],
        "current_digest": report["current_digest"],
        "desired_digest": report["desired_digest"],
        "diff": report["diff"],
        "audit": report["audit"],
        "request": report["request"],
        "rollback": report["rollback"],
        "errors": report["errors"],
    }


def apply_ruleset(
    request: Mapping[str, Any],
    adapter: Any = None,
) -> dict[str, Any]:
    """Apply a reviewed request through an explicitly injected adapter.

    No adapter means no write: the function refuses with
    ``OFFLINE_ADAPTER_REQUIRED``. It never creates an adapter, reads a token,
    or reads the environment; a caller that wants a live update must pass
    ``GitHubRulesetAdapter`` from ``scripts/ops/github_ruleset_adapter.py`` or any
    object with ``apply(request)`` or ``update_ruleset(request)``.
    """

    if adapter is None:
        raise ApplyError(
            "offline mode cannot apply a ruleset: inject a real adapter with "
            "apply(request) or update_ruleset(request). No GitHub API call was "
            "made.",
            "OFFLINE_ADAPTER_REQUIRED",
        )
    if not isinstance(request, Mapping):
        raise ApplyError(
            "the apply request must be a ruleset body object", "INVALID_REQUEST"
        )
    handler = getattr(adapter, "apply", None)
    if not callable(handler):
        handler = getattr(adapter, "update_ruleset", None)
    if not callable(handler) and callable(adapter):
        handler = adapter
    if not callable(handler):
        raise ApplyError(
            "adapter must be callable or expose apply(request) or "
            "update_ruleset(request)",
            "INVALID_ADAPTER",
        )
    result = handler(copy.deepcopy(dict(request)))
    if result is None:
        result = {}
    if not isinstance(result, Mapping):
        raise ApplyError(
            "adapter returned a non-object result", "INVALID_ADAPTER_RESULT"
        )
    return {
        "schema": APPLY_SCHEMA,
        "applied": True,
        "result": copy.deepcopy(dict(result)),
    }


check_apply_request = check_ruleset_change
export_review_package = build_review_package
review_package = build_review_package
apply_request = apply_ruleset


def render_check(report: Mapping[str, Any]) -> str:
    lines = [
        f"ruleset apply check: {'PASS' if report.get('ok') else 'FAIL'}",
        f"current digest: {report.get('current_digest')}",
        f"desired digest: {report.get('desired_digest')}",
    ]
    diff = report.get("diff")
    if isinstance(diff, Mapping):
        lines.append(f"diff: {'PASS' if diff.get('ok') else 'FAIL'}")
    audit = report.get("audit")
    if isinstance(audit, Mapping):
        lines.append(f"desired audit: {'PASS' if audit.get('ok') else 'FAIL'}")
    errors = report.get("errors", [])
    if errors:
        lines.append("errors:")
        for finding in errors:
            if isinstance(finding, Mapping):
                lines.append(
                    f"  - {finding.get('code')}: {finding.get('message')}"
                )
    return "\n".join(lines) + "\n"


def _error_report(schema: str, error: ApplyError) -> dict[str, Any]:
    return {
        "schema": schema,
        "ok": False,
        "ruleset_id": None,
        "current_digest": None,
        "desired_digest": None,
        "diff": None,
        "audit": None,
        "request": None,
        "rollback": None,
        "errors": [{"code": error.code, "message": str(error)}],
    }


def _emit(document: Mapping[str, Any], path: str | None) -> None:
    text = json.dumps(document, indent=2, sort_keys=True) + "\n"
    if path is None or path == "-":
        sys.stdout.write(text)
        return
    try:
        Path(path).write_text(text, encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ApplyError(
            f"review package cannot be written: {exc.__class__.__name__}",
            "PACKAGE_UNWRITABLE",
        ) from None


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "must be a positive integer"
        ) from None
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def _missing_apply_options(args: argparse.Namespace) -> list[str]:
    missing: list[str] = []
    if not args.github_repo:
        missing.append("--github-repo")
    if not args.create and args.ruleset_id is None:
        missing.append("--ruleset-id")
    if not args.token_env:
        missing.append("--token-env")
    if not args.confirm:
        missing.append("--confirm")
    return missing


def _live_ruleset_adapter(
    args: argparse.Namespace,
    token: str,
    transport: Any,
) -> Any:
    adapter_module = _adapter_module()
    try:
        return adapter_module.GitHubRulesetAdapter(
            transport=transport,
            repo=args.github_repo,
            ruleset_id=args.ruleset_id,
            token_provider=lambda: token,
            create_mode=args.create,
        )
    except adapter_module.GitHubRulesetAdapterError as exc:
        raise ApplyError(str(exc), exc.code) from None


def main(
    argv: Sequence[str] | None = None,
    adapter: Any = None,
    transport: Any = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, help="exported current ruleset")
    parser.add_argument(
        "--desired",
        type=Path,
        help="exported desired ruleset or a ruleset_plan.py spec",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the desired ruleset and diff (the default action)",
    )
    parser.add_argument(
        "--package",
        "--review-package",
        "--export",
        dest="package",
        nargs="?",
        const="-",
        default=None,
        metavar="PATH",
        help="export the review package (stdout when PATH is omitted)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="apply through GitHubRulesetAdapter after every apply flag is set",
    )
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument(
        "--github-repo",
        help="GitHub repository slug owner/name for a live ruleset update",
    )
    parser.add_argument(
        "--ruleset-id",
        type=_positive_int,
        help="positive GitHub repository ruleset id for a live update",
    )
    parser.add_argument(
        "--token-env",
        help="environment variable holding the GitHub administration token",
    )
    parser.add_argument(
        "--create",
        action="store_true",
        help="create a new ruleset (ledger protection); --current is omitted",
    )
    parser.add_argument(
        "--expected-merger-app",
        type=_positive_int,
        help="pin the ledger ruleset's single Integration bypass to this merger App id",
    )
    parser.add_argument(
        "--expected-app",
        help="pin the adjudicator App binding as NAME/ID or a positive id",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.apply and adapter is None:
        missing = _missing_apply_options(args)
        if missing:
            sys.stderr.write(
                "ruleset apply: REFUSED (OFFLINE_ADAPTER_REQUIRED): --apply "
                "requires --github-repo, --ruleset-id, --token-env, and "
                f"--confirm (missing: {', '.join(missing)}); no adapter was "
                "injected. No GitHub API call was made.\n"
            )
            return 2
    if args.create:
        if args.desired is None:
            parser.error("--desired is required with --create")
        if args.current is not None:
            parser.error("--current is not allowed with --create")
    elif args.current is None or args.desired is None:
        parser.error("--current and --desired are required")

    try:
        expected_app = _normalize_expected_app(args.expected_app)
    except ApplyError as exc:
        parser.error(str(exc))

    try:
        current = None if args.create else _read_json(args.current, "current")
        desired = _read_json(args.desired, "desired")
    except ApplyError as exc:
        if args.package is not None:
            report = _error_report(PACKAGE_SCHEMA, exc)
            _emit(report, args.package)
        elif args.json:
            _emit(_error_report(CHECK_SCHEMA, exc), "-")
        else:
            sys.stdout.write(f"ruleset apply: FAIL ({exc.code}): {exc}\n")
        return 1

    if args.apply:
        if adapter is None:
            env = os.environ if environ is None else environ
            token = env.get(args.token_env) if args.token_env else None
            if not isinstance(token, str) or not token.strip():
                sys.stderr.write(
                    "ruleset apply: REFUSED (MISSING_TOKEN): environment "
                    f"variable {args.token_env} is unset or empty. "
                    "No GitHub API call was made.\n"
                )
                return 2
            try:
                adapter = _live_ruleset_adapter(args, token.strip(), transport)
            except ApplyError as exc:
                sys.stderr.write(
                    f"ruleset apply: REFUSED ({exc.code}): {exc}\n"
                )
                return 2
        try:
            request = build_apply_request(
                current,
                desired,
                confirm=args.confirm,
                expected_app=expected_app,
                expected_merger_app=args.expected_merger_app,
            )
            result = apply_ruleset(request, adapter=adapter)
        except ApplyError as exc:
            sys.stderr.write(
                f"ruleset apply: REFUSED ({exc.code}): {exc}\n"
            )
            return 2 if exc.code in {
                "CONFIRMATION_REQUIRED",
                "OFFLINE_ADAPTER_REQUIRED",
            } else 1
        except Exception as exc:
            code = getattr(exc, "code", None)
            if not isinstance(code, str):
                raise
            sys.stderr.write(f"ruleset apply: FAILED ({code}): {exc}\n")
            return 1
        _emit(result, "-")
        return 0

    if args.package is not None:
        try:
            package = build_review_package(
                current,
                desired,
                expected_app=expected_app,
                expected_merger_app=args.expected_merger_app,
            )
        except ApplyError as exc:
            _emit(_error_report(PACKAGE_SCHEMA, exc), args.package)
            return 1
        _emit(package, args.package)
        return 0 if package["ok"] else 1

    try:
        report = check_ruleset_change(
            current,
            desired,
            expected_app=expected_app,
            expected_merger_app=args.expected_merger_app,
        )
    except ApplyError as exc:
        if args.json:
            _emit(_error_report(CHECK_SCHEMA, exc), "-")
        else:
            sys.stdout.write(f"ruleset apply: FAIL ({exc.code}): {exc}\n")
        return 1

    if args.json:
        _emit(report, "-")
    else:
        sys.stdout.write(render_check(report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
