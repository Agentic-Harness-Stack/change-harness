#!/usr/bin/env python3
"""Generate and validate an offline GitHub ruleset plan for #672.

The planner is the writer-shaped counterpart to ``required_check_audit.py``.
It builds a proposed GitHub ruleset payload, validates that payload by loading
the audit module's pure parsing/audit functions, and prints the result. It never
calls GitHub, never reads a token, and never applies a ruleset.

The generated plan always:

- requires ``change-harness/verdict`` and ``change-harness/root-approval``;
- binds those checks to an App ``integration_id`` when one is supplied;
- removes bypass actors (retaining any is a validation failure);
- enables strict required status checks and the merge queue;
- requires a pull request and linear history, and blocks force pushes/deletes.

Examples::

    python3 tools/ruleset_plan.py \
        --required-check test \
        --required-app change-harness/verdict=123456 \
        --required-app change-harness/root-approval=123456

    python3 tools/ruleset_plan.py --input-json /tmp/plan-input.json
    python3 tools/ruleset_plan.py --input-json /tmp/exported-ruleset.json
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import sys
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

VERDICT_CHECK = "change-harness/verdict"
ROOT_APPROVAL_CHECK = "change-harness/root-approval"
ROOT_APPROVAL_ALIASES = frozenset((ROOT_APPROVAL_CHECK, "root-approval"))
SINGLE_OWNER_PROFILE = "single-owner"
MULTI_CUSTODIAN_PROFILE = "multi-custodian"
# Backward-compatible input aliases. Canonical output and validation use the
# names that state the human-principal count directly.
LEGACY_PROFILE_ALIASES = {
    "minimal": SINGLE_OWNER_PROFILE,
    "threshold": MULTI_CUSTODIAN_PROFILE,
}
THRESHOLD_PROFILE = MULTI_CUSTODIAN_PROFILE
MINIMAL_PROFILE = SINGLE_OWNER_PROFILE
PROFILES = (SINGLE_OWNER_PROFILE, MULTI_CUSTODIAN_PROFILE)
CLI_PROFILES = PROFILES + tuple(LEGACY_PROFILE_ALIASES)
MANDATORY_CHECKS = (VERDICT_CHECK, ROOT_APPROVAL_CHECK)
MINIMAL_MANDATORY_CHECKS = (VERDICT_CHECK,)
MINIMAL_REVIEW_COUNT = 0
DEFAULT_RULESET_NAME = "main protection"
DEFAULT_BRANCH = "~DEFAULT_BRANCH"
LEDGER_BRANCH = "ledger"
LEDGER_RULESET_NAME = "ledger protection"

MERGE_QUEUE_PARAMETERS: dict[str, Any] = {
    "check_response_timeout_minutes": 60,
    "grouping_strategy": "ALLGREEN",
    "max_entries_to_build": 5,
    "max_entries_to_merge": 5,
    "merge_method": "SQUASH",
    "min_entries_to_merge": 1,
    "min_entries_to_merge_wait_minutes": 5,
}

PULL_REQUEST_PARAMETERS: dict[str, Any] = {
    "allowed_merge_methods": ["merge", "squash", "rebase"],
    "dismiss_stale_reviews_on_push": False,
    "require_code_owner_review": False,
    "require_last_push_approval": False,
    "required_approving_review_count": 0,
    "required_review_thread_resolution": False,
}

SPEC_KEYS = frozenset(
    {
        "branch",
        "bypass_actors",
        "merge_queue",
        "name",
        "profile",
        "remove_bypass_actors",
        "required_apps",
        "required_approving_review_count",
        "required_checks",
        "strict",
    }
)


class PlanError(RuntimeError):
    """The plan input is malformed or the generated plan cannot pass the audit."""

    def __init__(self, message: str, code: str = "INVALID_PLAN") -> None:
        super().__init__(message)
        self.code = code


@lru_cache(maxsize=1)
def _audit_module() -> ModuleType:
    path = Path(__file__).resolve().with_name("required_check_audit.py")
    spec = importlib.util.spec_from_file_location(
        "change_harness_required_check_audit_for_plan", path
    )
    if spec is None or spec.loader is None:
        raise PlanError(
            "required_check_audit.py cannot be loaded; refusing to emit an unaudited plan",
            "AUDIT_UNAVAILABLE",
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PlanError(f"{label} must be a non-empty string", "INVALID_INPUT")
    if value != value.strip():
        raise PlanError(f"{label} has leading or trailing whitespace", "INVALID_INPUT")
    return value


def _boolean(value: Any, label: str) -> bool:
    if not isinstance(value, bool):
        raise PlanError(f"{label} must be a boolean", "INVALID_INPUT")
    return value


def _app_id(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise PlanError(f"{label} must be a positive integer App id", "INVALID_APP_ID")
    if isinstance(value, int):
        app_id = value
    elif isinstance(value, str) and value.isdigit():
        app_id = int(value)
    else:
        raise PlanError(f"{label} must be a positive integer App id", "INVALID_APP_ID")
    if app_id <= 0:
        raise PlanError(f"{label} must be a positive integer App id", "INVALID_APP_ID")
    return app_id


def _app_binding(value: Any, label: str) -> int:
    if isinstance(value, Mapping):
        for key in ("id", "app_id", "integration_id"):
            if value.get(key) is not None:
                return _app_id(value[key], f"{label}.{key}")
        raise PlanError(
            f"{label} must carry an id, app_id, or integration_id",
            "INVALID_APP_ID",
        )
    if isinstance(value, str) and not value.isdigit():
        name, separator, identifier = value.rpartition("/")
        if separator and name:
            return _app_id(identifier, label)
    return _app_id(value, label)


def _profile(value: Any) -> str:
    profile = _text(value, "profile")
    profile = LEGACY_PROFILE_ALIASES.get(profile, profile)
    if profile not in PROFILES:
        raise PlanError(
            f"profile must be one of: {', '.join(PROFILES)} "
            f"(legacy aliases: {', '.join(sorted(LEGACY_PROFILE_ALIASES))})",
            "INVALID_PROFILE",
        )
    return profile


def _review_count(profile: str, value: Any) -> int:
    if value is None:
        return MINIMAL_REVIEW_COUNT if profile == MINIMAL_PROFILE else 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PlanError(
            "required_approving_review_count must be a non-negative integer",
            "INVALID_REVIEW_COUNT",
        )
    return value


def _normalize_checks(required_checks: Iterable[str], profile: str) -> tuple[str, ...]:
    if isinstance(required_checks, (str, bytes, Mapping)) or not isinstance(
        required_checks, Iterable
    ):
        raise PlanError(
            "required_checks must be an iterable of check names", "INVALID_CHECKS"
        )
    mandatory = (
        MINIMAL_MANDATORY_CHECKS if profile == MINIMAL_PROFILE else MANDATORY_CHECKS
    )
    names = set(mandatory)
    for index, value in enumerate(required_checks):
        name = _text(value, f"required_checks[{index}]")
        if profile == MINIMAL_PROFILE and name in ROOT_APPROVAL_ALIASES:
            continue
        names.add(name)
    return tuple(sorted(names))


def _normalize_apps(
    required_apps: Mapping[str, Any] | None,
    allowed: frozenset[str],
) -> dict[str, int]:
    if required_apps is None:
        return {}
    if not isinstance(required_apps, Mapping):
        raise PlanError(
            "required_apps must be an object mapping check names to App ids",
            "INVALID_APPS",
        )
    bindings: dict[str, int] = {}
    for name, value in required_apps.items():
        check = _text(name, "required_apps key")
        if check not in allowed:
            raise PlanError(
                f"required_apps names unknown check '{check}'",
                "UNKNOWN_REQUIRED_APP",
            )
        bindings[check] = _app_binding(value, f"required_apps['{check}']")
    return bindings


def _branch_ref(branch: str) -> str:
    value = _text(branch, "branch")
    if value.startswith("refs/") or value.startswith("~"):
        return value
    return f"refs/heads/{value}"


def writable_ruleset(document: Mapping[str, Any]) -> dict[str, Any]:
    """Return the writable GitHub ruleset update body for ``document``.

    Read-only export fields such as ``id``, ``source``, timestamps, and links
    are dropped, while the rules and conditions are preserved verbatim. Missing
    optional fields get the same deterministic defaults this planner uses, so
    the result can be hashed and compared across runs. The document is copied;
    neither the input nor any nested value is mutated.
    """

    if not isinstance(document, Mapping):
        raise PlanError("ruleset must be a JSON object", "MALFORMED_RULESET")

    name = _text(document.get("name", DEFAULT_RULESET_NAME), "name")
    target = _text(document.get("target", "branch"), "target")
    enforcement = _text(document.get("enforcement", "active"), "enforcement")

    conditions = document.get("conditions")
    if conditions is None:
        conditions = {"ref_name": {"include": [DEFAULT_BRANCH], "exclude": []}}
    if not isinstance(conditions, Mapping):
        raise PlanError("conditions must be an object", "INVALID_CONDITIONS")
    rendered_conditions = copy.deepcopy(dict(conditions))
    ref_name = conditions.get("ref_name")
    if ref_name is None:
        ref_name = {}
    if not isinstance(ref_name, Mapping):
        raise PlanError(
            "conditions.ref_name must be an object", "INVALID_CONDITIONS"
        )
    include = ref_name.get("include", [DEFAULT_BRANCH])
    exclude = ref_name.get("exclude", [])
    if not isinstance(include, list) or not all(
        isinstance(value, str) for value in include
    ):
        raise PlanError(
            "conditions.ref_name.include must be a list of strings",
            "INVALID_CONDITIONS",
        )
    if not isinstance(exclude, list) or not all(
        isinstance(value, str) for value in exclude
    ):
        raise PlanError(
            "conditions.ref_name.exclude must be a list of strings",
            "INVALID_CONDITIONS",
        )
    rendered_conditions["ref_name"] = {
        "include": list(include),
        "exclude": list(exclude),
    }

    rules = document.get("rules")
    if not isinstance(rules, list):
        raise PlanError("ruleset is missing its rules list", "INVALID_RULES")
    rendered_rules: list[dict[str, Any]] = []
    for index, rule in enumerate(rules):
        if not isinstance(rule, Mapping):
            raise PlanError(f"rules[{index}] must be an object", "INVALID_RULES")
        rule_type = rule.get("type")
        if not isinstance(rule_type, str) or not rule_type.strip():
            raise PlanError(
                f"rules[{index}] must carry a non-empty type", "INVALID_RULES"
            )
        parameters = rule.get("parameters")
        if parameters is not None and not isinstance(parameters, Mapping):
            raise PlanError(
                f"rules[{index}].parameters must be an object", "INVALID_RULES"
            )
        rendered_rules.append(copy.deepcopy(dict(rule)))

    bypass_actors = document.get("bypass_actors", [])
    if bypass_actors is None:
        bypass_actors = []
    if not isinstance(bypass_actors, list):
        raise PlanError("bypass_actors must be a list", "INVALID_BYPASS_ACTORS")
    rendered_actors: list[dict[str, Any]] = []
    for index, actor in enumerate(bypass_actors):
        if not isinstance(actor, Mapping):
            raise PlanError(
                f"bypass_actors[{index}] must be an object", "INVALID_BYPASS_ACTORS"
            )
        rendered_actors.append(copy.deepcopy(dict(actor)))

    return {
        "name": name,
        "target": target,
        "enforcement": enforcement,
        "conditions": rendered_conditions,
        "bypass_actors": rendered_actors,
        "rules": rendered_rules,
    }


def canonical_json(value: Any) -> bytes:
    """Return the stable compact JSON encoding used for ruleset digests."""

    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def ruleset_digest(document: Mapping[str, Any]) -> str:
    """Return ``sha256:<hex>`` over the writable ruleset body."""

    return "sha256:" + hashlib.sha256(
        canonical_json(writable_ruleset(document))
    ).hexdigest()


def _status_rule(
    checks: Sequence[str],
    bindings: Mapping[str, int],
    strict: bool,
) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for check in checks:
        entry: dict[str, Any] = {"context": check}
        if check in bindings:
            entry["integration_id"] = bindings[check]
        entries.append(entry)
    return {
        "type": "required_status_checks",
        "parameters": {
            "do_not_enforce_on_create": False,
            "strict_required_status_checks_policy": strict,
            "required_status_checks": entries,
        },
    }


def _rule(plan: Mapping[str, Any], rule_type: str) -> Mapping[str, Any] | None:
    rules = plan.get("rules")
    if not isinstance(rules, list):
        return None
    for rule in rules:
        if isinstance(rule, Mapping) and rule.get("type") == rule_type:
            return rule
    return None


def _validate_structure(
    plan: Mapping[str, Any], require_merge_queue: bool, profile: str = THRESHOLD_PROFILE
) -> None:
    status = _rule(plan, "required_status_checks")
    if status is None:
        raise PlanError(
            "plan has no required_status_checks rule", "MISSING_STATUS_CHECKS_RULE"
        )
    parameters = status.get("parameters")
    if not isinstance(parameters, Mapping):
        raise PlanError(
            "required_status_checks rule has no parameters object",
            "INVALID_STATUS_CHECKS_RULE",
        )
    if parameters.get("strict_required_status_checks_policy") is not True:
        raise PlanError(
            "strict_required_status_checks_policy must be true",
            "STRICT_CHECKS_DISABLED",
        )

    merge_queue = _rule(plan, "merge_queue")
    if require_merge_queue and profile != MINIMAL_PROFILE and merge_queue is None:
        raise PlanError("plan has no merge_queue rule", "MISSING_MERGE_QUEUE_RULE")
    if merge_queue is not None:
        merge_parameters = merge_queue.get("parameters")
        if not isinstance(merge_parameters, Mapping):
            raise PlanError(
                "merge_queue rule has no parameters object",
                "INVALID_MERGE_QUEUE_RULE",
            )
        if merge_parameters.get("grouping_strategy") not in ("ALLGREEN", "HEADGREEN"):
            raise PlanError(
                "merge_queue grouping_strategy must be ALLGREEN or HEADGREEN",
                "INVALID_MERGE_QUEUE_RULE",
            )
        if not isinstance(merge_parameters.get("merge_method"), str):
            raise PlanError(
                "merge_queue merge_method must be a string",
                "INVALID_MERGE_QUEUE_RULE",
            )

    pull_request = _rule(plan, "pull_request")
    if pull_request is None:
        raise PlanError("plan has no pull_request rule", "MISSING_PULL_REQUEST_RULE")
    if profile == MINIMAL_PROFILE:
        pull_parameters = pull_request.get("parameters")
        count = (
            pull_parameters.get("required_approving_review_count")
            if isinstance(pull_parameters, Mapping)
            else None
        )
        if type(count) is not int or count < 0:
            raise PlanError(
                "required_approving_review_count must be a non-negative integer",
                "INVALID_REVIEW_COUNT",
            )
    if _rule(plan, "required_linear_history") is None:
        raise PlanError(
            "plan has no required_linear_history rule",
            "MISSING_LINEAR_HISTORY_RULE",
        )


def _validate_target(plan: Mapping[str, Any], branch: str) -> None:
    expected_ref = _branch_ref(branch)
    if plan.get("target") != "branch":
        raise PlanError("plan target must be 'branch'", "INVALID_TARGET")
    conditions = plan.get("conditions")
    if not isinstance(conditions, Mapping):
        raise PlanError("plan has no conditions object", "INVALID_TARGET")
    ref_name = conditions.get("ref_name")
    if not isinstance(ref_name, Mapping):
        raise PlanError("plan has no conditions.ref_name object", "INVALID_TARGET")
    include = ref_name.get("include")
    if not isinstance(include, list):
        raise PlanError("conditions.ref_name.include must be a list", "INVALID_TARGET")
    accepted = {expected_ref, "~DEFAULT_BRANCH", "~ALL"}
    if not any(value in accepted for value in include if isinstance(value, str)):
        raise PlanError(
            f"plan does not target {expected_ref}", "INVALID_TARGET"
        )


def validate_ruleset_plan(
    plan: Mapping[str, Any],
    *,
    expected_checks: Sequence[str] = (),
    expected_apps: Mapping[str, Any] | None = None,
    require_merge_queue: bool = True,
    branch: str | None = None,
    profile: str = THRESHOLD_PROFILE,
) -> None:
    """Fail closed unless ``plan`` passes the audit and the selected profile."""

    if not isinstance(plan, Mapping):
        raise PlanError("plan must be a JSON object", "MALFORMED_PLAN")

    audit = _audit_module()
    try:
        snapshot = audit.parse_snapshot(plan)
    except audit.AuditError as exc:
        raise PlanError(str(exc), exc.code) from None

    profile = _profile(profile)
    expected = set(
        MINIMAL_MANDATORY_CHECKS
        if profile == MINIMAL_PROFILE
        else MANDATORY_CHECKS
    )
    for index, value in enumerate(expected_checks):
        name = _text(value, f"expected_checks[{index}]")
        if profile == MINIMAL_PROFILE and name in ROOT_APPROVAL_ALIASES:
            continue
        expected.add(name)
    bindings = _normalize_apps(expected_apps, frozenset(expected))

    findings = list(audit.audit(snapshot, tuple(sorted(expected)), None))
    checks_by_name = {check.name: check for check in snapshot.checks}
    for name, app_id in sorted(bindings.items()):
        check = checks_by_name.get(name)
        if check is None:
            continue
        expected_name = check.app_name or check.app_slug or "app"
        findings.extend(
            audit._app_findings(check, audit.ExpectedApp(name=expected_name, app_id=app_id))
        )

    if findings:
        ordered = sorted(findings, key=lambda finding: (finding.code, finding.message))
        detail = "; ".join(f"{finding.code}: {finding.message}" for finding in ordered)
        raise PlanError(detail, ordered[0].code)

    _validate_structure(plan, require_merge_queue, profile)
    if branch is not None:
        _validate_target(plan, branch)


def _plan_payload(
    *,
    required_checks: Sequence[str],
    required_apps: Mapping[str, Any],
    remove_bypass_actors: bool,
    merge_queue: bool = True,
    strict: bool = True,
    name: str = DEFAULT_RULESET_NAME,
    branch: str = DEFAULT_BRANCH,
    bypass_actors: Sequence[Mapping[str, Any]] = (),
    profile: str = THRESHOLD_PROFILE,
    required_approving_review_count: int | None = None,
) -> tuple[dict[str, Any], tuple[str, ...], dict[str, int]]:
    profile = _profile(profile)
    review_count = _review_count(profile, required_approving_review_count)
    _boolean(remove_bypass_actors, "remove_bypass_actors")
    _boolean(merge_queue, "merge_queue")
    _boolean(strict, "strict")
    if isinstance(bypass_actors, (str, bytes)) or not isinstance(
        bypass_actors, Sequence
    ):
        raise PlanError("bypass_actors must be a sequence", "INVALID_BYPASS_ACTORS")

    checks = _normalize_checks(required_checks, profile)
    bindings = _normalize_apps(required_apps, frozenset(checks))
    ruleset_name = _text(name, "name")
    ref = _branch_ref(branch)

    retained_actors = (
        [] if remove_bypass_actors else [dict(actor) for actor in bypass_actors]
    )

    rules: list[dict[str, Any]] = [
        _status_rule(checks, bindings, strict),
        {
            "type": "pull_request",
            "parameters": {
                **PULL_REQUEST_PARAMETERS,
                "required_approving_review_count": review_count,
            },
        },
        {"type": "required_linear_history"},
        {"type": "non_fast_forward"},
        {"type": "deletion"},
    ]
    if merge_queue:
        rules.insert(
            1,
            {
                "type": "merge_queue",
                "parameters": dict(MERGE_QUEUE_PARAMETERS),
            },
        )

    plan: dict[str, Any] = {
        "name": ruleset_name,
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": [ref], "exclude": []}},
        "bypass_actors": retained_actors,
        "rules": rules,
    }
    return plan, checks, bindings


def validate_ledger_ruleset_plan(
    plan: Mapping[str, Any],
    *,
    expected_merger_app_id: int | None = None,
    branch: str = LEDGER_BRANCH,
) -> None:
    """Fail closed unless ``plan`` is a minimal-by-construction ledger ruleset."""

    if not isinstance(plan, Mapping):
        raise PlanError("ledger plan must be a JSON object", "MALFORMED_PLAN")
    audit = _audit_module()
    report = audit.audit_ledger_document(
        plan,
        expected_merger_app_id=expected_merger_app_id,
        branch=branch,
    )
    if report.errors:
        first = report.errors[0]
        detail = "; ".join(f"{finding.code}: {finding.message}" for finding in report.errors)
        raise PlanError(detail, first.code)


def build_ledger_ruleset_plan(
    merger_app_id: Any,
    *,
    branch: str = LEDGER_BRANCH,
    name: str = LEDGER_RULESET_NAME,
) -> dict[str, Any]:
    """Build the dedicated ledger protection ruleset.

    Only the configured merger App Integration may bypass ``update`` while it
    appends ledger events; no users, admins, teams, or deploy keys bypass.
    """

    app_id = _app_id(merger_app_id, "merger_app_id")
    branch_value = _text(branch, "branch")
    if "/" in branch_value or branch_value.startswith("~"):
        raise PlanError("ledger branch must be a plain branch name", "INVALID_BRANCH")
    plan = {
        "name": _text(name, "name"),
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {
                "include": [f"refs/heads/{branch_value}"],
                "exclude": [],
            }
        },
        "bypass_actors": [
            {
                "actor_id": app_id,
                "actor_type": "Integration",
                "bypass_mode": "always",
            }
        ],
        "rules": [
            {
                "type": "update",
                "parameters": {"update_allows_fetch_and_merge": False},
            },
            {"type": "deletion"},
            {"type": "non_fast_forward"},
        ],
    }
    validate_ledger_ruleset_plan(plan, expected_merger_app_id=app_id, branch=branch_value)
    return plan


def build_ruleset_plan(
    *,
    required_checks: Sequence[str],
    required_apps: Mapping[str, Any],
    remove_bypass_actors: bool,
    merge_queue: bool = True,
    strict: bool = True,
    name: str = DEFAULT_RULESET_NAME,
    branch: str = DEFAULT_BRANCH,
    bypass_actors: Sequence[Mapping[str, Any]] = (),
    profile: str = THRESHOLD_PROFILE,
    required_approving_review_count: int | None = None,
) -> dict[str, Any]:
    """Build a GitHub ruleset payload and validate it before returning it."""

    plan, checks, bindings = _plan_payload(
        required_checks=required_checks,
        required_apps=required_apps,
        remove_bypass_actors=remove_bypass_actors,
        merge_queue=merge_queue,
        strict=strict,
        name=name,
        branch=branch,
        bypass_actors=bypass_actors,
        profile=profile,
        required_approving_review_count=required_approving_review_count,
    )
    validate_ruleset_plan(
        plan,
        expected_checks=checks,
        expected_apps=bindings,
        require_merge_queue=True,
        branch=_branch_ref(branch),
        profile=profile,
    )
    return plan


def _read_json(path: Path) -> Any:
    if not path.is_file():
        raise PlanError("input JSON is missing or is not a file", "INPUT_UNREADABLE")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise PlanError(
            f"input JSON cannot be read: {exc.__class__.__name__}",
            "INPUT_UNREADABLE",
        ) from None
    if not text.strip():
        raise PlanError("input JSON is empty", "MALFORMED_JSON")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise PlanError(
            f"input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}",
            "MALFORMED_JSON",
        ) from None


def _snapshot_branch(document: Mapping[str, Any]) -> str:
    conditions = document.get("conditions")
    if isinstance(conditions, Mapping):
        ref_name = conditions.get("ref_name")
        if isinstance(ref_name, Mapping):
            include = ref_name.get("include")
            if isinstance(include, list):
                for value in include:
                    if isinstance(value, str) and value.strip():
                        return value
    return DEFAULT_BRANCH


def _from_ruleset(document: Mapping[str, Any]) -> dict[str, Any]:
    audit = _audit_module()
    try:
        snapshot = audit.parse_snapshot(document)
    except audit.AuditError as exc:
        raise PlanError(str(exc), exc.code) from None
    name = document.get("name")
    review_count = 0
    for rule in document.get("rules", []) if isinstance(document.get("rules"), list) else []:
        if isinstance(rule, Mapping) and rule.get("type") == "pull_request":
            params = rule.get("parameters")
            if isinstance(params, Mapping) and type(params.get("required_approving_review_count")) is int:
                review_count = params["required_approving_review_count"]
    root_present = any(
        check.name in ROOT_APPROVAL_ALIASES for check in snapshot.checks
    )
    profile = (
        MINIMAL_PROFILE
        if review_count >= MINIMAL_REVIEW_COUNT and not root_present
        else THRESHOLD_PROFILE
    )
    return {
        "required_checks": [check.name for check in snapshot.checks],
        "required_apps": {
            check.name: check.app_id
            for check in snapshot.checks
            if check.app_id is not None
        },
        "remove_bypass_actors": True,
        "merge_queue": True,
        "strict": True,
        "bypass_actors": [dict(actor) for actor in snapshot.bypass_actors],
        "name": name if isinstance(name, str) and name.strip() else DEFAULT_RULESET_NAME,
        "branch": _snapshot_branch(document),
        "profile": profile,
        "required_approving_review_count": review_count,
    }


def _from_spec(document: Mapping[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(document) - SPEC_KEYS)
    if unknown:
        raise PlanError(
            f"unknown plan input keys: {', '.join(unknown)}", "UNKNOWN_INPUT_KEY"
        )
    checks = document.get("required_checks", [])
    if checks is None:
        checks = []
    if isinstance(checks, (str, bytes)) or not isinstance(checks, Sequence):
        raise PlanError("required_checks must be a list", "INVALID_CHECKS")
    apps = document.get("required_apps", {})
    if apps is None:
        apps = {}
    if not isinstance(apps, Mapping):
        raise PlanError("required_apps must be an object", "INVALID_APPS")
    bypass = document.get("bypass_actors", [])
    if bypass is None:
        bypass = []
    if isinstance(bypass, (str, bytes)) or not isinstance(bypass, Sequence):
        raise PlanError("bypass_actors must be a list", "INVALID_BYPASS_ACTORS")
    return {
        "required_checks": list(checks),
        "required_apps": dict(apps),
        "remove_bypass_actors": document.get("remove_bypass_actors", True),
        "merge_queue": document.get("merge_queue", True),
        "strict": document.get("strict", True),
        "bypass_actors": list(bypass),
        "name": document.get("name", DEFAULT_RULESET_NAME),
        "branch": document.get("branch", DEFAULT_BRANCH),
        "profile": document.get("profile", THRESHOLD_PROFILE),
        "required_approving_review_count": document.get(
            "required_approving_review_count"
        ),
    }


def _plan_input(document: Any) -> dict[str, Any]:
    if not isinstance(document, Mapping):
        raise PlanError("plan input JSON must be an object", "MALFORMED_INPUT")
    if any(key in document for key in ("rules", "required_status_checks", "enforcement")):
        return _from_ruleset(document)
    return _from_spec(document)


def plan_from_document(
    document: Any, *, validate: bool = True, profile: str | None = None
) -> dict[str, Any]:
    """Build a plan payload from a plan spec or an exported ruleset snapshot.

    ``validate=False`` is for offline diff review of a deliberately unsafe
    desired document. It still rejects malformed input but does not fail closed
    on the #672 requirements, so the diff can report what would be lost.
    """

    values = _plan_input(document)
    selected_profile = profile if profile is not None else values.get("profile", THRESHOLD_PROFILE)
    plan, checks, bindings = _plan_payload(
        required_checks=values["required_checks"],
        required_apps=values["required_apps"],
        remove_bypass_actors=values["remove_bypass_actors"],
        merge_queue=values["merge_queue"],
        strict=values["strict"],
        name=values["name"],
        branch=values["branch"],
        bypass_actors=values["bypass_actors"],
        profile=selected_profile,
        required_approving_review_count=values.get(
            "required_approving_review_count"
        ),
    )
    if validate:
        validate_ruleset_plan(
            plan,
            expected_checks=checks,
            expected_apps=bindings,
            require_merge_queue=True,
            branch=_branch_ref(values["branch"]),
            profile=selected_profile,
        )
    return plan


def _parse_required_app(value: str) -> tuple[str, str]:
    name, separator, identifier = value.rpartition("=")
    if not separator or not name or not identifier:
        raise PlanError(
            "--required-app must be CHECK=APP_ID", "INVALID_ARGUMENT"
        )
    return _text(name, "--required-app check"), identifier


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-json",
        type=Path,
        help="JSON plan input or an exported ruleset/branch-protection snapshot",
    )
    parser.add_argument(
        "--required-check",
        action="append",
        default=[],
        help="additional required check name (repeatable)",
    )
    parser.add_argument(
        "--required-app",
        action="append",
        default=[],
        metavar="CHECK=APP_ID",
        help="bind a required check to a GitHub App id (repeatable)",
    )
    parser.add_argument("--name", help="ruleset name")
    parser.add_argument("--branch", help="protected branch or ~DEFAULT_BRANCH")
    parser.add_argument(
        "--keep-bypass-actors",
        action="store_true",
        help="retain input bypass actors; the plan then fails closed",
    )
    parser.add_argument(
        "--no-merge-queue",
        action="store_true",
        help="omit the merge queue; the plan then fails closed",
    )
    parser.add_argument(
        "--no-strict",
        action="store_true",
        help="disable strict status checks; the plan then fails closed",
    )
    parser.add_argument(
        "--profile",
        choices=CLI_PROFILES,
        help="C0 approval profile: single-owner (verdict + human approval, no "
        "root-approval) or multi-custodian (verdict + root-approval); defaults "
        "to input or multi-custodian. Legacy aliases minimal/threshold are accepted",
    )
    parser.add_argument(
        "--required-approving-review-count",
        type=int,
        help="required human approvals; single-owner defaults to 0 because the trusted verdict enforces human trustee approval",
    )
    parser.add_argument(
        "--ledger-merger-app",
        type=int,
        help="build the dedicated ledger ruleset for this merger App integration id",
    )
    parser.add_argument("--ledger-branch", default=LEDGER_BRANCH)
    args = parser.parse_args(argv)
    if args.ledger_merger_app is not None:
        try:
            ledger_plan = build_ledger_ruleset_plan(
                args.ledger_merger_app, branch=args.ledger_branch
            )
        except PlanError as exc:
            sys.stderr.write(f"ruleset plan: FAIL ({exc.code}): {exc}\n")
            return 1
        sys.stdout.write(json.dumps(ledger_plan, indent=2, sort_keys=True) + "\n")
        return 0

    try:
        values: dict[str, Any] = {}
        if args.input_json is not None:
            values = _plan_input(_read_json(args.input_json))

        checks = list(values.get("required_checks", []))
        checks.extend(args.required_check)
        apps = dict(values.get("required_apps", {}))
        for item in args.required_app:
            check, app = _parse_required_app(item)
            apps[check] = app

        remove_bypass = values.get("remove_bypass_actors", True)
        if args.keep_bypass_actors:
            remove_bypass = False
        merge_queue = values.get("merge_queue", True)
        if args.no_merge_queue:
            merge_queue = False
        strict = values.get("strict", True)
        if args.no_strict:
            strict = False

        plan = build_ruleset_plan(
            required_checks=checks,
            required_apps=apps,
            remove_bypass_actors=remove_bypass,
            merge_queue=merge_queue,
            strict=strict,
            name=args.name if args.name is not None else values.get("name", DEFAULT_RULESET_NAME),
            branch=args.branch if args.branch is not None else values.get("branch", DEFAULT_BRANCH),
            bypass_actors=values.get("bypass_actors", []),
            profile=args.profile if args.profile is not None else values.get("profile", THRESHOLD_PROFILE),
            required_approving_review_count=(
                args.required_approving_review_count
                if args.required_approving_review_count is not None
                else values.get("required_approving_review_count")
            ),
        )
    except PlanError as exc:
        sys.stderr.write(f"ruleset plan: FAIL ({exc.code}): {exc}\n")
        return 1

    sys.stdout.write(json.dumps(plan, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
