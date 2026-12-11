"""Provider-neutral reviewer connector port and fixture-only adapters.

A connector supplies one reviewer identity, its public key, a truthful
``can_sign`` capability, and a signed attestation for one exact change. The
attestation is the existing :class:`change_harness.verification.attestation.Attestation`
shape signed as DSSE PAE over the canonical payload. This module performs no
cryptography: signing is an injected test/provider signer.

A connector whose ``can_sign`` is not the singleton ``True`` is advisory. It is
never asked to sign, its output never enters quorum, and an advisory-only set
cannot satisfy a reviewer quorum.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol, runtime_checkable

from ..evidence import dsse
from ..verification.attestation import APPROVE, Attestation, VERDICTS
from .reviewers import (
    CommandReviewerAdapter,
    ReviewRequest,
    ReviewerOutput,
    ReviewerSpec,
)

ATTESTATION_SCHEMA = "change-harness/attestation/v0.1"

PAYLOAD_FIELDS = (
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
    "tree_sha",
    "policy_digest",
    "evidence_bundle_digest",
    "grant_id",
)

_DIGEST_PATTERN = re.compile(r"sha256:[0-9a-f]{64}")
_SECRET_PATTERN = re.compile(
    r"(?i)(-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"glpat-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,})"
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
)


class ReviewerConnectorError(ValueError):
    """The connector, request, identity, or signature is invalid."""


class ReviewerConnectorAdvisoryError(ReviewerConnectorError):
    """The connector cannot sign and is advisory only."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReviewerConnectorError(f"{name} must be a non-empty string")
    text = value.strip()
    if _SECRET_PATTERN.search(text):
        raise ReviewerConnectorError(f"{name} must not contain secret material")
    return text


def _public_key(value: object, *, required: bool = True) -> bytes:
    if not isinstance(value, (bytes, bytearray, memoryview)):
        raise ReviewerConnectorError("public_key must be bytes")
    data = bytes(value)
    if required and not data:
        raise ReviewerConnectorError("public_key must not be empty")
    if b"PRIVATE KEY" in data.upper():
        raise ReviewerConnectorError("public_key must not contain private key material")
    return data


def _signature(value: object) -> str:
    text = _text(value, "signature")
    if text.upper() == "UNSIGNED":
        raise ReviewerConnectorError("signature must be a content signature")
    return text


def _coerce_now(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ReviewerConnectorError("now must be an ISO-8601 timestamp") from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise ReviewerConnectorError("now must be a datetime or an ISO-8601 string")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ReviewerConnectorError("now must be timezone-aware")
    return parsed.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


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
            object.__setattr__(self, name, _text(getattr(self, name), name))


@runtime_checkable
class ReviewerConnector(Protocol):
    """One reviewer implementation: identity, public key, capability, review."""

    def identity(self) -> SeatIdentity:
        ...

    def public_key(self) -> bytes:
        ...

    def can_sign(self) -> bool:
        ...

    def review(self, request: ReviewRequest) -> Attestation:
        ...


def canonical_attestation_bytes(attestation: Attestation) -> bytes:
    """Return the canonical payload bytes for one attestation.

    This matches ``scripts/agent_attest.py`` and
    ``scripts/check_admission_inputs.py``; parity is pinned by tests so a
    connector signature verifies through the existing admission path.
    """

    if not isinstance(attestation, Attestation):
        raise ReviewerConnectorError("attestation must be an Attestation")
    record = {name: getattr(attestation, name) for name in PAYLOAD_FIELDS}
    return json.dumps(
        record,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def signed_attestation_bytes(attestation: Attestation) -> bytes:
    """Return the exact DSSE PAE bytes a reviewer signs."""

    return dsse.pae(dsse.PAYLOAD_TYPE, canonical_attestation_bytes(attestation))


class FixtureReviewerConnector:
    """A signing connector over an injected fixture/test signer.

    ``signer`` receives :func:`signed_attestation_bytes` output and returns a
    base64 opaque signature string. The adapter checks that the signature is
    not provider credential material, but it does not itself verify trust; the
    existing quorum verifier does that.
    """

    def __init__(
        self,
        *,
        seat: str,
        identity: SeatIdentity,
        key_id: str,
        public_key: bytes,
        signer: Callable[[bytes], str],
        can_sign: bool = True,
        verdict: str = APPROVE,
        ttl: timedelta = timedelta(hours=1),
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if not isinstance(identity, SeatIdentity):
            raise ReviewerConnectorError("identity must be a SeatIdentity")
        if not callable(signer):
            raise ReviewerConnectorError("signer must be callable")
        if not isinstance(can_sign, bool):
            raise ReviewerConnectorError("can_sign must be a boolean")
        if verdict not in VERDICTS:
            raise ReviewerConnectorError("verdict must be APPROVE or REJECT")
        if not isinstance(ttl, timedelta) or ttl <= timedelta(0):
            raise ReviewerConnectorError("ttl must be a positive timedelta")
        if clock is not None and not callable(clock):
            raise ReviewerConnectorError("clock must be callable")
        self._identity = identity
        self._seat = _text(seat, "seat")
        self._key_id = _text(key_id, "key_id")
        self._public_key = _public_key(public_key)
        self._signer = signer
        self._can_sign = can_sign
        self._verdict = verdict
        self._ttl = ttl
        self._clock = clock or (lambda: datetime.now(UTC))

    def identity(self) -> SeatIdentity:
        return self._identity

    def public_key(self) -> bytes:
        return self._public_key

    def can_sign(self) -> bool:
        return self._can_sign

    def review(self, request: ReviewRequest) -> Attestation:
        if not self._can_sign:
            raise ReviewerConnectorAdvisoryError(
                f"connector {self._identity.principal} is advisory and cannot sign"
            )
        if not isinstance(request, ReviewRequest):
            raise ReviewerConnectorError("request must be a ReviewRequest")
        if request.tree_sha is None:
            raise ReviewerConnectorError("request requires a tree_sha")
        if request.policy_digest is None:
            raise ReviewerConnectorError("request requires a policy_digest")
        if request.evidence_bundle_digest is None:
            raise ReviewerConnectorError("request requires an evidence_bundle_digest")
        if not _DIGEST_PATTERN.fullmatch(request.policy_digest):
            raise ReviewerConnectorError("policy_digest must be a sha256 digest")
        if not _DIGEST_PATTERN.fullmatch(request.evidence_bundle_digest):
            raise ReviewerConnectorError("evidence_bundle_digest must be a sha256 digest")

        now = _coerce_now(self._clock())
        issued_at = _iso(now)
        expires_at = _iso(now + self._ttl)
        identity = self._identity
        material = "|".join(
            (
                request.change_id,
                request.repo,
                identity.principal,
                request.head_sha,
                request.tree_sha,
                issued_at,
                expires_at,
            )
        )
        attestation_id = "att-" + hashlib.sha256(
            material.encode("utf-8")
        ).hexdigest()[:32]
        unsigned = Attestation(
            attestation_id=attestation_id,
            change_id=request.change_id,
            repo=request.repo,
            base_sha=request.base_sha,
            head_sha=request.head_sha,
            seat=self._seat,
            principal=identity.principal,
            vendor=identity.vendor,
            model_family=identity.model_family,
            framework=identity.framework,
            context=identity.context,
            verdict=self._verdict,
            issued_at=issued_at,
            expires_at=expires_at,
            signature="UNSIGNED",
            tree_sha=request.tree_sha,
            policy_digest=request.policy_digest,
            evidence_bundle_digest=request.evidence_bundle_digest,
            grant_id=request.grant_id,
            key_id=self._key_id,
        )
        signature = _signature(self._signer(signed_attestation_bytes(unsigned)))
        return replace(unsigned, signature=signature)


class CommandReviewerConnector:
    """Advisory connector over the existing command reviewer adapter.

    A command can produce structured findings, but it holds no content-signing
    key. It is therefore always advisory: :meth:`review` refuses to produce an
    attestation, and :meth:`advisory_review` exposes the findings for display.
    """

    def __init__(
        self,
        *,
        identity: SeatIdentity,
        reviewer: ReviewerSpec,
        adapter: CommandReviewerAdapter,
        public_key: bytes = b"",
    ) -> None:
        if not isinstance(identity, SeatIdentity):
            raise ReviewerConnectorError("identity must be a SeatIdentity")
        if not isinstance(reviewer, ReviewerSpec):
            raise ReviewerConnectorError("reviewer must be a ReviewerSpec")
        if not isinstance(adapter, CommandReviewerAdapter):
            raise ReviewerConnectorError("adapter must be a CommandReviewerAdapter")
        self._identity = identity
        self._reviewer = reviewer
        self._adapter = adapter
        self._public_key = _public_key(public_key, required=False)

    def identity(self) -> SeatIdentity:
        return self._identity

    def public_key(self) -> bytes:
        return self._public_key

    def can_sign(self) -> bool:
        return False

    def review(self, request: ReviewRequest) -> Attestation:
        raise ReviewerConnectorAdvisoryError(
            f"connector {self._identity.principal} is advisory and cannot sign"
        )

    def advisory_review(self, request: ReviewRequest) -> ReviewerOutput:
        return self._adapter.run(reviewer=self._reviewer, request=request)


@dataclass(frozen=True)
class ConnectorBatch:
    """Signed attestations plus advisory/error outcomes from a connector set."""

    attestations: tuple[Attestation, ...]
    advisory: tuple[str, ...]
    errors: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return bool(self.attestations) and not self.errors


def collect_connector_attestations(
    connectors: Iterable[ReviewerConnector],
    request: ReviewRequest,
) -> ConnectorBatch:
    """Collect signed attestations, never admitting advisory connectors.

    A connector is called only when ``can_sign() is True``. An advisory
    connector is recorded by principal and is never asked to review, so it
    cannot contribute an attestation to quorum even if its implementation could
    produce one. A returned attestation must also carry the connector's own
    identity claims.
    """

    if not isinstance(request, ReviewRequest):
        raise ReviewerConnectorError("request must be a ReviewRequest")
    if isinstance(connectors, (str, bytes)):
        raise ReviewerConnectorError("connectors must be an iterable of connectors")

    attestations: list[Attestation] = []
    advisory: list[str] = []
    errors: list[str] = []
    for index, connector in enumerate(connectors):
        label = f"connector[{index}]"
        try:
            identity = connector.identity()
            if not isinstance(identity, SeatIdentity):
                raise ReviewerConnectorError("identity must be a SeatIdentity")
            label = identity.principal
            can_sign = connector.can_sign()
        except Exception as exc:  # noqa: BLE001 - connectors are untrusted ports
            errors.append(f"{label}: identity/capability failed: {exc}")
            continue
        if can_sign is not True:
            advisory.append(label)
            continue
        try:
            _public_key(connector.public_key())
            attestation = connector.review(request)
        except ReviewerConnectorAdvisoryError:
            advisory.append(label)
            continue
        except Exception as exc:  # noqa: BLE001 - connectors are untrusted ports
            errors.append(f"{label}: review failed: {exc}")
            continue
        if not isinstance(attestation, Attestation):
            errors.append(f"{label}: review did not return an Attestation")
            continue
        mismatched = [
            name
            for name in ("principal", "vendor", "model_family", "framework", "context")
            if getattr(attestation, name) != getattr(identity, name)
        ]
        if mismatched:
            errors.append(
                f"{label}: attestation identity mismatch: " + ", ".join(mismatched)
            )
            continue
        attestations.append(attestation)
    return ConnectorBatch(tuple(attestations), tuple(advisory), tuple(errors))


connector_attestations = collect_connector_attestations


__all__ = [
    "ATTESTATION_SCHEMA",
    "PAYLOAD_FIELDS",
    "CommandReviewerConnector",
    "ConnectorBatch",
    "FixtureReviewerConnector",
    "ReviewerConnector",
    "ReviewerConnectorAdvisoryError",
    "ReviewerConnectorError",
    "SeatIdentity",
    "canonical_attestation_bytes",
    "collect_connector_attestations",
    "connector_attestations",
    "signed_attestation_bytes",
]
