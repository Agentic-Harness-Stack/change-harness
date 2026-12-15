"""Read-only view models for the local console.

Every builder in this module is a pure function of a :class:`UiContext` and the
existing local modules.  The HTTP layer never talks to GitHub and never passes a
token: the console is an observation surface, not an admission authority.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping

from .. import __version__
from ..cli import adoption as adoption_module
from ..hosts import consumer_config, protection as protection_module
from ..cli import onboard as onboard_module
from ..review import r3 as r3_module
from ..review import reviewer_onboarding
from .. import setup as _core
from ..setup import PLAN_SCHEMA, SETUP_SCHEMA, SetupError
from ..cli.audit import AuditError, observe_repo
from ..policy import PolicyError
from . import ci_guidance as ci_guidance_module
from . import detection as detection_module
from . import workspace as workspace_module

STATUS_SCHEMA = "change-harness/ui-status/v0.1"
META_SCHEMA = "change-harness/ui-meta/v0.1"
CONFIG_SCHEMA = "change-harness/ui-config/v0.1"
ERROR_SCHEMA = "change-harness/ui-error/v0.1"
DEFAULT_TOKEN_SOURCE = (
    "printed URL fragment, then browser sessionStorage; never a cookie or "
    "a query string"
)
PREVIEW_TOKEN_TTL_SECONDS = 600
PREVIEW_TOKEN_VERSION = 1
PROTECTED_BRANCH_ERROR = (
    "保护分支无效：只能包含字母、数字、点、下划线、连字符和斜杠；"
    "不能以 -、/、. 开头或以 /、. 结尾，不能包含空格、.. 或 //。"
)
PROTECTED_BRANCH_CONFLICT = (
    "保护分支冲突：现有 change-harness.yaml 已声明 {declared}，"
    "与本次选择的 {selected} 不一致；预览不会静默改写保护分支。"
    "请先在终端修正配置，再重新预览。"
)


@dataclass(frozen=True)
class UiContext:
    """One resolved repository view shared by every API builder.

    The host fields default to the local-only console. A future hosted read-only
    adapter can construct the same context with its own bind/token metadata, so
    ``build_meta`` never has to hardcode the local deployment.
    """

    root: Path
    repo: str
    config: consumer_config.ConsumerConfig | None
    warnings: tuple[str, ...] = ()
    bind: str = "127.0.0.1"
    read_only: bool = True
    network: bool = False
    token_required: bool = True
    token_storage: str = "sessionStorage"
    token_source: str = DEFAULT_TOKEN_SOURCE


def build_context(root: Path | str, repo: str | None = None) -> UiContext:
    """Resolve the root, repository slug, and consumer config without network I/O."""

    resolved = Path(root).resolve()
    warnings: list[str] = []
    config_path = resolved / "change-harness.yaml"
    config: consumer_config.ConsumerConfig | None = None
    if config_path.is_file():
        try:
            config = consumer_config.load_config(
                config_path,
                infer_from=resolved,
                require_repository=False,
            )
        except consumer_config.ConsumerConfigError as exc:
            warnings.append(_redact(f"change-harness.yaml could not be read: {exc}", resolved))
    if repo is None:
        if config is not None and config.repository:
            repo = config.repository
        else:
            try:
                repo = consumer_config.infer_repository(resolved)
            except consumer_config.ConsumerConfigError as exc:
                name = resolved.name or "repo"
                repo = f"local/{name}"
                warnings.append(_redact(exc, resolved))
    return UiContext(root=resolved, repo=repo, config=config, warnings=tuple(warnings))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _error(code: str, message: str) -> dict[str, Any]:
    return {
        "schema": ERROR_SCHEMA,
        "error": {"code": code, "message": message},
    }


def _redact(value: Any, root: Path) -> str:
    """Keep exception/reason strings from disclosing a checkout or home path."""

    text = str(value)
    candidates = {str(root), str(root.resolve())}
    for candidate in tuple(candidates):
        if candidate.startswith("/private/"):
            candidates.add(candidate[len("/private"):])
        elif candidate.startswith("/"):
            candidates.add("/private" + candidate)
    for candidate in sorted(candidates, key=len, reverse=True):
        if candidate and candidate in text:
            text = text.replace(candidate, ".")
    home = str(Path.home())
    if home and home not in {"/", ""} and home in text:
        text = text.replace(home, "~")
    return text


def _redact_tree(value: Any, root: Path) -> Any:
    """Redact every string in a nested document, not just top-level errors."""

    if isinstance(value, str):
        return _redact(value, root)
    if isinstance(value, list):
        return [_redact_tree(item, root) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_tree(item, root) for item in value)
    if isinstance(value, dict):
        return {key: _redact_tree(item, root) for key, item in value.items()}
    return value


def _safe(
    section: str,
    build: Callable[[], dict[str, Any]],
    errors: list[dict[str, str]],
    root: Path,
) -> dict[str, Any]:
    try:
        document = build()
    except Exception as exc:  # noqa: BLE001 - one broken section must not hide the rest
        message = _redact(exc, root)
        errors.append({"section": section, "message": message})
        return _error(f"ui.{section}.failed", message)
    if document.get("schema") == ERROR_SCHEMA:
        error = document.get("error")
        raw = (
            error.get("message", "section failed")
            if isinstance(error, dict)
            else "section failed"
        )
        message = _redact(raw, root)
        if isinstance(error, dict):
            error["message"] = message
        errors.append({"section": section, "message": message})
    return document


def _profile_path(context: UiContext) -> Path:
    if context.config is not None and context.config.profile not in (None, "auto"):
        candidate = Path(context.config.profile)
        return candidate if candidate.is_absolute() else context.root / candidate
    return context.root / "profiles" / "change-harness.json"


def build_meta(context: UiContext | None = None) -> dict[str, Any]:
    bind = context.bind if context is not None else "127.0.0.1"
    read_only = context.read_only if context is not None else True
    network = context.network if context is not None else False
    token_required = context.token_required if context is not None else True
    token_storage = context.token_storage if context is not None else "sessionStorage"
    token_source = context.token_source if context is not None else DEFAULT_TOKEN_SOURCE
    return {
        "schema": META_SCHEMA,
        "generated_at": _now(),
        "tool": {"name": "change-harness", "version": __version__},
        "api": {
            "version": "v1",
            "read_only": read_only,
            "network": network,
            "base": "/api/v1",
        },
        "capabilities": {
            "observe": True,
            "doctor_local": True,
            "onboard_plan": True,
            "actions": True,
            "action_scope": "local-scaffold",
            "secrets": False,
            "remote_github": network,
        },
        "security": {
            "bind": bind,
            "token_required": token_required,
            "token_source": token_source,
            "token_storage": token_storage,
            "secrets_in_browser": False,
            "writes_repository": "explicit-preview",
        },
        "docs": {
            "readme": "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/README.md",
            "install": "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/install.md",
            "consumer_root": "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/consumer-root.md",
            "github_app_setup": "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/github-app-setup.md",
        },
    }


def build_config(context: UiContext) -> dict[str, Any]:
    config = context.config
    if config is None:
        return {
            "schema": CONFIG_SCHEMA,
            "present": False,
            "repository": context.repo,
            "mode": None,
            "autonomy": None,
            "profile": None,
            "layout": None,
        }
    return {
        "schema": CONFIG_SCHEMA,
        "present": True,
        "repository": config.repository or context.repo,
        "mode": config.mode,
        "autonomy": config.autonomy,
        "profile": config.profile,
        "layout": config.layout,
        "root_mode": config.root,
        "app_mode": config.app.mode,
        "branch": config.branch,
        "environment": config.environment,
        "required_checks": list(config.required_checks),
    }


def build_onboard(context: UiContext) -> dict[str, Any]:
    try:
        document = onboard_module.run(
            context.root,
            apply=False,
            repo=context.repo,
            strict=False,
        )
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.onboard.failed", _redact(exc, context.root))
    # The local console does not need the absolute checkout path in the page;
    # keeping the basename avoids leaking a username in a screenshot.
    document = _redact_tree(dict(document), context.root)
    document["root"] = context.root.name or "repo"
    document["read_only"] = True
    self_hosted = (context.root / "root" / "self-hosted.json").is_file()
    _policy_name, policy = _policy_document(context.root)
    if self_hosted:
        classification = "self-hosted"
    elif context.config is None:
        classification = "new"
    elif policy is None:
        classification = "partial"
    elif context.config.mode == "enforce":
        classification = "enforce"
    else:
        classification = "shadow"
    stage_actions = {
        stage.get("name"): stage.get("action") for stage in document.get("stages", [])
    }
    phase_defs = (
        ("plan", ("root-scaffold", "profile")),
        ("apply", ("placeholders", "policy-bundle")),
        ("verify", ("readiness",)),
        ("report", ()),
    )
    phases = []
    for phase_id, names in phase_defs:
        actions = [stage_actions.get(name) for name in names if name in stage_actions]
        if any(action == "failed" for action in actions):
            status = "failed"
        elif any(action in {"open", "blocked"} for action in actions):
            status = "attention"
        elif actions and all(action in {"applied", "satisfied"} for action in actions):
            status = "satisfied"
        else:
            status = "planned"
        phases.append(
            {
                "id": phase_id,
                "status": status,
                "stages": [name for name in names if name in stage_actions],
            }
        )
    writes = list(document.get("would_write") or document.get("written") or [])
    document["classification"] = classification
    document["phases"] = phases
    document["handoff"] = {
        "command": "ch onboard --apply" if writes else "ch onboard",
        "cwd": "repository root",
        "writes": writes,
        "requires_terminal": True,
    }
    return document


def build_doctor(context: UiContext) -> dict[str, Any]:
    try:
        doctor = onboard_module._load_script("doctor")
        environment = (
            context.config.environment if context.config is not None else "admission"
        )
        result = doctor.run_doctor(
            context.repo,
            environment,
            _profile_path(context),
            token=None,
            token_env="GITHUB_TOKEN",
            root_dir=context.root,
        )
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.doctor.failed", _redact(exc, context.root))
    result = dict(result)
    checks = []
    for check in result.get("checks", []):
        item = dict(check)
        item["reason"] = _redact(item.get("reason", ""), context.root)
        checks.append(item)
    result["checks"] = checks
    result["profile"] = _redact(result.get("profile", ""), context.root)
    result["root"] = context.root.name or "repo"
    result["read_only"] = True
    result["remote_note"] = (
        "The local console never reads a GitHub token; the remote layer is "
        "reported as SKIP, not PASS."
    )
    return _redact_tree(result, context.root)


def build_observe(context: UiContext) -> dict[str, Any]:
    try:
        result = observe_repo(context.root)
    except (OSError, ValueError, PolicyError, AuditError) as exc:
        return _error("ui.observe.failed", _redact(exc, context.root))
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.observe.failed", _redact(exc, context.root))
    result = dict(result)
    for section in ("policy", "profile"):
        value = result.get(section)
        if isinstance(value, dict) and "path" in value:
            value = dict(value)
            value["path"] = _redact(value["path"], context.root)
            result[section] = value
    reasons = []
    for reason in result.get("status_reasons", []):
        item = dict(reason)
        item["message"] = _redact(item.get("message", ""), context.root)
        reasons.append(item)
    result["status_reasons"] = reasons
    result["root"] = context.root.name or "repo"
    result["repo"] = context.repo
    result["read_only"] = True
    return result


def _tier(context: UiContext, onboard: dict[str, Any]) -> str:
    if onboard.get("refused"):
        return "self-hosted"
    if context.config is None:
        return "observe"
    return "enforce" if context.config.mode == "enforce" else "shadow"


def _action(
    identifier: str,
    label: str,
    command: str,
    why: str,
    kind: str = "local",
) -> dict[str, str]:
    return {
        "id": identifier,
        "label": label,
        "command": command,
        "why": why,
        "kind": kind,
    }


def _next_actions(
    context: UiContext,
    onboard: dict[str, Any],
    doctor: dict[str, Any],
    observe: dict[str, Any],
) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    if onboard.get("refused"):
        actions.append(
            _action(
                "self-hosted",
                "Inspect the deployment instance read-only",
                "ch observe --repo .",
                "ch onboard refuses a self-hosted tree; observe it without modifying it.",
                "read",
            )
        )
    elif context.config is None:
        actions.append(
            _action(
                "bootstrap-preview",
                "Preview the consumer wiring",
                "ch bootstrap --dry-run",
                "No change-harness.yaml is present; preview the generated files first.",
                "setup",
            )
        )
    if onboard.get("open"):
        actions.append(
            _action(
                "placeholders",
                "Fill the open root placeholders",
                "ch onboard",
                f"{len(onboard.get('open', []))} placeholder token(s) remain in root/.",
                "setup",
            )
        )
    if onboard.get("would_write"):
        actions.append(
            _action(
                "apply",
                "Apply the local scaffold",
                "ch onboard --apply",
                "Write the generated config, profile, and root templates.",
                "setup",
            )
        )
    doctor_status = doctor.get("status")
    if doctor_status == "FAIL":
        actions.append(
            _action(
                "doctor",
                "Fix the local readiness failures",
                "ch doctor",
                "The readiness check reports at least one FAIL; run it for the exact reason.",
                "read",
            )
        )
    if observe.get("status") == "ATTENTION":
        actions.append(
            _action(
                "observe",
                "Inspect the risk classification",
                "ch observe --repo .",
                "No policy/profile was discovered, so this tree could not be fully classified.",
                "read",
            )
        )
    if not actions:
        actions.append(
            _action(
                "plan",
                "Review the onboarding plan",
                "ch onboard",
                "Nothing is blocked locally; review the remaining offline steps.",
                "read",
            )
        )
    seen: set[str] = set()
    unique: list[dict[str, str]] = []
    for action in actions:
        if action["command"] in seen:
            continue
        seen.add(action["command"])
        unique.append(action)
    return unique[:5]


def build_status(context: UiContext) -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    onboard = _safe("onboard", lambda: build_onboard(context), errors, context.root)
    doctor = _safe("doctor", lambda: build_doctor(context), errors, context.root)
    observe = _safe("observe", lambda: build_observe(context), errors, context.root)
    config = build_config(context)
    notes: list[str] = list(context.warnings)
    if isinstance(onboard.get("next"), list):
        notes.extend(str(item) for item in onboard["next"])
    if isinstance(onboard.get("errors"), list):
        notes.extend(str(item) for item in onboard["errors"])
    notes = [_redact(note, context.root) for note in notes]
    return {
        "schema": STATUS_SCHEMA,
        "generated_at": _now(),
        "repo": context.repo,
        "root": context.root.name or "repo",
        "tier": _tier(context, onboard),
        "mode": config.get("mode"),
        "autonomy": config.get("autonomy"),
        "layout": config.get("layout"),
        "read_only": context.read_only,
        "network": context.network,
        "config": config,
        "onboard": onboard,
        "doctor": doctor,
        "observe": observe,
        "next": _next_actions(context, onboard, doctor, observe),
        "notes": list(dict.fromkeys(note for note in notes if note)),
        "errors": errors,
    }


def _read_text_limited(path: Path, max_bytes: int = 2_000_000) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _read_bytes_limited(path: Path, max_bytes: int = 1_000_000) -> bytes | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > max_bytes:
            return None
        return path.read_bytes()
    except OSError:
        return None


def _file_digest(path: Path) -> str | None:
    payload = _read_bytes_limited(path)
    if payload is None:
        return None
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _has_placeholders(value: Any) -> bool:
    if isinstance(value, str):
        return "REPLACE_WITH" in value
    if isinstance(value, list):
        return any(_has_placeholders(item) for item in value)
    if isinstance(value, dict):
        return any(_has_placeholders(item) for item in value.values())
    return False


def _parse_apps(path: Path) -> list[dict[str, Any]]:
    """Read the public fields of root/apps.yaml without a YAML dependency."""

    text = _read_text_limited(path)
    if text is None:
        return []
    lines = text.splitlines()
    apps: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in lines:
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
            if key in {"app_id", "installation_id"} and value.isdigit():
                current[key] = int(value)
            else:
                current[key] = value
    if current is not None:
        apps.append(current)
    return apps


def _policy_document(root: Path) -> tuple[str | None, dict[str, Any] | None]:
    for name in ("lightweight-policy.json", "trust-policy.json"):
        path = root / "root" / name
        if not path.is_file():
            continue
        text = _read_text_limited(path)
        if text is None:
            return f"root/{name}", None
        try:
            document = json.loads(text)
        except json.JSONDecodeError:
            return f"root/{name}", None
        if isinstance(document, dict):
            return f"root/{name}", document
    return None, None


def build_workspace_summary(workspace: workspace_module.Workspace) -> dict[str, Any]:
    summaries: list[dict[str, Any]] = []
    for entry in workspace.entries():
        try:
            summaries.append(build_repo_summary(entry))
        except Exception as exc:  # noqa: BLE001 - one broken link must not hide the rest
            summaries.append(
                {
                    "schema": "change-harness/repo-summary/v0.1",
                    "repo": entry.to_document(redact_path=True),
                    "error": _redact(exc, Path(entry.path)),
                }
            )
    return {
        "schema": "change-harness/workspace-view/v0.1",
        "workspace": workspace.summary(),
        "repos": summaries,
        "repository_read_only": True,
        "workspace_registry_writable": True,
        "network": False,
        "generated_at": _now(),
    }


def _local_setup_ready(context: UiContext) -> bool:
    policy_path, policy = _policy_document(context.root)
    if context.config is None or policy is None:
        return False
    apps = _parse_apps(context.root / "root" / "apps.yaml")
    valid = [app for app in apps if app.get("app_id") and app.get("installation_id")]
    return len(valid) >= 2


def build_repo_summary(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    root = Path(entry.path)
    if not root.is_dir():
        return {
            "schema": "change-harness/repo-summary/v0.1",
            "repo": entry.to_document(redact_path=True),
            "tier": "unknown",
            "mode": None,
            "autonomy": None,
            "layout": None,
            "setup_state": "missing",
            "has_config": False,
            "has_root_policy": False,
            "checkout_missing": True,
            "protection_state": "attention",
            "protection_display": "attention",
            "protection_reason": "本地检出缺失或不可读",
            "last_checked": None,
            "warnings": ["本地检出缺失或不可读"],
        }
    context = build_context(root, entry.full_name)
    snapshot = protection_module.read_snapshot(
        protection_module.repo_key(root, entry.full_name)
    )
    protection_state = protection_module.state_for(
        context.config is not None, snapshot, setup_ready=_local_setup_ready(context)
    )
    self_hosted = (root / "root" / "self-hosted.json").is_file()
    if self_hosted:
        protection_state = {
            "state": "self-hosted",
            "display_state": "self-hosted",
            "reason": "this is a deployment instance, not a consumer repository",
        }
    policy_name, policy = _policy_document(root)
    has_policy = policy is not None
    if self_hosted:
        tier = "self-hosted"
    elif context.config is None:
        tier = "observe"
    elif context.config.mode == "enforce":
        tier = "enforce"
    else:
        tier = "shadow"
    if self_hosted:
        setup_state = "self-hosted"
    elif context.config is None:
        setup_state = "new"
    elif not has_policy:
        setup_state = "partial"
    else:
        setup_state = "configured"
    warnings = [_redact(warning, root) for warning in context.warnings]
    if policy is not None and _has_placeholders(policy):
        warnings.append(f"{policy_name} still contains REPLACE_WITH placeholders")
    return {
        "schema": "change-harness/repo-summary/v0.1",
        "repo": entry.to_document(redact_path=True),
        "tier": tier,
        "mode": context.config.mode if context.config is not None else None,
        "autonomy": context.config.autonomy if context.config is not None else None,
        "layout": context.config.layout if context.config is not None else None,
        "setup_state": setup_state,
        "has_config": context.config is not None,
        "has_root_policy": has_policy,
        "protection_state": protection_state["state"],
        "protection_display": protection_state["display_state"],
        "protection_reason": protection_state["reason"],
        "last_checked": (snapshot or {}).get("checked_at"),
        "warnings": warnings,
    }


def build_trust(context: UiContext) -> dict[str, Any]:
    root = context.root
    apps = _parse_apps(root / "root" / "apps.yaml")
    items: list[dict[str, Any]] = []
    for app in apps:
        items.append(
            {
                "id": f"app:{app.get('role') or app.get('slug') or 'unknown'}",
                "kind": "app",
                "name": str(app.get("slug") or app.get("role") or "app"),
                "status": "present",
                "app_id": app.get("app_id"),
                "installation_id": app.get("installation_id"),
                "role": app.get("role"),
                "key_rotated_at": app.get("key_rotated_at"),
                "source": "root/apps.yaml",
                "note": "present in the root inventory; remote verification is skipped",
            }
        )
    if not apps:
        items.append(
            {
                "id": "app:inventory",
                "kind": "app",
                "name": "GitHub Apps",
                "status": "absent",
                "source": "root/apps.yaml",
                "note": "no root/apps.yaml; create the adjudicator and merger apps",
            }
        )
    policy_name, policy = _policy_document(root)
    if policy is None:
        items.append(
            {
                "id": "root:policy",
                "kind": "root",
                "name": "root policy",
                "status": "absent",
                "source": "root/",
                "note": "no lightweight-policy.json or trust-policy.json",
            }
        )
    else:
        placeholder = _has_placeholders(policy)
        items.append(
            {
                "id": "root:policy",
                "kind": "root",
                "name": policy_name,
                "status": "invalid" if placeholder else "present",
                "fingerprint": policy.get("root_fingerprint"),
                "epoch": policy.get("epoch"),
                "valid_until": policy.get("valid_until"),
                "source": policy_name,
                "note": (
                    "REPLACE_WITH placeholders remain; the policy is not usable"
                    if placeholder
                    else "public policy metadata; signatures are not verified here"
                ),
            }
        )
    for name in (
        "trusted-evidence.pub",
        "trusted-permit.pub",
        "trustees.public.pem",
    ):
        path = root / "root" / name
        digest = _file_digest(path)
        items.append(
            {
                "id": f"key:{name}",
                "kind": "public-key",
                "name": name,
                "status": "present" if digest else "absent",
                "fingerprint": digest,
                "source": f"root/{name}",
                "note": "file digest, not a key fingerprint",
            }
        )
    items.append(
        {
            "id": "environment:secrets",
            "kind": "environment",
            "name": "admission environment secrets",
            "status": "unknown",
            "source": "GitHub environment",
            "note": "name/value verification requires ch doctor with a read-only token; this console never reads one",
        }
    )
    revocations: dict[str, Any] = {}
    revocations_path = root / "root" / "revocations.json"
    if revocations_path.is_file():
        try:
            document = json.loads(revocations_path.read_text(encoding="utf-8"))
            if isinstance(document, dict):
                revoked = document.get("revoked")
                revocations = {
                    "epoch": document.get("epoch"),
                    "revoked_count": len(revoked) if isinstance(revoked, list) else None,
                    "source": "root/revocations.json",
                }
        except (OSError, json.JSONDecodeError):
            revocations = {"error": "root/revocations.json is unreadable"}
    policy_summary = None
    if policy is not None:
        policy_summary = {
            "name": policy_name,
            "schema": policy.get("schema"),
            "epoch": policy.get("epoch"),
            "root_fingerprint": policy.get("root_fingerprint"),
            "valid_from": policy.get("valid_from"),
            "valid_until": policy.get("valid_until"),
            "apps": policy.get("apps"),
            "evidence_digest": (policy.get("evidence") or {}).get("digest")
            if isinstance(policy.get("evidence"), dict)
            else None,
            "permit_digest": (policy.get("permit") or {}).get("digest")
            if isinstance(policy.get("permit"), dict)
            else None,
            "placeholders": _has_placeholders(policy),
        }
    return {
        "schema": "change-harness/trust/v0.1",
        "items": items,
        "apps": apps,
        "policy": policy_summary,
        "revocations": revocations,
        "coverage": {
            "local_metadata": True,
            "remote_github": False,
            "note": "Remote App and environment-secret verification is skipped; the console never reads a token.",
        },
        "read_only": True,
        "generated_at": _now(),
    }


def _ledger_text(root: Path) -> tuple[str | None, str | None]:
    """Prefer the ledger branch; fall back to a bounded working-tree copy."""

    try:
        size = subprocess.run(
            ["git", "-C", str(root), "cat-file", "-s", "ledger:ledger/events.jsonl"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if size.returncode == 0:
            if int(size.stdout.strip() or "0") > 2_000_000:
                return None, "ledger branch (too large)"
            completed = subprocess.run(
                ["git", "-C", str(root), "show", "ledger:ledger/events.jsonl"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if completed.returncode == 0:
                return completed.stdout, "ledger branch"
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    for relative in ("ledger/events.jsonl", "events.jsonl"):
        text = _read_text_limited(root / relative)
        if text is not None:
            return text, relative
    return None, None


_LEDGER_FIELDS = (
    "schema",
    "seq",
    "prev",
    "type",
    "repo",
    "pr",
    "permit_id",
    "base_sha",
    "head_sha",
    "result_tree_sha",
    "merge_commit_sha",
    "report_digest",
    "evidence_bundle_digest",
    "at",
)


def _ledger_all(root: Path) -> tuple[list[dict[str, Any]], str | None, int, str | None]:
    text, source = _ledger_text(root)
    if text is None:
        return [], source, 0, "No readable ledger branch or bounded local ledger."
    events: list[dict[str, Any]] = []
    parse_errors = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            document = json.loads(line)
        except json.JSONDecodeError:
            parse_errors += 1
            continue
        if not isinstance(document, dict):
            parse_errors += 1
            continue
        events.append({key: document.get(key) for key in _LEDGER_FIELDS if key in document})
    return events, source, parse_errors, None


def _ledger_events(root: Path) -> dict[str, Any]:
    events, source, parse_errors, empty_reason = _ledger_all(root)
    total = len(events)
    return {
        "schema": "change-harness/admissions/v0.1",
        "events": events[-50:],
        "total": total,
        "source": source,
        "parse_errors": parse_errors,
        "empty_reason": empty_reason or (None if events else "The ledger contains no events yet."),
        "verified": False,
        "verification": {
            "hash_chain": "not_checked",
            "signatures": "not_checked",
            "note": "Read-only view; a local agent can modify a working-tree ledger.",
        },
        "coverage": {"local_ledger": source is not None, "remote_github": False},
        "read_only": True,
        "generated_at": _now(),
    }


def build_admissions(context: UiContext) -> dict[str, Any]:
    return _ledger_events(context.root)


def build_admission(context: UiContext, seq: str) -> dict[str, Any] | None:
    events, source, _parse_errors, _empty = _ledger_all(context.root)
    for event in events:
        if str(event.get("seq")) == str(seq):
            return {
                "schema": "change-harness/admission/v0.1",
                "event": event,
                "source": source,
                "verified": False,
                "read_only": True,
            }
    return None


def build_ci_guidance(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    """Read-only CI guidance derived from the selected repository only."""

    root = Path(entry.path)
    try:
        context = build_context(root, entry.full_name)
        return ci_guidance_module.build_ci_guidance(context, entry)
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.ci_guidance.failed", _redact(exc, root))


def build_repo_home(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    context = build_context(Path(entry.path), entry.full_name)
    return {
        "schema": "change-harness/repo-home/v0.1",
        "repo": entry.to_document(redact_path=True),
        "status": build_status(context),
        "trust": build_trust(context),
        "admissions": build_admissions(context),
        "read_only": True,
        "network": False,
        "generated_at": _now(),
    }


def _protection_context(entry: workspace_module.RepoEntry) -> tuple[UiContext, dict[str, Any]]:
    context = build_context(Path(entry.path), entry.full_name)
    repo_key = protection_module.repo_key(Path(entry.path), entry.full_name)
    snapshot = protection_module.read_snapshot(repo_key)
    state = protection_module.state_for(
        context.config is not None, snapshot, setup_ready=_local_setup_ready(context)
    )
    if (Path(entry.path) / "root" / "self-hosted.json").is_file():
        state = {
            "state": "self-hosted",
            "display_state": "self-hosted",
            "reason": "this is a deployment instance, not a consumer repository",
            "snapshot": snapshot,
            "checks": {},
            "fresh": False,
        }
    return context, {
        "schema": "change-harness/protection/v0.1",
        "state": state["state"],
        "display_state": state["display_state"],
        "reason": state["reason"],
        "fresh": state["fresh"],
        "snapshot": snapshot,
        "checks": state["checks"],
        "read_only": True,
        "refresh_command": "ch protection refresh",
    }


def _check_status(checks: Mapping[str, Any], name: str) -> str:
    item = checks.get(name)
    if not isinstance(item, Mapping):
        return "skip"
    status = str(item.get("status") or "skip")
    return status if status in {"pass", "fail", "skip"} else "skip"


def _overview_action(state: str) -> dict[str, str]:
    if state == "self-hosted":
        return {"label": "查看帮助", "target": "help", "kind": "navigate"}
    if state == protection_module.STATE_UNCONFIGURED:
        return {"label": "开始接入", "target": "setup", "kind": "navigate"}
    if state == protection_module.STATE_PROTECTED:
        return {"label": "查看保护详情", "target": "evidence", "kind": "navigate"}
    if state == protection_module.STATE_ATTENTION:
        return {"label": "修复问题", "target": "setup", "kind": "navigate"}
    if state == protection_module.STATE_PENDING_VERIFICATION:
        return {"label": "运行保护检查", "target": "setup", "kind": "navigate"}
    return {"label": "继续接入", "target": "setup", "kind": "navigate"}


def _phase_task(
    identifier: str,
    title: str,
    why: str,
    status: str,
    action: dict[str, Any],
    *,
    detail: str = "",
) -> dict[str, Any]:
    return {
        "id": identifier,
        "title": title,
        "why": why,
        "status": status,
        "action": action,
        "detail": detail,
    }


def _phase(identifier: str, title: str, tasks: list[dict[str, Any]]) -> dict[str, Any]:
    statuses = [task["status"] for task in tasks]
    if statuses and all(status == "done" for status in statuses):
        status = "done"
    elif any(status == "blocked" for status in statuses):
        status = "blocked"
    elif any(status in {"todo", "needs_operator", "doing"} for status in statuses):
        status = "doing"
    else:
        status = "todo"
    current = next((task for task in tasks if task["status"] != "done"), None)
    return {
        "id": identifier,
        "title": title,
        "status": status,
        "tasks": tasks,
        "current_task": current["id"] if current else None,
    }


def build_protection(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    _context, document = _protection_context(entry)
    return document


def build_overview(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    context, protection = _protection_context(entry)
    snapshot = protection.get("snapshot") or {}
    checks = protection.get("checks", {})
    state = protection["state"]
    display_state = protection.get("display_state") or state
    if (context.root / "root" / "self-hosted.json").is_file():
        state = "self-hosted"
        display_state = "self-hosted"
    status = build_status(context)
    state_line = {
        protection_module.STATE_UNCONFIGURED: "这个仓库还没有接入 Change Harness。先进入影子模式，不会阻止合并。",
        protection_module.STATE_IN_PROGRESS: "接入还没有完成；完成下面的步骤后才会显示“已受保护”。",
        protection_module.STATE_ATTENTION: f"当前保护未通过：{protection['reason']}。",
        protection_module.STATE_PROTECTED: "合并由 Change Harness 准入；保护快照仍然有效。",
        protection_module.STATE_PENDING_VERIFICATION: "本地配置和身份已存在；运行保护检查后才会显示“已受保护”。",
        "self-hosted": "这是 Change Harness 的部署实例，不执行消费者接入；请只读查看或使用维护者命令。",
    }.get(display_state, "保护状态未知。")

    canary_status = "pass"
    for name in ("canary_positive", "canary_negative"):
        value = _check_status(checks, name)
        if value == "fail":
            canary_status = "fail"
        elif value != "pass" and canary_status != "fail":
            canary_status = "skip"

    basis = [
        {
            "id": "canary",
            "label": "最近 canary",
            "status": canary_status,
            "detail": "正/反 canary 均通过" if canary_status == "pass" else "canary 尚未全部通过",
            "observed_at": snapshot.get("checked_at"),
        },
        {
            "id": "required_check",
            "label": "required check",
            "status": _check_status(checks, "rules"),
            "detail": (checks.get("rules") or {}).get("detail", "尚未验证"),
            "observed_at": snapshot.get("checked_at"),
        },
        {
            "id": "root",
            "label": "Root / 信任",
            "status": _check_status(checks, "root"),
            "detail": (checks.get("root") or {}).get("detail", "尚未验证"),
            "observed_at": snapshot.get("checked_at"),
        },
    ]

    if state == protection_module.STATE_PROTECTED:
        steps = [
            {"title": "保护快照有效", "detail": "最近一次验证全部通过，且尚未过期。"},
            {"title": "裁决可查", "detail": "在“证据”中查看最近决定、许可和账本。"},
            {"title": "定期重新验证", "detail": "快照过期后状态会降级，需要重新运行保护检查。"},
        ]
    else:
        steps = [
            {"title": "完成准备", "detail": "确认配置和验证命令，生成接入配置。"},
            {"title": "完成身份与根信任", "detail": "安装 App、创建环境与密钥，并完成 root 签名。"},
            {"title": "完成验证", "detail": "启用 required check，跑正/反 canary，生成保护快照。"},
        ]

    return {
        "schema": "change-harness/overview/v0.1",
        "repo": entry.to_document(redact_path=True),
        "state": state,
        "display_state": display_state,
        "state_line": state_line,
        "primary_action": _overview_action(display_state),
        "steps": steps,
        "basis": basis,
        "last_checked": snapshot.get("checked_at"),
        "protection": protection,
        "status": {
            "tier": status.get("tier"),
            "mode": status.get("mode"),
            "observe_status": (status.get("observe") or {}).get("status"),
        },
        "read_only": True,
        "generated_at": _now(),
    }


REVIEWER_SEAT_TITLES = {
    "primary_reviewer": "主 reviewer",
    "adversarial_reviewer": "对抗 reviewer",
    "contracts_reviewer": "契约 reviewer",
}


def _reviewer_summary(context: UiContext) -> dict[str, Any]:
    """Return reviewer seat state without keys, tokens, or private material."""

    try:
        status = reviewer_onboarding.reviewer_status(context.root)
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        return {
            "schema": "change-harness/ui-reviewers/v0.1",
            "error": _redact(exc, context.root),
            "seats": [],
        }
    plan_path = context.root / reviewer_onboarding.PLAN_RELATIVE
    try:
        plan_display = plan_path.relative_to(context.root).as_posix()
    except ValueError:
        plan_display = plan_path.name
    plan_seats: dict[str, dict[str, str]] = {}
    plan_error: str | None = None
    if plan_path.is_file() and not plan_path.is_symlink():
        try:
            plan_document = json.loads(plan_path.read_text(encoding="utf-8-sig"))
            if (
                isinstance(plan_document, dict)
                and plan_document.get("schema") == reviewer_onboarding.PLAN_SCHEMA
                and isinstance(plan_document.get("seats"), list)
            ):
                for item in plan_document["seats"]:
                    if not isinstance(item, dict):
                        continue
                    seat = item.get("seat")
                    if not isinstance(seat, str):
                        continue
                    plan_seats[seat] = {
                        "owner": str(item.get("owner") or ""),
                        "execution": str(item.get("execution") or ""),
                        "signing": str(item.get("signing") or ""),
                    }
        except (OSError, ValueError):
            plan_error = "reviewer plan is not valid JSON; ignored"
    seats = []
    for row in status.get("seats", []):
        plan_row = plan_seats.get(str(row.get("seat")), {})
        seats.append(
            {
                "seat": row.get("seat"),
                "agent": row.get("agent"),
                "principal": row.get("principal"),
                "state": row.get("state"),
                "next_action": row.get("next_action"),
                "key_present": bool(row.get("key_path")),
                "execution": plan_row.get("execution"),
                "signing": plan_row.get("signing"),
                "owner": plan_row.get("owner"),
                "errors": [_redact(item, context.root) for item in (row.get("errors") or [])],
            }
        )
    return {
        "schema": "change-harness/ui-reviewers/v0.1",
        "overall_state": status.get("overall_state"),
        "ready": bool(status.get("ready")),
        "valid": bool(status.get("valid")),
        "plan_present": plan_path.is_file(),
        "plan_path": plan_display,
        "plan_error": plan_error,
        "state_path": status.get("state_path"),
        "seats": seats,
        "error": None,
    }


def _reviewer_task(row: Mapping[str, Any]) -> dict[str, Any]:
    state = str(row.get("state") or "identity_pending")
    seat = str(row.get("seat") or "reviewer")
    if state == "ready":
        status = "done"
        action = {"kind": "none", "label": "已完成"}
    elif state in {"blocked", "test_failed", "canary_failed"}:
        status = "blocked"
        action = {
            "kind": "terminal",
            "label": "复制检查命令",
            "command": f"ch reviewer test --seat {seat}",
        }
    else:
        status = "needs_operator"
        command = row.get("next_action") or "ch reviewer status"
        action = (
            {
                "kind": "docs",
                "label": "打开 reviewer 文档",
                "docs": "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/r1/reviewer-runner.md",
            }
            if state == "identity_pending"
            else {"kind": "terminal", "label": "复制命令", "command": str(command)}
        )
    detail = f"{state}"
    errors = row.get("errors") or []
    if errors:
        detail += "：" + "; ".join(str(item) for item in errors)
    return _phase_task(
        f"reviewer_{seat}",
        REVIEWER_SEAT_TITLES.get(seat, seat),
        "每个 seat 需要独立公钥、签名 attestation 和测试通过；页面不接收私钥。",
        status,
        action,
        detail=detail,
    )


class SetupActionError(ValueError):
    """A safe, browser-facing setup action failure."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        written: tuple[str, ...] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.written = tuple(written or ())
        self.partial_write = written is not None


def _setup_plan_defaults(context: UiContext) -> dict[str, Any]:
    owner = context.repo.split("/", 1)[0] if "/" in context.repo else context.repo
    config = context.config
    checks = list(config.required_checks) if config is not None else []
    for check in ("change-harness/verdict", "change-harness/root-approval"):
        if check not in checks:
            checks.append(check)
    if "base-ref" not in checks:
        checks.insert(0, "base-ref")
    seats = [
        {"seat": "primary_reviewer", "owner": owner},
        {"seat": "adversarial_reviewer", "owner": owner},
        {"seat": "contracts_reviewer", "owner": owner},
    ]
    if config is not None:
        by_seat = {item.seat: item for item in config.reviewers if item.seat}
        for seat in seats:
            configured = by_seat.get(seat["seat"])
            if configured is None:
                continue
            seat.update(
                {
                    "principal": configured.principal or "",
                    "vendor": configured.vendor or "",
                    "model_family": configured.model_family or "",
                    "framework": configured.framework or "",
                    "context": configured.context or "",
                }
            )
    return {
        "schema": PLAN_SCHEMA,
        "repo": context.repo,
        "root_principal": f"human:{owner}",
        "harness_sha": "",
        "branch": detection_module.protected_branch(context),
        "profile": config.profile if config is not None else "consumer-r2",
        "base_ref_check": "base-ref",
        "required_checks": checks,
        "test_command": "python -m pytest",
        "reviewers": seats,
    }


def _setup_plan(context: UiContext, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise SetupActionError("ui.setup.plan_required", "setup plan must be an object")
    plan = dict(raw)
    plan["schema"] = PLAN_SCHEMA
    plan["repo"] = context.repo
    branch = plan.get("branch")
    if isinstance(branch, str) and not branch.strip():
        branch = None
    try:
        plan["branch"] = _core.branch_name(
            branch, default=detection_module.protected_branch(context)
        )
    except _core.SetupError as exc:
        raise SetupActionError(
            "ui.setup.invalid_branch", PROTECTED_BRANCH_ERROR
        ) from exc
    return plan


def _setup_is_consumer(context: UiContext) -> bool:
    return not (context.root / "root" / "self-hosted.json").is_file()


def _require_consumer_setup(context: UiContext) -> None:
    if not _setup_is_consumer(context):
        raise SetupActionError(
            "ui.setup.unavailable",
            "setup is available only for consumer repositories; "
            "this deployment instance is read-only",
        )


def setup_preview_plan(plan: Mapping[str, Any], *, force: bool) -> PreviewPlan:
    payload = json.dumps(
        {"plan": plan, "force": bool(force)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return PreviewPlan((), _digest_bytes(payload))


def preview_setup_action(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    raw_plan: Any,
    *,
    force: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    _require_consumer_setup(context)
    plan = _setup_plan(context, raw_plan)
    try:
        plan = normalize_setup_plan(plan)
        result = build_setup_bundle(plan, root=context.root, write=False)
    except SetupError as exc:
        raise SetupActionError("ui.setup.invalid", safe_setup_error(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise SetupActionError("ui.setup.invalid", safe_setup_error(exc)) from exc
    document = _setup_action_document(entry, plan, result, preview=True, force=force)
    return document, plan


def write_setup_action(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    raw_plan: Any,
    *,
    force: bool,
) -> dict[str, Any]:
    _require_consumer_setup(context)
    plan = _setup_plan(context, raw_plan)
    try:
        plan = normalize_setup_plan(plan)
        result = build_setup_bundle(
            plan, root=context.root, write=True, force=force
        )
    except PartialWriteError as exc:
        raise SetupActionError(
            "ui.setup.partial",
            safe_setup_error(exc),
            written=exc.written,
        ) from exc
    except SetupError as exc:
        raise SetupActionError("ui.setup.failed", safe_setup_error(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise SetupActionError("ui.setup.failed", safe_setup_error(exc)) from exc
    return _setup_action_document(entry, plan, result, preview=False, force=force)


def _setup_action_document(
    entry: workspace_module.RepoEntry,
    plan: Mapping[str, Any],
    result: Mapping[str, Any],
    *,
    preview: bool,
    force: bool,
) -> dict[str, Any]:
    files = list(result.get("files") or [])
    document = {
        "schema": "change-harness/ui-setup-action/v0.1",
        "repo": entry.to_document(redact_path=True, include_remote=False),
        "preview": preview,
        "writes_repository": not preview,
        "force": force,
        "would_write": files if preview else [],
        "written": [] if preview else files,
        "plan": _redact_tree(plan, Path(entry.path)),
        "policy": _redact_tree(result.get("policy", {}), Path(entry.path)),
        "reviewers": _redact_tree(result.get("reviewers", {}), Path(entry.path)),
        "external_actions": list(result.get("external_actions") or []),
    }
    return document


def build_setup(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    context, protection = _protection_context(entry)
    checks = protection.get("checks", {})
    onboard_document = build_onboard(context)
    would_write = list(onboard_document.get("would_write") or [])
    apps_count = len(_parse_apps(context.root / "root" / "apps.yaml"))
    setup_ready = _local_setup_ready(context)
    profile_path = _profile_path(context)
    try:
        profile_display = profile_path.relative_to(context.root).as_posix()
    except ValueError:
        profile_display = profile_path.name
    policy_exists = (context.root / "root" / "lightweight-policy.json").is_file() or (
        context.root / "root" / "trust-policy.json"
    ).is_file()

    def check_task(
        identifier: str,
        title: str,
        why: str,
        check_id: str,
        *,
        command: str | None = None,
        docs: str | None = None,
        local_present: bool = False,
    ) -> dict[str, Any]:
        status = _check_status(checks, check_id)
        task_status = "done" if status == "pass" else "blocked" if status == "fail" else "needs_operator"
        if status == "pass":
            action = {"kind": "none", "label": "已完成"}
        elif status == "skip" and local_present:
            action = {
                "kind": "terminal",
                "label": "运行保护检查",
                "command": "ch protection refresh",
            }
        elif docs:
            action = {"kind": "docs", "label": "打开文档", "docs": docs}
        elif command:
            action = {"kind": "terminal", "label": "复制命令", "command": command}
        else:
            action = {"kind": "terminal", "label": "复制检查命令", "command": "ch protection refresh"}
        detail = (checks.get(check_id) or {}).get("detail", "")
        if not detail and local_present:
            detail = (
                "本地配置存在，但远程环境尚未在保护快照中验证。"
                if check_id == "environment"
                else "本地文件已存在，但尚未在保护快照中验证。"
            )
        return _phase_task(identifier, title, why, task_status, action, detail=detail)

    prepare_tasks = [
        _phase_task(
            "detect",
            "检测仓库",
            "确认当前目录、分支、已有配置和模式。",
            "done" if context.config is not None else "doing",
            {"kind": "none", "label": "已完成" if context.config is not None else "等待配置"},
            detail="已发现 change-harness.yaml" if context.config is not None else "还没有配置",
        ),
        _phase_task(
            "profile",
            "确认验证命令",
            "确认 static/tests 命令和风险映射；不确认就不写入。",
            "done" if profile_path.is_file() else "doing",
            {"kind": "none", "label": "随接入配置自动生成" if not profile_path.is_file() else "已完成"},
            detail=profile_display,
        ),
        _phase_task(
            "scaffold",
            "生成接入配置",
            "生成项目接入、验证、策略和角色模板配置；不创建 App、密钥或 root。",
            "done" if not would_write else "doing",
            {"kind": "local", "label": "预览并生成", "action": "scaffold"},
            detail=f"{len(would_write)} 个配置文件待生成",
        ),
    ]

    identity_tasks = [
        check_task(
            "apps",
            "安装两个 App",
            "adjudicator 不写内容，merger 不写裁决；需要两次安装。",
            "apps",
            docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/github-app-setup.md",
            local_present=apps_count >= 2,
        ),
        check_task(
            "environment",
            "创建 admission 环境与密钥",
            "环境限制保护分支，且管理员不能绕过；密钥值只在终端处理。",
            "environment",
            docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/bootstrap.md",
            local_present=setup_ready,
        ),
    ]
    reviewers = _reviewer_summary(context)
    if reviewers.get("error"):
        identity_tasks.append(
            _phase_task(
                "reviewer_status",
                "Reviewer 状态",
                "读取 reviewer roster/default 或测试状态失败。",
                "blocked",
                {"kind": "terminal", "label": "复制检查命令", "command": "ch reviewer status --json"},
                detail=str(reviewers["error"]),
            )
        )
    else:
        identity_tasks.extend(_reviewer_task(row) for row in reviewers.get("seats", []))
    if apps_count < 2:
        identity_tasks[0]["detail"] = f"当前只有 {apps_count}/2 个 App；按文档创建并安装后重新检查。"
        identity_tasks[0]["action"] = {
            "kind": "docs",
            "label": "打开 App 设置文档",
            "docs": "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/github-app-setup.md",
        }

    root_tasks = [
        check_task(
            "root",
            "完成 root 签名与验证",
            "root 私钥只在离线 ceremony 中使用；UI 只读验证结果。",
            "root",
            docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/consumer-root.md",
            local_present=policy_exists,
        ),
    ]
    verify_tasks = [
        check_task(
            "rules",
            "启用 required check",
            "ruleset 必须要求 change-harness/verdict，且不能破坏已有保护。",
            "rules",
            command="ch consumer-apply apply",
        ),
        check_task(
            "canary_positive",
            "正 canary 合并",
            "docs-only PR 必须由 merger 合并并写入 ledger。",
            "canary_positive",
            docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/pilot.md",
        ),
        check_task(
            "canary_negative",
            "反 canary 拒绝",
            "C0 路径必须被拒绝；只有正例不算验证。",
            "canary_negative",
            docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/pilot.md",
        ),
        _phase_task(
            "refresh",
            "生成保护快照",
            "运行保护检查，写入带时间和 digest 的本地快照；UI 只读。",
            "done" if protection.get("fresh") and protection["state"] == protection_module.STATE_PROTECTED else "needs_operator",
            {
                "kind": "terminal",
                "label": "复制检查命令",
                "command": "ch protection refresh",
            },
            detail="快照缺失或过期时不会显示“已受保护”。",
        ),
    ]

    phases = [
        _phase("prepare", "准备", prepare_tasks),
        _phase("identity", "身份与访问", identity_tasks),
        _phase("root", "Root 与密钥", root_tasks),
        _phase("verify", "验证", verify_tasks),
    ]
    current = next((phase for phase in phases if phase["status"] != "done"), None)
    if current is not None:
        current_index = phases.index(current)
        for index, phase in enumerate(phases):
            if index > current_index and phase["status"] == "doing":
                phase["status"] = "todo"
        current = phases[current_index]
    if setup_ready and protection.get("display_state") == protection_module.STATE_PENDING_VERIFICATION:
        for phase in phases[:3]:
            if phase["status"] not in {"done", "blocked"}:
                phase["status"] = "pending_verification"
        current = phases[3]
        current["status"] = "doing"
    classification = onboard_document.get("classification", "unknown")
    setup_allowed = (
        classification != "self-hosted"
        and not onboard_document.get("refused")
        and _setup_is_consumer(context)
    )
    return {
        "schema": "change-harness/setup/v0.1",
        "repo": entry.to_document(redact_path=True),
        "classification": classification,
        "phases": phases,
        "current_phase": current["id"] if current else None,
        "current_task": current["current_task"] if current else None,
        "reconcile": {
            "reuse": [
                label
                for label, present in (
                    ("change-harness.yaml", context.config is not None),
                    (profile_display, profile_path.is_file()),
                    ("Root 策略", policy_exists),
                    ("App 清单", apps_count >= 2),
                )
                if present
            ],
            "repair": [warning for warning in onboard_document.get("open", [])],
            "manual": [],
        },
        "would_write": would_write,
        "reviewers": reviewers,
        "protection": protection,
        "refresh_command": "ch protection refresh",
        "safe_actions": ["scaffold", "setup"] if setup_allowed else [],
        "plan_defaults": _setup_plan_defaults(context),
        "read_only": True,
        "generated_at": _now(),
    }


def build_evidence(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    context, protection = _protection_context(entry)
    status = build_status(context)
    trust = build_trust(context)
    admissions = build_admissions(context)
    doctor = status.get("doctor") or {}
    trust_items = list(trust.get("items") or [])
    present = sum(1 for item in trust_items if item.get("status") in {"present", "verified"})
    last_event = (admissions.get("events") or [None])[-1]
    return {
        "schema": "change-harness/evidence/v0.1",
        "repo": entry.to_document(redact_path=True),
        "summary": [
            {
                "id": "admissions",
                "label": "裁决",
                "status": "pass" if admissions.get("verified") else "skip",
                "detail": f"{admissions.get('total', 0)} 条账本事件；尚未在界面内验证",
                "observed_at": (last_event or {}).get("at"),
                "target": "admissions",
            },
            {
                "id": "readiness",
                "label": "就绪",
                "status": "pass" if doctor.get("remote_status") == "PASS" else "attention",
                "detail": (
                    "本地："
                    + {"PASS": "通过", "WARN": "警告", "FAIL": "失败", "SKIP": "未运行"}.get(
                        str(doctor.get("local_status", "SKIP")), "未知"
                    )
                    + " / 远程："
                    + {"PASS": "通过", "WARN": "警告", "FAIL": "失败", "SKIP": "未运行"}.get(
                        str(doctor.get("remote_status", "SKIP")), "未知"
                    )
                ),
                "observed_at": doctor.get("generated_at"),
                "target": "readiness",
            },
            {
                "id": "trust",
                "label": "信任",
                "status": "pass" if present and protection["state"] == protection_module.STATE_PROTECTED else "attention",
                "detail": f"{present}/{len(trust_items)} 项凭据元数据存在",
                "observed_at": (protection.get("snapshot") or {}).get("checked_at"),
                "target": "trust",
            },
        ],
        "protection": protection,
        "admissions": admissions,
        "readiness": doctor,
        "trust": trust,
        "read_only": True,
        "generated_at": _now(),
    }


def _workflow_display(path_value: str, root: Path) -> str:
    """Render a workflow path relative to the checkout, never absolute."""

    candidate = Path(path_value)
    if not candidate.is_absolute():
        return candidate.as_posix()
    try:
        return candidate.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        return candidate.name


def _base_check_name(name: str) -> str:
    """Strip GitHub's matrix suffix: ``quality (3.12)`` -> ``quality``."""

    return name.split(" (", 1)[0].strip()


def build_r3(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    """Offline R3 readiness for one repository; never claims R3 is live."""

    root = Path(entry.path)
    try:
        document = r3_module.preflight(root, entry.full_name)
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.r3.failed", _redact(exc, root))
    document = dict(document)
    checks: list[dict[str, Any]] = []
    for item in document.get("checks", []):
        check = dict(item)
        check["detail"] = _redact(check.get("detail", ""), root)
        check["fix"] = _redact(check.get("fix", ""), root)
        checks.append(check)
    document["checks"] = checks
    document["blockers"] = [
        check for check in checks if check.get("status") != "pass"
    ]
    document["repo"] = entry.full_name
    document["root"] = root.name or "repo"
    document["read_only"] = True
    document["network"] = False
    document["live"] = False
    document["generated_at"] = document.get("generated_at") or _now()
    return document


def build_adoption(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    """Read-only adoption plan from local workflows and configured checks.

    No GitHub token is read and no check-run is fetched, so a configured
    required check without a matching local workflow job is reported as an
    explicit conflict instead of being silently retired.
    """

    root = Path(entry.path)
    try:
        jobs = adoption_module.scan_repository(root)
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.adoption.failed", _redact(exc, root))
    rewritten = tuple(
        adoption_module.WorkflowJob(
            workflow=_workflow_display(job.workflow, root),
            job=job.job,
            name=job.name,
            continue_on_error=job.continue_on_error,
            commands=job.commands,
        )
        for job in jobs
    )
    context = build_context(root, entry.full_name)
    configured: tuple[str, ...] = ()
    branch = "main"
    if context.config is not None:
        configured = tuple(context.config.required_checks)
        branch = context.config.branch
    existing = tuple(
        name for name in configured if name != adoption_module.GATE_CHECK
    )
    job_names = {
        _base_check_name(name)
        for job in rewritten
        for name in (job.job, job.name)
    }
    evidenced = tuple(
        name for name in existing if _base_check_name(name) in job_names
    )
    unmatched = [
        name for name in existing if _base_check_name(name) not in job_names
    ]
    repo = (
        entry.full_name
        if "/" in entry.full_name
        else f"local/{entry.full_name or root.name or 'repo'}"
    )
    try:
        document = adoption_module.plan(
            adoption_module.AdoptionInput(
                repo=repo,
                required_checks=evidenced,
                check_runs=(),
                workflow_jobs=rewritten,
                branch=branch,
            )
        )
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.adoption.failed", _redact(exc, root))

    document = dict(document)
    for group in ("required", "retire_from_required", "advisory", "conflicts"):
        items: list[dict[str, Any]] = []
        for item in document.get(group, []):
            value = dict(item)
            if "workflow" in value:
                value["workflow"] = _workflow_display(
                    str(value["workflow"]), root
                )
            for key in ("name", "reason", "source", "workflow", "job", "evidence"):
                if isinstance(value.get(key), str):
                    value[key] = _redact(value[key], root)
            items.append(value)
        document[group] = items
    document["preserved_workflows"] = [
        _workflow_display(str(item), root)
        for item in document.get("preserved_workflows", [])
    ]

    conflicts = list(document["conflicts"])
    conflicts.extend(
        {
            "name": name,
            "source": "config",
            "reason": (
                "configured required check has no matching local workflow "
                "job; recent check-runs were not read"
            ),
        }
        for name in unmatched
    )
    document["conflicts"] = conflicts

    represented = {
        _base_check_name(str(item.get("name")))
        for group in ("required", "retire_from_required", "advisory", "conflicts")
        for item in document.get(group, [])
    }
    advisories = list(document["advisory"])
    for job in rewritten:
        if not job.continue_on_error:
            continue
        if (
            _base_check_name(job.name) in represented
            or _base_check_name(job.job) in represented
        ):
            continue
        advisories.append(
            {
                "name": job.name,
                "source": "workflow",
                "reason": (
                    "continue-on-error in the local workflow; keep as advisory "
                    "(no recent check-run was read)"
                ),
                "workflow": job.workflow,
                "job": job.job,
                "continue_on_error": True,
            }
        )
    document["advisory"] = advisories

    document["coverage"] = {
        "local_workflows": len({job.workflow for job in rewritten}),
        "workflow_jobs": len(rewritten),
        "check_runs": False,
        "remote_github": False,
        "note": (
            "Read-only local plan: workflow files and configured "
            "required_checks only; no network and no recent check-runs."
        ),
    }
    document["warnings"] = [
        (
            "no recent check-runs were read; configured checks with no local "
            "workflow job are reported as conflicts, not silently retired"
        )
    ]
    document["read_only"] = True
    document["network"] = False
    document["applied"] = False
    return document


class PreviewTokenError(ValueError):
    """A write-confirmation token is missing, invalid, expired, or bound elsewhere."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PreviewWrite:
    """One file a confirmed scaffold write would create or replace."""

    relative: str
    payload: bytes
    base_digest: str | None


@dataclass(frozen=True)
class PreviewPlan:
    """The rendered bytes a confirmed scaffold write would produce."""

    writes: tuple[PreviewWrite, ...]
    digest: str
    branch: str = ""

    @property
    def would_write(self) -> tuple[str, ...]:
        return tuple(write.relative for write in self.writes)


def _digest_bytes(payload: bytes) -> str:
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _write_target(root: Path, relative: str) -> Path:
    """Validate a root-relative write path and return its final target."""

    resolved_root = root.resolve()
    candidate = Path(relative)
    if not relative or candidate.is_absolute() or ".." in candidate.parts:
        raise PreviewTokenError(
            "ui.action.unsafe_path",
            "write path must stay inside the repository",
        )
    current = resolved_root
    for part in candidate.parts[:-1]:
        current = current / part
        if not current.is_symlink():
            continue
        try:
            current.resolve(strict=True).relative_to(resolved_root)
        except (OSError, ValueError) as exc:
            raise PreviewTokenError(
                "ui.action.unsafe_path",
                "refusing a symlink path component outside the repository: "
                f"{relative}",
            ) from exc
    target = resolved_root / relative
    if target.is_symlink():
        raise PreviewTokenError(
            "ui.action.unsafe_path",
            f"refusing to write through a symlink: {relative}",
        )
    return target


def _base_digest(target: Path) -> str | None:
    if not target.exists():
        return None
    payload = _read_bytes_limited(target)
    if payload is None:
        raise PreviewTokenError(
            "ui.action.preview_failed",
            "cannot read an existing scaffold target",
        )
    return _digest_bytes(payload)


def preview_plan_digest(writes: tuple[PreviewWrite, ...]) -> str:
    entries = [
        [write.relative, _digest_bytes(write.payload), write.base_digest]
        for write in writes
    ]
    encoded = json.dumps(entries, separators=(",", ":"), ensure_ascii=True)
    return _digest_bytes(encoded.encode("utf-8"))


def _relative_target(root: Path, target: Path) -> str:
    try:
        return target.relative_to(root).as_posix()
    except ValueError as exc:
        raise PreviewTokenError(
            "ui.action.unsafe_path",
            "write path must stay inside the repository",
        ) from exc


def build_preview_plan(
    entry: workspace_module.RepoEntry, *, branch: Any = None
) -> PreviewPlan:
    """Render the exact bytes the scaffold would write, refusing unsafe paths.

    ``branch`` is the single protected branch. An omitted value follows the
    configured branch, then the detected default branch, then ``main``. A
    branch that contradicts an explicit ``change-harness.yaml`` value is
    refused instead of silently overwriting the protection target.
    """

    root = Path(entry.path).resolve()
    context = build_context(root, entry.full_name)
    try:
        selected_branch = _core.branch_name(
            branch, default=detection_module.protected_branch(context)
        )
    except SetupError as exc:
        raise PreviewTokenError(
            "ui.action.invalid_branch", PROTECTED_BRANCH_ERROR
        ) from exc
    layout = onboard_module.detect_layout(root)
    module = onboard_module._load_script("init_consumer_root")
    planned = module.plan_files(root, layout)
    writes: dict[str, PreviewWrite] = {}

    def stage(relative: str, payload: bytes, base_digest: str | None) -> None:
        _write_target(root, relative)
        writes.setdefault(relative, PreviewWrite(relative, payload, base_digest))

    def stage_source(source: Path, relative: str) -> None:
        payload = _read_bytes_limited(source)
        if payload is None:
            raise PreviewTokenError(
                "ui.action.preview_failed",
                f"cannot render the scaffold template for {relative}",
            )
        stage(relative, payload, None)

    any_existing = False
    for source, target in planned:
        relative = _relative_target(root, target)
        _write_target(root, relative)
        if target.exists():
            any_existing = True
            continue
        stage_source(source, relative)

    policy_name = onboard_module.LAYOUTS[layout][0]
    policy_relative = f"root/{policy_name}"
    policy_target = _write_target(root, policy_relative)
    if policy_relative not in writes and not policy_target.exists():
        template = (
            onboard_module._scripts_dir().parent
            / "root"
            / f"{policy_name[: -len('.json')]}.example.json"
        )
        stage_source(template, policy_relative)

    profile_relative = onboard_module.DEFAULT_PROFILE
    profile_target = _write_target(root, profile_relative)
    if layout == "lightweight" and not any_existing:
        action, planned_profile = module._plan_profile(
            root, profile_relative, False, False
        )
        if planned_profile is not None and action in {"create", "update"}:
            base_digest = None
            base: dict[str, Any] | None = None
            if action == "update":
                base_digest = _base_digest(planned_profile)
                base = module._read_json_object(planned_profile)
            stage(
                profile_relative,
                module.render_profile(root.name, base).encode("utf-8"),
                base_digest,
            )
    elif not profile_target.exists():
        stage(
            profile_relative,
            module.render_profile(root.name).encode("utf-8"),
            None,
        )

    config_relative = onboard_module.CONFIG_FILE
    config_target = _write_target(root, config_relative)
    existing_text = ""
    config_base: str | None = None
    if config_target.exists():
        config_base = _base_digest(config_target)
        existing_text = config_target.read_text(encoding="utf-8-sig")
    document: Any = {}
    if existing_text.strip():
        try:
            document = consumer_config.parse_yaml(existing_text)
        except consumer_config.ConsumerConfigError:
            document = None
    declared: str | None = None
    deployment: str | None = None
    if isinstance(document, Mapping):
        if "branch" in document:
            raw_branch = document.get("branch")
            declared = (
                raw_branch.strip()
                if isinstance(raw_branch, str) and raw_branch.strip()
                else str(raw_branch)
            )
        environment = document.get("environment")
        if isinstance(environment, Mapping) and "deployment_branch" in environment:
            raw_deployment = environment.get("deployment_branch")
            deployment = (
                raw_deployment.strip()
                if isinstance(raw_deployment, str) and raw_deployment.strip()
                else str(raw_deployment)
            )
    for declared_branch in (declared, deployment):
        if declared_branch is not None and declared_branch != selected_branch:
            raise PreviewTokenError(
                "ui.action.branch_conflict",
                PROTECTED_BRANCH_CONFLICT.format(
                    declared=declared_branch, selected=selected_branch
                ),
            )
    additions: list[str] = []
    if onboard_module.recorded_layout(root) is None:
        additions.append(f"layout: {layout}\n")
    if declared is None:
        additions.append(f"branch: {selected_branch}\n")
        if not isinstance(document, Mapping) or "environment" not in document:
            additions.extend(
                [
                    "environment:\n",
                    "  name: admission\n",
                    f"  deployment_branch: {selected_branch}\n",
                    "  can_admins_bypass: false\n",
                ]
            )
    if additions:
        prefix = existing_text
        if prefix and not prefix.endswith("\n"):
            prefix += "\n"
        stage(
            config_relative,
            (prefix + "".join(additions)).encode("utf-8"),
            config_base,
        )

    ordered = tuple(writes[key] for key in sorted(writes))
    return PreviewPlan(
        writes=ordered,
        digest=preview_plan_digest(ordered),
        branch=selected_branch,
    )


def _atomic_write(target: Path, root: Path, payload: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        parent = target.parent.resolve(strict=True)
        parent.relative_to(root)
    except (OSError, ValueError) as exc:
        raise PreviewTokenError(
            "ui.action.unsafe_path",
            "refusing to write outside the repository",
        ) from exc
    descriptor, temporary = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=parent
    )
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, 0o644)
        os.replace(temporary_path, parent / target.name)
    except BaseException:
        try:
            temporary_path.unlink()
        except OSError:
            pass
        raise


def write_preview_plan(root: Path | str, plan: PreviewPlan) -> list[str]:
    """Re-check every planned path with lstat and write the verified bytes."""

    resolved_root = Path(root).resolve()
    written: list[str] = []
    for write in plan.writes:
        target = _write_target(resolved_root, write.relative)
        if _base_digest(target) != write.base_digest:
            raise PreviewTokenError(
                "ui.action.preview_invalid",
                "the preview changed; run preview again before writing",
            )
        _atomic_write(target, resolved_root, write.payload)
        written.append(write.relative)
    return written


def _encode_token_part(payload: bytes) -> str:
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_token_part(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    try:
        return base64.b64decode(value + padding, altchars=b"-_", validate=True)
    except (TypeError, ValueError) as exc:
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token is malformed"
        ) from exc


def issue_preview_token(
    secret: bytes,
    repo_id: str,
    plan: PreviewPlan,
    *,
    ttl_seconds: int = PREVIEW_TOKEN_TTL_SECONDS,
    now: datetime | None = None,
) -> tuple[str, str]:
    """Mint a stateless token binding the repo, rendered plan, and an expiry."""

    issued = now or datetime.now(UTC)
    expires = issued + timedelta(seconds=ttl_seconds)
    claims = {
        "v": PREVIEW_TOKEN_VERSION,
        "repo": repo_id,
        "digest": plan.digest,
        "exp": int(expires.timestamp()),
    }
    body = _encode_token_part(
        json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(secret, body.encode("ascii"), hashlib.sha256).digest()
    token = f"{body}.{_encode_token_part(signature)}"
    expires_at = expires.isoformat(timespec="seconds").replace("+00:00", "Z")
    return token, expires_at


def verify_preview_token(
    secret: bytes,
    token: Any,
    repo_id: str,
    plan: PreviewPlan,
    *,
    now: datetime | None = None,
) -> None:
    """Reject a write unless the token matches this repo and rendered plan."""

    if not isinstance(token, str) or not token:
        raise PreviewTokenError(
            "ui.action.preview_required",
            "confirming a write requires a preview token; run preview first",
        )
    body, separator, signature_text = token.partition(".")
    if not separator or not body or not signature_text or "." in signature_text:
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token is malformed"
        )
    expected = hmac.new(secret, body.encode("utf-8"), hashlib.sha256).digest()
    provided = _decode_token_part(signature_text)
    if not hmac.compare_digest(provided, expected):
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token signature rejected"
        )
    try:
        claims = json.loads(_decode_token_part(body))
    except (PreviewTokenError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token is malformed"
        ) from exc
    if not isinstance(claims, dict):
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token is malformed"
        )
    if claims.get("v") != PREVIEW_TOKEN_VERSION:
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token version rejected"
        )
    if claims.get("repo") != repo_id:
        raise PreviewTokenError(
            "ui.action.preview_invalid",
            "preview token is bound to another repository",
        )
    expiry = claims.get("exp")
    if not isinstance(expiry, int):
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token has no expiry"
        )
    current = now or datetime.now(UTC)
    if int(current.timestamp()) >= expiry:
        raise PreviewTokenError(
            "ui.action.preview_invalid", "preview token expired; run preview again"
        )
    digest = claims.get("digest")
    if not isinstance(digest, str) or digest != plan.digest:
        raise PreviewTokenError(
            "ui.action.preview_invalid",
            "the preview changed; run preview again before writing",
        )


def apply_scaffold(
    entry: workspace_module.RepoEntry,
    *,
    preview: bool,
    plan: PreviewPlan | None = None,
) -> dict[str, Any]:
    """Preview or write the local consumer scaffold; never secrets or network."""

    root = Path(entry.path)
    if not preview and plan is not None:
        written = write_preview_plan(root, plan)
        document = onboard_module.run(
            root, apply=True, repo=entry.full_name, strict=False
        )
        document = dict(document)
        document["written"] = sorted(
            set(written) | set(document.get("written") or [])
        )
    else:
        document = onboard_module.run(
            root,
            apply=not preview,
            repo=entry.full_name,
            strict=False,
        )
        document = dict(document)
    document["preview"] = preview
    document["safe_action"] = "scaffold"
    document["writes_repository"] = not preview
    return document


def api_routes() -> dict[str, Callable[[UiContext], dict[str, Any]]]:
    """The v1 read-only API. A future hosted adapter reuses these builders."""

    return {
        "/api/v1/meta": build_meta,
        "/api/v1/status": build_status,
        "/api/v1/onboard": build_onboard,
        "/api/v1/doctor": build_doctor,
        "/api/v1/observe": build_observe,
        "/api/v1/config": build_config,
    }


_SECRET_PATTERNS = (
    re.compile(r"PRIVATE KEY", re.IGNORECASE),
    re.compile(r"-----BEGIN ", re.IGNORECASE),
    re.compile(r"\bGHP_[A-Z0-9]+", re.IGNORECASE),
    re.compile(r"\b(?:github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{20,})\b"),
    re.compile(
        r"\b(?:xox[baprs]-[A-Za-z0-9-]{10,}|"
        r"sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b"
    ),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{10,}\b"),
    re.compile(
        r"\b(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+",
        re.IGNORECASE,
    ),
)
_SECRET_KEY_MARKERS = (
    "private",
    "secret",
    "token",
    "password",
    "credential",
)
_PATH_PATTERN = re.compile(r"(?<![\w.-])(?:[A-Za-z]:[\\/]|\\\\|\.{1,2}[\\/]|/)[^\s'\"`]+")
_QUOTED_PATTERN = re.compile(r"'[^']*'|\"[^\"]*\"")
_replace = os.replace
_TOP_LEVEL_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "root_principal",
        "harness_sha",
        "profile",
        "apps",
        "base_ref_check",
        "required_checks",
        "test_command",
        "target_risk",
        "reviewers",
    }
)
_REVIEWER_FIELDS = frozenset(
    {
        "seat",
        "owner",
        "agent",
        "principal",
        "vendor",
        "model_family",
        "framework",
        "context",
        "execution",
        "signing",
    }
)


class PartialWriteError(SetupError):
    """Some candidate files were replaced and rollback could not be verified."""

    def __init__(self, written: tuple[str, ...]) -> None:
        self.written = tuple(written)
        detail = ", ".join(self.written) if self.written else "rollback could not be verified"
        super().__init__(
            "setup write failed after replacing candidate files: " + detail
        )


def _field_path(segments: tuple[Any, ...]) -> str:
    """Return a field/seat/index label without echoing caller-supplied values."""

    if len(segments) == 1 and segments[0] in _TOP_LEVEL_FIELDS:
        return str(segments[0])
    if (
        len(segments) == 3
        and segments[0] == "reviewers"
        and isinstance(segments[1], int)
        and segments[2] in _REVIEWER_FIELDS
    ):
        return f"reviewers[{segments[1]}].{segments[2]}"
    if (
        len(segments) == 2
        and segments[0] == "required_checks"
        and isinstance(segments[1], int)
    ):
        return f"required_checks[{segments[1]}]"
    return "setup plan"


def _scan_secrets(value: Any, segments: tuple[Any, ...] = ()) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = key if isinstance(key, str) else str(key)
            if any(marker in key_text.lower() for marker in _SECRET_KEY_MARKERS):
                raise SetupError(
                    "setup plan contains a field name that looks like secret material"
                )
            _scan_secrets(item, segments + (key_text,))
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _scan_secrets(item, segments + (index,))
        return
    if isinstance(value, str):
        for pattern in _SECRET_PATTERNS:
            if pattern.search(value):
                raise SetupError(
                    "setup plan field "
                    f"{_field_path(segments)} must not contain secret material"
                )


def _clean_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SetupError(f"{name} must be a non-empty string")
    text = value.strip()
    if any(char in text for char in "\r\n\0"):
        raise SetupError(f"{name} must not contain newlines or NUL")
    return text


def normalize_setup_plan(plan: Any) -> dict[str, Any]:
    """Validate a plan and make ``base_ref_check`` part of required checks."""

    if not isinstance(plan, Mapping):
        raise SetupError("setup plan must be a JSON object")
    if plan.get("schema") != PLAN_SCHEMA:
        raise SetupError(f"setup plan schema must be {PLAN_SCHEMA}")
    _scan_secrets(plan)
    normalized = dict(plan)
    base_ref = _clean_text(
        normalized.get("base_ref_check", "base-ref"), "base_ref_check"
    )
    if base_ref != "base-ref":
        raise SetupError("base_ref_check must be base-ref in this version")
    normalized["base_ref_check"] = base_ref
    checks = normalized.get("required_checks")
    if checks is not None:
        if not isinstance(checks, list) or not checks:
            raise SetupError("required_checks must be a non-empty list")
        cleaned = [
            _clean_text(item, f"required_checks[{index}]")
            for index, item in enumerate(checks)
        ]
        deduplicated = list(dict.fromkeys(cleaned))
        if base_ref not in deduplicated:
            deduplicated.insert(0, base_ref)
        normalized["required_checks"] = deduplicated
    return normalized


def _scrub_quoted(match: re.Match[str]) -> str:
    value = match.group(0)
    if _PATH_PATTERN.search(value) or any(
        pattern.search(value) for pattern in _SECRET_PATTERNS
    ):
        return "'<redacted>'"
    return value


def safe_setup_error(exc: Exception) -> str:
    """Scrub caller paths and secret-like values from a setup error message."""

    text = str(exc).strip()
    text = _QUOTED_PATTERN.sub(_scrub_quoted, text)
    text = _PATH_PATTERN.sub("<path>", text)
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("<redacted>", text)
    return text or "setup plan is invalid"


def _display_target(base: Path, path: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.name


def _write_temp(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="wb",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        return temp_path
    except OSError:
        try:
            temp_path.unlink()
        except OSError:
            pass
        raise


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    temp_path = _write_temp(path, data)
    try:
        _replace(temp_path, path)
    finally:
        try:
            temp_path.unlink()
        except OSError:
            pass


def _stage_candidates(base: Path, plan: Mapping[str, Any]) -> dict[str, bytes]:
    try:
        staging = Path(tempfile.mkdtemp(prefix=".ch-setup-", dir=base))
    except OSError as exc:
        raise SetupError("cannot write setup candidates") from exc
    try:
        result = _core.build_setup(plan, root=staging, write=True, force=True)
        contents: dict[str, bytes] = {}
        for relative in result.get("files") or []:
            contents[str(relative)] = (staging / str(relative)).read_bytes()
    except OSError as exc:
        raise SetupError("cannot write setup candidates") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return contents


def _commit_candidates(
    base: Path,
    targets: list[tuple[Path, str]],
    contents: Mapping[str, bytes],
) -> None:
    original = {
        path: (path.read_bytes() if path.exists() else None) for path, _ in targets
    }
    temps: list[Path] = []
    committed: list[Path] = []
    try:
        for path, relative in targets:
            try:
                data = contents[relative]
            except KeyError as exc:
                raise SetupError("cannot write setup candidates") from exc
            temps.append(_write_temp(path, data))
        for (path, _), temp_path in zip(targets, temps):
            _replace(temp_path, path)
            committed.append(path)
    except BaseException as exc:
        for temp_path in temps:
            try:
                temp_path.unlink()
            except OSError:
                pass
        restore_failures: list[str] = []
        for target in committed:
            try:
                original_data = original[target]
                if original_data is None:
                    target.unlink(missing_ok=True)
                else:
                    _atomic_write_bytes(target, original_data)
            except OSError:
                restore_failures.append(_display_target(base, target))
        changed: list[str] = []
        for path, _ in targets:
            try:
                current = path.read_bytes() if path.exists() else None
            except OSError:
                current = b"<unreadable>"
            if current != original[path]:
                changed.append(_display_target(base, path))
        if changed or restore_failures:
            raise PartialWriteError(
                tuple(changed) if changed else tuple(restore_failures)
            ) from exc
        raise SetupError("setup candidate write failed; no files were changed") from exc


def build_setup_action(
    plan: Mapping[str, Any],
    *,
    root: Path | str | None = None,
    write: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Validate and optionally replace the non-secret setup candidates."""

    normalized = normalize_setup_plan(plan)
    preview = _core.build_setup(normalized, root=root, write=False)
    if not write:
        return preview
    base = Path(root).expanduser().resolve() if root is not None else Path.cwd()
    targets = [
        (base / str(relative), str(relative))
        for relative in preview.get("files") or []
    ]
    if not targets:
        raise SetupError("setup plan did not produce candidate files")
    if not force:
        existing = [relative for path, relative in targets if path.exists()]
        if existing:
            raise SetupError(
                "refusing to overwrite existing candidate files; "
                "enable force to replace them"
            )
    contents = _stage_candidates(base, normalized)
    _commit_candidates(base, targets, contents)
    result = dict(preview)
    result["written"] = True
    return result


__all__ = [
    "PLAN_SCHEMA",
    "SETUP_SCHEMA",
    "PartialWriteError",
    "SetupError",
    "build_setup_action",
    "normalize_setup_plan",
    "safe_setup_error",
]


build_setup_bundle = build_setup_action
