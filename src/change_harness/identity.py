"""Provider-neutral principal identity and OIDC claim normalization."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Protocol, runtime_checkable

_KINDS = frozenset({"human", "agent", "service"})
_DEFAULT_KIND = "service"
_SPIFFE_PREFIX = "spiffe://"


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _optional_text(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _audiences(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (_text(value, "aud"),)
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        if not value:
            raise ValueError("aud must not be empty")
        return tuple(_text(item, "aud") for item in value)
    raise ValueError("aud must be a string or a list of strings")


def _kind(value: object) -> str:
    if value is None:
        return _DEFAULT_KIND
    kind = _text(value, "principal_kind").lower()
    if kind not in _KINDS:
        raise ValueError(f"unknown principal kind: {value!r}")
    return kind


@dataclass(frozen=True)
class Principal:
    """Verified agent, human, or service identity."""

    principal: str
    kind: str
    issuer: str
    subject: str
    audience: str
    seat: str | None = None
    spiffe_id: str | None = None
    claims: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "principal", _text(self.principal, "principal"))
        kind = _text(self.kind, "kind").lower()
        if kind not in _KINDS:
            raise ValueError(f"unknown principal kind: {self.kind!r}")
        object.__setattr__(self, "kind", kind)
        for name in ("issuer", "subject", "audience"):
            object.__setattr__(self, name, _text(getattr(self, name), name))
        if self.seat is not None:
            object.__setattr__(self, "seat", _text(self.seat, "seat"))
        if self.spiffe_id is not None:
            spiffe_id = _text(self.spiffe_id, "spiffe_id")
            if not spiffe_id.startswith(_SPIFFE_PREFIX):
                raise ValueError("spiffe_id must start with spiffe://")
            object.__setattr__(self, "spiffe_id", spiffe_id)
        if not isinstance(self.claims, Mapping):
            raise ValueError("claims must be a mapping")
        object.__setattr__(self, "claims", MappingProxyType(dict(self.claims)))

    def __hash__(self) -> int:
        return hash(
            (
                self.principal,
                self.kind,
                self.issuer,
                self.subject,
                self.audience,
                self.seat,
                self.spiffe_id,
            )
        )


@runtime_checkable
class IdentityPort(Protocol):
    """Boundary for verifying a bearer token into a Principal."""

    def verify(self, token: str, *, audience: str, issuer: str) -> Principal:
        ...


def normalize_oidc_claims(
    claims: Mapping[str, Any],
    *,
    expected_issuer: str,
    expected_audience: str,
) -> Principal:
    """Normalize GitHub or GitLab OIDC claims without retaining any token."""

    if not isinstance(claims, Mapping):
        raise ValueError("claims must be a mapping")
    if not claims:
        raise ValueError("claims must be a non-empty mapping")
    issuer = _text(expected_issuer, "expected_issuer")
    audience = _text(expected_audience, "expected_audience")

    token_issuer = _text(claims.get("iss"), "iss")
    if token_issuer != issuer:
        raise ValueError(f"unexpected issuer: {token_issuer!r}")
    audiences = _audiences(claims.get("aud"))
    if audience not in audiences:
        raise ValueError(f"expected audience {audience!r} is not in aud")
    subject = _text(claims.get("sub"), "sub")

    kind = _kind(claims.get("principal_kind"))
    seat = _optional_text(claims.get("seat"), "seat")
    if seat is None:
        seat = _optional_text(claims.get("agent_seat"), "agent_seat")
    spiffe_id = subject if subject.startswith(_SPIFFE_PREFIX) else None

    return Principal(
        principal=subject,
        kind=kind,
        issuer=token_issuer,
        subject=subject,
        audience=audience,
        seat=seat,
        spiffe_id=spiffe_id,
        claims=claims,
    )


class StaticIdentityPort:
    """Exact token-to-Principal IdentityPort for tests; no fallback."""

    def __init__(self, mapping: Mapping[str, Principal]) -> None:
        if not isinstance(mapping, Mapping):
            raise ValueError("mapping must be a mapping")
        principals: dict[str, Principal] = {}
        for token, principal in mapping.items():
            if not isinstance(token, str) or not token.strip():
                raise ValueError("token must be a non-empty string")
            if not isinstance(principal, Principal):
                raise ValueError("mapping values must be Principal instances")
            principals[token] = principal
        self._principals = MappingProxyType(principals)

    def verify(self, token: str, *, audience: str, issuer: str) -> Principal:
        if not isinstance(token, str):
            raise ValueError("token must be a string")
        try:
            return self._principals[token]
        except KeyError:
            raise ValueError("unknown token") from None


__all__ = [
    "IdentityPort",
    "Principal",
    "StaticIdentityPort",
    "normalize_oidc_claims",
]
