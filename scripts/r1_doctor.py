"""Read-only R1 readiness doctor for a doc-harness deployment directory.

The doctor reads only local artifacts: the consumer ``change-harness.yaml`` (or
JSON), the verification profile, the root-signed seat registry, the per-agent
public keys, the hidden-test tree, and the declared root/App/environment intent.
It performs no writes and no network calls. It is a preflight for the R1 canary,
not the live environment check: run ``scripts/doctor.py`` for the GitHub
environment and secret-name metadata.

Every failure is reported as a precise blocker. A missing signature envelope, a
registry whose signature no longer covers its bindings, a missing per-agent key,
fewer than two independent seats, a hidden-test tree inside ``tests/``, an R0
ceiling, or an un-onboarded App all fail closed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from change_harness.custody import registry as seat_registry  # noqa: E402
from change_harness.consumer_config import load_document  # noqa: E402
from change_harness.evidence.test_manifest import build_manifest  # noqa: E402
from change_harness.verification import load_profile  # noqa: E402

SCHEMA = "change-harness/r1-doctor/v0.1"
PASS = "PASS"
WARN = "WARN"
FAIL = "FAIL"

DEFAULT_CONFIG = "change-harness.yaml"
DEFAULT_CONFIG_JSON = "change-harness.json"
DEFAULT_PROFILE = "profiles/doc-harness.r1.example.json"
DEFAULT_REGISTRY = "root/seat-registry.json"
DEFAULT_KEYS_DIR = "keys"
DEFAULT_HIDDEN_TESTS = "hidden_tests"

MODES = ("shadow", "enforce")
AUTONOMY_LEVELS = ("R0", "R1", "R2", "R3")
ROOT_MODES = ("existing", "create")
APP_MODES = ("existing", "create")
REQUIRED_CHECK = "change-harness/verdict"
R1_CEILING = "R1"
TRUST_POLICY_SCHEMA = "change-harness/trust-policy/v0.1"
LIGHTWEIGHT_POLICY_SCHEMA = "change-harness/lightweight-policy/v0.1"
ENV_NAME = re.compile(r"[A-Za-z0-9._-]+\Z")


def _text(value: Any, name: str, *, default: str | None = None) -> str:
    if value is None:
        if default is not None:
            return default
        raise ValueError(f"{name} is required")
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _optional_text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _display(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except (OSError, ValueError):
        return path.as_posix()


def _resolve(base: Path, value: str | None, default: str) -> Path:
    if value:
        path = Path(value)
        return path if path.is_absolute() else base / path
    return base / default


def _add(checks: list[dict[str, str]], name: str, status: str, reason: str) -> None:
    checks.append({"name": name, "status": status, "reason": reason})


def _normalize_app(value: Any) -> dict[str, Any]:
    empty: dict[str, Any] = {
        "mode": "create",
        "slug": None,
        "app_id": None,
        "installation_id": None,
        "client_id": None,
    }
    if value is None:
        return empty
    if isinstance(value, str):
        mode = _text(value, "app")
        if mode not in APP_MODES:
            raise ValueError("app must be one of: " + ", ".join(APP_MODES))
        return {**empty, "mode": mode}
    if not isinstance(value, dict):
        raise ValueError("app must be a string or a mapping")
    mode = value.get("mode")
    if mode is not None:
        mode = _text(mode, "app.mode")
        if mode not in APP_MODES:
            raise ValueError("app.mode must be one of: " + ", ".join(APP_MODES))
    app_id = value.get("app_id")
    if app_id is not None and (isinstance(app_id, bool) or not isinstance(app_id, int)):
        raise ValueError("app.app_id must be an integer")
    installation_id = value.get("installation_id")
    if installation_id is not None and (
        isinstance(installation_id, bool) or not isinstance(installation_id, int)
    ):
        raise ValueError("app.installation_id must be an integer")
    slug = _optional_text(value.get("slug"), "app.slug")
    client_id = _optional_text(value.get("client_id"), "app.client_id")
    if mode is None and not any((slug, app_id, installation_id, client_id)):
        raise ValueError(
            "app must define a mode or at least one of slug, app_id, installation_id, or client_id"
        )
    return {
        "mode": mode,
        "slug": slug,
        "app_id": app_id,
        "installation_id": installation_id,
        "client_id": client_id,
    }


def _reviewer(value: Any, *, seat: str | None = None, label: str = "reviewers") -> dict[str, Any]:
    if isinstance(value, str):
        if seat is not None:
            raise ValueError(f"{label} entry must be a mapping when keyed by seat")
        return {"seat": _text(value, label), "principal": None, "vendor": None}
    if not isinstance(value, dict):
        raise ValueError(f"{label} entry must be a string or a mapping")
    seat_value = seat if seat is not None else value.get("seat")
    if seat_value is not None:
        seat_value = _text(seat_value, f"{label}.seat")
    principal = _optional_text(value.get("principal"), f"{label}.principal")
    if seat_value is None and principal is None:
        raise ValueError(f"{label} entry requires a seat or a principal")
    vendor = _optional_text(value.get("vendor"), f"{label}.vendor")
    return {"seat": seat_value, "principal": principal, "vendor": vendor}


def _normalize_reviewers(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    entries: list[dict[str, Any]] = []
    if isinstance(value, list):
        for index, item in enumerate(value):
            entries.append(_reviewer(item, label=f"reviewers[{index}]"))
        return entries
    if isinstance(value, dict):
        for seat, item in value.items():
            seat_text = _text(seat, "reviewers key")
            entries.append(_reviewer(item, seat=seat_text, label=f"reviewers[{seat_text}]"))
        return entries
    raise ValueError("reviewers must be a list or a mapping keyed by seat")


def _normalize_environment(value: Any, branch: str) -> dict[str, Any]:
    name = "admission"
    deployment_branch = branch
    can_admins_bypass: Any = False
    if value is None:
        pass
    elif isinstance(value, str):
        name = _text(value, "environment")
    elif isinstance(value, dict):
        raw_name = value.get("name")
        if raw_name is not None:
            name = _text(raw_name, "environment.name")
        raw_branch = value.get("deployment_branch")
        if raw_branch is not None:
            deployment_branch = _text(raw_branch, "environment.deployment_branch")
        if "can_admins_bypass" in value:
            can_admins_bypass = value.get("can_admins_bypass")
    else:
        raise ValueError("environment must be a string or a mapping")
    return {
        "name": name,
        "deployment_branch": deployment_branch,
        "can_admins_bypass": can_admins_bypass,
    }


def _normalize_config(data: dict[str, Any]) -> dict[str, Any]:
    mode = _text(data.get("mode"), "mode", default="shadow")
    if mode not in MODES:
        raise ValueError("mode must be one of: " + ", ".join(MODES))
    autonomy = _text(data.get("autonomy"), "autonomy", default="R0")
    if autonomy not in AUTONOMY_LEVELS:
        raise ValueError("autonomy must be one of: " + ", ".join(AUTONOMY_LEVELS))
    profile = _text(data.get("profile"), "profile", default="auto")
    root = _text(data.get("root"), "root", default="create")
    if root not in ROOT_MODES:
        raise ValueError("root must be one of: " + ", ".join(ROOT_MODES))
    branch = _text(data.get("branch"), "branch", default="main")
    app = _normalize_app(data.get("app"))
    reviewers = _normalize_reviewers(data.get("reviewers"))
    environment = _normalize_environment(data.get("environment"), branch)
    raw_checks = data.get("required_checks")
    if raw_checks is None:
        required_checks = [REQUIRED_CHECK]
    elif isinstance(raw_checks, (list, tuple)) and all(
        isinstance(item, str) and item.strip() for item in raw_checks
    ):
        required_checks = [item.strip() for item in raw_checks]
    else:
        raise ValueError("required_checks must be a list of non-empty strings")
    return {
        "mode": mode,
        "autonomy": autonomy,
        "profile": profile,
        "root": root,
        "branch": branch,
        "app": app,
        "reviewers": reviewers,
        "environment": environment,
        "required_checks": required_checks,
    }


def check_config(path: Path, base: Path) -> tuple[str, str, dict[str, Any] | None]:
    if not path.is_file():
        return FAIL, f"config not found: {_display(path, base)}", None
    try:
        data = load_document(path)
    except Exception as exc:  # noqa: BLE001 - any parse failure is a blocker
        return FAIL, f"config does not parse: {exc}", None
    if not isinstance(data, dict):
        return FAIL, "config must be a mapping", None
    try:
        info = _normalize_config(data)
    except ValueError as exc:
        return FAIL, f"config is invalid: {exc}", None
    return (
        PASS,
        "config parses: mode={} autonomy={} reviewers={} profile={}".format(
            info["mode"], info["autonomy"], len(info["reviewers"]), info["profile"]
        ),
        info,
    )


def check_profile(path: Path, base: Path) -> tuple[str, str, Any | None]:
    if not path.is_file():
        return FAIL, f"verification profile not found: {_display(path, base)}", None
    try:
        profile = load_profile(path)
    except Exception as exc:  # noqa: BLE001 - any load failure is a blocker
        return FAIL, f"verification profile does not load: {exc}", None
    issues: list[str] = []
    if "tests" not in profile.phases:
        issues.append("missing phase 'tests'")
    r1 = profile.risks.get("R1")
    if r1 is None:
        issues.append("missing risk 'R1'")
    elif "tests" not in r1:
        issues.append("risk 'R1' does not require the 'tests' phase")
    for cadence in ("verify", "merge"):
        phases = profile.cadences.get(cadence)
        if phases is None:
            issues.append(f"missing cadence {cadence!r}")
        elif "tests" not in phases:
            issues.append(f"cadence {cadence!r} does not run 'tests'")
    if "R0" not in profile.risks:
        issues.append("missing risk 'R0'")
    if issues:
        return FAIL, "verification profile is not R1-ready: " + "; ".join(issues), profile
    return (
        PASS,
        "profile loads with R1 tests and verify/merge bindings "
        f"(ceiling {profile.autonomy_ceiling})",
        profile,
    )


def check_ceiling(
    info: dict[str, Any] | None, profile: Any | None
) -> tuple[str, str]:
    if info is None:
        return FAIL, "config is unavailable; cannot check the R1 ceiling"
    issues: list[str] = []
    if info["autonomy"] != R1_CEILING:
        issues.append(
            f"config autonomy is {info['autonomy']!r}; the R1 canary requires exactly "
            f"{R1_CEILING!r}"
        )
    if profile is None:
        issues.append("verification profile is unavailable")
    elif profile.autonomy_ceiling != R1_CEILING:
        issues.append(
            f"profile autonomy_ceiling is {profile.autonomy_ceiling!r}; raise it to "
            f"{R1_CEILING!r} for the canary"
        )
    if issues:
        return FAIL, "; ".join(issues)
    return PASS, "config autonomy and profile ceiling are both 'R1'"


def inspect_registry(
    path: Path, base: Path
) -> tuple[str, str, Any | None, dict[str, Any] | None]:
    if not path.is_file():
        return FAIL, f"signed seat registry not found: {_display(path, base)}", None, None
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        return FAIL, f"cannot read seat registry {_display(path, base)}: {exc}", None, None
    except json.JSONDecodeError as exc:
        return FAIL, f"seat registry is not valid JSON: {exc}", None, None
    try:
        loaded = seat_registry.load_seat_registry(path)
    except seat_registry.SeatRegistryError as exc:
        return FAIL, f"seat registry is invalid: {exc}", None, None
    if loaded.signature_key_id is None:
        return (
            FAIL,
            "seat registry is unsigned; root must sign it before the R1 canary",
            loaded,
            raw,
        )
    envelope = raw.get("signature")
    if not isinstance(envelope, dict):
        return FAIL, "seat registry signature envelope is missing", loaded, raw
    try:
        canonical = seat_registry.canonical_registry_bytes(raw)
        digest = "sha256:" + hashlib.sha256(canonical).hexdigest()
    except seat_registry.SeatRegistryError as exc:
        return FAIL, f"seat registry cannot be canonicalized: {exc}", loaded, raw
    if envelope.get("digest") != digest:
        return (
            FAIL,
            "seat registry signature is stale: the envelope digest does not match the "
            "current bindings; re-sign with root",
            loaded,
            raw,
        )
    try:
        payload = base64.b64decode(envelope.get("payload", ""), validate=True)
    except (TypeError, ValueError):
        return FAIL, "seat registry signature payload is not valid base64", loaded, raw
    if payload != canonical:
        return (
            FAIL,
            "seat registry signature is stale: the envelope payload does not match the "
            "current bindings; re-sign with root",
            loaded,
            raw,
        )
    return (
        PASS,
        f"signed registry present (version {loaded.version}, epoch {loaded.epoch}, "
        f"root key id {loaded.signature_key_id}); cryptographic verification stays "
        "with the root ceremony",
        loaded,
        raw,
    )


def check_key_ids(
    loaded: Any | None, keys_dir: Path, base: Path
) -> tuple[str, str]:
    if loaded is None:
        return FAIL, "seat registry is unavailable; cannot check per-agent key ids"
    bindings = list(loaded.bindings.values())
    key_bindings = [binding for binding in bindings if binding.key_id is not None]
    identity_bindings = [binding for binding in bindings if binding.identity is not None]

    bad_identity = [
        f"{binding.seat}/{binding.principal}"
        for binding in identity_bindings
        if not isinstance(binding.identity, str) or not binding.identity.strip()
    ]
    if bad_identity:
        return FAIL, "binding(s) with empty identity: " + ", ".join(bad_identity)

    if not key_bindings:
        return (
            PASS,
            f"{len(identity_bindings)} binding(s) use keyless identities and "
            "require no local public keys",
        )

    if not keys_dir.is_dir():
        return FAIL, f"agent keys directory not found: {_display(keys_dir, base)}"
    key_files: dict[str, str] = {}
    for path in sorted(keys_dir.iterdir()):
        if path.suffix != ".pub":
            continue
        if path.is_symlink() or not path.is_file():
            return FAIL, f"unsafe public key entry: {path.name}"
        try:
            data = path.read_bytes()
        except OSError as exc:
            return FAIL, f"cannot read public key {path.name}: {exc}"
        key_files[hashlib.sha256(data).hexdigest()] = path.name
    if not key_files:
        return FAIL, f"no .pub agent keys found in {_display(keys_dir, base)}"
    unresolved: list[str] = []
    for binding in key_bindings:
        if binding.key_id not in key_files:
            unresolved.append(
                f"{binding.seat}/{binding.principal} -> {binding.key_id}"
            )
    if unresolved:
        return (
            FAIL,
            "key_id(s) without a matching .pub file: " + ", ".join(unresolved),
        )
    return (
        PASS,
        f"{len(key_bindings)} key binding(s) backed by {len(key_files)} public "
        f"key file(s); {len(identity_bindings)} keyless binding(s)",
    )


def check_key_material(
    keys_dir: Path, base: Path, loaded: Any | None = None
) -> tuple[str, str]:
    has_key_bindings = (
        loaded is not None
        and any(binding.key_id is not None for binding in loaded.bindings.values())
    )
    if not keys_dir.is_dir():
        if not has_key_bindings:
            return PASS, "keyless deployment needs no local keys directory"
        return FAIL, f"agent keys directory not found: {_display(keys_dir, base)}"
    offenders: list[str] = []
    for path in sorted(keys_dir.iterdir()):
        if path.is_dir():
            continue
        name = path.name
        if name.casefold().endswith(".key") or "private" in name.casefold():
            offenders.append(name)
    if offenders:
        return (
            FAIL,
            "private key material must stay outside the deployment; found: "
            + ", ".join(offenders),
        )
    return PASS, "keys directory contains public .pub material only"


def check_seats(loaded: Any | None) -> tuple[str, str]:
    if loaded is None:
        return FAIL, "seat registry is unavailable; cannot check seat independence"
    bindings = list(loaded.bindings.values())
    if len(bindings) < 2:
        return (
            FAIL,
            f"at least two reviewer seats are required; found {len(bindings)} binding(s)",
        )
    issues: list[str] = []
    for field in ("seat", "principal", "vendor", "model_family", "framework", "context"):
        values = {getattr(binding, field) for binding in bindings}
        if len(values) < 2:
            issues.append(f"bindings cover only one {field} value")
    if issues:
        return FAIL, "reviewer independence is not proven: " + "; ".join(issues)
    seats = len({binding.seat for binding in bindings})
    vendors = len({binding.vendor for binding in bindings})
    return (
        PASS,
        f"{len(bindings)} bindings cover {seats} seats and {vendors} vendors "
        "with distinct principals, model families, frameworks, and contexts",
    )


def check_reviewer_config(
    info: dict[str, Any] | None, loaded: Any | None
) -> tuple[str, str]:
    if info is None:
        return FAIL, "config is unavailable; cannot check reviewer configuration"
    reviewers = info["reviewers"]
    issues: list[str] = []
    seats = [item["seat"] for item in reviewers if item["seat"]]
    if len(set(seats)) != len(seats):
        issues.append("configured reviewer seats are not unique")
    principals = [item["principal"] for item in reviewers if item["principal"]]
    if len(set(principals)) != len(principals):
        issues.append("configured reviewer principals are not unique")
    vendors = [item["vendor"] for item in reviewers if item["vendor"]]
    if len(set(vendors)) != len(vendors):
        issues.append("configured reviewer vendors are not unique")
    if info["mode"] == "enforce":
        if len(reviewers) < 2:
            issues.append(
                "mode 'enforce' requires at least two configured reviewer seats; "
                f"found {len(reviewers)}"
            )
        if any(not item["vendor"] for item in reviewers):
            issues.append(
                "mode 'enforce' requires every configured reviewer to declare a vendor"
            )
        if len(set(vendors)) < 2:
            issues.append(
                "mode 'enforce' requires at least two distinct reviewer vendors"
            )
    elif reviewers and any(not item["vendor"] for item in reviewers):
        issues.append(
            "configured reviewers must declare a vendor so independence can be checked"
        )
    if issues:
        return FAIL, "; ".join(issues)
    if not reviewers:
        seats = len(loaded.bindings) if loaded is not None else 0
        return (
            PASS,
            f"shadow mode: the registry supplies {seats} reviewer seat(s); enforce "
            "needs two configured reviewer seats",
        )
    return (
        PASS,
        f"{len(reviewers)} configured reviewer seat(s) with {len(set(vendors))} vendor(s)",
    )


def check_hidden_tests(path: Path, base: Path) -> tuple[str, str]:
    if not path.exists():
        return FAIL, f"hidden-test directory not found: {_display(path, base)}"
    if not path.is_dir():
        return FAIL, f"hidden-test path is not a directory: {_display(path, base)}"
    try:
        relative = path.resolve().relative_to(base.resolve())
    except ValueError:
        return FAIL, "hidden-test directory must stay inside the deployment root"
    if relative == Path("."):
        return FAIL, "hidden-test directory must not be the deployment root"
    first = relative.parts[0].casefold() if relative.parts else ""
    if first in {"tests", ".git"}:
        return FAIL, "hidden tests must not live in tests/ or .git/; a PR can edit tests/"
    files = sorted(candidate for candidate in path.rglob("test_*.py") if candidate.is_file())
    if not files:
        return FAIL, f"no test_*.py files found under {relative.as_posix()}"
    try:
        manifest = build_manifest(path, root=base)
    except Exception as exc:  # noqa: BLE001 - any manifest failure is a blocker
        return FAIL, f"hidden-test manifest is invalid: {exc}"
    return (
        PASS,
        f"{manifest.id_count} hidden test id(s) in {manifest.file_count} file(s), "
        f"digest {manifest.digest}",
    )


def check_root_readiness(
    info: dict[str, Any] | None, loaded: Any | None, base: Path
) -> tuple[str, str]:
    if info is None:
        return FAIL, "config is unavailable; cannot check root readiness"
    root_mode = info["root"]
    issues: list[str] = []
    trust_path = base / "root" / "trust-policy.json"
    lightweight_path = base / "root" / "lightweight-policy.json"
    policy_path = trust_path if trust_path.is_file() else lightweight_path
    if policy_path.is_file():
        try:
            policy = json.loads(policy_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            issues.append(f"root/{policy_path.name} is unreadable: {exc}")
        else:
            expected = (
                TRUST_POLICY_SCHEMA
                if policy_path == trust_path
                else LIGHTWEIGHT_POLICY_SCHEMA
            )
            if not isinstance(policy, dict):
                issues.append(f"root/{policy_path.name} must be a JSON object")
            else:
                if policy.get("schema") != expected:
                    issues.append(f"root/{policy_path.name} schema must be {expected}")
                fingerprint = policy.get("root_fingerprint")
                if not isinstance(fingerprint, str) or not fingerprint.strip():
                    issues.append(
                        f"root/{policy_path.name} requires a root_fingerprint"
                    )
            if policy_path == lightweight_path:
                for relative in (
                    "root/lightweight-policy.bundle",
                    "root/trustees.public.pem",
                    "root/trusted-evidence.pub",
                    "root/trusted-permit.pub",
                ):
                    if not (base / relative).is_file():
                        issues.append(f"lightweight root is missing {relative}")
    if root_mode == "existing":
        if loaded is None or loaded.signature_key_id is None:
            issues.append(
                "root is 'existing' but the seat registry carries no root signature envelope"
            )
    elif not trust_path.is_file() and not lightweight_path.is_file():
        issues.append(
            "root is 'create' but no root/trust-policy.json or "
            "root/lightweight-policy.json is present; create and sign the root before R1"
        )
    if issues:
        return FAIL, "; ".join(issues)
    if root_mode == "existing":
        return (
            PASS,
            f"root: existing; the registry is signed by root key {loaded.signature_key_id}",
        )
    if lightweight_path.is_file() and not trust_path.is_file():
        return PASS, "root: create; the signed lightweight policy is present"
    return PASS, "root: create; the local trust policy is present and well formed"


def check_app_readiness(
    info: dict[str, Any] | None, base: Path | None = None
) -> tuple[str, str]:
    if info is None:
        return FAIL, "config is unavailable; cannot check App readiness"
    app = info["app"]
    mode = app["mode"]
    configured = [
        name
        for name in ("app_id", "installation_id", "slug", "client_id")
        if app.get(name) not in (None, "")
    ]
    if not configured and base is not None:
        apps_path = base / "root" / "apps.yaml"
        if apps_path.is_file():
            try:
                document = load_document(apps_path)
            except Exception:
                document = None
            entries = document.get("apps") if isinstance(document, dict) else None
            if isinstance(entries, list):
                configured = sorted(
                    {
                        str(entry.get("app_id"))
                        for entry in entries
                        if isinstance(entry, dict)
                        and entry.get("app_id")
                        and entry.get("installation_id")
                    }
                )
    if mode == "create":
        return (
            FAIL,
            "app is not onboarded; install/authorize the App, then set app.mode "
            "'existing' with app_id/installation_id",
        )
    if mode == "existing":
        if not configured:
            return (
                FAIL,
                "app mode 'existing' but no app_id/installation_id/slug/client_id is "
                "declared",
            )
        return PASS, f"app is declared as existing ({', '.join(configured)})"
    if configured:
        return PASS, f"app identifiers are declared ({', '.join(configured)})"
    return FAIL, "app readiness is not declared"


def check_environment_readiness(info: dict[str, Any] | None) -> tuple[str, str]:
    if info is None:
        return FAIL, "config is unavailable; cannot check environment readiness"
    env = info["environment"]
    issues: list[str] = []
    name = env["name"]
    if not ENV_NAME.fullmatch(name):
        issues.append(f"environment name {name!r} is not URL-safe")
    if env["deployment_branch"] != "main":
        issues.append(
            f"environment deployment branch is {env['deployment_branch']!r}; it must be 'main'"
        )
    if env["can_admins_bypass"] is not False:
        issues.append("environment admin bypass must be false")
    if REQUIRED_CHECK not in info["required_checks"]:
        issues.append(f"required_checks must include {REQUIRED_CHECK!r}")
    if issues:
        return FAIL, "; ".join(issues)
    return (
        PASS,
        f"environment {name!r} declares main-only deployment, no admin bypass, and the "
        f"{REQUIRED_CHECK!r} required check; live metadata is still checked by "
        "scripts/doctor.py",
    )


def run_doctor(
    deployment: str | Path,
    *,
    config: str | Path | None = None,
    profile: str | Path | None = None,
    registry: str | Path | None = None,
    keys_dir: str | Path | None = None,
    hidden_tests: str | Path | None = None,
) -> dict[str, Any]:
    deployment_path = Path(deployment)
    config_path = _resolve(
        deployment_path, str(config) if config is not None else None, DEFAULT_CONFIG
    )
    if config is None and not config_path.is_file():
        json_candidate = deployment_path / DEFAULT_CONFIG_JSON
        if json_candidate.is_file():
            config_path = json_candidate
    profile_path = _resolve(
        deployment_path, str(profile) if profile is not None else None, DEFAULT_PROFILE
    )
    registry_path = _resolve(
        deployment_path, str(registry) if registry is not None else None, DEFAULT_REGISTRY
    )
    keys_path = _resolve(
        deployment_path, str(keys_dir) if keys_dir is not None else None, DEFAULT_KEYS_DIR
    )
    tests_path = _resolve(
        deployment_path,
        str(hidden_tests) if hidden_tests is not None else None,
        DEFAULT_HIDDEN_TESTS,
    )

    checks: list[dict[str, str]] = []

    def finish() -> dict[str, Any]:
        failed = [check for check in checks if check["status"] == FAIL]
        warned = [check for check in checks if check["status"] == WARN]
        overall = FAIL if failed else WARN if warned else PASS
        blockers = [
            f"{check['name']}: {check['reason']}"
            for check in checks
            if check["status"] == FAIL
        ]
        return {
            "schema": SCHEMA,
            "deployment": str(deployment_path),
            "config": _display(config_path, deployment_path),
            "profile": _display(profile_path, deployment_path),
            "registry": _display(registry_path, deployment_path),
            "keys_dir": _display(keys_path, deployment_path),
            "hidden_tests": _display(tests_path, deployment_path),
            "status": overall,
            "ok": not failed,
            "counts": {
                "pass": len(checks) - len(failed) - len(warned),
                "warn": len(warned),
                "fail": len(failed),
            },
            "blockers": blockers,
            "checks": checks,
        }

    if not deployment_path.is_dir():
        _add(checks, "deployment", FAIL, f"deployment directory not found: {deployment_path}")
        return finish()
    _add(checks, "deployment", PASS, f"deployment directory exists: {deployment_path}")

    status, reason, info = check_config(config_path, deployment_path)
    _add(checks, "config", status, reason)

    if profile is None and info is not None and info["profile"] != "auto":
        profile_path = _resolve(deployment_path, info["profile"], DEFAULT_PROFILE)
    status, reason, profile_obj = check_profile(profile_path, deployment_path)
    _add(checks, "verification-profile", status, reason)

    status, reason = check_ceiling(info, profile_obj)
    _add(checks, "r1-ceiling", status, reason)

    status, reason, loaded, _raw = inspect_registry(registry_path, deployment_path)
    _add(checks, "signed-registry", status, reason)

    status, reason = check_key_ids(loaded, keys_path, deployment_path)
    _add(checks, "key-ids", status, reason)

    status, reason = check_key_material(
        keys_path, deployment_path, loaded
    )
    _add(checks, "key-material", status, reason)

    status, reason = check_seats(loaded)
    _add(checks, "seats", status, reason)

    status, reason = check_reviewer_config(info, loaded)
    _add(checks, "reviewer-config", status, reason)

    status, reason = check_hidden_tests(tests_path, deployment_path)
    _add(checks, "hidden-tests", status, reason)

    status, reason = check_root_readiness(info, loaded, deployment_path)
    _add(checks, "root-readiness", status, reason)

    status, reason = check_app_readiness(info, deployment_path)
    _add(checks, "app-readiness", status, reason)

    status, reason = check_environment_readiness(info)
    _add(checks, "environment-readiness", status, reason)

    return finish()


def render_human(result: dict[str, Any]) -> str:
    lines = [f"change-harness r1 doctor: deployment={result['deployment']}"]
    for check in result["checks"]:
        lines.append(f"{check['status']:<4} {check['name']}: {check['reason']}")
    if result["blockers"]:
        lines.append("BLOCKERS:")
        lines.extend(f"- {item}" for item in result["blockers"])
    counts = result["counts"]
    lines.append(
        f"RESULT: {result['status']} (pass={counts['pass']} warn={counts['warn']} "
        f"fail={counts['fail']})"
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="change-harness-r1-doctor",
        description=(
            "Read-only R1 canary readiness check for a deployment directory. "
            "It reads local config, profile, registry, keys, and hidden tests; it "
            "performs no writes and no network calls."
        ),
    )
    parser.add_argument("--deployment", required=True, type=Path, help="deployment root directory")
    parser.add_argument("--config", help=f"consumer config (default: {DEFAULT_CONFIG})")
    parser.add_argument(
        "--profile",
        help=f"verification profile (default: {DEFAULT_PROFILE})",
    )
    parser.add_argument(
        "--registry",
        help=f"root-signed seat registry (default: {DEFAULT_REGISTRY})",
    )
    parser.add_argument(
        "--keys-dir",
        dest="keys_dir",
        help=f"per-agent public keys (default: {DEFAULT_KEYS_DIR})",
    )
    parser.add_argument(
        "--hidden-tests",
        dest="hidden_tests",
        help=f"main-controlled hidden-test directory (default: {DEFAULT_HIDDEN_TESTS})",
    )
    parser.add_argument("--json", action="store_true", dest="json_output", help="emit deterministic JSON")
    args = parser.parse_args(argv)

    result = run_doctor(
        args.deployment,
        config=args.config,
        profile=args.profile,
        registry=args.registry,
        keys_dir=args.keys_dir,
        hidden_tests=args.hidden_tests,
    )
    if args.json_output:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(render_human(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())