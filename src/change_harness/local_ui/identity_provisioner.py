"""Local-console identity provisioning state and loopback callbacks.

The host-neutral provisioners in :mod:`change_harness.hosts.identity` perform
the platform exchange. This module gives the local console a loopback callback,
a durable one-time consent store, a persistent non-secret identity record, and a
local :class:`SecretStore` for credential material. Secret bytes never return
to the browser or enter the state or consent records; responses carry references
only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from .. import resources
from ..hosts import consumer_config, reviewer_providers
from ..hosts.environment_sync import (
    ADMISSION_APP_SECRET_NAMES,
    ADMISSION_ENVIRONMENT,
    ADMISSION_PROVIDER_SECRET_NAMES,
    ADMISSION_SECRET_NAMES,
    ADMISSION_SIGNING_SECRET_NAMES,
    APP_SECRET_NAMES,
    DEFAULT_PROVIDER_SECRET_REFERENCES,
    ENVIRONMENT_SYNC_RECORD_SCHEMA,
    ENVIRONMENT_SYNC_STATUS_SCHEMA,
    AdmissionAppIdentity,
    EnvironmentAdminTransport,
    EnvironmentSyncError,
    EnvironmentVariableSetting,
    SecretMappingEntry,
    build_admission_secret_mapping,
    confirm_environment_sync,
    environment_sync_blockers,
    missing_required_secret_names,
    preview_environment_sync,
)
from ..hosts.gerrit_identity import GerritIdentityProvisioner
from ..hosts.github_admin_api import GitHubApiAdminTransport
from ..hosts.github_identity import (
    GitHubIdentityProvisioner,
    InstallationInspector,
    github_grants,
)
from ..hosts.github_settings import HttpTransport
from .installation_lookup import (
    InstallationLookupError,
    find_installation,
    inspect_installation,
)
from .secret_sealing import seal_github_secret
from ..hosts.gitlab_identity import GitLabIdentityProvisioner
from ..hosts.identity import (
    ConsentError,
    ConsentTransaction,
    IdentityCallback,
    IdentityRequest,
    IdentityResult,
    ROLES,
    SafeIdentityError,
    SecretReference,
    SecretStore,
    code_challenge,
    identity_secret_reference,
    role_profile,
    verify_grants,
)

SCHEMA = "change-harness/ui-identity-state/v0.1"
BEGIN_SCHEMA = "change-harness/ui-identity-begin/v0.1"
CONSENT_SCHEMA = "change-harness/ui-identity-consent/v0.1"
CONSENT_DIRECTORY = "consents"
_ENV_REPOSITORY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_ENV_BRANCH_RE = re.compile(r"[A-Za-z0-9._/-]{1,255}")
_APP_SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


class IdentityProvisioningError(ValueError):
    """A safe, browser-facing identity provisioning failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def host_from_remote_url(remote_url: str | None) -> str:
    """Classify a repository remote into a known host adapter."""

    if not isinstance(remote_url, str) or not remote_url.strip():
        return "unknown"
    text = remote_url.strip()
    hostname = ""
    if "://" in text:
        hostname = (urlsplit(text).hostname or "").lower()
    else:
        # Accept scp-like git remotes such as git@github.com:owner/repo.git.
        candidate = text
        if "@" in candidate:
            candidate = candidate.split("@", 1)[1]
        if ":" in candidate:
            candidate = candidate.split(":", 1)[0]
        if "/" not in candidate:
            hostname = candidate.lower()
    if "github" in hostname:
        return "github"
    if "gitlab" in hostname:
        return "gitlab"
    if "gerrit" in hostname:
        return "gerrit"
    return "unknown"


def host_for_entry(entry: Any) -> str:
    """Return the host adapter key for a workspace repository entry."""

    try:
        document = entry.to_document(redact_path=True)
    except Exception:  # noqa: BLE001 - a broken entry falls back safely
        return "unknown"
    if not isinstance(document, Mapping):
        return "unknown"
    return host_from_remote_url(document.get("remote_url"))


class LocalSecretStore:
    """File-backed SecretStore outside the repository, with 0600 files.

    This is the local-only fallback when no OS keychain or vault is injected.
    Files live under the per-user state directory; references map to hashed
    file names so secret-purpose names stay in the non-secret result schema.
    """

    def __init__(self, directory: Path | str) -> None:
        self.directory = Path(directory).expanduser()

    def __repr__(self) -> str:
        return f"LocalSecretStore(directory={self.directory})"

    def _target(self, reference: SecretReference) -> Path:
        if not isinstance(reference, SecretReference):
            raise ValueError("reference must be a SecretReference")
        digest = hashlib.sha256(
            f"{reference.backend}\0{reference.name}".encode("utf-8")
        ).hexdigest()
        return self.directory / f"{digest}.secret"

    def _prepare_directory(self) -> None:
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.directory, 0o700)
        except OSError:
            pass

    def store(self, reference: SecretReference, material: str) -> None:
        if not isinstance(reference, SecretReference):
            raise ValueError("reference must be a SecretReference")
        if not isinstance(material, str) or not material:
            raise ValueError("secret material must be a non-empty string")
        self._prepare_directory()
        target = self._target(reference)
        if target.is_symlink():
            raise ValueError("refusing to write a secret through a symlink")
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=self.directory
        )
        temporary_path = Path(temporary)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                descriptor = -1
                handle.write(material)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, target)
            if hasattr(os, "chmod"):
                os.chmod(target, 0o600)
        except BaseException:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise

    def delete(self, reference: SecretReference) -> None:
        if not isinstance(reference, SecretReference):
            raise ValueError("reference must be a SecretReference")
        target = self._target(reference)
        try:
            target.unlink()
        except FileNotFoundError:
            return
        except OSError as exc:
            raise ValueError("could not delete a stored secret reference") from exc

    def read(self, reference: SecretReference) -> str | None:
        """Read a stored reference for tests or local operator handoff."""

        if not isinstance(reference, SecretReference):
            raise ValueError("reference must be a SecretReference")
        target = self._target(reference)
        if target.is_symlink() or not target.is_file():
            return None
        try:
            return target.read_text(encoding="utf-8")
        except OSError:
            return None


class LocalConsentStore:
    """Crash-safe file-backed consent store for the local console.

    Each one-time transaction is persisted as a JSON record under a private
    ``0700`` directory. File names hash the state so directory listings do not
    reveal it; files are mode ``0600`` and replaced atomically after an
    ``fsync``. The S256 verifier lives only in that protected record. Expired
    transactions are removed lazily on reads and writes, and corrupt records
    fail closed rather than being treated as usable.
    """

    def __init__(
        self,
        directory: Path | str,
        *,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.directory = Path(directory).expanduser()
        self._clock = clock if clock is not None else time.time
        self._lock = threading.RLock()

    def __repr__(self) -> str:
        return f"LocalConsentStore(directory={self.directory})"

    def _now(self) -> float:
        return float(self._clock())

    @staticmethod
    def _digest(state: str) -> str:
        return hashlib.sha256(state.encode("utf-8")).hexdigest()

    def _target(self, state: str) -> Path:
        return self.directory / f"consent-{self._digest(state)}.json"

    def _prepare_directory(self) -> None:
        if self.directory.is_symlink():
            raise ConsentError("consent store directory is a symlink")
        if self.directory.exists() and not self.directory.is_dir():
            raise ConsentError("consent store path is not a directory")
        try:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.chmod(self.directory, 0o700)
        except OSError:
            raise ConsentError("consent store directory is unavailable") from None

    def _fsync_directory(self) -> None:
        if not hasattr(os, "fsync"):
            return
        try:
            descriptor = os.open(self.directory, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(descriptor)
        except OSError:
            pass
        finally:
            try:
                os.close(descriptor)
            except OSError:
                pass

    def _write(self, target: Path, transaction: ConsentTransaction) -> None:
        self._prepare_directory()
        if target.is_symlink():
            raise ConsentError("consent store target is a symlink")
        payload = json.dumps(
            {
                "schema": CONSENT_SCHEMA,
                "transaction": transaction.to_record_dict(),
            },
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        try:
            descriptor, temporary = tempfile.mkstemp(
                prefix=f".{target.name}.", suffix=".tmp", dir=self.directory
            )
        except OSError:
            raise ConsentError("consent transaction could not be persisted") from None
        temporary_path = Path(temporary)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, target)
        except OSError:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise ConsentError("consent transaction could not be persisted") from None
        except BaseException:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        self._fsync_directory()

    def _read_record(
        self, target: Path, *, expected_state: str | None = None
    ) -> ConsentTransaction:
        if target.is_symlink():
            raise ConsentError("consent store target is a symlink")
        if not target.is_file():
            raise ConsentError("consent state is missing, expired, or already used")
        try:
            document = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ConsentError("consent transaction record is corrupt") from None
        if not isinstance(document, Mapping) or document.get("schema") != CONSENT_SCHEMA:
            raise ConsentError("consent transaction record is corrupt")
        raw = document.get("transaction")
        if not isinstance(raw, Mapping):
            raise ConsentError("consent transaction record is corrupt")
        try:
            transaction = ConsentTransaction.from_record_dict(raw)
        except ValueError:
            raise ConsentError("consent transaction record is corrupt") from None
        if expected_state is not None:
            if not hmac.compare_digest(transaction.state, expected_state):
                raise ConsentError("consent transaction record is corrupt")
        elif target.name != f"consent-{self._digest(transaction.state)}.json":
            raise ConsentError("consent transaction record is corrupt")
        return transaction

    def _scan_locked(
        self, current: float
    ) -> tuple[list[ConsentTransaction], int]:
        if self.directory.is_symlink() or not self.directory.is_dir():
            return [], 0
        try:
            paths = sorted(self.directory.glob("consent-*.json"))
        except OSError:
            return [], 0
        active: list[ConsentTransaction] = []
        removed = 0
        for path in paths:
            if path.is_symlink():
                continue
            try:
                transaction = self._read_record(path)
            except ConsentError:
                continue
            if transaction.expired(current):
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
                continue
            active.append(transaction)
        if removed:
            self._fsync_directory()
        return active, removed

    def put(self, transaction: ConsentTransaction) -> None:
        if not isinstance(transaction, ConsentTransaction):
            raise ValueError("transaction must be a ConsentTransaction")
        current = self._now()
        with self._lock:
            if self.directory.is_symlink():
                raise ConsentError("consent store directory is a symlink")
            active, _removed = self._scan_locked(current)
            if any(item.state == transaction.state for item in active):
                raise ConsentError("consent state is already pending")
            target = self._target(transaction.state)
            if target.is_symlink():
                raise ConsentError("consent store target is a symlink")
            if target.exists():
                raise ConsentError("consent transaction record is corrupt")
            self._write(target, transaction)

    def consume(
        self,
        state: str,
        *,
        verifier: str | None = None,
        now: float | None = None,
    ) -> ConsentTransaction:
        if not isinstance(state, str) or not state:
            raise ConsentError("consent state is missing")
        current = self._now() if now is None else float(now)
        with self._lock:
            if self.directory.is_symlink():
                raise ConsentError("consent store directory is a symlink")
            target = self._target(state)
            if target.is_symlink():
                raise ConsentError("consent store target is a symlink")
            if not target.is_file():
                self._scan_locked(current)
                raise ConsentError(
                    "consent state is missing, expired, or already used"
                )
            transaction = self._read_record(target, expected_state=state)
            try:
                target.unlink()
            except FileNotFoundError:
                raise ConsentError(
                    "consent state is missing, expired, or already used"
                ) from None
            except OSError:
                raise ConsentError("consent state could not be consumed") from None
            self._fsync_directory()
            self._scan_locked(current)
            if transaction.expired(current):
                raise ConsentError("consent transaction expired")
            if transaction.verifier is not None:
                if not isinstance(verifier, str) or not hmac.compare_digest(
                    transaction.verifier, verifier
                ):
                    raise ConsentError(
                        "PKCE verifier does not match the consent state"
                    )
                expected = code_challenge(verifier)
                if transaction.challenge is None or not hmac.compare_digest(
                    transaction.challenge, expected
                ):
                    raise ConsentError(
                        "PKCE challenge does not match the consent state"
                    )
            elif transaction.challenge is not None:
                if not isinstance(verifier, str):
                    raise ConsentError("PKCE verifier is required")
                if not hmac.compare_digest(
                    transaction.challenge, code_challenge(verifier)
                ):
                    raise ConsentError(
                        "PKCE verifier does not match the consent state"
                    )
            return transaction

    def peek(
        self, state: str, *, now: float | None = None
    ) -> ConsentTransaction:
        """Return an active transaction without consuming it."""

        if not isinstance(state, str) or not state:
            raise ConsentError("consent state is missing")
        current = self._now() if now is None else float(now)
        with self._lock:
            if self.directory.is_symlink():
                raise ConsentError("consent store directory is a symlink")
            target = self._target(state)
            if target.is_symlink():
                raise ConsentError("consent store target is a symlink")
            if not target.is_file():
                self._scan_locked(current)
                raise ConsentError(
                    "consent state is missing, expired, or already used"
                )
            transaction = self._read_record(target, expected_state=state)
            if transaction.expired(current):
                try:
                    target.unlink()
                except OSError:
                    pass
                self._fsync_directory()
                self._scan_locked(current)
                raise ConsentError("consent transaction expired")
            return transaction

    def prune_expired(self, *, now: float | None = None) -> int:
        current = self._now() if now is None else float(now)
        with self._lock:
            _active, removed = self._scan_locked(current)
            return removed

    def pending_count(self, *, now: float | None = None) -> int:
        current = self._now() if now is None else float(now)
        with self._lock:
            active, _removed = self._scan_locked(current)
            return len(active)

    def pending_for(
        self, *, repo_id: str, role: str, now: float | None = None
    ) -> ConsentTransaction | None:
        current = self._now() if now is None else float(now)
        with self._lock:
            active, _removed = self._scan_locked(current)
            for transaction in active:
                if (
                    transaction.role == role
                    and transaction.context.get("repo_id") == repo_id
                ):
                    return transaction
            return None


@dataclass(frozen=True)
class _EnvironmentTarget:
    repository: str
    environment: str
    branch: str
    root: Path
    repo_id: str


class LocalIdentityService:
    """Orchestrate host provisioners for the local console.

    One-time consent transactions (including their S256 verifiers) persist in
    the local :class:`LocalConsentStore` so a console restart does not drop
    in-flight callbacks. Non-secret :class:`IdentityResult` documents persist
    under ``state_dir`` as before; credential material stays behind
    :class:`SecretReference` values in the injected secret store.
    """

    def __init__(
        self,
        workspace: Any,
        *,
        state_dir: Path | str,
        callback_uri: str,
        secret_store: SecretStore | None = None,
        transport: HttpTransport | None = None,
        inspector: InstallationInspector | None = None,
        clock: Callable[[], float] | None = None,
        environment_admin_transport: EnvironmentAdminTransport | None = None,
        environment_signing_secret_references: Mapping[
            str, SecretReference | None
        ]
        | None = None,
        environment_provider_secret_references: Mapping[
            str, SecretReference | None
        ]
        | None = None,
        reviewer_secret_store: SecretStore | None = None,
    ) -> None:
        self.workspace = workspace
        self.state_dir = Path(state_dir).expanduser()
        self.callback_uri = callback_uri
        self.secrets: SecretStore = (
            secret_store
            if secret_store is not None
            else LocalSecretStore(self.state_dir / "secrets")
        )
        self._reviewer_secrets: SecretStore = (
            reviewer_secret_store
            if reviewer_secret_store is not None
            else self.secrets
        )
        self._clock = clock if clock is not None else time.time
        self._lock = threading.RLock()
        self._consents = LocalConsentStore(
            self.state_dir / CONSENT_DIRECTORY,
            clock=self._clock,
        )
        self._github = GitHubIdentityProvisioner(
            secrets=self.secrets,
            transport=transport,
            consents=self._consents,
            inspector=inspector,
            clock=self._clock,
            secret_backend="local",
        )
        self._gitlab = GitLabIdentityProvisioner()
        self._gerrit = GerritIdentityProvisioner()
        self._environment_admin: EnvironmentAdminTransport = (
            environment_admin_transport
            if environment_admin_transport is not None
            else GitHubApiAdminTransport(secret_sealer=seal_github_secret)
        )
        self._environment_signing_references: (
            dict[str, SecretReference | None] | None
        ) = None
        if environment_signing_secret_references is not None:
            if not isinstance(environment_signing_secret_references, Mapping):
                raise ValueError(
                    "environment signing secret references must be a mapping"
                )
            override: dict[str, SecretReference | None] = {}
            for name, reference in environment_signing_secret_references.items():
                if name not in ADMISSION_SIGNING_SECRET_NAMES:
                    raise ValueError(
                        "unknown environment signing secret reference name"
                    )
                if reference is not None and not isinstance(
                    reference, SecretReference
                ):
                    raise ValueError(
                        "environment signing secret reference must be a SecretReference"
                    )
                override[name] = reference
            self._environment_signing_references = override
        self._environment_provider_references: (
            dict[str, SecretReference | None] | None
        ) = None
        if environment_provider_secret_references is not None:
            if not isinstance(environment_provider_secret_references, Mapping):
                raise ValueError(
                    "environment provider secret references must be a mapping"
                )
            override = {}
            for name, reference in environment_provider_secret_references.items():
                if name not in ADMISSION_PROVIDER_SECRET_NAMES:
                    raise ValueError(
                        "unknown environment provider secret reference name"
                    )
                if reference is not None and not isinstance(
                    reference, SecretReference
                ):
                    raise ValueError(
                        "environment provider secret reference must be a SecretReference"
                    )
                override[name] = reference
            self._environment_provider_references = override
        self._consents.prune_expired()

    def _state_path(self, repo_id: str) -> Path:
        digest = hashlib.sha256(repo_id.encode("utf-8")).hexdigest()[:24]
        return self.state_dir / f"identity-{digest}.json"

    def _environment_record_path(self, repo_id: str) -> Path:
        digest = hashlib.sha256(repo_id.encode("utf-8")).hexdigest()[:24]
        return self.state_dir / f"environment-sync-{digest}.json"

    def _prepare_state_dir(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.state_dir, 0o700)
        except OSError:
            pass

    def _load_state(self, repo_id: str) -> dict[str, Any]:
        path = self._state_path(repo_id)
        if path.is_symlink() or not path.is_file():
            return {}
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(document, dict) or document.get("schema") != SCHEMA:
            return {}
        records = document.get("records")
        return dict(records) if isinstance(records, dict) else {}

    def _save_state(self, repo_id: str, records: dict[str, Any]) -> None:
        self._prepare_state_dir()
        target = self._state_path(repo_id)
        if target.is_symlink():
            raise IdentityProvisioningError(
                "ui.identity.state_failed", "identity state target is a symlink"
            )
        payload = json.dumps(
            {"schema": SCHEMA, "records": records},
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        descriptor, temporary = tempfile.mkstemp(
            prefix=f".{target.name}.", suffix=".tmp", dir=self.state_dir
        )
        temporary_path = Path(temporary)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, target)
        except BaseException:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise

    def _save_record(
        self,
        repo_id: str,
        role: str,
        result: IdentityResult,
        *,
        apps_recorded: bool,
        apps_error: str | None,
    ) -> None:
        records = self._load_state(repo_id)
        records[role] = {
            "result": result.to_dict(),
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "apps_recorded": bool(apps_recorded),
            "apps_error": apps_error,
        }
        self._save_state(repo_id, records)

    def _pending_for(
        self, repo_id: str, role: str
    ) -> ConsentTransaction | None:
        try:
            return self._consents.pending_for(repo_id=repo_id, role=role)
        except Exception:  # noqa: BLE001 - a broken store cannot make a callback live
            return None

    def _repo_id_for_transaction(self, transaction: ConsentTransaction) -> str:
        bound = transaction.context.get("repo_id")
        if isinstance(bound, str) and bound:
            return bound
        if transaction.repository:
            try:
                entries = self.workspace.entries()
            except Exception:  # noqa: BLE001 - fall back to the consent context
                entries = []
            for entry in entries:
                if getattr(entry, "full_name", None) == transaction.repository:
                    resolved = getattr(entry, "repo_id", "")
                    if isinstance(resolved, str) and resolved:
                        return resolved
        return ""

    def recover_committed_apps(self, entry: Any, *, commit: str = "HEAD") -> dict[str, Any]:
        """Restore committed organization-owned App registrations and adopt them.

        This is the recovery path for a console user who accidentally created
        Apps under a personal account.  It restores ``root/apps.yaml`` from the
        committed repository state, clears the personal-App records, and marks
        the committed, already-installed organization Apps as adopted for this
        repository.  It never receives or reads App private keys; deployment
        secret values remain in the existing admission environment.
        """

        if host_for_entry(entry) != "github":
            raise IdentityProvisioningError(
                "ui.identity.recover_unsupported",
                "recovering committed App registrations is only available for GitHub",
            )
        repo_id = str(getattr(entry, "repo_id", "") or "")
        full_name = str(getattr(entry, "full_name", "") or "")
        root = Path(getattr(entry, "path", "") or "")
        if not repo_id or not full_name or "/" not in full_name or not root:
            raise IdentityProvisioningError(
                "ui.identity.recover_invalid_repo",
                "repository identity is incomplete",
            )
        if not isinstance(commit, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,120}", commit):
            raise IdentityProvisioningError(
                "ui.identity.recover_invalid_commit", "invalid commit reference"
            )
        try:
            completed = subprocess.run(
                [
                    "git",
                    "-c",
                    "core.fsmonitor=false",
                    "-C",
                    str(root),
                    "show",
                    f"{commit}:root/apps.yaml",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            raise IdentityProvisioningError(
                "ui.identity.recover_failed",
                "could not read committed root/apps.yaml",
            ) from None
        if completed.returncode != 0 or not (completed.stdout or "").strip():
            raise IdentityProvisioningError(
                "ui.identity.recover_failed",
                "committed root/apps.yaml is unavailable",
            )
        content = completed.stdout
        entries: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        for raw in content.splitlines():
            line = raw.strip()
            if line.startswith("- slug:"):
                if current is not None:
                    entries.append(current)
                current = {"slug": line.split(":", 1)[1].strip().strip("\"'")}
                continue
            if current is None or ":" not in line:
                continue
            key, _, value = line.partition(":")
            key = key.strip()
            value = value.strip().strip("\"'")
            if key in {"app_id", "installation_id"} and value.isdigit():
                current[key] = int(value)
            elif key in {"role", "client_id", "key_rotated_at"}:
                current[key] = value
        if current is not None:
            entries.append(current)
        by_role = {str(item.get("role")): item for item in entries if item.get("role")}
        for role in ROLES:
            item = by_role.get(role)
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("app_id"), int)
                or item["app_id"] <= 0
                or not isinstance(item.get("installation_id"), int)
                or item["installation_id"] <= 0
                or not str(item.get("slug") or "").strip()
            ):
                raise IdentityProvisioningError(
                    "ui.identity.recover_invalid",
                    f"committed root/apps.yaml has no valid installed {role} App registration",
                )
        apps_path = root / "root" / "apps.yaml"
        try:
            if apps_path.is_symlink():
                raise OSError("symlink")
            apps_path.parent.mkdir(parents=True, exist_ok=True)
            apps_path.write_bytes(content.encode("utf-8"))
        except OSError:
            raise IdentityProvisioningError(
                "ui.identity.recover_failed",
                "could not restore root/apps.yaml",
            ) from None
        repo_owner = full_name.split("/", 1)[0]
        records: dict[str, Any] = {}
        with self._lock:
            for role in ROLES:
                item = by_role[role]
                result = IdentityResult(
                    role=role,
                    host="github",
                    status="installed",
                    metadata={
                        "identity_kind": "github_app_manifest",
                        "app_id": str(item["app_id"]),
                        "app_slug": str(item["slug"]),
                        "app_owner": repo_owner,
                        "owner_kind": "organization",
                        "repository": full_name,
                        "role": role,
                        "adopted_from": f"git:{commit}:root/apps.yaml",
                        "install_requires_human": False,
                    },
                    secret_refs={},
                    permissions=role_profile(role).required,
                    installation_id=str(item["installation_id"]),
                    callback_url=self.callback_uri,
                    blockers=(),
                )
                records[role] = {
                    "result": result.to_dict(),
                    "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "apps_recorded": True,
                    "apps_error": None,
                }
            self._save_state(repo_id, records)
        return {
            "ok": True,
            "repo_id": repo_id,
            "restored": True,
            "source": f"git:{commit}:root/apps.yaml",
            "roles": list(ROLES),
            "apps_path": "root/apps.yaml",
        }

    def records_for(self, entry: Any) -> dict[str, Any]:
        """Return persisted non-secret records plus live callback availability."""

        repo_id = str(getattr(entry, "repo_id", "") or "")
        if not repo_id:
            return {}
        with self._lock:
            records = self._load_state(repo_id)
            enriched: dict[str, Any] = {}
            for role, record in records.items():
                if not isinstance(record, Mapping):
                    continue
                value = dict(record)
                pending = self._pending_for(repo_id, str(role))
                value["pending_callback"] = pending is not None
                enriched[str(role)] = value
            return enriched

    def _environment_target(
        self, entry: Any, *, branch: str | None = None
    ) -> _EnvironmentTarget:
        host = host_for_entry(entry)
        if host != "github":
            raise EnvironmentSyncError(
                "environment.unsupported_host",
                "admission environment sync is available only for GitHub repositories",
            )
        repository = str(getattr(entry, "full_name", "") or "").strip()
        if _ENV_REPOSITORY_RE.fullmatch(repository) is None:
            raise EnvironmentSyncError(
                "environment.repository_invalid",
                "repository must be an owner/name path",
            )
        raw_path = str(getattr(entry, "path", "") or "").strip()
        if not raw_path:
            raise EnvironmentSyncError(
                "environment.repository_invalid",
                "repository checkout path is unavailable",
            )
        root = Path(raw_path).expanduser()
        if not root.is_dir():
            raise EnvironmentSyncError(
                "environment.repository_invalid",
                "repository checkout path is unavailable",
            )
        config: consumer_config.ConsumerConfig | None = None
        config_path = root / "change-harness.yaml"
        if config_path.is_file():
            try:
                config = consumer_config.load_config(
                    config_path, infer_from=root, require_repository=False
                )
            except consumer_config.ConsumerConfigError:
                raise EnvironmentSyncError(
                    "environment.config_invalid",
                    "change-harness.yaml could not be loaded for environment sync",
                ) from None
        if config is not None:
            if (
                config.repository is not None
                and config.repository.lower() != repository.lower()
            ):
                raise EnvironmentSyncError(
                    "environment.repository_mismatch",
                    "configured repository does not match the workspace repository",
                )
            if config.environment != ADMISSION_ENVIRONMENT:
                raise EnvironmentSyncError(
                    "environment.name_mismatch",
                    "configured environment must be admission",
                )
            protected_branch = config.branch
            if config.deployment_branch != protected_branch:
                raise EnvironmentSyncError(
                    "environment.branch_mismatch",
                    "environment.deployment_branch must match the protected branch",
                )
        else:
            protected_branch = "main"
        if (
            _ENV_BRANCH_RE.fullmatch(protected_branch) is None
            or protected_branch.startswith(("-", "/", "."))
            or protected_branch.endswith(("/", "."))
            or ".." in protected_branch
            or "//" in protected_branch
        ):
            raise EnvironmentSyncError(
                "environment.branch_mismatch",
                "protected branch must be a safe branch name",
            )
        if branch is not None:
            if not isinstance(branch, str) or not branch.strip():
                raise EnvironmentSyncError(
                    "environment.branch_mismatch",
                    "requested branch must be a non-empty string",
                )
            requested = branch.strip()
            if (
                _ENV_BRANCH_RE.fullmatch(requested) is None
                or requested != protected_branch
            ):
                raise EnvironmentSyncError(
                    "environment.branch_mismatch",
                    "requested branch must match the configured protected branch",
                )
        try:
            entry_document = entry.to_document(redact_path=True)
        except Exception:
            entry_document = {}
        remote_url = (
            entry_document.get("remote_url")
            if isinstance(entry_document, Mapping)
            else None
        )
        parsed_remote = (
            consumer_config.parse_github_remote(remote_url)
            if isinstance(remote_url, str)
            else None
        )
        if parsed_remote is None or parsed_remote.lower() != repository.lower():
            raise EnvironmentSyncError(
                "environment.repository_mismatch",
                "workspace repository and git remote do not match",
            )
        repo_id = str(getattr(entry, "repo_id", "") or "").strip()
        if not repo_id:
            repo_id = "repo-" + hashlib.sha256(
                f"{root}\0{repository}".encode("utf-8")
            ).hexdigest()[:24]
        return _EnvironmentTarget(
            repository=repository,
            environment=ADMISSION_ENVIRONMENT,
            branch=protected_branch,
            root=root,
            repo_id=repo_id,
        )

    @staticmethod
    def _placeholder_app_field(value: Any, field: str) -> bool:
        if isinstance(value, bool) or value is None:
            return True
        if field in {"app_id", "installation_id"}:
            text = str(value).strip()
            return (
                not text.isdigit()
                or "REPLACE_WITH" in text.upper()
                or int(text) <= 0
            )
        text = str(value).strip()
        return not text or "REPLACE_WITH" in text.upper()

    def _load_app_identities(
        self, target: _EnvironmentTarget
    ) -> dict[str, AdmissionAppIdentity]:
        from .api import _parse_apps

        apps_path = target.root / "root" / "apps.yaml"
        if not apps_path.is_file():
            raise EnvironmentSyncError(
                "environment.identity_missing",
                "root/apps.yaml is missing; create both App identities first",
            )
        try:
            raw_apps = _parse_apps(apps_path)
        except Exception:
            raise EnvironmentSyncError(
                "environment.identity_missing",
                "root/apps.yaml could not be read",
            ) from None
        by_role: dict[str, Mapping[str, Any]] = {}
        for raw_item in raw_apps if isinstance(raw_apps, list) else []:
            if not isinstance(raw_item, Mapping):
                continue
            role = str(raw_item.get("role") or "").strip()
            if role not in APP_SECRET_NAMES:
                continue
            if role in by_role:
                raise EnvironmentSyncError(
                    "environment.identity_mismatch",
                    f"root/apps.yaml contains duplicate {role} App identities",
                )
            by_role[role] = raw_item
        records = self._load_state(target.repo_id)
        identities: dict[str, AdmissionAppIdentity] = {}
        for role in ("adjudicator", "merger"):
            app_item = by_role.get(role)
            if app_item is None:
                raise EnvironmentSyncError(
                    "environment.identity_missing",
                    f"{role} App identity is missing from root/apps.yaml",
                )
            placeholders = [
                field_name
                for field_name in ("slug", "app_id", "installation_id")
                if self._placeholder_app_field(app_item.get(field_name), field_name)
            ]
            if placeholders:
                raise EnvironmentSyncError(
                    "environment.identity_placeholder",
                    f"{role} App identity in root/apps.yaml contains placeholder or invalid fields: "
                    + ", ".join(placeholders),
                )
            slug = str(app_item.get("slug") or "").strip()
            if _APP_SLUG_RE.fullmatch(slug) is None:
                raise EnvironmentSyncError(
                    "environment.identity_mismatch",
                    f"{role} App slug in root/apps.yaml is invalid",
                )
            app_id = str(int(str(app_item.get("app_id")).strip()))
            installation_id = str(
                int(str(app_item.get("installation_id")).strip())
            )
            record = records.get(role)
            result = record.get("result") if isinstance(record, Mapping) else None
            private_key_ref: SecretReference | None = None
            if isinstance(result, Mapping):
                status = str(result.get("status") or "")
                if status not in {"created", "installed", "verified"}:
                    raise EnvironmentSyncError(
                        "environment.identity_missing",
                        f"{role} App identity has not completed creation and installation",
                    )
                metadata = result.get("metadata")
                if isinstance(metadata, Mapping):
                    recorded_repo = metadata.get("repository")
                    if (
                        isinstance(recorded_repo, str)
                        and recorded_repo.strip()
                        and recorded_repo.strip().lower()
                        != target.repository.lower()
                    ):
                        raise EnvironmentSyncError(
                            "environment.repository_mismatch",
                            f"{role} App identity record belongs to a different repository",
                        )
                    recorded_app_id = metadata.get("app_id")
                    if (
                        recorded_app_id is not None
                        and str(recorded_app_id).strip() != app_id
                    ):
                        raise EnvironmentSyncError(
                            "environment.identity_mismatch",
                            f"{role} App ID does not match the local identity record",
                        )
                recorded_installation = result.get("installation_id")
                if (
                    recorded_installation is not None
                    and str(recorded_installation).strip() != installation_id
                ):
                    raise EnvironmentSyncError(
                        "environment.identity_mismatch",
                        f"{role} installation ID does not match the local identity record",
                    )
                secret_refs = result.get("secret_refs")
                if isinstance(secret_refs, Mapping):
                    raw_ref = secret_refs.get("private_key")
                    if isinstance(raw_ref, Mapping):
                        backend = raw_ref.get("backend")
                        name = raw_ref.get("name")
                        if isinstance(backend, str) and isinstance(name, str):
                            try:
                                private_key_ref = SecretReference(
                                    backend=backend, name=name
                                )
                            except ValueError:
                                private_key_ref = None
            if private_key_ref is None:
                private_key_ref = identity_secret_reference(
                    "github",
                    role,
                    app_id,
                    "private-key",
                    backend="local",
                )
            identities[role] = AdmissionAppIdentity(
                role=role,
                slug=slug,
                app_id=app_id,
                installation_id=installation_id,
                private_key_reference=private_key_ref,
                source="root/apps.yaml",
            )
        if (
            identities["adjudicator"].app_id == identities["merger"].app_id
            or identities["adjudicator"].installation_id
            == identities["merger"].installation_id
        ):
            raise EnvironmentSyncError(
                "environment.identity_mismatch",
                "adjudicator and merger App identities must be distinct",
            )
        return identities

    def _environment_secret_reader(
        self,
    ) -> Callable[[SecretReference], str | None] | None:
        stores: list[SecretStore] = []
        for store in (self.secrets, self._reviewer_secrets):
            if all(store is not existing for existing in stores):
                stores.append(store)
        readers: list[Callable[[SecretReference], Any]] = []
        for store in stores:
            read = getattr(store, "read", None)
            if callable(read):
                readers.append(read)
        if not readers:
            return None

        def read_secret(reference: SecretReference) -> str | None:
            for reader in readers:
                try:
                    value = reader(reference)
                except Exception:
                    continue
                if isinstance(value, str) and value:
                    return value
            return None

        return read_secret

    @staticmethod
    def _reviewer_private_key_reference(
        repo_id: str, seat: str
    ) -> SecretReference | None:
        from .reviewer_keys import default_reviewer_key_reference

        try:
            return default_reviewer_key_reference(repo_id, seat)
        except ValueError:
            return None

    def _environment_reviewer_plan(
        self, target: _EnvironmentTarget
    ) -> reviewer_providers.ReviewerDeploymentRequirements:
        plan_path = target.root / ".change-harness" / "reviewer-plan.json"
        empty = reviewer_providers.ReviewerDeploymentRequirements(
            github_actions_seats=(),
            reviewer_secret_names=(),
            provider_secret_names=(),
            variables=(),
        )
        if not plan_path.exists():
            return empty
        if plan_path.is_symlink() or not plan_path.is_file():
            raise EnvironmentSyncError(
                "environment.reviewer_plan_invalid",
                "reviewer plan is not a regular file",
            )
        try:
            raw_bytes = plan_path.read_bytes()
        except OSError:
            raise EnvironmentSyncError(
                "environment.reviewer_plan_invalid",
                "reviewer plan could not be read",
            ) from None
        if len(raw_bytes) > 512 * 1024:
            raise EnvironmentSyncError(
                "environment.reviewer_plan_invalid",
                "reviewer plan is too large",
            )
        try:
            document = json.loads(raw_bytes.decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError):
            raise EnvironmentSyncError(
                "environment.reviewer_plan_invalid",
                "reviewer plan is not valid JSON",
            ) from None
        if not isinstance(document, Mapping):
            raise EnvironmentSyncError(
                "environment.reviewer_plan_invalid",
                "reviewer plan must be a JSON object",
            )
        seats = document.get("seats")
        if not isinstance(seats, list):
            raise EnvironmentSyncError(
                "environment.reviewer_plan_invalid",
                "reviewer plan has no seats list",
            )
        try:
            return reviewer_providers.analyze_reviewer_seats(seats)
        except reviewer_providers.ReviewerProviderError as exc:
            message = str(exc)
            upper = message.upper()
            if (
                "PRIVATE KEY" in upper
                or "BEGIN " in upper
                or re.search(r"\b(?:sk|ck)_[A-Za-z0-9_-]{8,}", message)
                is not None
            ):
                message = "reviewer plan contains unsafe provider material"
            raise EnvironmentSyncError(
                "environment.reviewer_plan_invalid", message
            ) from None

    def _environment_sync_inputs(
        self, target: _EnvironmentTarget
    ) -> tuple[
        tuple[SecretMappingEntry, ...],
        tuple[EnvironmentVariableSetting, ...],
    ]:
        apps = self._load_app_identities(target)
        requirements = self._environment_reviewer_plan(target)
        provider_refs: dict[str, SecretReference | None] = dict(
            DEFAULT_PROVIDER_SECRET_REFERENCES
        )
        if self._environment_provider_references is not None:
            provider_refs.update(self._environment_provider_references)
        selected_provider_refs = {
            name: provider_refs.get(name)
            for name in requirements.provider_secret_names
        }
        reviewer_refs = {
            seat: self._reviewer_private_key_reference(target.repo_id, seat)
            for seat in requirements.github_actions_seats
        }
        variables: list[EnvironmentVariableSetting] = []
        for name, value in requirements.variables:
            try:
                variables.append(
                    EnvironmentVariableSetting(
                        name=name,
                        value=value,
                        source="workbuddy-code-cli",
                    )
                )
            except ValueError:
                raise EnvironmentSyncError(
                    "environment.variable_mapping_invalid",
                    "reviewer plan produced an invalid environment variable",
                ) from None
        entries = build_admission_secret_mapping(
            apps,
            secret_reader=self._environment_secret_reader(),
            signing_references=self._environment_signing_references,
            provider_references=selected_provider_refs,
            reviewer_references=reviewer_refs,
        )
        return entries, tuple(variables)

    def _environment_secret_entries(
        self, target: _EnvironmentTarget
    ) -> tuple[SecretMappingEntry, ...]:
        entries, _variables = self._environment_sync_inputs(target)
        return entries

    def store_provider_api_key(self, provider: object, api_key: object) -> dict[str, Any]:
        try:
            preset = reviewer_providers.get_provider(provider)
        except reviewer_providers.ReviewerProviderError as exc:
            raise IdentityProvisioningError(
                "ui.provider_credentials.invalid", str(exc)
            ) from None
        if (
            preset.api_key_secret_name is None
            or preset.api_key_runtime_env is None
            or preset.api_key_secret_name not in DEFAULT_PROVIDER_SECRET_REFERENCES
        ):
            raise IdentityProvisioningError(
                "ui.provider_credentials.unsupported",
                "provider does not use a personal API key secret",
            )
        if not isinstance(api_key, str) or not api_key.strip():
            raise IdentityProvisioningError(
                "ui.provider_credentials.invalid",
                "api_key must be a non-empty string",
            )
        value = api_key.strip()
        if (
            any(char in value for char in "\r\n\0")
            or len(value) > 4096
        ):
            raise IdentityProvisioningError(
                "ui.provider_credentials.invalid",
                "api_key must be a single-line token",
            )
        if "REPLACE_WITH" in value.upper():
            raise IdentityProvisioningError(
                "ui.provider_credentials.invalid",
                "api_key still contains a placeholder",
            )
        reference = DEFAULT_PROVIDER_SECRET_REFERENCES[preset.api_key_secret_name]
        store = getattr(self.secrets, "store", None)
        if not callable(store):
            raise IdentityProvisioningError(
                "ui.provider_credentials.store_unavailable",
                "local secret store cannot persist provider credentials",
            )
        try:
            store(reference, value)
        except Exception:
            raise IdentityProvisioningError(
                "ui.provider_credentials.store_failed",
                "provider API key could not be stored locally",
            ) from None
        return {
            "schema": "change-harness/ui-provider-credential/v0.1",
            "provider": preset.id,
            "secret_name": preset.api_key_secret_name,
            "runtime_env": preset.api_key_runtime_env,
            "stored": True,
            "reference": reference.to_dict(),
        }

    def _load_environment_record(self, repo_id: str) -> dict[str, Any] | None:
        if not repo_id:
            return None
        path = self._environment_record_path(repo_id)
        if path.is_symlink() or not path.is_file():
            return None
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if (
            not isinstance(document, dict)
            or document.get("schema") != ENVIRONMENT_SYNC_RECORD_SCHEMA
        ):
            return None
        return document

    def _save_environment_record(
        self, repo_id: str, document: Mapping[str, Any]
    ) -> None:
        self._prepare_state_dir()
        target = self._environment_record_path(repo_id)
        if target.is_symlink():
            raise EnvironmentSyncError(
                "environment.state_failed",
                "environment sync audit target is a symlink",
            )
        payload = json.dumps(
            dict(document), indent=2, sort_keys=True, ensure_ascii=False
        ).encode("utf-8")
        try:
            descriptor, temporary = tempfile.mkstemp(
                prefix=f".{target.name}.", suffix=".tmp", dir=self.state_dir
            )
        except OSError:
            raise EnvironmentSyncError(
                "environment.state_failed",
                "environment sync audit record could not be persisted",
            ) from None
        temporary_path = Path(temporary)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, target)
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
        except OSError:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise EnvironmentSyncError(
                "environment.state_failed",
                "environment sync audit record could not be persisted",
            ) from None
        except BaseException:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                temporary_path.unlink()
            except OSError:
                pass
            raise

    @staticmethod
    def _environment_record_payload(
        result: Mapping[str, Any], recorded_at: str
    ) -> dict[str, Any]:
        branch_policies = result.get("branch_policies")
        return {
            "schema": ENVIRONMENT_SYNC_RECORD_SCHEMA,
            "recorded_at": recorded_at,
            "host": str(result.get("host") or ""),
            "repository": str(result.get("repository") or ""),
            "environment": str(result.get("environment") or ""),
            "deployment_branch": str(result.get("deployment_branch") or ""),
            "status": str(result.get("status") or ""),
            "complete": bool(result.get("complete")),
            "environment_action": str(result.get("environment_action") or ""),
            "environment_written": bool(result.get("environment_written")),
            "branch_policies_changed": bool(
                result.get("branch_policies_changed")
            ),
            "branch_policies": (
                dict(branch_policies)
                if isinstance(branch_policies, Mapping)
                else {}
            ),
            "secret_mapping": [
                dict(item)
                for item in result.get("secret_mapping") or []
                if isinstance(item, Mapping)
            ],
            "available_secrets": [
                str(name) for name in result.get("available_secrets") or []
            ],
            "missing_secrets": [
                str(name) for name in result.get("missing_secrets") or []
            ],
            "written_secret_names": [
                str(name) for name in result.get("written_secret_names") or []
            ],
            "variables": [
                dict(item)
                for item in result.get("variables") or []
                if isinstance(item, Mapping)
            ],
            "variable_names": [
                str(name) for name in result.get("variable_names") or []
            ],
            "written_variable_names": [
                str(name) for name in result.get("written_variable_names") or []
            ],
            "plan_digest": str(result.get("plan_digest") or ""),
            "protected": False,
            "verified": False,
            "protection_claimed": False,
        }

    @staticmethod
    def _last_sync_summary(
        record: Mapping[str, Any] | None,
    ) -> dict[str, Any] | None:
        if not isinstance(record, Mapping):
            return None
        return {
            "recorded_at": str(record.get("recorded_at") or ""),
            "status": str(record.get("status") or ""),
            "complete": bool(record.get("complete")),
            "environment_action": str(record.get("environment_action") or ""),
            "environment_written": bool(record.get("environment_written")),
            "branch_policies_changed": bool(
                record.get("branch_policies_changed")
            ),
            "written_secret_names": [
                str(item)
                for item in record.get("written_secret_names") or []
                if isinstance(item, str)
            ],
            "variable_names": [
                str(item)
                for item in record.get("variable_names") or []
                if isinstance(item, str)
            ],
            "written_variable_names": [
                str(item)
                for item in record.get("written_variable_names") or []
                if isinstance(item, str)
            ],
            "available_secrets": [
                str(item)
                for item in record.get("available_secrets") or []
                if isinstance(item, str)
            ],
            "missing_secrets": [
                str(item)
                for item in record.get("missing_secrets") or []
                if isinstance(item, str)
            ],
            "plan_digest": str(record.get("plan_digest") or ""),
            "protected": False,
            "verified": False,
            "protection_claimed": False,
        }

    def environment_sync_preview(
        self, entry: Any, *, branch: str | None = None
    ) -> dict[str, Any]:
        target = self._environment_target(entry, branch=branch)
        entries, variables = self._environment_sync_inputs(target)
        return preview_environment_sync(
            self._environment_admin,
            repository=target.repository,
            branch=target.branch,
            environment=target.environment,
            secret_entries=entries,
            variables=variables,
        )

    def environment_sync_confirm(
        self,
        entry: Any,
        *,
        branch: str | None = None,
        expected_digest: str | None = None,
    ) -> dict[str, Any]:
        target = self._environment_target(entry, branch=branch)
        entries, variables = self._environment_sync_inputs(target)
        result = confirm_environment_sync(
            self._environment_admin,
            repository=target.repository,
            branch=target.branch,
            environment=target.environment,
            secret_entries=entries,
            variables=variables,
            expected_digest=expected_digest,
        )
        record = self._environment_record_payload(
            result, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        )
        with self._lock:
            self._save_environment_record(target.repo_id, record)
        return result

    def environment_sync_status(self, entry: Any) -> dict[str, Any]:
        host = host_for_entry(entry)
        repository = str(getattr(entry, "full_name", "") or "")
        repo_id = str(getattr(entry, "repo_id", "") or "")
        record = self._load_environment_record(repo_id) if repo_id else None
        document: dict[str, Any] = {
            "schema": ENVIRONMENT_SYNC_STATUS_SCHEMA,
            "host": host,
            "repository": repository,
            "environment": ADMISSION_ENVIRONMENT,
            "deployment_branch": None,
            "state": "unavailable",
            "status": "unavailable",
            "available": host == "github",
            "can_preview": False,
            "can_confirm": False,
            "requires_local_github_auth": host == "github",
            "preview_required": True,
            "verified": False,
            "protected": False,
            "protection_claimed": False,
            "secret_names": list(ADMISSION_SECRET_NAMES),
            "secret_mapping": [],
            "available_secret_names": [],
            "missing_secret_names": list(ADMISSION_SECRET_NAMES),
            "required_missing_secret_names": list(ADMISSION_APP_SECRET_NAMES),
            "variables": [],
            "variable_names": [],
            "blockers": [],
            "last_sync": self._last_sync_summary(record),
            "api": {
                "status": (
                    f"/api/v1/repos/{repo_id}/identity/environment"
                    if repo_id
                    else None
                ),
                "sync": (
                    f"/api/v1/repos/{repo_id}/identity/environment/sync"
                    if repo_id
                    else None
                ),
            },
        }
        if host != "github":
            document["blockers"] = [
                "admission environment sync is available only for GitHub repositories"
            ]
            return document
        try:
            target = self._environment_target(entry)
        except EnvironmentSyncError as exc:
            document["state"] = "blocked"
            document["status"] = "blocked"
            document["error_code"] = exc.code
            document["blockers"] = [exc.message]
            return document
        document["deployment_branch"] = target.branch
        try:
            entries, variables = self._environment_sync_inputs(target)
        except EnvironmentSyncError as exc:
            document["state"] = "blocked"
            document["status"] = "blocked"
            document["error_code"] = exc.code
            document["blockers"] = [exc.message]
            return document
        remote_secret_names: frozenset[str] = frozenset()
        try:
            auth = self._environment_admin.auth_status(target.repository)
            if auth.authenticated and auth.repository:
                remote_secret_names = frozenset(
                    self._environment_admin.list_secret_names(
                        target.repository, target.environment
                    )
                )
        except Exception:  # noqa: BLE001 - local status remains usable offline
            remote_secret_names = frozenset()
        available = [entry_item.name for entry_item in entries if entry_item.available]
        missing = [
            entry_item.name
            for entry_item in entries
            if not entry_item.available and entry_item.name not in remote_secret_names
        ]
        required_missing = [
            name
            for name in missing_required_secret_names(entries)
            if name not in remote_secret_names
        ]
        blockers = environment_sync_blockers(
            entries, remote_secret_names=remote_secret_names
        )
        variable_names = [item.name for item in variables]
        state = "missing_secrets" if required_missing else "ready"
        if not required_missing and isinstance(record, Mapping):
            recorded_available = [
                str(item)
                for item in record.get("available_secrets") or []
                if isinstance(item, str)
            ]
            recorded_missing = [
                str(item)
                for item in record.get("missing_secrets") or []
                if isinstance(item, str)
            ]
            recorded_variables = [
                str(item)
                for item in record.get("variable_names") or []
                if isinstance(item, str)
            ]
            record_variables_ok = (
                recorded_variables == variable_names
                if "variable_names" in record
                else not variable_names
            )
            if (
                record.get("repository") == target.repository
                and record.get("deployment_branch") == target.branch
                and recorded_available == available
                and recorded_missing == missing
                and record_variables_ok
                and record.get("status") in {"synced", "partial"}
            ):
                state = str(record.get("status"))
        document.update(
            {
                "deployment_branch": target.branch,
                "state": state,
                "status": state,
                "can_preview": True,
                "can_confirm": not required_missing,
                "secret_names": [entry_item.name for entry_item in entries],
                "secret_mapping": [
                    entry_item.public_dict() for entry_item in entries
                ],
                "available_secret_names": available,
                "missing_secret_names": missing,
                "required_missing_secret_names": required_missing,
                "variables": [item.public_dict() for item in variables],
                "variable_names": variable_names,
                "blockers": blockers,
            }
        )
        return document

    def begin(
        self,
        entry: Any,
        role: str,
        *,
        owner: str | None = None,
        owner_kind: str = "user",
    ) -> dict[str, Any]:
        if role not in ROLES:
            raise IdentityProvisioningError(
                "ui.identity.invalid_role", "role must be adjudicator or merger"
            )
        host = host_for_entry(entry)
        repo_id = str(getattr(entry, "repo_id", "") or "")
        full_name = str(getattr(entry, "full_name", "") or "")
        if host == "unknown":
            raise IdentityProvisioningError(
                "ui.identity.unsupported_host",
                "no supported host remote was detected (github, gitlab, or gerrit)",
            )
        try:
            request = IdentityRequest(
                role=role,
                repository=full_name,
                owner=owner if owner_kind == "organization" else None,
                owner_kind=owner_kind,
                redirect_uri=self.callback_uri if host == "github" else None,
                context={"repo_id": repo_id} if repo_id else {},
            )
        except ValueError as exc:
            raise IdentityProvisioningError(
                "ui.identity.invalid_request",
                "identity request is invalid: " + str(exc),
            ) from exc
        if host == "github":
            self._prepare_state_dir()
            try:
                begin = self._github.begin(request)
            except (ValueError, SafeIdentityError) as exc:
                raise IdentityProvisioningError(
                    "ui.identity.begin_failed", str(exc)
                ) from exc
            result = begin.result
            transaction = begin.transaction
            if transaction is not None:
                with self._lock:
                    self._save_record(
                        repo_id,
                        role,
                        result,
                        apps_recorded=False,
                        apps_error=None,
                    )
            return {
                "schema": BEGIN_SCHEMA,
                "host": host,
                "role": role,
                "result": result.to_dict(),
                "consent_url": result.consent_url,
                "callback_url": result.callback_url,
                "manifest": begin.manifest,
                "manifest_action": begin.manifest_action,
            }
        adapter = self._gitlab if host == "gitlab" else self._gerrit
        try:
            begin = adapter.begin(request)
        except (ValueError, SafeIdentityError) as exc:
            raise IdentityProvisioningError(
                "ui.identity.begin_failed", str(exc)
            ) from exc
        return {
            "schema": BEGIN_SCHEMA,
            "host": host,
            "role": role,
            "result": begin.result.to_dict(),
            "consent_url": begin.result.consent_url,
            "callback_url": begin.result.callback_url,
        }

    def reconcile_installation(
        self,
        entry: Any,
        role: str,
        *,
        http: Any = None,
        jwt: str | None = None,
    ) -> dict[str, Any]:
        """Query GitHub App installations and mark a created App installed.

        This is the recovery path when the human install click succeeds on
        GitHub but the loopback setup_url callback did not fire. It reads the
        local App private key only to sign a short-lived App JWT; the key,
        JWT, and installation token never enter the response or logs.
        """
        if role not in ROLES:
            raise IdentityProvisioningError(
                "ui.identity.invalid_role", "role must be adjudicator or merger"
            )
        if host_for_entry(entry) != "github":
            raise IdentityProvisioningError(
                "ui.identity.reconcile_unsupported",
                "installation reconciliation is only available for GitHub",
            )
        repo_id = str(getattr(entry, "repo_id", "") or "")
        repository = str(getattr(entry, "full_name", "") or "")
        with self._lock:
            records = self._load_state(repo_id)
            record = records.get(role)
            if not isinstance(record, Mapping) or not isinstance(
                record.get("result"), Mapping
            ):
                raise IdentityProvisioningError(
                    "ui.identity.missing", "create the App identity first"
                )
            result = dict(record["result"])
            if result.get("status") not in {
                "created",
                "consent_pending",
                "installed",
                "verified",
            }:
                raise IdentityProvisioningError(
                    "ui.identity.reconcile_not_ready",
                    "the App must be created before checking installation",
                )
            metadata = dict(result.get("metadata") or {})
            app_id = str(metadata.get("app_id") or "")
            refs = result.get("secret_refs") or {}
            private_ref = refs.get("private_key") if isinstance(refs, Mapping) else None
            if not isinstance(private_ref, Mapping):
                raise IdentityProvisioningError(
                    "ui.identity.missing_private_key",
                    "local App private key reference is missing",
                )
            try:
                reference = SecretReference(
                    backend=str(private_ref.get("backend") or ""),
                    name=str(private_ref.get("name") or ""),
                )
            except ValueError as exc:
                raise IdentityProvisioningError(
                    "ui.identity.missing_private_key",
                    "local App private key reference is invalid",
                ) from exc
            reader = getattr(self.secrets, "read", None)
            pem = reader(reference) if callable(reader) else None
            if not pem:
                raise IdentityProvisioningError(
                    "ui.identity.missing_private_key",
                    "local App private key is not available",
                )
            repository = str(metadata.get("repository") or repository)
        try:
            installation_id = find_installation(
                app_id, pem, repository, http=http, jwt=jwt
            )
        except InstallationLookupError as exc:
            raise IdentityProvisioningError(exc.code, exc.message) from None
        with self._lock:
            records = self._load_state(repo_id)
            record = records.get(role)
            if not isinstance(record, Mapping) or not isinstance(
                record.get("result"), Mapping
            ):
                raise IdentityProvisioningError(
                    "ui.identity.missing", "identity record disappeared"
                )
            updated = dict(record["result"])
            updated["status"] = "installed"
            updated["installation_id"] = installation_id
            updated_metadata = dict(updated.get("metadata") or {})
            updated_metadata["install_requires_human"] = False
            updated_metadata["installation_reconciled"] = True
            updated["metadata"] = updated_metadata
            blockers = updated.get("blockers")
            if isinstance(blockers, list):
                updated["blockers"] = [
                    item
                    for item in blockers
                    if "installation requires a human click" not in str(item)
                ]
            # Verify the installation's effective permissions and repository
            # access with the locally held App key. A failed or unavailable
            # inspection never upgrades the status to verified; the existing
            # installed state and blockers remain truthful.
            try:
                access = inspect_installation(
                    app_id, pem, installation_id, http=http, jwt=jwt
                )
                assessment = verify_grants(
                    role_profile(role), github_grants(access.permissions)
                )
                permission_blockers = list(assessment.blockers())
                target_repo = str(
                    updated_metadata.get("repository") or repository or ""
                )
                if (
                    target_repo
                    and access.repositories
                    and target_repo not in access.repositories
                ):
                    permission_blockers.append(
                        "the installation does not include the target repository"
                    )
                if permission_blockers:
                    updated["status"] = "installed"
                    updated["blockers"] = permission_blockers
                    updated_metadata["permission_check"] = "failed"
                else:
                    updated["status"] = "verified"
                    updated["permissions"] = [
                        grant.to_dict() for grant in assessment.actual
                    ]
                    updated["blockers"] = []
                    updated_metadata["permission_check"] = "verified"
                    if access.repository_selection is not None:
                        updated_metadata["repository_selection"] = (
                            access.repository_selection
                        )
            except (InstallationLookupError, ValueError):
                existing = updated.get("blockers")
                current = list(existing) if isinstance(existing, list) else []
                if not any(
                    "permission verification" in str(item).lower()
                    for item in current
                ):
                    current.append(
                        "permission verification could not be completed from the local App key"
                    )
                updated["status"] = "installed"
                updated["blockers"] = current
                updated_metadata["permission_check"] = "unavailable"
            updated["metadata"] = updated_metadata
            apps_recorded = bool(record.get("apps_recorded"))
            apps_error = record.get("apps_error")
            try:
                from .api import record_provisioned_app_metadata

                metadata = updated.get("metadata") or {}
                slug = metadata.get("app_slug")
                recorded_app_id = metadata.get("app_id")
                if isinstance(slug, str) and recorded_app_id is not None:
                    record_provisioned_app_metadata(
                        Path(str(getattr(entry, "path", "") or "")),
                        role=role,
                        slug=slug,
                        app_id=recorded_app_id,
                        installation_id=installation_id,
                    )
                    apps_recorded = True
                    apps_error = None
            except Exception:  # noqa: BLE001 - keep the reconciled identity state
                apps_error = "root/apps.yaml metadata could not be recorded automatically"
            record = dict(record)
            record["result"] = updated
            record["apps_recorded"] = apps_recorded
            record["apps_error"] = apps_error
            records[role] = record
            self._save_state(repo_id, records)
        return {"schema": BEGIN_SCHEMA, "result": updated, "changed": True}

    def handle_callback(self, query_string: str) -> dict[str, Any]:
        """Consume a loopback GitHub callback bound to a local transaction."""

        pairs = parse_qsl(query_string, keep_blank_values=True)
        state_values = [value for key, value in pairs if key == "state"]
        if state_values and len(set(state_values)) != 1:
            raise IdentityProvisioningError(
                "ui.identity.callback_invalid", "conflicting duplicate state parameter"
            )
        other_keys = [key for key, _value in pairs if key != "state"]
        if len(set(other_keys)) != len(other_keys):
            raise IdentityProvisioningError(
                "ui.identity.callback_invalid", "duplicate callback parameter"
            )
        query = dict(pairs)
        if "code_verifier" in query:
            raise IdentityProvisioningError(
                "ui.identity.callback_invalid",
                "the callback must not supply code_verifier",
            )
        allowed = {
            "state",
            "code",
            "error",
            "error_description",
            "installation_id",
            "setup_action",
            "phase",
        }
        if set(query) - allowed:
            raise IdentityProvisioningError(
                "ui.identity.callback_invalid", "unexpected callback parameter"
            )
        state = query.get("state")
        if not isinstance(state, str) or not state:
            raise IdentityProvisioningError(
                "ui.identity.state_missing", "callback has no consent state"
            )
        with self._lock:
            try:
                transaction = self._consents.peek(state)
            except ConsentError as exc:
                raise IdentityProvisioningError(
                    "ui.identity.state_invalid", str(exc)
                ) from exc
            phase = transaction.phase
            repo_id = self._repo_id_for_transaction(transaction)
            error_value = query.get("error") or None
            if "code" in query or error_value is not None:
                if phase != "manifest":
                    raise IdentityProvisioningError(
                        "ui.identity.state_invalid",
                        "consent state is not a manifest callback",
                    )
                if "installation_id" in query:
                    raise IdentityProvisioningError(
                        "ui.identity.callback_invalid",
                        "callback must not carry both code and installation_id",
                    )
                callback = IdentityCallback(
                    state=state,
                    code=query.get("code") or None,
                    code_verifier=transaction.verifier,
                    error=error_value,
                )
            elif "installation_id" in query:
                if phase != "install":
                    raise IdentityProvisioningError(
                        "ui.identity.state_invalid",
                        "consent state is not an installation callback",
                    )
                callback = IdentityCallback(
                    state=state,
                    installation_id=query.get("installation_id"),
                    setup_action=query.get("setup_action") or None,
                    error=error_value,
                )
            else:
                raise IdentityProvisioningError(
                    "ui.identity.callback_invalid",
                    "callback carries neither a manifest code nor an installation id",
                )
            try:
                result = self._github.complete(callback)
            except ConsentError as exc:
                raise IdentityProvisioningError(
                    "ui.identity.state_invalid", str(exc)
                ) from exc
            except (ValueError, SafeIdentityError) as exc:
                error_result = IdentityResult(
                    role=transaction.role,
                    host="github",
                    status="error",
                    blockers=(str(exc),),
                    callback_url=self.callback_uri,
                )
                self._save_record(
                    repo_id,
                    transaction.role,
                    error_result,
                    apps_recorded=False,
                    apps_error=None,
                )
                return {
                    "repo_id": repo_id,
                    "role": transaction.role,
                    "status": "error",
                    "result": error_result.to_dict(),
                    "install_required": False,
                    "apps_recorded": False,
                    "apps_error": None,
                }
            entry = self.workspace.get(repo_id)
            apps_recorded = False
            apps_error: str | None = None
            if entry is not None and result.status in {
                "created",
                "installed",
                "verified",
            }:
                slug = result.metadata.get("app_slug")
                app_id = result.metadata.get("app_id")
                if isinstance(slug, str) and isinstance(app_id, (str, int)):
                    try:
                        from .api import record_provisioned_app_metadata

                        record_provisioned_app_metadata(
                            Path(entry.path),
                            role=result.role,
                            slug=slug,
                            app_id=app_id,
                            installation_id=result.installation_id,
                        )
                        apps_recorded = True
                    except Exception:  # noqa: BLE001 - do not lose the identity result
                        apps_error = (
                            "root/apps.yaml metadata could not be recorded automatically"
                        )
            self._save_record(
                repo_id,
                result.role,
                result,
                apps_recorded=apps_recorded,
                apps_error=apps_error,
            )
            return {
                "repo_id": repo_id,
                "role": result.role,
                "status": result.status,
                "result": result.to_dict(),
                "install_required": result.status == "created",
                "apps_recorded": apps_recorded,
                "apps_error": apps_error,
            }


def default_identity_state_dir(workspace_path: Path | str | None) -> Path:
    if workspace_path is not None:
        return Path(workspace_path).expanduser().resolve().parent / "identity"
    return resources.state_home() / "identity"


__all__ = [
    "BEGIN_SCHEMA",
    "CONSENT_DIRECTORY",
    "CONSENT_SCHEMA",
    "IdentityProvisioningError",
    "LocalConsentStore",
    "LocalIdentityService",
    "LocalSecretStore",
    "SCHEMA",
    "default_identity_state_dir",
    "host_for_entry",
    "host_from_remote_url",
]
