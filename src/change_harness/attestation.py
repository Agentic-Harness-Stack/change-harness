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
from collections.abc import Callable, Iterable, Mapping, Sequence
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
REASON_NOT_APPROVE = "NOT_APPROVE"
REASON_DUPLICATE_PRINCIPAL_SEAT = "DUPLICATE_PRINCIPAL_SEAT"
REASON_DUPLICATE_PRINCIPAL = "DUPLICATE_PRINCIPAL"
REASON_DUPLICATE_SEAT = "DUPLICATE_SEAT"
REASON_DUPLICATE_VENDOR = "DUPLICATE_VENDOR"
REASON_DUPLICATE_MODEL_FAMILY = "DUPLICATE_MODEL_FAMILY"
REASON_DUPLICATE_FRAMEWORK = "DUPLICATE_FRAMEWORK"
REASON_DUPLICATE_CONTEXT = "DUPLICATE_CONTEXT"
REASON_UNTRUSTED_SEAT = "UNTRUSTED_SEAT"
REASON_SEAT_BINDING_MISMATCH = "SEAT_BINDING_MISMATCH"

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
    "tree_sha",
    "policy_digest",
    "evidence_bundle_digest",
    "grant_id",
    "key_id",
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
    tree_sha: str | None = None
    policy_digest: str | None = None
    evidence_bundle_digest: str | None = None
    grant_id: str | None = None
    key_id: str | None = None
    identity: str | None = None
    bundle: Mapping[str, object] | None = None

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
        if self.tree_sha is not None:
            _require_sha(self.tree_sha, "tree_sha")
        for name in ("policy_digest", "evidence_bundle_digest"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{name} must be a string")
        if self.grant_id is not None:
            _require_text(self.grant_id, "grant_id")
        if self.key_id is not None:
            _require_text(self.key_id, "key_id")
        if self.identity is not None:
            _require_text(self.identity, "identity")
        if self.key_id is not None and self.identity is not None:
            raise ValueError("key_id and identity are mutually exclusive")
        if self.bundle is not None and not isinstance(self.bundle, Mapping):
            raise ValueError("bundle must be a mapping")


def attestation_lifetime_seconds(attestation: Attestation) -> float:
    """Return the ``issued_at`` to ``expires_at`` lifetime in seconds."""

    issued_at = _parse_utc(attestation.issued_at, "issued_at")
    expires_at = _parse_utc(attestation.expires_at, "expires_at")
    return (expires_at - issued_at).total_seconds()


@dataclass(frozen=True)
class SeatBinding:
    seat: str
    principal: str
    vendor: str
    model_family: str
    framework: str
    context: str
    key_id: str | None = None
    identity: str | None = None

    def __post_init__(self) -> None:
        for name in ("seat", "principal", "vendor", "model_family", "framework", "context"):
            _require_text(getattr(self, name), name)
        if self.key_id is not None:
            _require_text(self.key_id, "key_id")
        if self.identity is not None:
            _require_text(self.identity, "identity")
        if self.key_id is not None and self.identity is not None:
            raise ValueError("key_id and identity are mutually exclusive")


@dataclass(frozen=True)
class SeatRegistry:
    bindings: Mapping[tuple[str, str], SeatBinding]

    def __post_init__(self) -> None:
        seen_key_ids: set[str] = set()
        seen_identities: set[str] = set()
        for key, binding in self.bindings.items():
            if key != (binding.seat, binding.principal):
                raise ValueError("registry key does not match binding")
            if binding.key_id is not None:
                if binding.key_id in seen_key_ids:
                    raise ValueError(
                        "duplicate key_id for different seat/principal bindings"
                    )
                seen_key_ids.add(binding.key_id)
            if binding.identity is not None:
                if binding.identity in seen_identities:
                    raise ValueError(
                        "duplicate identity for different seat/principal bindings"
                    )
                seen_identities.add(binding.identity)

    @classmethod
    def from_dict(cls, data: object) -> "SeatRegistry":
        if not isinstance(data, dict) or not isinstance(data.get("bindings"), list):
            raise ValueError("seat registry requires a bindings list")
        bindings: dict[tuple[str, str], SeatBinding] = {}
        for raw in data["bindings"]:
            if not isinstance(raw, dict):
                raise ValueError("seat binding must be an object")
            key_id = raw.get("key_id")
            if "key_id" in raw:
                _require_text(key_id, "key_id")
            identity = raw.get("identity")
            if "identity" in raw:
                _require_text(identity, "identity")
            binding = SeatBinding(
                seat=raw.get("seat", ""),
                principal=raw.get("principal", ""),
                vendor=raw.get("vendor", ""),
                model_family=raw.get("model_family", ""),
                framework=raw.get("framework", ""),
                context=raw.get("context", ""),
                key_id=key_id if isinstance(key_id, str) else None,
                identity=identity if isinstance(identity, str) else None,
            )
            key = (binding.seat, binding.principal)
            if key in bindings:
                raise ValueError("duplicate seat/principal binding")
            bindings[key] = binding
        return cls(bindings)

    def binding_for(self, seat: str, principal: str) -> SeatBinding | None:
        return self.bindings.get((seat, principal))


@dataclass(frozen=True)
class QuorumPolicy:
    """Required seats and the independence constraints for a quorum.

    ``required_seats`` counts distinct seat names, not attestations. The
    optional ``required_seat_names`` pins exact seat names that must be
    occupied; when it is longer than ``required_seats`` the effective
    requirement is the larger of the two.
    """

    required_seats: int
    require_distinct_vendor: bool
    require_distinct_model_family: bool
    require_distinct_framework: bool
    require_distinct_context: bool
    required_seat_names: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if isinstance(self.required_seat_names, str):
            raise ValueError("required_seat_names must be an iterable of seat names")
        try:
            required_seat_names = tuple(self.required_seat_names)
        except TypeError as exc:
            raise ValueError(
                "required_seat_names must be an iterable of seat names"
            ) from exc
        for seat_name in required_seat_names:
            _require_text(seat_name, "required_seat_name")
        if len(set(required_seat_names)) != len(required_seat_names):
            raise ValueError("required_seat_names must be unique")
        object.__setattr__(self, "required_seat_names", required_seat_names)

        if (
            isinstance(self.required_seats, bool)
            or not isinstance(self.required_seats, int)
            or self.required_seats < 0
            or (not required_seat_names and self.required_seats < 1)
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
    missing_seat_names: tuple[str, ...] = ()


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
    registry: SeatRegistry | None = None,
    require_registry: bool = False,
    require_key_ids: bool = False,
    tree_sha: str | None = None,
    policy_digest: str | None = None,
    evidence_bundle_digest: str | None = None,
    grant_id: str | None = None,
) -> QuorumResult:
    """Verify that attestations form an independent approving quorum.

    ``signature_verifier`` is an injected trust port and must perform real
    signature verification. A candidate counts only when it returns ``True``.

    A quorum counts distinct seat names: once a seat is accepted, another
    principal cannot occupy the same seat to satisfy ``required_seats``. When a
    registry is supplied, it is the only source of trusted seat/principal
    bindings; ``require_key_ids`` additionally requires every binding to name a
    key id that the attestation echoes.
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
    if not isinstance(require_registry, bool):
        raise ValueError("require_registry must be a boolean")
    if not isinstance(require_key_ids, bool):
        raise ValueError("require_key_ids must be a boolean")
    if (require_registry or require_key_ids) and not isinstance(registry, SeatRegistry):
        raise ValueError("registry is required")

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
    accepted_seats: set[str] = set()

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

        bindings = (
            ("tree_sha", attestation.tree_sha, tree_sha),
            ("policy_digest", attestation.policy_digest, policy_digest),
            ("evidence_bundle_digest", attestation.evidence_bundle_digest, evidence_bundle_digest),
            ("grant_id", attestation.grant_id, grant_id),
        )
        binding_errors = [
            name
            for name, actual, expected in bindings
            if expected is not None and actual != expected
        ]
        if binding_errors:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    "BINDING_MISMATCH",
                    "attestation binding mismatch: " + ", ".join(binding_errors),
                )
            )
            continue

        if registry is not None:
            binding = registry.binding_for(attestation.seat, attestation.principal)
            if binding is None:
                rejections.append(
                    Rejection(
                        attestation.attestation_id,
                        REASON_UNTRUSTED_SEAT,
                        "seat/principal is not in the trusted registry",
                    )
                )
                continue
            mismatched = [
                name
                for name in ("vendor", "model_family", "framework", "context")
                if getattr(attestation, name) != getattr(binding, name)
            ]
            if binding.identity is not None:
                if attestation.identity != binding.identity:
                    mismatched.append("identity")
            elif binding.key_id is not None:
                if attestation.key_id != binding.key_id:
                    mismatched.append("key_id")
            elif require_key_ids:
                mismatched.append("key_id")
            if mismatched:
                rejections.append(
                    Rejection(
                        attestation.attestation_id,
                        REASON_SEAT_BINDING_MISMATCH,
                        "registry mismatch: " + ", ".join(mismatched),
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
        if attestation.seat in accepted_seats:
            rejections.append(
                Rejection(
                    attestation.attestation_id,
                    REASON_DUPLICATE_SEAT,
                    "seat already counted toward quorum",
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
        accepted_seats.add(attestation.seat)

    ordered = tuple(
        sorted(accepted, key=lambda item: (item.seat, item.principal, item.attestation_id))
    )
    principals = tuple(sorted(accepted_principals))
    accepted_seat_names = {item.seat for item in ordered}
    required_seats = max(policy.required_seats, len(policy.required_seat_names))
    missing_seat_names = tuple(
        sorted(set(policy.required_seat_names) - accepted_seat_names)
    )
    missing = max(
        required_seats - len(accepted_seat_names),
        len(missing_seat_names),
    )
    return QuorumResult(
        ok=missing == 0,
        accepted_principals=principals,
        accepted_attestations=ordered,
        rejections=tuple(rejections),
        required_seats=required_seats,
        missing_seats=missing,
        authority_set_hash=_authority_set_hash(ordered),
        missing_seat_names=missing_seat_names,
    )
