"""GitHub App Manifest identity provisioner.

GitHub is the first host with a real create/consent API. The manifest flow
prefills the App permissions and creates the App after a human consent click.
The callback returns a one-time code that is exchanged for the App ID, private
key, client secret, and webhook secret.

Two platform facts shape this adapter:

* GitHub has no endpoint that installs an App onto a repository. The adapter
  stops at ``created`` and returns the install consent URL; a human must click
  Install. The install callback is then validated and recorded.
* The manifest conversion endpoint does not consume PKCE. The adapter still
  binds the loopback callback to the initiating process with an S256 verifier
  held in the local consent store; this prevents a cross-process callback race
  but is not presented as a GitHub OAuth PKCE exchange.

Credential material is written only to the injected :class:`SecretStore` and
the result carries :class:`SecretReference` pointers. App JWT signing and
installation-token minting stay behind the injected inspector/admin ports so
this module never needs a private key to verify permissions.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Protocol, runtime_checkable
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from .github_settings import (
    HttpTransport,
    HttpResponse,
    TransportError,
    UrllibHttpTransport,
)
from .identity import (
    BeginIdentity,
    ConsentError,
    ConsentStore,
    ConsentTransaction,
    HostCapabilities,
    IdentityCallback,
    IdentityRequest,
    IdentityResult,
    MERGE,
    MemoryConsentStore,
    MetadataValue,
    PUBLISH_VERDICT,
    PermissionGrant,
    READ_CHANGES,
    READ_CONTENTS,
    READ_METADATA,
    RoleProfile,
    SafeIdentityError,
    SecretReference,
    SecretStore,
    WRITE_CONTENTS,
    identity_secret_reference,
    new_consent_transaction,
    role_profile,
    validate_loopback_redirect,
    verify_grants,
)

GITHUB_API_BASE = "https://api.github.com"
GITHUB_WEB_BASE = "https://github.com"
MANIFEST_SCHEMA = "change-harness/github-app-manifest/v0.1"

ADJUDICATOR_APP_PERMISSIONS = MappingProxyType(
    {
        "checks": "write",
        "contents": "read",
        "metadata": "read",
        "pull_requests": "read",
    }
)
MERGER_APP_PERMISSIONS = MappingProxyType(
    {
        "actions": "read",
        "checks": "read",
        "contents": "write",
        "metadata": "read",
        "pull_requests": "write",
    }
)
_GITHUB_PERMISSION_LEVELS = frozenset({"read", "write", "admin"})
_SECRET_PURPOSES = ("private_key", "client_secret", "webhook_secret")


def github_permissions_for_role(role: str) -> Mapping[str, str]:
    """Return the prefilled GitHub repository permissions for a role."""

    normalized = role_profile(role).role
    if normalized == "adjudicator":
        return ADJUDICATOR_APP_PERMISSIONS
    return MERGER_APP_PERMISSIONS


def _permission_level(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("GitHub permission values must be strings")
    level = value.strip().lower()
    if level not in _GITHUB_PERMISSION_LEVELS:
        raise ValueError("GitHub permission values must be read, write, or admin")
    return "write" if level == "admin" else level


def github_grants(permissions: Mapping[str, object]) -> tuple[PermissionGrant, ...]:
    """Map GitHub repository permissions to the neutral capability model.

    Merge authority requires both ``contents: write`` and
    ``pull_requests: write``. ``checks: write`` maps only to verdict
    publication, so an App with one write scope cannot acquire the other role.
    """

    if not isinstance(permissions, Mapping):
        raise ValueError("permissions must be a mapping")
    checks = _permission_level(permissions.get("checks", "none"))
    contents = _permission_level(permissions.get("contents", "none"))
    pull_requests = _permission_level(permissions.get("pull_requests", "none"))
    metadata = _permission_level(permissions.get("metadata", "none"))

    def level(value: str) -> str:
        return value if value in {"read", "write"} else "none"

    publish = level(checks)
    read_contents = "read" if contents in {"read", "write"} else "none"
    write_contents = "write" if contents == "write" else "none"
    read_changes = level(pull_requests)
    merge = (
        "write"
        if contents == "write" and pull_requests == "write"
        else "none"
    )
    return (
        PermissionGrant(MERGE, merge),
        PermissionGrant(PUBLISH_VERDICT, publish),
        PermissionGrant(READ_CHANGES, read_changes),
        PermissionGrant(READ_CONTENTS, read_contents),
        PermissionGrant(READ_METADATA, level(metadata)),
        PermissionGrant(WRITE_CONTENTS, write_contents),
    )


def _with_query(uri: str, **params: str) -> str:
    parts = urlsplit(uri)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update(params)
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), "")
    )


def github_app_name(
    repository: str, role: str, app_name: str | None = None
) -> str:
    if app_name is not None:
        return app_name
    repository_name = repository.rsplit("/", 1)[-1]
    full = f"{repository_name}-change-harness-{role}"
    if len(full) <= 34:
        return full
    short_suffix = f"-ch-{role}"
    if len(short_suffix) >= 34:
        raise ValueError("GitHub App name is too long")
    return f"{repository_name[: 34 - len(short_suffix)].rstrip('-.')}{short_suffix}"


def _app_name(request: IdentityRequest, role: str) -> str:
    return github_app_name(request.repository, role, request.app_name)


@dataclass(frozen=True)
class GitHubAppManifest:
    """The prefilled manifest sent to GitHub's App creation page."""

    name: str
    homepage_url: str
    redirect_url: str
    setup_url: str
    permissions: Mapping[str, str]
    public: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("manifest name must be a non-empty string")
        if len(self.name.strip()) > 34:
            raise ValueError("manifest name must be at most 34 characters")
        homepage = self.homepage_url.strip()
        if not homepage.startswith("https://"):
            raise ValueError("homepage_url must use HTTPS")
        object.__setattr__(self, "homepage_url", homepage)
        object.__setattr__(
            self, "redirect_url", validate_loopback_redirect(self.redirect_url)
        )
        object.__setattr__(
            self, "setup_url", validate_loopback_redirect(self.setup_url)
        )
        permissions: dict[str, str] = {}
        for key, value in self.permissions.items():
            permission = str(key).strip()
            if not permission:
                raise ValueError("permission names must be non-empty")
            permissions[permission] = _permission_level(value)
        if not permissions:
            raise ValueError("manifest permissions must not be empty")
        object.__setattr__(self, "permissions", MappingProxyType(permissions))
        if not isinstance(self.public, bool):
            raise ValueError("public must be a bool")

    def to_payload(self) -> dict[str, object]:
        return {
            "name": self.name.strip(),
            "url": self.homepage_url,
            "redirect_url": self.redirect_url,
            "setup_url": self.setup_url,
            "public": self.public,
            "hook_attributes": {"url": self.homepage_url, "active": False},
            "default_permissions": dict(self.permissions),
            "default_events": [],
            "request_oauth_on_install": False,
            "setup_on_update": False,
        }


def build_github_manifest(
    role: str,
    request: IdentityRequest,
    *,
    state: str,
) -> GitHubAppManifest:
    """Generate the role-specific manifest with a state-bound setup URL."""

    profile = role_profile(role)
    if request.redirect_uri is None:
        raise ValueError("GitHub App onboarding requires a loopback redirect URI")
    if request.owner_kind not in {"user", "organization"}:
        raise ValueError("GitHub owner_kind must be user or organization")
    homepage = f"{GITHUB_WEB_BASE}/{request.repository}"
    setup_url = _with_query(
        request.redirect_uri, phase="install", state=state
    )
    return GitHubAppManifest(
        name=_app_name(request, profile.role),
        homepage_url=homepage,
        redirect_url=request.redirect_uri,
        setup_url=setup_url,
        permissions=github_permissions_for_role(profile.role),
    )


def build_manifest_create_action(
    *,
    owner: str | None,
    owner_kind: str,
    state: str,
) -> str:
    if owner_kind == "user":
        base = f"{GITHUB_WEB_BASE}/settings/apps/new"
    elif owner_kind == "organization":
        if not owner:
            raise ValueError("an organization owner is required")
        base = (
            f"{GITHUB_WEB_BASE}/organizations/"
            f"{quote(owner, safe='')}/settings/apps/new"
        )
    else:
        raise ValueError("owner_kind must be user or organization")
    return f"{base}?{urlencode({'state': state})}"


def build_manifest_create_url(
    manifest: GitHubAppManifest,
    *,
    owner: str | None,
    owner_kind: str,
    state: str,
) -> str:
    """Return the legacy GET URL; prefer the POST action + manifest body."""

    payload = json.dumps(
        manifest.to_payload(),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"{build_manifest_create_action(owner=owner, owner_kind=owner_kind, state=state)}&{urlencode({'manifest': payload})}"


@dataclass(frozen=True)
class ManifestConversion:
    """The secret-bearing manifest exchange response.

    The transport response is reduced to this object once, then stored. Its
    secret fields are excluded from the repr so an accidental log of the object
    cannot print the private key or client secret.
    """

    app_id: str
    slug: str
    client_id: str
    client_secret: str = field(repr=False)
    private_key_pem: str = field(repr=False)
    webhook_secret: str | None = field(default=None, repr=False)
    html_url: str | None = None
    owner: str | None = None
    permissions: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.app_id.isdigit():
            raise ValueError("manifest app_id must be numeric")
        for name in ("slug", "client_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"manifest {name} must be a non-empty string")
        if not isinstance(self.client_secret, str) or not self.client_secret:
            raise ValueError("manifest client_secret must be present")
        if not isinstance(self.private_key_pem, str) or "PRIVATE KEY" not in (
            self.private_key_pem
        ):
            raise ValueError("manifest private key must be present")
        if self.webhook_secret is not None and not isinstance(
            self.webhook_secret, str
        ):
            raise ValueError("manifest webhook_secret must be a string or None")
        permissions: dict[str, str] = {}
        for key, value in self.permissions.items():
            permissions[str(key)] = _permission_level(value)
        object.__setattr__(self, "permissions", MappingProxyType(permissions))


def _conversion(payload: object) -> ManifestConversion:
    if not isinstance(payload, Mapping):
        raise SafeIdentityError("GitHub manifest exchange returned no object")
    raw_id = payload.get("id")
    if isinstance(raw_id, bool) or not isinstance(raw_id, int):
        raise SafeIdentityError("GitHub manifest exchange returned no App ID")
    slug = payload.get("slug")
    client_id = payload.get("client_id")
    client_secret = payload.get("client_secret")
    pem = payload.get("pem")
    if not isinstance(slug, str) or not slug.strip():
        raise SafeIdentityError("GitHub manifest exchange returned no App slug")
    if not isinstance(client_id, str) or not client_id.strip():
        raise SafeIdentityError("GitHub manifest exchange returned no client ID")
    if not isinstance(client_secret, str) or not client_secret:
        raise SafeIdentityError("GitHub manifest exchange returned no client secret")
    if not isinstance(pem, str) or "PRIVATE KEY" not in pem:
        raise SafeIdentityError("GitHub manifest exchange returned no private key")
    webhook_secret = payload.get("webhook_secret")
    if webhook_secret is not None and not isinstance(webhook_secret, str):
        raise SafeIdentityError("GitHub manifest exchange returned an invalid secret")
    html_url = payload.get("html_url")
    if not isinstance(html_url, str):
        html_url = None
    owner: str | None = None
    raw_owner = payload.get("owner")
    if isinstance(raw_owner, Mapping):
        login = raw_owner.get("login")
        if isinstance(login, str) and login.strip():
            owner = login.strip()
    raw_permissions = payload.get("permissions")
    permissions: dict[str, str] = {}
    if isinstance(raw_permissions, Mapping):
        for key, value in raw_permissions.items():
            try:
                permissions[str(key)] = _permission_level(value)
            except ValueError:
                continue
    try:
        return ManifestConversion(
            app_id=str(raw_id),
            slug=slug.strip(),
            client_id=client_id.strip(),
            client_secret=client_secret,
            private_key_pem=pem,
            webhook_secret=webhook_secret,
            html_url=html_url,
            owner=owner,
            permissions=permissions,
        )
    except ValueError as exc:
        raise SafeIdentityError(str(exc)) from None


@dataclass(frozen=True)
class InstallationAccess:
    """Non-secret installation metadata returned by a signer-backed inspector."""

    permissions: Mapping[str, str]
    repository_selection: str | None = None
    repositories: tuple[str, ...] = ()
    expires_at: str | None = None

    def __post_init__(self) -> None:
        permissions: dict[str, str] = {}
        for key, value in self.permissions.items():
            permissions[str(key)] = _permission_level(value)
        object.__setattr__(self, "permissions", MappingProxyType(permissions))
        if self.repository_selection is not None and not isinstance(
            self.repository_selection, str
        ):
            raise ValueError("repository_selection must be a string or None")
        repositories = tuple(self.repositories)
        for repository in repositories:
            if not isinstance(repository, str) or not repository.strip():
                raise ValueError("repositories must be non-empty strings")
        object.__setattr__(self, "repositories", repositories)
        if self.expires_at is not None and not isinstance(self.expires_at, str):
            raise ValueError("expires_at must be a string or None")


@runtime_checkable
class InstallationInspector(Protocol):
    """Read installation permissions through a signer/token-source port."""

    def inspect(self, installation_id: str) -> InstallationAccess:
        ...


@runtime_checkable
class GitHubAppAdmin(Protocol):
    """Administrative operations that require App JWT signing."""

    def delete_installation(self, installation_id: str) -> bool:
        ...


class GitHubIdentityError(SafeIdentityError):
    """A safe GitHub identity-provisioning failure."""


GITHUB_CAPABILITIES = HostCapabilities(
    host="github",
    identity_kind="github_app_manifest",
    manifest_flow=True,
    install_automation=False,
    permission_verification=True,
    revocation=True,
    live_support="implemented_unverified",
    limitations=(
        "GitHub has no API that installs an App onto a repository; a human "
        "must click Install.",
        "The manifest conversion endpoint does not consume PKCE; the loopback "
        "verifier binds the callback locally.",
        "Permission verification needs an injected signer/installation-token "
        "inspector; without one the result stays installed, not verified.",
    ),
)


class GitHubIdentityProvisioner:
    """GitHub App Manifest implementation of the host-neutral provisioner."""

    host = "github"
    capabilities = GITHUB_CAPABILITIES

    def __init__(
        self,
        *,
        secrets: SecretStore,
        transport: HttpTransport | None = None,
        consents: ConsentStore | None = None,
        inspector: InstallationInspector | None = None,
        admin: GitHubAppAdmin | None = None,
        clock: Callable[[], float] | None = None,
        api_base: str = GITHUB_API_BASE,
        web_base: str = GITHUB_WEB_BASE,
        secret_backend: str = "local",
        ttl_seconds: int = 900,
    ) -> None:
        if not isinstance(secrets, SecretStore):
            raise ValueError("secrets must implement SecretStore")
        if not isinstance(ttl_seconds, int) or isinstance(ttl_seconds, bool):
            raise ValueError("ttl_seconds must be an integer")
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        api = api_base.rstrip("/")
        web = web_base.rstrip("/")
        if not api.startswith("https://") or not web.startswith("https://"):
            raise ValueError("GitHub API and web bases must use HTTPS")
        self._secrets = secrets
        self._transport = transport if transport is not None else UrllibHttpTransport()
        self._consents = consents if consents is not None else MemoryConsentStore()
        self._inspector = inspector
        self._admin = admin
        self._clock = clock if clock is not None else time.time
        self._api_base = api
        self._web_base = web
        self._secret_backend = secret_backend
        self._ttl_seconds = ttl_seconds

    def _now(self) -> float:
        return float(self._clock())

    def role_profile(self, role: str) -> RoleProfile:
        return role_profile(role)

    def manifest(
        self, request: IdentityRequest, *, state: str
    ) -> GitHubAppManifest:
        """Build the role-specific manifest for inspection or tests."""

        return build_github_manifest(request.role, request, state=state)

    def begin(self, request: IdentityRequest) -> BeginIdentity:
        if not isinstance(request, IdentityRequest):
            raise ValueError("request must be an IdentityRequest")
        if request.owner_kind not in {"user", "organization"}:
            raise ValueError("GitHub owner_kind must be user or organization")
        if request.owner_kind == "organization" and not request.owner:
            raise ValueError("an organization owner is required")
        if request.redirect_uri is None:
            raise ValueError("GitHub App onboarding requires a loopback redirect URI")
        transaction = new_consent_transaction(
            self.host,
            request.role,
            request.redirect_uri,
            phase="manifest",
            now=self._now(),
            ttl_seconds=self._ttl_seconds,
            repository=request.repository,
            owner=request.owner,
            owner_kind=request.owner_kind,
            app_name=request.app_name,
            context=request.context,
        )
        self._consents.put(transaction)
        manifest = build_github_manifest(
            request.role, request, state=transaction.state
        )
        create_url = build_manifest_create_url(
            manifest,
            owner=request.owner,
            owner_kind=request.owner_kind,
            state=transaction.state,
        )
        metadata = self._request_metadata(
            request.role, request, manifest.name
        )
        result = IdentityResult(
            role=request.role,
            host=self.host,
            status="consent_pending",
            metadata=metadata,
            permissions=role_profile(request.role).required,
            consent_url=create_url,
            callback_url=request.redirect_uri,
            blockers=(),
        )
        return BeginIdentity(
            result=result,
            transaction=transaction,
            manifest=manifest.to_payload(),
            manifest_action=build_manifest_create_action(
                owner=request.owner,
                owner_kind=request.owner_kind,
                state=transaction.state,
            ),
        )

    def complete(self, callback: IdentityCallback) -> IdentityResult:
        if not isinstance(callback, IdentityCallback):
            raise ValueError("callback must be an IdentityCallback")
        transaction = self._consents.consume(
            callback.state,
            verifier=callback.code_verifier,
            now=self._now(),
        )
        if callback.error is not None:
            return self._error_result(
                transaction,
                f"GitHub consent was not granted ({callback.error})",
            )
        if callback.code is not None and callback.installation_id is not None:
            raise SafeIdentityError(
                "callback must not carry both a manifest code and an installation id"
            )
        if callback.code is not None:
            if transaction.phase != "manifest":
                raise SafeIdentityError("consent state is not a manifest callback")
            return self._complete_manifest(transaction, callback.code)
        if callback.installation_id is not None:
            if transaction.phase != "install":
                raise SafeIdentityError("consent state is not an installation callback")
            return self._complete_install(
                transaction, callback.installation_id, callback.setup_action
            )
        raise SafeIdentityError(
            "callback must carry either a manifest code or an installation id"
        )

    def _complete_manifest(
        self, transaction: ConsentTransaction, code: str
    ) -> IdentityResult:
        try:
            conversion = self._exchange(code)
        except GitHubIdentityError as exc:
            return self._error_result(transaction, str(exc))
        try:
            refs = self._store_conversion(conversion, transaction.role)
        except GitHubIdentityError as exc:
            return self._error_result(transaction, str(exc))
        install_transaction = new_consent_transaction(
            self.host,
            transaction.role,
            transaction.redirect_uri,
            phase="install",
            now=self._now(),
            ttl_seconds=self._ttl_seconds,
            state=transaction.state,
            with_verifier=False,
            app_id=conversion.app_id,
            app_slug=conversion.slug,
            repository=transaction.repository,
            owner=transaction.owner,
            owner_kind=transaction.owner_kind,
            app_name=transaction.app_name,
            secret_refs=refs,
            context=transaction.context,
        )
        try:
            self._consents.put(install_transaction)
        except ConsentError as exc:
            self._rollback_refs(refs)
            return self._error_result(transaction, str(exc))
        metadata = dict(self._transaction_metadata(transaction))
        metadata.update(
            {
                "app_id": conversion.app_id,
                "app_slug": conversion.slug,
                "install_requires_human": True,
            }
        )
        if conversion.owner is not None:
            metadata["app_owner"] = conversion.owner
        if conversion.html_url is not None:
            metadata["app_url"] = conversion.html_url
        if conversion.permissions:
            metadata["requested_permissions"] = ",".join(
                f"{key}:{value}" for key, value in sorted(conversion.permissions.items())
            )
        install_url = (
            f"{self._web_base}/apps/{quote(conversion.slug, safe='')}"
            f"/installations/new?{urlencode({'state': install_transaction.state})}"
        )
        return IdentityResult(
            role=transaction.role,
            host=self.host,
            status="created",
            metadata=metadata,
            secret_refs=refs,
            permissions=role_profile(transaction.role).required,
            consent_url=install_url,
            callback_url=transaction.redirect_uri,
            blockers=(
                "installation requires a human click; GitHub has no install API",
            ),
        )

    def _complete_install(
        self,
        transaction: ConsentTransaction,
        installation_id: str,
        setup_action: str | None,
    ) -> IdentityResult:
        metadata = dict(self._transaction_metadata(transaction))
        if transaction.app_id is not None:
            metadata["app_id"] = transaction.app_id
        if transaction.app_slug is not None:
            metadata["app_slug"] = transaction.app_slug
        if setup_action is not None:
            metadata["setup_action"] = setup_action
        installed = IdentityResult(
            role=transaction.role,
            host=self.host,
            status="installed",
            metadata=metadata,
            secret_refs=transaction.secret_refs,
            permissions=role_profile(transaction.role).required,
            installation_id=installation_id,
            callback_url=transaction.redirect_uri,
            blockers=(),
        )
        if self._inspector is None:
            return replace(
                installed,
                blockers=(
                    "permission verification requires an injected signer/"
                    "installation-token inspector",
                ),
            )
        return self.verify(installed)

    def verify(self, identity: IdentityResult) -> IdentityResult:
        if not isinstance(identity, IdentityResult):
            raise ValueError("identity must be an IdentityResult")
        if identity.host != self.host:
            raise ValueError("identity host does not match this provisioner")
        profile = role_profile(identity.role)
        if identity.installation_id is None:
            return replace(
                identity,
                status="error",
                blockers=(
                    "an installation id is required before permission verification",
                ),
            )
        if self._inspector is None:
            return replace(
                identity,
                status="installed",
                blockers=(
                    "permission verification requires an injected signer/"
                    "installation-token inspector",
                ),
            )
        try:
            access = self._inspector.inspect(identity.installation_id)
        except Exception:
            return replace(
                identity,
                status="error",
                blockers=(
                    "GitHub installation inspection failed; no permission claim "
                    "was made",
                ),
            )
        try:
            grants = github_grants(access.permissions)
            assessment = verify_grants(profile, grants)
        except ValueError:
            return replace(
                identity,
                status="error",
                blockers=("GitHub returned permissions that could not be parsed",),
            )
        blockers = list(assessment.blockers())
        repository = identity.metadata.get("repository")
        if (
            isinstance(repository, str)
            and access.repositories
            and repository not in access.repositories
        ):
            blockers.append("the installation does not include the target repository")
        if blockers:
            return replace(
                identity,
                status="error",
                permissions=grants,
                blockers=tuple(blockers),
            )
        metadata = dict(identity.metadata)
        metadata["permission_check"] = "verified"
        if access.repository_selection is not None:
            metadata["repository_selection"] = access.repository_selection
        return replace(
            identity,
            status="verified",
            metadata=metadata,
            permissions=grants,
            blockers=(),
        )

    def revoke(self, identity: IdentityResult) -> IdentityResult:
        if not isinstance(identity, IdentityResult):
            raise ValueError("identity must be an IdentityResult")
        if identity.host != self.host:
            raise ValueError("identity host does not match this provisioner")
        blockers: list[str] = []
        failed_refs: dict[str, SecretReference] = {}
        for key, reference in sorted(identity.secret_refs.items()):
            try:
                self._secrets.delete(reference)
            except Exception:
                failed_refs[key] = reference
                blockers.append(f"could not delete local secret reference {key}")
        if identity.installation_id is not None:
            if self._admin is None:
                blockers.append(
                    "the GitHub App installation must be removed manually; no "
                    "admin credential was configured"
                )
            else:
                try:
                    deleted = self._admin.delete_installation(
                        identity.installation_id
                    )
                except Exception:
                    blockers.append("GitHub installation deletion failed")
                else:
                    if not deleted:
                        blockers.append(
                            "GitHub did not confirm the installation deletion"
                        )
        metadata = dict(identity.metadata)
        metadata["revoked"] = not blockers
        status = "error" if blockers else "missing"
        return replace(
            identity,
            status=status,
            metadata=metadata,
            secret_refs=failed_refs,
            installation_id=None if not blockers else identity.installation_id,
            consent_url=None,
            blockers=tuple(blockers),
        )

    def _exchange(self, code: str) -> ManifestConversion:
        if not isinstance(code, str) or not code:
            raise GitHubIdentityError("manifest callback carried no code")
        url = f"{self._api_base}/app-manifests/{quote(code, safe='')}/conversions"
        try:
            response = self._transport.request("POST", url, None, None)
        except TransportError:
            raise GitHubIdentityError(
                "the GitHub manifest exchange could not be completed"
            ) from None
        if not isinstance(response, HttpResponse):
            raise GitHubIdentityError(
                "the GitHub manifest exchange returned an invalid response"
            )
        if response.status not in {200, 201}:
            raise GitHubIdentityError(
                f"GitHub rejected the manifest exchange (HTTP {response.status})"
            )
        return _conversion(response.payload)

    def _store_conversion(
        self, conversion: ManifestConversion, role: str
    ) -> dict[str, SecretReference]:
        materials: dict[str, str | None] = {
            "private_key": conversion.private_key_pem,
            "client_secret": conversion.client_secret,
            "webhook_secret": conversion.webhook_secret,
        }
        refs: dict[str, SecretReference] = {}
        stored: list[SecretReference] = []
        for purpose in _SECRET_PURPOSES:
            material = materials[purpose]
            if material is None:
                continue
            reference = identity_secret_reference(
                self.host,
                role,
                conversion.app_id,
                purpose.replace("_", "-"),
                backend=self._secret_backend,
            )
            try:
                self._secrets.store(reference, material)
            except Exception:
                for previous in reversed(stored):
                    try:
                        self._secrets.delete(previous)
                    except Exception:
                        pass
                raise GitHubIdentityError(
                    "GitHub App credentials could not be stored; stored material "
                    "was rolled back"
                ) from None
            refs[purpose] = reference
            stored.append(reference)
        return refs

    def _rollback_refs(self, refs: Mapping[str, SecretReference]) -> None:
        for reference in refs.values():
            try:
                self._secrets.delete(reference)
            except Exception:
                pass

    def _request_metadata(
        self, role: str, request: IdentityRequest, app_name: str
    ) -> dict[str, MetadataValue]:
        metadata: dict[str, MetadataValue] = {
            "identity_kind": "github_app_manifest",
            "repository": request.repository,
            "owner_kind": request.owner_kind,
            "role": role,
            "app_name": app_name,
        }
        if request.owner is not None:
            metadata["owner"] = request.owner
        return metadata

    def _transaction_metadata(
        self, transaction: ConsentTransaction
    ) -> dict[str, MetadataValue]:
        metadata: dict[str, MetadataValue] = {"role": transaction.role}
        for key in (
            "repository",
            "owner",
            "owner_kind",
            "app_id",
            "app_slug",
            "app_name",
        ):
            value = getattr(transaction, key)
            if value is not None:
                metadata[key] = value
        return metadata

    def _error_result(
        self, transaction: ConsentTransaction, blocker: str
    ) -> IdentityResult:
        return IdentityResult(
            role=transaction.role,
            host=self.host,
            status="error",
            metadata=self._transaction_metadata(transaction),
            permissions=role_profile(transaction.role).required,
            callback_url=transaction.redirect_uri,
            blockers=(blocker,),
        )


__all__ = [
    "ADJUDICATOR_APP_PERMISSIONS",
    "GITHUB_API_BASE",
    "GITHUB_CAPABILITIES",
    "GITHUB_WEB_BASE",
    "GitHubAppAdmin",
    "GitHubAppManifest",
    "GitHubIdentityError",
    "GitHubIdentityProvisioner",
    "InstallationAccess",
    "InstallationInspector",
    "MANIFEST_SCHEMA",
    "MERGER_APP_PERMISSIONS",
    "ManifestConversion",
    "build_github_manifest",
    "build_manifest_create_action",
    "build_manifest_create_url",
    "github_grants",
    "github_permissions_for_role",
]
