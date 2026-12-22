"""Read-only validation of self-hosted admission quorum configuration.

The self-hosted ``verdict.yml`` resolves quorum inputs from GitHub repository
variables that name repository-relative files: a root-signed seat registry plus
bundle/public key, a reviewer quorum policy, and a directory of per-agent public
keys. This module diagnoses those inputs without writing files or touching
private keys. Per-PR reviewer attestations normally arrive as workflow
artifacts; a static ``CHANGE_HARNESS_ATTESTATIONS`` path is checked only when
configured as a legacy fallback.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Mapping

from ..custody import registry as seat_registry
from ..verification.attestation import QuorumPolicy
from ..verification.signature import CosignVerifier, public_key_digest

SCHEMA = "change-harness/quorum-config/v0.1"

VARIABLE_SPECS: dict[str, dict[str, Any]] = {
    "CHANGE_HARNESS_SEAT_REGISTRY": {
        "kind": "file",
        "default": "root/seat-registry.json",
        "required": True,
    },
    "CHANGE_HARNESS_SEAT_REGISTRY_BUNDLE": {
        "kind": "file",
        "default": "root/seat-registry.json.bundle",
        "required": True,
    },
    "CHANGE_HARNESS_SEAT_REGISTRY_PUBLIC_KEY": {
        "kind": "file",
        "default": "root/trustees.public.pem",
        "required": True,
    },
    "CHANGE_HARNESS_ATTESTATIONS": {
        "kind": "file",
        "default": "root/attestations.json",
        "required": False,
        "dynamic": True,
    },
    "CHANGE_HARNESS_QUORUM_POLICY": {
        "kind": "file",
        "default": "root/quorum-policy.json",
        "required": True,
    },
    "CHANGE_HARNESS_ATTESTATION_KEYS_DIR": {
        "kind": "dir",
        "default": "keys",
        "required": True,
    },
    "CHANGE_HARNESS_REQUIRED_SEATS": {
        "kind": "integer",
        "default": "2",
        "required": True,
    },
}
OPTIONAL_VARIABLES = ("CHANGE_HARNESS_AUTHOR_OVERLAY",)
QUORUM_POLICY_FIELDS = (
    "required_seats",
    "require_distinct_vendor",
    "require_distinct_model_family",
    "require_distinct_framework",
    "require_distinct_context",
)


def _check(
    checks: list[dict[str, str]],
    name: str,
    status: str,
    detail: str,
) -> None:
    checks.append({"name": name, "status": status, "detail": detail})


def _safe_repo_path(root: Path, value: str) -> Path:
    if not value or Path(value).is_absolute():
        raise ValueError("path must be repository-relative")
    candidate = (root / value).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("path escapes the repository root") from exc
    return candidate


def _parse_policy(path: Path) -> tuple[QuorumPolicy | None, list[str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, [f"cannot read quorum policy: {exc}"]
    if not isinstance(data, dict):
        return None, ["quorum policy must be a JSON object"]
    unknown = sorted(set(data) - set(QUORUM_POLICY_FIELDS))
    if unknown:
        return None, ["quorum policy has unknown fields: " + ", ".join(unknown)]
    if "required_seats" not in data:
        return None, ["quorum policy must declare required_seats"]
    values: dict[str, Any] = {
        name: True
        for name in QUORUM_POLICY_FIELDS
        if name != "required_seats"
    }
    values.update({name: data[name] for name in QUORUM_POLICY_FIELDS if name in data})
    try:
        return QuorumPolicy(**values), []
    except (TypeError, ValueError) as exc:
        return None, [f"quorum policy invalid: {exc}"]


def _policy_independence_checks(
    policy: QuorumPolicy,
    loaded: seat_registry.LoadedSeatRegistry,
) -> list[str]:
    problems: list[str] = []
    seats = {binding.seat for binding in loaded.bindings.values()}
    if len(seats) < policy.required_seats:
        problems.append(
            f"registry has {len(seats)} seat(s), policy requires {policy.required_seats}"
        )
    if isinstance(policy.required_seat_names, tuple) and policy.required_seat_names:
        missing = sorted(set(policy.required_seat_names) - seats)
        if missing:
            problems.append("policy required_seat_names missing from registry: " + ", ".join(missing))
    by_seat: dict[str, Any] = {}
    for binding in loaded.bindings.values():
        by_seat.setdefault(binding.seat, binding)
    requirements = (
        ("require_distinct_vendor", "vendor", lambda b: b.vendor),
        ("require_distinct_model_family", "model_family", lambda b: b.model_family),
        ("require_distinct_framework", "framework", lambda b: b.framework),
        ("require_distinct_context", "context", lambda b: b.context),
    )
    for flag, label, getter in requirements:
        if not getattr(policy, flag):
            continue
        values = {getter(binding) for binding in by_seat.values()}
        if len(values) < policy.required_seats:
            problems.append(
                f"policy requires {policy.required_seats} distinct {label} value(s); "
                f"registry provides {len(values)}"
            )
    return problems


def inspect_quorum_config(
    root: Path | str,
    variables: Mapping[str, str] | None = None,
    *,
    cosign: str = "cosign",
    verify_signatures: bool = True,
    repo: str | None = None,
) -> dict[str, Any]:
    """Return a read-only quorum configuration diagnostic document."""

    repo_root = Path(root).resolve()
    provided = {str(k): str(v).strip() for k, v in (variables or {}).items() if v is not None}
    checks: list[dict[str, str]] = []
    variable_rows: dict[str, dict[str, Any]] = {}
    next_actions: list[str] = []
    paths: dict[str, Path | None] = {}

    def register_action(text: str) -> None:
        if text not in next_actions:
            next_actions.append(text)

    if not repo_root.is_dir():
        _check(checks, "repository-root", "fail", f"repository root does not exist: {repo_root}")
        return {
            "schema": SCHEMA,
            "ok": False,
            "repository": repo,
            "variables": {},
            "checks": checks,
            "next_actions": ["pass a valid repository checkout with --root"],
        }

    for name, spec in VARIABLE_SPECS.items():
        raw = provided.get(name, "")
        effective = raw or spec["default"]
        row: dict[str, Any] = {
            "value": raw,
            "effective": effective,
            "kind": spec["kind"],
            "required": spec["required"],
            "source": "configured" if raw else "default-assumption",
        }
        if not raw and spec["required"]:
            row["status"] = "missing"
            register_action(
                f"set repository variable {name} to {spec['default']!r} after the artifact exists"
            )
        elif not raw and spec.get("dynamic"):
            row["status"] = "derived"
            row["note"] = (
                "per-PR reviewer attestations override this path; set a static "
                "fallback only if needed"
            )
        else:
            row["status"] = "configured"
        variable_rows[name] = row
        if spec["kind"] == "integer":
            paths[name] = None
            continue
        try:
            target = _safe_repo_path(repo_root, effective)
            paths[name] = target
        except ValueError as exc:
            row["status"] = "fail"
            variable_rows[name]["detail"] = str(exc)
            _check(checks, f"variable:{name}", "fail", str(exc))
            register_action(f"fix {name}: {exc}")
            paths[name] = None

    # File/directory existence checks.
    for name in (
        "CHANGE_HARNESS_SEAT_REGISTRY",
        "CHANGE_HARNESS_SEAT_REGISTRY_BUNDLE",
        "CHANGE_HARNESS_SEAT_REGISTRY_PUBLIC_KEY",
        "CHANGE_HARNESS_QUORUM_POLICY",
        "CHANGE_HARNESS_ATTESTATION_KEYS_DIR",
    ):
        spec = VARIABLE_SPECS[name]
        path = paths.get(name)
        row = variable_rows[name]
        if path is None:
            continue
        if spec["kind"] == "dir":
            ok = path.is_dir()
        else:
            ok = path.is_file()
        if not ok:
            row["status"] = "missing" if row["status"] != "fail" else row["status"]
            _check(checks, f"path:{name}", "fail", f"missing {spec['kind']}: {row['effective']}")
            register_action(f"create/commit {row['effective']} (or correct {name})")
        else:
            _check(checks, f"path:{name}", "pass", f"{row['effective']} exists")

    attestations_path = paths.get("CHANGE_HARNESS_ATTESTATIONS")
    attestations_row = variable_rows["CHANGE_HARNESS_ATTESTATIONS"]
    if attestations_path is None:
        _check(checks, "path:CHANGE_HARNESS_ATTESTATIONS", "skip", "no valid static fallback path")
    elif attestations_path.is_file():
        variable_rows["CHANGE_HARNESS_ATTESTATIONS"]["status"] = (
            "configured" if variable_rows["CHANGE_HARNESS_ATTESTATIONS"]["value"] else "derived"
        )
        _check(
            checks,
            "path:CHANGE_HARNESS_ATTESTATIONS",
            "pass",
            f"static fallback present: {attestations_row['effective']}",
        )
    elif variable_rows["CHANGE_HARNESS_ATTESTATIONS"]["value"]:
        variable_rows["CHANGE_HARNESS_ATTESTATIONS"]["status"] = "fail"
        _check(
            checks,
            "path:CHANGE_HARNESS_ATTESTATIONS",
            "fail",
            f"configured static attestations file missing: {attestations_row['effective']}",
        )
        register_action("fix CHANGE_HARNESS_ATTESTATIONS or unset it to use per-PR artifacts")
    else:
        _check(
            checks,
            "path:CHANGE_HARNESS_ATTESTATIONS",
            "pass",
            "not set; per-PR reviewer artifacts will supply attestations",
        )

    # Seat registry metadata and signature checks.
    registry_loaded: seat_registry.LoadedSeatRegistry | None = None
    registry_path = paths.get("CHANGE_HARNESS_SEAT_REGISTRY")
    if registry_path is not None and registry_path.is_file():
        try:
            registry_loaded = seat_registry.load_seat_registry(registry_path)
        except seat_registry.SeatRegistryError as exc:
            _check(checks, "seat-registry", "fail", f"invalid seat registry: {exc}")
            register_action("fix the seat registry schema/content and re-sign with root")
        else:
            if registry_loaded.signature_key_id is None:
                _check(checks, "seat-registry", "fail", "seat registry has no root signature envelope")
                register_action("root-sign the seat registry and commit the signed document")
            else:
                _check(
                    checks,
                    "seat-registry",
                    "pass",
                    f"{len(registry_loaded.bindings)} binding(s), version {registry_loaded.version}, "
                    f"epoch {registry_loaded.epoch}, signature key {registry_loaded.signature_key_id}",
                )
            if not registry_loaded.key_ids:
                _check(checks, "seat-keys", "fail", "registry bindings have no key_id values")
                register_action("bind reviewer seats to per-agent public-key IDs")
        if registry_loaded is not None and verify_signatures:
            public_key = paths.get("CHANGE_HARNESS_SEAT_REGISTRY_PUBLIC_KEY")
            bundle = paths.get("CHANGE_HARNESS_SEAT_REGISTRY_BUNDLE")
            if public_key is not None and public_key.is_file() and bundle is not None and bundle.is_file():
                try:
                    digest = public_key_digest(public_key)
                    verifier = CosignVerifier(public_key, cosign, digest)
                    if not verifier.available():
                        raise RuntimeError("cosign is not available")
                    result = verifier.verify(registry_path, bundle)
                except Exception as exc:  # noqa: BLE001 - diagnostic boundary
                    _check(checks, "registry-signature", "fail", f"cannot verify: {exc}")
                    register_action("install cosign and verify the root-signed registry bundle")
                else:
                    if result.ok:
                        _check(checks, "registry-signature", "pass", result.detail)
                    else:
                        _check(checks, "registry-signature", "fail", result.detail)
                        register_action("re-sign the registry with the trusted offline root key")
            else:
                _check(checks, "registry-signature", "fail", "bundle or public key is missing")
                register_action("commit the root signature bundle and public key")
        elif registry_loaded is not None:
            _check(checks, "registry-signature", "warn", "signature verification skipped")
    else:
        _check(checks, "seat-registry", "fail", "seat registry file is unavailable")

    # Per-agent public keys.
    keys_dir = paths.get("CHANGE_HARNESS_ATTESTATION_KEYS_DIR")
    key_ids = sorted(set(registry_loaded.key_ids.values())) if registry_loaded is not None else []
    if keys_dir is not None and keys_dir.is_dir():
        unexpected: list[str] = []
        public_files: list[str] = []
        for entry in sorted(keys_dir.iterdir()):
            if entry.is_file() and entry.name.endswith(".pub") and entry.name not in public_files:
                try:
                    head = entry.read_text(encoding="utf-8", errors="replace")[:200]
                except OSError:
                    unexpected.append(entry.name)
                    continue
                if "PRIVATE KEY" in head.upper():
                    unexpected.append(entry.name)
                else:
                    public_files.append(entry.name)
            else:
                unexpected.append(entry.name)
        if unexpected:
            _check(checks, "keys-dir", "fail", "unexpected/non-public files: " + ", ".join(unexpected))
            register_action("keep only per-seat .pub files in the attestation keys directory")
        else:
            _check(checks, "keys-dir", "pass", f"{len(public_files)} public key file(s)")
        if key_ids:
            missing_keys = [f"{key_id}.pub" for key_id in key_ids if f"{key_id}.pub" not in public_files]
            if missing_keys:
                _check(checks, "key-ids", "fail", "missing public keys: " + ", ".join(missing_keys))
                register_action("add the missing reviewer public keys to the keys directory")
            else:
                _check(checks, "key-ids", "pass", f"{len(key_ids)} registry key_id(s) have public keys")
    elif "CHANGE_HARNESS_ATTESTATION_KEYS_DIR" in variable_rows:
        _check(checks, "keys-dir", "fail", "attestation public keys directory is unavailable")

    # Quorum policy and required-seat wiring.
    policy: QuorumPolicy | None = None
    policy_path = paths.get("CHANGE_HARNESS_QUORUM_POLICY")
    if policy_path is not None and policy_path.is_file():
        policy, errors = _parse_policy(policy_path)
        if errors:
            _check(checks, "quorum-policy", "fail", "; ".join(errors))
            register_action("fix quorum policy JSON fields/required_seats")
        elif policy is not None:
            _check(
                checks,
                "quorum-policy",
                "pass",
                f"required_seats={policy.required_seats}",
            )
            if registry_loaded is not None:
                problems = _policy_independence_checks(policy, registry_loaded)
                if problems:
                    _check(checks, "seat-policy-match", "fail", "; ".join(problems))
                    register_action("fix seat registry/quorum policy so the required independent seats exist")
                else:
                    _check(checks, "seat-policy-match", "pass", "registry satisfies policy quorum shape")
    else:
        _check(checks, "quorum-policy", "fail", "quorum policy file is unavailable")

    required_var = variable_rows["CHANGE_HARNESS_REQUIRED_SEATS"]
    required_value = required_var["effective"]
    required_seats: int | None = None
    try:
        required_seats = int(str(required_value), 10)
        if required_seats < 1:
            raise ValueError
    except (TypeError, ValueError):
        required_var["status"] = "fail"
        _check(checks, "required-seats", "fail", f"CHANGE_HARNESS_REQUIRED_SEATS is not a positive integer: {required_value!r}")
        register_action("set CHANGE_HARNESS_REQUIRED_SEATS to the policy required_seats integer")
    else:
        if required_var.get("status") != "fail":
            required_var["status"] = "configured" if required_var["value"] else "missing"
        _check(checks, "required-seats", "pass", f"required seats = {required_seats}")
        if policy is not None and policy.required_seats != required_seats:
            _check(
                checks,
                "required-seats-policy",
                "fail",
                f"CHANGE_HARNESS_REQUIRED_SEATS={required_seats} does not match policy "
                f"required_seats={policy.required_seats}",
            )
            register_action(
                f"align CHANGE_HARNESS_REQUIRED_SEATS with policy required_seats={policy.required_seats}"
            )

    # Missing required variables are checks too and must make the document non-ok.
    for name, row in variable_rows.items():
        if row.get("required") and row.get("status") == "missing":
            _check(checks, f"variable:{name}", "fail", "repository variable is not set")
        elif row.get("status") == "fail":
            _check(checks, f"variable:{name}", "fail", str(row.get("detail") or "invalid value"))

    failed = any(check["status"] == "fail" for check in checks)
    return {
        "schema": SCHEMA,
        "ok": not failed,
        "repository": repo,
        "variables": variable_rows,
        "checks": checks,
        "next_actions": next_actions,
    }


def render_human(document: Mapping[str, Any]) -> str:
    lines = [
        f"quorum config: {'OK' if document.get('ok') else 'BLOCKED'}",
    ]
    for check in document.get("checks", []):
        lines.append(f"{str(check.get('status', '?')).upper():4s} {check.get('name')}: {check.get('detail')}")
    actions = document.get("next_actions") or []
    if actions:
        lines.append("next actions:")
        for action in actions:
            lines.append(f"- {action}")
    return "\n".join(lines)


def read_github_variables(repo: str) -> dict[str, str]:
    """Read repository-level Actions variables via an already-authenticated gh CLI."""

    if not shutil.which("gh"):
        raise RuntimeError("gh CLI is not available")
    completed = subprocess.run(
        ["gh", "variable", "list", "--repo", repo, "--json", "name,value"],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip().splitlines()
        raise RuntimeError(detail[0] if detail else f"gh variable list failed ({completed.returncode})")
    try:
        rows = json.loads(completed.stdout or "[]")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"gh variable list returned invalid JSON: {exc}") from exc
    result: dict[str, str] = {}
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            result[row["name"]] = str(row.get("value") if row.get("value") is not None else "")
    return result


def quorum_config_digest(paths: Mapping[str, str]) -> dict[str, str]:
    """Return SHA-256 digests for existing configured files (read-only display)."""

    out: dict[str, str] = {}
    for name, value in paths.items():
        path = Path(value)
        if path.is_file():
            out[name] = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return out


__all__ = [
    "SCHEMA",
    "VARIABLE_SPECS",
    "inspect_quorum_config",
    "quorum_config_digest",
    "read_github_variables",
    "render_human",
]
