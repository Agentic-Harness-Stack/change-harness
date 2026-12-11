"""Declared reviewer quorum schedule and loader.

The schedule is target data, not a live enforcement switch. It produces the
existing :class:`change_harness.verification.attestation.QuorumPolicy` so the
current verifier can consume it unchanged. The loader refuses any declared rule
below the existing risk floor; a schedule may raise a requirement but never
lower it.

``C0`` is carried here as target C0-scoped data: root approval plus three
reviewer seats. The current routed ``C0`` path remains per-change root approval
with zero reviewers, and nothing in this module wires the target floor into
that path.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from ..verification.attestation import QuorumPolicy
from .connector import SeatIdentity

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


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise QuorumSpecError(f"{name} must be a non-empty string")
    text = value.strip()
    if _SECRET_PATTERN.search(text):
        raise QuorumSpecError(f"{name} must not contain secret material")
    return text


def _integer(value: object, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise QuorumSpecError(f"{name} must be an integer >= {minimum}")
    return value


def _boolean(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise QuorumSpecError(f"{name} must be a boolean")
    return value


def _normalise_risk(value: object) -> str:
    risk = _text(value, "risk").upper()
    if risk not in RISK_FLOORS:
        raise QuorumSpecError(f"unknown quorum risk: {risk!r}")
    return risk


def _names(value: object, name: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise QuorumSpecError(f"{name} must be a list of seat names")
    names = tuple(_text(item, name) for item in value)
    if len(set(names)) != len(names):
        raise QuorumSpecError(f"{name} must be unique")
    return names


def _mapping(value: object, name: str) -> dict[str, object]:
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
        object.__setattr__(self, "name", _text(self.name, "seat.name"))
        object.__setattr__(self, "connector", _text(self.connector, "seat.connector"))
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
        risk = _normalise_risk(self.risk)
        object.__setattr__(self, "risk", risk)
        required_seats = _integer(
            self.required_seats, "rule.required_seats", minimum=1
        )
        object.__setattr__(self, "required_seats", required_seats)
        names = _names(self.required_seat_names, "rule.required_seat_names")
        object.__setattr__(self, "required_seat_names", names)
        floor = RISK_FLOORS[risk]
        if required_seats < floor:
            raise QuorumSpecError(
                f"{risk} requires at least {floor} seats; "
                f"the schedule declares {required_seats}"
            )
        if self.of is not None:
            of = _integer(self.of, "rule.of", minimum=1)
            if of < required_seats:
                raise QuorumSpecError("rule.of must be at least rule.required_seats")
            object.__setattr__(self, "of", of)
        for name in _INDEPENDENCE_FIELDS:
            object.__setattr__(
                self, name, _boolean(getattr(self, name), f"rule.{name}")
            )
        root_required = (
            risk in ROOT_REQUIRED_RISKS
            if self.root_required is None
            else _boolean(self.root_required, "rule.root_required")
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

        raw_rules = _mapping(self.rules, "rules")
        rules: dict[str, RuleSpec] = {}
        for key, rule in raw_rules.items():
            risk = _normalise_risk(key)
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
        key = _text(name, "seat name")
        for seat in self.seats:
            if seat.name == key:
                return seat
        raise QuorumSpecError(f"unknown seat: {key}")

    def floor_for(self, risk: str) -> int:
        return RISK_FLOORS[_normalise_risk(risk)]

    def root_required(self, risk: str) -> bool:
        return _normalise_risk(risk) in ROOT_REQUIRED_RISKS

    def to_quorum_policy(self, risk: str) -> QuorumPolicy:
        """Return the existing quorum policy for ``risk`` at or above its floor."""

        normalised = _normalise_risk(risk)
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
    document = _mapping(raw, f"seats[{index}]")
    unknown = set(document) - {"name", "connector", "identity"}
    if unknown:
        raise QuorumSpecError(
            f"seats[{index}] has unknown fields: " + ", ".join(sorted(unknown))
        )
    identity = _mapping(document.get("identity"), f"seats[{index}].identity")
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
    document = _mapping(raw, f"rules.{risk}")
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
    independence = _mapping(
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

    payload = _mapping(document, "quorum spec")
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
    raw_rules = _mapping(payload.get("rules"), "rules")
    rules: dict[str, RuleSpec] = {}
    for key, raw in raw_rules.items():
        risk = _normalise_risk(key)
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


__all__ = [
    "QUORUM_SPEC_SCHEMA",
    "RISK_FLOORS",
    "ROOT_REQUIRED_RISKS",
    "QuorumSpec",
    "QuorumSpecError",
    "RuleSpec",
    "SeatSpec",
    "load_quorum_spec",
    "parse_quorum_spec",
]
