"""Host-neutral admission environment secret sync contract.

This module plans and applies the exact ``admission`` environment settings and
``CHANGE_HARNESS_*`` environment secrets a GitHub consumer needs. Host access
is behind :class:`EnvironmentAdminTransport`, so the preview/confirm state
machine is fake-testable and has no token or secret material in its documents,
reprs, or errors.

Secret values stay in memory between resolving the local secret store and the
injected transport's write call. Only names, sources, availability, safe
reasons, and a digest over non-secret plan fields are serialized. A preview is
read-only; confirmation must be bound to the previewed plan digest, refuses
missing required App identities/secrets, and never claims protection or
verification.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import Any, Protocol, runtime_checkable

from .identity import SafeIdentityError, SecretReference

ENVIRONMENT_SYNC_SCHEMA = "change-harness/environment-secret-sync/v0.1"
ENVIRONMENT_SYNC_STATUS_SCHEMA = "change-harness/environment-sync-status/v0.1"
ENVIRONMENT_SYNC_RECORD_SCHEMA = "change-harness/environment-sync-record/v0.1"
ADMISSION_ENVIRONMENT = "admission"

ADMISSION_SECRET_NAMES: tuple[str, ...] = (
    "CHANGE_HARNESS_APP_ID",
    "CHANGE_HARNESS_INSTALLATION_ID",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_EVIDENCE_KEY",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD",
    "CHANGE_HARNESS_PERMIT_KEY",
    "CHANGE_HARNESS_PERMIT_PASSWORD",
    "CHANGE_HARNESS_MERGER_APP_ID",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
)

ADMISSION_APP_SECRET_NAMES: tuple[str, ...] = (
    "CHANGE_HARNESS_APP_ID",
    "CHANGE_HARNESS_INSTALLATION_ID",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_MERGER_APP_ID",
    "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
    "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
)

ADMISSION_SIGNING_SECRET_NAMES: tuple[str, ...] = (
    "CHANGE_HARNESS_EVIDENCE_KEY",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD",
    "CHANGE_HARNESS_PERMIT_KEY",
    "CHANGE_HARNESS_PERMIT_PASSWORD",
)

DEFAULT_SIGNING_SECRET_REFERENCES: Mapping[str, SecretReference] = {
    "CHANGE_HARNESS_EVIDENCE_KEY": SecretReference(
        "local", "change-harness/admission/evidence-key"
    ),
    "CHANGE_HARNESS_EVIDENCE_PASSWORD": SecretReference(
        "local", "change-harness/admission/evidence-password"
    ),
    "CHANGE_HARNESS_PERMIT_KEY": SecretReference(
        "local", "change-harness/admission/permit-key"
    ),
    "CHANGE_HARNESS_PERMIT_PASSWORD": SecretReference(
        "local", "change-harness/admission/permit-password"
    ),
}

APP_SECRET_NAMES: Mapping[str, Mapping[str, str]] = {
    "adjudicator": {
        "app_id": "CHANGE_HARNESS_APP_ID",
        "installation_id": "CHANGE_HARNESS_INSTALLATION_ID",
        "private_key": "CHANGE_HARNESS_APP_PRIVATE_KEY",
    },
    "merger": {
        "app_id": "CHANGE_HARNESS_MERGER_APP_ID",
        "installation_id": "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
        "private_key": "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
    },
}

_REPOSITORY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_ENVIRONMENT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_BRANCH_RE = re.compile(r"[A-Za-z0-9._/-]{1,255}")
_ROLE_RE = re.compile(r"[a-z]+")
_SOURCE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}")
_DIGITS_RE = re.compile(r"[1-9][0-9]{0,39}")
_CODE_RE = re.compile(r"[a-z][a-z0-9_.-]{0,79}")


class EnvironmentSyncError(SafeIdentityError):
    """A safe, browser-facing environment sync failure."""

    def __init__(self, code: str, message: str) -> None:
        if not isinstance(code, str) or _CODE_RE.fullmatch(code) is None:
            code = "environment.failed"
        super().__init__(message)
        self.code = code
        self.message = str(self)

    def __repr__(self) -> str:
        return f"EnvironmentSyncError(code={self.code!r})"


@dataclass(frozen=True)
class AdminAuthStatus:
    """Whether an existing local credential can read the target repository."""

    authenticated: bool
    repository: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.authenticated, bool):
            raise ValueError("authenticated must be a bool")
        if self.repository is not None and (
            not isinstance(self.repository, str) or not self.repository.strip()
        ):
            raise ValueError("repository must be a non-empty string or None")
        if self.reason is not None and (
            not isinstance(self.reason, str) or not self.reason.strip()
        ):
            raise ValueError("reason must be a non-empty string or None")


@dataclass(frozen=True)
class EnvironmentState:
    """The non-secret protection fields of one deployment environment."""

    name: str
    can_admins_bypass: bool | None = None
    protected_branches: bool | None = None
    custom_branch_policies: bool | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or _ENVIRONMENT_RE.fullmatch(self.name) is None:
            raise ValueError("environment name must be URL-safe")
        for field_name in (
            "can_admins_bypass",
            "protected_branches",
            "custom_branch_policies",
        ):
            value = getattr(self, field_name)
            if value is not None and not isinstance(value, bool):
                raise ValueError(f"{field_name} must be a bool or None")


@dataclass(frozen=True)
class DeploymentBranchPolicy:
    """One deployment branch policy entry."""

    id: int
    name: str
    type: str

    def __post_init__(self) -> None:
        if isinstance(self.id, bool) or not isinstance(self.id, int) or self.id <= 0:
            raise ValueError("deployment branch policy id must be a positive integer")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("deployment branch policy name must be non-empty")
        if not isinstance(self.type, str) or not self.type.strip():
            raise ValueError("deployment branch policy type must be non-empty")


@dataclass(frozen=True)
class SecretMaterial:
    """Internal secret material whose repr never exposes the value."""

    name: str
    source: str
    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if self.name not in ADMISSION_SECRET_NAMES:
            raise ValueError("secret name is not an admission environment secret")
        if not isinstance(self.source, str) or _SOURCE_RE.fullmatch(self.source) is None:
            raise ValueError("secret source must be a safe label")
        if not isinstance(self.value, str) or not self.value.strip():
            raise ValueError("secret value must be a non-empty string")

    def __repr__(self) -> str:
        return (
            f"SecretMaterial(name={self.name!r}, source={self.source!r}, "
            "value=<redacted>)"
        )


@dataclass(frozen=True)
class SecretMappingEntry:
    """Public mapping for one secret name plus internal material when available."""

    name: str
    source: str
    available: bool
    reason: str | None = None
    material: SecretMaterial | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.name not in ADMISSION_SECRET_NAMES:
            raise ValueError("secret name is not an admission environment secret")
        if not isinstance(self.source, str) or _SOURCE_RE.fullmatch(self.source) is None:
            raise ValueError("secret source must be a safe label")
        if not isinstance(self.available, bool):
            raise ValueError("available must be a bool")
        if self.available:
            if self.material is None or self.material.name != self.name:
                raise ValueError("available secret entry needs matching material")
            if self.reason is not None:
                raise ValueError("available secret entry must not have a reason")
        else:
            if self.material is not None:
                raise ValueError("missing secret entry must not carry material")
            if self.reason is not None and (
                not isinstance(self.reason, str) or not self.reason.strip()
            ):
                raise ValueError("missing secret reason must be a non-empty string")

    def public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "source": self.source,
            "available": self.available,
            "reason": self.reason,
            "action": "set" if self.available else "missing",
        }

    def __repr__(self) -> str:
        return (
            f"SecretMappingEntry(name={self.name!r}, source={self.source!r}, "
            f"available={self.available!r}, reason={self.reason!r})"
        )


@dataclass(frozen=True)
class AdmissionAppIdentity:
    """Validated non-secret App identity plus its local private-key reference."""

    role: str
    slug: str
    app_id: str
    installation_id: str
    private_key_reference: SecretReference
    source: str = "root/apps.yaml"

    def __post_init__(self) -> None:
        if not isinstance(self.role, str) or self.role not in APP_SECRET_NAMES:
            raise ValueError("role must be adjudicator or merger")
        if not isinstance(self.slug, str) or not self.slug.strip():
            raise ValueError("App slug must be non-empty")
        if "REPLACE_WITH" in self.slug.upper():
            raise ValueError("App slug contains a placeholder")
        for field_name in ("app_id", "installation_id"):
            value = getattr(self, field_name)
            if isinstance(value, bool):
                raise ValueError(f"{field_name} must be a positive integer string")
            text = str(value).strip() if isinstance(value, (str, int)) else ""
            if _DIGITS_RE.fullmatch(text) is None:
                raise ValueError(f"{field_name} must be a positive integer string")
            if isinstance(value, int):
                object.__setattr__(self, field_name, text)
        if not isinstance(self.private_key_reference, SecretReference):
            raise ValueError("private_key_reference must be a SecretReference")
        if not isinstance(self.source, str) or _SOURCE_RE.fullmatch(self.source) is None:
            raise ValueError("App identity source must be a safe label")


def _safe_reason(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        return "invalid"
    text = " ".join(value.split())[:160]
    return text or "invalid"


def _identity_value_entry(
    name: str, value: str, source: str
) -> SecretMappingEntry:
    text = value.strip() if isinstance(value, str) else ""
    if not text or "REPLACE_WITH" in text.upper() or _DIGITS_RE.fullmatch(text) is None:
        return SecretMappingEntry(
            name=name,
            source=source,
            available=False,
            reason="invalid or placeholder identity metadata",
        )
    material = SecretMaterial(name=name, source=source, value=text)
    return SecretMappingEntry(
        name=name, source=source, available=True, material=material
    )


def _stored_secret_entry(
    name: str,
    reference: SecretReference | None,
    secret_reader: Callable[[SecretReference], str | None] | None,
    *,
    missing_reference_reason: str,
) -> SecretMappingEntry:
    source = "local-secret-store"
    if reference is None:
        return SecretMappingEntry(
            name=name,
            source="missing",
            available=False,
            reason=missing_reference_reason,
        )
    if secret_reader is None:
        return SecretMappingEntry(
            name=name,
            source=source,
            available=False,
            reason="local secret store is not readable",
        )
    try:
        value = secret_reader(reference)
    except Exception:
        return SecretMappingEntry(
            name=name,
            source=source,
            available=False,
            reason="secret could not be read from the local store",
        )
    if not isinstance(value, str) or not value.strip():
        return SecretMappingEntry(
            name=name,
            source=source,
            available=False,
            reason="missing from the local secret store",
        )
    if "REPLACE_WITH" in value.upper():
        return SecretMappingEntry(
            name=name,
            source=source,
            available=False,
            reason="placeholder secret value",
        )
    material = SecretMaterial(name=name, source=source, value=value)
    return SecretMappingEntry(
        name=name, source=source, available=True, material=material
    )


def build_admission_secret_mapping(
    apps: Mapping[str, AdmissionAppIdentity],
    *,
    secret_reader: Callable[[SecretReference], str | None] | None,
    signing_references: Mapping[str, SecretReference | None] | None = None,
) -> tuple[SecretMappingEntry, ...]:
    """Map the ten admission secret names to metadata or local SecretStore refs."""

    if not isinstance(apps, Mapping) or any(
        role not in apps for role in APP_SECRET_NAMES
    ):
        raise EnvironmentSyncError(
            "environment.identity_missing",
            "both adjudicator and merger App identities are required",
        )
    for role in APP_SECRET_NAMES:
        if not isinstance(apps[role], AdmissionAppIdentity):
            raise EnvironmentSyncError(
                "environment.identity_missing",
                "both adjudicator and merger App identities are required",
            )
    references: dict[str, SecretReference | None] = dict(
        DEFAULT_SIGNING_SECRET_REFERENCES
    )
    if signing_references is not None:
        if not isinstance(signing_references, Mapping):
            raise EnvironmentSyncError(
                "environment.config_invalid",
                "signing secret references must be a mapping",
            )
        for name, reference in signing_references.items():
            if name not in ADMISSION_SIGNING_SECRET_NAMES:
                raise EnvironmentSyncError(
                    "environment.config_invalid",
                    "unknown signing secret reference name",
                )
            if reference is not None and not isinstance(reference, SecretReference):
                raise EnvironmentSyncError(
                    "environment.config_invalid",
                    "signing secret references must be SecretReference values",
                )
            references[name] = reference

    entries: dict[str, SecretMappingEntry] = {}
    for role in ("adjudicator", "merger"):
        identity = apps[role]
        names = APP_SECRET_NAMES[role]
        entries[names["app_id"]] = _identity_value_entry(
            names["app_id"], identity.app_id, identity.source
        )
        entries[names["installation_id"]] = _identity_value_entry(
            names["installation_id"], identity.installation_id, identity.source
        )
        entries[names["private_key"]] = _stored_secret_entry(
            names["private_key"],
            identity.private_key_reference,
            secret_reader,
            missing_reference_reason="no local private-key reference",
        )
    for name in ADMISSION_SIGNING_SECRET_NAMES:
        entries[name] = _stored_secret_entry(
            name,
            references.get(name),
            secret_reader,
            missing_reference_reason="no local secret reference configured",
        )
    return tuple(entries[name] for name in ADMISSION_SECRET_NAMES)


@runtime_checkable
class EnvironmentAdminTransport(Protocol):
    """The non-secret surface the environment sync state machine needs."""

    host: str

    def auth_status(self, repository: str) -> AdminAuthStatus:
        ...

    def get_environment(
        self, repository: str, environment: str
    ) -> EnvironmentState | None:
        ...

    def configure_environment(
        self,
        repository: str,
        environment: str,
        *,
        can_admins_bypass: bool,
        protected_branches: bool,
        custom_branch_policies: bool,
    ) -> None:
        ...

    def list_branch_policies(
        self, repository: str, environment: str
    ) -> tuple[DeploymentBranchPolicy, ...]:
        ...

    def add_branch_policy(
        self, repository: str, environment: str, branch: str
    ) -> None:
        ...

    def delete_branch_policy(
        self, repository: str, environment: str, policy_id: int
    ) -> None:
        ...

    def list_secret_names(self, repository: str, environment: str) -> frozenset[str]:
        ...

    def set_environment_secret(
        self, repository: str, environment: str, name: str, value: str
    ) -> None:
        ...


@dataclass(frozen=True)
class EnvironmentSyncPlan:
    """A read-only plan plus internal material needed to apply it."""

    host: str
    repository: str
    environment: str
    branch: str
    environment_exists: bool
    environment_action: str
    environment_state: EnvironmentState | None
    branch_policies_current: tuple[DeploymentBranchPolicy, ...]
    branch_policies_add: tuple[str, ...]
    branch_policies_remove: tuple[int, ...]
    secret_entries: tuple[SecretMappingEntry, ...]
    plan_digest: str

    def __post_init__(self) -> None:
        if self.environment_action not in {"create", "update", "unchanged"}:
            raise ValueError("invalid environment action")
        if len(self.secret_entries) != len(ADMISSION_SECRET_NAMES):
            raise ValueError("secret mapping must contain every admission secret")
        if tuple(entry.name for entry in self.secret_entries) != ADMISSION_SECRET_NAMES:
            raise ValueError("secret mapping names are not the exact admission allowlist")

    @property
    def available_secret_names(self) -> tuple[str, ...]:
        return tuple(entry.name for entry in self.secret_entries if entry.available)

    @property
    def missing_secret_names(self) -> tuple[str, ...]:
        return tuple(entry.name for entry in self.secret_entries if not entry.available)

    @property
    def missing_required_app_names(self) -> tuple[str, ...]:
        missing = set(self.missing_secret_names)
        return tuple(name for name in ADMISSION_APP_SECRET_NAMES if name in missing)

    @property
    def materials(self) -> tuple[SecretMaterial, ...]:
        return tuple(
            entry.material for entry in self.secret_entries if entry.material is not None
        )


def _validate_repository(repository: object) -> str:
    if not isinstance(repository, str) or _REPOSITORY_RE.fullmatch(repository) is None:
        raise EnvironmentSyncError(
            "environment.repository_invalid",
            "repository must be an owner/name path",
        )
    return repository


def _validate_environment(environment: object) -> str:
    if (
        not isinstance(environment, str)
        or _ENVIRONMENT_RE.fullmatch(environment) is None
        or environment != ADMISSION_ENVIRONMENT
    ):
        raise EnvironmentSyncError(
            "environment.name_mismatch",
            "environment sync only targets the admission environment",
        )
    return environment


def _validate_branch(branch: object) -> str:
    if (
        not isinstance(branch, str)
        or _BRANCH_RE.fullmatch(branch) is None
        or branch.startswith(("-", "/", "."))
        or branch.endswith(("/", "."))
        or ".." in branch
        or "//" in branch
    ):
        raise EnvironmentSyncError(
            "environment.branch_mismatch",
            "deployment branch must be a safe protected branch name",
        )
    return branch


def _validate_entries(
    secret_entries: object,
) -> tuple[SecretMappingEntry, ...]:
    if isinstance(secret_entries, (str, bytes)) or not isinstance(
        secret_entries, (list, tuple)
    ):
        raise EnvironmentSyncError(
            "environment.secret_mapping_invalid",
            "secret mapping must be a sequence of admission secret entries",
        )
    by_name: dict[str, SecretMappingEntry] = {}
    for entry in secret_entries:
        if not isinstance(entry, SecretMappingEntry):
            raise EnvironmentSyncError(
                "environment.secret_mapping_invalid",
                "secret mapping entries are invalid",
            )
        if entry.name in by_name:
            raise EnvironmentSyncError(
                "environment.secret_mapping_invalid",
                "secret mapping contains a duplicate name",
            )
        by_name[entry.name] = entry
    if set(by_name) != set(ADMISSION_SECRET_NAMES):
        raise EnvironmentSyncError(
            "environment.secret_mapping_invalid",
            "secret mapping must name exactly the ten admission secrets",
        )
    return tuple(by_name[name] for name in ADMISSION_SECRET_NAMES)


def _transport_call(label: str, action: Callable[[], Any]) -> Any:
    try:
        return action()
    except EnvironmentSyncError:
        raise
    except Exception:
        raise EnvironmentSyncError(
            "environment.transport_failed",
            f"local environment admin transport failed during {label}",
        ) from None


def _safe_policies(policies: object) -> tuple[DeploymentBranchPolicy, ...]:
    if isinstance(policies, (str, bytes)) or not isinstance(policies, Iterable):
        raise EnvironmentSyncError(
            "environment.transport_failed",
            "local environment admin transport returned invalid branch policies",
        )
    items: list[DeploymentBranchPolicy] = []
    for item in policies:
        if not isinstance(item, DeploymentBranchPolicy):
            raise EnvironmentSyncError(
                "environment.transport_failed",
                "local environment admin transport returned invalid branch policies",
            )
        items.append(item)
    return tuple(items)


def _safe_secret_names(names: object) -> frozenset[str]:
    if isinstance(names, (str, bytes)) or not isinstance(names, Iterable):
        raise EnvironmentSyncError(
            "environment.transport_failed",
            "local environment admin transport returned invalid secret names",
        )
    items: set[str] = set()
    for item in names:
        if not isinstance(item, str) or not item:
            raise EnvironmentSyncError(
                "environment.transport_failed",
                "local environment admin transport returned invalid secret names",
            )
        items.add(item)
    return frozenset(items)


def _plan_digest(
    *,
    host: str,
    repository: str,
    environment: str,
    branch: str,
    environment_exists: bool,
    environment_action: str,
    environment_state: EnvironmentState | None,
    branch_policies_current: tuple[DeploymentBranchPolicy, ...],
    branch_policies_add: tuple[str, ...],
    branch_policies_remove: tuple[int, ...],
    secret_entries: tuple[SecretMappingEntry, ...],
) -> str:
    payload = {
        "schema": "change-harness/environment-sync-plan/v0.1",
        "host": host,
        "repository": repository,
        "environment": environment,
        "branch": branch,
        "environment_exists": environment_exists,
        "environment_action": environment_action,
        "environment_state": (
            {
                "name": environment_state.name,
                "can_admins_bypass": environment_state.can_admins_bypass,
                "protected_branches": environment_state.protected_branches,
                "custom_branch_policies": environment_state.custom_branch_policies,
            }
            if environment_state is not None
            else None
        ),
        "branch_policies": [
            {"id": policy.id, "name": policy.name, "type": policy.type}
            for policy in branch_policies_current
        ],
        "branch_policies_add": list(branch_policies_add),
        "branch_policies_remove": list(branch_policies_remove),
        "secret_entries": [
            entry.public_dict() for entry in secret_entries
        ],
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def resolve_environment_sync_plan(
    transport: EnvironmentAdminTransport,
    *,
    repository: str,
    branch: str,
    environment: str = ADMISSION_ENVIRONMENT,
    secret_entries: tuple[SecretMappingEntry, ...] | list[SecretMappingEntry],
) -> EnvironmentSyncPlan:
    """Read remote state and build a no-write, value-free plan."""

    target_repository = _validate_repository(repository)
    target_environment = _validate_environment(environment)
    target_branch = _validate_branch(branch)
    entries = _validate_entries(secret_entries)
    host = getattr(transport, "host", "github")
    if not isinstance(host, str) or not host:
        raise EnvironmentSyncError(
            "environment.transport_failed",
            "local environment admin transport has no host identifier",
        )

    auth = _transport_call(
        "authentication check",
        lambda: transport.auth_status(target_repository),
    )
    if not isinstance(auth, AdminAuthStatus):
        raise EnvironmentSyncError(
            "environment.transport_failed",
            "local environment admin transport returned invalid authentication state",
        )
    if not auth.authenticated:
        raise EnvironmentSyncError(
            "environment.not_authenticated",
            "no authenticated local GitHub credential was found",
        )
    if not isinstance(auth.repository, str) or not auth.repository.strip():
        raise EnvironmentSyncError(
            "environment.repository_not_found",
            "the authenticated credential cannot read the target repository",
        )
    if auth.repository.strip().lower() != target_repository.lower():
        raise EnvironmentSyncError(
            "environment.repository_mismatch",
            "the authenticated credential resolves to a different repository",
        )

    state = _transport_call(
        "environment read",
        lambda: transport.get_environment(target_repository, target_environment),
    )
    if state is not None and not isinstance(state, EnvironmentState):
        raise EnvironmentSyncError(
            "environment.transport_failed",
            "local environment admin transport returned invalid environment state",
        )
    environment_exists = state is not None
    if state is None:
        environment_action = "create"
    elif (
        state.can_admins_bypass is False
        and state.protected_branches is False
        and state.custom_branch_policies is True
    ):
        environment_action = "unchanged"
    else:
        environment_action = "update"

    current_policies = _safe_policies(
        _transport_call(
            "branch policy read",
            lambda: transport.list_branch_policies(
                target_repository, target_environment
            ),
        )
    )
    kept = False
    remove_ids: list[int] = []
    for policy in current_policies:
        if (
            policy.name == target_branch
            and policy.type == "branch"
            and not kept
        ):
            kept = True
        else:
            remove_ids.append(policy.id)
    add_branches: tuple[str, ...] = () if kept else (target_branch,)
    remove = tuple(sorted(set(remove_ids)))

    digest = _plan_digest(
        host=host,
        repository=target_repository,
        environment=target_environment,
        branch=target_branch,
        environment_exists=environment_exists,
        environment_action=environment_action,
        environment_state=state,
        branch_policies_current=current_policies,
        branch_policies_add=add_branches,
        branch_policies_remove=remove,
        secret_entries=entries,
    )
    return EnvironmentSyncPlan(
        host=host,
        repository=target_repository,
        environment=target_environment,
        branch=target_branch,
        environment_exists=environment_exists,
        environment_action=environment_action,
        environment_state=state,
        branch_policies_current=current_policies,
        branch_policies_add=add_branches,
        branch_policies_remove=remove,
        secret_entries=entries,
        plan_digest=digest,
    )


def _plan_document(
    plan: EnvironmentSyncPlan,
    *,
    preview: bool,
    status: str,
    written_secret_names: tuple[str, ...] = (),
    environment_written: bool = False,
    branch_policies_changed: bool = False,
) -> dict[str, Any]:
    missing_required = plan.missing_required_app_names
    missing = plan.missing_secret_names
    can_confirm = not missing_required
    blockers: list[str] = []
    if missing_required:
        blockers.append(
            "required App environment secrets are missing from the local secret store: "
            + ", ".join(missing_required)
        )
    state = plan.environment_state
    environment_actions: list[str] = []
    if preview:
        if plan.environment_action == "create":
            environment_actions.append("create admission environment")
        elif plan.environment_action == "update":
            environment_actions.append(
                "update admission environment to disable admin bypass and use custom deployment branch policy"
            )
        for branch_name in plan.branch_policies_add:
            environment_actions.append(
                f"add deployment branch policy {branch_name}"
            )
        for policy_id in plan.branch_policies_remove:
            environment_actions.append(
                f"remove deployment branch policy {policy_id}"
            )
        for name in plan.available_secret_names:
            environment_actions.append(f"set environment secret {name}")
        status = "planned"
    document: dict[str, Any] = {
        "schema": ENVIRONMENT_SYNC_SCHEMA,
        "preview": preview,
        "host": plan.host,
        "repository": plan.repository,
        "environment": plan.environment,
        "deployment_branch": plan.branch,
        "branch": plan.branch,
        "status": status,
        "environment_exists": plan.environment_exists,
        "environment_action": plan.environment_action,
        "environment_state": (
            {
                "name": state.name,
                "can_admins_bypass": state.can_admins_bypass,
                "protected_branches": state.protected_branches,
                "custom_branch_policies": state.custom_branch_policies,
            }
            if state is not None
            else None
        ),
        "branch_policies": {
            "required": plan.branch,
            "current": [
                {"id": policy.id, "name": policy.name, "type": policy.type}
                for policy in plan.branch_policies_current
            ],
            "add": list(plan.branch_policies_add),
            "remove": list(plan.branch_policies_remove),
            "action": (
                "unchanged"
                if not plan.branch_policies_add and not plan.branch_policies_remove
                else "update"
            ),
        },
        "secret_mapping": [entry.public_dict() for entry in plan.secret_entries],
        "available_secrets": list(plan.available_secret_names),
        "missing_secrets": list(missing),
        "written_secret_names": list(written_secret_names),
        "environment_written": environment_written,
        "branch_policies_changed": branch_policies_changed,
        "environment_actions": environment_actions,
        "complete": not missing and not preview,
        "can_confirm": can_confirm,
        "blockers": blockers,
        "plan_digest": plan.plan_digest,
        "protected": False,
        "verified": False,
        "protection_claimed": False,
        "note": (
            "Preview is read-only; confirmation writes only the mapped secrets and "
            "environment policy, never claims protection or verification, and "
            "never returns secret values."
        ),
    }
    return document


def preview_environment_sync(
    transport: EnvironmentAdminTransport,
    *,
    repository: str,
    branch: str,
    environment: str = ADMISSION_ENVIRONMENT,
    secret_entries: tuple[SecretMappingEntry, ...] | list[SecretMappingEntry],
) -> dict[str, Any]:
    """Return a read-only value-free preview document."""

    plan = resolve_environment_sync_plan(
        transport,
        repository=repository,
        branch=branch,
        environment=environment,
        secret_entries=secret_entries,
    )
    return _plan_document(plan, preview=True, status="planned")


def confirm_environment_sync(
    transport: EnvironmentAdminTransport,
    *,
    repository: str,
    branch: str,
    environment: str = ADMISSION_ENVIRONMENT,
    secret_entries: tuple[SecretMappingEntry, ...] | list[SecretMappingEntry],
    expected_digest: str | None = None,
) -> dict[str, Any]:
    """Apply the previewed plan idempotently and return a value-free result."""

    plan = resolve_environment_sync_plan(
        transport,
        repository=repository,
        branch=branch,
        environment=environment,
        secret_entries=secret_entries,
    )
    if expected_digest is not None and plan.plan_digest != expected_digest:
        raise EnvironmentSyncError(
            "environment.preview_stale",
            "the environment sync plan changed; run preview again before confirming",
        )
    missing_required = plan.missing_required_app_names
    if missing_required:
        raise EnvironmentSyncError(
            "environment.missing_secret",
            "required App environment secrets are missing from the local secret store: "
            + ", ".join(missing_required),
        )

    environment_written = False
    if plan.environment_action in {"create", "update"}:
        _transport_call(
            "environment update",
            lambda: transport.configure_environment(
                plan.repository,
                plan.environment,
                can_admins_bypass=False,
                protected_branches=False,
                custom_branch_policies=True,
            ),
        )
        environment_written = True

    branch_policies_changed = False
    for branch_name in plan.branch_policies_add:
        _transport_call(
            f"deployment branch policy add for {branch_name}",
            partial(
                transport.add_branch_policy,
                plan.repository,
                plan.environment,
                branch_name,
            ),
        )
        branch_policies_changed = True
    for policy_id in plan.branch_policies_remove:
        _transport_call(
            f"deployment branch policy removal for {policy_id}",
            partial(
                transport.delete_branch_policy,
                plan.repository,
                plan.environment,
                policy_id,
            ),
        )
        branch_policies_changed = True

    written: list[str] = []
    for entry in plan.secret_entries:
        if not entry.available:
            continue
        material = entry.material
        if material is None:
            raise EnvironmentSyncError(
                "environment.secret_mapping_invalid",
                "available secret entry has no material",
            )
        _transport_call(
            f"environment secret write for {entry.name}",
            partial(
                transport.set_environment_secret,
                plan.repository,
                plan.environment,
                material.name,
                material.value,
            ),
        )
        written.append(entry.name)

    present = _safe_secret_names(
        _transport_call(
            "environment secret name verification",
            lambda: transport.list_secret_names(
                plan.repository, plan.environment
            ),
        )
    )
    if not set(written).issubset(present):
        raise EnvironmentSyncError(
            "environment.verification_failed",
            "GitHub did not confirm every written environment secret name",
        )

    if environment_written:
        current = _transport_call(
            "environment verification",
            lambda: transport.get_environment(
                plan.repository, plan.environment
            ),
        )
        if (
            not isinstance(current, EnvironmentState)
            or current.can_admins_bypass is not False
            or current.protected_branches is not False
            or current.custom_branch_policies is not True
        ):
            raise EnvironmentSyncError(
                "environment.verification_failed",
                "GitHub did not confirm the admission environment settings",
            )

    if branch_policies_changed:
        policies_now = _safe_policies(
            _transport_call(
                "deployment branch policy verification",
                lambda: transport.list_branch_policies(
                    plan.repository, plan.environment
                ),
            )
        )
        entries_now = {(policy.name, policy.type) for policy in policies_now}
        if len(policies_now) != 1 or entries_now != {(plan.branch, "branch")}:
            raise EnvironmentSyncError(
                "environment.verification_failed",
                "GitHub did not confirm the exact deployment branch policy",
            )

    missing = plan.missing_secret_names
    status = "synced" if not missing else "partial"
    document = _plan_document(
        plan,
        preview=False,
        status=status,
        written_secret_names=tuple(written),
        environment_written=environment_written,
        branch_policies_changed=branch_policies_changed,
    )
    return document


__all__ = [
    "ADMISSION_APP_SECRET_NAMES",
    "ADMISSION_ENVIRONMENT",
    "ADMISSION_SECRET_NAMES",
    "ADMISSION_SIGNING_SECRET_NAMES",
    "APP_SECRET_NAMES",
    "AdminAuthStatus",
    "AdmissionAppIdentity",
    "DEFAULT_SIGNING_SECRET_REFERENCES",
    "DeploymentBranchPolicy",
    "ENVIRONMENT_SYNC_RECORD_SCHEMA",
    "ENVIRONMENT_SYNC_SCHEMA",
    "ENVIRONMENT_SYNC_STATUS_SCHEMA",
    "EnvironmentAdminTransport",
    "EnvironmentState",
    "EnvironmentSyncError",
    "EnvironmentSyncPlan",
    "SecretMappingEntry",
    "SecretMaterial",
    "build_admission_secret_mapping",
    "confirm_environment_sync",
    "preview_environment_sync",
    "resolve_environment_sync_plan",
]
