"""Reviewer quorum and independence policy.

The policy is data, not a hard-coded assumption.  It supports a dual (two-seat)
or triple (three-seat) assurance shape: R2 needs at least two independent seats,
R3 keeps its 2-of-3 floor, and C0 remains 3-of-3 with root.  An explicit
``assurance`` field is optional; when present it must agree with
``allowed_seats``.  A deployment may explicitly waive an independence dimension
when it accepts the weaker assurance.  The gate still fails closed: an unknown
risk, a disallowed seat, a C0 rule that cannot be met by the configured seats,
or an invalid policy is an error, never a pass.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..verification.attestation import Attestation, QuorumPolicy

SCHEMA = "change-harness/review-policy/v0.1"
ASSURANCE_LEVELS = ("dual", "triple")
ASSURANCE_SEAT_COUNTS = {"dual": 2, "triple": 3}
DIMENSIONS = (
    "vendor",
    "model_family",
    "framework",
    "context",
)
_FLAG_NAMES = {
    "vendor": "require_distinct_vendor",
    "model_family": "require_distinct_model_family",
    "framework": "require_distinct_framework",
    "context": "require_distinct_context",
}


class ReviewPolicyError(ValueError):
    """The policy is malformed or does not cover the requested risk."""


@dataclass(frozen=True)
class ReviewRule:
    risk: str
    required: int
    of: int
    require_distinct_vendor: bool = True
    require_distinct_model_family: bool = True
    require_distinct_framework: bool = True
    require_distinct_context: bool = True
    allowed_seats: tuple[str, ...] = ()
    root_required: bool = False
    waivers: tuple[str, ...] = ()

    def quorum_policy(self) -> QuorumPolicy:
        return QuorumPolicy(
            required_seats=self.required,
            require_distinct_vendor=self.require_distinct_vendor,
            require_distinct_model_family=self.require_distinct_model_family,
            require_distinct_framework=self.require_distinct_framework,
            require_distinct_context=self.require_distinct_context,
        )


@dataclass(frozen=True)
class ReviewPolicy:
    rules: Mapping[str, ReviewRule]
    allowed_seats: tuple[str, ...] = ()
    assurance: str | None = None

    def rule_for(self, risk: str) -> ReviewRule:
        rule = self.rules.get(risk.upper())
        if rule is None:
            raise ReviewPolicyError(f"no review rule for risk {risk!r}")
        return rule

    def validate_seats(self, seats: Iterable[str]) -> None:
        if not self.allowed_seats:
            return
        allowed = set(self.allowed_seats)
        for seat in seats:
            if seat not in allowed:
                raise ReviewPolicyError(f"seat {seat!r} is not allowed by the review policy")

    def filter_attestations(
        self, attestations: Iterable[Attestation]
    ) -> tuple[Attestation, ...]:
        items = tuple(attestations)
        self.validate_seats(item.seat for item in items)
        if self.allowed_seats and len(set(self.allowed_seats)) > 0:
            seen = {item.seat for item in items}
            if len(seen) > len(set(self.allowed_seats)):
                raise ReviewPolicyError("more reviewer seats than the policy allows")
        return items


def _bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ReviewPolicyError(f"{name} must be a boolean")
    return value


def _positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ReviewPolicyError(f"{name} must be a positive integer")
    return value


def _enforce_floor(rule: ReviewRule) -> None:
    """Refuse a loaded policy that weakens the R2/R3/C0 minimums.

    Loading is the boundary every admission path crosses; enforcing the floors
    only in the provisioning builder would let an edited policy file lower the
    quorum without any test noticing.
    """

    if rule.risk == "C0":
        if (
            rule.required < 3
            or rule.of < 3
            or rule.required != rule.of
            or not rule.root_required
        ):
            raise ReviewPolicyError(
                "C0 requires at least 3-of-3 with root; loaded policies may "
                "raise but not weaken the C0 quorum"
            )
        if rule.waivers:
            raise ReviewPolicyError("C0 does not accept independence waivers")
    elif rule.risk == "R3":
        if rule.required < 2 or rule.of < 3:
            raise ReviewPolicyError(
                "R3 requires at least 2-of-3; loaded policies may raise but "
                "not weaken the three-seat quorum"
            )
    elif rule.risk == "R2":
        if rule.required < 2:
            raise ReviewPolicyError("R2 requires at least two reviewers")


def parse_policy(document: Mapping[str, Any]) -> ReviewPolicy:
    if document.get("schema") != SCHEMA:
        raise ReviewPolicyError(f"schema must be {SCHEMA}")
    raw_rules = document.get("rules")
    if not isinstance(raw_rules, Mapping) or not raw_rules:
        raise ReviewPolicyError("rules must be a non-empty mapping")
    allowed_value = document.get("allowed_seats", [])
    if not isinstance(allowed_value, list) or not all(
        isinstance(item, str) and item.strip() for item in allowed_value
    ):
        raise ReviewPolicyError("allowed_seats must be a list of names")
    allowed_seats = tuple(item.strip() for item in allowed_value)
    if not allowed_seats:
        raise ReviewPolicyError("allowed_seats must not be empty")
    if len(set(allowed_seats)) != len(allowed_seats):
        raise ReviewPolicyError("allowed_seats must be unique")
    raw_assurance = document.get("assurance")
    assurance: str | None = None
    if raw_assurance is not None:
        if not isinstance(raw_assurance, str) or (
            raw_assurance.strip().lower() not in ASSURANCE_SEAT_COUNTS
        ):
            raise ReviewPolicyError("assurance must be one of dual, triple")
        assurance = raw_assurance.strip().lower()
        expected = ASSURANCE_SEAT_COUNTS[assurance]
        if len(allowed_seats) != expected:
            raise ReviewPolicyError(
                f"assurance {assurance} requires exactly {expected} allowed_seats"
            )

    rules: dict[str, ReviewRule] = {}
    for raw_risk, raw_rule in raw_rules.items():
        if not isinstance(raw_risk, str) or not raw_risk.strip():
            raise ReviewPolicyError("risk names must be non-empty strings")
        risk = raw_risk.upper()
        if not isinstance(raw_rule, Mapping):
            raise ReviewPolicyError(f"rule {risk} must be a mapping")
        required = _positive_int(raw_rule.get("required"), f"{risk}.required")
        of = _positive_int(raw_rule.get("of"), f"{risk}.of")
        if required > of:
            raise ReviewPolicyError(f"{risk}.required cannot exceed of")
        if allowed_seats and of > len(allowed_seats):
            raise ReviewPolicyError(f"{risk}.of exceeds allowed_seats")
        waiver_value = raw_rule.get("waivers", [])
        if not isinstance(waiver_value, list) or not all(
            isinstance(item, str) for item in waiver_value
        ):
            raise ReviewPolicyError(f"{risk}.waivers must be a list")
        waivers = tuple(item.strip().lower() for item in waiver_value)
        unknown = [item for item in waivers if item not in DIMENSIONS]
        if unknown:
            raise ReviewPolicyError(f"{risk}.waivers contains unknown dimensions")
        flags = {name: True for name in DIMENSIONS}
        for dimension in waivers:
            flags[dimension] = False
        for dimension, flag_name in _FLAG_NAMES.items():
            if flag_name in raw_rule:
                flags[dimension] = _bool(raw_rule[flag_name], f"{risk}.{flag_name}")
        rules[risk] = ReviewRule(
            risk=risk,
            required=required,
            of=of,
            require_distinct_vendor=flags["vendor"],
            require_distinct_model_family=flags["model_family"],
            require_distinct_framework=flags["framework"],
            require_distinct_context=flags["context"],
            allowed_seats=allowed_seats,
            root_required=_bool(raw_rule.get("root", False), f"{risk}.root"),
            waivers=waivers,
        )
    for rule in rules.values():
        _enforce_floor(rule)
    if assurance == "dual":
        unsupported = sorted(risk for risk in rules if risk in {"R3", "C0"})
        if unsupported:
            raise ReviewPolicyError(
                "dual assurance cannot declare R3 or C0 rules; "
                "those require the triple 3-seat assurance"
            )
    return ReviewPolicy(
        rules=rules,
        allowed_seats=allowed_seats,
        assurance=assurance,
    )


def load_policy(path: Path | str) -> ReviewPolicy:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ReviewPolicyError(f"cannot read review policy: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ReviewPolicyError(f"review policy is not valid JSON: {path}") from exc
    if not isinstance(document, dict):
        raise ReviewPolicyError("review policy must be a JSON object")
    return parse_policy(document)
