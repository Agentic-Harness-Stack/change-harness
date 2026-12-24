"""Unified, dependency-free consumer configuration for change-harness.

``change-harness.yaml`` is the single onboarding file for an adopter. Before
this module, bootstrap, GitHub settings, and reviewer loading each parsed and
validated a different subset with a different YAML parser. This module owns one
strict YAML/JSON loader and one validated :class:`ConsumerConfig` model so every
consumer accepts the same document.

The loader is intentionally dependency-free. It supports the strict YAML subset
used by the project: block mappings and sequences, flow sequences and mappings,
single/double quoted scalars, comments, ``null``, booleans, integers, and
floats. Anchors, aliases, tags, block scalars, tabs for indentation, duplicate
keys, and multiple documents are rejected. A JSON document is accepted because
JSON is a YAML subset.

No network and no secrets: ``infer_repository`` only runs read-only local git
commands to read a remote URL.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, cast

SCHEMA_CONSUMER = "change-harness/consumer/v0.1"
SUPPORTED_SCHEMAS = frozenset(
    {
        SCHEMA_CONSUMER,
        "change-harness/consumer/v1",
        "change-harness/config/v0.1",
    }
)
DEFAULT_MODE = "shadow"
DEFAULT_AUTONOMY = "R0"
DEFAULT_PROFILE = "auto"
DEFAULT_ROOT = "create"
DEFAULT_APP = "create"
DEFAULT_RUNNER = "github-hosted"
DEFAULT_BRANCH = "main"
DEFAULT_ENVIRONMENT = "admission"
REQUIRED_CHECK = "change-harness/verdict"
DEFAULT_MERGE_METHOD = "SQUASH"

MODES = ("shadow", "enforce")
# The root layouts (ADR 0032). ``None`` means the document predates the ADR and
# does not say; it is not defaulted to a layout, because a guessed layout is the
# defect the ADR removes.
LAYOUTS = ("full", "lightweight")
AUTONOMY_LEVELS = ("R0", "R1", "R2", "R3")
ASSURANCE_LEVELS = ("dual", "triple")
ASSURANCE_SEAT_COUNTS = {"dual": 2, "triple": 3}
ROOT_MODES = ("existing", "create")
APP_MODES = ("existing", "create")
MERGE_METHODS = frozenset({"MERGE", "SQUASH", "REBASE"})
PROVIDERS = ("github", "gitlab", "gerrit")
GERRIT_KEYS = frozenset(
    {
        "project",
        "web_base_url",
        "event_mode",
        "label",
        "check_name",
        "checker_uuid",
        "ssh_host",
        "ssh_port",
        "default_branch",
    }
)
_FORBIDDEN_GERRIT_KEYS = frozenset(
    {
        "password",
        "http_password",
        "token",
        "secret",
        "private_key",
        "username",
        "credential",
        "credential_ref",
        "secret_ref",
    }
)

TOP_LEVEL_KEYS = frozenset(
    {
        "schema",
        "repository",
        "repo",
        "mode",
        # ADR 0032: which root/ layout the tree carries. Orthogonal to ``mode``,
        # which is only the gate policy; kept as a validated field below.
        "layout",
        "autonomy",
        "assurance",
        "author",
        "reviewers",
        "profile",
        "root",
        "app",
        "runner",
        "ownership",
        "protected_paths",
        "policy",
        "policy_overlay",
        "overlay",
        "reuse",
        "detected",
        "provider",
        "gerrit",
        # GitHub settings compatibility fields.
        "branch",
        "required_checks",
        "environment",
        "merge_queue",
        "protections",
    }
)
REVIEWER_KEYS = frozenset(
    {
        "seat",
        "principal",
        "command",
        "run",
        "cmd",
        "adapter",
        "vendor",
        "model_family",
        "framework",
        "context",
        "model",
        "model_version",
    }
)

_REPOSITORY_PATTERN = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*"
)
_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_BRANCH_PATTERN = re.compile(r"[A-Za-z0-9._/-]+")
_SELF_HOSTED_PATTERN = re.compile(r"self-hosted:[^\s,]+")
_INTEGER_PATTERN = re.compile(r"-?(?:0|[1-9][0-9]*)")
_NUMBER_PATTERN = re.compile(r"-?(?:0|[1-9][0-9]*)\.[0-9]+")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_GITHUB_REMOTE_RE = re.compile(
    r"^(?:https?://(?:[^@/]+@)?github\.com/"
    r"|ssh://(?:[^@/]+@)?github\.com/"
    r"|git@github\.com:)"
    r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$"
)


class ConsumerConfigError(ValueError):
    """The consumer configuration is missing, malformed, or contradictory."""


# ---------------------------------------------------------------------------
# Strict YAML/JSON subset
# ---------------------------------------------------------------------------


class _Line(NamedTuple):
    indent: int
    content: str
    number: int


def _strip_comment(raw: str) -> str:
    out: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(raw):
        char = raw[index]
        if quote == "'":
            out.append(char)
            if char == "'":
                if index + 1 < len(raw) and raw[index + 1] == "'":
                    out.append(raw[index + 1])
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if quote == '"':
            out.append(char)
            if char == "\\" and index + 1 < len(raw):
                out.append(raw[index + 1])
                index += 2
                continue
            if char == '"':
                quote = None
            index += 1
            continue
        if char in {"'", '"'}:
            quote = char
            out.append(char)
        elif char == "#" and (index == 0 or raw[index - 1] in " \t"):
            break
        else:
            out.append(char)
        index += 1
    return "".join(out)


def _prepare(text: str) -> list[_Line]:
    lines: list[_Line] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        leading = raw[: len(raw) - len(raw.lstrip(" \t"))]
        if "\t" in leading:
            raise ConsumerConfigError(
                f"line {number}: tab indentation is not supported"
            )
        stripped = _strip_comment(raw).rstrip()
        if not stripped.strip():
            continue
        if stripped.strip() in {"---", "..."}:
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append(_Line(indent, stripped[indent:], number))
    return lines


def _is_sequence(content: str) -> bool:
    return content == "-" or content.startswith("- ")


def _parse_block(lines: list[_Line], index: int, indent: int) -> tuple[Any, int]:
    if index >= len(lines):
        return None, index
    if lines[index].indent != indent:
        line = lines[index]
        raise ConsumerConfigError(f"line {line.number}: inconsistent indentation")
    if _is_sequence(lines[index].content):
        return _parse_sequence(lines, index, indent)
    return _parse_mapping(lines, index, indent)


def _parse_sequence(
    lines: list[_Line], index: int, indent: int
) -> tuple[list[Any], int]:
    items: list[Any] = []
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise ConsumerConfigError(f"line {line.number}: unexpected indentation")
        if not _is_sequence(line.content):
            break
        rest = line.content[1:].lstrip()
        if not rest:
            index += 1
            if index < len(lines) and lines[index].indent > indent:
                value, index = _parse_block(lines, index, lines[index].indent)
            else:
                value = None
            items.append(value)
            continue
        if _mapping_colon(rest) is None:
            items.append(_parse_scalar(rest, line.number))
            index += 1
            continue
        column = indent + (len(line.content) - len(rest))
        nested = [_Line(column, rest, line.number)]
        following = index + 1
        while following < len(lines) and lines[following].indent > indent:
            nested.append(lines[following])
            following += 1
        value, consumed = _parse_block(nested, 0, column)
        if consumed != len(nested):
            extra = nested[consumed]
            raise ConsumerConfigError(
                f"line {extra.number}: inconsistent indentation in list item"
            )
        items.append(value)
        index = following
    return items, index


def _parse_mapping(
    lines: list[_Line], index: int, indent: int
) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise ConsumerConfigError(f"line {line.number}: unexpected indentation")
        if _is_sequence(line.content):
            break
        colon = _mapping_colon(line.content)
        if colon is None:
            raise ConsumerConfigError(f"line {line.number}: expected a key: value entry")
        key = _unquote_key(line.content[:colon].strip(), line.number)
        if key in result:
            raise ConsumerConfigError(f"line {line.number}: duplicate key {key!r}")
        rest = line.content[colon + 1 :].strip()
        index += 1
        if rest in {"|", "|-", "|+", ">", ">-", ">+"}:
            block_lines: list[str] = []
            block_indent: int | None = None
            while index < len(lines) and lines[index].indent > indent:
                nested_line = lines[index]
                if block_indent is None:
                    block_indent = nested_line.indent
                if nested_line.indent < block_indent:
                    raise ConsumerConfigError(
                        f"line {nested_line.number}: inconsistent indentation in block scalar"
                    )
                block_lines.append(nested_line.content)
                index += 1
            if rest.startswith(">"):
                value = " ".join(block_lines)
            else:
                value = "\n".join(block_lines)
            if not rest.endswith("+"):
                value = value.rstrip()
            result[key] = value
            continue
        if rest:
            result[key] = _parse_scalar(rest, line.number)
            continue
        if index < len(lines) and lines[index].indent > indent:
            result[key], index = _parse_block(lines, index, lines[index].indent)
        elif (
            index < len(lines)
            and lines[index].indent == indent
            and _is_sequence(lines[index].content)
        ):
            result[key], index = _parse_sequence(lines, index, indent)
        else:
            result[key] = None
    return result, index

def _mapping_colon(content: str) -> int | None:
    quote: str | None = None
    depth = 0
    index = 0
    while index < len(content):
        char = content[index]
        if quote is not None:
            if quote == '"' and char == "\\":
                index += 2
                continue
            if char == quote:
                if (
                    quote == "'"
                    and index + 1 < len(content)
                    and content[index + 1] == "'"
                ):
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if char in {"'", '"'}:
            quote = char
        elif char in "[{(":
            depth += 1
        elif char in "]})":
            depth -= 1
        elif char == ":" and depth == 0:
            if index + 1 == len(content) or content[index + 1] in " \t":
                return index
        index += 1
    return None


def _unquote_key(key: str, number: int) -> str:
    if not key:
        raise ConsumerConfigError(f"line {number}: empty mapping key")
    if len(key) >= 2 and key[0] == key[-1] and key[0] in {"'", '"'}:
        value = _parse_scalar(key, number)
        if not isinstance(value, str):
            raise ConsumerConfigError(f"line {number}: mapping key must be a string")
        return value
    return key


def _parse_scalar(text: str, number: int) -> Any:
    text = text.strip()
    if not text:
        return None
    if text.startswith("["):
        if not text.endswith("]"):
            raise ConsumerConfigError(f"line {number}: unterminated flow sequence")
        return [_parse_scalar(item, number) for item in _split_flow(text[1:-1])]
    if text.startswith("{"):
        if not text.endswith("}"):
            raise ConsumerConfigError(f"line {number}: unterminated flow mapping")
        mapping: dict[str, Any] = {}
        for item in _split_flow(text[1:-1]):
            colon = _mapping_colon(item.strip())
            if colon is None:
                raise ConsumerConfigError(f"line {number}: malformed flow mapping")
            key = _unquote_key(item[:colon].strip(), number)
            if key in mapping:
                raise ConsumerConfigError(f"line {number}: duplicate key {key!r}")
            mapping[key] = _parse_scalar(item[colon + 1 :], number)
        return mapping
    if text[0] == '"':
        try:
            value, end = json.JSONDecoder().raw_decode(text)
        except ValueError as exc:
            raise ConsumerConfigError(
                f"line {number}: malformed double-quoted string"
            ) from exc
        if end != len(text) or not isinstance(value, str):
            raise ConsumerConfigError(
                f"line {number}: malformed double-quoted string"
            )
        return value
    if text[0] == "'":
        if len(text) < 2 or text[-1] != "'":
            raise ConsumerConfigError(
                f"line {number}: malformed single-quoted string"
            )
        return text[1:-1].replace("''", "'")
    if text[0] in "&*!|>@`":
        raise ConsumerConfigError(
            f"line {number}: anchors, tags, and block scalars are not supported"
        )
    lowered = text.lower()
    if lowered in {"null", "~"}:
        return None
    if lowered in {"true", "yes", "on"}:
        return True
    if lowered in {"false", "no", "off"}:
        return False
    if _INTEGER_PATTERN.fullmatch(text):
        return int(text)
    if _NUMBER_PATTERN.fullmatch(text):
        return float(text)
    return text


def _split_flow(content: str) -> list[str]:
    items: list[str] = []
    start = 0
    quote: str | None = None
    depth = 0
    index = 0
    while index < len(content):
        char = content[index]
        if quote is not None:
            if quote == '"' and char == "\\":
                index += 2
                continue
            if char == quote:
                if (
                    quote == "'"
                    and index + 1 < len(content)
                    and content[index + 1] == "'"
                ):
                    index += 2
                    continue
                quote = None
            index += 1
            continue
        if char in {"'", '"'}:
            quote = char
        elif char in "[{(":
            depth += 1
        elif char in "]})":
            depth -= 1
        elif char == "," and depth == 0:
            items.append(content[start:index])
            start = index + 1
        index += 1
    final = content[start:]
    if final.strip():
        items.append(final)
    return items


def parse_yaml(text: str) -> Any:
    """Parse the strict YAML/JSON subset used by ``change-harness.yaml``."""

    if not isinstance(text, str):
        raise ConsumerConfigError("configuration text must be a string")
    stripped = text.strip()
    if not stripped:
        return {}
    if stripped[0] in "{[":
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    lines = _prepare(text)
    if not lines:
        return {}
    if lines[0].indent != 0:
        raise ConsumerConfigError(
            f"line {lines[0].number}: top-level content must not be indented"
        )
    value, index = _parse_block(lines, 0, 0)
    if index != len(lines):
        line = lines[index]
        raise ConsumerConfigError(f"line {line.number}: unexpected content")
    return value


def load_document(path: str | Path) -> Any:
    """Read and parse a YAML or JSON configuration document."""

    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ConsumerConfigError(f"configuration not found: {target}") from None
    except OSError as exc:
        raise ConsumerConfigError(
            f"configuration is unreadable: {target}: {exc.strerror or exc}"
        ) from None
    return parse_yaml(text)

# ---------------------------------------------------------------------------
# Small validation helpers
# ---------------------------------------------------------------------------


def _mapping(value: Any, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ConsumerConfigError(f"{name} must be a mapping")
    return value


def _text(value: Any, name: str, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise ConsumerConfigError(f"{name} is required")
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConsumerConfigError(f"{name} must be a non-empty string")
    return value.strip()


def _require_text(value: str | None, name: str) -> str:
    """Narrow a ``_text`` result without relying on ``assert``.

    ``assert`` is stripped by ``python -O``. A fail-closed configuration
    parser must never let ``None`` continue as if it were a validated value,
    so this check has to be an ordinary runtime branch, not an assertion.
    """
    if value is None:
        raise ConsumerConfigError(f"{name} is required")
    return value


def _optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _bool(value: Any, name: str, default: bool) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise ConsumerConfigError(f"{name} must be true or false")
    return value


def _integer(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ConsumerConfigError(f"{name} must be a positive integer")
    return value


def _reject_unknown(
    mapping: Mapping[str, Any], allowed: set[str] | frozenset[str], name: str
) -> None:
    unknown = sorted(set(mapping) - set(allowed))
    if unknown:
        raise ConsumerConfigError(f"{name} has unknown key(s): {', '.join(unknown)}")


def _normalize_command(value: Any, name: str = "command") -> tuple[str, ...]:
    if isinstance(value, str):
        try:
            parts = shlex.split(value, posix=True)
        except ValueError as exc:
            raise ConsumerConfigError(
                f"{name} is not a valid shell-style string"
            ) from exc
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise ConsumerConfigError(f"{name} must be a string or a list of strings")
    if not parts:
        raise ConsumerConfigError(f"{name} must not be empty")
    # `_text` returns None only for a None element. That legacy behaviour is
    # preserved verbatim here (the cast keeps the declared tuple[str, ...]
    # contract); tightening it into an explicit error is tracked separately.
    return tuple(cast(str, _text(part, f"{name} arg")) for part in parts)


def _enum(value: Any, name: str, allowed: Sequence[str], default: str) -> str:
    if value is None:
        return default
    text = _require_text(_text(value, name), name)
    if text not in allowed:
        raise ConsumerConfigError(f"{name} must be one of {', '.join(allowed)}")
    return text


def _optional_enum(
    value: Any, name: str, allowed: Sequence[str]
) -> str | None:
    """Like :func:`_enum` but ``None`` stays ``None`` -- no default is applied.

    Used for ``layout``: a document that predates ADR 0032 carries no key, and
    treating its absence as a default would be a guess the ADR forbids.
    """
    if value is None:
        return None
    return _enum(value, name, allowed, allowed[0])


def _check_branch(value: str, name: str) -> str:
    if (
        len(value) > 255
        or _BRANCH_PATTERN.fullmatch(value) is None
        or value.startswith(("-", "/", "."))
        or value.endswith(("/", "."))
        or ".." in value
        or "//" in value
    ):
        raise ConsumerConfigError(f"{name} must be a URL-safe branch name")
    return value


# ---------------------------------------------------------------------------
# Validated model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConsumerReviewer:
    """One configured reviewer seat before command execution is required."""

    seat: str | None = None
    principal: str | None = None
    command: tuple[str, ...] = ()
    adapter: str | None = None
    vendor: str | None = None
    model_family: str | None = None
    framework: str | None = None
    context: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "seat", _optional_text(self.seat, "reviewer.seat"))
        object.__setattr__(
            self, "principal", _optional_text(self.principal, "reviewer.principal")
        )
        if self.seat is None and self.principal is None:
            raise ConsumerConfigError(
                "reviewer requires a seat or a principal identity"
            )
        if isinstance(self.command, str):
            command = _normalize_command(self.command, "reviewer.command")
        elif self.command:
            command = _normalize_command(list(self.command), "reviewer.command")
        else:
            command = ()
        object.__setattr__(self, "command", command)
        object.__setattr__(
            self, "adapter", _optional_text(self.adapter, "reviewer.adapter")
        )
        for attribute in ("vendor", "model_family", "framework", "context"):
            object.__setattr__(
                self,
                attribute,
                _optional_text(getattr(self, attribute), f"reviewer.{attribute}"),
            )


@dataclass(frozen=True)
class AppConfig:
    """Root/App onboarding intent plus optional GitHub App identifiers."""

    mode: str | None = None
    slug: str | None = None
    app_id: int | None = None
    installation_id: int | None = None
    client_id: str | None = None

    def __post_init__(self) -> None:
        if self.mode is not None and self.mode not in APP_MODES:
            raise ConsumerConfigError(
                f"app.mode must be one of {', '.join(APP_MODES)}"
            )
        object.__setattr__(self, "slug", _optional_text(self.slug, "app.slug"))
        if self.slug is not None and _NAME_PATTERN.fullmatch(self.slug) is None:
            raise ConsumerConfigError("app.slug must be URL-safe")
        object.__setattr__(self, "app_id", _integer(self.app_id, "app.app_id"))
        object.__setattr__(
            self,
            "installation_id",
            _integer(self.installation_id, "app.installation_id"),
        )
        object.__setattr__(
            self, "client_id", _optional_text(self.client_id, "app.client_id")
        )

    @property
    def configured(self) -> bool:
        return any(
            value is not None
            for value in (self.slug, self.app_id, self.installation_id, self.client_id)
        )


@dataclass(frozen=True)
class ConsumerConfig:
    """One validated view of ``change-harness.yaml``.

    The model is the single source of truth for onboarding intent
    (repository, mode, autonomy, author, reviewers, profile, root/app, runner,
    ownership, policy/overlay) and keeps the GitHub settings fields needed by
    ``github_settings`` so that both consumers read one validated document.
    """

    repository: str | None = None
    mode: str = DEFAULT_MODE
    layout: str | None = None
    autonomy: str = DEFAULT_AUTONOMY
    assurance: str | None = None
    author: str | None = None
    reviewers: tuple[ConsumerReviewer, ...] = ()
    profile: str = DEFAULT_PROFILE
    root: str = DEFAULT_ROOT
    app: AppConfig = field(default_factory=lambda: AppConfig(mode=DEFAULT_APP))
    runner: str = DEFAULT_RUNNER
    ownership: Mapping[str, Any] | str | None = None
    protected_paths: tuple[str, ...] = ()
    policy: Mapping[str, Any] | str | None = None
    overlay: Mapping[str, Any] | str | None = None
    schema: str | None = None
    branch: str = DEFAULT_BRANCH
    required_checks: tuple[str, ...] = (REQUIRED_CHECK,)
    environment: str = DEFAULT_ENVIRONMENT
    deployment_branch: str = DEFAULT_BRANCH
    can_admins_bypass: bool = False
    merge_queue_enabled: bool = False
    merge_queue_method: str = DEFAULT_MERGE_METHOD
    block_force_push: bool = True
    block_deletion: bool = True
    require_linear_history: bool = True
    reuse: Mapping[str, Any] | None = None
    detected: Mapping[str, Any] | None = None
    provider: str | None = None
    gerrit: Mapping[str, Any] | None = None
    source: str | None = None

    def __post_init__(self) -> None:
        if self.repository is not None:
            if _REPOSITORY_PATTERN.fullmatch(self.repository) is None:
                raise ConsumerConfigError(
                    "repository must be an 'owner/name' GitHub slug"
                )
        if self.mode not in MODES:
            raise ConsumerConfigError(f"mode must be one of {', '.join(MODES)}")
        if self.layout is not None and self.layout not in LAYOUTS:
            raise ConsumerConfigError(
                f"layout must be one of {', '.join(LAYOUTS)}"
            )
        if self.autonomy not in AUTONOMY_LEVELS:
            raise ConsumerConfigError(
                f"autonomy must be one of {', '.join(AUTONOMY_LEVELS)}"
            )
        if self.assurance is not None and self.assurance not in ASSURANCE_LEVELS:
            raise ConsumerConfigError(
                f"assurance must be one of {', '.join(ASSURANCE_LEVELS)}"
            )
        if self.author is not None:
            if "\n" in self.author or "\r" in self.author:
                raise ConsumerConfigError("author must not contain newlines")
            object.__setattr__(self, "author", _text(self.author, "author"))
        reviewers = tuple(self.reviewers)
        if not all(isinstance(item, ConsumerReviewer) for item in reviewers):
            raise ConsumerConfigError(
                "reviewers must contain ConsumerReviewer entries"
            )
        seats = [item.seat for item in reviewers if item.seat is not None]
        if len(set(seats)) != len(seats):
            raise ConsumerConfigError("duplicate reviewer seat")
        principals = [
            item.principal for item in reviewers if item.principal is not None
        ]
        if len(set(principals)) != len(principals):
            raise ConsumerConfigError("duplicate reviewer principal")
        object.__setattr__(self, "reviewers", reviewers)
        if not isinstance(self.profile, str) or not self.profile:
            raise ConsumerConfigError("profile must be 'auto' or a relative path")
        _check_profile(self.profile)
        if self.root not in ROOT_MODES:
            raise ConsumerConfigError(
                f"root must be one of {', '.join(ROOT_MODES)}"
            )
        if not isinstance(self.app, AppConfig):
            raise ConsumerConfigError("app must be an AppConfig")
        if self.runner != DEFAULT_RUNNER and _SELF_HOSTED_PATTERN.fullmatch(
            self.runner
        ) is None:
            raise ConsumerConfigError(
                "runner must be github-hosted or self-hosted:LABEL"
            )
        _check_branch(self.branch, "branch")
        if not isinstance(self.required_checks, (tuple, list)):
            raise ConsumerConfigError("required_checks must be a list of check names")
        checks = tuple(self.required_checks)
        if REQUIRED_CHECK not in checks:
            raise ConsumerConfigError(
                f"required_checks must include {REQUIRED_CHECK!r}"
            )
        object.__setattr__(self, "required_checks", checks)
        if _NAME_PATTERN.fullmatch(self.environment) is None:
            raise ConsumerConfigError("environment name must be URL-safe")
        _check_branch(self.deployment_branch, "environment.deployment_branch")
        if self.can_admins_bypass:
            raise ConsumerConfigError(
                "environment.can_admins_bypass must be false; "
                "admin bypass defeats the protected environment"
            )
        if self.merge_queue_method not in MERGE_METHODS:
            raise ConsumerConfigError(
                "merge_queue.merge_method must be one of MERGE, SQUASH, REBASE"
            )
        for attribute in (
            "block_force_push",
            "block_deletion",
            "require_linear_history",
        ):
            if not isinstance(getattr(self, attribute), bool):
                raise ConsumerConfigError(
                    f"protections.{attribute} must be true or false"
                )
        if self.ownership is not None and not isinstance(
            self.ownership, (Mapping, str)
        ):
            raise ConsumerConfigError(
                "ownership must be a mapping, a path string, or null"
            )
        for name, value in (("policy", self.policy), ("overlay", self.overlay)):
            if value is not None and not isinstance(value, (Mapping, str)):
                raise ConsumerConfigError(
                    f"{name} must be a mapping, a path string, or null"
                )
        paths = tuple(self.protected_paths)
        if not all(isinstance(path, str) and path.strip() for path in paths):
            raise ConsumerConfigError(
                "protected_paths must contain non-empty path strings"
            )
        object.__setattr__(
            self, "protected_paths", tuple(path.strip() for path in paths)
        )
        if self.reuse is not None and not isinstance(self.reuse, Mapping):
            raise ConsumerConfigError("reuse must be a mapping")
        if self.detected is not None and not isinstance(self.detected, Mapping):
            raise ConsumerConfigError("detected must be a mapping")
        if self.provider is not None and self.provider not in PROVIDERS:
            raise ConsumerConfigError(
                f"provider must be one of {', '.join(PROVIDERS)}"
            )
        if self.gerrit is not None:
            if not isinstance(self.gerrit, Mapping):
                raise ConsumerConfigError("gerrit must be a mapping")
            self._validate_gerrit_config(self.gerrit)

        # Cross-field conflicts: the same rule bootstrap already enforces.
        if self.mode == "enforce" and not reviewers:
            raise ConsumerConfigError(
                "mode 'enforce' requires at least one reviewer"
            )
        if self.autonomy != "R0" and not reviewers:
            raise ConsumerConfigError(
                f"autonomy {self.autonomy} requires at least one reviewer"
            )
        if self.autonomy in {"R2", "R3"} and len(reviewers) < 2:
            raise ConsumerConfigError(
                f"autonomy {self.autonomy} requires at least two reviewers"
            )
        if self.assurance is not None:
            expected = ASSURANCE_SEAT_COUNTS[self.assurance]
            if len(reviewers) != expected:
                raise ConsumerConfigError(
                    f"assurance {self.assurance} requires exactly {expected} reviewers"
                )
            if self.assurance == "dual" and self.autonomy == "R3":
                raise ConsumerConfigError(
                    "assurance dual supports at most R2; R3 requires three "
                    "reviewer seats"
                )
    @classmethod
    def from_mapping(
        cls,
        data: Any,
        *,
        source: str | None = None,
        infer_from: str | Path | None = None,
        require_repository: bool = True,
    ) -> "ConsumerConfig":
        """Validate a parsed mapping into a :class:`ConsumerConfig`."""

        mapping = _mapping(data, "configuration")
        _reject_unknown(mapping, TOP_LEVEL_KEYS, "configuration")

        schema = _text(mapping.get("schema"), "schema")
        if schema is not None and schema not in SUPPORTED_SCHEMAS:
            raise ConsumerConfigError(f"unsupported schema: {schema!r}")

        repository_value = _text(mapping.get("repository"), "repository")
        repo_value = _text(mapping.get("repo"), "repo")
        if (
            repository_value is not None
            and repo_value is not None
            and repository_value != repo_value
        ):
            raise ConsumerConfigError(
                "repository and repo conflict; keep a single repository value"
            )
        repository = repository_value or repo_value
        if repository is None and infer_from is not None:
            inferred_root = Path(infer_from)
            if not inferred_root.is_dir():
                inferred_root = inferred_root.parent
            repository = infer_repository(inferred_root)
        if repository is None and require_repository:
            raise ConsumerConfigError(
                "repository is required: set 'repository' or 'repo', "
                "or provide infer_from"
            )

        mode = _enum(mapping.get("mode"), "mode", MODES, DEFAULT_MODE)
        layout_value = _optional_enum(mapping.get("layout"), "layout", LAYOUTS)
        autonomy = _enum(
            mapping.get("autonomy"),
            "autonomy",
            AUTONOMY_LEVELS,
            DEFAULT_AUTONOMY,
        )
        assurance = _optional_enum(
            mapping.get("assurance"), "assurance", ASSURANCE_LEVELS
        )
        author = _text(mapping.get("author"), "author")
        if author is not None and ("\n" in author or "\r" in author):
            raise ConsumerConfigError("author must not contain newlines")
        reviewers = _parse_reviewers(mapping.get("reviewers"))
        profile = _profile(mapping.get("profile"))
        root = _enum(mapping.get("root"), "root", ROOT_MODES, DEFAULT_ROOT)
        app = _parse_app(mapping.get("app"))
        runner = _runner(mapping.get("runner"))
        ownership = _parse_ownership(mapping.get("ownership"))
        protected_paths = _parse_paths(
            mapping.get("protected_paths"), "protected_paths"
        )
        policy = _policy_value(mapping.get("policy"), "policy")
        overlay_value = mapping.get("policy_overlay")
        overlay_alias = mapping.get("overlay")
        if overlay_value is not None and overlay_alias is not None:
            if overlay_value != overlay_alias:
                raise ConsumerConfigError(
                    "policy_overlay and overlay conflict; keep a single overlay"
                )
        overlay = _policy_value(
            overlay_value if overlay_value is not None else overlay_alias,
            "policy_overlay" if overlay_value is not None else "overlay",
        )

        branch = _text(mapping.get("branch"), "branch") or DEFAULT_BRANCH
        _check_branch(branch, "branch")
        required_checks = _parse_required_checks(mapping.get("required_checks"))
        environment, deployment_branch, can_admins_bypass = _parse_environment(
            mapping.get("environment"), branch
        )
        merge_queue_enabled, merge_queue_method = _parse_merge_queue(
            mapping.get("merge_queue")
        )
        (
            block_force_push,
            block_deletion,
            require_linear_history,
        ) = _parse_protections(mapping.get("protections"))

        reuse = mapping.get("reuse")
        if reuse is not None and not isinstance(reuse, Mapping):
            raise ConsumerConfigError("reuse must be a mapping")
        detected = mapping.get("detected")
        if detected is not None and not isinstance(detected, Mapping):
            raise ConsumerConfigError("detected must be a mapping")
        provider_value = _text(mapping.get("provider"), "provider")
        provider = None
        if provider_value is not None:
            provider = provider_value.lower()
            if provider not in PROVIDERS:
                raise ConsumerConfigError(
                    f"provider must be one of {', '.join(PROVIDERS)}"
                )
        gerrit = mapping.get("gerrit")
        if gerrit is not None:
            if not isinstance(gerrit, Mapping):
                raise ConsumerConfigError("gerrit must be a mapping")
            ConsumerConfig._validate_gerrit_config(gerrit)
            gerrit = dict(gerrit)

        return cls(
            repository=repository,
            mode=mode,
            layout=layout_value,
            autonomy=autonomy,
            assurance=assurance,
            author=author,
            reviewers=reviewers,
            profile=profile,
            root=root,
            app=app,
            runner=runner,
            ownership=ownership,
            protected_paths=protected_paths,
            policy=policy,
            overlay=overlay,
            schema=schema,
            branch=branch,
            required_checks=required_checks,
            environment=environment,
            deployment_branch=deployment_branch,
            can_admins_bypass=can_admins_bypass,
            merge_queue_enabled=merge_queue_enabled,
            merge_queue_method=merge_queue_method,
            block_force_push=block_force_push,
            block_deletion=block_deletion,
            require_linear_history=require_linear_history,
            reuse=dict(reuse) if reuse is not None else None,
            detected=dict(detected) if detected is not None else None,
            provider=provider,
            gerrit=gerrit,
            source=source,
        )

    @staticmethod
    def _validate_gerrit_config(gerrit: Mapping[str, Any]) -> None:
        forbidden = sorted(
            key for key in gerrit if str(key).lower() in _FORBIDDEN_GERRIT_KEYS
        )
        if forbidden:
            raise ConsumerConfigError(
                "gerrit configuration must not contain credential fields"
            )
        unknown = sorted(key for key in gerrit if key not in GERRIT_KEYS)
        if unknown:
            raise ConsumerConfigError(
                "gerrit configuration contains an unknown field"
            )
        for key in (
            "project",
            "web_base_url",
            "event_mode",
            "label",
            "check_name",
            "checker_uuid",
            "ssh_host",
            "default_branch",
        ):
            value = gerrit.get(key)
            if value is None:
                continue
            if not isinstance(value, str) or not value.strip():
                raise ConsumerConfigError(f"gerrit.{key} must be a non-empty string")
        if "web_base_url" in gerrit and gerrit["web_base_url"] is not None:
            if not str(gerrit["web_base_url"]).startswith(("http://", "https://")):
                raise ConsumerConfigError("gerrit.web_base_url must be an http(s) URL")
        if "event_mode" in gerrit and gerrit["event_mode"] is not None:
            if gerrit["event_mode"] not in {"poll", "ssh_stream", "gateway_push"}:
                raise ConsumerConfigError(
                    "gerrit.event_mode must be poll, ssh_stream, or gateway_push"
                )
        port = gerrit.get("ssh_port")
        if port is not None:
            if (
                isinstance(port, bool)
                or not isinstance(port, int)
                or not 1 <= port <= 65535
            ):
                raise ConsumerConfigError(
                    "gerrit.ssh_port must be an integer between 1 and 65535"
                )

def _check_profile(profile: str) -> None:
    if profile == DEFAULT_PROFILE:
        return
    if profile.startswith(("/", "\\")) or _WINDOWS_ABSOLUTE.match(profile):
        raise ConsumerConfigError(
            "profile path must be relative to the repository root"
        )
    parts = re.split(r"[\\/]+", profile)
    if any(part in {"", ".", ".."} for part in parts):
        raise ConsumerConfigError(
            "profile path must stay inside the repository root"
        )


def _profile(value: Any) -> str:
    if value is None:
        return DEFAULT_PROFILE
    text = _require_text(_text(value, "profile"), "profile")
    _check_profile(text)
    return text


def _runner(value: Any) -> str:
    if value is None:
        return DEFAULT_RUNNER
    text = _require_text(_text(value, "runner"), "runner")
    if text != DEFAULT_RUNNER and _SELF_HOSTED_PATTERN.fullmatch(text) is None:
        raise ConsumerConfigError(
            "runner must be github-hosted or self-hosted:LABEL"
        )
    return text


def _policy_value(value: Any, name: str) -> Mapping[str, Any] | str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return _text(value, name)
    if isinstance(value, Mapping):
        return dict(value)
    raise ConsumerConfigError(f"{name} must be a mapping, a path string, or null")


def _parse_ownership(value: Any) -> Mapping[str, Any] | str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return _text(value, "ownership")
    if isinstance(value, Mapping):
        return dict(value)
    raise ConsumerConfigError(
        "ownership must be a mapping, a path string, or null"
    )


def _parse_paths(value: Any, name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        text = _require_text(_text(value, name), name)
        return (text,)
    if isinstance(value, (list, tuple)):
        paths: list[str] = []
        for index, item in enumerate(value):
            label = f"{name}[{index}]"
            text = _require_text(_text(item, label, required=True), label)
            if text not in paths:
                paths.append(text)
        return tuple(paths)
    raise ConsumerConfigError(f"{name} must be a list of path strings")


def _parse_required_checks(value: Any) -> tuple[str, ...]:
    if value is None:
        return (REQUIRED_CHECK,)
    if not isinstance(value, (list, tuple)):
        raise ConsumerConfigError("required_checks must be a list of check names")
    checks: list[str] = []
    for index, item in enumerate(value):
        label = f"required_checks[{index}]"
        check = _require_text(_text(item, label, required=True), label)
        if check not in checks:
            checks.append(check)
    if REQUIRED_CHECK not in checks:
        raise ConsumerConfigError(
            f"required_checks must include {REQUIRED_CHECK!r}"
        )
    return tuple(checks)


def _parse_environment(value: Any, branch: str) -> tuple[str, str, bool]:
    environment = DEFAULT_ENVIRONMENT
    deployment_branch = branch
    can_admins_bypass = False
    if value is None:
        return environment, deployment_branch, can_admins_bypass
    if isinstance(value, str):
        text = _require_text(
            _text(value, "environment", required=True), "environment"
        )
        environment = text
    elif isinstance(value, Mapping):
        _reject_unknown(
            value,
            {"name", "deployment_branch", "can_admins_bypass"},
            "environment",
        )
        environment = (
            _text(value.get("name"), "environment.name") or DEFAULT_ENVIRONMENT
        )
        deployment_branch = (
            _text(value.get("deployment_branch"), "environment.deployment_branch")
            or branch
        )
        can_admins_bypass = _bool(
            value.get("can_admins_bypass"),
            "environment.can_admins_bypass",
            False,
        )
    else:
        raise ConsumerConfigError("environment must be a string or a mapping")
    if _NAME_PATTERN.fullmatch(environment) is None:
        raise ConsumerConfigError("environment name must be URL-safe")
    _check_branch(deployment_branch, "environment.deployment_branch")
    if can_admins_bypass:
        raise ConsumerConfigError(
            "environment.can_admins_bypass must be false; "
            "admin bypass defeats the protected environment"
        )
    return environment, deployment_branch, can_admins_bypass


def _parse_merge_queue(value: Any) -> tuple[bool, str]:
    enabled = False
    method = DEFAULT_MERGE_METHOD
    if value is None:
        return enabled, method
    mapping = _mapping(value, "merge_queue")
    _reject_unknown(mapping, {"enabled", "merge_method"}, "merge_queue")
    enabled = _bool(mapping.get("enabled"), "merge_queue.enabled", False)
    raw_method = _text(mapping.get("merge_method"), "merge_queue.merge_method")
    if raw_method is not None:
        method = raw_method.upper()
    if method not in MERGE_METHODS:
        raise ConsumerConfigError(
            "merge_queue.merge_method must be one of MERGE, SQUASH, REBASE"
        )
    return enabled, method


def _parse_protections(value: Any) -> tuple[bool, bool, bool]:
    block_force_push = True
    block_deletion = True
    require_linear_history = True
    if value is None:
        return block_force_push, block_deletion, require_linear_history
    mapping = _mapping(value, "protections")
    _reject_unknown(
        mapping,
        {"block_force_push", "block_deletion", "require_linear_history"},
        "protections",
    )
    block_force_push = _bool(
        mapping.get("block_force_push"),
        "protections.block_force_push",
        True,
    )
    block_deletion = _bool(
        mapping.get("block_deletion"),
        "protections.block_deletion",
        True,
    )
    require_linear_history = _bool(
        mapping.get("require_linear_history"),
        "protections.require_linear_history",
        True,
    )
    return block_force_push, block_deletion, require_linear_history


def _parse_app(value: Any) -> AppConfig:
    if value is None:
        return AppConfig(mode=DEFAULT_APP)
    if isinstance(value, str):
        str_mode = value.strip()
        if str_mode not in APP_MODES:
            raise ConsumerConfigError(
                f"app must be one of {', '.join(APP_MODES)} or a mapping"
            )
        return AppConfig(mode=str_mode)
    mapping = _mapping(value, "app")
    _reject_unknown(
        mapping,
        {"mode", "slug", "app_id", "installation_id", "client_id"},
        "app",
    )
    has_mode = "mode" in mapping
    mode = _text(mapping.get("mode"), "app.mode") if has_mode else None
    if mode is not None and mode not in APP_MODES:
        raise ConsumerConfigError(
            f"app.mode must be one of {', '.join(APP_MODES)}"
        )
    slug = _text(mapping.get("slug"), "app.slug")
    app_id = _integer(mapping.get("app_id"), "app.app_id")
    installation_id = _integer(
        mapping.get("installation_id"), "app.installation_id"
    )
    client_id = _text(mapping.get("client_id"), "app.client_id")
    if not has_mode and not (slug or app_id or installation_id or client_id):
        raise ConsumerConfigError(
            "app must define a mode or at least one of slug, app_id, "
            "installation_id, or client_id"
        )
    return AppConfig(
        mode=mode,
        slug=slug,
        app_id=app_id,
        installation_id=installation_id,
        client_id=client_id,
    )

def _parse_reviewers(value: Any) -> tuple[ConsumerReviewer, ...]:
    if value is None:
        return ()
    entries: list[ConsumerReviewer] = []
    if isinstance(value, Mapping):
        for seat, item in value.items():
            seat_text = _require_text(
                _text(seat, "reviewers key"), "reviewers key"
            )
            entries.append(
                _reviewer_from_mapping(
                    item, seat=seat_text, label=f"reviewers[{seat_text}]"
                )
            )
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            if isinstance(item, str):
                label = f"reviewers[{index}]"
                seat = _require_text(_text(item, label), label)
                entries.append(ConsumerReviewer(seat=seat))
            elif isinstance(item, Mapping):
                entries.append(
                    _reviewer_from_mapping(
                        item, seat=None, label=f"reviewers[{index}]"
                    )
                )
            else:
                raise ConsumerConfigError(
                    f"reviewers[{index}] must be a string or a mapping"
                )
    else:
        raise ConsumerConfigError(
            "reviewers must be a list or a mapping keyed by seat"
        )
    return tuple(entries)


def _reviewer_from_mapping(
    item: Any, *, seat: str | None, label: str
) -> ConsumerReviewer:
    mapping = _mapping(item, label)
    _reject_unknown(mapping, REVIEWER_KEYS, label)
    if seat is not None and "seat" in mapping and mapping.get("seat") != seat:
        raise ConsumerConfigError(f"{label} seat does not match its mapping key")
    entry_seat = mapping.get("seat", seat)
    if entry_seat is None:
        raise ConsumerConfigError(f"{label} requires a seat")
    command_value: Any = None
    for alias in ("command", "run", "cmd"):
        if alias in mapping:
            command_value = mapping[alias]
            break
    model_family = mapping.get("model_family")
    if model_family is None:
        model_family = mapping.get("model")
    if model_family is None:
        model_family = mapping.get("model_version")
    return ConsumerReviewer(
        seat=_optional_text(entry_seat, f"{label}.seat"),
        principal=_optional_text(mapping.get("principal"), f"{label}.principal"),
        command=(
            _normalize_command(command_value, f"{label}.command")
            if command_value is not None
            else ()
        ),
        adapter=_optional_text(mapping.get("adapter"), f"{label}.adapter"),
        vendor=_optional_text(mapping.get("vendor"), f"{label}.vendor"),
        model_family=_optional_text(model_family, f"{label}.model_family"),
        framework=_optional_text(mapping.get("framework"), f"{label}.framework"),
        context=_optional_text(mapping.get("context"), f"{label}.context"),
    )


# ---------------------------------------------------------------------------
# Public loading and repository inference
# ---------------------------------------------------------------------------


def load_config(
    path: str | Path,
    *,
    infer_from: str | Path | None = None,
    require_repository: bool = True,
) -> ConsumerConfig:
    """Load and validate ``change-harness.yaml`` (or JSON).

    ``infer_from`` is an optional repository root (or a file inside it) used to
    infer ``owner/name`` from a local GitHub git remote when the document omits
    ``repository``/``repo``.
    """

    document = load_document(path)
    return ConsumerConfig.from_mapping(
        document,
        source=str(path),
        infer_from=infer_from,
        require_repository=require_repository,
    )


load_consumer_config = load_config


def parse_github_remote(url: str) -> str | None:
    """Return ``owner/name`` for a github.com HTTPS, ssh://, or scp-like URL."""

    value = url.strip().rstrip("/")
    if value.endswith(".git"):
        value = value[:-4]
    match = _GITHUB_REMOTE_RE.fullmatch(value)
    if match is None:
        return None
    owner, name = match.groups()
    return f"{owner}/{name}"


def _redact_url(url: str) -> str:
    return re.sub(r"^(https?://)[^/@]+@", r"\1<redacted>@", url)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise ConsumerConfigError(
            "cannot infer repository: git is not available"
        ) from exc


def infer_repository(root: str | Path) -> str:
    """Infer ``owner/name`` from local git remotes without network access."""

    target = Path(root)
    remotes = _git(target, "remote")
    if remotes.returncode != 0:
        raise ConsumerConfigError("cannot infer repository: not a git repository")
    names = [line.strip() for line in remotes.stdout.splitlines() if line.strip()]
    if not names:
        raise ConsumerConfigError(
            "cannot infer repository: no git remote; set repository or repo"
        )
    if "origin" in names:
        name = "origin"
    elif len(names) == 1:
        name = names[0]
    else:
        raise ConsumerConfigError(
            "cannot infer repository: multiple git remotes and no origin"
        )
    result = _git(target, "remote", "get-url", name)
    if result.returncode != 0 or not result.stdout.strip():
        raise ConsumerConfigError(
            f"cannot infer repository: could not read git remote {name!r}"
        )
    url = result.stdout.strip()
    repository = parse_github_remote(url)
    if repository is None:
        raise ConsumerConfigError(
            f"cannot infer repository: remote {name!r} is not a GitHub URL "
            f"({_redact_url(url)})"
        )
    return repository


__all__ = [
    "APP_MODES",
    "ASSURANCE_LEVELS",
    "ASSURANCE_SEAT_COUNTS",
    "AUTONOMY_LEVELS",
    "AppConfig",
    "ConsumerConfig",
    "ConsumerConfigError",
    "ConsumerReviewer",
    "DEFAULT_APP",
    "DEFAULT_AUTONOMY",
    "DEFAULT_BRANCH",
    "DEFAULT_ENVIRONMENT",
    "DEFAULT_MERGE_METHOD",
    "DEFAULT_MODE",
    "DEFAULT_PROFILE",
    "DEFAULT_ROOT",
    "DEFAULT_RUNNER",
    "MERGE_METHODS",
    "MODES",
    "REQUIRED_CHECK",
    "ROOT_MODES",
    "SCHEMA_CONSUMER",
    "SUPPORTED_SCHEMAS",
    "infer_repository",
    "load_config",
    "load_consumer_config",
    "load_document",
    "parse_github_remote",
    "parse_yaml",
]