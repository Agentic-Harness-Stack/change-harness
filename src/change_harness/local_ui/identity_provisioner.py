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
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from .. import resources
from ..hosts.gerrit_identity import GerritIdentityProvisioner
from ..hosts.github_identity import (
    GitHubIdentityProvisioner,
    InstallationInspector,
)
from ..hosts.github_settings import HttpTransport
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
)

SCHEMA = "change-harness/ui-identity-state/v0.1"
BEGIN_SCHEMA = "change-harness/ui-identity-begin/v0.1"
CONSENT_SCHEMA = "change-harness/ui-identity-consent/v0.1"
CONSENT_DIRECTORY = "consents"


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
    ) -> None:
        self.workspace = workspace
        self.state_dir = Path(state_dir).expanduser()
        self.callback_uri = callback_uri
        self.secrets: SecretStore = (
            secret_store
            if secret_store is not None
            else LocalSecretStore(self.state_dir / "secrets")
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
        self._consents.prune_expired()

    def _state_path(self, repo_id: str) -> Path:
        digest = hashlib.sha256(repo_id.encode("utf-8")).hexdigest()[:24]
        return self.state_dir / f"identity-{digest}.json"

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

    def handle_callback(self, query_string: str) -> dict[str, Any]:
        """Consume a loopback GitHub callback bound to a local transaction."""

        pairs = parse_qsl(query_string, keep_blank_values=True)
        keys = [key for key, _value in pairs]
        if len(set(keys)) != len(keys):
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
