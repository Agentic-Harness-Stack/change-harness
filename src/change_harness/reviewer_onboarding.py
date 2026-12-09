"""Deterministic reviewer-seat onboarding and status wizard.

The wizard owns no network access, never signs a root document, and never reads
private-key material. It imports one public key per reviewer, records the
reviewer roster, and reports whether the three reviewer seats are ready for the
existing ``scripts/root_registry.py`` candidate generator.

``add`` allows a partial roster. ``status`` requires all three seats, a valid
public key per seat, unique seats/principals/key ids, and the independence
dimensions from :mod:`change_harness.review.reviewer_config`. Root signing of the
generated registry candidate remains a separate offline step.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn

from . import resources
from .review.reviewer_config import INDEPENDENCE_DIMENSIONS

SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
BINDING_FIELDS = ("seat", "principal", "vendor", "model_family", "framework", "context")
ROSTER_RELATIVE = Path("root") / "seat-roster.json"
REGISTRY_RELATIVE = Path("root") / "seat-registry.json"
DEFAULT_KEYS_DIR = Path("root") / "reviewer-pubkeys"
ADD_SCHEMA = "change-harness/reviewer-add/v0.1"
STATUS_SCHEMA = "change-harness/reviewer-status/v0.1"

MAX_KEY_BYTES = 64 * 1024
MIN_DER_BYTES = 32

_AGENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_BASE64 = re.compile(r"[A-Za-z0-9+/]+={0,2}\Z")
_PEM_BEGIN = "-----BEGIN PUBLIC KEY-----"
_PEM_END = "-----END PUBLIC KEY-----"


class ReviewerOnboardingError(ValueError):
    """The reviewer roster, key, or requested write is invalid or unsafe."""

    exit_code = 1


class ReviewerToolError(ReviewerOnboardingError):
    """An external prerequisite (cosign or the registry generator) failed."""

    exit_code = 2


def _fail(message: str) -> NoReturn:
    raise ReviewerOnboardingError(message)


def _tool_fail(message: str) -> NoReturn:
    raise ReviewerToolError(message)


def _root(value: Path | str | None) -> Path:
    root = Path.cwd() if value is None else Path(value)
    root = root.expanduser()
    if not root.is_dir():
        _fail(f"repository root is not a directory: {root}")
    return root.resolve()


def _keys_dir(root: Path, value: Path | str | None) -> Path:
    if value is None:
        return (root / DEFAULT_KEYS_DIR).resolve()
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except (OSError, ValueError):
        return False
    return True


def _display(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except (OSError, ValueError):
        return str(path)


def _required_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{name} must be a non-empty string")
    if value != value.strip():
        _fail(f"{name} must not have leading or trailing whitespace")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        _fail(f"{name} must not contain control characters")
    return value


def _agent_name(value: object) -> str:
    agent = _required_text(value, "agent")
    if _AGENT_NAME.fullmatch(agent) is None:
        _fail(
            "agent must be a name such as 'kilo' (letters, digits, '.', '_', "
            "or '-')"
        )
    return agent


def _seat_name(value: object) -> str:
    seat = _required_text(value, "seat")
    if seat == "author":
        _fail("author is not a reviewer seat")
    if seat not in SEATS:
        _fail(
            "seat must be one of: " + ", ".join(SEATS)
        )
    return seat


def _decode_base64(text: str, name: str) -> bytes:
    try:
        data = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ReviewerOnboardingError(f"{name} is not valid base64") from exc
    if len(data) < MIN_DER_BYTES:
        _fail(f"{name} is too short to be a public key")
    return data


def _pem_der(text: str, name: str) -> bytes:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 3 or lines[0] != _PEM_BEGIN or lines[-1] != _PEM_END:
        _fail(f"{name} must be a single PEM public-key block")
    body = "".join(lines[1:-1])
    if "-----" in body:
        _fail(f"{name} contains more than one PEM block")
    return _decode_base64(body, name)


def _der_from_text(text: str, name: str) -> bytes:
    stripped = text.strip()
    if not stripped:
        _fail(f"{name} is empty")
    if stripped.startswith("-----BEGIN"):
        der = _pem_der(stripped, name)
    else:
        compact = "".join(stripped.split())
        if not _BASE64.fullmatch(compact):
            _fail(f"{name} is neither a PEM nor a base64 public key")
        der = _decode_base64(compact, name)
    if der[0] != 0x30:
        _fail(f"{name} does not look like a DER-encoded public key")
    return der


def _read_public_key(path: Path) -> bytes:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        _fail(f"public key is not a regular file: {path}")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ReviewerOnboardingError(f"cannot read public key: {path}") from exc
    if not raw:
        _fail(f"public key is empty: {path}")
    if len(raw) > MAX_KEY_BYTES:
        _fail(f"public key is too large: {path}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ReviewerOnboardingError(f"public key is not UTF-8 text: {path}") from exc
    if "PRIVATE" in text.upper():
        _fail(f"refusing private-key material: {path}")
    _der_from_text(text, path.name)
    return raw


def key_id(raw: bytes) -> str:
    """The roster key id: lowercase hex SHA-256 of the raw public-key bytes."""

    return hashlib.sha256(raw).hexdigest()


def _load_roster(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    if path.is_symlink() or not path.is_file():
        _fail(f"roster is not a regular file: {path}")
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ReviewerOnboardingError(f"cannot read roster: {path}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReviewerOnboardingError(f"roster is not valid JSON: {path}") from exc
    if not isinstance(data, dict):
        _fail("roster must be a JSON object mapping agent name to seat fields")
    roster: dict[str, dict[str, str]] = {}
    for agent in sorted(data):
        name = _agent_name(agent)
        raw = data[agent]
        if not isinstance(raw, dict):
            _fail(f"roster entry for {name} must be an object")
        unknown = sorted(set(raw) - set(BINDING_FIELDS))
        if unknown:
            _fail(f"roster entry for {name} has unknown fields: {', '.join(unknown)}")
        missing = [field for field in BINDING_FIELDS if field not in raw]
        if missing:
            _fail(f"roster entry for {name} is missing fields: {', '.join(missing)}")
        roster[name] = {
            field: _required_text(raw[field], f"roster entry for {name} field {field}")
            for field in BINDING_FIELDS
        }
    return roster


def _roster_text(roster: Mapping[str, Mapping[str, str]]) -> str:
    document = {
        agent: {field: roster[agent][field] for field in BINDING_FIELDS}
        for agent in sorted(roster)
    }
    return json.dumps(document, indent=2, ensure_ascii=True) + "\n"


def _atomic_write(path: Path, data: bytes, *, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        )
    except OSError as exc:
        raise ReviewerOnboardingError(f"cannot write {path}") from exc
    temp_path = Path(handle.name)
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, mode)
        os.replace(temp_path, path)
    except OSError as exc:
        raise ReviewerOnboardingError(f"cannot write {path}") from exc
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass


def _write_roster(path: Path, roster: Mapping[str, Mapping[str, str]]) -> None:
    _atomic_write(path, _roster_text(roster).encode("utf-8"))


class _KeyFile:
    __slots__ = ("agent", "path", "raw", "key_id")

    def __init__(self, agent: str, path: Path, raw: bytes) -> None:
        self.agent = agent
        self.path = path
        self.raw = raw
        self.key_id = key_id(raw)


def _scan_public_keys(
    keys_dir: Path,
    *,
    skip: Sequence[Path] = (),
    strict: bool,
) -> tuple[dict[str, _KeyFile], list[str]]:
    files: dict[str, _KeyFile] = {}
    errors: list[str] = []
    skipped = {path.resolve() for path in skip}
    if not keys_dir.exists():
        return files, errors
    if not keys_dir.is_dir():
        message = f"keys directory is not a directory: {keys_dir}"
        if strict:
            _fail(message)
        return files, [message]
    try:
        entries = sorted(keys_dir.iterdir(), key=lambda item: item.name)
    except OSError as exc:
        message = f"cannot list keys directory: {keys_dir}"
        if strict:
            raise ReviewerOnboardingError(message) from exc
        return files, [message]
    for entry in entries:
        if not entry.name.endswith(".pub"):
            continue
        if entry.resolve() in skipped:
            continue
        agent = entry.name[: -len(".pub")]
        if entry.is_symlink() or not entry.is_file():
            message = f"unsafe public-key entry: {entry.name}"
        elif _AGENT_NAME.fullmatch(agent) is None:
            message = f"unsafe public-key file name: {entry.name}"
        else:
            try:
                raw = _read_public_key(entry)
            except ReviewerOnboardingError as exc:
                message = str(exc)
            else:
                files[agent] = _KeyFile(agent, entry, raw)
                continue
        if strict:
            _fail(message)
        errors.append(message)
    return files, errors


def _prepare_generate(
    value: Path | str,
    *,
    root: Path,
    keys_dir: Path,
    force: bool,
) -> Path:
    prefix = Path(value).expanduser()
    if prefix.suffix.lower() in {".pub", ".key"}:
        prefix = prefix.with_suffix("")
    if not prefix.name:
        _fail("--generate-key must name a key prefix")
    prefix = prefix.absolute()
    private = Path(f"{prefix}.key")
    public = Path(f"{prefix}.pub")
    if not prefix.parent.is_dir():
        _fail(f"--generate-key parent directory does not exist: {prefix.parent}")
    for path, label in ((private, "private key"), (public, "public key")):
        if _inside(path, root):
            _fail(f"generated {label} must be outside the repository: {path}")
        if _inside(path, keys_dir):
            _fail(f"generated {label} must be outside the keys directory: {path}")
    if not force and (private.exists() or public.exists()):
        _fail(
            f"generated key files already exist under {prefix}; "
            "pass --force to replace them"
        )
    if force:
        for path in (private, public):
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                raise ReviewerToolError(f"cannot replace generated key: {path}") from exc
    return prefix


def _generate_key_pair(
    value: Path | str,
    *,
    root: Path,
    keys_dir: Path,
    cosign: str,
    force: bool,
) -> bytes:
    if shutil.which(cosign) is None and not Path(cosign).is_file():
        _tool_fail(f"cosign executable not found: {cosign}")
    if not os.environ.get("COSIGN_PASSWORD"):
        _tool_fail(
            "COSIGN_PASSWORD is required for non-interactive cosign key generation"
        )
    prefix = _prepare_generate(value, root=root, keys_dir=keys_dir, force=force)
    try:
        result = subprocess.run(
            [cosign, "generate-key-pair", "--output-key-prefix", str(prefix)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except FileNotFoundError as exc:
        raise ReviewerToolError(f"cosign executable not found: {cosign}") from exc
    except OSError as exc:
        raise ReviewerToolError(f"cosign could not be executed: {cosign}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:500]
        suffix = f": {detail}" if detail else ""
        raise ReviewerToolError(
            f"cosign generate-key-pair failed (exit {result.returncode}){suffix}"
        )
    private = Path(f"{prefix}.key")
    public = Path(f"{prefix}.pub")
    if not private.is_file():
        _tool_fail("cosign did not write the requested private key")
    if not public.is_file():
        _tool_fail("cosign did not write the requested public key")
    return _read_public_key(public)


def _copy_public_key(raw: bytes, target: Path, *, force: bool) -> None:
    if target.is_symlink():
        _fail(f"refusing to replace a symlink: {target}")
    if target.exists() and not target.is_file():
        _fail(f"key target is not a regular file: {target}")
    if target.is_file():
        try:
            existing = target.read_bytes()
        except OSError as exc:
            raise ReviewerOnboardingError(f"cannot read existing key: {target}") from exc
        if existing == raw:
            return
        if not force:
            _fail(f"public key already exists with different bytes: {target}")
    _atomic_write(target, raw, mode=0o644)


def _conflicts(
    roster: Mapping[str, Mapping[str, str]],
    *,
    agent: str,
    seat: str,
    principal: str,
) -> None:
    for other in sorted(roster):
        if other == agent:
            continue
        if roster[other]["seat"] == seat:
            _fail(f"duplicate seat {seat!r} is already assigned to {other}")
        if roster[other]["principal"] == principal:
            _fail(f"duplicate principal {principal!r} is already assigned to {other}")


def _review_policy_waivers(root: Path) -> tuple[set[str], list[str]]:
    path = root / "root" / "review-policy.json"
    if not path.exists():
        return set(), []
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return set(), ["review policy could not be read; no waivers applied"]
    if not isinstance(document, dict):
        return set(), ["review policy is not an object; no waivers applied"]
    rules = document.get("rules")
    if not isinstance(rules, Mapping):
        return set(), ["review policy has no rules; no waivers applied"]
    rule: object = None
    for name, candidate in rules.items():
        if isinstance(name, str) and name.upper() == "R3":
            rule = candidate
            break
    if not isinstance(rule, Mapping):
        return set(), []
    raw = rule.get("waivers", [])
    if not isinstance(raw, list):
        return set(), ["review policy R3 waivers is not a list"]
    waivers = {
        item.strip().lower()
        for item in raw
        if isinstance(item, str) and item.strip().lower() in INDEPENDENCE_DIMENSIONS
    }
    return waivers, []


def _row(
    seat: str,
    *,
    agent: str | None,
    fields: Mapping[str, str] | None,
    key: _KeyFile | None,
    key_path: Path,
    root: Path,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "seat": seat,
        "present": agent is not None,
        "agent": agent,
        "valid": False,
        "errors": [],
        "warnings": [],
    }
    if agent is None or fields is None:
        record["missing"] = True
        record["errors"].append(f"missing reviewer seat: {seat}")
        return record
    record["missing"] = False
    record.update({field: fields[field] for field in BINDING_FIELDS})
    record["key_path"] = _display(key_path, root)
    record["key_id"] = key.key_id if key is not None else None
    if key is None:
        record["errors"].append(f"missing public key for agent {agent}")
    else:
        record["valid"] = True
    return record


def reviewer_status(
    root: Path | str | None = None,
    *,
    keys_dir: Path | str | None = None,
    write_registry: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Return the three-seat status document without reading private keys."""

    base = _root(root)
    roster_path = base / ROSTER_RELATIVE
    keys_path = _keys_dir(base, keys_dir)
    registry_path = base / REGISTRY_RELATIVE

    errors: list[str] = []
    warnings: list[str] = []
    try:
        roster = _load_roster(roster_path)
    except ReviewerOnboardingError as exc:
        roster = {}
        errors.append(str(exc))

    key_files, key_errors = _scan_public_keys(keys_path, strict=False)
    errors.extend(key_errors)

    by_seat: dict[str, str] = {}
    duplicate_seats: list[str] = []
    unknown_seats: list[dict[str, str]] = []
    for agent in sorted(roster):
        seat = roster[agent]["seat"]
        if seat not in SEATS:
            unknown_seats.append({"agent": agent, "seat": seat})
            errors.append(f"roster entry {agent} has non-reviewer seat {seat!r}")
            continue
        if seat in by_seat:
            duplicate_seats.append(seat)
            errors.append(
                f"duplicate seat {seat!r}: {by_seat[seat]} and {agent}"
            )
            continue
        by_seat[seat] = agent

    rows = [
        _row(
            seat,
            agent=by_seat.get(seat),
            fields=roster.get(by_seat[seat]) if seat in by_seat else None,
            key=key_files.get(by_seat[seat]) if seat in by_seat else None,
            key_path=keys_path / f"{by_seat[seat]}.pub" if seat in by_seat else keys_path,
            root=base,
        )
        for seat in SEATS
    ]

    used_principals: dict[str, list[str]] = {}
    used_key_ids: dict[str, list[str]] = {}
    for row in rows:
        if row["agent"] is not None:
            used_principals.setdefault(row["principal"], []).append(row["seat"])
        if row.get("key_id"):
            used_key_ids.setdefault(row["key_id"], []).append(row["seat"])

    duplicate_principals = sorted(
        principal for principal, seats in used_principals.items() if len(seats) > 1
    )
    duplicate_key_ids = sorted(
        identifier for identifier, seats in used_key_ids.items() if len(seats) > 1
    )
    for principal in duplicate_principals:
        seats = used_principals[principal]
        errors.append(f"duplicate principal {principal!r} across seats: {', '.join(seats)}")
    for identifier in duplicate_key_ids:
        seats = used_key_ids[identifier]
        errors.append(f"duplicate key_id {identifier} across seats: {', '.join(seats)}")

    waivers, waiver_errors = _review_policy_waivers(base)
    warnings.extend(waiver_errors)
    duplicates: list[dict[str, Any]] = []
    for dimension in INDEPENDENCE_DIMENSIONS:
        values: dict[str, list[str]] = {}
        for row in rows:
            if row["present"]:
                values.setdefault(row[dimension], []).append(row["seat"])
        for value, seats in sorted(values.items()):
            if len(seats) < 2:
                continue
            waived = dimension in waivers
            duplicates.append(
                {
                    "dimension": dimension,
                    "value": value,
                    "seats": seats,
                    "waived": waived,
                }
            )
            if waived:
                warnings.append(
                    f"seats share {dimension} {value!r}; waived by review policy"
                )
            else:
                errors.append(
                    f"seats share independence dimension {dimension} {value!r}: "
                    + ", ".join(seats)
                )

    for row in rows:
        if row.get("key_id") in duplicate_key_ids or row.get("principal") in duplicate_principals:
            row["valid"] = False
    for row in rows:
        if row["seat"] in duplicate_seats:
            row["valid"] = False

    missing_seats = [seat for seat in SEATS if seat not in by_seat]
    complete = not missing_seats and not duplicate_seats and not unknown_seats
    valid = complete and not errors and all(row["valid"] for row in rows)

    roster_agents = set(roster)
    orphan_keys = sorted(set(key_files) - roster_agents)
    if orphan_keys:
        warnings.append(
            "public keys without a roster entry: " + ", ".join(orphan_keys)
        )

    script = _registry_script()
    ready = valid and not orphan_keys and script is not None
    reasons: list[str] = []
    if not valid:
        reasons.append("three complete, valid reviewer seats are required")
    if orphan_keys:
        reasons.append("remove or roster the orphan public keys")
    if script is None:
        reasons.append("scripts/root_registry.py was not found")

    document: dict[str, Any] = {
        "schema": STATUS_SCHEMA,
        "ok": valid,
        "valid": valid,
        "complete": complete,
        "root": str(base),
        "roster": _display(roster_path, base),
        "keys_dir": _display(keys_path, base),
        "seats": rows,
        "missing_seats": missing_seats,
        "duplicate_seats": sorted(set(duplicate_seats)),
        "duplicate_principals": duplicate_principals,
        "duplicate_key_ids": duplicate_key_ids,
        "unknown_seats": unknown_seats,
        "orphan_keys": orphan_keys,
        "independence": {
            "dimensions": list(INDEPENDENCE_DIMENSIONS),
            "duplicates": duplicates,
            "waivers": sorted(waivers),
        },
        "warnings": warnings,
        "errors": errors,
        "registry_candidate": {
            "ready": ready,
            "path": _display(registry_path, base),
            "present": registry_path.exists(),
            "signed": _registry_signed(registry_path),
            "script": _display(script, base) if script is not None else None,
            "written": False,
            "reason": "; ".join(reasons) if reasons else "ready",
        },
        "exit_code": 0 if valid else 1,
    }

    if write_registry:
        _write_candidate(document, base, roster_path, keys_path, registry_path, force=force)

    return document


def _registry_signed(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(document, dict) and "signature" in document


def _registry_script() -> Path | None:
    found, _tried = resources.locate_file(
        "scripts/root_registry.py", module_file=__file__
    )
    candidates = [found] if found is not None else []
    candidates.append(Path.cwd() / "scripts" / "root_registry.py")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _expected_bindings(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    bindings = [
        {
            "seat": str(row["seat"]),
            "principal": str(row["principal"]),
            "vendor": str(row["vendor"]),
            "model_family": str(row["model_family"]),
            "framework": str(row["framework"]),
            "context": str(row["context"]),
            "key_id": str(row["key_id"]),
        }
        for row in rows
        if row.get("present") and row.get("key_id")
    ]
    bindings.sort(key=lambda item: (item["seat"], item["principal"]))
    return bindings


def _candidate_matches(path: Path, expected: list[dict[str, str]]) -> bool:
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(document, dict):
        return False
    bindings = document.get("bindings")
    return isinstance(bindings, list) and bindings == expected


def _write_candidate(
    document: dict[str, Any],
    root: Path,
    roster_path: Path,
    keys_path: Path,
    registry_path: Path,
    *,
    force: bool,
) -> None:
    candidate = document["registry_candidate"]
    if not document["valid"]:
        candidate["written"] = False
        candidate["reason"] = "three complete, valid reviewer seats are required"
        return
    if registry_path.exists() and registry_path.is_symlink():
        document["exit_code"] = 2
        document["errors"].append(f"refusing to write through a symlink: {registry_path}")
        candidate["reason"] = "registry candidate path is a symlink"
        return
    if _registry_signed(registry_path):
        document["exit_code"] = 2
        document["errors"].append(
            "root/seat-registry.json is signed; never overwrite a root-signed registry"
        )
        candidate["reason"] = "signed registry present; refusing to overwrite"
        return

    expected = _expected_bindings(document["seats"])
    if registry_path.exists() and not force:
        if _candidate_matches(registry_path, expected):
            candidate["reason"] = "candidate is up to date"
            return
        document["exit_code"] = 2
        candidate["reason"] = "candidate differs; pass --force to regenerate"
        document["errors"].append(candidate["reason"])
        return

    script = _registry_script()
    if script is None:
        document["exit_code"] = 2
        candidate["reason"] = "scripts/root_registry.py was not found"
        document["errors"].append(candidate["reason"])
        return
    try:
        result = subprocess.run(
            [
                sys.executable,
                str(script),
                "--keys-dir",
                str(keys_path),
                "--roster",
                str(roster_path),
                "--out",
                str(registry_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        document["exit_code"] = 2
        candidate["reason"] = f"could not run scripts/root_registry.py: {exc}"
        document["errors"].append(candidate["reason"])
        return
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[:500]
        suffix = f": {detail}" if detail else ""
        document["exit_code"] = 2
        candidate["reason"] = f"root_registry.py failed (exit {result.returncode}){suffix}"
        document["errors"].append(candidate["reason"])
        return
    candidate["written"] = True
    candidate["present"] = True
    candidate["signed"] = False
    candidate["reason"] = "unsigned candidate written; root signing remains separate"


def add_reviewer(
    root: Path | str | None = None,
    *,
    agent: str,
    seat: str,
    principal: str,
    vendor: str,
    model_family: str,
    framework: str,
    context: str,
    public_key: Path | str | None = None,
    generate_key: Path | str | None = None,
    keys_dir: Path | str | None = None,
    cosign: str = "cosign",
    force: bool = False,
    write_registry: bool = False,
) -> dict[str, Any]:
    """Add or replace one reviewer seat, importing only public-key bytes."""

    base = _root(root)
    name = _agent_name(agent)
    seat_name = _seat_name(seat)
    values = {
        "seat": seat_name,
        "principal": _required_text(principal, "principal"),
        "vendor": _required_text(vendor, "vendor"),
        "model_family": _required_text(model_family, "model_family"),
        "framework": _required_text(framework, "framework"),
        "context": _required_text(context, "context"),
    }
    if (public_key is None) == (generate_key is None):
        _fail("exactly one of --public-key or --generate-key is required")

    roster_path = base / ROSTER_RELATIVE
    keys_path = _keys_dir(base, keys_dir)
    target = keys_path / f"{name}.pub"
    roster = _load_roster(roster_path)
    if name in roster and not force:
        _fail(f"agent {name!r} is already in the roster; pass --force to replace it")
    _conflicts(roster, agent=name, seat=seat_name, principal=values["principal"])

    existing_keys, _ = _scan_public_keys(keys_path, skip=(target,), strict=True)
    if target.exists():
        if target.is_symlink() or not target.is_file():
            _fail(f"public key target is not a regular file: {target}")
        if generate_key is not None and not force:
            _fail(f"public key already exists: {target}; pass --force to replace it")

    generated = generate_key is not None
    if generate_key is not None:
        raw = _generate_key_pair(
            generate_key,
            root=base,
            keys_dir=keys_path,
            cosign=cosign,
            force=force,
        )
    else:
        if public_key is None:
            _fail("--public-key is required when --generate-key is not used")
        raw = _read_public_key(Path(public_key))

    identifier = key_id(raw)
    for other, info in existing_keys.items():
        if info.key_id == identifier:
            _fail(f"duplicate key_id {identifier} is already used by {other}")

    _copy_public_key(raw, target, force=force)
    roster[name] = values
    try:
        _write_roster(roster_path, roster)
    except ReviewerOnboardingError:
        if not generated:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        raise

    status = reviewer_status(base, keys_dir=keys_path)
    document: dict[str, Any] = {
        "schema": ADD_SCHEMA,
        "ok": True,
        "agent": name,
        "seat": seat_name,
        "principal": values["principal"],
        "key_id": identifier,
        "generated": generated,
        "roster": _display(roster_path, base),
        "key": _display(target, base),
        "complete": status["complete"],
        "valid": status["valid"],
        "warnings": status["warnings"],
        "registry_candidate": status["registry_candidate"],
    }
    if write_registry:
        _write_candidate(
            status,
            base,
            roster_path,
            keys_path,
            base / REGISTRY_RELATIVE,
            force=force,
        )
        document["registry_candidate"] = status["registry_candidate"]
        if status["exit_code"] == 2:
            document["errors"] = status["errors"]
            document["exit_code"] = 2
    return document


def render_status(document: Mapping[str, Any]) -> str:
    lines = [
        f"reviewer seats: {'complete' if document.get('valid') else 'incomplete'}",
        f"roster: {document.get('roster')}",
    ]
    for row in document.get("seats", []):
        if row.get("present"):
            lines.append(
                f"  {row['seat']}: {row['agent']} ({row['principal']}) "
                f"key_id={row.get('key_id') or 'missing'}"
            )
        else:
            lines.append(f"  {row['seat']}: missing")
    for warning in document.get("warnings", []):
        lines.append(f"warning: {warning}")
    for error in document.get("errors", []):
        lines.append(f"error: {error}")
    candidate = document.get("registry_candidate", {})
    lines.append(
        "registry candidate: "
        + ("ready" if candidate.get("ready") else "not ready")
        + f" ({candidate.get('path')})"
    )
    return "\n".join(lines)


__all__ = [
    "ADD_SCHEMA",
    "BINDING_FIELDS",
    "DEFAULT_KEYS_DIR",
    "REGISTRY_RELATIVE",
    "ROSTER_RELATIVE",
    "SEATS",
    "STATUS_SCHEMA",
    "ReviewerOnboardingError",
    "ReviewerToolError",
    "add_reviewer",
    "key_id",
    "render_status",
    "reviewer_status",
]
