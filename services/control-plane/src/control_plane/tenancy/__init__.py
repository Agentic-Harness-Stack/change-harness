"""Single-tenant authorization binding for the control plane.

The Remote UI is deliberately not a multi-tenant router.  One deployment owns
one :class:`TenantBinding`: a tenant id, a provider, exactly one repository or
project target, and the operator account allowed to use that target.  A
verified session is accepted only when its tenant, operator, and requested
repository/project all equal the binding; wildcard targets are rejected at
construction and at authorization time.

The module is pure: it performs no I/O and depends only on the standard
library.  It accepts either the :class:`control_plane.auth.Session` object or a
plain mapping of claims, so callers can keep the token verification and the
tenant decision separate.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

KNOWN_PROVIDERS = ("github", "gitlab", "gerrit")

TENANT_ID_ENV = (
    "CHANGE_HARNESS_TENANT_ID",
    "CONTROL_PLANE_TENANT_ID",
    "TENANT_ID",
)
TENANT_PROVIDER_ENV = (
    "CHANGE_HARNESS_TENANT_PROVIDER",
    "CONTROL_PLANE_TENANT_PROVIDER",
    "TENANT_PROVIDER",
)
OPERATOR_ID_ENV = (
    "CHANGE_HARNESS_OPERATOR_ID",
    "CONTROL_PLANE_OPERATOR_ID",
    "OPERATOR_ID",
)
EXPECTED_REPO_ENV = (
    "CHANGE_HARNESS_EXPECTED_REPO",
    "CHANGE_HARNESS_GITHUB_EXPECTED_REPO",
    "CONTROL_PLANE_EXPECTED_REPO",
    "EXPECTED_REPO",
)
EXPECTED_PROJECT_ENV = (
    "CHANGE_HARNESS_EXPECTED_PROJECT",
    "CHANGE_HARNESS_GITLAB_EXPECTED_PROJECT",
    "CHANGE_HARNESS_GERRIT_EXPECTED_PROJECT",
    "CONTROL_PLANE_EXPECTED_PROJECT",
    "EXPECTED_PROJECT",
)

_TARGET_RE = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
_TENANT_KEYS = ("tenant_id", "tenant", "tid")
_OPERATOR_KEYS = ("operator_id", "operator", "sub", "actor")
_PROVIDER_KEYS = ("provider", "host")
_EXPIRY_KEYS = ("expires_at", "exp", "expiry")
_TARGET_KEYS = ("repo", "repository", "project", "target")


class TenantError(ValueError):
    """Base class for single-tenant configuration/authorization failures."""


class TenantConfigurationError(TenantError):
    """The binding is missing a field, ambiguous, or uses a wildcard."""


class TenantAuthorizationError(TenantError):
    """A session is not authorized for this binding."""


class CrossTenantError(TenantAuthorizationError):
    """The session belongs to a different tenant."""


class ProviderMismatchError(TenantAuthorizationError):
    """The session provider does not match the binding."""


class OperatorMismatchError(TenantAuthorizationError):
    """The session operator is not the bound operator."""


class RepositoryMismatchError(TenantAuthorizationError):
    """The requested repository/project is not the bound target."""


class ProjectMismatchError(RepositoryMismatchError):
    """Alias with a project-oriented name for the same exact-match refusal."""


class TenantSessionError(TenantAuthorizationError):
    """A session claim used by the tenant decision is invalid."""


class SessionExpiredError(TenantSessionError):
    """The session carries an expiry that has passed."""


def _lookup(environ: Mapping[str, str], names: tuple[str, ...]) -> str | None:
    for name in names:
        value = environ.get(name)
        if isinstance(value, str) and value.strip():
            return value
    return None


def _require_token(value: object, label: str) -> str:
    if not isinstance(value, str) or not value or value.strip() != value:
        raise TenantConfigurationError(f"{label} is required")
    if any(character in "*?" for character in value):
        raise TenantConfigurationError(f"{label} must not contain a wildcard")
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise TenantConfigurationError(f"{label} contains a control character")
    return value


def _require_target(value: object, label: str) -> str:
    text = _require_token(value, label)
    if "\\" in text or text.startswith("/") or text.endswith("/"):
        raise TenantConfigurationError(f"{label} is not a valid target")
    if "//" in text:
        raise TenantConfigurationError(f"{label} is not a valid target")
    if any(segment in {".", ".."} for segment in text.split("/")):
        raise TenantConfigurationError(f"{label} is not a valid target")
    if _TARGET_RE.fullmatch(text) is None:
        raise TenantConfigurationError(f"{label} is not a valid target")
    return text


def _normalize_provider(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TenantConfigurationError("tenant provider is required")
    provider = value.strip().casefold()
    if provider not in KNOWN_PROVIDERS:
        raise TenantConfigurationError("tenant provider is not supported")
    return provider


def _as_epoch(value: object | None = None) -> int:
    if value is None:
        return int(datetime.now(UTC).timestamp())
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return int(moment.timestamp())
    if isinstance(value, bool):
        raise TenantSessionError("session expiry is invalid")
    if isinstance(value, (int, float)):
        if value != value or value in (float("inf"), float("-inf")):
            raise TenantSessionError("session expiry is invalid")
        return int(value)
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise TenantSessionError("session expiry is invalid") from None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return int(moment.timestamp())
    raise TenantSessionError("session expiry is invalid")


def _mapping_claim(
    values: Mapping[object, object], keys: tuple[str, ...]
) -> object | None:
    for key in keys:
        if key in values:
            return values[key]
    return None


def _session_mapping(session: object) -> Mapping[object, object]:
    if isinstance(session, Mapping):
        base: Mapping[object, object] = session
    else:
        to_dict = getattr(session, "to_dict", None)
        if callable(to_dict):
            converted = to_dict()
            if isinstance(converted, Mapping):
                base = converted
            else:
                base = {}
        elif session is not None:
            base = {
                name: getattr(session, name)
                for name in (
                    "tenant_id",
                    "tenant",
                    "operator_id",
                    "operator",
                    "provider",
                    "expires_at",
                    "exp",
                    "expiry",
                )
                if hasattr(session, name)
            }
        else:
            base = {}
    claims = base.get("claims") if isinstance(base, Mapping) else None
    if isinstance(claims, Mapping):
        merged: dict[object, object] = dict(base)
        merged.update(claims)
        return merged
    return base


def _claim_text(
    values: Mapping[object, object],
    keys: tuple[str, ...],
    label: str,
) -> str | None:
    value = _mapping_claim(values, keys)
    if value is None:
        return None
    if not isinstance(value, str) or not value or value.strip() != value:
        raise TenantSessionError(f"session {label} is invalid")
    return value


def _target_from(value: object) -> str:
    if isinstance(value, str):
        return _require_target(value, "required repository")
    if isinstance(value, Mapping):
        candidate = _mapping_claim(value, _TARGET_KEYS)
        if isinstance(candidate, str):
            return _require_target(candidate, "required repository")
    for name in _TARGET_KEYS:
        candidate = getattr(value, name, None)
        if isinstance(candidate, str):
            return _require_target(candidate, "required repository")
    raise RepositoryMismatchError("required repository is missing")


@dataclass(frozen=True)
class TenantBinding:
    """Exactly one tenant, provider, target, and operator.

    ``repo`` is the GitHub ``owner/repo`` or another provider's repository
    path; ``project`` is the GitLab/Gerrit project path.  Supplying both is
    allowed only when they are the same value.  There is no wildcard target.
    """

    tenant_id: str
    provider: str
    repo: str | None = None
    operator_id: str | None = None
    project: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "tenant_id", _require_token(self.tenant_id, "tenant id")
        )
        object.__setattr__(self, "provider", _normalize_provider(self.provider))
        if self.operator_id is not None:
            object.__setattr__(
                self,
                "operator_id",
                _require_token(self.operator_id, "operator id"),
            )
        targets: list[str] = []
        if self.repo is not None:
            repo = _require_target(self.repo, "tenant repository")
            object.__setattr__(self, "repo", repo)
            targets.append(repo)
        if self.project is not None:
            project = _require_target(self.project, "tenant project")
            object.__setattr__(self, "project", project)
            targets.append(project)
        if not targets:
            raise TenantConfigurationError(
                "tenant binding requires a repository or project"
            )
        if len(set(targets)) != 1:
            raise TenantConfigurationError(
                "tenant binding has more than one target"
            )

    @property
    def target(self) -> str:
        return self.repo if self.repo is not None else str(self.project)

    @property
    def expected_repo(self) -> str:
        return self.target

    @property
    def expected_project(self) -> str:
        return self.target

    @property
    def is_wildcard(self) -> bool:
        return False

    def matches_target(self, required_repo: object) -> bool:
        try:
            return _target_from(required_repo) == self.target
        except TenantError:
            return False

    def authorize_session(
        self,
        session: object,
        required_repo: object,
        *,
        now: object | None = None,
        required_provider: str | None = None,
    ) -> bool:
        claims = _session_mapping(session)
        tenant = _claim_text(claims, _TENANT_KEYS, "tenant id")
        operator = _claim_text(claims, _OPERATOR_KEYS, "operator id")
        provider = _claim_text(claims, _PROVIDER_KEYS, "provider")
        target = _target_from(required_repo)
        required = (
            _normalize_provider(required_provider)
            if required_provider is not None
            else self.provider
        )
        if tenant is None:
            raise TenantSessionError("session tenant id is missing")
        if operator is None:
            raise TenantSessionError("session operator id is missing")
        if "*" in tenant or "?" in tenant or "*" in operator or "?" in operator:
            raise TenantAuthorizationError(
                "session claims must not contain a wildcard"
            )
        expiry_present = any(key in claims for key in _EXPIRY_KEYS)
        expiry = _mapping_claim(claims, _EXPIRY_KEYS)
        if expiry_present and expiry is None:
            raise TenantSessionError("session expiry is invalid")
        if expiry is not None and _as_epoch(now) >= _as_epoch(expiry):
            raise SessionExpiredError("session has expired")
        if tenant != self.tenant_id:
            raise CrossTenantError(
                "session tenant does not match the single-tenant binding"
            )
        if provider is not None and provider.casefold() != required:
            raise ProviderMismatchError(
                "session provider does not match the single-tenant binding"
            )
        if self.operator_id is not None and operator != self.operator_id:
            raise OperatorMismatchError(
                "session operator does not match the single-tenant binding"
            )
        if target != self.target:
            raise RepositoryMismatchError(
                "requested repository/project does not match the binding"
            )
        return True

    def authorize(
        self,
        session: object,
        required_repo: object,
        *,
        now: object | None = None,
        required_provider: str | None = None,
    ) -> bool:
        return self.authorize_session(
            session,
            required_repo,
            now=now,
            required_provider=required_provider,
        )

    @classmethod
    def from_env(
        cls, environ: Mapping[str, str] | None = None
    ) -> TenantBinding:
        env = os.environ if environ is None else environ
        tenant_id = _lookup(env, TENANT_ID_ENV) or ""
        repo = _lookup(env, EXPECTED_REPO_ENV)
        project = _lookup(env, EXPECTED_PROJECT_ENV)
        provider = _lookup(env, TENANT_PROVIDER_ENV)
        if provider is None:
            provider = "github" if repo is not None else "gitlab"
        return cls(
            tenant_id=tenant_id,
            provider=provider,
            repo=repo,
            operator_id=_lookup(env, OPERATOR_ID_ENV),
            project=project,
        )


Tenant = TenantBinding
TenantConfig = TenantBinding
SingleTenantBinding = TenantBinding


class SingleTenantAuthorizer:
    """A thin object wrapper around one immutable binding."""

    def __init__(self, binding: TenantBinding) -> None:
        if not isinstance(binding, TenantBinding):
            raise TenantConfigurationError(
                "binding must be a TenantBinding instance"
            )
        self.binding = binding

    def authorize_session(
        self,
        session: object,
        required_repo: object,
        *,
        now: object | None = None,
        required_provider: str | None = None,
    ) -> bool:
        return self.binding.authorize_session(
            session,
            required_repo,
            now=now,
            required_provider=required_provider,
        )

    def authorize(
        self,
        session: object,
        required_repo: object,
        *,
        now: object | None = None,
        required_provider: str | None = None,
    ) -> bool:
        return self.binding.authorize_session(
            session,
            required_repo,
            now=now,
            required_provider=required_provider,
        )


def authorize_session(
    *args: object,
    session: object | None = None,
    required_repo: object | None = None,
    binding: TenantBinding | None = None,
    tenant: TenantBinding | None = None,
    now: object | None = None,
    required_provider: str | None = None,
) -> bool:
    """Authorize a session against a binding.

    Accepted forms::

        authorize_session(session, required_repo, binding=binding)
        authorize_session(session, required_repo, tenant=binding)
        authorize_session(binding, session, required_repo)

    Any other shape, or no binding at all, fails closed.
    """

    chosen = binding if binding is not None else tenant
    if len(args) == 3:
        first, second, third = args
        if isinstance(first, TenantBinding):
            chosen = first
            session, required_repo = second, third
        elif isinstance(third, TenantBinding):
            chosen = third
            session, required_repo = first, second
        else:
            raise TenantConfigurationError(
                "authorize_session requires a TenantBinding"
            )
    elif len(args) == 2:
        session, required_repo = args
    elif len(args) == 0 and session is not None and required_repo is not None:
        pass
    else:
        raise TenantConfigurationError(
            "authorize_session expects a session and a required repository"
        )
    if not isinstance(chosen, TenantBinding):
        raise TenantConfigurationError(
            "a single-tenant binding is required for authorization"
        )
    return chosen.authorize_session(
        session,
        required_repo,
        now=now,
        required_provider=required_provider,
    )


authorize = authorize_session


__all__ = [
    "CrossTenantError",
    "EXPECTED_PROJECT_ENV",
    "EXPECTED_REPO_ENV",
    "KNOWN_PROVIDERS",
    "OPERATOR_ID_ENV",
    "OperatorMismatchError",
    "ProjectMismatchError",
    "ProviderMismatchError",
    "RepositoryMismatchError",
    "SessionExpiredError",
    "SingleTenantAuthorizer",
    "SingleTenantBinding",
    "TENANT_ID_ENV",
    "TENANT_PROVIDER_ENV",
    "Tenant",
    "TenantAuthorizationError",
    "TenantBinding",
    "TenantConfig",
    "TenantConfigurationError",
    "TenantError",
    "TenantSessionError",
    "authorize",
    "authorize_session",
]
