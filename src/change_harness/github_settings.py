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
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_CONFIG = Path("change-harness.yaml")
DEFAULT_TOKEN_ENV = "GITHUB_TOKEN"
DEFAULT_BRANCH = "main"
DEFAULT_ENVIRONMENT = "admission"
REQUIRED_CHECK = "change-harness/verdict"
MANAGED_RULESET_NAME = "change-harness-gate"
SCHEMA = "change-harness/github-settings/v0.1"

_REPOSITORY_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*"
)
_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_KEY_PATTERN = re.compile(r"[A-Za-z0-9_.-]+")
_INTEGER_PATTERN = re.compile(r"-?(?:0|[1-9][0-9]*)")
_FLOAT_PATTERN = re.compile(r"-?(?:[0-9]+\.[0-9]*|\.[0-9]+)")
_MERGE_METHODS = frozenset({"MERGE", "SQUASH", "REBASE"})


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
# Strict YAML subset
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Line:
    indent: int
    text: str
    number: int


def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            continue
        if char == "\\" and in_double:
            escaped = True
            continue
        if char == "'" and not in_double:
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        elif char == "#" and not in_single and not in_double:
            if index == 0 or line[index - 1] in " \t":
                return line[:index].rstrip()
    return line.rstrip()


def _tokenize(text: str) -> list[_Line]:
    lines: list[_Line] = []
    for number, raw in enumerate(text.splitlines(), 1):
        leading = raw[: len(raw) - len(raw.lstrip(" \t"))]
        if "\t" in leading:
            raise ConfigError(f"line {number}: tabs are not allowed for indentation")
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        content = _strip_comment(raw)
        if not content.strip():
            continue
        indent = len(content) - len(content.lstrip(" "))
        lines.append(_Line(indent, content[indent:], number))
    return lines


def _find_mapping_colon(text: str) -> int | None:
    in_single = False
    in_double = False
    escaped = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if char == "\\" and in_double:
            escaped = True
            continue
        if char == "'" and not in_double:
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        elif char == ":" and not in_single and not in_double:
            if index + 1 == len(text) or text[index + 1] == " ":
                return index
    return None


def _split_inline_list(text: str, number: int) -> list[Any]:
    body = text[1:-1]
    items: list[str] = []
    current: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for char in body:
        if escaped:
            escaped = False
            current.append(char)
            continue
        if char == "\\" and in_double:
            escaped = True
            current.append(char)
            continue
        if char == "'" and not in_double:
            in_single = not in_single
            current.append(char)
        elif char == '"' and not in_single:
            in_double = not in_double
            current.append(char)
        elif char in "[{" and not in_single and not in_double:
            depth += 1
            current.append(char)
        elif char in "]}" and not in_single and not in_double:
            depth -= 1
            if depth < 0:
                raise ConfigError(f"line {number}: unbalanced inline list")
            current.append(char)
        elif char == "," and not in_single and not in_double and depth == 0:
            items.append("".join(current).strip())
            current = []
        else:
            current.append(char)
    if in_single or in_double or depth != 0:
        raise ConfigError(f"line {number}: unterminated inline list")
    items.append("".join(current).strip())
    if items == [""]:
        return []
    if any(not item for item in items):
        raise ConfigError(f"line {number}: empty inline list item")
    return [_parse_scalar(item, number) for item in items]


def _parse_scalar(text: str, number: int) -> Any:
    if text.startswith('"'):
        if len(text) < 2 or not text.endswith('"'):
            raise ConfigError(f"line {number}: unterminated double-quoted value")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            raise ConfigError(f"line {number}: invalid double-quoted value") from None
    if text.startswith("'"):
        if len(text) < 2 or not text.endswith("'"):
            raise ConfigError(f"line {number}: unterminated single-quoted value")
        return text[1:-1].replace("''", "'")
    lowered = text.lower()
    if lowered in ("null", "~"):
        return None
    if lowered in ("true", "yes", "on"):
        return True
    if lowered in ("false", "no", "off"):
        return False
    if _INTEGER_PATTERN.fullmatch(text):
        return int(text)
    if _FLOAT_PATTERN.fullmatch(text):
        return float(text)
    return text


def _parse_value(text: str, number: int) -> Any:
    if text.startswith("["):
        if not text.endswith("]"):
            raise ConfigError(f"line {number}: unterminated inline list")
        return _split_inline_list(text, number)
    if text.startswith("{"):
        raise ConfigError(f"line {number}: inline mappings are not supported")
    return _parse_scalar(text, number)


def _parse_sequence(lines: list[_Line], index: int, indent: int) -> tuple[list[Any], int]:
    items: list[Any] = []
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise ConfigError(f"line {line.number}: unexpected indentation")
        if not (line.text == "-" or line.text.startswith("- ")):
            break
        text = line.text[1:].strip()
        index += 1
        if not text:
            if index < len(lines) and lines[index].indent > indent:
                value, index = _parse_block(lines, index, lines[index].indent)
            else:
                value = None
        else:
            if _find_mapping_colon(text) is not None:
                raise ConfigError(
                    f"line {line.number}: mapping items in sequences are not supported"
                )
            value = _parse_value(text, line.number)
            if index < len(lines) and lines[index].indent > indent:
                raise ConfigError(f"line {lines[index].number}: unexpected indentation")
        items.append(value)
    return items, index


def _parse_mapping(lines: list[_Line], index: int, indent: int) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise ConfigError(f"line {line.number}: unexpected indentation")
        if line.text == "-" or line.text.startswith("- "):
            break
        colon = _find_mapping_colon(line.text)
        if colon is None:
            raise ConfigError(f"line {line.number}: expected 'key: value'")
        key = line.text[:colon].strip()
        if not key or _KEY_PATTERN.fullmatch(key) is None:
            raise ConfigError(f"line {line.number}: invalid key {key!r}")
        if key in result:
            raise ConfigError(f"line {line.number}: duplicate key {key!r}")
        value_text = line.text[colon + 1 :].strip()
        index += 1
        if value_text:
            value = _parse_value(value_text, line.number)
        elif index < len(lines) and lines[index].indent > indent:
            value, index = _parse_block(lines, index, lines[index].indent)
        else:
            value = None
        result[key] = value
    return result, index


def _parse_block(lines: list[_Line], index: int, indent: int) -> tuple[Any, int]:
    if index >= len(lines):
        return None, index
    line = lines[index]
    if line.indent != indent:
        raise ConfigError(f"line {line.number}: unexpected indentation")
    if line.text == "-" or line.text.startswith("- "):
        return _parse_sequence(lines, index, indent)
    return _parse_mapping(lines, index, indent)


def parse_yaml(text: str) -> Any:
    """Parse the strict YAML subset used by change-harness.yaml."""
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped.startswith("{"):
        try:
            value = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"invalid JSON configuration: {exc.msg}") from None
        return value
    lines = _tokenize(text)
    if not lines:
        return {}
    if lines[0].indent != 0:
        raise ConfigError(f"line {lines[0].number}: top-level content must not be indented")
    value, index = _parse_block(lines, 0, 0)
    if index != len(lines):
        raise ConfigError(f"line {lines[index].number}: unexpected content")
    return value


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


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConfigError(f"{name} must be a mapping")
    return value


def _text(value: Any, name: str, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ConfigError(f"{name} is required")
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{name} must be a non-empty string")
    return value.strip()


def _bool(value: Any, name: str, default: bool) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ConfigError(f"{name} must be true or false")
    return value


def _integer(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConfigError(f"{name} must be a positive integer")
    return value


def _reject_unknown(mapping: Mapping[str, Any], allowed: set[str], name: str) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise ConfigError(f"{name} has unknown key(s): {', '.join(unknown)}")


def load_config(path: Path | str) -> SettingsConfig:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ConfigError(f"configuration not found: {path}") from None
    except OSError as exc:
        raise ConfigError(f"configuration is unreadable: {path}: {exc.strerror or exc}") from None
    raw = parse_yaml(text)
    mapping = _mapping(raw, "configuration")
    _reject_unknown(
        mapping,
        {
            "schema",
            "repository",
            "branch",
            "required_checks",
            "environment",
            "app",
            "merge_queue",
            "protections",
        },
        "configuration",
    )

    repository = _text(mapping.get("repository"), "repository", required=True)
    assert repository is not None
    if _REPOSITORY_PATTERN.fullmatch(repository) is None:
        raise ConfigError("repository must be an 'owner/name' GitHub slug")
    branch = _text(mapping.get("branch"), "branch") or DEFAULT_BRANCH
    if _NAME_PATTERN.fullmatch(branch) is None:
        raise ConfigError("branch must be a URL-safe branch name")

    checks_raw = mapping.get("required_checks")
    if checks_raw is None:
        required_checks = (REQUIRED_CHECK,)
    elif not isinstance(checks_raw, list):
        raise ConfigError("required_checks must be a list of check names")
    else:
        checks: list[str] = []
        for index, item in enumerate(checks_raw):
            check = _text(item, f"required_checks[{index}]", required=True)
            assert check is not None
            if check not in checks:
                checks.append(check)
        required_checks = tuple(checks)
    if REQUIRED_CHECK not in required_checks:
        raise ConfigError(f"required_checks must include {REQUIRED_CHECK!r}")

    environment_name = DEFAULT_ENVIRONMENT
    deployment_branch = branch
    can_admins_bypass = False
    environment_raw = mapping.get("environment")
    if environment_raw is not None:
        if isinstance(environment_raw, str):
            environment_name = _text(environment_raw, "environment", required=True) or ""
        else:
            env_mapping = _mapping(environment_raw, "environment")
            _reject_unknown(
                env_mapping,
                {"name", "deployment_branch", "can_admins_bypass"},
                "environment",
            )
            environment_name = (
                _text(env_mapping.get("name"), "environment.name") or DEFAULT_ENVIRONMENT
            )
            deployment_branch = (
                _text(env_mapping.get("deployment_branch"), "environment.deployment_branch")
                or branch
            )
            if "can_admins_bypass" in env_mapping:
                can_admins_bypass = _bool(
                    env_mapping.get("can_admins_bypass"),
                    "environment.can_admins_bypass",
                    False,
                )
    if _NAME_PATTERN.fullmatch(environment_name) is None:
        raise ConfigError("environment name must be URL-safe")
    if _NAME_PATTERN.fullmatch(deployment_branch) is None:
        raise ConfigError("environment.deployment_branch must be a URL-safe branch name")
    if can_admins_bypass:
        raise ConfigError(
            "environment.can_admins_bypass must be false; admin bypass defeats the protected environment"
        )

    app_slug: str | None = None
    app_id: int | None = None
    installation_id: int | None = None
    app_raw = mapping.get("app")
    if app_raw is not None:
        app_mapping = _mapping(app_raw, "app")
        _reject_unknown(
            app_mapping,
            {"slug", "app_id", "installation_id", "client_id"},
            "app",
        )
        app_slug = _text(app_mapping.get("slug"), "app.slug")
        if app_slug is not None and _NAME_PATTERN.fullmatch(app_slug) is None:
            raise ConfigError("app.slug must be URL-safe")
        app_id = _integer(app_mapping.get("app_id"), "app.app_id")
        installation_id = _integer(
            app_mapping.get("installation_id"), "app.installation_id"
        )
        if app_slug is None and app_id is None and installation_id is None:
            raise ConfigError(
                "app must define at least one of slug, app_id, or installation_id"
            )

    merge_queue_enabled = False
    merge_queue_method = "SQUASH"
    merge_queue_raw = mapping.get("merge_queue")
    if merge_queue_raw is not None:
        queue_mapping = _mapping(merge_queue_raw, "merge_queue")
        _reject_unknown(queue_mapping, {"enabled", "merge_method"}, "merge_queue")
        merge_queue_enabled = _bool(
            queue_mapping.get("enabled"), "merge_queue.enabled", False
        )
        method = _text(queue_mapping.get("merge_method"), "merge_queue.merge_method")
        if method is not None:
            merge_queue_method = method.upper()
        if merge_queue_method not in _MERGE_METHODS:
            raise ConfigError(
                "merge_queue.merge_method must be one of MERGE, SQUASH, REBASE"
            )

    block_force_push = True
    block_deletion = True
    require_linear_history = True
    protections_raw = mapping.get("protections")
    if protections_raw is not None:
        protection_mapping = _mapping(protections_raw, "protections")
        _reject_unknown(
            protection_mapping,
            {"block_force_push", "block_deletion", "require_linear_history"},
            "protections",
        )
        block_force_push = _bool(
            protection_mapping.get("block_force_push"),
            "protections.block_force_push",
            True,
        )
        block_deletion = _bool(
            protection_mapping.get("block_deletion"),
            "protections.block_deletion",
            True,
        )
        require_linear_history = _bool(
            protection_mapping.get("require_linear_history"),
            "protections.require_linear_history",
            True,
        )

    return SettingsConfig(
        repository=repository,
        branch=branch,
        required_checks=required_checks,
        environment=environment_name,
        deployment_branch=deployment_branch,
        can_admins_bypass=can_admins_bypass,
        app_slug=app_slug,
        app_id=app_id,
        installation_id=installation_id,
        merge_queue_enabled=merge_queue_enabled,
        merge_queue_method=merge_queue_method,
        block_force_push=block_force_push,
        block_deletion=block_deletion,
        require_linear_history=require_linear_history,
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
            current.checks.update(_check_contexts(parameters))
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
        contexts = status.get("contexts")
        if isinstance(contexts, list):
            current.checks.update(item for item in contexts if isinstance(item, str))
        checks = status.get("checks")
        if isinstance(checks, list):
            for item in checks:
                if isinstance(item, Mapping) and isinstance(item.get("context"), str):
                    current.checks.add(item["context"])
    allow_force = body.get("allow_force_pushes")
    if isinstance(allow_force, Mapping) and allow_force.get("enabled") is False:
        current.non_fast_forward = True
    allow_deletions = body.get("allow_deletions")
    if isinstance(allow_deletions, Mapping) and allow_deletions.get("enabled") is False:
        current.deletion = True
    linear = body.get("required_linear_history")
    if isinstance(linear, Mapping) and linear.get("enabled") is True:
        current.linear_history = True


def _status_rule(contexts: Sequence[str]) -> dict[str, Any]:
    return {
        "type": "required_status_checks",
        "parameters": {
            "strict_required_status_checks_policy": False,
            "required_status_checks": [{"context": context} for context in contexts],
        },
    }


def _desired_rules(config: SettingsConfig) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = [_status_rule(config.required_checks)]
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
        rules.append(_status_rule(config.required_checks))
    else:
        rule = rules[status_index]
        parameters = rule.get("parameters")
        if not isinstance(parameters, dict):
            raise GitHubSettingsError(
                "managed ruleset required_status_checks parameters are malformed; repair it manually"
            )
        contexts = _check_contexts(parameters)
        for context in config.required_checks:
            contexts.add(context)
        parameters["required_status_checks"] = [
            {"context": context} for context in sorted(contexts)
        ]
        parameters.setdefault("strict_required_status_checks_policy", False)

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
            assert action.method is not None and action.url is not None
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
        response = self._request("GET", url)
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

        policies_response = self._request("GET", policies_url, permission="Environments: read")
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

    def _plan_rulesets(
        self,
        actions: list[SettingsAction],
        blockers: list[str],
        warnings: list[str],
        checks: list[SettingsCheck],
    ) -> None:
        rulesets_url = self._url(f"{self._repo_path}/rulesets?per_page=100")
        response = self._request(
            "GET", rulesets_url, permission="Administration: read"
        )
        rulesets_available = True
        entries: list[Mapping[str, Any]] = []
        if response.status == 404:
            rulesets_available = False
            warnings.append(
                "repository rulesets are not available (HTTP 404); checking classic branch "
                "protection only"
            )
        elif response.status != 200:
            raise self._response_error(
                "GET", rulesets_url, response, "Administration: read"
            )
        else:
            payload = response.payload
            if not isinstance(payload, list):
                raise GitHubSettingsError("ruleset list response is not a JSON array")
            for item in payload:
                if not isinstance(item, Mapping):
                    raise GitHubSettingsError("ruleset list entry is malformed")
                entries.append(item)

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
            check for check in self._config.required_checks if check not in current.checks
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
                assert managed_id is not None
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
        if not token:
            raise GitHubSettingsError(
                f"missing GitHub token: set environment variable {args.token_env}"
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
