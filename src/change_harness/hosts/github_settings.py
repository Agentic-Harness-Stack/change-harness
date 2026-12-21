"""One-click GitHub settings for a consumer repository.

The module reads the ``change-harness.yaml`` written by the bootstrap step and
plans or applies the repository settings the change-harness gate needs:

* the required ``change-harness/verdict`` status check and main-branch rules,
* the protected ``admission`` environment with a ``main`` deployment policy,
* the configured GitHub App installation,
* an optional merge queue rule.

``plan`` is the default and never writes. ``apply`` is explicit, additive, and
idempotent. It creates only the ruleset and environment that change-harness
owns; it never edits an unrelated ruleset or classic branch protection, and it
refuses to remove existing environment protection. A refused change reports the
exact manual action instead of overwriting it. Tokens are read from the
environment and are never printed.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from . import consumer_config

DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_CONFIG = Path("change-harness.yaml")
DEFAULT_TOKEN_ENV = "GITHUB_TOKEN"
DEFAULT_BRANCH = "main"
DEFAULT_ENVIRONMENT = "admission"
REQUIRED_CHECK = "change-harness/verdict"
APP_BOUND_CHECKS = frozenset(
    {
        REQUIRED_CHECK,
        "change-harness/root-approval",
        "root-approval",
    }
)
MANAGED_RULESET_NAME = "change-harness-gate"
SCHEMA = "change-harness/github-settings/v0.1"
MISSING_APP_ID_BLOCKER = (
    "app.app_id is required so required checks are bound to the adjudicator App; "
    "set app.app_id in change-harness.yaml (GitHub ruleset integration_id)"
)


class GitHubSettingsError(RuntimeError):
    """A settings failure whose message is safe to show."""


class ConfigError(GitHubSettingsError, ValueError):
    """The local change-harness.yaml is missing or malformed."""


class TransportError(GitHubSettingsError):
    """A GitHub request could not be sent or decoded."""


@dataclass(frozen=True)
class HttpResponse:
    status: int
    payload: Any = None


@runtime_checkable
class HttpTransport(Protocol):
    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: Mapping[str, Any] | None = None,
    ) -> HttpResponse:
        ...


class UrllibHttpTransport:
    """HTTPS-only production transport using urllib and JSON."""

    def __init__(self, timeout: float = 30.0) -> None:
        self._timeout = timeout

    def request(
        self,
        method: str,
        url: str,
        token: str | None,
        payload: Mapping[str, Any] | None = None,
    ) -> HttpResponse:
        if not url.startswith("https://"):
            raise TransportError("GitHub API URL must use HTTPS")
        data = None
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "change-harness-settings",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if payload is not None:
            data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                body = response.read()
                status = response.status
        except urllib.error.HTTPError as exc:
            status = exc.code
            body = exc.read()
            exc.close()
        except (urllib.error.URLError, TimeoutError, OSError):
            raise TransportError(f"network error for {method} {url}") from None
        decoded: Any = None
        if body:
            try:
                decoded = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise TransportError(f"GitHub API {method} {url} returned invalid JSON") from None
        return HttpResponse(status=status, payload=decoded)


# ---------------------------------------------------------------------------
# Configuration parsing (delegated to consumer_config)
# ---------------------------------------------------------------------------


def parse_yaml(text: str) -> Any:
    """Parse the strict YAML/JSON subset using the shared consumer loader."""

    try:
        return consumer_config.parse_yaml(text)
    except consumer_config.ConsumerConfigError as exc:
        raise ConfigError(str(exc)) from None


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SettingsConfig:
    repository: str
    branch: str = DEFAULT_BRANCH
    required_checks: tuple[str, ...] = (REQUIRED_CHECK,)
    environment: str = DEFAULT_ENVIRONMENT
    deployment_branch: str = DEFAULT_BRANCH
    can_admins_bypass: bool = False
    app_slug: str | None = None
    app_id: int | None = None
    installation_id: int | None = None
    merge_queue_enabled: bool = False
    merge_queue_method: str = "SQUASH"
    block_force_push: bool = True
    block_deletion: bool = True
    require_linear_history: bool = True


def _root_app_identity(path: Path | str) -> tuple[int, str | None, int | None] | None:
    """Read the adjudicator App identity from root/apps.yaml when config has no app.app_id."""

    apps_path = Path(path).resolve().parent / "root" / "apps.yaml"
    try:
        text = apps_path.read_text(encoding="utf-8")
    except OSError:
        return None
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- "):
            current = {}
            entries.append(current)
            line = line[2:].strip()
        if current is None or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip().strip('"').strip("'")
        current[key.strip()] = value
    for entry in entries:
        if entry.get("role") != "adjudicator":
            continue
        app_id_text = entry.get("app_id", "")
        if not app_id_text.isdigit() or int(app_id_text) <= 0:
            continue
        installation_text = entry.get("installation_id", "")
        installation_id = (
            int(installation_text)
            if installation_text.isdigit() and int(installation_text) > 0
            else None
        )
        return int(app_id_text), entry.get("slug") or None, installation_id
    return None


def load_config(path: Path | str) -> SettingsConfig:
    """Load settings through the shared consumer configuration model."""

    try:
        config = consumer_config.load_config(path)
    except consumer_config.ConsumerConfigError as exc:
        raise ConfigError(str(exc)) from None
    if config.repository is None:
        raise ConfigError("repository is required")
    app_slug = config.app.slug
    app_id = config.app.app_id
    installation_id = config.app.installation_id
    if app_id is None:
        fallback = _root_app_identity(path)
        if fallback is not None:
            app_id, fallback_slug, fallback_installation = fallback
            app_slug = app_slug or fallback_slug
            installation_id = (
                installation_id if installation_id is not None else fallback_installation
            )
    if app_id is None:
        raise ConfigError(MISSING_APP_ID_BLOCKER)
    if app_id <= 0:
        raise ConfigError(
            "app.app_id must be a positive integer to bind required checks "
            "to the adjudicator App"
        )
    return SettingsConfig(
        repository=config.repository,
        branch=config.branch,
        required_checks=config.required_checks,
        environment=config.environment,
        deployment_branch=config.deployment_branch,
        can_admins_bypass=config.can_admins_bypass,
        app_slug=app_slug,
        app_id=app_id,
        installation_id=installation_id,
        merge_queue_enabled=config.merge_queue_enabled,
        merge_queue_method=config.merge_queue_method,
        block_force_push=config.block_force_push,
        block_deletion=config.block_deletion,
        require_linear_history=config.require_linear_history,
    )


# ---------------------------------------------------------------------------
# Plan and apply
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SettingsAction:
    kind: str
    summary: str
    method: str | None = None
    url: str | None = None
    payload: Mapping[str, Any] | None = None
    permission: str = "Repository administration: read and write"
    manual: bool = False


@dataclass(frozen=True)
class SettingsCheck:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class SettingsPlan:
    actions: tuple[SettingsAction, ...] = ()
    blockers: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    checks: tuple[SettingsCheck, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.actions and not self.blockers


@dataclass
class _CurrentSettings:
    checks: set[str]
    check_apps: dict[str, int | None] = field(default_factory=dict)
    non_fast_forward: bool = False
    deletion: bool = False
    linear_history: bool = False
    merge_queue: bool = False
    merge_method: str | None = None


def _safe_message(payload: Any) -> str:
    if not isinstance(payload, Mapping):
        return ""
    message = payload.get("message")
    return message[:160] if isinstance(message, str) and message else ""


def _rule_type(rule: Any) -> str:
    if not isinstance(rule, Mapping) or not isinstance(rule.get("type"), str):
        raise GitHubSettingsError("ruleset contains a malformed rule; repair it manually")
    return rule["type"]


def _check_contexts(parameters: Any) -> set[str]:
    if not isinstance(parameters, Mapping):
        return set()
    values = parameters.get("required_status_checks")
    if not isinstance(values, list):
        return set()
    contexts: set[str] = set()
    for item in values:
        if isinstance(item, Mapping) and isinstance(item.get("context"), str):
            contexts.add(item["context"])
    return contexts


def _validated_app_id(value: Any, label: str = "app.app_id") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GitHubSettingsError(
            f"{label} must be a positive integer to bind required checks to an App"
        )
    return value


def _config_app_id(config: SettingsConfig) -> int:
    if config.app_id is None:
        raise GitHubSettingsError(MISSING_APP_ID_BLOCKER)
    return _validated_app_id(config.app_id)


def _record_check(
    current: _CurrentSettings, context: str, app_id: int | None
) -> None:
    if context in current.check_apps and current.check_apps[context] != app_id:
        raise GitHubSettingsError(
            f"required check {context!r} has conflicting app bindings; "
            "repair the ruleset manually"
        )
    current.checks.add(context)
    current.check_apps[context] = app_id


def _ruleset_check_bindings(parameters: Any) -> dict[str, int | None]:
    if not isinstance(parameters, Mapping):
        return {}
    values = parameters.get("required_status_checks")
    if not isinstance(values, list):
        return {}
    bindings: dict[str, int | None] = {}
    for item in values:
        if not isinstance(item, Mapping):
            continue
        context = item.get("context")
        if not isinstance(context, str):
            continue
        integration_id = item.get("integration_id")
        if integration_id is not None:
            try:
                app_id = _validated_app_id(
                    integration_id,
                    f"required check {context!r} integration_id",
                )
            except GitHubSettingsError:
                raise GitHubSettingsError(
                    f"required check {context!r} has an invalid integration_id; "
                    "repair the ruleset manually"
                ) from None
        else:
            app_id = None
        if context in bindings and bindings[context] != app_id:
            raise GitHubSettingsError(
                f"required check {context!r} has conflicting app bindings; "
                "repair the ruleset manually"
            )
        bindings[context] = app_id
    return bindings


def _branch_protection_check_bindings(
    status: Mapping[str, Any],
) -> dict[str, int | None]:
    bindings: dict[str, int | None] = {}
    contexts = status.get("contexts")
    if isinstance(contexts, list):
        for item in contexts:
            if isinstance(item, str):
                bindings.setdefault(item, None)
    explicit: dict[str, int | None] = {}
    checks = status.get("checks")
    if isinstance(checks, list):
        for item in checks:
            if not isinstance(item, Mapping):
                continue
            context = item.get("context")
            if not isinstance(context, str):
                continue
            app_id = item.get("app_id")
            if app_id == -1:
                app_id = None
            elif app_id is not None:
                try:
                    app_id = _validated_app_id(
                        app_id, f"required check {context!r} app_id"
                    )
                except GitHubSettingsError:
                    raise GitHubSettingsError(
                        f"branch protection required check {context!r} has an "
                        "invalid app_id; repair it manually"
                    ) from None
            if context in explicit and explicit[context] != app_id:
                raise GitHubSettingsError(
                    f"branch protection required check {context!r} has conflicting "
                    "app bindings; repair it manually"
                )
            explicit[context] = app_id
            bindings[context] = app_id
    return bindings


def _check_satisfied(
    current: _CurrentSettings, context: str, app_id: int
) -> bool:
    if context not in current.checks:
        return False
    if context in APP_BOUND_CHECKS:
        return current.check_apps.get(context) == app_id
    return True


def _ruleset_targets_branch(detail: Mapping[str, Any], branch: str) -> bool:
    conditions = detail.get("conditions")
    if not isinstance(conditions, Mapping):
        return False
    ref_name = conditions.get("ref_name")
    if not isinstance(ref_name, Mapping):
        return False
    include = ref_name.get("include")
    if not isinstance(include, list):
        return False
    accepted = {f"refs/heads/{branch}", "~DEFAULT_BRANCH", "~ALL"}
    return any(entry in accepted for entry in include if isinstance(entry, str))


def _apply_ruleset(current: _CurrentSettings, detail: Mapping[str, Any], branch: str) -> None:
    if detail.get("target") != "branch" or detail.get("enforcement") != "active":
        return
    if not _ruleset_targets_branch(detail, branch):
        return
    rules = detail.get("rules")
    if not isinstance(rules, list):
        raise GitHubSettingsError("ruleset is missing its rules list; repair it manually")
    for rule in rules:
        rule_type = _rule_type(rule)
        parameters = rule.get("parameters") if isinstance(rule, Mapping) else None
        if rule_type == "required_status_checks":
            for context, app_id in _ruleset_check_bindings(parameters).items():
                _record_check(current, context, app_id)
        elif rule_type == "non_fast_forward":
            current.non_fast_forward = True
        elif rule_type == "deletion":
            current.deletion = True
        elif rule_type == "required_linear_history":
            current.linear_history = True
        elif rule_type == "merge_queue":
            current.merge_queue = True
            if isinstance(parameters, Mapping) and isinstance(
                parameters.get("merge_method"), str
            ):
                current.merge_method = parameters["merge_method"].upper()


def _apply_branch_protection(current: _CurrentSettings, body: Mapping[str, Any]) -> None:
    status = body.get("required_status_checks")
    if isinstance(status, Mapping):
        for context, app_id in _branch_protection_check_bindings(status).items():
            _record_check(current, context, app_id)
    allow_force = body.get("allow_force_pushes")
    if isinstance(allow_force, Mapping) and allow_force.get("enabled") is False:
        current.non_fast_forward = True
    allow_deletions = body.get("allow_deletions")
    if isinstance(allow_deletions, Mapping) and allow_deletions.get("enabled") is False:
        current.deletion = True
    linear = body.get("required_linear_history")
    if isinstance(linear, Mapping) and linear.get("enabled") is True:
        current.linear_history = True


def _status_rule(
    contexts: Sequence[str], app_id: int
) -> dict[str, Any]:
    app_id = _validated_app_id(app_id)
    entries: list[dict[str, Any]] = []
    for context in contexts:
        entry: dict[str, Any] = {"context": context}
        if context in APP_BOUND_CHECKS:
            entry["integration_id"] = app_id
        entries.append(entry)
    return {
        "type": "required_status_checks",
        "parameters": {
            "strict_required_status_checks_policy": True,
            "required_status_checks": entries,
        },
    }


def _desired_rules(config: SettingsConfig) -> list[dict[str, Any]]:
    app_id = _config_app_id(config)
    rules: list[dict[str, Any]] = [_status_rule(config.required_checks, app_id)]
    if config.block_force_push:
        rules.append({"type": "non_fast_forward"})
    if config.block_deletion:
        rules.append({"type": "deletion"})
    if config.require_linear_history:
        rules.append({"type": "required_linear_history"})
    if config.merge_queue_enabled:
        rules.append(
            {
                "type": "merge_queue",
                "parameters": {"merge_method": config.merge_queue_method},
            }
        )
    return rules


def _create_ruleset_payload(config: SettingsConfig) -> dict[str, Any]:
    return {
        "name": MANAGED_RULESET_NAME,
        "target": "branch",
        "enforcement": "active",
        "conditions": {
            "ref_name": {
                "include": [f"refs/heads/{config.branch}"],
                "exclude": [],
            }
        },
        "rules": _desired_rules(config),
        "bypass_actors": [],
    }


def _writable_ruleset(detail: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "name": detail.get("name"),
        "target": detail.get("target"),
        "enforcement": detail.get("enforcement"),
        "conditions": copy.deepcopy(detail.get("conditions")),
        "rules": copy.deepcopy(detail.get("rules")),
    }
    if "bypass_actors" in detail:
        result["bypass_actors"] = copy.deepcopy(detail.get("bypass_actors"))
    return result


def _merge_ruleset_payload(
    detail: Mapping[str, Any], config: SettingsConfig
) -> dict[str, Any]:
    app_id = _config_app_id(config)
    result = _writable_ruleset(detail)
    result["name"] = MANAGED_RULESET_NAME
    result["target"] = "branch"
    result["enforcement"] = "active"

    conditions = result.get("conditions")
    if conditions is None:
        conditions = {}
    if not isinstance(conditions, dict):
        raise GitHubSettingsError("managed ruleset conditions are malformed; repair it manually")
    result["conditions"] = conditions
    ref_name = conditions.get("ref_name")
    if ref_name is None:
        ref_name = {}
    if not isinstance(ref_name, dict):
        raise GitHubSettingsError(
            "managed ruleset ref_name conditions are malformed; repair it manually"
        )
    conditions["ref_name"] = ref_name
    include = ref_name.get("include")
    if include is None:
        include = []
    if not isinstance(include, list):
        raise GitHubSettingsError(
            "managed ruleset include conditions are malformed; repair it manually"
        )
    target_ref = f"refs/heads/{config.branch}"
    if target_ref not in include:
        include.append(target_ref)
    ref_name["include"] = include
    if not isinstance(ref_name.get("exclude"), list):
        ref_name["exclude"] = []

    rules = result.get("rules")
    if not isinstance(rules, list):
        raise GitHubSettingsError("managed ruleset is missing its rules list; repair it manually")
    for rule in rules:
        _rule_type(rule)

    status_index = next(
        (index for index, rule in enumerate(rules) if _rule_type(rule) == "required_status_checks"),
        None,
    )
    if status_index is None:
        rules.append(_status_rule(config.required_checks, app_id))
    else:
        rule = rules[status_index]
        parameters = rule.get("parameters")
        if not isinstance(parameters, dict):
            raise GitHubSettingsError(
                "managed ruleset required_status_checks parameters are malformed; repair it manually"
            )
        raw_entries = parameters.get("required_status_checks", [])
        if raw_entries is None:
            raw_entries = []
        if not isinstance(raw_entries, list):
            raise GitHubSettingsError(
                "managed ruleset required_status_checks entries are malformed; "
                "repair it manually"
            )
        existing_entries: dict[str, dict[str, Any]] = {}
        for raw_entry in raw_entries:
            if not isinstance(raw_entry, Mapping):
                raise GitHubSettingsError(
                    "managed ruleset required_status_checks entries are malformed; "
                    "repair it manually"
                )
            context = raw_entry.get("context")
            if not isinstance(context, str):
                raise GitHubSettingsError(
                    "managed ruleset required_status_checks entries are malformed; "
                    "repair it manually"
                )
            if context in existing_entries:
                raise GitHubSettingsError(
                    f"managed ruleset required check {context!r} appears more than "
                    "once; repair it manually"
                )
            existing_entries[context] = copy.deepcopy(dict(raw_entry))
        contexts = set(existing_entries)
        for context in config.required_checks:
            contexts.add(context)
        merged_entries: list[dict[str, Any]] = []
        for context in sorted(contexts):
            existing = existing_entries.get(context)
            if context in APP_BOUND_CHECKS:
                merged_entries.append(
                    {"context": context, "integration_id": app_id}
                )
            elif existing is not None:
                merged_entries.append(existing)
            else:
                merged_entries.append({"context": context})
        parameters["required_status_checks"] = merged_entries
        parameters["strict_required_status_checks_policy"] = True

    present = {_rule_type(rule) for rule in rules}
    for rule in _desired_rules(config):
        rule_type = _rule_type(rule)
        if rule_type == "required_status_checks":
            continue
        if rule_type == "merge_queue":
            existing = next(
                (item for item in rules if _rule_type(item) == "merge_queue"), None
            )
            if existing is None:
                rules.append(rule)
            else:
                parameters = existing.get("parameters")
                if not isinstance(parameters, dict):
                    parameters = {}
                parameters["merge_method"] = config.merge_queue_method
                existing["parameters"] = parameters
            continue
        if rule_type not in present:
            rules.append(rule)
    return result


class GitHubSettingsClient:
    """Read, plan, and apply GitHub settings for one configuration."""

    def __init__(
        self,
        transport: HttpTransport,
        config: SettingsConfig,
        token: str,
        api_base: str = DEFAULT_API_BASE,
    ) -> None:
        if not token:
            raise GitHubSettingsError("missing GitHub token")
        if not api_base.startswith("https://"):
            raise GitHubSettingsError("GitHub API base must use HTTPS")
        self._transport = transport
        self._config = config
        self._token = token
        self._api_base = api_base.rstrip("/")
        owner, name = config.repository.split("/", 1)
        self._repo_path = f"/repos/{_quote(owner)}/{_quote(name)}"

    def plan(self) -> SettingsPlan:
        actions: list[SettingsAction] = []
        blockers: list[str] = []
        warnings: list[str] = []
        checks: list[SettingsCheck] = []
        if self._config.app_id is None:
            return SettingsPlan(
                blockers=(MISSING_APP_ID_BLOCKER,),
                checks=(
                    SettingsCheck(
                        "required-check-app-binding",
                        False,
                        "app.app_id is missing; required checks cannot be App-bound",
                    ),
                ),
            )
        _config_app_id(self._config)
        self._require_repository()
        self._plan_app(actions, blockers, checks)
        self._plan_environment(actions, blockers, checks)
        self._plan_rulesets(actions, blockers, warnings, checks)
        return SettingsPlan(
            actions=tuple(actions),
            blockers=tuple(blockers),
            warnings=tuple(warnings),
            checks=tuple(checks),
        )

    def apply(self, plan: SettingsPlan | None = None) -> list[str]:
        current = plan or self.plan()
        if current.blockers:
            raise GitHubSettingsError(
                "cannot apply; resolve the manual action first: "
                + " | ".join(current.blockers)
            )
        if not current.actions:
            return []
        executed: list[str] = []
        for action in current.actions:
            if action.manual:
                raise GitHubSettingsError(
                    f"cannot apply manual action: {action.summary}"
                )
            if action.method is None or action.url is None:
                raise GitHubSettingsError(
                    f"cannot apply action without method/url: {action.summary}"
                )
            response = self._request(
                action.method,
                action.url,
                action.payload,
                permission=action.permission,
            )
            expected = {200, 201, 204}
            if response.status not in expected:
                raise self._response_error(
                    action.method,
                    action.url,
                    response,
                    action.permission,
                )
            executed.append(action.summary)
        verification = self.plan()
        if verification.blockers or verification.actions:
            remaining = list(verification.blockers) + [
                action.summary for action in verification.actions
            ]
            raise GitHubSettingsError(
                "apply did not converge; remaining changes: " + " | ".join(remaining)
            )
        return executed

    def _require_repository(self) -> None:
        response = self._request(
            "GET",
            self._url(self._repo_path),
            permission="Contents: read (repository metadata)",
        )
        if response.status == 404:
            raise GitHubSettingsError(
                f"repository {self._config.repository} was not found or the token cannot read it "
                "(HTTP 404). Action: verify the slug and grant the token repository read access."
            )
        if response.status != 200:
            raise self._response_error(
                "GET",
                self._url(self._repo_path),
                response,
                "Contents: read (repository metadata)",
            )

    def _plan_app(
        self,
        actions: list[SettingsAction],
        blockers: list[str],
        checks: list[SettingsCheck],
    ) -> None:
        del actions
        if (
            self._config.app_slug is None
            and self._config.app_id is None
            and self._config.installation_id is None
        ):
            checks.append(
                SettingsCheck(
                    "app-installation", True, "no App configured; installation check skipped"
                )
            )
            return
        url = self._url(f"{self._repo_path}/installation")
        # The installation lookup endpoint is read-only and may return 401/403
        # when an administrator token (which cannot call the App-JWT endpoint) is
        # used. The intended 401/403 branches below turn that into an actionable
        # blocker instead of aborting the whole settings plan.
        try:
            response = self._transport.request("GET", url, self._token)
        except TransportError:
            raise
        except OSError as exc:
            raise TransportError(f"network error for GET {url}: {exc}") from None
        expected_name = self._config.app_slug or self._config.repository
        if response.status == 404:
            blockers.append(
                f"GitHub App {expected_name!r} is not installed on "
                f"{self._config.repository}. Action: install the App on this repository; "
                "the repository settings API cannot install an App."
            )
            checks.append(
                SettingsCheck("app-installation", False, "App installation not found")
            )
            return
        if response.status in (401, 403):
            if self._config.app_id is not None and self._config.installation_id is not None:
                # Administrator tokens can manage rulesets but cannot call the
                # App-JWT installation endpoint. When the consumer config already
                # pins both ids, the admission/identity flow verified the
                # installation; do not dead-end the settings plan on this lookup.
                checks.append(
                    SettingsCheck(
                        "app-installation",
                        True,
                        "configured app_id and installation_id; installation endpoint not readable with this token",
                    )
                )
                return
            blockers.append(
                f"cannot verify the GitHub App installation for {self._config.repository} "
                f"(HTTP {response.status}). Action: use a token that can read the repository "
                "installation, or install the App manually before applying settings."
            )
            checks.append(
                SettingsCheck("app-installation", False, "installation not readable")
            )
            return
        if response.status != 200:
            raise self._response_error("GET", url, response, "App installation: read")
        payload = response.payload
        if not isinstance(payload, Mapping):
            raise GitHubSettingsError("App installation response is not a JSON object")
        actual_slug = payload.get("app_slug")
        actual_app_id = payload.get("app_id")
        actual_installation = payload.get("id")
        mismatches: list[str] = []
        if self._config.app_slug is not None and actual_slug != self._config.app_slug:
            mismatches.append(
                f"slug {actual_slug!r} does not match {self._config.app_slug!r}"
            )
        if self._config.app_id is not None and actual_app_id != self._config.app_id:
            mismatches.append(
                f"app_id {actual_app_id!r} does not match {self._config.app_id!r}"
            )
        if (
            self._config.installation_id is not None
            and actual_installation != self._config.installation_id
        ):
            mismatches.append(
                f"installation id {actual_installation!r} does not match "
                f"{self._config.installation_id!r}"
            )
        if mismatches:
            blockers.append(
                "GitHub App installation does not match change-harness.yaml: "
                + "; ".join(mismatches)
                + ". Action: install the configured App on this repository."
            )
            checks.append(
                SettingsCheck("app-installation", False, "; ".join(mismatches))
            )
            return
        checks.append(
            SettingsCheck("app-installation", True, "configured App is installed")
        )

    def _load_environment_branch_policies(
        self, policies_url: str
    ) -> list[tuple[str, str]]:
        policies_response = self._request(
            "GET", policies_url, permission="Environments: read"
        )
        if policies_response.status != 200:
            raise self._response_error(
                "GET", policies_url, policies_response, "Environments: read"
            )
        payload = policies_response.payload
        if not isinstance(payload, Mapping):
            raise GitHubSettingsError("deployment branch policy response is not a JSON object")
        raw_policies = payload.get("branch_policies")
        if not isinstance(raw_policies, list):
            raise GitHubSettingsError(
                "deployment branch policy response is missing branch_policies"
            )
        entries: list[tuple[str, str]] = []
        for item in raw_policies:
            if not isinstance(item, Mapping) or not isinstance(item.get("name"), str):
                raise GitHubSettingsError("deployment branch policy entry is malformed")
            entry_type = item.get("type")
            if not isinstance(entry_type, str):
                raise GitHubSettingsError("deployment branch policy entry is missing a type")
            entries.append((item["name"], entry_type))
        return entries

    def _plan_environment(
        self,
        actions: list[SettingsAction],
        blockers: list[str],
        checks: list[SettingsCheck],
    ) -> None:
        environment = _quote(self._config.environment)
        environment_url = self._url(f"{self._repo_path}/environments/{environment}")
        policies_url = f"{environment_url}/deployment-branch-policies"
        response = self._request("GET", environment_url)
        if response.status == 404:
            actions.append(
                SettingsAction(
                    kind="create-environment",
                    summary=(
                        f"create environment {self._config.environment!r} with a custom "
                        f"deployment policy for {self._config.deployment_branch!r} and "
                        "admin bypass disabled"
                    ),
                    method="PUT",
                    url=environment_url,
                    payload={
                        "can_admins_bypass": False,
                        "deployment_branch_policy": {
                            "protected_branches": False,
                            "custom_branch_policies": True,
                        },
                    },
                )
            )
            actions.append(
                SettingsAction(
                    kind="add-environment-branch-policy",
                    summary=(
                        f"add deployment branch policy "
                        f"{self._config.deployment_branch!r} to environment "
                        f"{self._config.environment!r}"
                    ),
                    method="POST",
                    url=policies_url,
                    payload={
                        "name": self._config.deployment_branch,
                        "type": "branch",
                    },
                )
            )
            return
        if response.status != 200:
            raise self._response_error("GET", environment_url, response, "Environments: read")
        body = response.payload
        if not isinstance(body, Mapping):
            raise GitHubSettingsError("environment response is not a JSON object")
        if body.get("can_admins_bypass") is not False:
            blockers.append(
                f"environment {self._config.environment!r} allows admin bypass. "
                "Action: set can_admins_bypass=false; apply will not overwrite environment "
                "protection settings."
            )
            return
        policy = body.get("deployment_branch_policy")
        if not isinstance(policy, Mapping):
            blockers.append(
                f"environment {self._config.environment!r} has no deployment branch policy. "
                "Action: replace it with a custom policy for "
                f"{self._config.deployment_branch!r}; apply will not overwrite environment "
                "protection settings."
            )
            return
        if policy.get("protected_branches") is not False:
            blockers.append(
                f"environment {self._config.environment!r} uses protected branches. "
                "Action: replace it with a custom policy for "
                f"{self._config.deployment_branch!r}; apply will not overwrite environment "
                "protection settings."
            )
            return
        if policy.get("custom_branch_policies") is not True:
            blockers.append(
                f"environment {self._config.environment!r} does not use a custom deployment "
                "branch policy. Action: configure a custom policy for "
                f"{self._config.deployment_branch!r}; apply will not overwrite environment "
                "protection settings."
            )
            return

        entries = self._load_environment_branch_policies(policies_url)
        desired = (self._config.deployment_branch, "branch")
        if entries == [desired]:
            checks.append(
                SettingsCheck(
                    "environment-branch-policy",
                    True,
                    f"deployment branch policy allows exactly {self._config.deployment_branch!r}",
                )
            )
            return
        extras = [entry for entry in entries if entry != desired]
        if extras:
            blockers.append(
                "environment deployment branch policy has extra entries: "
                + ", ".join(f"{name} ({kind})" for name, kind in extras)
                + ". Action: remove them; apply never removes existing environment protection."
            )
            return
        if entries:
            blockers.append(
                "environment deployment branch policy entry for "
                f"{self._config.deployment_branch!r} uses the wrong type. "
                "Action: replace it with a 'branch' policy."
            )
            return
        actions.append(
            SettingsAction(
                kind="add-environment-branch-policy",
                summary=(
                    f"add deployment branch policy "
                    f"{self._config.deployment_branch!r} to environment "
                    f"{self._config.environment!r}"
                ),
                method="POST",
                url=policies_url,
                payload={"name": self._config.deployment_branch, "type": "branch"},
            )
        )

    def _load_ruleset_entries(
        self, warnings: list[str]
    ) -> tuple[list[Mapping[str, Any]], bool]:
        rulesets_url = self._url(f"{self._repo_path}/rulesets?per_page=100")
        response = self._request(
            "GET", rulesets_url, permission="Administration: read"
        )
        if response.status == 404:
            warnings.append(
                "repository rulesets are not available (HTTP 404); checking classic branch "
                "protection only"
            )
            return [], False
        if response.status != 200:
            raise self._response_error(
                "GET", rulesets_url, response, "Administration: read"
            )
        payload = response.payload
        if not isinstance(payload, list):
            raise GitHubSettingsError("ruleset list response is not a JSON array")
        entries: list[Mapping[str, Any]] = []
        for item in payload:
            if not isinstance(item, Mapping):
                raise GitHubSettingsError("ruleset list entry is malformed")
            entries.append(item)
        return entries, True

    def _plan_rulesets(
        self,
        actions: list[SettingsAction],
        blockers: list[str],
        warnings: list[str],
        checks: list[SettingsCheck],
    ) -> None:
        if self._config.app_id is None:
            blockers.append(MISSING_APP_ID_BLOCKER)
            checks.append(
                SettingsCheck(
                    "required-check-app-binding",
                    False,
                    "app.app_id is missing; required checks cannot be App-bound",
                )
            )
            return
        app_id = _config_app_id(self._config)
        entries, rulesets_available = self._load_ruleset_entries(warnings)

        managed_detail: Mapping[str, Any] | None = None
        managed_id: int | None = None
        current = _CurrentSettings(checks=set())
        for entry in entries:
            ruleset_id = entry.get("id")
            if isinstance(ruleset_id, bool) or not isinstance(ruleset_id, int):
                raise GitHubSettingsError("ruleset list entry is missing a positive id")
            name = entry.get("name")
            if not isinstance(name, str) or not name:
                raise GitHubSettingsError("ruleset list entry is missing a name")
            target = entry.get("target")
            if target != "branch":
                continue
            detail_url = self._url(f"{self._repo_path}/rulesets/{ruleset_id}")
            detail_response = self._request(
                "GET", detail_url, permission="Administration: read"
            )
            if detail_response.status != 200:
                raise self._response_error(
                    "GET", detail_url, detail_response, "Administration: read"
                )
            detail = detail_response.payload
            if not isinstance(detail, Mapping):
                raise GitHubSettingsError(f"ruleset {ruleset_id} response is not an object")
            if name == MANAGED_RULESET_NAME:
                source_type = entry.get("source_type", detail.get("source_type"))
                if source_type not in (None, "Repository"):
                    blockers.append(
                        f"ruleset {MANAGED_RULESET_NAME!r} is owned by the organization. "
                        "Action: ask an organization owner to update or remove it."
                    )
                    continue
                managed_detail = detail
                managed_id = ruleset_id
            _apply_ruleset(current, detail, self._config.branch)

        protection_url = self._url(
            f"{self._repo_path}/branches/{_quote(self._config.branch)}/protection"
        )
        protection_response = self._request(
            "GET", protection_url, permission="Administration: read"
        )
        if protection_response.status == 200:
            if not isinstance(protection_response.payload, Mapping):
                raise GitHubSettingsError("branch protection response is not a JSON object")
            _apply_branch_protection(current, protection_response.payload)
        elif protection_response.status != 404:
            raise self._response_error(
                "GET", protection_url, protection_response, "Administration: read"
            )

        missing_checks = [
            check
            for check in self._config.required_checks
            if not _check_satisfied(current, check, app_id)
        ]
        missing_rules: list[str] = []
        if self._config.block_force_push and not current.non_fast_forward:
            missing_rules.append("block force pushes")
        if self._config.block_deletion and not current.deletion:
            missing_rules.append("block branch deletion")
        if self._config.require_linear_history and not current.linear_history:
            missing_rules.append("require linear history")
        merge_queue_missing = (
            self._config.merge_queue_enabled and not current.merge_queue
        )
        if merge_queue_missing:
            missing_rules.append("require merge queue")

        if managed_detail is not None:
            desired_payload = _merge_ruleset_payload(managed_detail, self._config)
            current_payload = _writable_ruleset(managed_detail)
            if desired_payload != current_payload:
                if managed_id is None:
                    raise GitHubSettingsError(
                        "managed ruleset id is required to update a ruleset"
                    )
                actions.append(
                    SettingsAction(
                        kind="update-ruleset",
                        summary=(
                            f"update managed ruleset {MANAGED_RULESET_NAME!r} to enforce "
                            + _describe_missing(missing_checks, missing_rules)
                        ),
                        method="PUT",
                        url=self._url(f"{self._repo_path}/rulesets/{managed_id}"),
                        payload=desired_payload,
                    )
                )
            return

        if not (missing_checks or missing_rules):
            checks.append(
                SettingsCheck(
                    "main-ruleset",
                    True,
                    "main branch already enforces the required check and protections",
                )
            )
            return

        if not rulesets_available:
            blockers.append(
                "repository rulesets are unavailable, so the required check and protections "
                "cannot be created. Action: enable rulesets for this repository or configure "
                + _describe_missing(missing_checks, missing_rules)
                + " in classic branch protection manually."
            )
            return
        actions.append(
            SettingsAction(
                kind="create-ruleset",
                summary=(
                    f"create ruleset {MANAGED_RULESET_NAME!r} for {self._config.branch!r} to "
                    "enforce " + _describe_missing(missing_checks, missing_rules)
                ),
                method="POST",
                url=self._url(f"{self._repo_path}/rulesets"),
                payload=_create_ruleset_payload(self._config),
            )
        )

    def _url(self, path: str) -> str:
        return f"{self._api_base}{path}"

    def _request(
        self,
        method: str,
        url: str,
        payload: Mapping[str, Any] | None = None,
        *,
        permission: str = "Repository administration: read and write",
    ) -> HttpResponse:
        try:
            response = self._transport.request(method, url, self._token, payload)
        except TransportError:
            raise
        except OSError as exc:
            raise TransportError(f"network error for {method} {url}: {exc}") from None
        if response.status in (401, 403):
            raise self._response_error(method, url, response, permission)
        return response

    def _response_error(
        self,
        method: str,
        url: str,
        response: HttpResponse,
        permission: str,
    ) -> GitHubSettingsError:
        detail = _safe_message(response.payload)
        suffix = f": {detail}" if detail else ""
        if response.status == 401:
            hint = "Action: provide a valid GitHub token in the token environment variable."
        elif response.status == 403:
            hint = f"Action: grant the token {permission}."
        elif response.status == 404:
            hint = "Action: verify the repository slug and that the endpoint is available."
        else:
            hint = f"Action: grant the token {permission}."
        return GitHubSettingsError(
            f"GitHub {method} {url} failed with HTTP {response.status}{suffix}. {hint}"
        )


def _quote(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def _describe_missing(checks: Sequence[str], rules: Sequence[str]) -> str:
    parts: list[str] = []
    if checks:
        parts.append("required check(s) " + ", ".join(repr(check) for check in checks))
    parts.extend(rules)
    return "; ".join(parts) if parts else "no changes"


def plan_settings(
    config: SettingsConfig,
    transport: HttpTransport,
    token: str,
    api_base: str = DEFAULT_API_BASE,
) -> SettingsPlan:
    return GitHubSettingsClient(transport, config, token, api_base=api_base).plan()


def apply_settings(
    config: SettingsConfig,
    transport: HttpTransport,
    token: str,
    api_base: str = DEFAULT_API_BASE,
) -> list[str]:
    return GitHubSettingsClient(transport, config, token, api_base=api_base).apply()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _plan_json(repository: str, mode: str, plan: SettingsPlan) -> dict[str, Any]:
    return {
        "actions": [
            {"kind": action.kind, "manual": action.manual, "summary": action.summary}
            for action in plan.actions
        ],
        "blockers": list(plan.blockers),
        "checks": [
            {"detail": check.detail, "name": check.name, "ok": check.ok}
            for check in plan.checks
        ],
        "mode": mode,
        "ok": plan.ok,
        "repository": repository,
        "schema": SCHEMA,
        "warnings": list(plan.warnings),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="consumer-apply")
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("plan", "apply"),
        default="plan",
        help="plan only (default) or apply the changes",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="path to change-harness.yaml (default: ./change-harness.yaml)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="force plan mode even when mode is apply",
    )
    parser.add_argument(
        "--token-env",
        default=DEFAULT_TOKEN_ENV,
        help="environment variable holding the GitHub token (default: GITHUB_TOKEN)",
    )
    parser.add_argument(
        "--api-base",
        default=DEFAULT_API_BASE,
        help="GitHub API base URL (default: https://api.github.com)",
    )
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def _github_cli_token() -> str | None:
    try:
        from .github_admin_api import resolve_local_github_token
    except ImportError:
        resolve_local_github_token = None
    if resolve_local_github_token is not None:
        candidate = resolve_local_github_token()
        if candidate:
            return candidate
    try:
        completed = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode == 0:
        candidate = completed.stdout.strip()
        return candidate or None
    return None


def main(
    argv: Sequence[str] | None = None,
    *,
    transport: HttpTransport | None = None,
    environ: Mapping[str, str] | None = None,
    output: Any = None,
    error: Any = None,
    settings_config: SettingsConfig | None = None,
) -> int:
    args = build_parser().parse_args(list(argv) if argv is not None else None)
    out = output if output is not None else sys.stdout
    err = error if error is not None else sys.stderr
    environment = os.environ if environ is None else environ
    mode = "plan" if args.dry_run else args.mode
    try:
        config = (
            settings_config
            if settings_config is not None
            else load_config(args.config)
        )
        token = environment.get(args.token_env)
        if (
            not token
            and environ is None
            and args.token_env == DEFAULT_TOKEN_ENV
        ):
            token = _github_cli_token()
        if not token:
            raise GitHubSettingsError(
                f"missing GitHub token: set environment variable {args.token_env} "
                "or run gh auth login"
            )
        client = GitHubSettingsClient(
            transport if transport is not None else UrllibHttpTransport(),
            config,
            token,
            api_base=args.api_base,
        )
        plan = client.plan()
        if mode == "plan":
            if args.json:
                json.dump(
                    _plan_json(config.repository, mode, plan),
                    out,
                    indent=2,
                    sort_keys=True,
                )
                out.write("\n")
            else:
                for warning in plan.warnings:
                    print(f"warning: {warning}", file=out)
                for blocker in plan.blockers:
                    print(f"blocked: {blocker}", file=out)
                for action in plan.actions:
                    print(f"plan: {action.summary}", file=out)
                if plan.ok:
                    print("plan: no changes; repository settings already match", file=out)
            return 0 if plan.ok else 1
        executed = client.apply(plan)
        if args.json:
            result = _plan_json(config.repository, mode, SettingsPlan(checks=plan.checks))
            result["applied"] = executed
            json.dump(result, out, indent=2, sort_keys=True)
            out.write("\n")
        else:
            for summary in executed:
                print(f"applied: {summary}", file=out)
            print("applied: settings verified; no remaining drift", file=out)
        return 0
    except GitHubSettingsError as exc:
        print(f"consumer-apply: error: {exc}", file=err)
        return 2
    except KeyboardInterrupt:
        print("consumer-apply: interrupted", file=err)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
