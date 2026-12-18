"""Dependency-free reader for the ``reviewers`` section of change-harness.yaml.

The document loader is shared with the rest of the project through
``change_harness.hosts.consumer_config``; this module keeps only the reviewer
execution semantics (seat, principal, command, claims). It reads only the
top-level ``reviewers`` block, so unrelated sections of ``change-harness.yaml``
cannot break reviewer loading.

Supported YAML subset (shared loader)
-------------------------------------
- block mappings and sequences with space indentation;
- flow sequences (``[a, b]``) and flow mappings (``{a: b}``);
- single/double quoted scalars, comments, ``null``, booleans, ints, floats.

Not supported (and rejected): anchors/aliases, tags, block scalars, multiple
documents, and tab indentation. A JSON document is also accepted because JSON
is a YAML subset; it is parsed with the standard library.

A reviewer entry is a mapping with ``seat``, ``principal`` and ``command``
(required) plus optional ``adapter``, ``vendor``, ``model_family``,
``framework`` and ``context`` claims. Claims are optional metadata; a reviewer
with an unknown claim never counts as independent.
"""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ..hosts import consumer_config
from ..hosts.reviewer_providers import (
    KILO_API_KEY_RUNTIME_ENV,
    KILO_API_KEY_SECRET,
    PROVIDER_KILO_CLOUD,
    PROVIDER_LOCAL_AGENT,
    PROVIDER_RUNTIME_ENV_NAMES,
    PROVIDER_WORKBUDDY_CODE_CLI,
    PROVIDER_WORKBUDDY_MANAGED_AGENT,
    RUNNER_LOCATION_GITHUB_ACTIONS,
    RUNNER_LOCATION_LOCAL,
    WORKBUDDY_API_KEY_RUNTIME_ENV,
    WORKBUDDY_API_KEY_SECRET,
    ReviewerProviderError,
    ReviewerProviderPreset,
    analyze_reviewer_seats,
    get_provider,
    normalize_seat_provider_config,
    provider_presets,
    public_provider_presets,
)
from ..verification.attestation import QuorumPolicy

INDEPENDENCE_DIMENSIONS = ("vendor", "model_family", "framework", "context")
_CLAIM_ALIASES = {"model": "model_family", "model_version": "model_family"}
_COMMAND_ALIASES = ("command", "run", "cmd")


class ReviewerConfigError(ValueError):
    """The reviewer configuration is missing, malformed, or ambiguous."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReviewerConfigError(f"{name} must be a non-empty string")
    return value.strip()


def _optional_text(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _normalize_command(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        try:
            parts = shlex.split(value, posix=True)
        except ValueError as exc:
            raise ReviewerConfigError("command is not a valid shell-style string") from exc
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise ReviewerConfigError("command must be a string or a list of strings")
    if not parts:
        raise ReviewerConfigError("command must not be empty")
    return tuple(_text(part, "command arg") for part in parts)


@dataclass(frozen=True)
class ReviewerSpec:
    """One configured reviewer seat and the command that implements it."""

    seat: str
    principal: str
    command: tuple[str, ...]
    adapter: str | None = None
    vendor: str | None = None
    model_family: str | None = None
    framework: str | None = None
    context: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "seat", _text(self.seat, "seat"))
        object.__setattr__(self, "principal", _text(self.principal, "principal"))
        object.__setattr__(self, "command", _normalize_command(list(self.command)))
        object.__setattr__(self, "adapter", _optional_text(self.adapter, "adapter"))
        for dimension in INDEPENDENCE_DIMENSIONS:
            object.__setattr__(
                self,
                dimension,
                _optional_text(getattr(self, dimension), dimension),
            )

    def claim(self, dimension: str) -> str | None:
        if dimension not in INDEPENDENCE_DIMENSIONS:
            raise ReviewerConfigError(f"unknown independence dimension: {dimension}")
        return getattr(self, dimension)

    def claims(self) -> Mapping[str, str | None]:
        return MappingProxyType(
            {dimension: getattr(self, dimension) for dimension in INDEPENDENCE_DIMENSIONS}
        )

    def unknown_dimensions(self) -> tuple[str, ...]:
        return tuple(
            dimension
            for dimension in INDEPENDENCE_DIMENSIONS
            if getattr(self, dimension) is None
        )

    @property
    def independent_claims_known(self) -> bool:
        return not self.unknown_dimensions()


@dataclass(frozen=True)
class ReviewersConfig:
    """Validated reviewer seats from ``change-harness.yaml``."""

    reviewers: tuple[ReviewerSpec, ...]
    source: str | None = None
    _by_seat: Mapping[str, ReviewerSpec] = field(
        init=False, repr=False, compare=False
    )
    _by_principal: Mapping[str, ReviewerSpec] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        specs = tuple(self.reviewers)
        if not all(isinstance(spec, ReviewerSpec) for spec in specs):
            raise ReviewerConfigError("reviewers must contain ReviewerSpec entries")
        seats = [spec.seat for spec in specs]
        if len(set(seats)) != len(seats):
            raise ReviewerConfigError("duplicate reviewer seat")
        principals = [spec.principal for spec in specs]
        if len(set(principals)) != len(principals):
            raise ReviewerConfigError("duplicate reviewer principal")
        object.__setattr__(self, "reviewers", specs)
        object.__setattr__(self, "source", self.source)
        object.__setattr__(self, "_by_seat", MappingProxyType({spec.seat: spec for spec in specs}))
        object.__setattr__(
            self,
            "_by_principal",
            MappingProxyType({spec.principal: spec for spec in specs}),
        )

    def __len__(self) -> int:
        return len(self.reviewers)

    def __iter__(self):
        return iter(self.reviewers)

    def for_seat(self, seat: str) -> ReviewerSpec:
        key = _text(seat, "seat")
        try:
            return self._by_seat[key]
        except KeyError:
            raise ReviewerConfigError(f"unknown reviewer seat: {key}") from None

    def for_principal(self, principal: str) -> ReviewerSpec:
        key = _text(principal, "principal")
        try:
            return self._by_principal[key]
        except KeyError:
            raise ReviewerConfigError(f"unknown reviewer principal: {key}") from None

    @classmethod
    def from_mapping(
        cls, data: object, *, source: str | None = None
    ) -> "ReviewersConfig":
        raw_reviewers = _reviewers_value(data)
        specs: list[ReviewerSpec] = []
        if isinstance(raw_reviewers, list):
            for index, item in enumerate(raw_reviewers):
                specs.append(_spec_from_mapping(item, index=index, seat=None))
        elif isinstance(raw_reviewers, Mapping):
            for seat, item in raw_reviewers.items():
                specs.append(
                    _spec_from_mapping(item, index=None, seat=_text(seat, "seat"))
                )
        else:
            raise ReviewerConfigError(
                "reviewers must be a list or a mapping keyed by seat"
            )
        return cls(tuple(specs), source=source)


def _reviewers_value(data: object) -> object:
    if isinstance(data, Mapping):
        if "reviewers" not in data:
            raise ReviewerConfigError("configuration has no reviewers section")
        return data["reviewers"]
    if isinstance(data, list):
        return data
    raise ReviewerConfigError("reviewer configuration must be a mapping or a list")


def _spec_from_mapping(
    item: object, *, index: int | None, seat: str | None
) -> ReviewerSpec:
    label = f"reviewers[{index}]" if index is not None else f"reviewers[{seat}]"
    if not isinstance(item, Mapping):
        raise ReviewerConfigError(f"{label} must be a mapping")
    values: dict[str, Any] = {}
    command: object = None
    for key in _COMMAND_ALIASES:
        if key in item:
            command = item[key]
            break
    if command is None:
        raise ReviewerConfigError(f"{label} requires a command")
    entry_seat = item.get("seat", seat)
    if seat is not None and "seat" in item and item.get("seat") != seat:
        raise ReviewerConfigError(f"{label} seat does not match its mapping key")
    values["seat"] = _text(entry_seat, f"{label}.seat")
    values["principal"] = _text(item.get("principal"), f"{label}.principal")
    values["command"] = _normalize_command(command)
    values["adapter"] = _optional_text(item.get("adapter"), f"{label}.adapter")
    for dimension in INDEPENDENCE_DIMENSIONS:
        raw = item.get(dimension)
        if raw is None:
            for alias, target in _CLAIM_ALIASES.items():
                if target == dimension and alias in item:
                    raw = item[alias]
                    break
        values[dimension] = _optional_text(raw, f"{label}.{dimension}")
    return ReviewerSpec(**values)


def load_reviewers_config(path: str | Path) -> ReviewersConfig:
    """Load and validate the ``reviewers`` block from a YAML or JSON file."""

    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ReviewerConfigError(f"could not read reviewer config: {target}") from exc
    if not text.strip():
        raise ReviewerConfigError(f"reviewer config is empty: {target}")

    try:
        stripped = text.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                data = json.loads(text)
            except ValueError:
                data = consumer_config.parse_yaml(text)
        elif _find_reviewers_header(text) is not None:
            data = consumer_config.parse_yaml(_extract_reviewers_block(text))
        else:
            data = consumer_config.parse_yaml(text)
    except consumer_config.ConsumerConfigError as exc:
        raise ReviewerConfigError(str(exc)) from None
    return ReviewersConfig.from_mapping(data, source=str(target))


def _reviewers_header_indices(text: str) -> list[int]:
    indices: list[int] = []
    for index, raw in enumerate(text.splitlines()):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if len(raw) - len(raw.lstrip(" ")) != 0:
            continue
        stripped = raw.strip()
        if stripped == "reviewers:" or stripped.startswith("reviewers: "):
            indices.append(index)
    return indices


def _find_reviewers_header(text: str) -> int | None:
    indices = _reviewers_header_indices(text)
    if len(indices) > 1:
        raise ReviewerConfigError("duplicate reviewers section")
    return indices[0] if indices else None


def _extract_reviewers_block(text: str) -> str:
    lines = text.splitlines()
    start = _find_reviewers_header(text)
    if start is None:
        raise ReviewerConfigError("configuration has no reviewers section")
    header = lines[start].strip()
    rest = header[len("reviewers:"):].strip()
    if rest.startswith("#"):
        rest = ""
    block: list[str] = []
    for raw in lines[start + 1:]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            block.append(raw)
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0 and not raw.lstrip().startswith("-"):
            break
        block.append(raw)
    header_line = "reviewers: " + rest if rest else "reviewers:"
    return header_line + "\n" + "\n".join(block)


QUORUM_SPEC_SCHEMA = "change-harness/quorum-spec/admission/schemas"

RISK_FLOORS = MappingProxyType(
    {
        "R1": 1,
        "R2": 2,
        "R3": 2,
        "C0": 3,
    }
)
ROOT_REQUIRED_RISKS = frozenset({"R3", "C0"})
_RISK_ORDER = ("R1", "R2", "R3", "C0")
_INDEPENDENCE_FIELDS = (
    "require_distinct_vendor",
    "require_distinct_model_family",
    "require_distinct_framework",
    "require_distinct_context",
)
_INDEPENDENCE_KEYS = (
    "distinct_vendor",
    "distinct_model_family",
    "distinct_framework",
    "distinct_context",
)
_SECRET_PATTERN = re.compile(
    r"(?i)(-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"glpat-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,})"
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
)


class QuorumSpecError(ValueError):
    """The quorum schedule is missing, malformed, or weakens a risk floor."""


def _quorum_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise QuorumSpecError(f"{name} must be a non-empty string")
    text = value.strip()
    if _SECRET_PATTERN.search(text):
        raise QuorumSpecError(f"{name} must not contain secret material")
    return text


@dataclass(frozen=True)
class SeatIdentity:
    """The reviewer identity claims a connector binds into its attestation."""

    principal: str
    vendor: str
    model_family: str
    framework: str
    context: str

    def __post_init__(self) -> None:
        for name in ("principal", "vendor", "model_family", "framework", "context"):
            object.__setattr__(self, name, _quorum_text(getattr(self, name), name))


def _quorum_integer(value: object, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise QuorumSpecError(f"{name} must be an integer >= {minimum}")
    return value


def _quorum_boolean(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise QuorumSpecError(f"{name} must be a boolean")
    return value


def _quorum_risk(value: object) -> str:
    risk = _quorum_text(value, "risk").upper()
    if risk not in RISK_FLOORS:
        raise QuorumSpecError(f"unknown quorum risk: {risk!r}")
    return risk


def _quorum_names(value: object, name: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise QuorumSpecError(f"{name} must be a list of seat names")
    names = tuple(_quorum_text(item, name) for item in value)
    if len(set(names)) != len(names):
        raise QuorumSpecError(f"{name} must be unique")
    return names


def _quorum_mapping(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise QuorumSpecError(f"{name} must be an object")
    return dict(value)


@dataclass(frozen=True)
class SeatSpec:
    """One declared reviewer seat and the connector that supplies it."""

    name: str
    connector: str
    identity: SeatIdentity

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", _quorum_text(self.name, "seat.name"))
        object.__setattr__(self, "connector", _quorum_text(self.connector, "seat.connector"))
        if not isinstance(self.identity, SeatIdentity):
            raise QuorumSpecError("seat.identity must be a SeatIdentity")


@dataclass(frozen=True)
class RuleSpec:
    """The declared quorum rule for one risk class."""

    risk: str
    required_seats: int
    required_seat_names: tuple[str, ...] = ()
    require_distinct_vendor: bool = True
    require_distinct_model_family: bool = True
    require_distinct_framework: bool = True
    require_distinct_context: bool = True
    of: int | None = None
    root_required: bool | None = None

    def __post_init__(self) -> None:
        risk = _quorum_risk(self.risk)
        object.__setattr__(self, "risk", risk)
        required_seats = _quorum_integer(
            self.required_seats, "rule.required_seats", minimum=1
        )
        object.__setattr__(self, "required_seats", required_seats)
        names = _quorum_names(self.required_seat_names, "rule.required_seat_names")
        object.__setattr__(self, "required_seat_names", names)
        floor = RISK_FLOORS[risk]
        if required_seats < floor:
            raise QuorumSpecError(
                f"{risk} requires at least {floor} seats; "
                f"the schedule declares {required_seats}"
            )
        if self.of is not None:
            of = _quorum_integer(self.of, "rule.of", minimum=1)
            if of < required_seats:
                raise QuorumSpecError("rule.of must be at least rule.required_seats")
            object.__setattr__(self, "of", of)
        for name in _INDEPENDENCE_FIELDS:
            object.__setattr__(
                self, name, _quorum_boolean(getattr(self, name), f"rule.{name}")
            )
        root_required = (
            risk in ROOT_REQUIRED_RISKS
            if self.root_required is None
            else _quorum_boolean(self.root_required, "rule.root_required")
        )
        if root_required != (risk in ROOT_REQUIRED_RISKS):
            raise QuorumSpecError(
                f"{risk} root_required must be "
                f"{str(risk in ROOT_REQUIRED_RISKS).lower()}"
            )
        object.__setattr__(self, "root_required", root_required)

    def quorum_policy(self, declared_seats: int | None = None) -> QuorumPolicy:
        required = max(self.required_seats, len(self.required_seat_names))
        if declared_seats is not None:
            required = max(required, RISK_FLOORS[self.risk])
        return QuorumPolicy(
            required_seats=required,
            require_distinct_vendor=self.require_distinct_vendor,
            require_distinct_model_family=self.require_distinct_model_family,
            require_distinct_framework=self.require_distinct_framework,
            require_distinct_context=self.require_distinct_context,
            required_seat_names=self.required_seat_names,
        )


@dataclass(frozen=True)
class QuorumSpec:
    """A declared reviewer seat set and its risk-to-quorum schedule."""

    seats: tuple[SeatSpec, ...]
    rules: Mapping[str, RuleSpec]

    def __post_init__(self) -> None:
        seats = tuple(self.seats)
        if not seats:
            raise QuorumSpecError("quorum spec requires at least one seat")
        if not all(isinstance(seat, SeatSpec) for seat in seats):
            raise QuorumSpecError("seats must contain SeatSpec entries")
        names = [seat.name for seat in seats]
        if len(set(names)) != len(names):
            raise QuorumSpecError("quorum spec contains a duplicate seat name")
        principals = [seat.identity.principal for seat in seats]
        if len(set(principals)) != len(principals):
            raise QuorumSpecError("quorum spec contains a duplicate principal")
        object.__setattr__(self, "seats", seats)

        raw_rules = _quorum_mapping(self.rules, "rules")
        rules: dict[str, RuleSpec] = {}
        for key, rule in raw_rules.items():
            risk = _quorum_risk(key)
            if risk in rules:
                raise QuorumSpecError(f"duplicate quorum rule for {risk}")
            if not isinstance(rule, RuleSpec):
                raise QuorumSpecError("rules must contain RuleSpec entries")
            if rule.risk != risk:
                raise QuorumSpecError(f"rule risk {rule.risk} does not match key {risk}")
            rules[risk] = rule
        if not rules:
            raise QuorumSpecError("quorum spec requires at least one rule")
        object.__setattr__(self, "rules", MappingProxyType(rules))
        self.validate()

    @property
    def seat_names(self) -> tuple[str, ...]:
        return tuple(seat.name for seat in self.seats)

    def seat(self, name: str) -> SeatSpec:
        key = _quorum_text(name, "seat name")
        for seat in self.seats:
            if seat.name == key:
                return seat
        raise QuorumSpecError(f"unknown seat: {key}")

    def floor_for(self, risk: str) -> int:
        return RISK_FLOORS[_quorum_risk(risk)]

    def root_required(self, risk: str) -> bool:
        return _quorum_risk(risk) in ROOT_REQUIRED_RISKS

    def to_quorum_policy(self, risk: str) -> QuorumPolicy:
        """Return the existing quorum policy for ``risk`` at or above its floor."""

        normalised = _quorum_risk(risk)
        floor = RISK_FLOORS[normalised]
        rule = self.rules.get(normalised)
        if rule is None:
            return QuorumPolicy(
                required_seats=floor,
                require_distinct_vendor=True,
                require_distinct_model_family=True,
                require_distinct_framework=True,
                require_distinct_context=True,
            )
        required = max(floor, rule.required_seats, len(rule.required_seat_names))
        return QuorumPolicy(
            required_seats=required,
            require_distinct_vendor=rule.require_distinct_vendor,
            require_distinct_model_family=rule.require_distinct_model_family,
            require_distinct_framework=rule.require_distinct_framework,
            require_distinct_context=rule.require_distinct_context,
            required_seat_names=rule.required_seat_names,
        )

    def validate(self) -> None:
        names = set(self.seat_names)
        for risk in _RISK_ORDER:
            rule = self.rules.get(risk)
            if rule is None:
                continue
            for name in rule.required_seat_names:
                if name not in names:
                    raise QuorumSpecError(
                        f"{risk} requires unknown seat name: {name}"
                    )
            effective = max(
                RISK_FLOORS[risk],
                rule.required_seats,
                len(rule.required_seat_names),
            )
            if effective > len(self.seats):
                raise QuorumSpecError(
                    f"{risk} requires {effective} seats but the spec declares "
                    f"{len(self.seats)}"
                )
            if rule.of is not None and rule.of > len(self.seats):
                raise QuorumSpecError(
                    f"{risk} of={rule.of} exceeds the {len(self.seats)} declared seats"
                )


def _parse_seat(raw: object, index: int) -> SeatSpec:
    document = _quorum_mapping(raw, f"seats[{index}]")
    unknown = set(document) - {"name", "connector", "identity"}
    if unknown:
        raise QuorumSpecError(
            f"seats[{index}] has unknown fields: " + ", ".join(sorted(unknown))
        )
    identity = _quorum_mapping(document.get("identity"), f"seats[{index}].identity")
    unknown_identity = set(identity) - {
        "principal",
        "vendor",
        "model_family",
        "framework",
        "context",
    }
    if unknown_identity:
        raise QuorumSpecError(
            f"seats[{index}].identity has unknown fields: "
            + ", ".join(sorted(unknown_identity))
        )
    try:
        identity_object = SeatIdentity(**identity)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise QuorumSpecError(
            f"seats[{index}].identity is invalid: {exc}"
        ) from exc
    return SeatSpec(
        name=document.get("name"),  # type: ignore[arg-type]
        connector=document.get("connector"),  # type: ignore[arg-type]
        identity=identity_object,
    )


def _parse_rule(risk: str, raw: object) -> RuleSpec:
    document = _quorum_mapping(raw, f"rules.{risk}")
    unknown = set(document) - {
        "required_seats",
        "required_seat_names",
        "independence",
        "of",
        "root_required",
    }
    if unknown:
        raise QuorumSpecError(
            f"rules.{risk} has unknown fields: " + ", ".join(sorted(unknown))
        )
    if "required_seats" not in document:
        raise QuorumSpecError(f"rules.{risk}.required_seats is required")
    independence = _quorum_mapping(
        document.get("independence", {}), f"rules.{risk}.independence"
    )
    unknown_independence = set(independence) - set(_INDEPENDENCE_KEYS)
    if unknown_independence:
        raise QuorumSpecError(
            f"rules.{risk}.independence has unknown fields: "
            + ", ".join(sorted(unknown_independence))
        )
    flags = {
        name: independence.get(name, True) for name in _INDEPENDENCE_KEYS
    }
    return RuleSpec(
        risk=risk,
        required_seats=document["required_seats"],  # type: ignore[arg-type]
        required_seat_names=document.get("required_seat_names", ()),  # type: ignore[arg-type]
        require_distinct_vendor=flags["distinct_vendor"],  # type: ignore[arg-type]
        require_distinct_model_family=flags["distinct_model_family"],  # type: ignore[arg-type]
        require_distinct_framework=flags["distinct_framework"],  # type: ignore[arg-type]
        require_distinct_context=flags["distinct_context"],  # type: ignore[arg-type]
        of=document.get("of"),  # type: ignore[arg-type]
        root_required=document.get("root_required"),  # type: ignore[arg-type]
    )


def parse_quorum_spec(document: object) -> QuorumSpec:
    """Parse and validate a quorum-spec JSON object."""

    payload = _quorum_mapping(document, "quorum spec")
    unknown = set(payload) - {"schema", "seats", "rules"}
    if unknown:
        raise QuorumSpecError(
            "quorum spec has unknown fields: " + ", ".join(sorted(unknown))
        )
    if payload.get("schema") != QUORUM_SPEC_SCHEMA:
        raise QuorumSpecError("unexpected quorum spec schema")
    raw_seats = payload.get("seats")
    if not isinstance(raw_seats, list) or not raw_seats:
        raise QuorumSpecError("quorum spec requires a non-empty seats list")
    seats = tuple(
        _parse_seat(raw, index) for index, raw in enumerate(raw_seats)
    )
    raw_rules = _quorum_mapping(payload.get("rules"), "rules")
    rules: dict[str, RuleSpec] = {}
    for key, raw in raw_rules.items():
        risk = _quorum_risk(key)
        if risk in rules:
            raise QuorumSpecError(f"duplicate quorum rule for {risk}")
        rules[risk] = _parse_rule(risk, raw)
    return QuorumSpec(seats, MappingProxyType(rules))


def load_quorum_spec(path: Path | str) -> QuorumSpec:
    """Load a quorum-spec JSON document from ``path``."""

    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise QuorumSpecError(f"cannot read quorum spec: {target}") from exc
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise QuorumSpecError(f"quorum spec is not valid JSON: {target}") from exc
    return parse_quorum_spec(document)


Reviewer = ReviewerSpec
ReviewerConfig = ReviewersConfig
load_reviewer_config = load_reviewers_config


__all__ = [
    "INDEPENDENCE_DIMENSIONS",
    "KILO_API_KEY_RUNTIME_ENV",
    "KILO_API_KEY_SECRET",
    "PROVIDER_KILO_CLOUD",
    "PROVIDER_LOCAL_AGENT",
    "PROVIDER_RUNTIME_ENV_NAMES",
    "PROVIDER_WORKBUDDY_CODE_CLI",
    "PROVIDER_WORKBUDDY_MANAGED_AGENT",
    "QUORUM_SPEC_SCHEMA",
    "RISK_FLOORS",
    "ROOT_REQUIRED_RISKS",
    "QuorumSpec",
    "QuorumSpecError",
    "RuleSpec",
    "SeatIdentity",
    "SeatSpec",
    "load_quorum_spec",
    "parse_quorum_spec",
    "Reviewer",
    "ReviewerConfig",
    "ReviewerConfigError",
    "ReviewersConfig",
    "ReviewerSpec",
    "RUNNER_LOCATION_GITHUB_ACTIONS",
    "RUNNER_LOCATION_LOCAL",
    "ReviewerProviderError",
    "ReviewerProviderPreset",
    "WORKBUDDY_API_KEY_RUNTIME_ENV",
    "WORKBUDDY_API_KEY_SECRET",
    "analyze_reviewer_seats",
    "get_provider",
    "load_reviewer_config",
    "load_reviewers_config",
    "normalize_seat_provider_config",
    "provider_presets",
    "public_provider_presets",
]
