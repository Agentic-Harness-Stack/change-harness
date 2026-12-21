"""``ch protection refresh``: observe and write the protection snapshot.

This is the refresh half of the protection boundary. The state constants,
snapshot format, and read/derive helpers live in
:mod:`change_harness.hosts.protection`; this module performs local/remote
observation, writes one bounded snapshot outside the repository, and re-exports
the read surface so ``change_harness.protection`` keeps working as one module.

The snapshot contains observations and public identifiers only. It never
contains tokens, App private keys, signing keys, passphrases, or root material.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping

from ..hosts import consumer_config, github_settings
from ..hosts.protection import (
    REQUIRED_CHECKS,
    SCHEMA,
    STATE_ATTENTION,
    STATE_IN_PROGRESS,
    STATE_PENDING_VERIFICATION,
    STATE_PROTECTED,
    STATE_SCHEMA,
    STATE_UNCONFIGURED,
    ProtectionError,
    _canonical,
    _check,
    _digest,
    _now,
    _parse_time,
    check_map,
    derive_state,
    is_fresh,
    read_snapshot,
    repo_key,
    snapshot_path,
    state_for,
    state_root,
)
from ..root import root_sign
from . import onboard

__all__ = [
    "REQUIRED_CHECKS",
    "SCHEMA",
    "STATE_ATTENTION",
    "STATE_IN_PROGRESS",
    "STATE_PENDING_VERIFICATION",
    "STATE_PROTECTED",
    "STATE_SCHEMA",
    "STATE_UNCONFIGURED",
    "ProtectionError",
    "_canonical",
    "_check",
    "_digest",
    "_now",
    "_parse_time",
    "check_map",
    "derive_state",
    "is_fresh",
    "read_snapshot",
    "refresh",
    "repo_key",
    "snapshot_path",
    "state_for",
    "state_root",
]


def _write_json(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(document, indent=2, sort_keys=True) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink(missing_ok=True)


def _apps(root: Path) -> list[dict[str, Any]]:
    path = root / "root" / "apps.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    apps: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("- slug:"):
            if current is not None:
                apps.append(current)
            current = {"slug": line.split(":", 1)[1].strip()}
            continue
        if current is None or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip().strip('"')
        if key in {"app_id", "installation_id", "role", "key_rotated_at"}:
            current[key] = int(value) if key in {"app_id", "installation_id"} and value.isdigit() else value
    if current is not None:
        apps.append(current)
    return apps


def _policy(root: Path) -> tuple[Path | None, dict[str, Any] | None]:
    for name in ("lightweight-policy.json", "trust-policy.json"):
        path = root / "root" / name
        if not path.is_file():
            continue
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return path, None
        if isinstance(document, dict):
            return path, document
    return None, None


def _has_placeholders(value: Any) -> bool:
    if isinstance(value, str):
        return "REPLACE_WITH" in value
    if isinstance(value, list):
        return any(_has_placeholders(item) for item in value)
    if isinstance(value, dict):
        return any(_has_placeholders(item) for item in value.values())
    return False


def _public_key_fingerprint(public_key: Path) -> str | None:
    """Return the colon-separated SHA-256 of a PEM public key's SPKI DER."""

    try:
        text = public_key.read_text(encoding="utf-8")
        encoded = "".join(
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.startswith("-----")
        )
        der = base64.b64decode(encoded, validate=True)
    except (OSError, ValueError):
        return None
    digest = hashlib.sha256(der).hexdigest()
    return ":".join(digest[index:index + 2] for index in range(0, len(digest), 2))


def _normalise_fingerprint(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    raw = value.strip().lower()
    if raw.startswith("sha256:"):
        raw = raw[len("sha256:"):]
    hexdigits = raw.replace(":", "")
    if len(hexdigits) != 64 or any(ch not in "0123456789abcdef" for ch in hexdigits):
        return None
    return ":".join(hexdigits[index:index + 2] for index in range(0, 64, 2))


def _verify_lightweight_bundle_internal(
    policy_path: Path, bundle: Path, public_key: Path, payload: bytes
) -> tuple[str, str] | None:
    """Verify a Sigstore v0.3 messageSignature bundle without the cosign binary."""

    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
    except ImportError:
        return None
    try:
        envelope = json.loads(bundle.read_text(encoding="utf-8"))
        media = envelope.get("mediaType")
        if not isinstance(media, str) or not media.startswith("application/vnd.dev.sigstore.bundle"):
            return None
        message = envelope.get("messageSignature")
        if not isinstance(message, dict):
            return None
        signature_text = message.get("signature") or message.get("base64Signature")
        if not isinstance(signature_text, str) or not signature_text.strip():
            return ("fail", "root signature bundle carries no usable signature")
        signature = base64.b64decode(signature_text.strip(), validate=True)
        digest_entry = message.get("messageDigest")
        if isinstance(digest_entry, dict) and isinstance(digest_entry.get("digest"), str):
            declared = base64.b64decode(digest_entry["digest"], validate=True)
            if declared != hashlib.sha256(payload).digest():
                return ("fail", "root policy digest does not match the signature bundle")
        key = serialization.load_pem_public_key(public_key.read_bytes())
        if isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, payload, ec.ECDSA(hashes.SHA256()))
        elif isinstance(key, ed25519.Ed25519PublicKey):
            key.verify(signature, payload)
        elif isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, payload, padding.PKCS1v15(), hashes.SHA256())
        else:
            return ("fail", "root public key type is not supported")
    except Exception:  # noqa: BLE001 - map every verification failure to one refusal
        return ("fail", "root signature verification failed")
    return ("pass", "lightweight root signature verified and fingerprint matches")


def _lightweight_root_check(
    root: Path, policy_path: Path, policy: Mapping[str, Any], public_key: Path
) -> dict[str, Any]:
    """Verify a lightweight policy bundle with cosign and bind its root key."""

    bundle = policy_path.with_name(policy_path.stem + ".bundle")
    if not bundle.is_file():
        return _check("root", "skip", "local", "root signature bundle or public key is not configured")
    expected = _normalise_fingerprint(policy.get("root_fingerprint"))
    actual = _normalise_fingerprint(_public_key_fingerprint(public_key))
    if expected is None or actual is None:
        return _check("root", "fail", "local", "root fingerprint is missing or malformed")
    if expected != actual:
        return _check("root", "fail", "local", "root fingerprint does not match the configured public key")
    now = datetime.now(UTC)
    try:
        valid_from = datetime.fromisoformat(str(policy.get("valid_from")).replace("Z", "+00:00"))
        valid_until = datetime.fromisoformat(str(policy.get("valid_until")).replace("Z", "+00:00"))
    except ValueError:
        return _check("root", "fail", "local", "root policy validity window is invalid")
    if now < valid_from or now >= valid_until:
        return _check("root", "fail", "local", "root policy is outside its validity window")
    try:
        completed = subprocess.run(
            [
                "cosign",
                "verify-blob",
                "--key",
                str(public_key),
                "--bundle",
                str(bundle),
                "--insecure-ignore-tlog=true",
                str(policy_path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        fallback = _verify_lightweight_bundle_internal(policy_path, bundle, public_key, policy_path.read_bytes())
        if fallback is not None:
            status, detail = fallback
            if status == "pass":
                return _check(
                    "root",
                    "pass",
                    "local",
                    detail,
                    fingerprint=actual,
                )
            return _check("root", "fail", "local", detail)
        return _check("root", "skip", "local", f"root signature check unavailable: {exc.__class__.__name__}")
    if completed.returncode != 0:
        return _check("root", "fail", "local", "root signature verification failed")
    return _check(
        "root",
        "pass",
        "local",
        "lightweight root signature verified and fingerprint matches",
        fingerprint=actual,
    )


def _root_check(root: Path) -> dict[str, Any]:
    policy_path, policy = _policy(root)
    if policy_path is None or policy is None:
        return _check("root", "skip", "local", "root policy is not configured")
    if _has_placeholders(policy):
        return _check("root", "fail", "local", "root policy still contains REPLACE_WITH placeholders")
    public_key = root / "root" / "trustees.public.pem"
    if policy_path.name == "lightweight-policy.json":
        if not public_key.is_file():
            return _check("root", "skip", "local", "root signature bundle or public key is not configured")
        return _lightweight_root_check(root, policy_path, policy, public_key)
    bundle = root_sign.default_bundle_path(policy_path)
    if not bundle.is_file() or not public_key.is_file():
        return _check("root", "skip", "local", "root signature bundle or public key is not configured")
    try:
        verifier = root_sign.cosign_verifier("cosign", public_key)
        result = root_sign.verify_root_document(
            policy_path, bundle, verifier=verifier
        )
    except Exception as exc:  # noqa: BLE001 - a failed check is an observation
        return _check("root", "fail", "local", f"root verification failed: {exc.__class__.__name__}")
    if result.verdict == root_sign.VERDICT_OK:
        return _check(
            "root",
            "pass",
            "local",
            result.detail,
            fingerprint=result.fingerprint,
        )
    if result.verdict == root_sign.VERDICT_MISMATCH:
        return _check("root", "fail", "local", result.detail)
    return _check("root", "skip", "local", result.detail)


def _doctor_environment(root: Path, repo: str, token: str | None) -> dict[str, Any]:
    if not token:
        return _check("environment", "skip", "github", "no token; remote checks were not run")
    try:
        doctor = onboard._load_script("doctor")
        config = consumer_config.load_config(root / "change-harness.yaml")
        profile = root / "profiles" / "change-harness.json"
        if config.profile not in (None, "auto"):
            candidate = Path(config.profile)
            profile = candidate if candidate.is_absolute() else root / candidate
        result = doctor.run_doctor(
            repo,
            config.environment,
            profile,
            token=token,
            root_dir=root,
        )
    except Exception as exc:  # noqa: BLE001
        return _check("environment", "fail", "github", f"remote readiness failed: {exc.__class__.__name__}")
    remote = [c for c in result.get("checks", []) if c.get("layer") == "remote"]
    failed = [c for c in remote if c.get("status") == "FAIL"]
    if failed:
        return _check(
            "environment",
            "fail",
            "github",
            "remote readiness failures: " + ", ".join(str(c.get("name")) for c in failed),
        )
    if result.get("remote_status") == "PASS":
        return _check("environment", "pass", "github", "remote environment and secrets passed")
    return _check(
        "environment",
        "fail",
        "github",
        f"remote readiness is {result.get('remote_status')}, not PASS",
    )


def _rules_check(root: Path, token: str | None) -> dict[str, Any]:
    if not token:
        return _check("rules", "skip", "github", "no token; ruleset was not checked")
    try:
        config = github_settings.load_config(root / "change-harness.yaml")
        plan = github_settings.plan_settings(
            config,
            github_settings.UrllibHttpTransport(),
            token,
        )
    except Exception as exc:  # noqa: BLE001
        return _check("rules", "fail", "github", f"settings plan failed: {exc.__class__.__name__}")
    if plan.ok:
        return _check("rules", "pass", "github", "required check and settings are converged")
    if plan.blockers:
        return _check(
            "rules",
            "fail",
            "github",
            "settings blockers: " + " | ".join(list(plan.blockers)[:4]),
        )
    return _check(
        "rules",
        "skip",
        "github",
        "settings still need to be applied: "
        + " | ".join(action.summary for action in plan.actions[:4]),
    )


def _canary_check(path: Path | None, name: str) -> dict[str, Any]:
    if path is None or not path.is_file():
        return _check(name, "skip", "canary", "no canary report")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _check(name, "fail", "canary", "canary report is unreadable")
    side = document.get("positive" if name == "canary_positive" else "negative")
    if not isinstance(side, dict):
        return _check(name, "fail", "canary", "canary side is missing")
    status = str(side.get("status") or "fail")
    if status not in {"pass", "fail", "skip"}:
        status = "fail"
    return _check(
        name,
        status,
        "canary",
        str(side.get("reason") or f"canary {name} is {status}"),
        pr=side.get("pr"),
        run_id=side.get("run_id"),
    )


def _token(token: str | None, token_env: str) -> str | None:
    if token:
        return token
    value = os.environ.get(token_env)
    if value:
        return value
    try:
        from ..hosts.github_admin_api import resolve_local_github_token
    except ImportError:
        resolve_local_github_token = None
    if resolve_local_github_token is not None:
        candidate = resolve_local_github_token()
        if candidate:
            return candidate
    return None


def refresh(
    root: Path | str,
    repo: str,
    *,
    token: str | None = None,
    token_env: str = "GITHUB_TOKEN",
    canary_report: Path | str | None = None,
    max_age_hours: int = 24,
) -> dict[str, Any]:
    """Observe local/remote protection state and write one bounded snapshot."""

    root = Path(root).resolve()
    repo = repo.strip()
    if not repo or "/" not in repo:
        raise ProtectionError("repo must be owner/name")
    config_present = (root / "change-harness.yaml").is_file()
    checks: list[dict[str, Any]] = [
        _check(
            "config",
            "pass" if config_present else "fail",
            "local",
            "change-harness.yaml is present" if config_present else "change-harness.yaml is missing",
        )
    ]
    apps = _apps(root)
    valid_apps = [
        app for app in apps if app.get("app_id") and app.get("installation_id")
    ]
    checks.append(
        _check(
            "apps",
            "pass" if len(valid_apps) >= 2 else "skip",
            "local",
            f"{len(valid_apps)}/2 App(s) with id and installation in root/apps.yaml",
        )
    )
    resolved_token = _token(token, token_env)
    checks.append(_doctor_environment(root, repo, resolved_token))
    checks.append(_root_check(root))
    checks.append(_rules_check(root, resolved_token))
    canary_path = (
        Path(canary_report).expanduser()
        if canary_report is not None
        else state_root() / "repos" / repo_key(root, repo) / "canary.json"
    )
    checks.append(_canary_check(canary_path, "canary_positive"))
    checks.append(_canary_check(canary_path, "canary_negative"))
    now = datetime.now(UTC)
    document = {
        "schema": SCHEMA,
        "repo": repo,
        "checked_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=max(1, max_age_hours)))
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "checks": checks,
        "note": "Observations only; no secret values. The UI reads this snapshot read-only.",
    }
    document["digest"] = _digest({k: v for k, v in document.items() if k != "digest"})
    repo_id = repo_key(root, repo)
    _write_json(snapshot_path(repo_id), document)
    return {"repo_id": repo_id, "snapshot": document}
