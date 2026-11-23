"""Provider-neutral attestation and executable quorum verification.

The module defines the identity and independence requirements for agent
attestations as data, and verifies them deterministically. Signature trust is
an injected port: callers must supply a verifier that performs real
verification. This module does not implement cryptography.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

APPROVE = "APPROVE"
REJECT = "REJECT"
VERDICTS = frozenset({APPROVE, REJECT})

REASON_INVALID_ATTESTATION = "INVALID_ATTESTATION"
REASON_INVALID_SIGNATURE = "INVALID_SIGNATURE"
REASON_SUBJECT_MISMATCH = "SUBJECT_MISMATCH"
REASON_NOT_YET_VALID = "NOT_YET_VALID"
REASON_EXPIRED = "EXPIRED"
REASON_AUTHOR_SELF_ATTESTATION = "AUTHOR_SELF_ATTESTATION"
REASON_FIXER_SELF_ATTESTATION = "FIXER_SELF_ATTESTATION"
REASON_NOT_APPROVE = "NOT_APPROVE"
REASON_DUPLICATE_PRINCIPAL_SEAT = "DUPLICATE_PRINCIPAL_SEAT"
REASON_DUPLICATE_PRINCIPAL = "DUPLICATE_PRINCIPAL"
REASON_DUPLICATE_VENDOR = "DUPLICATE_VENDOR"
REASON_DUPLICATE_MODEL_FAMILY = "DUPLICATE_MODEL_FAMILY"
REASON_DUPLICATE_FRAMEWORK = "DUPLICATE_FRAMEWORK"
REASON_DUPLICATE_CONTEXT = "DUPLICATE_CONTEXT"

_SHA_PATTERN = re.compile(r"[0-9a-fA-F]{40}")

_AUTHORITY_FIELDS = (
    "attestation_id",
    "change_id",
    "repo",
    "base_sha",
    "head_sha",
    "seat",
    "principal",
    "vendor",
    "model_family",
    "framework",
    "context",
    "verdict",
    "issued_at",
    "expires_at",
    "signature",
)


def _require_text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _require_sha(value: object, name: str) -> None:
    if not isinstance(value, str) or not _SHA_PATTERN.fullmatch(value):
        raise ValueError(f"{name} must be a 40-character hexadecimal SHA")


def _parse_utc(value: str, name: str) -> datetime:
    _require_text(value, name)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{name} must include a timezone offset")
    return parsed.astimezone(UTC)


def _coerce_now(value: datetime | str) -> datetime:
    if isinstance(value, str):
        return _parse_utc(value, "now")
    if not isinstance(value, datetime):
        raise ValueError("now must be a datetime or an ISO-8601 string")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return value.astimezone(UTC)


@dataclass(frozen=True)
class Attestation:
    """A signed claim by one agent principal occupying one seat."""

    attestation_id: str
    change_id: str
    repo: str
    base_sha: str
    head_sha: str
    seat: str
    principal: str
    vendor: str
    model_family: str
    framework: str
    context: str
    verdict: str
    issued_at: str
    expires_at: str
    signature: str

    def __post_init__(self) -> None:
        for name in (
            "attestation_id",
            "change_id",
            "repo",
            "seat",
            "principal",
            "vendor",
            "model_family",
            "framework",
            "context",
            "signature",
        ):
            _require_text(getattr(self, name), name)
        _require_sha(self.base_sha, "base_sha")
        _require_sha(self.head_sha, "head_sha")
        if self.verdict not in VERDICTS:
            raise ValueError("verdict must be APPROVE or REJECT")
        _parse_utc(self.issued_at, "issued_at")
        _parse_utc(self.expires_at, "expires_at")


@dataclass(frozen=True)
class QuorumPolicy:
    """Required seats and the independence constraints for a quorum."""

    required_seats: int
    require_distinct_vendor: bool
    require_distinct_model_family: bool
    require_distinct_framework: bool
    require_distinct_context: bool
    author_principal: str
    fixer_principals: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            isinstance(self.required_seats, bool)
            or not isinstance(self.required_seats, int)
            or self.required_seats < 1
        ):
            raise ValueError("required_seats must be a positive integer")
        for name in (
            "require_distinct_vendor",
            "require_distinct_model_family",
            "require_distinct_framework",
            "require_distinct_context",
        ):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a boolean")
        _require_text(self.author_principal, "author_principal")
        if isinstance(self.fixer_principals, str):
            raise ValueError("fixer_principals must be an iterable of principals")
        fixers = tuple(self.fixer_principals)
        for fixer in fixers:
            _require_text(fixer, "fixer_principal")
        if len(set(fixers)) != len(fixers):
            raise ValueError("fixer_principals must be unique")
        object.__setattr__(self, "fixer_principals", fixers)


@dataclass(frozen=True)
class Rejection:
    """A deterministic reason an attestation did not count toward quorum."""

    attestation_id: str
    code: str
    detail: str


@dataclass(frozen=True)
class QuorumResult:
    """Deterministic outcome of quorum verification."""

    ok: bool
    accepted_principals: tuple[str, ...]
    accepted_attestations: tuple[Attestation, ...]
    rejections: tuple[Rejection, ...]
    required_seats: int
    missing_seats: int
    authority_set_hash: str


def _authority_set_hash(accepted: Sequence[Attestation]) -> str:
    records = [
        {name: getattr(attestation, name) for name in _AUTHORITY_FIELDS}
        for attestation in sorted(accepted, key=lambda item: item.attestation_id)
    ]
    payload = json.dumps(
        records,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _distinct_conflict(
    attestation: Attestation,
    accepted: Sequence[Attestation],
    policy: QuorumPolicy,
) -> tuple[str, str] | None:
    checks = (
        (
            policy.require_distinct_vendor,
            "vendor",
            REASON_DUPLICATE_VENDOR,
        ),
        (
            policy.require_distinct_model_family,
            "model_family",
            REASON_DUPLICATE_MODEL_FAMILY,
        ),
        (
            policy.require_distinct_framework,
            "framework",
            REASON_DUPLICATE_FRAMEWORK,
        ),
        (
            policy.require_distinct_context,
            "context",
            REASON_DUPLICATE_CONTEXT,
        ),
    )
    for required, field, code in checks:
        if not required:
            continue
        value = getattr(attestation, field)
        if any(getattr(other, field) == value for other in accepted):
            return code, field
    return None


def verify_quorum(
    attestations: Iterable[Attestation],
    policy: QuorumPolicy,
    *,
    change_id: str,
    repo: str,
    base_sha: str,
    head_sha: str,
    signature_verifier: Callable[[Attestation], bool],
    now: datetime | str,
) -> QuorumResult:
    """Verify that attestations form an independent approving quorum.

    ``signature_verifier`` is an injected trust port and must perform real
    signature verification. A candidate counts only when it returns ``True``.
    """

    if not isinstance(policy, QuorumPolicy):
        raise TypeError("policy must be a QuorumPolicy")
    if not callable(signature_verifier):
        raise TypeError("signature_verifier must be callable")
    _require_text(change_id, "change_id")
    _require_text(repo, "repo")
    _require_sha(base_sha, "base_sha")
    _require_sha(head_sha, "head_sha")
    current = _coerce_now(now)

    rejections: list[Rejection] = []
    candidates: list[Attestation] = []
    for item in attestations:
        if isinstance(item, Attestation):
            candidates.append(item)
        else:
            rejections.append(
                Rejection(
                    "<unknown>",
                    REASON_INVALID_ATTESTATION,
                    "candidate is not an Attestation",
                )
            )
    candidates.sort(key=lambda item: (item.seat, item.principal, item.attestation_id))

    accepted: list[Attestation] = []
    accepted_pairs: set[tuple[str, str]] = set()
    accepted_principals: dict[str, Attestation] = {}

    for attestation in candidates:
        try:
            signed = signature_verifier(attestation) is True
        except Exception:
            signed = False
        if not signed:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_INVALID_SIGNATURE,
                    "signature could not be verified",
                )
            )
            continue

        mismatches = [
            name
            for name, actual, expected in (
                ("change_id", attestation.change_id, change_id),
                ("repo", attestation.repo, repo),
                ("base_sha", attestation.base_sha, base_sha),
                ("head_sha", attestation.head_sha, head_sha),
            )
            if actual != expected
        ]
        if mismatches:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_SUBJECT_MISMATCH,
                    "subject mismatch: " + ", ".join(mismatches),
                )
            )
            continue

        issued_at = _parse_utc(attestation.issued_at, "issued_at")
        expires_at = _parse_utc(attestation.expires_at, "expires_at")
        if current < issued_at:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_NOT_YET_VALID,
                    "attestation is not yet valid",
                )
            )
            continue
        if current >= expires_at:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_EXPIRED,
                    "attestation is expired",
                )
            )
            continue

        if attestation.principal == policy.author_principal:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_AUTHOR_SELF_ATTESTATION,
                    "author cannot attest for their own change",
                )
            )
            continue
        if attestation.principal in policy.fixer_principals:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_FIXER_SELF_ATTESTATION,
                    "fixer cannot attest for a change they repaired",
                )
            )
            continue

        if attestation.verdict != APPROVE:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_NOT_APPROVE,
                    f"verdict is {attestation.verdict}, not {APPROVE}",
                )
            )
            continue

        pair = (attestation.principal, attestation.seat)
        if pair in accepted_pairs:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_DUPLICATE_PRINCIPAL_SEAT,
                    "principal already accepted for this seat",
                )
            )
            continue
        if attestation.principal in accepted_principals:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_DUPLICATE_PRINCIPAL,
                    "principal already counted toward quorum",
                )
            )
            continue

        conflict = _distinct_conflict(attestation, accepted, policy)
        if conflict is not None:
            code, field = conflict
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    code,
                    f"{field} duplicates an accepted attestation",
                )
            )
            continue

        accepted.append(attestation)
        accepted_pairs.add(pair)
        accepted_principals[attestation.principal] = attestation

    ordered = tuple(
        sorted(accepted, key=lambda item: (item.seat, item.principal, item.attestation_id))
    )
    principals = tuple(sorted(accepted_principals))
    missing = max(0, policy.required_seats - len(ordered))
    return QuorumResult(
        ok=missing == 0,
        accepted_principals=principals,
        accepted_attestations=ordered,
        rejections=tuple(rejections),
        required_seats=policy.required_seats,
        missing_seats=missing,
        authority_set_hash=_authority_set_hash(ordered),
    )