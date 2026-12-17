"""Host-neutral identity provisioning contract for onboarding.

A host adapter turns a human consent flow into a scoped bot identity without
putting credential material in the repository, the UI, or a serialized result.
This module is pure: it validates values, models role profiles and consent
transactions, and defines the small protocol every host adapter implements. It
never imports a forge SDK, opens a connection, or reads configuration.

The result schema deliberately carries *references* to secrets, never the
secret bytes. ``IdentityResult.to_dict``/``to_json`` are the only supported
serializations, and they reject raw key or token material.

Role separation is a property of the profile, not of the host UI:

* ``adjudicator`` may publish verdicts/checks and read changes, but never merge
  or write contents;
* ``merger`` may merge and write contents, but never publish verdicts/checks.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Protocol, TypeAlias, runtime_checkable
from urllib.parse import urlsplit

SCHEMA = "change-harness/host-identity/v0.1"
INDICATOR_SCHEMA = "change-harness/host-identity-indicator/v0.1"

HOSTS = ("github", "gitlab", "gerrit")
ROLES = ("adjudicator", "merger")
STATUSES = (
    "missing",
    "consent_pending",
    "created",
    "installed",
    "verified",
    "error",
)
PHASES = ("manifest", "install", "token")
LEVELS = ("none", "read", "write")
LIVE_SUPPORT = ("implemented_unverified", "contract_only", "unsupported")
OWNER_KINDS = ("user", "organization", "group", "project")

PUBLISH_VERDICT = "publish_verdict"
MERGE = "merge"
WRITE_CONTENTS = "write_contents"
READ_CONTENTS = "read_contents"
READ_CHANGES = "read_changes"
READ_METADATA = "read_metadata"

CAPABILITIES = (
    PUBLISH_VERDICT,
    MERGE,
    WRITE_CONTENTS,
    READ_CONTENTS,
    READ_CHANGES,
    READ_METADATA,
)

_LEVEL_RANK = {"none": 0, "read": 1, "write": 2}
_REPOSITORY = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)+"
)
_SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}")
_SAFE_TOKEN = re.compile(r"[A-Za-z0-9._~-]{16,256}")
_DIGITS = re.compile(r"[0-9]{1,40}")
_ERROR_CODE = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "private_key",
        "private_key_pem",
        "pem",
        "client_secret",
        "webhook_secret",
        "password",
        "access_token",
        "refresh_token",
        "secret_value",
    }
)
_SECRET_VALUE_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "ghp_",
    "gho_",
    "ghu_",
    "ghs_",
    "ghr_",
    "github_pat_",
    "glpat-",
    "ya29.",
)

MetadataValue: TypeAlias = str | int | bool


def _text(value: object, name: str, *, max_length: int = 256) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    text = value.strip()
    if not text:
        raise ValueError(f"{name} must be a non-empty string")
    if len(text) > max_length:
        raise ValueError(f"{name} must be at most {max_length} characters")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise ValueError(f"{name} must not contain control characters")
    return text


def _role(value: object) -> str:
    text = _text(value, "role", max_length=32)
    if text not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    return text


def _host(value: object) -> str:
    text = _text(value, "host", max_length=32)
    if text not in HOSTS:
        raise ValueError(f"host must be one of {', '.join(HOSTS)}")
    return text


def _status(value: object) -> str:
    text = _text(value, "status", max_length=32)
    if text not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}")
    return text


def _phase(value: object) -> str:
    text = _text(value, "phase", max_length=32)
    if text not in PHASES:
        raise ValueError(f"phase must be one of {', '.join(PHASES)}")
    return text


def _level(value: object, name: str = "level") -> str:
    text = _text(value, name, max_length=16).lower()
    if text not in LEVELS:
        raise ValueError(f"{name} must be one of {', '.join(LEVELS)}")
    return text


def _capability(value: object) -> str:
    text = _text(value, "capability", max_length=64)
    if text not in CAPABILITIES:
        raise ValueError(f"capability must be one of {', '.join(CAPABILITIES)}")
    return text


def _safe_name(value: object, name: str) -> str:
    text = _text(value, name, max_length=200)
    if _SAFE_NAME.fullmatch(text) is None:
        raise ValueError(f"{name} must be a URL-safe name")
    return text


def _repository(value: object) -> str:
    text = _text(value, "repository", max_length=300)
    if _REPOSITORY.fullmatch(text) is None:
        raise ValueError("repository must be a URL-safe host path")
    return text


def _context_mapping(value: object, name: str = "context") -> Mapping[str, str]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a mapping")
    normalized: dict[str, str] = {}
    for key, raw in value.items():
        if not isinstance(key, str):
            raise ValueError(f"{name} keys must be strings")
        safe_key = _safe_name(key, f"{name} key")
        canonical = safe_key.lower().replace("-", "_")
        if canonical in _FORBIDDEN_METADATA_KEYS:
            raise ValueError(f"{name} key {safe_key!r} would carry secret material")
        text = _text(raw, f"{name}[{safe_key}]", max_length=256)
        if any(marker in text for marker in _SECRET_VALUE_MARKERS):
            raise ValueError(f"{name}[{safe_key}] must not contain secret material")
        normalized[safe_key] = text
    return MappingProxyType(normalized)


def _record_text(document: Mapping[str, object], key: str) -> str:
    value = document.get(key)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string")
    return value


def _record_optional_text(
    document: Mapping[str, object], key: str
) -> str | None:
    value = document.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string or null")
    return value


def _absolute_http_url(value: object, name: str) -> str:
    text = _text(value, name, max_length=2048)
    parts = urlsplit(text)
    if parts.scheme not in {"http", "https"}:
        raise ValueError(f"{name} must use http or https")
    if not parts.netloc or parts.hostname is None:
        raise ValueError(f"{name} must be an absolute URL")
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"{name} must not carry user information")
    if parts.fragment:
        raise ValueError(f"{name} must not carry a fragment")
    return text


def validate_loopback_redirect(value: object) -> str:
    """Return a validated loopback redirect URI.

    Onboarding runs in a local console, so the callback must terminate on the
    loopback interface. A public URL would let a remote page race the callback
    or receive the authorization code.
    """

    text = _absolute_http_url(value, "redirect_uri")
    parts = urlsplit(text)
    if parts.scheme != "http":
        raise ValueError("redirect_uri must use http on loopback")
    if parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("redirect_uri host must be 127.0.0.1, localhost, or ::1")
    try:
        port = parts.port
    except ValueError:
        raise ValueError("redirect_uri has an invalid port") from None
    if port is None:
        raise ValueError("redirect_uri must name an explicit loopback port")
    if not parts.path.startswith("/"):
        raise ValueError("redirect_uri must include an absolute path")
    if any(char.isspace() for char in text):
        raise ValueError("redirect_uri must not contain whitespace")
    return text


def code_challenge(verifier: str) -> str:
    """Return the S256 PKCE challenge for a verifier."""

    text = _text(verifier, "code_verifier", max_length=256)
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _new_token(length: int = 48) -> str:
    return secrets.token_urlsafe(length)


@dataclass(frozen=True)
class PermissionGrant:
    """One role-scoped capability and the maximum level it may carry."""

    capability: str
    level: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "capability", _capability(self.capability))
        object.__setattr__(self, "level", _level(self.level))

    def to_dict(self) -> dict[str, str]:
        return {"capability": self.capability, "level": self.level}


@dataclass(frozen=True)
class PermissionAssessment:
    """The result of comparing observed grants with a role profile."""

    ok: bool
    actual: tuple[PermissionGrant, ...]
    missing: tuple[str, ...] = ()
    overbroad: tuple[str, ...] = ()

    def blockers(self) -> tuple[str, ...]:
        items: list[str] = []
        for capability in self.missing:
            items.append(f"the identity is missing the required {capability} grant")
        for capability in self.overbroad:
            items.append(f"the identity has an overbroad {capability} grant")
        return tuple(items)


@dataclass(frozen=True)
class RoleProfile:
    """A role's required capabilities and its hard upper bound."""

    role: str
    purpose: str
    required: tuple[PermissionGrant, ...]
    maximum: tuple[PermissionGrant, ...]

    def __post_init__(self) -> None:
        role = _role(self.role)
        purpose = _text(self.purpose, "purpose", max_length=500)
        required = tuple(self.required)
        maximum = tuple(self.maximum)
        if not required or not maximum:
            raise ValueError("role profile requires grants and maximums")
        for index, grant in enumerate(required):
            if not isinstance(grant, PermissionGrant):
                raise ValueError(f"required[{index}] must be a PermissionGrant")
        for index, grant in enumerate(maximum):
            if not isinstance(grant, PermissionGrant):
                raise ValueError(f"maximum[{index}] must be a PermissionGrant")
        required_caps = [grant.capability for grant in required]
        maximum_caps = [grant.capability for grant in maximum]
        if len(set(required_caps)) != len(required_caps):
            raise ValueError("required grants must be unique")
        if len(set(maximum_caps)) != len(maximum_caps):
            raise ValueError("maximum grants must be unique")
        maximum_by_capability = {grant.capability: grant for grant in maximum}
        for grant in required:
            bound = maximum_by_capability.get(grant.capability)
            if bound is None:
                raise ValueError("every required grant needs a maximum bound")
            if _LEVEL_RANK[grant.level] > _LEVEL_RANK[bound.level]:
                raise ValueError("a required grant exceeds its maximum bound")
        object.__setattr__(self, "role", role)
        object.__setattr__(self, "purpose", purpose)
        object.__setattr__(self, "required", required)
        object.__setattr__(self, "maximum", maximum)

    def check(self, grants: object) -> PermissionAssessment:
        return verify_grants(self, grants)


def verify_grants(profile: RoleProfile, grants: object) -> PermissionAssessment:
    """Compare observed grants with a role profile without trusting the host."""

    if isinstance(grants, (str, bytes)) or not isinstance(grants, (list, tuple)):
        raise ValueError("grants must be a sequence of PermissionGrant values")
    actual: dict[str, PermissionGrant] = {}
    for index, grant in enumerate(grants):
        if not isinstance(grant, PermissionGrant):
            raise ValueError(f"grants[{index}] must be a PermissionGrant")
        if grant.capability in actual:
            raise ValueError(f"duplicate grant for {grant.capability}")
        actual[grant.capability] = grant
    required = {grant.capability: grant for grant in profile.required}
    maximum = {grant.capability: grant for grant in profile.maximum}
    missing: list[str] = []
    for capability, needed in required.items():
        observed = actual.get(capability)
        if observed is None or _LEVEL_RANK[observed.level] < _LEVEL_RANK[needed.level]:
            missing.append(capability)
    overbroad: list[str] = []
    for capability, observed in actual.items():
        bound = maximum.get(capability, PermissionGrant(capability, "none"))
        if _LEVEL_RANK[observed.level] > _LEVEL_RANK[bound.level]:
            overbroad.append(capability)
    ordered = tuple(sorted(actual.values(), key=lambda grant: grant.capability))
    return PermissionAssessment(
        ok=not missing and not overbroad,
        actual=ordered,
        missing=tuple(sorted(missing)),
        overbroad=tuple(sorted(overbroad)),
    )


ADJUDICATOR_PROFILE = RoleProfile(
    role="adjudicator",
    purpose="Publish verdicts and checks; never merge or write contents.",
    required=(
        PermissionGrant(PUBLISH_VERDICT, "write"),
        PermissionGrant(READ_CONTENTS, "read"),
        PermissionGrant(READ_CHANGES, "read"),
        PermissionGrant(READ_METADATA, "read"),
    ),
    maximum=(
        PermissionGrant(PUBLISH_VERDICT, "write"),
        PermissionGrant(READ_CONTENTS, "read"),
        PermissionGrant(READ_CHANGES, "read"),
        PermissionGrant(READ_METADATA, "read"),
        PermissionGrant(MERGE, "none"),
        PermissionGrant(WRITE_CONTENTS, "none"),
    ),
)

MERGER_PROFILE = RoleProfile(
    role="merger",
    purpose="Merge and write contents; never publish verdicts or checks.",
    required=(
        PermissionGrant(MERGE, "write"),
        PermissionGrant(WRITE_CONTENTS, "write"),
        PermissionGrant(READ_CONTENTS, "read"),
        PermissionGrant(READ_CHANGES, "read"),
        PermissionGrant(READ_METADATA, "read"),
        PermissionGrant(PUBLISH_VERDICT, "read"),
    ),
    maximum=(
        PermissionGrant(MERGE, "write"),
        PermissionGrant(WRITE_CONTENTS, "write"),
        PermissionGrant(READ_CONTENTS, "read"),
        PermissionGrant(READ_CHANGES, "write"),
        PermissionGrant(READ_METADATA, "read"),
        PermissionGrant(PUBLISH_VERDICT, "read"),
    ),
)

ROLE_PROFILES = MappingProxyType(
    {
        "adjudicator": ADJUDICATOR_PROFILE,
        "merger": MERGER_PROFILE,
    }
)


def role_profile(role: object) -> RoleProfile:
    """Return the canonical profile for a role."""

    normalized = _role(role)
    return ROLE_PROFILES[normalized]


@dataclass(frozen=True)
class HostCapabilities:
    """What a host adapter can honestly do at this HEAD."""

    host: str
    identity_kind: str
    manifest_flow: bool
    install_automation: bool
    permission_verification: bool
    revocation: bool
    live_support: str
    limitations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "host", _host(self.host))
        object.__setattr__(
            self, "identity_kind", _safe_name(self.identity_kind, "identity_kind")
        )
        for name in (
            "manifest_flow",
            "install_automation",
            "permission_verification",
            "revocation",
        ):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a bool")
        live_support = _text(self.live_support, "live_support", max_length=32)
        if live_support not in LIVE_SUPPORT:
            raise ValueError(
                f"live_support must be one of {', '.join(LIVE_SUPPORT)}"
            )
        limitations = tuple(
            _text(item, f"limitations[{index}]", max_length=500)
            for index, item in enumerate(self.limitations)
        )
        object.__setattr__(self, "live_support", live_support)
        object.__setattr__(self, "limitations", limitations)

    def to_dict(self) -> dict[str, object]:
        return {
            "host": self.host,
            "identity_kind": self.identity_kind,
            "manifest_flow": self.manifest_flow,
            "install_automation": self.install_automation,
            "permission_verification": self.permission_verification,
            "revocation": self.revocation,
            "live_support": self.live_support,
            "limitations": list(self.limitations),
        }


@dataclass(frozen=True)
class SecretReference:
    """A pointer to credential material held outside the result schema."""

    backend: str
    name: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "backend", _safe_name(self.backend, "backend"))
        object.__setattr__(self, "name", _safe_name(self.name, "secret name"))

    def to_dict(self) -> dict[str, str]:
        return {"backend": self.backend, "name": self.name}


def identity_secret_reference(
    host: str,
    role: str,
    identity_key: str,
    purpose: str,
    *,
    backend: str = "local",
) -> SecretReference:
    """Build a stable non-secret pointer for one credential."""

    normalized_host = _host(host)
    normalized_role = _role(role)
    key = _safe_name(identity_key, "identity_key")
    label = _safe_name(purpose, "purpose")
    return SecretReference(
        backend=backend,
        name=f"{normalized_host}/{normalized_role}/{key}/{label}",
    )


@runtime_checkable
class SecretStore(Protocol):
    """Store credential material outside the repository and UI."""

    def store(self, reference: SecretReference, material: str) -> None:
        ...

    def delete(self, reference: SecretReference) -> None:
        ...


class MemorySecretStore:
    """Process-local store for tests and offline dry runs.

    This proves the adapter never needs to serialize key material. Production
    onboarding must inject an OS keychain, vault, or signer-backed store.
    """

    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], str] = {}
        self._lock = threading.Lock()

    def store(self, reference: SecretReference, material: str) -> None:
        if not isinstance(reference, SecretReference):
            raise ValueError("reference must be a SecretReference")
        if not isinstance(material, str) or not material:
            raise ValueError("secret material must be a non-empty string")
        with self._lock:
            self._entries[(reference.backend, reference.name)] = material

    def delete(self, reference: SecretReference) -> None:
        if not isinstance(reference, SecretReference):
            raise ValueError("reference must be a SecretReference")
        with self._lock:
            self._entries.pop((reference.backend, reference.name), None)

    def read(self, reference: SecretReference) -> str | None:
        if not isinstance(reference, SecretReference):
            raise ValueError("reference must be a SecretReference")
        with self._lock:
            return self._entries.get((reference.backend, reference.name))

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)

    def __repr__(self) -> str:
        return f"MemorySecretStore(entries={len(self)})"


@dataclass(frozen=True)
class IdentityRequest:
    """Host-neutral inputs for beginning onboarding."""

    role: str
    repository: str
    owner: str | None = None
    owner_kind: str = "user"
    redirect_uri: str | None = None
    app_name: str | None = None
    context: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "role", _role(self.role))
        object.__setattr__(self, "repository", _repository(self.repository))
        if self.owner is not None:
            object.__setattr__(self, "owner", _safe_name(self.owner, "owner"))
        owner_kind = _text(self.owner_kind, "owner_kind", max_length=32)
        if owner_kind not in OWNER_KINDS:
            raise ValueError(f"owner_kind must be one of {', '.join(OWNER_KINDS)}")
        object.__setattr__(self, "owner_kind", owner_kind)
        if self.redirect_uri is not None:
            object.__setattr__(
                self,
                "redirect_uri",
                validate_loopback_redirect(self.redirect_uri),
            )
        if self.app_name is not None:
            object.__setattr__(
                self, "app_name", _text(self.app_name, "app_name", max_length=34)
            )
        object.__setattr__(self, "context", _context_mapping(self.context))


@dataclass(frozen=True)
class ConsentTransaction:
    """A one-time consent attempt kept in the local process or a secret store."""

    state: str = field(repr=False)
    host: str
    role: str
    redirect_uri: str
    phase: str
    issued_at: float
    ttl_seconds: int
    verifier: str | None = field(default=None, repr=False)
    challenge: str | None = None
    app_id: str | None = None
    app_slug: str | None = None
    repository: str | None = None
    owner: str | None = None
    owner_kind: str | None = None
    app_name: str | None = None
    secret_refs: Mapping[str, SecretReference] = field(default_factory=dict)
    context: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        state = _text(self.state, "state", max_length=256)
        if _SAFE_TOKEN.fullmatch(state) is None:
            raise ValueError("state must be an unguessable URL-safe token")
        object.__setattr__(self, "state", state)
        object.__setattr__(self, "host", _host(self.host))
        object.__setattr__(self, "role", _role(self.role))
        object.__setattr__(
            self,
            "redirect_uri",
            validate_loopback_redirect(self.redirect_uri),
        )
        object.__setattr__(self, "phase", _phase(self.phase))
        if isinstance(self.issued_at, bool) or not isinstance(
            self.issued_at, (int, float)
        ):
            raise ValueError("issued_at must be a number")
        if self.issued_at < 0:
            raise ValueError("issued_at must be non-negative")
        object.__setattr__(self, "issued_at", float(self.issued_at))
        if isinstance(self.ttl_seconds, bool) or not isinstance(self.ttl_seconds, int):
            raise ValueError("ttl_seconds must be an integer")
        if self.ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        if self.verifier is not None:
            verifier = _text(self.verifier, "verifier", max_length=256)
            if _SAFE_TOKEN.fullmatch(verifier) is None:
                raise ValueError("verifier must be a URL-safe token")
            object.__setattr__(self, "verifier", verifier)
        if self.challenge is not None:
            challenge = _text(self.challenge, "challenge", max_length=256)
            if _SAFE_TOKEN.fullmatch(challenge) is None:
                raise ValueError("challenge must be a URL-safe token")
            object.__setattr__(self, "challenge", challenge)
        if self.app_id is not None:
            app_id = _text(self.app_id, "app_id", max_length=40)
            if _DIGITS.fullmatch(app_id) is None:
                raise ValueError("app_id must be a numeric string")
            object.__setattr__(self, "app_id", app_id)
        if self.app_slug is not None:
            object.__setattr__(
                self, "app_slug", _safe_name(self.app_slug, "app_slug")
            )
        if self.repository is not None:
            object.__setattr__(
                self, "repository", _repository(self.repository)
            )
        if self.owner is not None:
            object.__setattr__(self, "owner", _safe_name(self.owner, "owner"))
        if self.owner_kind is not None:
            owner_kind = _text(self.owner_kind, "owner_kind", max_length=32)
            if owner_kind not in OWNER_KINDS:
                raise ValueError(
                    f"owner_kind must be one of {', '.join(OWNER_KINDS)}"
                )
            object.__setattr__(self, "owner_kind", owner_kind)
        if self.app_name is not None:
            object.__setattr__(
                self, "app_name", _text(self.app_name, "app_name", max_length=34)
            )
        secret_refs: dict[str, SecretReference] = {}
        for key, reference in self.secret_refs.items():
            normalized = _safe_name(key, "secret_refs key")
            if not isinstance(reference, SecretReference):
                raise ValueError("secret_refs must contain SecretReference values")
            secret_refs[normalized] = reference
        object.__setattr__(self, "secret_refs", MappingProxyType(secret_refs))
        object.__setattr__(self, "context", _context_mapping(self.context))

    @property
    def expires_at(self) -> float:
        return self.issued_at + float(self.ttl_seconds)

    def expired(self, now: float) -> bool:
        return now >= self.expires_at

    def public_dict(self) -> dict[str, object]:
        """Serialize the transaction without the PKCE verifier."""

        return {
            "state": self.state,
            "host": self.host,
            "role": self.role,
            "redirect_uri": self.redirect_uri,
            "phase": self.phase,
            "issued_at": self.issued_at,
            "ttl_seconds": self.ttl_seconds,
            "challenge": self.challenge,
            "app_id": self.app_id,
            "app_slug": self.app_slug,
            "repository": self.repository,
            "owner": self.owner,
            "owner_kind": self.owner_kind,
            "app_name": self.app_name,
            "secret_refs": {
                key: reference.to_dict()
                for key, reference in sorted(self.secret_refs.items())
            },
            "context": dict(self.context),
        }

    def to_record_dict(self) -> dict[str, object]:
        """Serialize for a protected consent store, including the verifier.

        Callers must persist the result with owner-only file permissions. It
        still never carries private key, client secret, webhook secret, or
        access-token material.
        """

        record = self.public_dict()
        record["verifier"] = self.verifier
        return record

    @classmethod
    def from_record_dict(cls, document: Mapping[str, object]) -> "ConsentTransaction":
        """Rebuild and validate a transaction from a protected store record."""

        if not isinstance(document, Mapping):
            raise ValueError("consent transaction record must be a mapping")
        issued_at = document.get("issued_at")
        if isinstance(issued_at, bool) or not isinstance(issued_at, (int, float)):
            raise ValueError("issued_at must be a number")
        ttl_seconds = document.get("ttl_seconds")
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int):
            raise ValueError("ttl_seconds must be an integer")
        raw_refs = document.get("secret_refs", {})
        if not isinstance(raw_refs, Mapping):
            raise ValueError("secret_refs must be a mapping")
        secret_refs: dict[str, SecretReference] = {}
        for key, raw in raw_refs.items():
            if not isinstance(key, str) or not isinstance(raw, Mapping):
                raise ValueError("secret_refs must contain named mappings")
            backend = raw.get("backend")
            name = raw.get("name")
            if not isinstance(backend, str) or not isinstance(name, str):
                raise ValueError("secret_refs entries must contain backend and name")
            secret_refs[key] = SecretReference(backend=backend, name=name)
        raw_context = document.get("context", {})
        if not isinstance(raw_context, Mapping):
            raise ValueError("context must be a mapping")
        context = _context_mapping(raw_context)
        return cls(
            state=_record_text(document, "state"),
            host=_record_text(document, "host"),
            role=_record_text(document, "role"),
            redirect_uri=_record_text(document, "redirect_uri"),
            phase=_record_text(document, "phase"),
            issued_at=float(issued_at),
            ttl_seconds=ttl_seconds,
            verifier=_record_optional_text(document, "verifier"),
            challenge=_record_optional_text(document, "challenge"),
            app_id=_record_optional_text(document, "app_id"),
            app_slug=_record_optional_text(document, "app_slug"),
            repository=_record_optional_text(document, "repository"),
            owner=_record_optional_text(document, "owner"),
            owner_kind=_record_optional_text(document, "owner_kind"),
            app_name=_record_optional_text(document, "app_name"),
            secret_refs=secret_refs,
            context=context,
        )


class SafeIdentityError(RuntimeError):
    """A failure whose message is safe to show to an operator or log."""

    def __init__(self, message: str) -> None:
        text = " ".join(str(message).split())[:500]
        if not text:
            text = "identity provisioning failed"
        if any(marker in text for marker in _SECRET_VALUE_MARKERS):
            text = "identity provisioning failed"
        super().__init__(text)


class ConsentError(SafeIdentityError):
    """A consent transaction is missing, expired, replayed, or unbound."""


def new_consent_transaction(
    host: str,
    role: str,
    redirect_uri: str,
    *,
    phase: str,
    now: float,
    ttl_seconds: int = 900,
    state: str | None = None,
    with_verifier: bool = True,
    app_id: str | None = None,
    app_slug: str | None = None,
    repository: str | None = None,
    owner: str | None = None,
    owner_kind: str | None = None,
    app_name: str | None = None,
    secret_refs: Mapping[str, SecretReference] | None = None,
    context: Mapping[str, str] | None = None,
) -> ConsentTransaction:
    """Create a one-time state/PKCE transaction for a consent callback."""

    verifier = _new_token() if with_verifier else None
    challenge = code_challenge(verifier) if verifier is not None else None
    return ConsentTransaction(
        state=state or _new_token(32),
        host=host,
        role=role,
        redirect_uri=redirect_uri,
        phase=phase,
        issued_at=now,
        ttl_seconds=ttl_seconds,
        verifier=verifier,
        challenge=challenge,
        app_id=app_id,
        app_slug=app_slug,
        repository=repository,
        owner=owner,
        owner_kind=owner_kind,
        app_name=app_name,
        secret_refs=secret_refs or {},
        context=context or {},
    )


@runtime_checkable
class ConsentStore(Protocol):
    """Persist one-time consent attempts between begin and callback."""

    def put(self, transaction: ConsentTransaction) -> None:
        ...

    def consume(
        self,
        state: str,
        *,
        verifier: str | None = None,
        now: float | None = None,
    ) -> ConsentTransaction:
        ...


class MemoryConsentStore:
    """Thread-safe process-local consent store with consume-once semantics."""

    def __init__(self) -> None:
        self._pending: dict[str, ConsentTransaction] = {}
        self._lock = threading.Lock()

    def put(self, transaction: ConsentTransaction) -> None:
        if not isinstance(transaction, ConsentTransaction):
            raise ValueError("transaction must be a ConsentTransaction")
        with self._lock:
            if transaction.state in self._pending:
                raise ConsentError("consent state is already pending")
            self._pending[transaction.state] = transaction

    def consume(
        self,
        state: str,
        *,
        verifier: str | None = None,
        now: float | None = None,
    ) -> ConsentTransaction:
        if not isinstance(state, str) or not state:
            raise ConsentError("consent state is missing")
        with self._lock:
            transaction = self._pending.pop(state, None)
        if transaction is None:
            raise ConsentError("consent state is missing, expired, or already used")
        current = time.time() if now is None else now
        if transaction.expired(current):
            raise ConsentError("consent transaction expired")
        if transaction.verifier is not None:
            if not isinstance(verifier, str) or not hmac.compare_digest(
                transaction.verifier, verifier
            ):
                raise ConsentError("PKCE verifier does not match the consent state")
            expected = code_challenge(verifier)
            if transaction.challenge is None or not hmac.compare_digest(
                transaction.challenge, expected
            ):
                raise ConsentError("PKCE challenge does not match the consent state")
        elif transaction.challenge is not None:
            if not isinstance(verifier, str):
                raise ConsentError("PKCE verifier is required")
            if not hmac.compare_digest(
                transaction.challenge, code_challenge(verifier)
            ):
                raise ConsentError("PKCE verifier does not match the consent state")
        return transaction

    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)


@dataclass(frozen=True)
class IdentityCallback:
    """A host callback query, already parsed into its public fields."""

    state: str
    code: str | None = field(default=None, repr=False)
    code_verifier: str | None = field(default=None, repr=False)
    installation_id: str | None = None
    setup_action: str | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "state", _text(self.state, "state", max_length=256))
        for name in ("code", "code_verifier"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(
                    self, name, _text(value, name, max_length=512)
                )
        if self.installation_id is not None:
            text = _text(self.installation_id, "installation_id", max_length=40)
            if _DIGITS.fullmatch(text) is None:
                raise ValueError("installation_id must be numeric")
            object.__setattr__(self, "installation_id", text)
        if self.setup_action is not None:
            action = _text(self.setup_action, "setup_action", max_length=32)
            if action not in {"install", "update"}:
                raise ValueError("setup_action must be install or update")
            object.__setattr__(self, "setup_action", action)
        if self.error is not None:
            error = _text(self.error, "error", max_length=64)
            if _ERROR_CODE.fullmatch(error) is None:
                raise ValueError("error must be a short error code")
            object.__setattr__(self, "error", error)


def _metadata_safe_key(key: object) -> str:
    text = _safe_name(key, "metadata key")
    normalized = text.lower().replace("-", "_")
    if normalized in _FORBIDDEN_METADATA_KEYS:
        raise ValueError(f"metadata key {text!r} would carry secret material")
    return text


def _metadata_value(value: object, name: str) -> MetadataValue:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = _text(value, name, max_length=1000)
        if any(marker in text for marker in _SECRET_VALUE_MARKERS):
            raise ValueError(f"{name} must not contain secret material")
        return text
    raise ValueError(f"{name} must be a string, integer, or boolean")


@dataclass(frozen=True)
class IdentityResult:
    """The only serializable identity-provisioning result.

    It names secret references, never secret bytes. Construction rejects
    metadata keys/values that look like raw credentials so a callback response
    cannot be pasted into the result by accident.
    """

    role: str
    host: str
    status: str
    metadata: Mapping[str, MetadataValue] = field(default_factory=dict)
    secret_refs: Mapping[str, SecretReference] = field(default_factory=dict)
    permissions: tuple[PermissionGrant, ...] = ()
    installation_id: str | None = None
    consent_url: str | None = None
    callback_url: str | None = None
    blockers: tuple[str, ...] = ()
    schema: str = SCHEMA

    def __post_init__(self) -> None:
        object.__setattr__(self, "role", _role(self.role))
        object.__setattr__(self, "host", _host(self.host))
        object.__setattr__(self, "status", _status(self.status))
        metadata: dict[str, MetadataValue] = {}
        for key, value in self.metadata.items():
            normalized = _metadata_safe_key(key)
            metadata[normalized] = _metadata_value(value, f"metadata[{normalized}]")
        object.__setattr__(self, "metadata", MappingProxyType(metadata))
        refs: dict[str, SecretReference] = {}
        for key, reference in self.secret_refs.items():
            normalized = _safe_name(key, "secret_refs key")
            if not isinstance(reference, SecretReference):
                raise ValueError("secret_refs values must be SecretReference")
            refs[normalized] = reference
        object.__setattr__(self, "secret_refs", MappingProxyType(refs))
        permissions = tuple(self.permissions)
        for index, grant in enumerate(permissions):
            if not isinstance(grant, PermissionGrant):
                raise ValueError(f"permissions[{index}] must be a PermissionGrant")
        if len({grant.capability for grant in permissions}) != len(permissions):
            raise ValueError("permissions must be unique per capability")
        object.__setattr__(self, "permissions", permissions)
        if self.installation_id is not None:
            text = _text(self.installation_id, "installation_id", max_length=40)
            if _DIGITS.fullmatch(text) is None:
                raise ValueError("installation_id must be numeric")
            object.__setattr__(self, "installation_id", text)
        if self.consent_url is not None:
            object.__setattr__(
                self,
                "consent_url",
                _absolute_http_url(self.consent_url, "consent_url"),
            )
        if self.callback_url is not None:
            object.__setattr__(
                self,
                "callback_url",
                _absolute_http_url(self.callback_url, "callback_url"),
            )
        blockers = tuple(
            _text(item, f"blockers[{index}]", max_length=1000)
            for index, item in enumerate(self.blockers)
        )
        object.__setattr__(self, "blockers", blockers)
        if self.schema != SCHEMA:
            raise ValueError(f"schema must be {SCHEMA}")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": self.schema,
            "role": self.role,
            "host": self.host,
            "status": self.status,
            "metadata": dict(self.metadata),
            "secret_refs": {
                key: reference.to_dict()
                for key, reference in sorted(self.secret_refs.items())
            },
            "permissions": [grant.to_dict() for grant in self.permissions],
            "installation_id": self.installation_id,
            "consent_url": self.consent_url,
            "callback_url": self.callback_url,
            "blockers": list(self.blockers),
        }

    def to_json(self) -> str:
        return json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )


@dataclass(frozen=True)
class BeginIdentity:
    """The result of beginning consent plus the local transaction to keep."""

    result: IdentityResult
    transaction: ConsentTransaction | None = None
    manifest: Mapping[str, Any] | None = None
    manifest_action: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.result, IdentityResult):
            raise ValueError("result must be an IdentityResult")
        if self.result.status not in {"consent_pending", "error"}:
            raise ValueError("begin result must have consent_pending or error status")
        if self.transaction is not None:
            if not isinstance(self.transaction, ConsentTransaction):
                raise ValueError("transaction must be a ConsentTransaction")
            if self.transaction.host != self.result.host:
                raise ValueError("transaction host does not match the result")
            if self.transaction.role != self.result.role:
                raise ValueError("transaction role does not match the result")


@runtime_checkable
class HostIdentityProvisioner(Protocol):
    """The surface onboarding needs from every host identity adapter."""

    host: str
    capabilities: HostCapabilities

    def role_profile(self, role: str) -> RoleProfile:
        ...

    def begin(self, request: IdentityRequest) -> BeginIdentity:
        ...

    def complete(self, callback: IdentityCallback) -> IdentityResult:
        ...

    def verify(self, identity: IdentityResult) -> IdentityResult:
        ...

    def revoke(self, identity: IdentityResult) -> IdentityResult:
        ...


__all__ = [
    "ADJUDICATOR_PROFILE",
    "BeginIdentity",
    "CAPABILITIES",
    "ConsentError",
    "ConsentStore",
    "ConsentTransaction",
    "HOSTS",
    "HostCapabilities",
    "HostIdentityProvisioner",
    "INDICATOR_SCHEMA",
    "IdentityCallback",
    "IdentityRequest",
    "IdentityResult",
    "LIVE_SUPPORT",
    "MERGE",
    "MERGER_PROFILE",
    "MemoryConsentStore",
    "MemorySecretStore",
    "MetadataValue",
    "OWNER_KINDS",
    "PHASES",
    "PUBLISH_VERDICT",
    "PermissionAssessment",
    "PermissionGrant",
    "READ_CHANGES",
    "READ_CONTENTS",
    "READ_METADATA",
    "ROLES",
    "ROLE_PROFILES",
    "RoleProfile",
    "SCHEMA",
    "STATUSES",
    "SafeIdentityError",
    "SecretReference",
    "SecretStore",
    "WRITE_CONTENTS",
    "code_challenge",
    "identity_secret_reference",
    "new_consent_transaction",
    "role_profile",
    "validate_loopback_redirect",
    "verify_grants",
]
