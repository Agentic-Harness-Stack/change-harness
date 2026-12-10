#!/usr/bin/env python3
"""Fail-closed validator for the upstream registry.

The registry has two machine-readable documents:

* ``upstream/pins.yaml``: one entry per upstream that the repository consumes.
* ``upstream/compatibility.json``: the tested version tuple for a profile.

Both documents follow ``spec/upstream/schema.json``. The schema is the
contract; this script is the executable check. It intentionally uses only the
standard library (plus a conservative YAML subset parser) so CI can run it
without installing dependencies.

The checker fails closed. It rejects placeholders such as ``pending`` or
``api-version``, missing production provenance, expired review dates, and
active pins that have no compatibility entry. A pin can opt out of the
production requirements only by declaring an explicit non-production channel
(``canary`` or ``experimental``). Those pins are reported but do not pretend
to satisfy production requirements.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PINS = REPO_ROOT / "upstream" / "pins.yaml"
DEFAULT_COMPATIBILITY = REPO_ROOT / "upstream" / "compatibility.json"
DEFAULT_SCHEMA = REPO_ROOT / "spec" / "upstream" / "schema.json"
DEFAULT_PROFILE = "v0.1"

PIN_KINDS = frozenset({"git", "binary", "api"})
CHANNELS = frozenset({"production", "canary", "experimental"})
STATUSES = frozenset({"active", "pending", "deprecated", "experimental"})

BASE_PIN_FIELDS = (
    "id",
    "repo",
    "seam",
    "kind",
    "channel",
    "status",
    "compatibility_key",
)
PRODUCTION_ARTIFACT_FIELDS = (
    "version",
    "ref",
    "commit",
    "digest",
    "license",
    "owner",
    "last_verified",
    "expires",
)
PRODUCTION_API_FIELDS = (
    "version",
    "ref",
    "license",
    "owner",
    "last_verified",
    "expires",
)
ALLOWED_PIN_FIELDS = frozenset(
    BASE_PIN_FIELDS
    + PRODUCTION_ARTIFACT_FIELDS
    + (
        "notes",
        "compatibility_profile",
        "trusted_path",
        "sbom",
        "conformance",
        "fallback",
        "exit",
    )
)
ALLOWED_TOP_LEVEL_FIELDS = frozenset({"version", "updated_at", "policy", "upstreams"})
PROFILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
PIN_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
REPO_SLUG = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
GIT_COMMIT = re.compile(r"^[0-9a-f]{40}$")
ARTIFACT_DIGEST = re.compile(r"^(?:sha256:)?[0-9a-f]{64}$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Values that look like a pin but carry no provenance. Matching is
# case-insensitive and also catches angle-bracket templates.
FAKE_VALUES = frozenset(
    {
        "",
        "-",
        "0",
        "api-version",
        "head",
        "latest",
        "main",
        "master",
        "n/a",
        "na",
        "none",
        "null",
        "pending",
        "tbd",
        "todo",
        "unknown",
        "x",
    }
)
FAKE_PREFIXES = (
    "pending",
    "todo",
    "tbd",
    "fixme",
    "placeholder",
    "replace-me",
    "replace_me",
    "replace-with",
    "replace_with",
)

BLOCK_MARKERS = frozenset({">", "|", ">-", "|-", ">+", "|+"})


class YamlError(ValueError):
    """Raised when a document leaves the supported YAML subset."""

    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


class _Line(NamedTuple):
    number: int
    indent: int
    content: str


def _strip_comment(text: str) -> str:
    out: list[str] = []
    quote = ""
    index = 0
    while index < len(text):
        char = text[index]
        if quote == '"':
            out.append(char)
            if char == "\\" and index + 1 < len(text):
                out.append(text[index + 1])
                index += 2
                continue
            if char == '"':
                quote = ""
            index += 1
            continue
        if quote == "'":
            out.append(char)
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    out.append("'")
                    index += 2
                    continue
                quote = ""
            index += 1
            continue
        if char in "\"'":
            previous = text[index - 1] if index else ""
            if not previous or previous.isspace() or previous in ":-[{,":
                quote = char
            out.append(char)
            index += 1
            continue
        if char == "#" and (index == 0 or text[index - 1].isspace()):
            break
        out.append(char)
        index += 1
    return "".join(out).rstrip()


def _tokenize(text: str) -> list[_Line]:
    lines: list[_Line] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        leading = stripped[: len(stripped) - len(stripped.lstrip(" \t"))]
        if "\t" in leading:
            raise YamlError(number, "tab indentation is not supported; use spaces")
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append(_Line(number, indent, stripped.strip()))
    return lines


def _unquote(text: str, line: int) -> str:
    if text.startswith("'") or text.startswith('"'):
        quote = text[0]
        if not text.endswith(quote) or len(text) < 2:
            raise YamlError(line, "unterminated quoted scalar")
        body = text[1:-1]
        if quote == "'":
            return body.replace("''", "'")
        return (
            body.replace("\\\\", "\\")
            .replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
        )
    return text


def _split_mapping(text: str, line: int) -> tuple[str, str]:
    quote = ""
    depth = 0
    index = 0
    while index < len(text):
        char = text[index]
        if quote == '"':
            if char == "\\" and index + 1 < len(text):
                index += 2
                continue
            if char == '"':
                quote = ""
            index += 1
            continue
        if quote == "'":
            if char == "'":
                if index + 1 < len(text) and text[index + 1] == "'":
                    index += 2
                    continue
                quote = ""
            index += 1
            continue
        if char in "\"'":
            previous = text[index - 1] if index else ""
            if not previous or previous.isspace() or previous in ":-[{,":
                quote = char
            index += 1
            continue
        if char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        elif char == ":" and depth == 0:
            following = text[index + 1 :]
            if not following or following[0].isspace():
                key = text[:index].strip()
                if not key:
                    raise YamlError(line, "empty mapping key")
                return _unquote(key, line), following.strip()
        index += 1
    raise YamlError(line, "expected a 'key: value' mapping entry")


def _parse_scalar(text: str, line: int) -> Any:
    if text in {"true", "True"}:
        return True
    if text in {"false", "False"}:
        return False
    if text in {"null", "Null", "~"}:
        return None
    if text.startswith(("'", '"')):
        return _unquote(text, line)
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)", text):
        return int(text)
    return text


def _is_sequence_item(content: str) -> bool:
    return content == "-" or content.startswith("- ")


class _YamlParser:
    def __init__(self, lines: list[_Line]) -> None:
        self.lines = lines
        self.index = 0

    def parse(self) -> Any:
        if not self.lines:
            return None
        if self.lines[0].indent != 0:
            raise YamlError(self.lines[0].number, "root value must start at column 0")
        value = self._parse_block(0)
        if self.index != len(self.lines):
            raise YamlError(self.lines[self.index].number, "unexpected trailing content")
        return value

    def _parse_block(self, indent: int) -> Any:
        if self.index >= len(self.lines):
            return None
        if self.lines[self.index].indent != indent:
            raise YamlError(self.lines[self.index].number, "unexpected indentation")
        if _is_sequence_item(self.lines[self.index].content):
            return self._parse_sequence(indent)
        return self._parse_mapping(indent)

    def _parse_mapping(self, indent: int) -> dict[str, Any]:
        result: dict[str, Any] = {}
        while self.index < len(self.lines):
            line = self.lines[self.index]
            if line.indent < indent:
                break
            if line.indent > indent:
                raise YamlError(line.number, "unexpected indentation in mapping")
            if _is_sequence_item(line.content):
                break
            key, rest = _split_mapping(line.content, line.number)
            if key in result:
                raise YamlError(line.number, f"duplicate mapping key {key!r}")
            self.index += 1
            if rest == "":
                if (
                    self.index < len(self.lines)
                    and self.lines[self.index].indent > indent
                ):
                    result[key] = self._parse_block(self.lines[self.index].indent)
                else:
                    result[key] = None
            elif rest in BLOCK_MARKERS:
                result[key] = self._parse_block_scalar(indent, rest)
            else:
                result[key] = _parse_scalar(rest, line.number)
        return result

    def _parse_sequence(self, indent: int) -> list[Any]:
        result: list[Any] = []
        while self.index < len(self.lines):
            line = self.lines[self.index]
            if line.indent != indent or not _is_sequence_item(line.content):
                break
            item_text = line.content[1:].strip()
            self.index += 1
            if not item_text:
                if (
                    self.index < len(self.lines)
                    and self.lines[self.index].indent > indent
                ):
                    result.append(self._parse_block(self.lines[self.index].indent))
                else:
                    result.append(None)
                continue
            if self._looks_like_mapping(item_text):
                key, rest = _split_mapping(item_text, line.number)
                item: dict[str, Any] = {}
                if rest == "":
                    if (
                        self.index < len(self.lines)
                        and self.lines[self.index].indent > indent
                    ):
                        item[key] = self._parse_block(self.lines[self.index].indent)
                    else:
                        item[key] = None
                elif rest in BLOCK_MARKERS:
                    item[key] = self._parse_block_scalar(indent, rest)
                else:
                    item[key] = _parse_scalar(rest, line.number)
                if (
                    self.index < len(self.lines)
                    and self.lines[self.index].indent > indent
                ):
                    continuation = self._parse_mapping(self.lines[self.index].indent)
                    for extra_key, extra_value in continuation.items():
                        if extra_key in item:
                            raise YamlError(
                                line.number,
                                f"duplicate mapping key {extra_key!r} in sequence item",
                            )
                        item[extra_key] = extra_value
                result.append(item)
            else:
                result.append(_parse_scalar(item_text, line.number))
        return result

    def _parse_block_scalar(self, indent: int, marker: str) -> str:
        contents: list[str] = []
        while self.index < len(self.lines) and self.lines[self.index].indent > indent:
            contents.append(self.lines[self.index].content)
            self.index += 1
        if not contents:
            return ""
        if marker.startswith("|"):
            return "\n".join(contents)
        folded = contents[0]
        for content in contents[1:]:
            folded += "\n" if folded.endswith("\n") else " "
            folded += content
        return folded

    @staticmethod
    def _looks_like_mapping(text: str) -> bool:
        try:
            _split_mapping(text, 1)
        except YamlError:
            return False
        return True


def parse_yaml(text: str) -> Any:
    """Parse the conservative YAML subset used by ``upstream/pins.yaml``."""

    return _YamlParser(_tokenize(text)).parse()


@dataclass(frozen=True)
class Report:
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    entries: int

    @property
    def ok(self) -> bool:
        return not self.errors


def _fake_reason(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    lowered = text.lower()
    if lowered in FAKE_VALUES:
        return f"placeholder value {value!r}"
    if text.startswith("<") and text.endswith(">"):
        return f"templated value {value!r}"
    if lowered.startswith(FAKE_PREFIXES):
        return f"placeholder value {value!r}"
    return None


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _require_string(
    pin: dict[str, Any],
    label: str,
    field: str,
    errors: list[str],
    *,
    required: bool,
    reject_placeholder: bool = True,
) -> str | None:
    if field not in pin:
        if required:
            errors.append(f"{label}: missing required field {field!r}")
        return None
    value = pin[field]
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{label}: field {field!r} must be a non-empty string")
        return None
    if reject_placeholder:
        reason = _fake_reason(value)
        if reason is not None:
            errors.append(f"{label}: field {field!r} has a {reason}")
            return None
    return value


def _validate_top_level(pins: Any, errors: list[str]) -> list[Any] | None:
    if not isinstance(pins, dict):
        errors.append("pins document must be a mapping")
        return None
    unknown = sorted(set(pins) - ALLOWED_TOP_LEVEL_FIELDS)
    if unknown:
        errors.append(f"pins document has unknown fields: {', '.join(unknown)}")
    if pins.get("version") != 1:
        errors.append("pins document version must be the integer 1")
    if _parse_date(pins.get("updated_at")) is None:
        errors.append("pins document updated_at must be a YYYY-MM-DD date")
    if "policy" in pins and not isinstance(pins["policy"], str):
        errors.append("pins document policy must be a string")
    upstreams = pins.get("upstreams")
    if not isinstance(upstreams, list) or not upstreams:
        errors.append("pins document upstreams must be a non-empty list")
        return None
    return upstreams


def _validate_provided_fields(
    pin: dict[str, Any], label: str, errors: list[str]
) -> None:
    for field in (
        "version",
        "ref",
        "license",
        "owner",
        "sbom",
        "conformance",
        "fallback",
        "exit",
        "compatibility_profile",
    ):
        if field in pin:
            _require_string(pin, label, field, errors, required=False)
    if "commit" in pin:
        commit = _require_string(pin, label, "commit", errors, required=False)
        if commit is not None and not GIT_COMMIT.fullmatch(commit):
            errors.append(f"{label}: commit must be a 40-character lowercase git SHA")
    if "digest" in pin:
        digest = _require_string(pin, label, "digest", errors, required=False)
        if digest is not None and not ARTIFACT_DIGEST.fullmatch(digest):
            errors.append(f"{label}: digest must be a sha256 digest (64 hex characters)")
    for field in ("last_verified", "expires"):
        if field in pin and _parse_date(pin[field]) is None:
            errors.append(f"{label}: {field} must be a YYYY-MM-DD date")


def _validate_pin(
    pin: Any,
    index: int,
    errors: list[str],
    warnings: list[str],
    today: date,
) -> tuple[str, dict[str, Any]] | None:
    if not isinstance(pin, dict):
        errors.append(f"upstreams[{index}] must be a mapping")
        return None
    raw_id = pin.get("id")
    label = f"upstream {raw_id}" if isinstance(raw_id, str) else f"upstreams[{index}]"
    unknown = sorted(set(pin) - ALLOWED_PIN_FIELDS)
    if unknown:
        errors.append(f"{label}: unknown fields: {', '.join(unknown)}")

    pin_id = _require_string(pin, label, "id", errors, required=True)
    if pin_id is not None and not PIN_ID.fullmatch(pin_id):
        errors.append(f"{label}: id must match {PIN_ID.pattern}")
    repo = _require_string(pin, label, "repo", errors, required=True)
    if repo is not None and not REPO_SLUG.fullmatch(repo):
        errors.append(f"{label}: repo must be an owner/name slug")
    _require_string(pin, label, "seam", errors, required=True)
    kind = _require_string(pin, label, "kind", errors, required=True, reject_placeholder=False)
    if kind is not None and kind not in PIN_KINDS:
        errors.append(f"{label}: kind must be one of {sorted(PIN_KINDS)}")
    channel = _require_string(pin, label, "channel", errors, required=True, reject_placeholder=False)
    if channel is not None and channel not in CHANNELS:
        errors.append(f"{label}: channel must be one of {sorted(CHANNELS)}")
    status = _require_string(pin, label, "status", errors, required=True, reject_placeholder=False)
    if status is not None and status not in STATUSES:
        errors.append(f"{label}: status must be one of {sorted(STATUSES)}")
    _require_string(pin, label, "compatibility_key", errors, required=True)
    if "trusted_path" in pin and not isinstance(pin["trusted_path"], bool):
        errors.append(f"{label}: trusted_path must be a boolean")

    _validate_provided_fields(pin, label, errors)

    required = PRODUCTION_API_FIELDS if kind == "api" else PRODUCTION_ARTIFACT_FIELDS
    if channel == "production":
        if status == "pending":
            errors.append(
                f"{label}: production upstream is still pending; pin it or declare "
                "channel canary/experimental"
            )
        elif status != "active":
            errors.append(
                f"{label}: production upstream must use status 'active', got {status!r}"
            )
        else:
            for field in required:
                if field not in pin:
                    errors.append(f"{label}: missing required field {field!r}")
            if kind == "api":
                for inapplicable in ("commit", "digest"):
                    if inapplicable in pin:
                        errors.append(
                            f"{label}: kind 'api' must not set {inapplicable!r}; "
                            "API versions have no artifact provenance"
                        )
    else:
        missing = [field for field in required if field not in pin]
        if missing:
            warnings.append(
                f"{label}: non-production pin ({channel}/{status}) is missing "
                f"production fields: {', '.join(missing)}"
            )

    expires = _parse_date(pin.get("expires"))
    if expires is not None and expires < today:
        errors.append(f"{label}: pin expired on {expires.isoformat()}")
    verified = _parse_date(pin.get("last_verified"))
    if verified is not None and verified > today:
        errors.append(f"{label}: last_verified {verified.isoformat()} is in the future")

    if pin_id is None:
        return None
    return pin_id, pin


def _validate_compatibility(
    compatibility: Any, errors: list[str], profile: str
) -> dict[str, Any] | None:
    if not isinstance(compatibility, dict) or not compatibility:
        errors.append("compatibility document must be a non-empty mapping")
        return None
    for profile_name, table in compatibility.items():
        if not isinstance(profile_name, str) or not PROFILE_NAME.fullmatch(profile_name):
            errors.append(f"compatibility profile name is invalid: {profile_name!r}")
            continue
        if not isinstance(table, dict) or not table:
            errors.append(
                f"compatibility profile {profile_name!r} must be a non-empty mapping"
            )
            continue
        for key, value in table.items():
            if not isinstance(key, str) or not key.strip():
                errors.append(f"compatibility profile {profile_name!r} has an empty key")
                continue
            if not isinstance(value, str) or not value.strip():
                errors.append(
                    f"compatibility {profile_name}.{key} must be a non-empty string"
                )
                continue
            if value != "not-yet-in-gate":
                reason = _fake_reason(value)
                if reason is not None:
                    errors.append(
                        f"compatibility {profile_name}.{key} has a {reason}"
                    )
    if profile not in compatibility:
        errors.append(f"compatibility document is missing the {profile!r} profile")
        return None
    return compatibility


def _check_compatibility_for_active(
    pin: dict[str, Any],
    compatibility: dict[str, Any],
    default_profile: str,
    errors: list[str],
) -> None:
    label = f"upstream {pin.get('id')}"
    key = pin.get("compatibility_key")
    if not isinstance(key, str):
        return
    profile_name = pin.get("compatibility_profile", default_profile)
    if not isinstance(profile_name, str):
        return
    table = compatibility.get(profile_name)
    if not isinstance(table, dict):
        errors.append(
            f"{label}: compatibility profile {profile_name!r} does not exist"
        )
        return
    actual = table.get(key)
    if actual is None:
        errors.append(
            f"{label}: active upstream has no compatibility entry "
            f"{profile_name}.{key}"
        )
        return
    expected = pin.get("version")
    if isinstance(expected, str) and str(actual).strip() != expected.strip():
        errors.append(
            f"{label}: compatibility {profile_name}.{key}={actual!r} does not match "
            f"pinned version {expected!r}"
        )


def evaluate(
    pins: Any,
    compatibility: Any,
    *,
    profile: str = DEFAULT_PROFILE,
    today: date | None = None,
) -> Report:
    """Validate already-parsed registry documents."""

    errors: list[str] = []
    warnings: list[str] = []
    today = today or date.today()
    upstreams = _validate_top_level(pins, errors)
    compatibility_table = _validate_compatibility(compatibility, errors, profile)
    entries = 0
    if upstreams is not None:
        seen: set[str] = set()
        for index, pin in enumerate(upstreams):
            validated = _validate_pin(pin, index, errors, warnings, today)
            if validated is None:
                continue
            pin_id, document = validated
            entries += 1
            if pin_id in seen:
                errors.append(f"upstream {pin_id}: duplicate id")
            seen.add(pin_id)
            if (
                document.get("status") == "active"
                and isinstance(compatibility_table, dict)
            ):
                _check_compatibility_for_active(
                    document, compatibility_table, profile, errors
                )
    return Report(tuple(errors), tuple(warnings), entries)


def _schema_enum(pins_schema: dict[str, Any], field: str) -> set[str]:
    try:
        node = pins_schema["properties"]["upstreams"]["items"]["properties"][field]
    except (KeyError, TypeError):
        return set()
    enum = node.get("enum") if isinstance(node, dict) else None
    if not isinstance(enum, list):
        return set()
    return {item for item in enum if isinstance(item, str)}


def _required_sets(pins_schema: dict[str, Any]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    all_of = pins_schema.get("allOf")
    if not isinstance(all_of, list):
        return result
    for branch in all_of:
        if not isinstance(branch, dict):
            continue
        condition = branch.get("if")
        then = branch.get("then")
        if not isinstance(condition, dict) or not isinstance(then, dict):
            continue
        properties = condition.get("properties")
        if not isinstance(properties, dict):
            continue
        kind = properties.get("kind")
        if not isinstance(kind, dict):
            continue
        enum = kind.get("enum")
        required = then.get("required")
        if not isinstance(enum, list) or not isinstance(required, list):
            continue
        if enum == ["git", "binary"]:
            result["artifact"] = {item for item in required if isinstance(item, str)}
        elif enum == ["api"]:
            result["api"] = {item for item in required if isinstance(item, str)}
    return result


def validate_schema_contract(schema: Any) -> list[str]:
    """Check that the JSON Schema and the executable checker agree."""

    errors: list[str] = []
    if not isinstance(schema, dict):
        return ["schema document must be a mapping"]
    if schema.get("$schema") != "https://json-schema.org/draft/2020-12/schema":
        errors.append("schema must declare JSON Schema draft 2020-12")
    definitions = schema.get("$defs")
    if not isinstance(definitions, dict):
        return errors + ["schema must define $defs"]
    pins_schema = definitions.get("pins")
    if not isinstance(pins_schema, dict):
        errors.append("schema must define $defs.pins")
        return errors
    if not isinstance(definitions.get("compatibility"), dict):
        errors.append("schema must define $defs.compatibility")

    comparisons = (
        ("kind", PIN_KINDS),
        ("channel", CHANNELS),
        ("status", STATUSES),
    )
    for field, expected in comparisons:
        actual = _schema_enum(pins_schema, field)
        if actual != set(expected):
            errors.append(
                f"schema/checker drift for {field}: schema={sorted(actual)} "
                f"checker={sorted(expected)}"
            )

    items_schema = pins_schema.get("properties", {}).get("upstreams", {}).get("items", {})
    required_sets = _required_sets(items_schema if isinstance(items_schema, dict) else {})
    if required_sets.get("artifact") != set(PRODUCTION_ARTIFACT_FIELDS):
        errors.append(
            "schema/checker drift for production artifact required fields: "
            f"schema={sorted(required_sets.get('artifact', set()))}"
        )
    if required_sets.get("api") != set(PRODUCTION_API_FIELDS):
        errors.append(
            "schema/checker drift for production api required fields: "
            f"schema={sorted(required_sets.get('api', set()))}"
        )
    return errors


def load_pins(path: Path) -> Any:
    return parse_yaml(path.read_text(encoding="utf-8-sig"))


def load_compatibility(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_schema(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_paths(
    pins_path: Path = DEFAULT_PINS,
    compatibility_path: Path = DEFAULT_COMPATIBILITY,
    schema_path: Path = DEFAULT_SCHEMA,
    *,
    profile: str = DEFAULT_PROFILE,
    today: date | None = None,
) -> Report:
    """Load and validate the registry files on disk."""

    schema = load_schema(schema_path)
    schema_errors = validate_schema_contract(schema)
    pins = load_pins(pins_path)
    compatibility = load_compatibility(compatibility_path)
    report = evaluate(pins, compatibility, profile=profile, today=today)
    return Report(
        tuple(schema_errors) + report.errors,
        report.warnings,
        report.entries,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="upstream-check",
        description="Validate upstream/pins.yaml and upstream/compatibility.json.",
    )
    parser.add_argument("--pins", type=Path, default=DEFAULT_PINS)
    parser.add_argument("--compatibility", type=Path, default=DEFAULT_COMPATIBILITY)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--profile", default=DEFAULT_PROFILE)
    parser.add_argument(
        "--today",
        help="Override the current date (YYYY-MM-DD) for deterministic checks.",
    )
    args = parser.parse_args(argv)

    today: date | None = None
    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            print(f"ERROR: --today is not a date: {args.today}", file=sys.stderr)
            return 2
    try:
        report = check_paths(
            args.pins,
            args.compatibility,
            args.schema,
            profile=args.profile,
            today=today,
        )
    except (OSError, json.JSONDecodeError, YamlError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    for warning in report.warnings:
        print(f"WARN: {warning}", file=sys.stderr)
    if not report.ok:
        for error in report.errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"upstream registry ok: {report.entries} entries, profile {args.profile}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
