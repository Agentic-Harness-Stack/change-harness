#!/usr/bin/env python3
"""Audit a GitHub ruleset or branch-protection snapshot offline.

The audit answers one question for #672: does the configured protection make
``change-harness/verdict`` (and an optional root-approval check) a blocking,
App-bound required check that every merge must satisfy?

This is a read-only evidence tool. It never calls GitHub, never writes a
ruleset, never reads a secret, and never authorises a merge.

Examples::

    python3 tools/required_check_audit.py --ruleset /tmp/main-protection.json
    python3 tools/required_check_audit.py \
        --ruleset /tmp/main-protection.json \
        --required change-harness/root-approval \
        --expected-app change-harness-adjudicator/123456 \
        --json
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

REPORT_SCHEMA = "change-harness/required-check-audit/v0.1"
LEDGER_REPORT_SCHEMA = "change-harness/ledger-protection-audit/v0.1"
LEDGER_BRANCH = "ledger"
LEDGER_REQUIRED_RULES = ("update", "deletion", "non_fast_forward")
VERDICT_CHECK = "change-harness/verdict"
ROOT_APPROVAL_CHECKS = ("change-harness/root-approval", "root-approval")
APP_BOUND_CHECKS = frozenset((VERDICT_CHECK, *ROOT_APPROVAL_CHECKS))


class AuditError(RuntimeError):
    """The snapshot cannot be parsed as a ruleset or branch protection."""

    def __init__(self, message: str, code: str = "MALFORMED_RULESET") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Finding:
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


@dataclass(frozen=True)
class ExpectedApp:
    name: str
    app_id: int


@dataclass(frozen=True)
class RequiredCheck:
    name: str
    app_id: int | None = None
    app_name: str | None = None
    app_slug: str | None = None
    status: str | None = None
    conclusion: str | None = None
    state: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "app_id": self.app_id,
            "app_name": self.app_name,
            "app_slug": self.app_slug,
            "status": self.status,
            "conclusion": self.conclusion,
            "state": self.state,
        }


@dataclass(frozen=True)
class Snapshot:
    source: str
    enforcement: str | None
    checks: tuple[RequiredCheck, ...]
    duplicate_names: tuple[str, ...]
    bypass_actors: tuple[Mapping[str, Any], ...]
    admin_enforced: bool | None = None
    strict_policy: bool | None = None
    merge_queue: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Report:
    source: str
    enforcement: str | None
    required: tuple[str, ...]
    checks: tuple[RequiredCheck, ...]
    duplicate_names: tuple[str, ...]
    bypass_actors: tuple[Mapping[str, Any], ...]
    root_expected: tuple[str, ...]
    root_observed: tuple[str, ...]
    errors: tuple[Finding, ...]

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": REPORT_SCHEMA,
            "ok": self.ok,
            "source": self.source,
            "enforcement": self.enforcement,
            "required": list(self.required),
            "checks": [check.as_dict() for check in self.checks],
            "root_approval": {
                "configured": bool(self.root_expected),
                "expected": list(self.root_expected),
                "observed": list(self.root_observed),
            },
            "bypass_actors": [dict(actor) for actor in self.bypass_actors],
            "errors": [finding.as_dict() for finding in self.errors],
        }


def _load_json(path: Path) -> Any:
    if not path.is_file():
        raise AuditError("ruleset file is missing or is not a file", "RULESET_UNREADABLE")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise AuditError(
            f"ruleset file cannot be read: {exc.__class__.__name__}", "RULESET_UNREADABLE"
        ) from None
    if not text.strip():
        raise AuditError("ruleset file is empty", "MALFORMED_JSON")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise AuditError(
            f"ruleset is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}",
            "MALFORMED_JSON",
        ) from None


def _optional_string(entry: Mapping[str, Any], key: str, label: str) -> str | None:
    value = entry.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise AuditError(f"{label} {key} must be a non-empty string")
    return value


def _positive_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise AuditError(f"{label} must be a positive integer")
    return value


def _check_name(entry: Mapping[str, Any]) -> str:
    candidates: list[str] = []
    for key in ("context", "name"):
        value = entry.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise AuditError(f"required check {key} must be a non-empty string")
        candidates.append(value)
    if not candidates:
        raise AuditError("required check has no context or name")
    name = candidates[0]
    if any(other != name for other in candidates[1:]):
        raise AuditError("required check has conflicting context and name values")
    if name != name.strip():
        raise AuditError(f"required check name {name!r} has leading or trailing whitespace")
    return name


def _parse_check(entry: Mapping[str, Any]) -> RequiredCheck:
    name = _check_name(entry)
    app_id: int | None = None
    app_name: str | None = None
    app_slug: str | None = None

    nested = entry.get("app")
    if nested is not None:
        if not isinstance(nested, Mapping):
            raise AuditError(f"required check '{name}' has a non-object app field")
        if nested.get("id") is not None:
            app_id = _positive_int(nested["id"], f"required check '{name}' app id")
        app_name = _optional_string(nested, "name", f"required check '{name}' app")
        app_slug = _optional_string(nested, "slug", f"required check '{name}' app")

    for key in ("app_id", "integration_id"):
        value = entry.get(key)
        if value is None:
            continue
        parsed = _positive_int(value, f"required check '{name}' {key}")
        if app_id is not None and app_id != parsed:
            raise AuditError(f"required check '{name}' has conflicting app ids")
        app_id = parsed

    for key in ("app_name", "integration_name"):
        value = _optional_string(entry, key, f"required check '{name}'")
        if value is not None:
            app_name = value
    for key in ("app_slug", "integration_slug"):
        value = _optional_string(entry, key, f"required check '{name}'")
        if value is not None:
            app_slug = value

    status = _optional_string(entry, "status", f"required check '{name}'")
    conclusion = _optional_string(entry, "conclusion", f"required check '{name}'")
    state = _optional_string(entry, "state", f"required check '{name}'")
    if status is not None and status.casefold() == "completed":
        if conclusion is None and state is None:
            raise AuditError(
                f"required check '{name}' is completed but has no success conclusion"
            )

    return RequiredCheck(
        name=name,
        app_id=app_id,
        app_name=app_name,
        app_slug=app_slug,
        status=status,
        conclusion=conclusion,
        state=state,
    )


def _parse_checks(entries: Any, origin: str) -> list[RequiredCheck]:
    if not isinstance(entries, list):
        raise AuditError(f"{origin} must be a list of required checks")
    checks: list[RequiredCheck] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise AuditError(f"{origin} contains a malformed required check")
        checks.append(_parse_check(entry))
    return checks


def _duplicate_names(names: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for name in names:
        if name in seen:
            duplicates.add(name)
        seen.add(name)
    return tuple(sorted(duplicates))


def _parse_bypass_actors(value: Any) -> tuple[Mapping[str, Any], ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise AuditError("bypass_actors must be a list")
    actors: list[dict[str, Any]] = []
    for entry in value:
        if not isinstance(entry, Mapping):
            raise AuditError("bypass_actors contains a malformed actor")
        actor_id = entry.get("actor_id")
        if actor_id is None:
            raise AuditError("bypass actor has no actor_id")
        actor_id = _positive_int(actor_id, "bypass actor actor_id")
        actor_type = _optional_string(entry, "actor_type", "bypass actor")
        bypass_mode = _optional_string(entry, "bypass_mode", "bypass actor")
        if actor_type is None:
            raise AuditError("bypass actor has no actor_type")
        if bypass_mode is None:
            raise AuditError("bypass actor has no bypass_mode")
        actors.append(
            {
                "actor_id": actor_id,
                "actor_type": actor_type,
                "bypass_mode": bypass_mode,
            }
        )
    actors.sort(key=lambda actor: json.dumps(actor, sort_keys=True))
    return tuple(actors)


def _parse_ruleset(document: Mapping[str, Any]) -> Snapshot:
    enforcement = document.get("enforcement")
    if not isinstance(enforcement, str) or not enforcement.strip():
        enforcement = None

    rules = document.get("rules")
    if not isinstance(rules, list):
        raise AuditError("ruleset is missing its rules list")

    checks: list[RequiredCheck] = []
    strict_policy: bool | None = None
    merge_queue: Mapping[str, Any] | None = None
    for rule in rules:
        if not isinstance(rule, Mapping) or not isinstance(rule.get("type"), str):
            raise AuditError("ruleset contains a malformed rule")
        if rule["type"] == "merge_queue":
            parameters = rule.get("parameters")
            if not isinstance(parameters, Mapping):
                raise AuditError("merge_queue rule has no parameters object")
            merge_queue = dict(parameters)
            continue
        if rule["type"] != "required_status_checks":
            continue
        parameters = rule.get("parameters")
        if not isinstance(parameters, Mapping):
            raise AuditError("required_status_checks rule has no parameters object")
        strict = parameters.get("strict_required_status_checks_policy")
        if isinstance(strict, bool):
            strict_policy = strict
        entries = parameters.get("required_status_checks")
        checks.extend(_parse_checks(entries, "required_status_checks"))

    return Snapshot(
        source="ruleset",
        enforcement=enforcement,
        checks=tuple(checks),
        duplicate_names=_duplicate_names([check.name for check in checks]),
        bypass_actors=_parse_bypass_actors(document.get("bypass_actors")),
        strict_policy=strict_policy,
        merge_queue=merge_queue,
    )


def _parse_branch_protection(document: Mapping[str, Any]) -> Snapshot:
    status = document.get("required_status_checks")
    checks: list[RequiredCheck] = []
    duplicates: set[str] = set()
    strict_policy: bool | None = None
    if status is not None:
        if not isinstance(status, Mapping):
            raise AuditError("required_status_checks must be an object")
        strict = status.get("strict")
        if isinstance(strict, bool):
            strict_policy = strict
        contexts = status.get("contexts", [])
        if not isinstance(contexts, list):
            raise AuditError("required_status_checks contexts must be a list")
        by_name: dict[str, RequiredCheck] = {}
        seen_contexts: set[str] = set()
        for context in contexts:
            if not isinstance(context, str) or not context.strip():
                raise AuditError("required check context must be a non-empty string")
            if context != context.strip():
                raise AuditError(
                    f"required check name {context!r} has leading or trailing whitespace"
                )
            if context in seen_contexts:
                duplicates.add(context)
            seen_contexts.add(context)
            by_name.setdefault(context, RequiredCheck(context))
        raw_checks = status.get("checks", [])
        if not isinstance(raw_checks, list):
            raise AuditError("required_status_checks checks must be a list")
        parsed = _parse_checks(raw_checks, "required_status_checks.checks")
        seen_checks: set[str] = set()
        for check in parsed:
            if check.name in seen_checks:
                duplicates.add(check.name)
            seen_checks.add(check.name)
            by_name[check.name] = check
        checks = list(by_name.values())

    raw_enforcement = document.get("enforce_admins")
    admin_enforced: bool | None = None
    if isinstance(raw_enforcement, bool):
        admin_enforced = raw_enforcement
    elif isinstance(raw_enforcement, Mapping):
        enabled = raw_enforcement.get("enabled")
        if isinstance(enabled, bool):
            admin_enforced = enabled
    elif raw_enforcement is not None:
        raise AuditError("enforce_admins must be a boolean or an object")

    if admin_enforced is True:
        enforcement = "active"
    elif admin_enforced is False:
        enforcement = "admins_bypass"
    else:
        enforcement = None

    return Snapshot(
        source="branch-protection",
        enforcement=enforcement,
        checks=tuple(checks),
        duplicate_names=tuple(sorted(duplicates)),
        bypass_actors=_parse_bypass_actors(document.get("bypass_actors")),
        admin_enforced=admin_enforced,
        strict_policy=strict_policy,
    )


def parse_snapshot(document: Any) -> Snapshot:
    if not isinstance(document, Mapping):
        raise AuditError("ruleset JSON must be an object")
    if "rules" in document or "enforcement" in document or "bypass_actors" in document:
        return _parse_ruleset(document)
    if "required_status_checks" in document or "enforce_admins" in document:
        return _parse_branch_protection(document)
    raise AuditError("ruleset JSON is neither a ruleset nor branch protection")


def _expected_app(value: str) -> ExpectedApp:
    name, separator, identifier = value.rpartition("/")
    if not separator or not name or not identifier:
        raise ValueError("--expected-app must be NAME/ID")
    if not identifier.isdigit() or int(identifier) <= 0:
        raise ValueError("--expected-app ID must be a positive integer")
    return ExpectedApp(name=name, app_id=int(identifier))


def _expected_checks(values: Sequence[str]) -> tuple[tuple[str, ...], list[Finding]]:
    findings: list[Finding] = []
    valid: list[str] = []
    for value in values:
        if not value.strip():
            findings.append(Finding("EMPTY_EXPECTED_CHECK", "an expected required check name is empty"))
            continue
        if value != value.strip():
            findings.append(
                Finding(
                    "INVALID_EXPECTED_CHECK",
                    f"expected required check {value!r} has leading or trailing whitespace",
                )
            )
            continue
        valid.append(value)
    for name in _duplicate_names(valid):
        findings.append(
            Finding(
                "DUPLICATE_EXPECTED_CHECK",
                f"expected required check '{name}' is listed more than once",
            )
        )
    expected = tuple(sorted({VERDICT_CHECK, *valid}))
    return expected, findings


def _enforcement_findings(snapshot: Snapshot) -> list[Finding]:
    if snapshot.source == "branch-protection":
        if snapshot.admin_enforced is None:
            return [
                Finding(
                    "MISSING_ENFORCEMENT",
                    "branch protection does not state whether admins must satisfy required checks",
                )
            ]
        if not snapshot.admin_enforced:
            return [
                Finding(
                    "ADMIN_BYPASS",
                    "branch protection allows admins to merge without required checks "
                    "(enforce_admins is false)",
                )
            ]
        return []
    if snapshot.enforcement is None:
        return [Finding("MISSING_ENFORCEMENT", "ruleset has no enforcement field")]
    if snapshot.enforcement != "active":
        return [
            Finding(
                "ENFORCEMENT_INACTIVE",
                f"ruleset enforcement is '{snapshot.enforcement}', expected 'active'",
            )
        ]
    return []


def _state_findings(check: RequiredCheck) -> list[Finding]:
    findings: list[Finding] = []
    if check.status is not None and check.status.casefold() != "completed":
        findings.append(
            Finding(
                "CHECK_PENDING",
                f"required check '{check.name}' is not complete (status '{check.status}')",
            )
        )
    if check.conclusion is not None and check.conclusion.casefold() != "success":
        findings.append(
            Finding(
                "CHECK_NOT_SUCCESS",
                f"required check '{check.name}' has conclusion '{check.conclusion}', "
                "expected 'success'",
            )
        )
    if check.state is not None and check.state.casefold() != "success":
        findings.append(
            Finding(
                "CHECK_NOT_SUCCESS",
                f"required check '{check.name}' has state '{check.state}', expected 'success'",
            )
        )
    return findings


def _bypass_findings(snapshot: Snapshot) -> list[Finding]:
    findings: list[Finding] = []
    for actor in snapshot.bypass_actors:
        findings.append(
            Finding(
                "BYPASS_ACTORS",
                "standing bypass actor "
                f"{actor['actor_type']} {actor['actor_id']} "
                f"(bypass_mode '{actor['bypass_mode']}') can skip required checks; "
                "remove it or use a recorded break-glass process",
            )
        )
    return findings


def _app_findings(check: RequiredCheck, expected: ExpectedApp) -> list[Finding]:
    findings: list[Finding] = []
    if check.app_id is None:
        findings.append(
            Finding(
                "APP_BINDING_MISSING",
                f"required check '{check.name}' has no app binding",
            )
        )
        return findings
    if check.app_id != expected.app_id:
        findings.append(
            Finding(
                "APP_BINDING_MISMATCH",
                f"required check '{check.name}' is bound to app id {check.app_id}, "
                f"expected {expected.app_id}",
            )
        )
    observed_names = [
        value.casefold() for value in (check.app_name, check.app_slug) if value is not None
    ]
    if observed_names and expected.name.casefold() not in observed_names:
        seen = ", ".join(
            sorted(
                value
                for value in (check.app_name, check.app_slug)
                if value is not None
            )
        )
        findings.append(
            Finding(
                "APP_BINDING_MISMATCH",
                f"required check '{check.name}' is bound to app '{seen}', "
                f"expected '{expected.name}'",
            )
        )
    return findings


def audit(
    snapshot: Snapshot,
    expected_checks: Sequence[str],
    expected_app: ExpectedApp | None,
) -> list[Finding]:
    findings: list[Finding] = []
    findings.extend(_enforcement_findings(snapshot))
    findings.extend(_bypass_findings(snapshot))

    if not snapshot.checks:
        findings.append(
            Finding("EMPTY_REQUIRED_CHECKS", "no required status checks are configured")
        )

    names = {check.name for check in snapshot.checks}
    for name in snapshot.duplicate_names:
        findings.append(
            Finding(
                "DUPLICATE_REQUIRED_NAME",
                f"required check '{name}' appears more than once",
            )
        )

    for check in sorted(snapshot.checks, key=lambda item: item.name):
        findings.extend(_state_findings(check))

    for name in expected_checks:
        if name not in names:
            findings.append(
                Finding(
                    "MISSING_REQUIRED_CHECK",
                    f"required check '{name}' is missing",
                )
            )

    if expected_app is not None:
        for check in sorted(snapshot.checks, key=lambda item: item.name):
            if check.name in APP_BOUND_CHECKS:
                findings.extend(_app_findings(check, expected_app))

    findings.sort(key=lambda finding: (finding.code, finding.message))
    return findings


def _report(
    snapshot: Snapshot | None,
    expected_checks: Sequence[str],
    findings: Sequence[Finding],
) -> Report:
    if snapshot is None:
        source = "unavailable"
        enforcement = None
        checks: tuple[RequiredCheck, ...] = ()
        duplicate_names: tuple[str, ...] = ()
        bypass_actors: tuple[Mapping[str, Any], ...] = ()
    else:
        source = snapshot.source
        enforcement = snapshot.enforcement
        checks = tuple(sorted(snapshot.checks, key=lambda item: item.name))
        duplicate_names = snapshot.duplicate_names
        bypass_actors = snapshot.bypass_actors
    observed = tuple(
        check.name for check in checks if check.name in ROOT_APPROVAL_CHECKS
    )
    expected_root = tuple(
        name for name in expected_checks if name in ROOT_APPROVAL_CHECKS
    )
    return Report(
        source=source,
        enforcement=enforcement,
        required=tuple(expected_checks),
        checks=checks,
        duplicate_names=duplicate_names,
        bypass_actors=bypass_actors,
        root_expected=tuple(sorted(set(expected_root))),
        root_observed=tuple(sorted(set(observed))),
        errors=tuple(findings),
    )


def audit_document(
    document: Any,
    required: Sequence[str] = (),
    expected_app: ExpectedApp | None = None,
) -> Report:
    """Audit an in-memory snapshot without reading or writing any file.

    This is the pure counterpart of :func:`run_audit`. It performs the same
    parsing, expected-check validation, and fail-closed audit so callers that
    already hold a ruleset document (for example the apply rehearsal) do not
    have to serialize it to a temporary file first.
    """

    expected_checks, expected_findings = _expected_checks(required)
    try:
        snapshot = parse_snapshot(document)
    except AuditError as exc:
        findings = [*expected_findings, Finding(exc.code, str(exc))]
        findings.sort(key=lambda finding: (finding.code, finding.message))
        return _report(None, expected_checks, findings)
    findings = [*expected_findings, *audit(snapshot, expected_checks, expected_app)]
    findings.sort(key=lambda finding: (finding.code, finding.message))
    return _report(snapshot, expected_checks, findings)


def run_audit(
    path: Path,
    required: Sequence[str],
    expected_app: ExpectedApp | None,
) -> Report:
    expected_checks, expected_findings = _expected_checks(required)
    try:
        document = _load_json(path)
    except AuditError as exc:
        findings = [*expected_findings, Finding(exc.code, str(exc))]
        findings.sort(key=lambda finding: (finding.code, finding.message))
        return _report(None, expected_checks, findings)
    return audit_document(document, required, expected_app)


def audit_ledger_document(
    document: Any,
    *,
    expected_merger_app_id: int | None = None,
    branch: str = LEDGER_BRANCH,
) -> Report:
    """Audit the dedicated ledger ruleset without weakening the main ruleset."""

    findings: list[Finding] = []
    try:
        snapshot = parse_snapshot(document)
    except AuditError as exc:
        return Report(
            source="ruleset",
            enforcement=None,
            required=(),
            checks=(),
            duplicate_names=(),
            bypass_actors=(),
            root_expected=(),
            root_observed=(),
            errors=(Finding(exc.code, str(exc)),),
        )
    if snapshot.source != "ruleset":
        findings.append(
            Finding(
                "LEDGER_RULESET_REQUIRED",
                "ledger protection must be a repository ruleset, not classic branch protection",
            )
        )
        raw: Mapping[str, Any] = document if isinstance(document, Mapping) else {}
    else:
        raw = document if isinstance(document, Mapping) else {}

    if snapshot.enforcement != "active":
        findings.append(
            Finding(
                "ENFORCEMENT_INACTIVE",
                f"ledger ruleset enforcement is {snapshot.enforcement!r}, expected 'active'",
            )
        )
    if raw.get("target") != "branch":
        findings.append(
            Finding("INVALID_TARGET", "ledger ruleset target must be 'branch'")
        )
    conditions = raw.get("conditions")
    ref_name = conditions.get("ref_name") if isinstance(conditions, Mapping) else None
    include = ref_name.get("include") if isinstance(ref_name, Mapping) else None
    exclude = ref_name.get("exclude") if isinstance(ref_name, Mapping) else None
    expected_ref = f"refs/heads/{branch}"
    if include != [expected_ref] or exclude not in (None, []):
        findings.append(
            Finding(
                "LEDGER_REF_INVALID",
                f"ledger ruleset must target only {expected_ref} with no exclusions",
            )
        )

    rules = raw.get("rules")
    rules_list = rules if isinstance(rules, list) else []
    rule_types: list[str] = []
    for rule in rules_list:
        if isinstance(rule, Mapping) and isinstance(rule.get("type"), str):
            rule_types.append(rule["type"])
            if rule.get("type") == "update":
                params = rule.get("parameters")
                # GitHub omits the default update_allows_fetch_and_merge=false
                # from an exported update rule; missing/None means false.
                if params is not None and not isinstance(params, Mapping):
                    findings.append(
                        Finding(
                            "LEDGER_UPDATE_RULE_INVALID",
                            "update rule parameters must be an object",
                        )
                    )
                elif isinstance(params, Mapping) and params.get("update_allows_fetch_and_merge") not in (None, False):
                    findings.append(
                        Finding(
                            "LEDGER_UPDATE_RULE_INVALID",
                            "update rule must not allow fetch-and-merge updates "
                            "(update_allows_fetch_and_merge must be false or omitted)",
                        )
                    )
    for required in LEDGER_REQUIRED_RULES:
        if rule_types.count(required) != 1:
            findings.append(
                Finding(
                    "LEDGER_RULE_MISSING",
                    f"ledger ruleset must contain exactly one '{required}' rule",
                )
            )
    extra_rules = sorted(set(rule_types) - set(LEDGER_REQUIRED_RULES))
    if extra_rules:
        findings.append(
            Finding(
                "LEDGER_RULE_UNEXPECTED",
                "ledger ruleset has unexpected rules: " + ", ".join(extra_rules),
            )
        )

    actors = list(snapshot.bypass_actors)
    if len(actors) != 1:
        findings.append(
            Finding(
                "LEDGER_BYPASS_ACTORS",
                "ledger ruleset must have exactly one bypass actor: the merger App Integration",
            )
        )
    elif (
        actors[0].get("actor_type") != "Integration"
        or not isinstance(actors[0].get("actor_id"), int)
        or isinstance(actors[0].get("actor_id"), bool)
        or actors[0].get("actor_id", 0) <= 0
        or actors[0].get("bypass_mode") != "always"
    ):
        findings.append(
            Finding(
                "LEDGER_BYPASS_NOT_MERGER",
                "ledger bypass actor must be one Integration App with bypass_mode='always'",
            )
        )
    elif (
        expected_merger_app_id is not None
        and actors[0].get("actor_id") != expected_merger_app_id
    ):
        findings.append(
            Finding(
                "LEDGER_MERGER_APP_MISMATCH",
                f"ledger bypass actor id {actors[0].get('actor_id')} != expected merger App {expected_merger_app_id}",
            )
        )

    findings.sort(key=lambda finding: (finding.code, finding.message))
    return Report(
        source="ruleset",
        enforcement=snapshot.enforcement,
        required=(),
        checks=(),
        duplicate_names=(),
        bypass_actors=snapshot.bypass_actors,
        root_expected=(),
        root_observed=(),
        errors=tuple(findings),
    )


def render_text(report: Report) -> str:
    lines = [
        f"required-check audit: {'PASS' if report.ok else 'FAIL'}",
        f"source: {report.source}",
        f"enforcement: {report.enforcement or 'missing'}",
        f"expected required checks: {', '.join(report.required)}",
    ]
    if report.checks:
        lines.append("configured required checks:")
        for check in report.checks:
            app = f" (app {check.app_id})" if check.app_id is not None else ""
            lines.append(f"  - {check.name}{app}")
    else:
        lines.append("configured required checks: none")
    root = report.root_observed if report.root_observed else ("none",)
    lines.append(f"root-approval check observed: {', '.join(root)}")
    if report.bypass_actors:
        lines.append("bypass actors:")
        for actor in report.bypass_actors:
            lines.append(f"  - {json.dumps(actor, sort_keys=True)}")
    if report.errors:
        lines.append("errors:")
        for finding in report.errors:
            lines.append(f"  - {finding.code}: {finding.message}")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ruleset", type=Path, required=True)
    parser.add_argument("--ledger", action="store_true", help="audit a ledger protection ruleset")
    parser.add_argument("--ledger-merger-app", type=int, help="expected merger App integration id")
    parser.add_argument("--ledger-branch", default=LEDGER_BRANCH)
    parser.add_argument("--required", action="append", default=[])
    parser.add_argument("--expected-app")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        expected_app = _expected_app(args.expected_app) if args.expected_app else None
    except ValueError as exc:
        parser.error(str(exc))

    if args.ledger:
        try:
            document = _load_json(args.ruleset)
        except AuditError as exc:
            report = Report(
                source="ruleset",
                enforcement=None,
                required=(),
                checks=(),
                duplicate_names=(),
                bypass_actors=(),
                root_expected=(),
                root_observed=(),
                errors=(Finding(exc.code, str(exc)),),
            )
        else:
            report = audit_ledger_document(
                document,
                expected_merger_app_id=args.ledger_merger_app,
                branch=args.ledger_branch,
            )
    else:
        report = run_audit(args.ruleset, args.required, expected_app)
    output = (
        json.dumps(report.as_dict(), indent=2, sort_keys=True) + "\n"
        if args.json
        else render_text(report)
    )
    sys.stdout.write(output)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
