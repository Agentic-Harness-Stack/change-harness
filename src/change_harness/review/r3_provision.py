"""Deterministic, offline R3 root-kit provisioning.

This adapter turns validated deployment inputs into an unsigned candidate root
kit: a candidate review policy, an unsigned seat-registry candidate, an
unsigned standing-grant candidate, and a verification-provider candidate.  It
reads no private key, performs no network access, signs nothing, and never
claims that R3 is live.  Root review and offline signing remain separate
operations.

``preview_kit`` only describes the bytes that would be written.  ``write_kit``
is opt-in (``confirm=True``) and refuses unsafe targets: absolute or traversal
paths, symlinks, non-file targets, paths outside the caller root, and existing
non-empty files unless ``force=True`` is also given.

The kit reuses the builders and validators in :mod:`change_harness.review.r3_seats`;
quorum floors, duplicate detection, protected grant scopes, timestamp checks,
placeholder detection, and secret detection are not reimplemented here.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NoReturn

from .r3_seats import (
    build_review_policy,
    build_seat_registry_candidate,
    build_standing_grant_candidate,
    validate_review_policy,
    validate_seat_registry_candidate,
    validate_standing_grant_candidate,
)

KIT_SCHEMA = "change-harness/r3-root-kit/v0.1"
PREVIEW_SCHEMA = "change-harness/r3-root-kit-preview/v0.1"
WRITE_SCHEMA = "change-harness/r3-root-kit-write/v0.1"
VERIFICATION_SCHEMA = "change-harness/verification-provider/v0.1"

REVIEW_POLICY_FILE = "root/review-policy.candidate.json"
SEAT_REGISTRY_FILE = "root/seat-registry.candidate.json"
STANDING_GRANT_FILE = "root/standing-grants.candidate.json"
VERIFICATION_FILE = "root/verification.candidate.json"

KIT_FILES: tuple[tuple[str, str], ...] = (
    ("review_policy", REVIEW_POLICY_FILE),
    ("seat_registry", SEAT_REGISTRY_FILE),
    ("standing_grant", STANDING_GRANT_FILE),
    ("verification", VERIFICATION_FILE),
)

VERIFICATION_PROVIDERS = ("base-ref", "hidden-tests")
_HIDDEN_SUITE_VALUES = frozenset({"disabled", "enabled"})
DEFAULT_VERIFICATION: Mapping[str, str] = {
    "schema": VERIFICATION_SCHEMA,
    "provider": "base-ref",
    "command": "python -m pytest",
    "workflow": ".github/workflows/base-ref.yml",
    "hidden_suite": "disabled",
}
_VERIFICATION_FIELDS = frozenset(DEFAULT_VERIFICATION)

_KIT_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "status",
        "unsigned",
        "private_keys",
        "review_policy",
        "seat_registry",
        "standing_grant",
        "verification",
    }
)
_DOCUMENT_KEYS = frozenset({key for key, _ in KIT_FILES})
_REPO_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_ABSOLUTE_PATH = re.compile(
    r"^(?:/|\\\\|[A-Za-z]:[\\/]|~[\\/]|file://)", re.IGNORECASE
)
_REQUIRED_RISKS = ("R2", "R3", "C0")
_SECRET_MARKERS = (
    "-----BEGIN",
    "PRIVATE KEY",
    "OPENSSH PRIVATE",
    "SSH-RSA ",
    "SSH-ED25519 ",
    "GHP_",
    "GHO_",
    "GHS_",
    "GITHUB_PAT_",
    "XOXB-",
    "XOXP-",
    "AKIA",
)


class R3ProvisionError(ValueError):
    """A root kit cannot be built, previewed, or written safely."""


ProvisionError = R3ProvisionError


def _fail(message: str) -> NoReturn:
    raise R3ProvisionError(message)


def _repo_name(value: object) -> str:
    if not isinstance(value, str):
        _fail("repo must be a string such as 'owner/name'")
    text = value
    if text != text.strip():
        _fail("repo must not have leading or trailing whitespace")
    if not text:
        _fail("repo must be a non-empty 'owner/name' string")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        _fail("repo must not contain control characters")
    upper = text.upper()
    for marker in _SECRET_MARKERS:
        if marker in upper:
            _fail("repo must not contain private key or secret material")
    if "REPLACE_WITH" in upper:
        _fail("repo must not contain a REPLACE_WITH placeholder")
    if _REPO_NAME.fullmatch(text) is None:
        _fail(
            "repo must be an 'owner/name' repository identifier, not an absolute "
            "path, traversal, URL, or path with extra segments"
        )
    return text


def _reject_unsafe_strings(value: object, label: str = "kit") -> None:
    if isinstance(value, str):
        upper = value.upper()
        for marker in _SECRET_MARKERS:
            if marker in upper:
                _fail(f"{label} must not contain private key or secret material")
        if "REPLACE_WITH" in upper:
            _fail(f"{label} must not contain a REPLACE_WITH placeholder")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            _reject_unsafe_strings(key, f"{label} key")
            _reject_unsafe_strings(item, f"{label}.{key}")
        return
    if isinstance(value, (str, bytes, bytearray)):
        return
    if isinstance(value, Sequence):
        for index, item in enumerate(value):
            _reject_unsafe_strings(item, f"{label}[{index}]")


def _verification_text(document: Mapping[str, Any], field: str) -> str:
    value = document.get(field)
    if not isinstance(value, str) or not value:
        _fail(f"verification provider {field} must be a non-empty string")
    if value != value.strip():
        _fail(
            f"verification provider {field} must not have leading or trailing "
            "whitespace"
        )
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        _fail(f"verification provider {field} must not contain control characters")
    normalized = value.replace("\\", "/")
    for token in normalized.split():
        candidate = token.split("=", 1)[-1]
        if _ABSOLUTE_PATH.match(candidate) is not None:
            _fail(f"verification provider {field} must not contain an absolute path")
        if candidate == ".." or candidate.startswith("../") or "/../" in candidate:
            _fail(f"verification provider {field} must not contain a traversal path")
    upper = value.upper()
    for marker in _SECRET_MARKERS:
        if marker in upper:
            _fail(
                f"verification provider {field} must not contain private key or "
                "secret material"
            )
    if "REPLACE_WITH" in upper:
        _fail(f"verification provider {field} must not contain a REPLACE_WITH placeholder")
    return value


def build_verification_provider(overrides: object = None) -> dict[str, Any]:
    """Build a ``change-harness/verification-provider/v0.1`` candidate.

    The default selects the ``base-ref`` provider with the standard pytest
    command and base-ref workflow.  ``overrides`` is an optional mapping merged
    over those defaults so callers can select ``hidden-tests`` or adjust the
    command, workflow, or hidden-suite flag.  A ``hidden-tests`` provider still
    needs its separate ``root/hidden-tests.json`` binding and pinned evidence;
    those files remain preflight inputs and are deliberately not read here.
    """

    document: dict[str, Any] = dict(DEFAULT_VERIFICATION)
    if overrides is not None:
        if not isinstance(overrides, Mapping):
            _fail("verification provider overrides must be an object")
        unknown = sorted(set(overrides) - _VERIFICATION_FIELDS)
        if unknown:
            _fail(
                "verification provider overrides have unknown fields: "
                + ", ".join(map(str, unknown))
            )
        document.update(overrides)
    validate_verification_provider(document)
    return document


def validate_verification_provider(document: object) -> None:
    """Validate a verification-provider candidate; return ``None``.

    The provider is ``base-ref`` or ``hidden-tests``; ``hidden_suite`` is
    ``enabled`` or ``disabled``; ``command`` and ``workflow`` must be
    non-empty, relative, and free of placeholders and secret material.  The
    document is self-contained: hidden-test bindings and evidence are not read
    or required here.
    """

    if not isinstance(document, Mapping):
        _fail("verification provider must be an object")
    unknown = sorted(set(document) - _VERIFICATION_FIELDS)
    if unknown:
        _fail(
            "verification provider has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    if document.get("schema") != VERIFICATION_SCHEMA:
        _fail(f"verification provider schema must be {VERIFICATION_SCHEMA}")
    if document.get("provider") not in VERIFICATION_PROVIDERS:
        _fail("verification provider must be base-ref or hidden-tests")
    if document.get("hidden_suite") not in _HIDDEN_SUITE_VALUES:
        _fail("verification hidden_suite must be enabled or disabled")
    _verification_text(document, "command")
    _verification_text(document, "workflow")
    _reject_unsafe_strings(document, "verification provider")


def _document(value: object, key: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail(f"root kit {key} must be an object")
    return value


def _seat_names(document: Mapping[str, Any], key: str) -> list[str]:
    raw = document.get(key)
    if isinstance(raw, (str, bytes, bytearray)) or not isinstance(raw, Sequence):
        _fail(f"root kit {key} must be a sequence of seat names")
    seats = [item for item in raw if isinstance(item, str)]
    if len(seats) != len(raw):
        _fail(f"root kit {key} must contain only seat names")
    return seats


def _scope_seat_names(scope: Mapping[str, Any]) -> list[str] | None:
    raw = scope.get("required_seats")
    if raw is None:
        return None
    if isinstance(raw, (str, bytes, bytearray)) or not isinstance(raw, Sequence):
        _fail("root kit grant scope required_seats must be a sequence of seat names")
    seats = [item for item in raw if isinstance(item, str)]
    if len(seats) != len(raw):
        _fail("root kit grant scope required_seats must contain only seat names")
    return seats


def _reject_expired_grant(grant: Mapping[str, Any]) -> None:
    raw_end = grant.get("valid_until")
    if not isinstance(raw_end, str):
        _fail("root kit standing grant valid_until must be an RFC3339 UTC timestamp")
    end = datetime.fromisoformat(raw_end.replace("Z", "+00:00"))
    if end <= datetime.now(UTC):
        _fail(
            "root kit standing grant is expired: valid_until must be in the future"
        )


def validate_kit(kit: object) -> None:
    """Validate an unsigned candidate root kit and its cross-document coherence.

    Duplicate seats, principals, or key ids; weakened R2/R3/C0 quorums; C0 and
    C0-scoped grant violations; malformed or expired windows; placeholders; and
    secret-looking values raise :class:`R3ProvisionError` (or the more specific
    :class:`change_harness.review.r3_seats.R3SeatsError`).  The function returns
    ``None`` and never writes or signs anything.
    """

    if not isinstance(kit, Mapping):
        _fail("root kit must be an object")
    unknown = sorted(set(kit) - _KIT_FIELDS)
    if unknown:
        _fail(f"root kit has unknown fields: {', '.join(map(str, unknown))}")
    missing = sorted(_DOCUMENT_KEYS - set(kit))
    if missing:
        _fail(f"root kit is missing documents: {', '.join(missing)}")
    if kit.get("schema") != KIT_SCHEMA:
        _fail(f"root kit schema must be {KIT_SCHEMA}")
    if kit.get("status") != "unsigned-candidate":
        _fail("root kit status must be 'unsigned-candidate'")
    if kit.get("unsigned") is not True:
        _fail("root kit must be marked unsigned")
    if kit.get("private_keys") is not False:
        _fail("root kit must be marked as containing no private keys")
    if "repo" not in kit:
        _fail("root kit must carry a repo")
    _repo_name(kit["repo"])

    policy = _document(kit["review_policy"], "review_policy")
    registry = _document(kit["seat_registry"], "seat_registry")
    grant = _document(kit["standing_grant"], "standing_grant")
    verification = _document(kit["verification"], "verification")

    validate_review_policy(policy)
    validate_seat_registry_candidate(registry)
    validate_standing_grant_candidate(grant)
    validate_verification_provider(verification)
    _reject_unsafe_strings(kit)

    for risk in _REQUIRED_RISKS:
        rules = policy.get("rules")
        if not isinstance(rules, Mapping) or risk not in rules:
            _fail(f"root kit review policy must define the {risk} rule")

    raw_bindings = registry.get("bindings")
    if not isinstance(raw_bindings, Sequence):
        _fail("root kit seat registry bindings must be a sequence")
    registry_seats: list[str] = []
    for index, binding in enumerate(raw_bindings):
        if not isinstance(binding, Mapping) or not isinstance(
            binding.get("seat"), str
        ):
            _fail(f"root kit seat registry bindings[{index}] is malformed")
        registry_seats.append(binding["seat"])

    policy_seats = _seat_names(policy, "allowed_seats")
    if set(policy_seats) != set(registry_seats):
        _fail(
            "root kit review policy allowed_seats must match the seat registry "
            "seats exactly"
        )

    grant_seats = _seat_names(grant, "required_seats")
    unknown_grant_seats = sorted(set(grant_seats) - set(registry_seats))
    if unknown_grant_seats:
        _fail(
            "root kit standing grant names seats absent from the registry: "
            + ", ".join(unknown_grant_seats)
        )

    rules = policy.get("rules")
    if not isinstance(rules, Mapping):
        _fail("root kit review policy rules must be an object")
    r3_rule = rules.get("R3")
    if not isinstance(r3_rule, Mapping):
        _fail("root kit review policy must define the R3 rule")
    r3_required = r3_rule.get("required")
    if isinstance(r3_required, bool) or not isinstance(r3_required, int):
        _fail("root kit review policy R3 required must be an integer")
    grant_seat_set = set(grant_seats)
    if len(grant_seat_set) < r3_required:
        _fail(
            "root kit standing grant required_seats must satisfy the R3 policy "
            f"quorum floor of {r3_required} distinct seats"
        )

    raw_scopes = grant.get("scopes")
    if not isinstance(raw_scopes, Sequence):
        _fail("root kit standing grant scopes must be a sequence")
    for index, raw_scope in enumerate(raw_scopes):
        if not isinstance(raw_scope, Mapping):
            _fail(f"root kit standing grant scopes[{index}] must be an object")
        scope_seats = _scope_seat_names(raw_scope)
        if scope_seats is not None:
            unknown_scope_seats = sorted(set(scope_seats) - set(registry_seats))
            if unknown_scope_seats:
                _fail(
                    f"root kit standing grant scopes[{index}] names seats absent "
                    "from the registry: " + ", ".join(unknown_scope_seats)
                )
            missing_grant_seats = sorted(set(scope_seats) - grant_seat_set)
            if missing_grant_seats:
                _fail(
                    f"root kit standing grant scopes[{index}] required_seats must "
                    "be a subset of grant required_seats; missing: "
                    + ", ".join(missing_grant_seats)
                )
        if raw_scope.get("risk") == "C0-SCOPED":
            effective = scope_seats if scope_seats is not None else grant_seats
            if len(set(effective)) < 2:
                _fail(
                    f"root kit standing grant scopes[{index}] is C0-scoped and "
                    "requires at least two distinct reviewer seats"
                )

    _reject_expired_grant(grant)


def build_kit(
    repo: object,
    seats: object,
    grant_id: object,
    valid_from: object,
    valid_until: object,
    scopes: object,
    forbidden_paths: object = (),
    verification: object = None,
) -> dict[str, Any]:
    """Build a deterministic unsigned candidate root kit.

    ``seats`` is a seat-registry roster: a sequence of binding objects (or an
    agent-to-binding mapping) with ``seat``, ``principal``, ``vendor``,
    ``model_family``, ``framework``, ``context``, and ``key_id``.  The review
    policy is built from the registry's seat names, and the grant is built with
    all of those seats by default.  The verification provider defaults to the
    ``base-ref`` document; ``verification`` optionally overrides its fields.
    The result is marked unsigned and contains no private key material; root
    approval and offline signing are still required.
    """

    repo_name = _repo_name(repo)
    registry = build_seat_registry_candidate(seats)
    raw_bindings = registry["bindings"]
    allowed_seats = [binding["seat"] for binding in raw_bindings]
    policy = build_review_policy(allowed_seats)
    grant = build_standing_grant_candidate(
        grant_id=grant_id,
        scopes=scopes,
        valid_from=valid_from,
        valid_until=valid_until,
        required_seats=allowed_seats,
        forbidden_paths=forbidden_paths,
    )
    verification_document = build_verification_provider(verification)
    kit: dict[str, Any] = {
        "schema": KIT_SCHEMA,
        "repo": repo_name,
        "status": "unsigned-candidate",
        "unsigned": True,
        "private_keys": False,
        "review_policy": policy,
        "seat_registry": registry,
        "standing_grant": grant,
        "verification": verification_document,
    }
    validate_kit(kit)
    return kit


def _json_text(document: object) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def _rendered_files(kit: Mapping[str, Any]) -> list[tuple[str, str]]:
    return [(relative, _json_text(kit[key])) for key, relative in KIT_FILES]


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _combined_digest(entries: Sequence[tuple[str, str]]) -> str:
    digest = hashlib.sha256()
    for relative, text in entries:
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(text.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def preview_kit(root: Path | str, kit: object) -> dict[str, Any]:
    """Describe the candidate files and digest without touching the filesystem.

    The returned mapping uses only root-relative ``root/...`` paths.  ``files``
    carries per-file byte counts and digests, ``writes`` maps each relative path
    to the exact JSON text, and ``digest`` is the combined SHA-256 digest.
    """

    validate_kit(kit)
    if not isinstance(kit, Mapping):
        _fail("root kit must be an object")
    entries = _rendered_files(kit)
    files: list[dict[str, Any]] = []
    writes: dict[str, str] = {}
    digests: dict[str, str] = {}
    for relative, text in entries:
        digest_hex = _sha256_hex(text)
        files.append(
            {
                "path": relative,
                "sha256": digest_hex,
                "digest": "sha256:" + digest_hex,
                "bytes": len(text.encode("utf-8")),
            }
        )
        writes[relative] = text
        digests[relative] = "sha256:" + digest_hex
    digest_hex = _combined_digest(entries)
    return {
        "schema": PREVIEW_SCHEMA,
        "files": files,
        "writes": writes,
        "digests": digests,
        "digest": "sha256:" + digest_hex,
        "sha256": digest_hex,
        "unsigned": True,
        "private_keys": False,
    }


def _caller_root(root: Path | str) -> Path:
    path = Path(root)
    if path.is_symlink():
        _fail("caller root must not be a symlink")
    if not path.exists():
        _fail("caller root must be an existing directory")
    if not path.is_dir():
        _fail("caller root must be an existing directory")
    return path.resolve()


def _safe_targets(
    root: Path, entries: Sequence[tuple[str, str]], force: bool
) -> list[tuple[Path, str]]:
    plans: list[tuple[Path, str]] = []
    for relative, text in entries:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            _fail(f"refusing unsafe root kit path: {relative}")
        target = root / path
        current = root
        for part in path.parts[:-1]:
            current = current / part
            if current.is_symlink():
                _fail(f"refusing to write through symlink: {current.name}")
            if current.exists() and not current.is_dir():
                _fail(f"refusing to write through non-directory: {current.name}")
        if target.is_symlink():
            _fail(f"refusing to overwrite symlink: {relative}")
        try:
            target.resolve(strict=False).relative_to(root)
        except ValueError:
            _fail(f"refusing to write outside the caller root: {relative}")
        if target.exists():
            if not target.is_file():
                _fail(f"refusing to overwrite non-file target: {relative}")
            if target.stat().st_size > 0 and not force:
                _fail(
                    f"refusing to overwrite existing non-empty file: {relative}; "
                    "pass force=True to replace it"
                )
        plans.append((target, text))
    return plans


def _write_temp(target: Path, data: bytes) -> Path:
    descriptor, name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return temporary


def _fsync_directory(directory: Path) -> None:
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def _atomic_write(plans: Sequence[tuple[Path, str]]) -> None:
    temps: list[Path] = []
    backups: dict[Path, Path | None] = {}
    replaced: list[Path] = []
    succeeded = False
    try:
        for target, text in plans:
            target.parent.mkdir(parents=True, exist_ok=True)
            temps.append(_write_temp(target, text.encode("utf-8")))
        for target, _text in plans:
            if target.exists():
                backups[target] = _write_temp(target, target.read_bytes())
            else:
                backups[target] = None
        for (target, _text), temporary in zip(plans, temps):
            os.replace(temporary, target)
            replaced.append(target)
        for directory in {target.parent for target, _text in plans}:
            _fsync_directory(directory)
        succeeded = True
    except BaseException:
        for target in reversed(replaced):
            original = backups.get(target)
            if original is None:
                try:
                    target.unlink(missing_ok=True)
                except OSError:
                    pass
                continue
            restored = False
            try:
                os.replace(original, target)
            except OSError:
                try:
                    target.write_bytes(original.read_bytes())
                except OSError:
                    pass
                else:
                    restored = True
            else:
                restored = True
            if restored:
                backups[target] = None
                try:
                    original.unlink()
                except OSError:
                    pass
        raise
    finally:
        for temporary in temps:
            try:
                temporary.unlink()
            except OSError:
                pass
        for target, backup in backups.items():
            if backup is None:
                continue
            if succeeded or target not in replaced:
                try:
                    backup.unlink()
                except OSError:
                    pass


def write_kit(
    root: Path | str,
    kit: object,
    *,
    confirm: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Write exactly the four candidate ``root/`` files after full preflight.

    Nothing is written unless ``confirm=True``.  Existing non-empty files are
    refused unless ``force=True``; symlinks, non-file targets, absolute or
    traversal kit paths, and targets that resolve outside the caller root are
    always refused.  The written documents remain unsigned candidates.
    """

    if confirm is not True:
        _fail("write_kit requires confirm=True; no files were written")
    if not isinstance(force, bool):
        _fail("force must be a boolean")
    validate_kit(kit)
    if not isinstance(kit, Mapping):
        _fail("root kit must be an object")
    root_path = _caller_root(root)
    entries = _rendered_files(kit)
    plans = _safe_targets(root_path, entries, force)
    _atomic_write(plans)
    written = [relative for relative, _ in entries]
    digest_hex = _combined_digest(entries)
    return {
        "schema": WRITE_SCHEMA,
        "written": written,
        "files": written,
        "digests": {relative: "sha256:" + _sha256_hex(text) for relative, text in entries},
        "digest": "sha256:" + digest_hex,
        "sha256": digest_hex,
        "unsigned": True,
        "private_keys": False,
    }
