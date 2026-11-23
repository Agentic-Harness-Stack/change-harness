"""Provider-neutral role routing for change review."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

_INDEPENDENCE_FIELDS = ("vendor", "model_family", "framework", "context")
_FIXED_ZERO_REVIEW_RISKS = frozenset({"R0", "C0"})


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _items(value: object, name: str) -> tuple[object, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Iterable):
        raise ValueError(f"{name} must be an iterable")
    return tuple(value)


def _texts(value: object, name: str) -> tuple[str, ...]:
    return tuple(_text(item, name) for item in _items(value, name))


def _normalize_risk(risk: object) -> str:
    if not isinstance(risk, str):
        raise ValueError("risk must be a string")
    normalized = risk.strip().upper()
    if normalized not in _RISK_PROFILES:
        raise ValueError(f"unknown risk: {risk!r}")
    return normalized


@dataclass(frozen=True)
class Reviewer:
    """Reviewer identity and its independence dimensions."""

    principal: str
    vendor: str
    model_family: str
    framework: str
    context: str
    seats: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        for name in ("principal", "vendor", "model_family", "framework", "context"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        object.__setattr__(self, "seats", frozenset(_texts(self.seats, "seat")))


@dataclass(frozen=True)
class RolePlan:
    """Executable role assignment for one change."""

    risk: str
    required_reviewers: int
    selected_reviewers: tuple[Reviewer, ...]
    verifier_required: bool
    adjudicator_required: bool
    merger_required: bool
    root_required: bool
    feedback_target: str
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "risk", _normalize_risk(self.risk))
        if isinstance(self.required_reviewers, bool) or not isinstance(self.required_reviewers, int):
            raise ValueError("required_reviewers must be an integer")
        if self.required_reviewers < 0:
            raise ValueError("required_reviewers must be non-negative")
        selected = _items(self.selected_reviewers, "selected_reviewers")
        if not all(isinstance(reviewer, Reviewer) for reviewer in selected):
            raise ValueError("selected_reviewers must contain Reviewer instances")
        if len({reviewer.principal for reviewer in selected}) != len(selected):
            raise ValueError("selected_reviewers must have distinct principals")
        if len(selected) > self.required_reviewers:
            raise ValueError("selected_reviewers exceeds required_reviewers")
        for name in (
            "verifier_required",
            "adjudicator_required",
            "merger_required",
            "root_required",
        ):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a bool")
        object.__setattr__(self, "selected_reviewers", selected)
        object.__setattr__(self, "feedback_target", _text(self.feedback_target, "feedback_target"))
        object.__setattr__(self, "reasons", _texts(self.reasons, "reason"))


@dataclass(frozen=True)
class _RiskProfile:
    reviewers: int
    verifier: bool
    adjudicator: bool
    merger: bool
    root: bool
    reasons: tuple[str, ...]


_RISK_PROFILES = {
    "R0": _RiskProfile(
        0,
        True,
        True,
        True,
        False,
        (
            "R0 requires 0 reviewers.",
            "verifier, adjudicator, and merger are required.",
        ),
    ),
    "R1": _RiskProfile(
        1,
        True,
        True,
        True,
        False,
        (
            "R1 requires 1 independent reviewer.",
            "verifier, adjudicator, and merger are required.",
        ),
    ),
    "R2": _RiskProfile(
        2,
        True,
        True,
        True,
        False,
        (
            "R2 requires 2 independent reviewers.",
            "verifier, adjudicator, and merger are required.",
        ),
    ),
    "R3": _RiskProfile(
        2,
        True,
        True,
        True,
        True,
        (
            "R3 requires 2 independent reviewers.",
            "verifier, adjudicator, and merger are required.",
            "root authority or a signed standing grant is required before merge.",
        ),
    ),
    "C0": _RiskProfile(
        0,
        False,
        False,
        False,
        True,
        (
            "C0 requires 0 reviewers.",
            "root approval is required.",
            "C0 does not auto-merge.",
        ),
    ),
}


def _reviewer_count(value: int | None, risk: str, minimum: int) -> int:
    if value is None:
        return minimum
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("required_reviewers must be an integer")
    if value < 0:
        raise ValueError("required_reviewers must be non-negative")
    if risk in _FIXED_ZERO_REVIEW_RISKS and value != 0:
        raise ValueError(f"{risk} requires 0 reviewers")
    return max(minimum, value)


def _independence_conflict(
    candidate: Reviewer,
    selected: list[Reviewer],
) -> tuple[str, Reviewer] | None:
    for other in selected:
        for dimension in _INDEPENDENCE_FIELDS:
            if getattr(candidate, dimension) == getattr(other, dimension):
                return dimension, other
    return None


def route_change(
    risk: str,
    *,
    author: str,
    fixers: Iterable[str] = (),
    available_reviewers: Iterable[Reviewer],
    required_reviewers: int | None = None,
) -> RolePlan:
    """Select reviewers and required roles for a change risk class.

    Reviewer seats are informational metadata and do not affect routing.
    ``required_reviewers`` may raise the risk minimum but never lower it.
    """

    normalized_risk = _normalize_risk(risk)
    profile = _RISK_PROFILES[normalized_risk]
    author_principal = _text(author, "author")
    fixer_principals = frozenset(_text(fixer, "fixer") for fixer in _items(fixers, "fixers"))
    candidates = _items(available_reviewers, "available_reviewers")

    seen: set[str] = set()
    reviewers: list[Reviewer] = []
    for candidate in candidates:
        if not isinstance(candidate, Reviewer):
            raise ValueError("available_reviewers must contain Reviewer instances")
        if candidate.principal in seen:
            raise ValueError(f"duplicate reviewer principal: {candidate.principal}")
        seen.add(candidate.principal)
        reviewers.append(candidate)

    required = _reviewer_count(required_reviewers, normalized_risk, profile.reviewers)
    reasons = list(profile.reasons)
    selected: list[Reviewer] = []

    for candidate in sorted(reviewers, key=lambda reviewer: reviewer.principal):
        if len(selected) == required:
            break
        if candidate.principal == author_principal:
            reasons.append(f"excluded reviewer {candidate.principal}: author.")
            continue
        if candidate.principal in fixer_principals:
            reasons.append(f"excluded reviewer {candidate.principal}: fixer.")
            continue
        conflict = _independence_conflict(candidate, selected)
        if conflict is not None:
            dimension, other = conflict
            reasons.append(
                f"skipped reviewer {candidate.principal}: same {dimension} as {other.principal}."
            )
            continue
        selected.append(candidate)

    if len(selected) < required:
        missing = required - len(selected)
        reasons.append(
            f"reviewer shortfall: required {required}, selected {len(selected)}, missing {missing}."
        )

    return RolePlan(
        risk=normalized_risk,
        required_reviewers=required,
        selected_reviewers=tuple(selected),
        verifier_required=profile.verifier,
        adjudicator_required=profile.adjudicator,
        merger_required=profile.merger,
        root_required=profile.root,
        feedback_target=author_principal,
        reasons=tuple(reasons),
    )


__all__ = ["Reviewer", "RolePlan", "route_change"]