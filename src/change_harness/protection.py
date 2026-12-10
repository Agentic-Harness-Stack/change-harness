"""Protection snapshots for the local console.

The browser never reads a GitHub token, so it cannot claim a repository is
protected from configuration alone.  An operator runs ``ch protection refresh``;
this module performs the local and remote observations, writes one bounded
snapshot outside the repository, and the UI derives its four user states from
that snapshot.

The snapshot contains observations and public identifiers only.  It never
contains tokens, App private keys, signing keys, passphrases, or root material.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping

from . import resources
from .cli import onboard
from .hosts import consumer_config, github_settings
from .root import root_sign

SCHEMA = "change-harness/protection-snapshot/v0.1"
STATE_SCHEMA = "change-harness/protection-state/v0.1"
STATE_UNCONFIGURED = "unconfigured"
STATE_IN_PROGRESS = "in_progress"
STATE_PROTECTED = "protected"
STATE_ATTENTION = "attention"
STATE_PENDING_VERIFICATION = "pending_verification"
REQUIRED_CHECKS = (
    "config",
    "apps",
    "environment",
    "root",
    "rules",
    "canary_positive",
    "canary_negative",
)


class ProtectionError(RuntimeError):
    """A protection snapshot could not be read or written."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def state_root(environ: Mapping[str, str] | None = None) -> Path:
    """Per-user state root; XDG on Linux, ``%LOCALAPPDATA%`` on Windows.

    ``CHANGE_HARNESS_STATE`` still wins so an operator can pin the location.
    The default moved into :mod:`change_harness.resources` so the native
    packages and the local console answer this question the same way.
    """

    return resources.state_home(environ)


def snapshot_path(repo_id: str, environ: Mapping[str, str] | None = None) -> Path:
    return state_root(environ) / "repos" / repo_id / "protection.json"


def _canonical(document: Mapping[str, Any]) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _digest(document: Mapping[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(_canonical(document)).hexdigest()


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


def read_snapshot(
    repo_id: str, environ: Mapping[str, str] | None = None
) -> dict[str, Any] | None:
    path = snapshot_path(repo_id, environ)
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
            return None
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        return None
    if not isinstance(document.get("checks"), list):
        return None
    return document


def check_map(snapshot: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not snapshot:
        return {}
    checks: dict[str, dict[str, Any]] = {}
    for check in snapshot.get("checks", []):
        if isinstance(check, dict) and isinstance(check.get("id"), str):
            checks[check["id"]] = check
    return checks


def is_fresh(snapshot: Mapping[str, Any] | None, now: datetime | None = None) -> bool:
    if not snapshot:
        return False
    expires = _parse_time(snapshot.get("expires_at"))
    if expires is None:
        return False
    return (now or datetime.now(UTC)) < expires


def derive_state(
    config_present: bool, snapshot: Mapping[str, Any] | None
) -> tuple[str, str]:
    """Return ``(state, reason)``; a snapshot is the only basis for protected."""

    if not config_present:
        return STATE_UNCONFIGURED, "no change-harness.yaml"
    if not snapshot:
        return STATE_IN_PROGRESS, "no protection snapshot"
    if not is_fresh(snapshot):
        return STATE_ATTENTION, "protection snapshot expired"
    checks = check_map(snapshot)
    required = [checks.get(name) for name in REQUIRED_CHECKS]
    if any(check is None for check in required):
        return STATE_IN_PROGRESS, "protection snapshot is incomplete"
    failed = [
        name
        for name in REQUIRED_CHECKS
        if checks.get(name, {}).get("status") == "fail"
    ]
    if failed:
        setup_skips = all(
            checks.get(name, {}).get("status") == "skip"
            for name in ("apps", "root", "canary_positive", "canary_negative")
        )
        # A fresh repository with only remote setup gaps is still "in progress",
        # not "needs attention". Attention is for root/canary failures or a
        # partially configured deployment.
        if not setup_skips or any(
            name in {"root", "canary_positive", "canary_negative"} for name in failed
        ):
            return STATE_ATTENTION, "failed checks: " + ", ".join(failed)
        return STATE_IN_PROGRESS, "setup checks still pending: " + ", ".join(failed)
    if any((check or {}).get("status") != "pass" for check in required):
        missing = [
            name
            for name in REQUIRED_CHECKS
            if checks.get(name, {}).get("status") != "pass"
        ]
        return STATE_IN_PROGRESS, "unverified checks: " + ", ".join(missing)
    return STATE_PROTECTED, "all required checks passed"


def _check(
    identifier: str,
    status: str,
    source: str,
    detail: str,
    **extra: Any,
) -> dict[str, Any]:
    document = {
        "id": identifier,
        "status": status,
        "observed_at": _now(),
        "source": source,
        "detail": detail,
    }
    document.update(extra)
    return document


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


def _root_check(root: Path) -> dict[str, Any]:
    policy_path, policy = _policy(root)
    if policy_path is None or policy is None:
        return _check("root", "skip", "local", "root policy is not configured")
    if _has_placeholders(policy):
        return _check("root", "fail", "local", "root policy still contains REPLACE_WITH placeholders")
    bundle = root_sign.default_bundle_path(policy_path)
    public_key = root / "root" / "trustees.public.pem"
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
        completed = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode == 0:
        candidate = completed.stdout.strip()
        return candidate or None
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


def repo_key(root: Path, repo: str) -> str:
    digest = hashlib.sha256(f"{root}\0{repo}".encode("utf-8")).hexdigest()
    return f"r-{digest[:12]}"


def state_for(
    config_present: bool,
    snapshot: Mapping[str, Any] | None,
    *,
    setup_ready: bool = False,
) -> dict[str, Any]:
    state, reason = derive_state(config_present, snapshot)
    display_state = state
    if state == STATE_IN_PROGRESS and setup_ready:
        display_state = STATE_PENDING_VERIFICATION
        reason = "local setup is present; protection snapshot is missing or incomplete"
    return {
        "schema": STATE_SCHEMA,
        "state": state,
        "display_state": display_state,
        "reason": reason,
        "snapshot": snapshot,
        "checks": check_map(snapshot),
        "fresh": is_fresh(snapshot),
    }
