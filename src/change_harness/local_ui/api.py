"""Read-only view models for the local console.

Every builder in this module is a pure function of a :class:`UiContext` and the
existing local modules.  The HTTP layer never talks to GitHub and never passes a
token: the console is an observation surface, not an admission authority.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping

from .. import __version__
from ..cli import adoption as adoption_module
from ..hosts import consumer_config, github_settings, protection as protection_module
from ..hosts.github_admin_api import resolve_local_github_token
from ..cli import onboard as onboard_module
from ..cli import protection as protection_cli
from ..review import r3 as r3_module
from ..review import reviewer_onboarding, reviewer_testing
from .. import setup as _core
from ..hosts.environment_sync import (
    ADMISSION_SECRET_NAMES,
    DEFAULT_PROVIDER_SECRET_REFERENCES,
    ENVIRONMENT_SYNC_STATUS_SCHEMA,
)
from ..hosts.gerrit_identity import GERRIT_CAPABILITIES, GERRIT_ROLE_CONTRACTS
from ..hosts.github_identity import (
    GITHUB_CAPABILITIES,
    github_app_name,
    github_permissions_for_role,
)
from ..hosts.gitlab_identity import GITLAB_CAPABILITIES, GITLAB_ROLE_CONTRACTS
from ..hosts.identity import role_profile
from ..hosts.reviewer_providers import public_provider_presets
from ..setup import PLAN_SCHEMA, SETUP_SCHEMA, SetupError
from ..cli.audit import AuditError, observe_repo
from ..policy import PolicyError
from . import ci_binding as ci_binding_module
from . import ci_guidance as ci_guidance_module
from . import detection as detection_module
from . import workspace as workspace_module
from .canary_runner import CanaryRunError, read_canary_run, start_canary_run
from .identity_provisioner import host_for_entry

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
            "reviewer_providers": list(public_provider_presets()),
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
        "reviewer_providers": list(public_provider_presets()),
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
            current = {"slug": line.split(":", 1)[1].strip().strip("\"'")}
            continue
        if current is None or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip().strip("\"'")
        if key in {
            "app_id",
            "installation_id",
            "role",
            "client_id",
            "key_rotated_at",
        }:
            if key in {"app_id", "installation_id"} and value.isdigit():
                current[key] = int(value)
            else:
                current[key] = value
    if current is not None:
        apps.append(current)
    return apps


APP_ROLES = ("adjudicator", "merger")
APP_ROLE_TITLES = {
    "adjudicator": "Adjudicator App",
    "merger": "Merger App",
}
APP_ROLE_PURPOSES = {
    "adjudicator": "只写 change-harness/verdict 检查结论；不能改内容，也不能合并。",
    "merger": "只执行已通过准入的合并；没有 checks:write，不能写裁决。",
}
APP_SECRET_HANDOFF = {
    "adjudicator": (
        "CHANGE_HARNESS_APP_ID",
        "CHANGE_HARNESS_INSTALLATION_ID",
        "CHANGE_HARNESS_APP_PRIVATE_KEY",
    ),
    "merger": (
        "CHANGE_HARNESS_MERGER_APP_ID",
        "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
        "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
    ),
}
APP_CREATE_URL = "https://github.com/settings/apps/new"
APP_SETUP_DOCS = (
    "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/"
    "docs/operations/start/github-app-setup.md"
)
ADMISSION_DOCS = (
    "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/"
    "docs/operations/start/bootstrap.md"
)
REVIEWER_DOCS = (
    "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/"
    "docs/operations/r1/reviewer-runner.md"
)
SETUP_IDENTITY_SCHEMA = "change-harness/setup-identity/v0.1"
APP_REGISTRATION_SCHEMA = "change-harness/ui-app-registration/v0.1"
_APP_REGISTRATION_FIELDS = frozenset(
    {"preview", "preview_token", "role", "slug", "app_id", "installation_id"}
)
_APP_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\Z")
_APP_ITEM = re.compile(r"^(?P<indent>[ \t]*)-\s+slug\s*:\s*(?P<value>.*)$")
_APP_KEY = re.compile(r"^(?P<indent>[ \t]*)apps\s*:\s*(?P<rest>.*)$")
_YAML_FIELD = re.compile(
    r"^(?P<indent>[ \t]*)(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*:\s*(?P<value>.*)$"
)
_SECRET_VALUE_MARKERS = (
    "PRIVATE KEY",
    "-----BEGIN ",
    "GHP_",
    "GITHUB_PAT_",
    "GHO_",
    "GHS_",
    "GHU_",
    "XOXB-",
    "XOXP-",
    "AKIA",
    "GLPAT-",
)


def _placeholder(value: Any, field: str) -> bool:
    if isinstance(value, bool) or value is None:
        return True
    if field in {"app_id", "installation_id"}:
        if isinstance(value, int):
            return value <= 0
        text = str(value).strip()
        return not text.isdigit() or "REPLACE_WITH" in text.upper() or int(text) <= 0
    text = str(value).strip()
    return not text or "REPLACE_WITH" in text.upper()


def _app_placeholder_fields(app: Mapping[str, Any] | None) -> list[str]:
    if not app:
        return ["slug", "app_id", "installation_id"]
    return [
        field
        for field in ("slug", "app_id", "installation_id")
        if _placeholder(app.get(field), field)
    ]


def _app_registration_state(app: Mapping[str, Any] | None) -> str:
    if not app:
        return "missing"
    return "template" if _app_placeholder_fields(app) else "registered"


def _app_identity(app: Mapping[str, Any] | None, role: str) -> dict[str, Any]:
    state = _app_registration_state(app)
    item = app or {}
    placeholders = _app_placeholder_fields(app)
    slug = str(item.get("slug") or "").strip() if "slug" not in placeholders else ""
    app_id = item.get("app_id") if "app_id" not in placeholders else None
    installation_id = (
        item.get("installation_id") if "installation_id" not in placeholders else None
    )
    client_id = str(item.get("client_id") or "").strip()
    if "REPLACE_WITH" in client_id.upper():
        client_id = ""
    next_action = {
        "missing": {
            "kind": "external",
            "label": "打开 GitHub 创建 App",
            "url": APP_CREATE_URL,
        },
        "template": {
            "kind": "write",
            "label": "填写并预览写入",
        },
        "registered": {
            "kind": "anchor",
            "label": "下一步：配置 admission 环境",
            "target": "identity-environment",
        },
    }[state]
    return {
        "id": f"app_{role}",
        "role": role,
        "title": APP_ROLE_TITLES[role],
        "purpose": APP_ROLE_PURPOSES[role],
        "status": state,
        "verification": "unverified",
        "verified": False,
        "slug": slug,
        "app_id": app_id,
        "installation_id": installation_id,
        "client_id": client_id,
        "placeholder_fields": placeholders,
        "source": "root/apps.yaml",
        "next_action": next_action,
        "install_url": APP_CREATE_URL,
        "install_docs": APP_SETUP_DOCS,
        "secret_handoff": {
            "environment": "admission",
            "names": list(APP_SECRET_HANDOFF[role]),
            "private_key_in_browser": False,
            "note": (
                "私钥只在 GitHub 下载一次，不要粘贴到浏览器；"
                "把 App ID、Installation ID 和私钥文件保存到 admission 环境 secret。"
            ),
        },
    }


class AppRegistrationError(ValueError):
    """A browser-facing App registration validation failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _app_secret_scan(value: Any, path: str = "request") -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, str) and any(
                marker in key.lower()
                for marker in (
                    "private",
                    "secret",
                    "token_value",
                    "password",
                    "credential",
                )
            ):
                raise AppRegistrationError(
                    "ui.apps.secret_material",
                    f"{path}.{key} must not contain secret material",
                )
            _app_secret_scan(item, f"{path}.{key}")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _app_secret_scan(item, f"{path}[{index}]")
        return
    if isinstance(value, str):
        upper = value.upper()
        if any(marker in upper for marker in _SECRET_VALUE_MARKERS):
            raise AppRegistrationError(
                "ui.apps.secret_material",
                f"{path} must not contain secret material",
            )
        if re.search(
            r"(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+",
            value,
            re.IGNORECASE,
        ):
            raise AppRegistrationError(
                "ui.apps.secret_material",
                f"{path} must not contain secret material",
            )


def _app_registration_values(payload: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise AppRegistrationError("ui.apps.invalid", "registration must be an object")
    _app_secret_scan(
        {key: value for key, value in payload.items() if key not in {"preview_token"}}
    )
    unknown = set(payload) - _APP_REGISTRATION_FIELDS
    if unknown:
        raise AppRegistrationError(
            "ui.apps.invalid",
            "unsupported registration fields: " + ", ".join(sorted(unknown)),
        )
    role = payload.get("role")
    if not isinstance(role, str) or role not in APP_ROLES:
        raise AppRegistrationError(
            "ui.apps.invalid_role", "role must be adjudicator or merger"
        )
    slug = payload.get("slug")
    if not isinstance(slug, str):
        raise AppRegistrationError("ui.apps.invalid_slug", "App slug is required")
    slug = slug.strip()
    if _placeholder(slug, "slug"):
        raise AppRegistrationError(
            "ui.apps.placeholder", "App slug still contains a template placeholder"
        )
    if not _APP_SLUG.fullmatch(slug):
        raise AppRegistrationError(
            "ui.apps.invalid_slug",
            "App slug may contain only letters, numbers, dot, underscore, and hyphen",
        )
    identifiers: dict[str, int] = {}
    for field, label in (
        ("app_id", "App ID"),
        ("installation_id", "Installation ID"),
    ):
        raw = payload.get(field)
        if isinstance(raw, bool) or raw is None:
            raise AppRegistrationError(
                "ui.apps.invalid_id", f"{label} must be a positive integer"
            )
        text = str(raw).strip()
        if not text:
            raise AppRegistrationError(
                "ui.apps.invalid_id", f"{label} must be a positive integer"
            )
        if "REPLACE_WITH" in text.upper():
            raise AppRegistrationError(
                "ui.apps.placeholder",
                f"{label} still contains a template placeholder",
            )
        if not text.isdigit() or int(text) <= 0:
            raise AppRegistrationError(
                "ui.apps.invalid_id", f"{label} must be a positive integer"
            )
        identifiers[field] = int(text)
    return {
        "role": role,
        "slug": slug,
        "app_id": identifiers["app_id"],
        "installation_id": identifiers["installation_id"],
    }


def _yaml_scalar(value: str) -> str:
    if not value:
        return '""'
    if re.fullmatch(r"[A-Za-z0-9._/-]+", value):
        return value
    return json.dumps(value)


def _canonical_app_block(
    role: str,
    *,
    slug: str,
    app_id: int,
    installation_id: int,
    template: bool,
    indent: str = "  ",
) -> list[str]:
    field = indent + "  "
    if template:
        slug_value = {
            "adjudicator": "REPLACE_WITH_YOUR_ADJUDICATOR_SLUG",
            "merger": "REPLACE_WITH_YOUR_MERGER_SLUG",
        }[role]
        app_value = 0
        installation_value = 0
        client_value = '""'
        rotated_value = '""'
    else:
        slug_value = _yaml_scalar(slug)
        app_value = app_id
        installation_value = installation_id
        client_value = '""'
        rotated_value = '""'
    permissions: tuple[str, ...]
    notes: tuple[str, ...]
    if role == "adjudicator":
        permissions = (
            "      checks: write",
            "      contents: read",
            "      metadata: read",
            "      pull_requests: read",
        )
        notes = (
            "      Adjudicator identity only. It creates verdict check-runs; it does not merge.",
        )
    else:
        permissions = (
            "      actions: read",
            "      checks: read",
            "      contents: write",
            "      metadata: read",
            "      pull_requests: write",
        )
        notes = (
            "      Merger identity only. It cannot create verdict checks.",
            "      It verifies a successful App-owned verdict and a consumed permit before merging.",
        )
    return [
        f"{indent}- slug: {slug_value}",
        f"{field}app_id: {app_value}",
        f"{field}client_id: {client_value}",
        f"{field}installation_id: {installation_value}",
        f"{field}key_rotated_at: {rotated_value}",
        f"{field}role: {role}",
        f"{field}permissions:",
        *permissions,
        f"{field}repositories: []",
        f"{field}notes: >",
        *notes,
    ]


def _apps_section(lines: list[str]) -> tuple[int, str, str]:
    for index, raw in enumerate(lines):
        match = _APP_KEY.match(raw)
        if match is None:
            continue
        return index, match.group("indent"), match.group("rest").strip()
    raise AppRegistrationError(
        "ui.apps.invalid",
        "root/apps.yaml has no top-level apps list; repair it before registering an App",
    )


def _app_blocks(lines: list[str], apps_index: int, apps_indent: str) -> list[tuple[int, int]]:
    section_end = len(lines)
    for index in range(apps_index + 1, len(lines)):
        raw = lines[index]
        if not raw.strip():
            continue
        indent = raw[: len(raw) - len(raw.lstrip())]
        if len(indent) <= len(apps_indent) and not _APP_ITEM.match(raw):
            section_end = index
            break
    starts = [
        index
        for index in range(apps_index + 1, section_end)
        if _APP_ITEM.match(lines[index])
    ]
    return [
        (start, starts[position + 1] if position + 1 < len(starts) else section_end)
        for position, start in enumerate(starts)
    ]


def _block_role(lines: list[str], start: int, end: int, indent: str) -> str | None:
    for index in range(start, end):
        match = _YAML_FIELD.match(lines[index])
        if match is None or match.group("key") != "role":
            continue
        if len(match.group("indent")) <= len(indent):
            continue
        value = match.group("value").strip().strip("\"'")
        return value or None
    return None


def _render_app_registration(
    root: Path,
    *,
    role: str,
    slug: str,
    app_id: int,
    installation_id: int,
) -> bytes:
    path = root / "root" / "apps.yaml"
    _write_target(root, "root/apps.yaml")
    text = _read_text_limited(path) if path.exists() else None
    if path.exists() and text is None:
        raise AppRegistrationError(
            "ui.apps.invalid", "root/apps.yaml is unreadable or too large"
        )
    if text is None:
        lines = [
            "schema: change-harness/apps/v0.1",
            "apps:",
            *_canonical_app_block(
                "adjudicator",
                slug=slug if role == "adjudicator" else "",
                app_id=app_id if role == "adjudicator" else 0,
                installation_id=installation_id if role == "adjudicator" else 0,
                template=role != "adjudicator",
                indent="  ",
            ),
            *_canonical_app_block(
                "merger",
                slug=slug if role == "merger" else "",
                app_id=app_id if role == "merger" else 0,
                installation_id=installation_id if role == "merger" else 0,
                template=role != "merger",
                indent="  ",
            ),
        ]
        return ("\n".join(lines).rstrip("\n") + "\n").encode("utf-8")

    lines = text.splitlines()
    apps_index, apps_indent, rest = _apps_section(lines)
    if rest and rest != "[]":
        raise AppRegistrationError(
            "ui.apps.invalid", "root/apps.yaml apps must be a block list"
        )
    blocks = _app_blocks(lines, apps_index, apps_indent)
    matches = [
        (start, end, _block_role(lines, start, end, _APP_ITEM.match(lines[start]).group("indent")))  # type: ignore[union-attr]
        for start, end in blocks
    ]
    target = next(
        ((start, end) for start, end, block_role in matches if block_role == role),
        None,
    )
    if sum(1 for _start, _end, block_role in matches if block_role == role) > 1:
        raise AppRegistrationError(
            "ui.apps.invalid", f"root/apps.yaml defines role {role} more than once"
        )
    if target is None:
        if rest == "[]":
            lines[apps_index] = f"{apps_indent}apps:"
        item_indent = apps_indent + "  "
        if matches:
            first = _APP_ITEM.match(lines[matches[0][0]])
            if first is not None:
                item_indent = first.group("indent")
        insertion = len(lines)
        if matches:
            insertion = matches[-1][1]
        block = _canonical_app_block(
            role,
            slug=slug,
            app_id=app_id,
            installation_id=installation_id,
            template=False,
            indent=item_indent,
        )
        if insertion == len(lines) and lines and not lines[-1].strip():
            insertion = len(lines) - 1
        lines[insertion:insertion] = block
        return ("\n".join(lines).rstrip("\n") + "\n").encode("utf-8")

    start, end = target
    item_indent = _APP_ITEM.match(lines[start]).group("indent")  # type: ignore[union-attr]
    field_indent = item_indent + "  "
    block = lines[start:end]
    values = {
        "slug": _yaml_scalar(slug),
        "app_id": str(app_id),
        "installation_id": str(installation_id),
    }
    for key, value in values.items():
        found = False
        for index, raw in enumerate(block):
            if key == "slug":
                match = _APP_ITEM.match(raw)
                if match is None:
                    continue
                block[index] = f"{match.group('indent')}- slug: {value}"
                found = True
                break
            match = _YAML_FIELD.match(raw)
            if match is None or match.group("key") != key:
                continue
            block[index] = f"{match.group('indent')}{key}: {value}"
            found = True
            break
        if found:
            continue
        slug_index = next(
            index
            for index, raw in enumerate(block)
            if _APP_ITEM.match(raw) is not None
        )
        block.insert(slug_index + 1, f"{field_indent}{key}: {value}")
    for index, raw in enumerate(block):
        match = _YAML_FIELD.match(raw)
        if match is None or match.group("key") not in {"client_id", "key_rotated_at"}:
            continue
        if "REPLACE_WITH" in match.group("value").upper():
            block[index] = f"{match.group('indent')}{match.group('key')}: \"\""
    lines[start:end] = block
    return ("\n".join(lines).rstrip("\n") + "\n").encode("utf-8")


def build_app_registration_plan(
    context: UiContext, payload: Mapping[str, Any]
) -> tuple[PreviewPlan, dict[str, Any]]:
    """Render the apps.yaml registration write without touching the file."""

    try:
        _require_consumer_setup(context)
    except SetupActionError as exc:
        raise AppRegistrationError(exc.code, exc.message) from exc
    request = _app_registration_values(payload)
    path = context.root / "root" / "apps.yaml"
    _write_target(context.root, "root/apps.yaml")
    base_digest = _base_digest(path) if path.exists() else None
    payload_bytes = _render_app_registration(
        context.root,
        role=request["role"],
        slug=request["slug"],
        app_id=request["app_id"],
        installation_id=request["installation_id"],
    )
    existing = _parse_apps(path)
    other_role = (
        "merger" if request["role"] == "adjudicator" else "adjudicator"
    )
    for app in existing:
        if not isinstance(app, Mapping) or app.get("role") != other_role:
            continue
        if _app_registration_state(app) != "registered":
            continue
        if str(app.get("slug") or "").strip() == request["slug"]:
            raise AppRegistrationError(
                "ui.apps.duplicate_identity",
                "the other App already uses this slug",
            )
        for field, label in (
            ("app_id", "App ID"),
            ("installation_id", "Installation ID"),
        ):
            if str(app.get(field) or "").strip() == str(request[field]):
                raise AppRegistrationError(
                    "ui.apps.duplicate_identity",
                    f"the other App already uses this {label}",
                )
    write = PreviewWrite("root/apps.yaml", payload_bytes, base_digest)
    plan = PreviewPlan((write,), preview_plan_digest((write,)))
    return plan, request


def app_registration_preview_document(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    plan: PreviewPlan,
    request: Mapping[str, Any],
) -> dict[str, Any]:
    apps = _parse_apps(context.root / "root" / "apps.yaml")
    by_role = {str(app.get("role")): app for app in apps if app.get("role")}
    after = _app_identity(
        {
            "slug": request["slug"],
            "app_id": request["app_id"],
            "installation_id": request["installation_id"],
            "role": request["role"],
        },
        str(request["role"]),
    )
    return {
        "schema": APP_REGISTRATION_SCHEMA,
        "repo": entry.to_document(redact_path=True),
        "preview": True,
        "writes_repository": False,
        "would_write": list(plan.would_write),
        "written": [],
        "role": request["role"],
        "changes": {
            "slug": request["slug"],
            "app_id": request["app_id"],
            "installation_id": request["installation_id"],
        },
        "before": _app_identity(
            by_role.get(str(request["role"])), str(request["role"])
        ),
        "after": after,
        "status": after["status"],
        "verification": "unverified",
        "protected": False,
        "note": (
            "预览只更新 root/apps.yaml 的非 secret 登记字段；"
            "不会安装 App、上传私钥或改变保护状态。"
        ),
    }


def apply_app_registration_plan(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    plan: PreviewPlan,
    request: Mapping[str, Any],
) -> dict[str, Any]:
    written = write_preview_plan(context.root, plan)
    apps = _parse_apps(context.root / "root" / "apps.yaml")
    by_role = {str(app.get("role")): app for app in apps if app.get("role")}
    after = _app_identity(by_role.get(str(request["role"])), str(request["role"]))
    return {
        "schema": APP_REGISTRATION_SCHEMA,
        "repo": entry.to_document(redact_path=True),
        "preview": False,
        "writes_repository": True,
        "would_write": [],
        "written": written,
        "role": request["role"],
        "changes": {
            "slug": request["slug"],
            "app_id": request["app_id"],
            "installation_id": request["installation_id"],
        },
        "after": after,
        "status": after["status"],
        "verification": "unverified",
        "protected": False,
        "note": (
            "非 secret 登记信息已写入 root/apps.yaml；"
            "App 安装、私钥与 admission environment 仍需操作员完成，保护状态未改变。"
        ),
    }


def record_provisioned_app_metadata(
    root: Path | str,
    *,
    role: str,
    slug: str,
    app_id: str | int,
    installation_id: str | int | None = None,
) -> bool:
    """Auto-record non-secret metadata returned by a host callback."""

    if role not in APP_ROLES:
        raise AppRegistrationError("ui.apps.invalid_role", "unknown App role")
    if not isinstance(slug, str) or not _APP_SLUG.fullmatch(slug.strip()):
        raise AppRegistrationError("ui.apps.invalid_slug", "invalid App slug")
    app_text = str(app_id).strip()
    if not app_text.isdigit() or int(app_text) <= 0:
        raise AppRegistrationError("ui.apps.invalid_id", "App ID must be numeric")
    installation_text = (
        "0" if installation_id is None else str(installation_id).strip()
    )
    if not installation_text.isdigit():
        raise AppRegistrationError(
            "ui.apps.invalid_id", "Installation ID must be numeric"
        )
    root_path = Path(root).resolve()
    target = root_path / "root" / "apps.yaml"
    _write_target(root_path, "root/apps.yaml")
    payload = _render_app_registration(
        root_path,
        role=role,
        slug=slug.strip(),
        app_id=int(app_text),
        installation_id=int(installation_text),
    )
    _atomic_write(target, root_path, payload)
    return True


def _contract_limitations(contract: Mapping[str, Any]) -> list[str]:
    raw = contract.get("limitations")
    if not isinstance(raw, (list, tuple)):
        return []
    return [str(item) for item in raw]


def _identity_host_guidance(host: str, role: str) -> dict[str, Any] | None:
    if host == "gitlab":
        contract = GITLAB_ROLE_CONTRACTS[role].to_dict()
        return {
            "kind": "gitlab_contract_only",
            "title": "GitLab 使用独立 bot / service account 与受保护变量",
            "steps": [
                "为每个角色创建独立的 bot 或 service account，不要复用人类账号。",
                "为 bot 创建带 api scope 的 project 或 group access token。",
                "把 token 存入 protected variable 或部署侧 secret manager。",
                "配置 merge request webhook 和验证 token。",
                "adjudicator 只发布 commit status；merger 使用独立 bot 和受保护分支的合并权限。",
            ],
            "contract": contract,
            "limitations": _contract_limitations(contract),
            "capabilities": GITLAB_CAPABILITIES.to_dict(),
            "no_github_app": True,
            "docs_url": (
                "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/"
                "docs/design/hosts/identity-provisioner.md#gitlab"
            ),
        }
    if host == "gerrit":
        contract = GERRIT_ROLE_CONTRACTS[role].to_dict()
        return {
            "kind": "gerrit_unsupported",
            "title": "Gerrit 尚不支持自动创建身份",
            "steps": [
                "准备独立的 service account 和 HTTP credentials。",
                "adjudicator 只投票 Verified 并评论，不能 Submit。",
                "merger 拥有 Submit 权限，但不是 Verified 投票者。",
                "Gerrit 没有 App Manifest、安装回调或令牌交换，本页不会伪造这些流程。",
            ],
            "contract": contract,
            "limitations": _contract_limitations(contract),
            "capabilities": GERRIT_CAPABILITIES.to_dict(),
            "no_github_app": True,
            "docs_url": (
                "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/"
                "docs/design/hosts/identity-provisioner.md#gerrit"
            ),
        }
    if host == "unknown":
        return {
            "kind": "unknown_host",
            "title": "未检测到受支持的托管平台",
            "steps": [
                "请先为当前检出配置 git remote（GitHub、GitLab 或 Gerrit）。",
                "本地控制台不会在未知平台上伪造 GitHub App 或安装流程。",
            ],
            "limitations": [],
            "capabilities": {},
            "no_github_app": True,
            "docs_url": (
                "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/"
                "docs/design/hosts/identity-provisioner.md"
            ),
        }
    return None


def _default_environment_sync_status(host: str) -> dict[str, Any]:
    available = host == "github"
    return {
        "schema": ENVIRONMENT_SYNC_STATUS_SCHEMA,
        "host": host,
        "repository": None,
        "environment": "admission",
        "deployment_branch": None,
        "state": "unavailable" if not available else "unknown",
        "status": "unavailable" if not available else "unknown",
        "available": available,
        "can_preview": False,
        "can_confirm": False,
        "requires_local_github_auth": available,
        "preview_required": True,
        "verified": False,
        "protected": False,
        "protection_claimed": False,
        "secret_names": list(ADMISSION_SECRET_NAMES),
        "secret_mapping": [],
        "available_secret_names": [],
        "missing_secret_names": list(ADMISSION_SECRET_NAMES),
        "required_missing_secret_names": list(ADMISSION_SECRET_NAMES),
        "variables": [],
        "variable_names": [],
        "blockers": [],
        "last_sync": None,
    }


def build_setup_identity(
    context: UiContext,
    protection: Mapping[str, Any],
    reviewers: Mapping[str, Any],
    *,
    host: str = "unknown",
    identity_records: Mapping[str, Any] | None = None,
    environment_sync: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    apps = _parse_apps(context.root / "root" / "apps.yaml")
    by_role = {str(app.get("role")): app for app in apps if app.get("role")}
    records = identity_records if isinstance(identity_records, Mapping) else {}
    host_capabilities = {
        "github": GITHUB_CAPABILITIES.to_dict(),
        "gitlab": GITLAB_CAPABILITIES.to_dict(),
        "gerrit": GERRIT_CAPABILITIES.to_dict(),
    }.get(host, {})
    create_labels = {"adjudicator": "创建准入身份", "merger": "创建合并身份"}
    cards: list[dict[str, Any]] = []
    for role in APP_ROLES:
        base = _app_identity(by_role.get(role), role)
        record = records.get(role)
        record = record if isinstance(record, Mapping) else {}
        result = record.get("result")
        result = result if isinstance(result, Mapping) else {}
        metadata = result.get("metadata")
        metadata = metadata if isinstance(metadata, Mapping) else {}
        provisioner_status = str(result.get("status") or "")
        pending_callback = bool(record.get("pending_callback"))
        local_status = str(base["status"])
        blockers: list[str] = []
        for item in result.get("blockers") or []:
            text = str(item).strip()
            if text and text not in blockers:
                blockers.append(text)
        apps_error = record.get("apps_error")
        if isinstance(apps_error, str) and apps_error:
            blockers.append(apps_error)
        status = local_status
        if host == "github":
            if provisioner_status and provisioner_status != "missing":
                if (
                    provisioner_status in {"consent_pending", "created"}
                    and not pending_callback
                ):
                    status = "error"
                    blockers.append(
                        "授权/安装回调事务已失效（本地控制台可能已重启）；请重新创建身份。"
                    )
                else:
                    status = provisioner_status
            if (
                provisioner_status not in {"created", "installed", "verified"}
                and local_status == "template"
            ):
                blockers.append(
                    "root/apps.yaml 仍是模板占位；模板占位不会当作已安装 App。"
                )
            if (
                provisioner_status not in {"consent_pending", "created", "installed", "verified"}
                and local_status == "missing"
            ):
                blockers.append("尚未创建该身份。")
            if (
                not provisioner_status
                and local_status == "registered"
            ):
                blockers.append(
                    "root/apps.yaml 有本地登记，但没有通过身份创建回调验证；不会声称已安装或已验证。"
                )
        elif host == "gitlab":
            blockers.append(
                "GitLab 尚不支持本地控制台自动创建身份；请按指南手动配置 bot、token、webhook 和受保护变量。"
            )
        elif host == "gerrit":
            blockers.append(
                "Gerrit 身份创建不受支持；没有 App Manifest、安装回调或令牌交换。"
            )
        else:
            blockers.append(
                "未检测到受支持的托管平台 remote（GitHub/GitLab/Gerrit）；请先配置 git remote。"
            )
        slug = str(metadata.get("app_slug") or base.get("slug") or "")
        app_id = metadata.get("app_id") or base.get("app_id")
        installation_id = (
            result.get("installation_id") or base.get("installation_id")
        )
        repository_full = str(metadata.get("repository") or context.repo or "")
        repository_owner = (
            repository_full.split("/", 1)[0] if "/" in repository_full else ""
        )
        app_owner = str(metadata.get("app_owner") or "")
        created_owner_kind = str(metadata.get("owner_kind") or "")
        owner_mismatch = bool(
            app_owner and repository_owner and app_owner != repository_owner
        )
        if owner_mismatch:
            owner_text = (
                f"个人账号 {app_owner}"
                if created_owner_kind == "user"
                else f"组织 {app_owner}"
                if created_owner_kind == "organization"
                else f"账号 {app_owner}"
            )
            blockers.append(
                f"当前 App {slug or app_id} 创建在{owner_text} 下，但目标仓库属于 "
                f"{repository_owner}；该 App 无法安装到目标仓库。请删除这个建在错误账号下的 "
                f"App，然后点击“重新创建并替换 App”，在弹窗选择在组织 {repository_owner} 下创建。"
            )
        create_label = create_labels[role]
        guidance = _identity_host_guidance(host, role)
        next_action: dict[str, Any] | None
        replace_action: dict[str, Any] | None = None
        recover_action: dict[str, Any] | None = None
        if host == "github":
            if status == "consent_pending":
                next_action = {
                    "kind": "begin",
                    "label": "继续创建身份",
                    "role": role,
                }
            elif status == "created" and pending_callback and result.get("consent_url"):
                next_action = {
                    "kind": "external",
                    "label": "打开 GitHub 完成安装",
                    "url": result.get("consent_url"),
                }
            elif (
                status in {"missing", "template", "error"}
                or provisioner_status in {"consent_pending", "created"}
            ):
                next_action = {
                    "kind": "begin",
                    "label": create_label,
                    "role": role,
                }
            elif status in {"installed", "verified", "registered"}:
                next_action = {
                    "kind": "anchor",
                    "label": (
                        "已完成：配置 admission 环境"
                        if status == "verified"
                        else "下一步：配置 admission 环境"
                    ),
                    "target": "identity-environment",
                }
            else:
                next_action = {
                    "kind": "begin",
                    "label": create_label,
                    "role": role,
                }
            if host == "github" and str(status) != "verified":
                replace_action = {
                    "kind": "begin",
                    "label": "重新创建并替换 App（改用组织/其他账号）",
                    "role": role,
                }
            if owner_mismatch and repository_owner:
                replace_action = {
                    "kind": "begin",
                    "label": f"重新创建并替换 App（在组织 {repository_owner} 下创建）",
                    "role": role,
                }
                recover_action = {
                    "kind": "recover",
                    "label": "一键修复：恢复已提交的组织 App 登记（推荐）",
                    "role": role,
                }
                next_action = recover_action
            if next_action["kind"] == "begin":
                source_status = provisioner_status or local_status
                if source_status == "registered":
                    # Legacy local registration still falls back to creation
                    # only when no provisioner record exists; keep the user
                    # informed instead of silently duplicating the App.
                    next_action = {
                        "kind": "anchor",
                        "label": "下一步：配置 admission 环境",
                        "target": "identity-environment",
                    }
        elif guidance is not None:
            next_action = {
                "kind": "docs",
                "label": (
                    "打开 GitLab 身份指南"
                    if host == "gitlab"
                    else "查看 Gerrit 身份限制"
                    if host == "gerrit"
                    else "打开身份接入文档"
                ),
                "url": guidance.get("docs_url"),
            }
        else:
            next_action = None
        secret_refs = result.get("secret_refs")
        secret_refs = (
            dict(secret_refs) if isinstance(secret_refs, Mapping) else {}
        )
        github_guide = None
        if host == "github":
            repository = str(context.repo)
            homepage = f"https://github.com/{repository}"
            app_name = github_app_name(repository, role)
            github_guide = {
                "app_name": app_name,
                "homepage_url": homepage,
                "install_repository": repository,
                "steps": [
                    "点击主按钮后先在弹窗选择创建位置（组织仓库必须选“在组织下创建”）；随后会在新标签页打开 GitHub，原页面保持不变。",
                    f"在 GitHub 页面确认 GitHub App name 为 {app_name}，Homepage URL 为 {homepage}，然后点击 Create GitHub App。",
                    f"在安装页点击 Install，选择 Only select repositories → {repository} → Install。",
                    "回到本页等待状态更新；不要在 Create/Install 过程中重启本地控制台。",
                ],
            }
        non_github_handoff: dict[str, Any] = {
            "environment": (
                "deployment secret manager / protected variable"
                if host == "gitlab"
                else "unsupported"
            ),
            "names": [],
            "private_key_in_browser": False,
            "note": "凭据只存入平台的 protected variable 或部署 secret manager；页面不接收私钥或 token。",
            "secret_refs": secret_refs,
            "stored_locally": bool(secret_refs),
        }
        card = {
            **base,
            "slug": slug,
            "app_id": app_id,
            "installation_id": installation_id,
            "app_owner": app_owner or None,
            "created_owner_kind": created_owner_kind or None,
            "owner_mismatch": owner_mismatch,
            "status": status,
            "local_status": local_status,
            "provisioner_status": provisioner_status or None,
            "verification": "verified" if status == "verified" else "unverified",
            "verified": status == "verified",
            "installed": status in {"installed", "verified"},
            "pending_callback": pending_callback,
            "blockers": blockers,
            "next_action": next_action,
            "replace_action": replace_action,
            "recover_action": recover_action,
            "create_label": create_label,
            "host": host,
            "host_capabilities": host_capabilities,
            "guidance": guidance,
            "github_guide": github_guide,
            "secret_refs": secret_refs,
            "install_url": base["install_url"] if host == "github" else None,
            "install_docs": (
                base["install_docs"]
                if host == "github"
                else (guidance.get("docs_url") if guidance else None)
            ),
            "permissions": [
                grant.to_dict() for grant in role_profile(role).required
            ],
            "host_permissions": (
                dict(github_permissions_for_role(role))
                if host == "github"
                else (
                    GITLAB_ROLE_CONTRACTS[role].to_dict()
                    if host == "gitlab"
                    else (
                        GERRIT_ROLE_CONTRACTS[role].to_dict()
                        if host == "gerrit"
                        else {}
                    )
                )
            ),
            "apps_recorded": bool(record.get("apps_recorded")),
            "secret_handoff": (
                {
                    **base["secret_handoff"],
                    "secret_refs": secret_refs,
                    "stored_locally": bool(secret_refs),
                }
                if host == "github"
                else non_github_handoff
            ),
        }
        cards.append(card)
    if host == "github":
        status_by_role = {str(card.get("role")): str(card.get("status")) for card in cards}
        complete = {"installed", "verified"}
        both_installed = all(
            status_by_role.get(role) in complete for role in APP_ROLES
        )
        if not both_installed:
            for card in cards:
                role = str(card.get("role"))
                if card.get("status") not in complete:
                    continue
                missing = next(
                    (
                        other
                        for other in APP_ROLES
                        if other != role and status_by_role.get(other) not in complete
                    ),
                    None,
                )
                if missing is not None:
                    card["next_action"] = {
                        "kind": "anchor",
                        "label": (
                            "下一步：创建合并身份"
                            if missing == "merger"
                            else "下一步：创建准入身份"
                        ),
                        "target": f"identity-app-{missing}",
                    }
    registered = sum(1 for card in cards if card["local_status"] == "registered")
    environment_check = (protection.get("checks") or {}).get("environment")
    environment_status = "skip"
    if isinstance(environment_check, Mapping):
        environment_status = str(environment_check.get("status") or "skip")
    reviewers_assurance = str(
        reviewers.get("assurance") or reviewer_onboarding.DEFAULT_ASSURANCE
    )
    if reviewers_assurance not in reviewer_onboarding.ASSURANCE_SEATS:
        reviewers_assurance = str(reviewer_onboarding.DEFAULT_ASSURANCE)
    seats = []
    for row in reviewers.get("seats") or []:
        if not isinstance(row, Mapping):
            continue
        state = str(row.get("state") or "identity_pending")
        seat_name = str(row.get("seat") or "reviewer")
        commands = []
        next_action = row.get("next_action")
        if state != "ready" and isinstance(next_action, str):
            if not re.search(r"ch reviewer (?:add|setup)", next_action):
                commands.append(next_action)
        seats.append(
            {
                "seat": row.get("seat"),
                "label": str(
                    row.get("label") or _reviewer_seat_label(seat_name, reviewers_assurance)
                ),
                "agent": row.get("agent"),
                "principal": row.get("principal"),
                "owner": row.get("owner"),
                "vendor": row.get("vendor"),
                "model_family": row.get("model_family"),
                "framework": row.get("framework"),
                "context": row.get("context"),
                "execution": row.get("execution"),
                "signing": row.get("signing"),
                "state": state,
                "public_key_state": "present" if row.get("key_present") else "missing",
                "valid": bool(row.get("valid")),
                "key_id": row.get("key_id"),
                "errors": list(row.get("errors") or []),
                "commands": commands,
            }
        )
    reviewer_count = reviewers.get("reviewer_count")
    if not isinstance(reviewer_count, int) or isinstance(reviewer_count, bool) or reviewer_count <= 0:
        reviewer_count = len(seats) or len(
            reviewer_onboarding.ASSURANCE_SEATS.get(
                reviewers_assurance, reviewer_onboarding.SEATS
            )
        )
    required_seats = reviewers.get("required_seats")
    if not isinstance(required_seats, int) or isinstance(required_seats, bool) or required_seats <= 0:
        required_seats = reviewer_count
    sync_document = (
        dict(environment_sync)
        if isinstance(environment_sync, Mapping)
        else _default_environment_sync_status(host)
    )
    sync_secret_names = [
        str(name)
        for name in sync_document.get("secret_names") or []
        if isinstance(name, str) and name
    ] or list(ADMISSION_SECRET_NAMES)
    sync_variable_names = [
        str(name)
        for name in sync_document.get("variable_names") or []
        if isinstance(name, str) and name
    ]
    settings_url = None
    if "/" in context.repo:
        owner, repo_name = context.repo.split("/", 1)
        if owner and repo_name:
            settings_url = (
                f"https://github.com/{owner}/{repo_name}/settings/environments"
            )
    return {
        "schema": SETUP_IDENTITY_SCHEMA,
        "host": host,
        "host_capabilities": host_capabilities,
        "apps": cards,
        "apps_status": {
            "required": len(APP_ROLES),
            "registered": registered,
            "template": sum(
                1 for card in cards if card["local_status"] == "template"
            ),
            "missing": sum(
                1 for card in cards if card["local_status"] == "missing"
            ),
            "consent_pending": sum(
                1 for card in cards if card["status"] == "consent_pending"
            ),
            "created": sum(1 for card in cards if card["status"] == "created"),
            "installed": sum(
                1 for card in cards if card["status"] == "installed"
            ),
            "verified": sum(1 for card in cards if card["status"] == "verified"),
            "error": sum(1 for card in cards if card["status"] == "error"),
        },
        "environment": {
            "id": "admission",
            "name": "admission",
            "status": (
                "verified"
                if environment_status == "pass"
                else "blocked"
                if environment_status == "fail"
                else "unverified"
            ),
            "verified": environment_status == "pass",
            "check_detail": (
                environment_check.get("detail")
                if isinstance(environment_check, Mapping)
                else None
            ),
            "deployment_branch": "main",
            "admin_bypass": "must_be_disabled",
            "secret_names": sync_secret_names,
            "variable_names": sync_variable_names,
            "variables": [
                dict(item)
                for item in sync_document.get("variables") or []
                if isinstance(item, Mapping)
            ],
            "docs": ADMISSION_DOCS,
            "settings_url": settings_url,
            "checklist": [
                {"id": "branch", "label": "Deployment branch 只允许 main"},
                {"id": "bypass", "label": "管理员不能绕过（no admin bypass）"},
                {
                    "id": "secrets",
                    "label": (
                        f"写入 {len(sync_secret_names)} 个 CHANGE_HARNESS_* "
                        "environment secrets"
                    ),
                },
            ],
            "next_action": {
                "kind": "external" if settings_url else "docs",
                "label": "打开 GitHub 环境设置" if settings_url else "打开环境文档",
                "url": settings_url or ADMISSION_DOCS,
            },
            "sync": sync_document,
        },
        "reviewers": {
            "overall_state": reviewers.get("overall_state"),
            "ready": bool(reviewers.get("ready")),
            "valid": bool(reviewers.get("valid")),
            "plan_present": bool(reviewers.get("plan_present")),
            "plan_path": reviewers.get("plan_path"),
            "plan_error": reviewers.get("plan_error"),
            "error": reviewers.get("error"),
            "errors": list(reviewers.get("errors") or []),
            "warnings": list(reviewers.get("warnings") or []),
            "assurance": reviewers_assurance,
            "reviewer_count": reviewer_count,
            "required_seats": required_seats,
            "seat_count": len(seats),
            "dual_supported": True,
            "single_supported": False,
            "c0_blocked": reviewers_assurance == "dual",
            "c0_requires_triple": True,
            "limitation": str(
                reviewers.get("limitation") or _reviewer_limitation(reviewers_assurance)
            ),
            "seats": seats,
            "next_action": {
                "kind": "docs",
                "label": "打开 reviewer 接入文档",
                "url": REVIEWER_DOCS,
            },
        },
        "order": ["adjudicator", "merger", "environment", "reviewers"],
        "refresh_command": "ch protection refresh",
        "protected": False,
        "note": (
            "此步骤按主平台适配器创建身份并交接；模板占位不是已安装 App，"
            "回调未成功前不会声称已安装或已验证，也不会声称保护已生效。"
        ),
    }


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
    registered = {
        str(app.get("role"))
        for app in apps
        if _app_registration_state(app) == "registered"
    }
    return registered.issuperset(APP_ROLES)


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
        state = _app_registration_state(app)
        items.append(
            {
                "id": f"app:{app.get('role') or app.get('slug') or 'unknown'}",
                "kind": "app",
                "name": str(app.get("slug") or app.get("role") or "app"),
                "status": "template" if state == "template" else "present",
                "app_id": app.get("app_id"),
                "installation_id": app.get("installation_id"),
                "role": app.get("role"),
                "key_rotated_at": app.get("key_rotated_at"),
                "source": "root/apps.yaml",
                "note": (
                    "template placeholders remain; this is not an installed App"
                    if state == "template"
                    else "present in the root inventory; remote verification is skipped"
                ),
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


CiBindingActionError = ci_binding_module.CiBindingError


def build_ci_binding(
    entry: workspace_module.RepoEntry,
    *,
    state_dir: Path | str | None = None,
    transport: Any = None,
    token_provider: Any = None,
    head_sha: str | None = None,
    observer: Any = None,
    context: UiContext | None = None,
) -> dict[str, Any]:
    """Host-neutral CI binding view with optional injected check-run observation."""

    root = Path(entry.path)
    try:
        return ci_binding_module.build_ci_binding(
            entry,
            state_dir=state_dir,
            transport=transport,
            token_provider=token_provider,
            head_sha=head_sha,
            observer=observer,
            context=context,
        )
    except CiBindingActionError as exc:
        return _error(exc.code, _redact(exc.message, root))
    except Exception as exc:  # noqa: BLE001 - the endpoint returns an error document
        return _error("ui.ci_binding.failed", _redact(exc, root))


def preview_ci_binding_action(
    entry: workspace_module.RepoEntry,
    payload: Mapping[str, Any],
    *,
    state_dir: Path | str | None = None,
) -> dict[str, Any]:
    root = Path(entry.path)
    try:
        return ci_binding_module.preview_ci_binding(
            entry, payload, state_dir=state_dir
        )
    except CiBindingActionError as exc:
        raise CiBindingActionError(exc.code, _redact(exc.message, root)) from None
    except Exception as exc:  # noqa: BLE001 - safe action failure
        raise CiBindingActionError(
            "ui.ci_binding.failed",
            f"CI binding preview failed ({exc.__class__.__name__})",
        ) from None


def resolve_ci_binding_action(
    entry: workspace_module.RepoEntry,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    root = Path(entry.path)
    try:
        return ci_binding_module.resolve_ci_binding(entry, payload)
    except CiBindingActionError as exc:
        raise CiBindingActionError(exc.code, _redact(exc.message, root)) from None
    except Exception as exc:  # noqa: BLE001 - safe action failure
        raise CiBindingActionError(
            "ui.ci_binding.failed",
            f"CI binding request could not be validated ({exc.__class__.__name__})",
        ) from None


def confirm_ci_binding_action(
    entry: workspace_module.RepoEntry,
    binding: Mapping[str, Any],
    *,
    state_dir: Path | str,
) -> dict[str, Any]:
    root = Path(entry.path)
    try:
        return ci_binding_module.confirm_ci_binding(
            entry, binding, state_dir=state_dir
        )
    except CiBindingActionError as exc:
        raise CiBindingActionError(exc.code, _redact(exc.message, root)) from None
    except Exception as exc:  # noqa: BLE001 - safe action failure
        raise CiBindingActionError(
            "ui.ci_binding.failed",
            f"CI binding write failed ({exc.__class__.__name__})",
        ) from None


def ci_binding_preview_plan(
    binding: Mapping[str, Any],
) -> "PreviewPlan":
    return PreviewPlan(
        writes=(),
        digest=ci_binding_module.binding_digest(binding),
        branch=str(binding.get("branch") or ""),
    )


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
    elif any(status == "pending_verification" for status in statuses):
        status = "pending_verification"
    else:
        status = "todo"
    current = next((task for task in tasks if task["status"] != "done"), None)
    return {
        "id": identifier,
        "title": title,
        "status": status,
        "tasks": tasks,
        "current_task": current["id"] if current else None,
        "task_progress": _task_progress(tasks),
    }


def _task_progress(tasks: list[dict[str, Any]]) -> dict[str, int]:
    counts = {
        "total": len(tasks),
        "done": 0,
        "pending_verification": 0,
        "needs_operator": 0,
        "blocked": 0,
        "todo": 0,
        "doing": 0,
    }
    for task in tasks:
        key = str(task.get("status") or "todo")
        if key == "done":
            counts["done"] += 1
        elif key == "pending_verification":
            counts["pending_verification"] += 1
        elif key == "blocked":
            counts["blocked"] += 1
        elif key == "needs_operator":
            counts["needs_operator"] += 1
        elif key == "doing":
            counts["doing"] += 1
        else:
            counts["todo"] += 1
    return counts


def _phase_task_action_priority(task: Mapping[str, Any]) -> int:
    status = str(task.get("status") or "todo")
    if status == "blocked":
        return 0
    if status == "doing":
        return 1
    if status == "needs_operator":
        return 2
    if status == "pending_verification":
        return 3
    if status == "todo":
        return 4
    return 5


def code_pr_admission_status(root: Path, repo: str) -> dict[str, Any]:
    """Read the R1/R2 canary evidence that proves routine code PRs are usable."""

    try:
        from ..hosts.protection import repo_key, state_root
        path = state_root() / "repos" / repo_key(root, repo) / "canary.json"
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        report = {}
    r1 = report.get("r1") if isinstance(report, dict) else None
    r2 = report.get("r2") if isinstance(report, dict) else None
    r1_ok = isinstance(r1, dict) and r1.get("status") == "pass"
    r2_ok = isinstance(r2, dict) and r2.get("status") == "pass"
    r1_pr = r1.get("pr") if isinstance(r1, dict) else None
    r2_pr = r2.get("pr") if isinstance(r2, dict) else None
    ready = r1_ok and r2_ok
    if ready and isinstance(r1, dict) and isinstance(r2, dict):
        label = "R1 / R2 全自动合库已实测可用"
        detail = (
            f"R1 tests PR #{r1_pr} 与 R2 source PR #{r2_pr} 都已通过双席 reviewer "
            "签名 attestation、admission gate 与 Merger 自动合并。"
            "个人仓库未启用 GitHub merge queue；规则集已要求 PR 分支在合并前保持最新。"
            + (
                f" C0 Root approval 成功路径也已验证（PR #{report.get('c0_approved', {}).get('pr')} 已合并）。"
                if isinstance(report.get("c0_approved"), dict)
                and report["c0_approved"].get("status") == "pass"
                else ""
            )
        )
    else:
        missing = []
        if not r1_ok:
            missing.append("R1")
        if not r2_ok:
            missing.append("R2")
        label = "R1 / R2 自动合库待验证"
        detail = (
            f"尚未取得真实 {' / '.join(missing)} canary 通过记录；普通代码 PR 仍需等待完成。"
        )
    return {
        "status": "ready" if ready else "pending",
        "label": label,
        "detail": detail,
        "r1": r1 if isinstance(r1, dict) else None,
        "r2": r2 if isinstance(r2, dict) else None,
    }


def _setup_progress(
    phases: list[dict[str, Any]], current: dict[str, Any] | None
) -> dict[str, Any]:
    """Summarise setup for the page header: counts, message and one next action.

    The page must answer “where am I and what should I do next?” without asking
    the user to inspect terminal commands or infer whether local files count as
    verified. ``pending_verification`` is a first-class state: configuration is
    present locally but a fresh protection snapshot has not confirmed it.
    """

    counts = {
        "total": 0,
        "done": 0,
        "pending_verification": 0,
        "needs_operator": 0,
        "automation_pending": 0,
        "blocked": 0,
        "todo": 0,
        "doing": 0,
    }
    selected_phase: dict[str, Any] | None = None
    selected_task: dict[str, Any] | None = None
    for phase in phases:
        incomplete: list[tuple[int, dict[str, Any]]] = []
        for index, task in enumerate(phase.get("tasks", [])):
            key = str(task.get("status") or "todo")
            action = task.get("action") or {}
            if (
                key == "needs_operator"
                and isinstance(action, Mapping)
                and action.get("kind") == "automation_pending"
            ):
                key = "automation_pending"
            counts["total"] += 1
            if key in counts:
                counts[key] += 1
            else:
                counts["todo"] += 1
            if key != "done":
                incomplete.append((index, task))
        # Next action belongs to the earliest phase that still has work. Inside
        # that phase, actionable/blocked tasks win over tasks that only await a
        # protection refresh, while the authored order breaks ties.
        if incomplete and selected_phase is None:
            selected_phase = phase
            selected_task = min(
                incomplete,
                key=lambda item: (_phase_task_action_priority(item[1]), item[0]),
            )[1]
    next_step: dict[str, Any] | None = None
    if selected_task is not None and selected_phase is not None:
        next_step = {
            "phase_id": selected_phase.get("id"),
            "task_id": selected_task.get("id"),
            "title": selected_task.get("title"),
            "why": selected_task.get("why"),
            "detail": selected_task.get("detail"),
            "status": selected_task.get("status"),
            "action": selected_task.get("action"),
        }
    configured = (
        counts["done"] + counts["pending_verification"] + counts["needs_operator"]
        + counts["blocked"] + counts["doing"]
    )
    action_remaining = (
        counts["needs_operator"] + counts["automation_pending"]
        + counts["blocked"] + counts["doing"] + counts["todo"]
    )
    if counts["total"] and counts["done"] == counts["total"]:
        headline = "接入步骤已全部完成"
        summary = "所有步骤都已由保护快照确认；请查看保护详情和证据。"
    elif counts["pending_verification"] and not action_remaining:
        headline = "本地配置已写入，等待保护检查确认"
        summary = (
            f"已完成 {counts['done']} / {counts['total']} 项；"
            f"其余 {counts['pending_verification']} 项在本地已就绪，"
            "运行保护检查后才能确认并推进到“已受保护”。"
        )
    elif counts["pending_verification"]:
        headline = "接入尚未完成"
        summary = (
            f"已完成 {counts['done']} / {counts['total']} 项；其中 "
            f"{counts['pending_verification']} 项已配置、等待保护检查确认，"
            f"{action_remaining} 项还需要处理。"
        )
    else:
        headline = "接入尚未完成"
        parts = [f"已完成 {counts['done']} / {counts['total']} 项"]
        details: list[str] = []
        if counts["needs_operator"]:
            details.append(f"{counts['needs_operator']} 项需要你操作")
        if counts["automation_pending"]:
            details.append(f"{counts['automation_pending']} 项等待工具自动验证")
        if counts["blocked"]:
            details.append(f"{counts['blocked']} 项受阻")
        if counts["todo"] or counts["doing"]:
            details.append(f"{counts['todo'] + counts['doing']} 项待开始")
        summary = "；".join(parts + details) + "。"
    return {
        "counts": counts,
        "configured": configured,
        "remaining": counts["total"] - counts["done"],
        "label": headline,
        "summary": summary,
        "current_phase": current.get("id") if current else None,
        "next_step": next_step,
    }


def build_protection(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    _context, document = _protection_context(entry)
    return document


class ProtectionRefreshError(ValueError):
    """A safe, browser-facing protection refresh failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def refresh_protection_action(entry: workspace_module.RepoEntry) -> dict[str, Any]:
    """Run the local protection observation and return the refreshed view.

    This writes only the bounded local observation snapshot outside the
    repository. It never returns tokens or secret values and never claims that
    a failed or skipped check passed.
    """

    try:
        result = protection_cli.refresh(entry.path, entry.full_name)
    except Exception as exc:  # noqa: BLE001 - safe action boundary
        detail = str(exc).strip().splitlines()[0][:240] if str(exc).strip() else exc.__class__.__name__
        raise ProtectionRefreshError(
            "ui.protection.refresh_failed",
            f"保护检查未能完成：{detail}",
        ) from exc
    document = build_protection(entry)
    return {
        "schema": "change-harness/ui-protection-refresh/v0.1",
        "ok": True,
        "protection": document,
        "snapshot": result.get("snapshot") or document.get("snapshot"),
        "generated_at": _now(),
    }


def start_canary_run_action(context: UiContext) -> dict[str, Any]:
    """Start the background positive/negative canary runner for one repository."""

    try:
        return start_canary_run(context.root, context.repo)
    except CanaryRunError as exc:
        raise SetupActionError("ui.canary.start_failed", str(exc)) from exc


def _overview_next_action(
    setup: Mapping[str, Any] | None, state: str
) -> dict[str, str] | None:
    if (
        not isinstance(setup, Mapping)
        or state in {protection_module.STATE_PROTECTED, "self-hosted"}
    ):
        return None
    current_phase = str(setup.get("current_phase") or "")
    if current_phase == "prepare":
        return {
            "label": "下一步：完成接入准备",
            "detail": "先确认验证命令并生成接入配置；准备完成后才创建两个 App 身份。",
            "target": "setup",
            "kind": "navigate",
        }
    if current_phase == "root":
        return {
            "label": "下一步：完成 Root 与密钥",
            "detail": "在终端完成 root 签名与验证，并确认 Keychain/密钥材料；UI 只读展示结果。",
            "target": "setup",
            "kind": "navigate",
        }
    if current_phase == "verify":
        progress = setup.get("progress")
        next_step = progress.get("next_step") if isinstance(progress, Mapping) else None
        if isinstance(next_step, Mapping):
            action = next_step.get("action")
            action_kind = str(action.get("kind") or "") if isinstance(action, Mapping) else ""
            task_status = str(next_step.get("status") or "")
            if task_status == "blocked" or action_kind == "automation_pending":
                return {
                    "label": f"当前受阻：{next_step.get('title') or '启用 required check'}",
                    "detail": str(
                        next_step.get("detail")
                        or "验证阶段存在工具侧/授权阻塞，当前无需你在页面操作。"
                    ),
                    "button_label": "查看阻塞详情",
                    "target": "setup",
                    "kind": "inspect",
                }
            title = str(next_step.get("title") or "").strip()
            if title:
                return {
                    "label": f"下一步：{title}",
                    "detail": str(
                        next_step.get("detail")
                        or "完成当前验证任务后重新检查保护状态。"
                    ),
                    "target": "setup",
                    "kind": "navigate",
                }
        return {
            "label": "下一步：完成验证与保护检查",
            "detail": "启用 required check、运行正/反 canary，并生成新的保护快照。",
            "target": "setup",
            "kind": "navigate",
        }
    identity = setup.get("identity")
    if not isinstance(identity, Mapping):
        return None
    progress = setup.get("progress")
    next_identity_step = (
        progress.get("next_step") if isinstance(progress, Mapping) else None
    )
    if isinstance(next_identity_step, Mapping):
        title = str(next_identity_step.get("title") or "").strip()
        detail = str(next_identity_step.get("detail") or "").strip()
        if title:
            return {
                "label": f"下一步：{title}",
                "detail": detail or "按身份与凭据步骤完成当前任务。",
                "target": "setup",
                "kind": "navigate",
            }
    apps = [item for item in identity.get("apps") or [] if isinstance(item, Mapping)]
    if any(str(item.get("status")) not in {"installed", "verified"} for item in apps):
        return {
            "label": "下一步：完成 App 身份创建与安装",
            "detail": "先创建并安装 adjudicator 和 merger 两个独立身份；缺一个都不能进入环境同步。",
            "target": "setup",
            "kind": "navigate",
        }
    environment = identity.get("environment")
    if isinstance(environment, Mapping):
        sync = environment.get("sync")
        sync_map = sync if isinstance(sync, Mapping) else {}
        last_sync = sync_map.get("last_sync")
        last_sync_status = (
            str(last_sync.get("status") or "")
            if isinstance(last_sync, Mapping)
            else ""
        )
        required_missing = sync_map.get("required_missing_secret_names")
        app_synced = last_sync_status in {"partial", "synced"} and not required_missing
        if (
            not app_synced
            and str(environment.get("status") or "") not in {"verified", "synced"}
            and str(sync_map.get("status") or "") in {"ready", "partial", "planned"}
        ):
            return {
                "label": "下一步：同步 admission 环境密钥",
                "detail": "两个 App 已安装。预览并同步 admission environment secrets；浏览器不会显示 secret 值。",
                "target": "setup",
                "kind": "navigate",
            }
    reviewers = identity.get("reviewers")
    if isinstance(reviewers, Mapping):
        next_action = reviewers.get("next_action")
        if isinstance(next_action, Mapping) and next_action.get("kind") == "docs":
            return {
                "label": "下一步：配置 reviewer",
                "detail": "登记 reviewer 计划与公钥；PPTForge 需要双席或三席自动评审。",
                "target": "setup",
                "kind": "navigate",
            }
    return {
        "label": "下一步：运行保护检查",
        "detail": "完成剩余接入步骤后重新检查保护状态。",
        "target": "setup",
        "kind": "navigate",
    }


def build_overview(
    entry: workspace_module.RepoEntry,
    *,
    setup: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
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

    next_action = _overview_next_action(setup, state)
    primary_action = (
        {
            "label": str(next_action["label"]),
            "target": str(next_action["target"]),
            "kind": str(next_action["kind"]),
        }
        if next_action is not None
        else _overview_action(display_state)
    )
    return {
        "schema": "change-harness/overview/v0.1",
        "repo": entry.to_document(redact_path=True),
        "state": state,
        "display_state": display_state,
        "state_line": state_line,
        "primary_action": primary_action,
        "next_action_detail": next_action.get("detail") if next_action else None,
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
REVIEWER_ACTION_SCHEMA = "change-harness/ui-reviewer-action/v0.1"
REVIEWER_PLAN_KEYS = frozenset(
    {"schema", "assurance", "reviewer_count", "seat_count", "target_risk", "seats"}
)
REVIEWER_SEAT_PLAN_KEYS = frozenset(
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
        "provider",
        "runner_location",
        "provider_config",
        "enterprise_id",
        "agent_id",
        "session_id",
        "workspace_id",
        "internet_environment",
    }
)
REVIEWER_PUBLIC_KEY_ENTRY_KEYS = frozenset({"seat", "public_key"})


def _reviewer_seat_label(seat: str, assurance: str) -> str:
    return REVIEWER_SEAT_TITLES.get(seat, seat)


def _reviewer_limitation(assurance: str) -> str:
    return (
        "默认 triple（3 个独立评审席）；可选择 dual（2 个自动评审席，R2 最低 2 席 / 2-of-2）。"
        "C0 仍需要 3 个独立评审席与 root（3-of-3），因此 dual 模式下 C0 受阻；R3 也需要 triple。"
        "single 未受支持；即使未来支持也仅限 R1/pilot，不能用于 R2。"
    )


def _reviewer_summary(context: UiContext) -> dict[str, Any]:
    """Return reviewer seat state without keys, tokens, or private material."""

    default_assurance = str(reviewer_onboarding.DEFAULT_ASSURANCE)
    default_count = len(reviewer_onboarding.SEATS)
    try:
        status = reviewer_onboarding.reviewer_status(context.root)
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        return {
            "schema": "change-harness/ui-reviewers/v0.1",
            "assurance": default_assurance,
            "reviewer_count": default_count,
            "required_seats": default_count,
            "dual_supported": True,
            "single_supported": False,
            "c0_blocked": False,
            "c0_requires_triple": True,
            "limitation": _reviewer_limitation(default_assurance),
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
    plan_assurance: str | None = None
    if plan_path.is_file() and not plan_path.is_symlink():
        try:
            plan_document = json.loads(plan_path.read_text(encoding="utf-8-sig"))
            if (
                isinstance(plan_document, dict)
                and plan_document.get("schema") == reviewer_onboarding.PLAN_SCHEMA
                and isinstance(plan_document.get("seats"), list)
            ):
                raw_assurance = plan_document.get("assurance")
                if raw_assurance in {"dual", "triple"}:
                    plan_assurance = str(raw_assurance)
                for item in plan_document["seats"]:
                    if not isinstance(item, dict):
                        continue
                    seat = item.get("seat")
                    if not isinstance(seat, str):
                        continue
                    plan_seats[seat] = {
                        "owner": str(item.get("owner") or ""),
                        "agent": str(item.get("agent") or ""),
                        "principal": str(item.get("principal") or ""),
                        "vendor": str(item.get("vendor") or ""),
                        "model_family": str(item.get("model_family") or ""),
                        "framework": str(item.get("framework") or ""),
                        "context": str(item.get("context") or ""),
                        "execution": str(item.get("execution") or ""),
                        "signing": str(item.get("signing") or ""),
                        "provider": str(item.get("provider") or ""),
                        "runner_location": str(item.get("runner_location") or ""),
                    }
        except (OSError, ValueError):
            plan_error = "reviewer plan is not valid JSON; ignored"
    assurance = str(status.get("assurance") or plan_assurance or default_assurance)
    if assurance not in {"dual", "triple"}:
        assurance = default_assurance
    raw_count = status.get("reviewer_count")
    reviewer_count = (
        raw_count
        if isinstance(raw_count, int) and not isinstance(raw_count, bool) and raw_count > 0
        else len(reviewer_onboarding.ASSURANCE_SEATS.get(assurance, reviewer_onboarding.SEATS))
    )
    raw_required = status.get("required_seats")
    required_seats = (
        raw_required
        if isinstance(raw_required, int)
        and not isinstance(raw_required, bool)
        and raw_required > 0
        else reviewer_count
    )
    seats = []
    for row in status.get("seats", []):
        seat_name = str(row.get("seat") or "")
        plan_row = plan_seats.get(seat_name, {})
        state = row.get("state")
        next_action = row.get("next_action")
        if state == "identity_pending":
            # Public-key onboarding is handled by the reviewer form below;
            # never surface a CLI-only add/setup handoff command.
            next_action = None
        seats.append(
            {
                "seat": row.get("seat"),
                "label": _reviewer_seat_label(seat_name, assurance),
                "agent": row.get("agent") or plan_row.get("agent") or None,
                "principal": row.get("principal") or plan_row.get("principal") or None,
                "vendor": row.get("vendor") or plan_row.get("vendor") or None,
                "model_family": row.get("model_family") or plan_row.get("model_family") or None,
                "framework": row.get("framework") or plan_row.get("framework") or None,
                "context": row.get("context") or plan_row.get("context") or None,
                "state": state,
                "present": bool(row.get("present")),
                "missing": bool(row.get("missing")),
                "valid": bool(row.get("valid")),
                "next_action": next_action,
                "key_present": bool(row.get("key_id")),
                "key_id": row.get("key_id"),
                "execution": plan_row.get("execution") or row.get("execution") or None,
                "signing": plan_row.get("signing") or row.get("signing") or None,
                "owner": plan_row.get("owner") or row.get("owner") or None,
                "provider": plan_row.get("provider") or row.get("provider") or None,
                "errors": [_redact(item, context.root) for item in (row.get("errors") or [])],
            }
        )
    c0_blocked = assurance == "dual"
    return {
        "schema": "change-harness/ui-reviewers/v0.1",
        "assurance": assurance,
        "reviewer_count": reviewer_count,
        "required_seats": required_seats,
        "dual_supported": True,
        "single_supported": False,
        "c0_blocked": c0_blocked,
        "c0_requires_triple": True,
        "limitation": _reviewer_limitation(assurance),
        "overall_state": status.get("overall_state"),
        "ready": bool(status.get("ready")),
        "valid": bool(status.get("valid")),
        "plan_present": plan_path.is_file(),
        "plan_path": plan_display,
        "plan_error": plan_error,
        "state_path": status.get("state_path"),
        "errors": [_redact(item, context.root) for item in (status.get("errors") or [])],
        "warnings": [_redact(item, context.root) for item in (status.get("warnings") or [])],
        "seats": seats,
        "error": None,
    }


def _reviewer_task(row: Mapping[str, Any]) -> dict[str, Any]:
    state = str(row.get("state") or "identity_pending")
    seat = str(row.get("seat") or "reviewer")
    local_agent_ready = state == "test_pending" and str(
        row.get("provider") or ""
    ).startswith("local-agent")
    if local_agent_ready:
        # Local/self-hosted agents manage their own runtime credentials and
        # execute outside the UI; the browser-side cloud self-test does not
        # apply and must not block onboarding.
        state = "ready"
    if state in {"ready", "canary_pending"}:
        status = "done"
        action = {"kind": "none", "label": "已完成"}
    elif state == "test_pending":
        status = "needs_operator"
        action = {
            "kind": "reviewer_verify",
            "label": "运行 reviewer 验证",
            "seat": seat,
            "note": "会真实调用已配置的 Kilo/WorkBuddy provider 并写入本地 reviewer 自测状态；不是最终准入证据。",
        }
    elif state == "identity_pending":
        status = "needs_operator"
        action = {
            "kind": "docs",
            "label": "打开 reviewer 文档",
            "docs": "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/r1/reviewer-runner.md",
        }
    elif state in {"blocked", "test_failed", "canary_failed"}:
        status = "blocked"
        action = {
            "kind": "reviewer_verify",
            "label": "重试 reviewer 验证",
            "seat": seat,
            "note": "会真实调用已配置的 provider；失败时保留错误并等待修复后重试。",
        }
    else:
        status = "needs_operator"
        action = {
            "kind": "automation_pending",
            "label": "等待 reviewer runner 结果",
            "note": "当前无需你手工操作。",
        }
    state_detail = {
        "test_pending": "待验证：点击“运行 reviewer 验证”会真实调用已配置的 provider 并签名本地自测结果。",
        "identity_pending": "待登记：还缺少 reviewer 公钥或计划。",
        "blocked": "受阻：reviewer 配置存在阻塞，请查看错误后重试。",
        "test_failed": "测试失败：reviewer runner 输出未通过校验，点击“运行 reviewer 验证”重试。",
        "canary_failed": "验证失败：canary 结果未通过，等待工具侧重跑。",
        "canary_pending": "已完成：reviewer 自测通过；live canary 待验证阶段执行。",
        "ready": "已完成：reviewer 测试已通过。",
    }.get(state, f"当前状态：{state}")
    detail = (
        "已完成：本机/自托管 reviewer 已配置（provider 在本机运行；UI 不执行云端自测）。"
        if local_agent_ready
        else state_detail
    )
    errors = row.get("errors") or []
    if errors:
        detail += " " + "; ".join(str(item) for item in errors)
    return _phase_task(
        f"reviewer_{seat}",
        str(row.get("label") or REVIEWER_SEAT_TITLES.get(seat, seat)),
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


REVIEWER_SELF_TEST_PROVIDERS = {
    "kilo-cloud": "CHANGE_HARNESS_KILO_API_KEY",
    "workbuddy-code-cli": "CHANGE_HARNESS_WORKBUDDY_API_KEY",
}


class ReviewerVerifyError(ValueError):
    """A safe, browser-facing reviewer self-test failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def run_reviewer_self_test(
    entry: workspace_module.RepoEntry,
    *,
    seat: str,
    secret_store: Any,
    reviewer_keys: Any,
    identity_secret_store: Any | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Run one real provider fixture test for a reviewer seat.

    Credentials are read from local secret stores and injected only into the
    child environment. The response omits command stdout/stderr, secret values,
    and private key material; only verification checks and redacted errors are
    returned.
    """

    root = Path(entry.path).resolve()
    plan_path = root / ".change-harness" / "reviewer-plan.json"
    if not plan_path.is_file():
        raise ReviewerVerifyError(
            "ui.reviewer.plan_missing",
            "reviewer 计划不存在，请先完成 reviewer 布置并写入计划。",
        )
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ReviewerVerifyError(
            "ui.reviewer.plan_invalid", "reviewer 计划无法读取，已失败关闭。"
        ) from None
    seats = plan.get("seats") if isinstance(plan, Mapping) else None
    if not isinstance(seats, list):
        raise ReviewerVerifyError("ui.reviewer.plan_invalid", "reviewer 计划缺少 seats。")
    seat_doc = next(
        (
            item
            for item in seats
            if isinstance(item, Mapping) and str(item.get("seat") or "") == seat
        ),
        None,
    )
    if seat_doc is None:
        raise ReviewerVerifyError("ui.reviewer.seat_missing", "该 reviewer 席位不在计划中。")
    provider = str(seat_doc.get("provider") or "").strip()
    provider_env = REVIEWER_SELF_TEST_PROVIDERS.get(provider)
    if provider_env is None:
        raise ReviewerVerifyError(
            "ui.reviewer.provider_unsupported",
            "该 reviewer provider 暂不支持在 UI 内自测。",
        )
    cosign = shutil.which("cosign") or shutil.which(
        os.environ.get("CHANGE_HARNESS_COSIGN", "")
    )
    if cosign is None:
        raise ReviewerVerifyError(
            "ui.reviewer.cosign_missing",
            "未找到 cosign，无法验证 reviewer 签名；请先安装 cosign。",
        )
    try:
        key_ref = reviewer_keys.reference_for(entry.repo_id, seat)
        private_key = secret_store.read(key_ref)
    except Exception:  # noqa: BLE001 - do not leak key metadata
        raise ReviewerVerifyError(
            "ui.reviewer.key_missing",
            "该席位缺少本机 reviewer 私钥；请先在 reviewer 布置步骤生成密钥。",
        ) from None
    if not isinstance(private_key, str) or not private_key.strip():
        raise ReviewerVerifyError(
            "ui.reviewer.key_missing", "该席位缺少本机 reviewer 私钥。"
        )
    provider_store = identity_secret_store or secret_store
    provider_ref = DEFAULT_PROVIDER_SECRET_REFERENCES.get(provider_env)
    if provider_ref is None:
        raise ReviewerVerifyError(
            "ui.reviewer.provider_unsupported", "provider 密钥配置不受支持。"
        )
    try:
        api_key = provider_store.read(provider_ref)
    except Exception:  # noqa: BLE001
        raise ReviewerVerifyError(
            "ui.reviewer.provider_key_missing",
            "缺少该 reviewer provider 的 API key；请先保存 API key。",
        ) from None
    if not isinstance(api_key, str) or not api_key.strip():
        raise ReviewerVerifyError(
            "ui.reviewer.provider_key_missing",
            "缺少该 reviewer provider 的 API key。",
        )
    node = shutil.which("node")
    signing_backend = "node" if node is not None else "cosign"
    command_parts = [
        shlex.quote(sys.executable),
        "-m",
        "change_harness.cli",
        "reviewer",
        "run",
        "--root",
        shlex.quote(str(root)),
        "--seat",
        shlex.quote(seat),
        "--provider",
        shlex.quote(provider),
        "--diff",
        '"$CH_REVIEW_DIFF"',
        "--output-dir",
        '"$CH_REVIEW_OUTPUT_DIR"',
        "--cosign",
        shlex.quote(cosign),
        "--timeout",
        str(int(timeout)),
        "--signing-backend",
        signing_backend,
    ]
    environment: dict[str, str] = {
        "PYTHONPATH": str(Path(__file__).resolve().parents[2]),
        f"CHANGE_HARNESS_REVIEWER_{seat.upper()}_PRIVATE_KEY": str(private_key),
        provider_env: str(api_key),
    }
    if provider == "workbuddy-code-cli":
        codebuddy = os.environ.get("CHANGE_HARNESS_WORKBUDDY_CODE_COMMAND", "").strip()
        if not codebuddy:
            codebuddy = shutil.which("codebuddy") or shutil.which("cbc") or ""
        if not codebuddy:
            raise ReviewerVerifyError(
                "ui.reviewer.workbuddy_cli_missing",
                "未找到 WorkBuddy Code CLI；请先安装 @tencent-ai/codebuddy-code@2.191.3。",
            )
        command_parts.extend(["--workbuddy-code-command", shlex.quote(codebuddy)])
        environment.setdefault("CODEBUDDY_INTERNET_ENVIRONMENT", "internal")
    command = " ".join(command_parts)
    secrets_to_redact = [str(api_key), str(private_key)]
    try:
        result = reviewer_testing.run_fixture_test(
            root,
            seat=seat,
            command=command,
            timeout=timeout,
            cosign=cosign,
            environment=environment,
        )
    except Exception as exc:  # noqa: BLE001 - browser-facing safe boundary
        detail = (
            str(exc).strip().splitlines()[0][:240]
            if str(exc).strip()
            else exc.__class__.__name__
        )
        raise ReviewerVerifyError(
            "ui.reviewer.verify_failed",
            f"reviewer 验证未能完成：{detail}",
        ) from exc

    def safe(text: object) -> str:
        value = str(text)
        for secret_value in secrets_to_redact:
            if secret_value:
                value = value.replace(secret_value, "***")
        return value[:300]

    errors = [safe(item) for item in (result.get("errors") or [])[:8]]
    warnings = [safe(item) for item in (result.get("warnings") or [])[:8]]
    return {
        "schema": "change-harness/ui-reviewer-verify/v0.1",
        "ok": bool(result.get("ok")),
        "test_only": True,
        "seat": seat,
        "key_id": result.get("key_id"),
        "checks": dict(result.get("checks") or {}),
        "errors": errors,
        "warnings": warnings,
        "state_path": result.get("state_path"),
        "generated_at": _now(),
    }


def _setup_plan_defaults(context: UiContext) -> dict[str, Any]:
    owner = context.repo.split("/", 1)[0] if "/" in context.repo else context.repo
    config = context.config
    assurance = str(reviewer_onboarding.DEFAULT_ASSURANCE)
    if config is not None and config.assurance is not None:
        assurance = str(config.assurance)
    if assurance not in reviewer_onboarding.ASSURANCE_SEATS:
        assurance = str(reviewer_onboarding.DEFAULT_ASSURANCE)
    seat_names = reviewer_onboarding.ASSURANCE_SEATS[assurance]
    checks = list(config.required_checks) if config is not None else []
    for check in ("change-harness/verdict", "change-harness/root-approval"):
        if check not in checks:
            checks.append(check)
    if "base-ref" not in checks:
        checks.insert(0, "base-ref")
    target_risk = (
        "R3"
        if config is not None and getattr(config, "autonomy", None) == "R3"
        else "R2"
    )
    mode = "enforce"
    if config is not None and getattr(config, "mode", None) in {"shadow", "enforce"}:
        mode = str(config.mode)
    seats = [{"seat": seat_name, "owner": owner} for seat_name in seat_names]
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
        "profile": (
            config.profile
            if config is not None
            else f"consumer-{target_risk.lower()}"
        ),
        "target_risk": target_risk,
        "mode": mode,
        "base_ref_check": "base-ref",
        "required_checks": checks,
        "test_command": "python -m pytest",
        "assurance": assurance,
        "reviewer_count": len(seats),
        "reviewers": seats,
        "reviewer_providers": list(public_provider_presets()),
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
    reviewers = result.get("reviewers", {})
    assurance = str(result.get("assurance") or reviewers.get("assurance") or "triple")
    document = {
        "schema": "change-harness/ui-setup-action/v0.1",
        "repo": entry.to_document(redact_path=True, include_remote=False),
        "preview": preview,
        "writes_repository": not preview,
        "force": force,
        "assurance": assurance,
        "reviewer_count": result.get("reviewer_count", reviewers.get("reviewer_count")),
        "c0_blocked": assurance == "dual",
        "would_write": files if preview else [],
        "written": [] if preview else files,
        "plan": _redact_tree(plan, Path(entry.path)),
        "policy": _redact_tree(result.get("policy", {}), Path(entry.path)),
        "reviewers": _redact_tree(reviewers, Path(entry.path)),
        "external_actions": list(result.get("external_actions") or []),
    }
    return document


def _reviewer_plan_bytes(plan: Mapping[str, Any]) -> bytes:
    return (json.dumps(plan, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _reviewer_public_key_bytes(value: Any, label: str) -> tuple[bytes, str]:
    if not isinstance(value, str):
        raise SetupActionError(
            "ui.reviewer.invalid_public_key", f"{label} must be UTF-8 text"
        )
    try:
        raw = value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise SetupActionError(
            "ui.reviewer.invalid_public_key", f"{label} must be UTF-8 text"
        ) from exc
    if not raw.strip():
        raise SetupActionError(
            "ui.reviewer.invalid_public_key", f"{label} is empty"
        )
    if len(raw) > reviewer_onboarding.MAX_KEY_BYTES:
        raise SetupActionError(
            "ui.reviewer.invalid_public_key", f"{label} is too large"
        )
    if "PRIVATE" in value.upper():
        raise SetupActionError(
            "ui.reviewer.private_key",
            "refusing private-key material: only a public key may be submitted",
        )
    if any(pattern.search(value) for pattern in _SECRET_PATTERNS[2:]):
        raise SetupActionError(
            "ui.reviewer.secret_material",
            "public key input must not contain credential material",
        )
    try:
        reviewer_onboarding._der_from_text(value, label)
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        raise SetupActionError(
            "ui.reviewer.invalid_public_key", safe_setup_error(exc)
        ) from exc
    return raw, reviewer_onboarding.key_id(raw)


def _reviewer_plan_secret_values(value: Any) -> bool:
    if isinstance(value, Mapping):
        return any(_reviewer_plan_secret_values(item) for item in value.values())
    if isinstance(value, list):
        return any(_reviewer_plan_secret_values(item) for item in value)
    if isinstance(value, str):
        return any(pattern.search(value) for pattern in _SECRET_PATTERNS)
    return False


def _normalize_reviewer_action_plan(raw_plan: Any) -> dict[str, Any]:
    if not isinstance(raw_plan, Mapping):
        raise SetupActionError(
            "ui.reviewer.plan_required", "reviewer plan must be an object"
        )
    for key in raw_plan:
        key_text = str(key)
        if any(marker in key_text.lower() for marker in _SECRET_KEY_MARKERS):
            raise SetupActionError(
                "ui.reviewer.secret_material",
                "reviewer plan contains a field name that looks like secret material",
            )
    unknown = sorted(
        str(key) for key in raw_plan if str(key) not in REVIEWER_PLAN_KEYS
    )
    if unknown:
        raise SetupActionError(
            "ui.reviewer.invalid", "reviewer plan has unsupported keys"
        )
    if _reviewer_plan_secret_values(raw_plan):
        raise SetupActionError(
            "ui.reviewer.secret_material",
            "reviewer plan contains secret or credential material",
        )
    def check_secret_keys(value: Any) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                key_text = str(key)
                if any(marker in key_text.lower() for marker in _SECRET_KEY_MARKERS):
                    raise SetupActionError(
                        "ui.reviewer.secret_material",
                        "reviewer plan contains a field name that looks like secret material",
                    )
                check_secret_keys(item)
        elif isinstance(value, list):
            for item in value:
                check_secret_keys(item)

    check_secret_keys(raw_plan)
    raw_seats = raw_plan.get("seats")
    if isinstance(raw_seats, list):
        for index, item in enumerate(raw_seats):
            if not isinstance(item, Mapping):
                continue
            unknown_seat = sorted(
                str(key) for key in item if str(key) not in REVIEWER_SEAT_PLAN_KEYS
            )
            if unknown_seat:
                raise SetupActionError(
                    "ui.reviewer.invalid",
                    f"reviewer plan seats[{index}] has unsupported keys",
                )
            provider_config = item.get("provider_config")
            if provider_config is not None:
                if not isinstance(provider_config, Mapping):
                    raise SetupActionError(
                        "ui.reviewer.invalid",
                        f"reviewer plan seats[{index}].provider_config must be an object",
                    )
                unsupported_provider_keys = sorted(
                    str(key)
                    for key in provider_config
                    if str(key)
                    not in {
                        "enterprise_id",
                        "agent_id",
                        "session_id",
                        "workspace_id",
                        "internet_environment",
                    }
                )
                if unsupported_provider_keys:
                    raise SetupActionError(
                        "ui.reviewer.invalid",
                        f"reviewer plan seats[{index}].provider_config has unsupported keys",
                    )
    try:
        return reviewer_onboarding.build_reviewer_plan(dict(raw_plan))
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        raise SetupActionError(
            "ui.reviewer.invalid", safe_setup_error(exc)
        ) from exc


def _normalize_reviewer_public_keys(
    raw_keys: Any, plan: Mapping[str, Any]
) -> list[dict[str, Any]]:
    if raw_keys is None:
        return []
    if not isinstance(raw_keys, list):
        raise SetupActionError(
            "ui.reviewer.invalid", "public_keys must be a list"
        )
    plan_seats = {
        str(item["seat"]): item
        for item in plan.get("seats", [])
        if isinstance(item, Mapping)
    }
    order = {seat: index for index, seat in enumerate(plan_seats)}
    entries: list[dict[str, Any]] = []
    seen_seats: set[str] = set()
    seen_ids: dict[str, str] = {}
    for index, item in enumerate(raw_keys):
        if not isinstance(item, Mapping):
            raise SetupActionError(
                "ui.reviewer.invalid", "public_keys entries must be objects"
            )
        for key in item:
            key_text = str(key)
            if key_text not in REVIEWER_PUBLIC_KEY_ENTRY_KEYS:
                if any(marker in key_text.lower() for marker in _SECRET_KEY_MARKERS):
                    raise SetupActionError(
                        "ui.reviewer.secret_material",
                        "private or secret key fields are not accepted",
                    )
                raise SetupActionError(
                    "ui.reviewer.invalid",
                    f"public_keys[{index}] has unsupported fields",
                )
        seat = item.get("seat")
        if not isinstance(seat, str) or seat not in plan_seats:
            raise SetupActionError(
                "ui.reviewer.invalid",
                f"public_keys[{index}].seat must match a configured reviewer seat",
            )
        if seat in seen_seats:
            raise SetupActionError(
                "ui.reviewer.invalid",
                f"duplicate public key entry for seat {seat}",
            )
        seen_seats.add(seat)
        value = item.get("public_key")
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        raw, identifier = _reviewer_public_key_bytes(
            value, f"public key for seat {seat}"
        )
        if identifier in seen_ids:
            raise SetupActionError(
                "ui.reviewer.invalid_public_key",
                f"duplicate public key for seats {seen_ids[identifier]} and {seat}",
            )
        seen_ids[identifier] = seat
        seat_row = plan_seats[seat]
        entries.append(
            {
                "seat": seat,
                "agent": str(seat_row["agent"]),
                "principal": str(seat_row["principal"]),
                "vendor": str(seat_row["vendor"]),
                "model_family": str(seat_row["model_family"]),
                "framework": str(seat_row["framework"]),
                "context": str(seat_row["context"]),
                "raw": raw,
                "key_id": identifier,
            }
        )
    entries.sort(key=lambda item: order.get(str(item["seat"]), 999))
    return entries


def _reviewer_c0_document(assurance: str) -> dict[str, Any]:
    blocked = assurance == "dual"
    return {
        "blocked": blocked,
        "requires_seats": 3,
        "quorum": "3-of-3 + root",
        "reason": (
            "dual assurance has two automated seats; C0 still requires 3-of-3 "
            "reviewer seats plus root, so C0 paths remain blocked"
            if blocked
            else "triple assurance can satisfy C0 only with 3-of-3 reviewer "
            "approvals plus root; registering seats does not enable protection"
        ),
    }


def _reviewer_action_targets(
    plan: Mapping[str, Any], keys: list[dict[str, Any]]
) -> list[str]:
    targets = [reviewer_onboarding.PLAN_RELATIVE.as_posix()]
    if keys:
        targets.extend(
            f"root/reviewer-pubkeys/{entry['agent']}.pub" for entry in keys
        )
        targets.append(reviewer_onboarding.ROSTER_RELATIVE.as_posix())
    return targets


def _prepare_reviewer_action(
    context: UiContext,
    raw_plan: Any,
    raw_public_keys: Any,
    *,
    force: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    _require_consumer_setup(context)
    plan = _normalize_reviewer_action_plan(raw_plan)
    keys = _normalize_reviewer_public_keys(raw_public_keys, plan)
    warnings: list[str] = []
    assurance = str(plan.get("assurance") or "triple")
    if assurance == "dual":
        warnings.append(
            "dual assurance leaves C0 blocked: C0 still requires 3-of-3 "
            "reviewer seats plus root"
        )
    plan_path = context.root / reviewer_onboarding.PLAN_RELATIVE
    if plan_path.is_symlink() or (plan_path.exists() and not plan_path.is_file()):
        raise SetupActionError(
            "ui.reviewer.invalid", "reviewer plan is not a regular file"
        )
    if plan_path.is_file():
        try:
            existing = plan_path.read_bytes()
        except OSError as exc:
            raise SetupActionError(
                "ui.reviewer.failed", "cannot read existing reviewer plan"
            ) from exc
        if existing != _reviewer_plan_bytes(plan):
            warnings.append(
                "existing reviewer plan differs; enable force to overwrite it"
            )
    provided_seats = {str(entry["seat"]) for entry in keys}
    missing = [
        str(seat["seat"])
        for seat in plan.get("seats", [])
        if isinstance(seat, Mapping) and str(seat.get("seat")) not in provided_seats
    ]
    if missing:
        warnings.append(
            "public keys not provided for seats: "
            + ", ".join(missing)
            + "; plan can be written but those seats remain pending key registration"
        )
    return plan, keys, warnings


def reviewer_preview_plan(
    plan: Mapping[str, Any],
    keys: list[dict[str, Any]],
    *,
    force: bool,
) -> PreviewPlan:
    key_entries = sorted(
        [[str(entry["seat"]), str(entry["key_id"])] for entry in keys]
    )
    payload = json.dumps(
        {
            "plan": plan,
            "public_keys": key_entries,
            "force": bool(force),
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return PreviewPlan((), _digest_bytes(payload))


def _reviewer_action_document(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    plan: Mapping[str, Any],
    keys: list[dict[str, Any]],
    warnings: list[str],
    *,
    preview: bool,
    force: bool,
    written: list[str] | None = None,
) -> dict[str, Any]:
    provided = {str(item["seat"]): item for item in keys}
    seats_doc: list[dict[str, Any]] = []
    missing: list[str] = []
    for seat in plan.get("seats", []):
        if not isinstance(seat, Mapping):
            continue
        seat_name = str(seat.get("seat"))
        key_entry = provided.get(seat_name)
        seat_doc = dict(seat)
        seat_doc["public_key_provided"] = key_entry is not None
        seat_doc["key_id"] = key_entry.get("key_id") if key_entry else None
        if key_entry is None:
            missing.append(seat_name)
        seats_doc.append(seat_doc)
    public_keys = [
        {
            "seat": item["seat"],
            "agent": item["agent"],
            "key_id": item["key_id"],
        }
        for item in keys
    ]
    root = Path(entry.path)
    targets = _reviewer_action_targets(plan, keys)
    return {
        "schema": REVIEWER_ACTION_SCHEMA,
        "repo": entry.to_document(redact_path=True, include_remote=False),
        "preview": preview,
        "writes_repository": not preview,
        "force": force,
        "assurance": plan.get("assurance"),
        "reviewer_count": plan.get("reviewer_count"),
        "target_risk": plan.get("target_risk"),
        "plan": _redact_tree(plan, root),
        "seats": _redact_tree(seats_doc, root),
        "public_keys": public_keys,
        "missing_public_keys": missing,
        "c0": _reviewer_c0_document(str(plan.get("assurance") or "triple")),
        "would_write": targets if preview else [],
        "written": [] if preview else list(written or []),
        "warnings": list(warnings),
        "external_actions": [
            "offline reviewer fixture tests for each seat",
            "root signs the reviewer registry offline; the console never creates root or Apps",
        ],
        "status": _redact_tree(_reviewer_summary(context), root),
        "note": (
            "Registering reviewer seats and public keys is not a protection claim; "
            "R2/R3/C0 still require policy, root signing, and canary verification."
        ),
    }


def preview_reviewer_action(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    raw_plan: Any,
    raw_public_keys: Any,
    *,
    force: bool,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    plan, keys, warnings = _prepare_reviewer_action(
        context, raw_plan, raw_public_keys, force=force
    )
    document = _reviewer_action_document(
        entry,
        context,
        plan,
        keys,
        warnings,
        preview=True,
        force=force,
    )
    return document, plan, keys


def write_reviewer_action(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    raw_plan: Any,
    raw_public_keys: Any,
    *,
    force: bool,
) -> dict[str, Any]:
    plan, keys, warnings = _prepare_reviewer_action(
        context, raw_plan, raw_public_keys, force=force
    )
    root = Path(entry.path)
    plan_path = root / reviewer_onboarding.PLAN_RELATIVE
    if plan_path.is_file() and not force:
        try:
            existing = plan_path.read_bytes()
        except OSError as exc:
            raise SetupActionError(
                "ui.reviewer.failed", "cannot read existing reviewer plan"
            ) from exc
        if existing != _reviewer_plan_bytes(plan):
            raise SetupActionError(
                "ui.reviewer.failed",
                "refusing to overwrite existing reviewer plan with different "
                "content; enable force to replace it",
            )

    roster_path = root / reviewer_onboarding.ROSTER_RELATIVE
    try:
        roster = reviewer_onboarding._load_roster(roster_path)
        keys_dir = reviewer_onboarding._keys_dir(root, None)
        existing_keys, _errors = reviewer_onboarding._scan_public_keys(
            keys_dir, strict=True
        )
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        raise SetupActionError(
            "ui.reviewer.failed", safe_setup_error(exc)
        ) from exc
    for key_entry in keys:
        agent = str(key_entry["agent"])
        seat_name = str(key_entry["seat"])
        principal = str(key_entry["principal"])
        if agent in roster and not force:
            raise SetupActionError(
                "ui.reviewer.failed",
                f"agent {agent!r} is already in the roster; enable force to replace it",
            )
        try:
            reviewer_onboarding._conflicts(
                roster, agent=agent, seat=seat_name, principal=principal
            )
        except reviewer_onboarding.ReviewerOnboardingError as exc:
            raise SetupActionError(
                "ui.reviewer.failed", safe_setup_error(exc)
            ) from exc
        target = keys_dir / f"{agent}.pub"
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise SetupActionError(
                "ui.reviewer.failed", "public key target is not a regular file"
            )
        if target.is_file() and not force:
            try:
                existing_key = target.read_bytes()
            except OSError as exc:
                raise SetupActionError(
                    "ui.reviewer.failed", "cannot read existing public key"
                ) from exc
            if existing_key != key_entry["raw"]:
                raise SetupActionError(
                    "ui.reviewer.failed",
                    f"public key already exists with different bytes for {agent}; "
                    "enable force to replace it",
                )
        for other, info in existing_keys.items():
            if info.path.resolve() == target.resolve():
                continue
            if info.key_id == key_entry["key_id"]:
                raise SetupActionError(
                    "ui.reviewer.failed",
                    f"duplicate key_id {key_entry['key_id']} is already used by {other}",
                )

    written: list[str] = []
    try:
        reviewer_onboarding.reviewer_setup(root, plan=plan, write_plan=True)
    except reviewer_onboarding.ReviewerOnboardingError as exc:
        raise SetupActionError(
            "ui.reviewer.failed", safe_setup_error(exc)
        ) from exc
    written.append(reviewer_onboarding.PLAN_RELATIVE.as_posix())

    for key_entry in keys:
        agent = str(key_entry["agent"])
        try:
            with tempfile.TemporaryDirectory(prefix="ch-ui-reviewer-key-") as temporary:
                temp_key = Path(temporary) / f"{agent}.pub"
                temp_key.write_bytes(key_entry["raw"])
                os.chmod(temp_key, 0o600)
                reviewer_onboarding.add_reviewer(
                    root,
                    agent=agent,
                    seat=str(key_entry["seat"]),
                    principal=str(key_entry["principal"]),
                    vendor=str(key_entry["vendor"]),
                    model_family=str(key_entry["model_family"]),
                    framework=str(key_entry["framework"]),
                    context=str(key_entry["context"]),
                    public_key=temp_key,
                    force=force,
                )
        except reviewer_onboarding.ReviewerOnboardingError as exc:
            message = safe_setup_error(exc)
            if written:
                raise SetupActionError(
                    "ui.reviewer.partial", message, written=tuple(written)
                ) from exc
            raise SetupActionError("ui.reviewer.failed", message) from exc
        except OSError as exc:
            message = safe_setup_error(exc)
            if written:
                raise SetupActionError(
                    "ui.reviewer.partial", message, written=tuple(written)
                ) from exc
            raise SetupActionError("ui.reviewer.failed", message) from exc
        key_rel = f"root/reviewer-pubkeys/{agent}.pub"
        if key_rel not in written:
            written.append(key_rel)
    if keys:
        roster_rel = reviewer_onboarding.ROSTER_RELATIVE.as_posix()
        if roster_rel not in written:
            written.append(roster_rel)

    document = _reviewer_action_document(
        entry,
        context,
        plan,
        keys,
        warnings,
        preview=False,
        force=force,
        written=written,
    )
    return document


AUTO_LOCAL_REVIEWER_SEATS: tuple[dict[str, str], ...] = (
    {
        "seat": "primary_reviewer",
        "agent": "kilo-cli-primary",
        "vendor": "kilo",
        "model_family": "kilo-cli",
        "framework": "kilo-cli",
        "provider": "local-agent-kilo-cli",
    },
    {
        "seat": "adversarial_reviewer",
        "agent": "hermes-adversarial",
        "vendor": "hermes",
        "model_family": "hermes-cli",
        "framework": "hermes",
        "provider": "local-agent-hermes",
    },
    {
        "seat": "contracts_reviewer",
        "agent": "openclaw-contracts",
        "vendor": "openclaw",
        "model_family": "openclaw-cli",
        "framework": "openclaw",
        "provider": "local-agent-openclaw",
    },
)


def auto_configure_local_reviewers(
    entry: workspace_module.RepoEntry,
    context: UiContext,
    reviewer_key_service: Any,
) -> dict[str, Any]:
    """One-click local reviewer plan and key generation for zero-extra-step setup."""

    _require_consumer_setup(context)
    registry_path = context.root / "root" / "seat-registry.json"
    if registry_path.is_file():
        try:
            registry_doc = json.loads(registry_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            registry_doc = {}
        bindings = registry_doc.get("bindings") if isinstance(registry_doc, Mapping) else None
        signature = registry_doc.get("signature") if isinstance(registry_doc, Mapping) else None
        if (
            isinstance(bindings, list)
            and bindings
            and isinstance(signature, Mapping)
            and signature.get("key_id")
        ):
            raise SetupActionError(
                "ui.reviewer.registry_exists",
                "仓库已有 root 签名的 seat registry；不能自动覆盖为三席 reviewer 配置。"
                "请沿用已登记席位与公钥，或由 root 重新签发 registry。",
            )
    seats: list[dict[str, str]] = []
    for item in AUTO_LOCAL_REVIEWER_SEATS:
        role = item["seat"].removesuffix("_reviewer")
        seats.append(
            {
                "seat": item["seat"],
                "owner": f"{role}-owner",
                "agent": item["agent"],
                "principal": f"agent:{item['agent']}",
                "vendor": item["vendor"],
                "model_family": item["model_family"],
                "framework": item["framework"],
                "context": item["seat"],
                "execution": "command",
                "signing": "runtime",
                "provider": item["provider"],
                "runner_location": "local",
            }
        )
    plan = {
        "schema": reviewer_onboarding.PLAN_SCHEMA,
        "assurance": "triple",
        "target_risk": "R3",
        "seats": seats,
    }
    write_reviewer_action(entry, context, plan, [], force=True)
    public_keys: list[dict[str, str]] = []
    key_rows: list[dict[str, Any]] = []
    for item in AUTO_LOCAL_REVIEWER_SEATS:
        seat = item["seat"]
        generated = reviewer_key_service.generate(
            entry.repo_id,
            Path(entry.path),
            seat,
            replace=True,
        )
        public_keys.append({"seat": seat, "public_key": str(generated["public_key"])})
        key_rows.append(
            {
                "seat": seat,
                "agent": item["agent"],
                "key_id": str(generated["key_id"]),
                "provider": item["provider"],
                "runner_location": "local",
            }
        )
    final = write_reviewer_action(entry, context, plan, public_keys, force=True)
    return {
        "schema": "change-harness/ui-reviewer-auto/v0.1",
        "ok": True,
        "assurance": "triple",
        "target_risk": "R3",
        "reviewer_count": len(seats),
        "keys": key_rows,
        "written": list(final.get("written") or []),
        "warnings": list(final.get("warnings") or []),
        "note": (
            "已生成三席本机 reviewer 配置和公钥；私钥仅保存在本机 SecretStore，"
            "不返回浏览器、不写入仓库。本机 provider 使用本机已安装的 agent CLI。"
        ),
        "status": _redact_tree(_reviewer_summary(context), context.root),
    }


SETTINGS_ACTION_SCHEMA = "change-harness/ui-settings-action/v0.1"
PUBLIC_DISTRIBUTION_REPO = "Agentic-Harness-Stack/change-harness-dist"
PUBLIC_DISTRIBUTION_REF = "587db4e57f293f669cc7dd29594d248c0114bc6f"


PUBLIC_DISTRIBUTION_AUDITED_REFS = frozenset(
    {
        "4e1536cb0d0875b5a6c50c3033e0bb836817bd68",
        "3462ecf7c885e8f30d70aded6c70d455ac2ad2e2",
        "260fe9effa16346061df520c8f0eff14bcfc5a04",
    }
)


def _root_policy_handoff(context: UiContext) -> dict[str, Any] | None:
    """Return the root-holder handoff when a signed policy update is required."""

    policy_path = context.root / "root" / "lightweight-policy.json"
    if not policy_path.is_file():
        return None
    try:
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    reuse = policy.get("reuse") if isinstance(policy.get("reuse"), Mapping) else {}
    current_repo = str(reuse.get("repository") or "")
    current_ref = str(reuse.get("ref") or "")
    workflow_files = _workflow_upgrade_texts(context)
    pending_upgrade = False
    for relative, text in workflow_files.items():
        path = context.root / relative
        try:
            old = path.read_text(encoding="utf-8") if path.is_file() else ""
        except OSError:
            old = ""
        if old != text:
            pending_upgrade = True
            break
    if not pending_upgrade:
        return None
    # The sanitized public trust checker requires the public distribution
    # repository with any audited reuse ref; the caller pin is the public
    # distribution commit. Keep the blocker until the signed policy has been
    # advanced by the root key holder.
    if (
        current_repo == PUBLIC_DISTRIBUTION_REPO
        and current_ref in PUBLIC_DISTRIBUTION_AUDITED_REFS
    ):
        return None
    root_key_id = ""
    trustees_path = context.root / "root" / "trustees.yaml"
    if trustees_path.is_file():
        try:
            match = re.search(
                r"^\s*key_id:\s*(\S+)\s*$",
                trustees_path.read_text(encoding="utf-8"),
                re.MULTILINE,
            )
            if match:
                root_key_id = match.group(1)
        except OSError:
            pass
    signer = _root_policy_signer_state(context, policy)
    return {
        "required": True,
        "title": "Root policy 引用需要 root key holder 更新并重新签名",
        "local_signer_available": bool(signer.get("available")),
        "local_signer_reason": str(signer.get("reason") or ""),
        "local_signer_fingerprint_matches": bool(signer.get("fingerprint_matches")),
        "current_repository": current_repo,
        "current_ref": current_ref,
        "required_distribution_repository": PUBLIC_DISTRIBUTION_REPO,
        "required_distribution_ref": PUBLIC_DISTRIBUTION_REF,
        "recommended_reuse_ref": "4e1536cb0d0875b5a6c50c3033e0bb836817bd68",
        "audited_reuse_refs": sorted(PUBLIC_DISTRIBUTION_AUDITED_REFS),
        "root_key_id": root_key_id or None,
        "root_fingerprint": policy.get("root_fingerprint"),
        "why": (
            "当前 caller 或 root/lightweight-policy.json 仍引用旧的私有 "
            "change-harness 仓库或提交；公共开通需要改用 "
            f"{PUBLIC_DISTRIBUTION_REPO}@{PUBLIC_DISTRIBUTION_REF}。最新 public "
            "trust checker 要求 reuse.repository 与公共分发仓库一致，且 reuse.ref "
            "为可审计引用；doc-harness 的 pin 测试也要求 caller pin 与签名 policy "
            "对齐。修改 policy 后必须由 root 私钥重新签名 "
            "root/lightweight-policy.bundle，不能由 UI 或 agent 代签。"
        ),
        "ui_boundary": (
            "按 ADR 0006 与 root ceremony 设计，root 私钥不进入浏览器、仓库、"
            "本地控制台输入框或 agent 上下文；这一步保留为 root key holder 的"
            "离线/operator 交接。"
        ),
        "operator_steps": [
            "root key holder 在受信任终端中把 root/lightweight-policy.json 的 "
            f"reuse.repository 更新为 {PUBLIC_DISTRIBUTION_REPO}，"
            "reuse.ref 更新为可审计引用（建议 4e1536cb0d0875b5a6c50c3033e0bb836817bd68，"
            "也可使用 3462ecf7c885e8f30d70aded6c70d455ac2ad2e2 或 "
            "260fe9effa16346061df520c8f0eff14bcfc5a04）；",
            "使用 root 私钥重新签名并生成新的 root/lightweight-policy.bundle；",
            "把签名后的 policy 与 bundle 放回部署树；UI 随后会自动把 caller、"
            "change-harness.yaml 和 pin 校验迁移到公开发行版引用；",
            "在 UI 中重新检查，root policy 阻塞解除后继续规则集与 canary。",
        ],
    }


def _pem_public_fingerprint(path: Path) -> str | None:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        der = base64.b64decode(
            "".join(
                line.strip()
                for line in raw.splitlines()
                if line.strip() and not line.startswith("-----")
            )
        )
        digest = hashlib.sha256(der).hexdigest()
        return ":".join(digest[i : i + 2] for i in range(0, len(digest), 2))
    except Exception:  # noqa: BLE001
        return None


def _root_policy_signer_state(
    context: UiContext, policy: Mapping[str, Any]
) -> dict[str, Any]:
    """Locate a local root signer without reading/returning its secret material."""

    fingerprint = str(policy.get("root_fingerprint") or "")
    key_candidates = [
        os.environ.get("CHANGE_HARNESS_ROOT_KEY", ""),
        r"D:\secure\doc-harness-root.key",
    ]
    key_path: Path | None = None
    for candidate in key_candidates:
        if candidate and Path(candidate).is_file():
            key_path = Path(candidate)
            break
    passphrase_candidates = [
        os.environ.get("CHANGE_HARNESS_ROOT_PASSPHRASE_FILE", ""),
        str(key_path.with_name(key_path.stem + "-passphrase.txt")) if key_path else "",
        str(key_path.parent / "doc-harness-root-passphrase.txt") if key_path else "",
        r"D:\secure\doc-harness-root-passphrase.txt",
    ]
    passphrase_path: Path | None = None
    for candidate in passphrase_candidates:
        if candidate and Path(candidate).is_file():
            passphrase_path = Path(candidate)
            break
    cosign_candidates = [
        os.environ.get("CHANGE_HARNESS_COSIGN", ""),
        r"D:\secure\change-harness-secrets\cosign.exe",
        shutil.which("cosign") or "",
    ]
    cosign_path: Path | None = None
    for candidate in cosign_candidates:
        if candidate and Path(candidate).is_file():
            cosign_path = Path(candidate)
            break
    public_path = (
        key_path.with_suffix(".pub")
        if key_path is not None and key_path.with_suffix(".pub").is_file()
        else context.root / "root" / "trustees.public.pem"
    )
    public_fingerprint = (
        _pem_public_fingerprint(public_path) if public_path.is_file() else None
    )
    fingerprint_matches = bool(
        fingerprint and public_fingerprint and public_fingerprint == fingerprint
    )
    available = bool(
        key_path
        and passphrase_path
        and cosign_path
        and public_path.is_file()
        and fingerprint_matches
    )
    reason = ""
    if not available:
        if not key_path:
            reason = "未找到本机 root 私钥文件"
        elif not passphrase_path:
            reason = "未找到本机 root 口令文件"
        elif not cosign_path:
            reason = "未找到本地 cosign 可执行文件"
        elif not fingerprint_matches:
            reason = "本机 root 公钥与 signed policy 的 root_fingerprint 不一致"
        else:
            reason = "本机 root 签名前置条件不完整"
    return {
        "available": available,
        "reason": reason,
        "root_key_id": str(
            policy.get("root_key_id")
            or _root_trustee_key_id(context)
            or ""
        )
        or None,
        "root_fingerprint": fingerprint or None,
        "public_fingerprint": public_fingerprint,
        "fingerprint_matches": fingerprint_matches,
        "key_path": key_path,
        "passphrase_path": passphrase_path,
        "cosign_path": cosign_path,
        "public_path": public_path,
    }


def _root_trustee_key_id(context: UiContext) -> str | None:
    trustees = context.root / "root" / "trustees.yaml"
    try:
        match = re.search(
            r"^\s*key_id:\s*(\S+)\s*$",
            trustees.read_text(encoding="utf-8"),
            re.MULTILINE,
        )
        return match.group(1) if match else None
    except OSError:
        return None


def _root_policy_resign_target(
    context: UiContext,
) -> tuple[dict[str, Any] | None, bytes | None, dict[str, Any] | None]:
    handoff = _root_policy_handoff(context)
    if handoff is None:
        return None, None, None
    policy_path = context.root / "root" / "lightweight-policy.json"
    try:
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return handoff, None, None
    signer = _root_policy_signer_state(context, policy)
    reuse = policy.get("reuse") if isinstance(policy.get("reuse"), Mapping) else {}
    current_ref = str(reuse.get("ref") or "")
    target_ref = (
        current_ref
        if current_ref in PUBLIC_DISTRIBUTION_AUDITED_REFS
        else str(
            handoff.get("recommended_reuse_ref")
            or sorted(PUBLIC_DISTRIBUTION_AUDITED_REFS)[0]
        )
    )
    updated = copy.deepcopy(policy)
    updated["reuse"] = {
        "ref": target_ref,
        "repository": PUBLIC_DISTRIBUTION_REPO,
    }
    target_bytes = (
        json.dumps(updated, indent=4, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    return handoff, target_bytes, signer


def preview_root_policy_resign_action(
    entry: workspace_module.RepoEntry, context: UiContext
) -> tuple[dict[str, Any], PreviewPlan]:
    _require_consumer_setup(context)
    handoff, target_bytes, signer = _root_policy_resign_target(context)
    if handoff is None or target_bytes is None or signer is None:
        raise SetupActionError(
            "ui.root_policy.not_needed", "root policy 已对齐或无法读取，无需重签。"
        )
    policy_path = context.root / "root" / "lightweight-policy.json"
    try:
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        reuse = policy.get("reuse") if isinstance(policy.get("reuse"), Mapping) else {}
        current_ref = str(reuse.get("ref") or "")
        target_doc = json.loads(target_bytes.decode("utf-8"))
    except Exception:  # noqa: BLE001
        raise SetupActionError("ui.root_policy.unreadable", "无法读取 root policy。") from None
    blockers: list[str] = []
    if not signer["available"]:
        blockers.append(str(signer["reason"] or "本机 root 签名前置条件不完整"))
    document = {
        "schema": "change-harness/ui-root-policy-resign/v0.1",
        "preview": True,
        "ok": not blockers,
        "writes_repository": False,
        "current_ref": current_ref,
        "target_ref": str(target_doc["reuse"]["ref"]),
        "reuse_repository": PUBLIC_DISTRIBUTION_REPO,
        "root_key_id": signer["root_key_id"],
        "root_fingerprint": signer["root_fingerprint"],
        "signer_available": bool(signer["available"]),
        "fingerprint_matches": bool(signer["fingerprint_matches"]),
        "blockers": blockers,
        "policy_sha256": hashlib.sha256(target_bytes).hexdigest(),
        "bundle_path": "root/lightweight-policy.bundle",
        "policy_path": "root/lightweight-policy.json",
        "note": (
            "将使用本机 root key 与 cosign 在后台完成离线签名；root 私钥和口令"
            "不会进入浏览器、日志或仓库；只写回公开的 policy 与签名 bundle。"
        ),
    }
    preview = PreviewPlan(
        (),
        _digest_bytes(target_bytes + b"|" + str(signer["root_fingerprint"] or "").encode()),
    )
    return document, preview


def apply_root_policy_resign_action(
    entry: workspace_module.RepoEntry, context: UiContext
) -> dict[str, Any]:
    _require_consumer_setup(context)
    handoff, target_bytes, signer = _root_policy_resign_target(context)
    if handoff is None or target_bytes is None or signer is None:
        raise SetupActionError(
            "ui.root_policy.not_needed", "root policy 已对齐或无法读取，无需重签。"
        )
    if not signer["available"]:
        raise SetupActionError(
            "ui.root_policy.signer_unavailable",
            str(signer["reason"] or "本机 root 签名前置条件不完整"),
        )
    key_path = Path(signer["key_path"])
    passphrase_path = Path(signer["passphrase_path"])
    cosign_path = Path(signer["cosign_path"])
    public_path = Path(signer["public_path"])
    policy_target = context.root / "root" / "lightweight-policy.json"
    bundle_target = context.root / "root" / "lightweight-policy.bundle"
    if policy_target.is_symlink() or bundle_target.is_symlink():
        raise SetupActionError(
            "ui.root_policy.failed", "refusing to write root policy through a symlink"
        )
    try:
        passphrase = passphrase_path.read_text(encoding="utf-8").strip()
    except OSError:
        raise SetupActionError(
            "ui.root_policy.signer_unavailable", "无法读取本机 root 口令文件。"
        ) from None
    if not passphrase:
        raise SetupActionError(
            "ui.root_policy.signer_unavailable", "本机 root 口令文件为空。"
        )
    with tempfile.TemporaryDirectory(prefix="ch-root-resign-") as tmp:
        tmp_path = Path(tmp)
        policy_tmp = tmp_path / "lightweight-policy.json"
        bundle_tmp = tmp_path / "lightweight-policy.bundle"
        signing_config = tmp_path / "signing-config.json"
        policy_tmp.write_bytes(target_bytes)
        env = dict(os.environ)
        env["COSIGN_PASSWORD"] = passphrase
        try:
            config_run = subprocess.run(
                [
                    str(cosign_path),
                    "signing-config",
                    "create",
                    "--no-default-fulcio",
                    "--no-default-oidc",
                    "--no-default-rekor",
                    "--no-default-tsa",
                    "--out",
                    str(signing_config),
                ],
                capture_output=True,
                timeout=60,
                check=False,
            )
            if config_run.returncode != 0 or not signing_config.is_file():
                raise SetupActionError(
                    "ui.root_policy.sign_failed", "创建离线 cosign 配置失败。"
                )
            sign_run = subprocess.run(
                [
                    str(cosign_path),
                    "sign-blob",
                    "--key",
                    str(key_path),
                    "--bundle",
                    str(bundle_tmp),
                    "--signing-config",
                    str(signing_config),
                    str(policy_tmp),
                ],
                capture_output=True,
                timeout=120,
                check=False,
                env=env,
            )
            if sign_run.returncode != 0 or not bundle_tmp.is_file():
                raise SetupActionError(
                    "ui.root_policy.sign_failed",
                    "root key 签名失败；请确认本机 root 口令与密钥可用。",
                )
            verify_run = subprocess.run(
                [
                    str(cosign_path),
                    "verify-blob",
                    "--key",
                    str(public_path),
                    "--bundle",
                    str(bundle_tmp),
                    "--insecure-ignore-tlog=true",
                    str(policy_tmp),
                ],
                capture_output=True,
                timeout=60,
                check=False,
            )
            if verify_run.returncode != 0:
                raise SetupActionError(
                    "ui.root_policy.verify_failed",
                    "新签名的 root policy bundle 校验失败，未写回任何文件。",
                )
        except SetupActionError:
            raise
        except (OSError, subprocess.SubprocessError):
            raise SetupActionError(
                "ui.root_policy.sign_failed", "无法调用本地 cosign 完成签名。"
            ) from None
        except Exception:  # noqa: BLE001 - never expose key/passphrase or raw stderr
            raise SetupActionError(
                "ui.root_policy.sign_failed", "root key 签名过程失败。"
            ) from None
        policy_target.write_bytes(target_bytes)
        bundle_target.write_bytes(bundle_tmp.read_bytes())
    target_doc = json.loads(target_bytes.decode("utf-8"))
    return {
        "schema": "change-harness/ui-root-policy-resign/v0.1",
        "ok": True,
        "preview": False,
        "writes_repository": True,
        "written": ["root/lightweight-policy.json", "root/lightweight-policy.bundle"],
        "target_ref": str(target_doc["reuse"]["ref"]),
        "root_key_id": signer["root_key_id"],
        "root_fingerprint": signer["root_fingerprint"],
        "policy_sha256": hashlib.sha256(target_bytes).hexdigest(),
    }


def _workflow_upgrade_texts(context: UiContext) -> dict[str, str]:
    """Render the public-distribution callers for the current consumer."""

    profile = "profiles/doc-harness.json"
    autonomy = "R1"
    mode = "enforce"
    risk_policy = ""
    source_paths = "src"
    config_path = context.root / "change-harness.yaml"
    try:
        cfg = consumer_config.load_config(config_path)
        if cfg.profile:
            profile = str(cfg.profile)
        if str(getattr(cfg, "autonomy", "") or "") in {"R0", "R1"}:
            autonomy = str(cfg.autonomy)
        if str(getattr(cfg, "mode", "") or "") in {"shadow", "enforce"}:
            mode = "enforce"
    except Exception:  # noqa: BLE001 - keep safe defaults, caller still fails closed
        pass
    project = Path(profile).stem or "consumer"
    policy_candidates = [
        Path("policies/consumer.policy.json"),
        Path(f"policies/{project}.policy.json"),
    ]
    if project != "change-harness":
        policy_candidates.append(Path("policies/change-harness.policy.json"))
    policy_rel = next(
        (
            candidate
            for candidate in policy_candidates
            if (context.root / candidate).is_file()
        ),
        None,
    )
    if policy_rel is not None:
        risk_policy = policy_rel.as_posix()
        try:
            policy_doc = json.loads(
                (context.root / policy_rel).read_text(encoding="utf-8")
            )
            paths = policy_doc.get("source_paths")
            if isinstance(paths, list) and paths:
                source_paths = ",".join(str(item) for item in paths)
        except Exception:  # noqa: BLE001
            pass
    pr_lines = [
        "# Generated by scripts/consumer_init.py. Thin caller only: no gate logic lives here.",
        "# uses: is pinned to the public change-harness distribution ref.",
        "name: change-harness-pr",
        "",
        "on:",
        "  pull_request:",
        "",
        "concurrency:",
        "  group: change-harness-pr-${{ github.event.pull_request.number }}",
        "  cancel-in-progress: true",
        "",
        "permissions:",
        "  contents: read",
        "  pull-requests: read",
        "",
        "jobs:",
        "  change-harness-pr:",
        f"    uses: {PUBLIC_DISTRIBUTION_REPO}/.github/workflows/change-harness-pr.yml@{PUBLIC_DISTRIBUTION_REF}",
        "    with:",
        f"      mode: {mode}",
        f"      autonomy: {autonomy}",
        f"      profile: {profile}",
        '      runner: \'["ubuntu-latest"]\'',
        *((
            [f"      risk_policy: {risk_policy}"]
            if risk_policy
            else []
        )),
        '      python_extras: ""',
        '      external_tests: ""',
        "      test_mode: profile",
        "  change-harness-verify:",
        f"    uses: {PUBLIC_DISTRIBUTION_REPO}/.github/workflows/change-harness-verify.yml@{PUBLIC_DISTRIBUTION_REF}",
        "    with:",
        f"      profile: {profile}",
        '      runner: \'["ubuntu-latest"]\'',
        f"      risk: {autonomy}",
        f"      harness-ref: {PUBLIC_DISTRIBUTION_REF}",
        '      setup: "python3 -m pip install --disable-pip-version-check --quiet uv && uv sync"',
    ]
    caller_secret_names = (
        "onboard_app_id",
        "onboard_app_private_key",
        "CHANGE_HARNESS_APP_ID",
        "CHANGE_HARNESS_APP_PRIVATE_KEY",
        "CHANGE_HARNESS_INSTALLATION_ID",
        "CHANGE_HARNESS_MERGER_APP_ID",
        "CHANGE_HARNESS_MERGER_APP_PRIVATE_KEY",
        "CHANGE_HARNESS_MERGER_INSTALLATION_ID",
        "CHANGE_HARNESS_EVIDENCE_KEY",
        "CHANGE_HARNESS_EVIDENCE_PASSWORD",
        "CHANGE_HARNESS_PERMIT_KEY",
        "CHANGE_HARNESS_PERMIT_PASSWORD",
    )
    reusable_secret_lines = ["    secrets:"] + [
        "      " + name + ": ${{ secrets." + name + " }}"
        for name in caller_secret_names
    ]
    verdict_lines = [
        "# Generated by scripts/consumer_init.py. Thin caller only: no gate logic lives here.",
        "# uses: is pinned to the public change-harness distribution ref.",
        "name: change-harness-enforce",
        "",
        "on:",
        "  workflow_run:",
        '    workflows: ["change-harness-pr"]',
        "    types: [completed]",
        "",
        "  workflow_dispatch:",
        "    inputs:",
        "      pr:",
        '        description: "PR number whose root-approval artifact is being published"',
        "        required: true",
        "        type: string",
        "      root_approval_b64:",
        '        description: "base64 of root-approval.json"',
        "        required: true",
        "        type: string",
        "      root_approval_bundle_b64:",
        '        description: "base64 of root-approval.json.bundle"',
        "        required: true",
        "        type: string",
        "",
        "concurrency:",
        "  group: change-harness-verdict-${{ github.event.workflow_run.pull_requests[0].number || github.event.workflow_run.id || format('upload-{0}', github.run_id) }}",
        "  cancel-in-progress: true",
        "",
        "permissions:",
        "  contents: read",
        "  actions: read",
        "  checks: write",
        "  pull-requests: write",
        "  id-token: write",
        "",
        "jobs:",
        "  change-harness-enforce:",
        "    if: github.event_name == 'workflow_run' && github.event.workflow_run.conclusion == 'success'",
        f"    uses: {PUBLIC_DISTRIBUTION_REPO}/.github/workflows/change-harness-enforce.yml@{PUBLIC_DISTRIBUTION_REF}",
        *reusable_secret_lines,
        "    with:",
        f"      mode: {mode}",
        f"      autonomy: {autonomy}",
        f"      profile: {profile}",
        '      runner: \'["ubuntu-latest"]\'',
        f'      source_paths: "{source_paths}"',
        *((
            [f"      risk_policy: {risk_policy}"]
            if risk_policy
            else []
        )),
        '      python_extras: ""',
        '      external_tests: ""',
        "      test_mode: profile",
        "",
        "  root-approval-upload:",
        "    if: github.event_name == 'workflow_dispatch'",
        f"    uses: {PUBLIC_DISTRIBUTION_REPO}/.github/workflows/change-harness-enforce.yml@{PUBLIC_DISTRIBUTION_REF}",
        *reusable_secret_lines,
        "    with:",
        "      root_approval_upload: true",
        "      upload_pr: ${{ inputs.pr }}",
        "      root_approval_b64: ${{ inputs.root_approval_b64 }}",
        "      root_approval_bundle_b64: ${{ inputs.root_approval_bundle_b64 }}",
    ]
    files = {
        ".github/workflows/change-harness-pr.yml": "\n".join(pr_lines) + "\n",
        ".github/workflows/change-harness-verdict.yml": "\n".join(verdict_lines) + "\n",
    }
    policy_ref = ""
    policy_path = context.root / "root" / "lightweight-policy.json"
    if policy_path.is_file():
        try:
            policy_doc = json.loads(policy_path.read_text(encoding="utf-8"))
            reuse_doc = policy_doc.get("reuse") if isinstance(policy_doc.get("reuse"), Mapping) else {}
            candidate = str(reuse_doc.get("ref") or "")
            if re.fullmatch(r"[0-9a-f]{40}", candidate):
                policy_ref = candidate
        except Exception:  # noqa: BLE001
            policy_ref = ""
    if config_path.is_file():
        try:
            original = config_path.read_text(encoding="utf-8")
            updated = re.sub(r"(?m)^mode:\s*shadow\s*$", "mode: enforce", original)
            if policy_ref:
                updated = re.sub(
                    r"(?ms)(^reuse:\s*\n(?:[ \t]+[^\n]*\n)*?[ \t]+ref:\s+)[0-9a-f]{40}",
                    lambda m: m.group(1) + policy_ref,
                    updated,
                    count=1,
                )
            if updated != original:
                files["change-harness.yaml"] = updated
        except OSError:
            pass
    audited = ",\n    ".join(
        f'"{item}"'
        for item in sorted(PUBLIC_DISTRIBUTION_AUDITED_REFS)
    )
    pins_test = (
        '"""R1 canary: keep consumer workflow pins and the public distribution aligned."""\n\n'
        "from __future__ import annotations\n\n"
        "import json\n"
        "import re\n"
        "from pathlib import Path\n\n"
        "ROOT = Path(__file__).resolve().parents[1]\n"
        'PIN_RE = re.compile(r"@([0-9a-f]{40})\\b")\n'
        f'DISTRIBUTION_REF = "{PUBLIC_DISTRIBUTION_REF}"\n'
        "AUDITED_REUSE_REFS = {\n    " + audited + ",\n}\n\n\n"
        "def test_workflow_pins_match_distribution_ref() -> None:\n"
        '    policy = json.loads((ROOT / "root" / "lightweight-policy.json").read_text())\n'
        f'    assert policy["reuse"]["repository"] == "{PUBLIC_DISTRIBUTION_REPO}"\n'
        '    assert policy["reuse"]["ref"] in AUDITED_REUSE_REFS\n'
        '    for name in ("change-harness-pr.yml", "change-harness-verdict.yml"):\n'
        '        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")\n'
        "        pins = set(PIN_RE.findall(text))\n"
        '        assert pins, f"{name} has no pinned distribution ref"\n'
        '        assert pins == {DISTRIBUTION_REF}, f"{name} pins {pins}, expected {DISTRIBUTION_REF}"\n\n\n'
        "def test_consumer_config_reuses_the_signed_ref() -> None:\n"
        '    policy = json.loads((ROOT / "root" / "lightweight-policy.json").read_text())\n'
        '    expected = policy["reuse"]["ref"]\n'
        '    config = (ROOT / "change-harness.yaml").read_text(encoding="utf-8")\n'
        '    assert f"  ref: {expected}" in config\n'
    )
    files["tests/test_change_harness_pins.py"] = pins_test
    return files


def _settings_action_plan(
    context: UiContext,
) -> tuple[github_settings.SettingsConfig, github_settings.SettingsPlan, str]:
    config = github_settings.load_config(context.root / "change-harness.yaml")
    token = resolve_local_github_token()
    if not token:
        raise SetupActionError(
            "ui.settings.auth_unavailable",
            "未找到本机 GitHub 凭据；请先在本机配置 Git Credential Manager 或 GITHUB_TOKEN。",
        )
    plan = github_settings.plan_settings(
        config, github_settings.UrllibHttpTransport(), token
    )
    return config, plan, token


def _settings_action_document(
    plan: github_settings.SettingsPlan,
    *,
    preview: bool,
    applied: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "schema": SETTINGS_ACTION_SCHEMA,
        "preview": preview,
        "writes_github": not preview,
        "ok": not plan.blockers,
        "plan_ok": plan.ok,
        "actions": [
            {
                "kind": action.kind,
                "manual": bool(action.manual),
                "summary": action.summary,
            }
            for action in plan.actions
        ],
        "blockers": list(plan.blockers),
        "warnings": list(plan.warnings),
        "checks": [
            {"name": check.name, "ok": bool(check.ok), "detail": check.detail}
            for check in plan.checks
        ],
        "would_apply": [] if not preview else [a.kind for a in plan.actions],
        "applied": list(applied or []),
    }


def settings_preview_plan(
    plan: github_settings.SettingsPlan,
    workflow_files: Mapping[str, str] | None = None,
) -> PreviewPlan:
    payload = {
        "actions": [
            {"kind": action.kind, "summary": action.summary, "manual": action.manual}
            for action in plan.actions
        ],
        "blockers": list(plan.blockers),
        "workflow_files": {
            name: _digest_bytes(text.encode("utf-8"))
            for name, text in sorted((workflow_files or {}).items())
        },
    }
    return PreviewPlan(
        (),
        _digest_bytes(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ),
    )


def preview_settings_action(
    entry: workspace_module.RepoEntry, context: UiContext
) -> tuple[dict[str, Any], PreviewPlan]:
    _require_consumer_setup(context)
    root_policy = _root_policy_handoff(context)
    if root_policy is not None:
        document = {
            "schema": SETTINGS_ACTION_SCHEMA,
            "preview": True,
            "writes_github": False,
            "ok": False,
            "plan_ok": False,
            "actions": [],
            "blockers": [str(root_policy["title"])],
            "warnings": [],
            "checks": [],
            "would_apply": [],
            "applied": [],
            "workflow_changes": [],
            "root_policy": root_policy,
            "preview_token": None,
        }
        return document, PreviewPlan(
            (),
            _digest_bytes(
                json.dumps(
                    {"root_policy": root_policy}, sort_keys=True, separators=(",", ":")
                ).encode("utf-8")
            ),
        )
    _config, plan, _token = _settings_action_plan(context)
    workflow_files = _workflow_upgrade_texts(context)
    document = _settings_action_document(plan, preview=True)
    workflow_changes = []
    for relative, text in workflow_files.items():
        path = context.root / relative
        old = path.read_text(encoding="utf-8") if path.is_file() else ""
        if old != text:
            workflow_changes.append(relative)
    document["workflow_changes"] = workflow_changes
    if workflow_changes:
        document_actions = document.get("actions")
        if isinstance(document_actions, list):
            document_actions.insert(
                0,
                {
                    "kind": "upgrade-workflows",
                    "manual": False,
                    "summary": "update change-harness callers to the public distribution and enforce mode ("
                    + ", ".join(workflow_changes)
                    + ")",
                },
            )
    return document, settings_preview_plan(plan, workflow_files)


def apply_settings_action(
    entry: workspace_module.RepoEntry, context: UiContext
) -> dict[str, Any]:
    _require_consumer_setup(context)
    root_policy = _root_policy_handoff(context)
    if root_policy is not None:
        raise SetupActionError(
            "ui.root_policy.signature_required",
            str(root_policy["title"])
            + "：请 root key holder 完成离线签名交接后重试。",
        )
    workflow_files = _workflow_upgrade_texts(context)
    workflow_written: list[str] = []
    for relative, text in workflow_files.items():
        path = context.root / relative
        if path.exists() and path.is_symlink():
            raise SetupActionError(
                "ui.workflows.failed", "refusing to write workflow through a symlink"
            )
        old = path.read_text(encoding="utf-8") if path.is_file() else ""
        if old == text:
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        except OSError:
            raise SetupActionError(
                "ui.workflows.failed", f"could not write {relative}"
            ) from None
        workflow_written.append(relative)
    config, plan, token = _settings_action_plan(context)
    if plan.blockers:
        document = _settings_action_document(plan, preview=False)
        document["workflow_written"] = workflow_written
        document["ok"] = False
        return document
    applied: list[str] = []
    if plan.actions:
        applied = list(
            github_settings.apply_settings(
                config, github_settings.UrllibHttpTransport(), token
            )
        )
    fresh = github_settings.plan_settings(
        config, github_settings.UrllibHttpTransport(), token
    )
    document = _settings_action_document(fresh, preview=False, applied=applied)
    document["workflow_written"] = workflow_written
    if not fresh.ok:
        document["ok"] = False
    return document


def build_setup(
    entry: workspace_module.RepoEntry,
    *,
    identity_records: Mapping[str, Any] | None = None,
    environment_sync: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    context, protection = _protection_context(entry)
    checks = protection.get("checks", {})
    onboard_document = build_onboard(context)
    would_write = list(onboard_document.get("would_write") or [])
    parsed_apps = _parse_apps(context.root / "root" / "apps.yaml")
    apps_count = sum(
        1 for app in parsed_apps if _app_registration_state(app) == "registered"
    )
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
        pending_detail: str | None = None,
    ) -> dict[str, Any]:
        status = _check_status(checks, check_id)
        task_status = "done" if status == "pass" else "blocked" if status == "fail" else "needs_operator"
        if status == "pass":
            action = {"kind": "none", "label": "已完成"}
        elif status == "skip" and local_present:
            task_status = "pending_verification"
            action = {
                "kind": "refresh",
                "label": "运行保护检查",
                "action": "refresh",
            }
        elif docs:
            action = {"kind": "docs", "label": "打开文档", "docs": docs}
        elif command:
            action = {"kind": "terminal", "label": "复制命令", "command": command}
        else:
            action = {"kind": "terminal", "label": "复制检查命令", "command": "ch protection refresh"}
        detail = (checks.get(check_id) or {}).get("detail", "")
        if status == "skip" and local_present:
            detail = pending_detail or "本地配置已写入，等待保护检查确认。"
        elif status == "pass" and not detail:
            detail = "保护检查已确认。"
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

    reviewers = _reviewer_summary(context)
    identity = build_setup_identity(
        context,
        protection,
        reviewers,
        host=host_for_entry(entry),
        identity_records=identity_records,
        environment_sync=environment_sync,
    )
    app_cards = [
        item for item in identity.get("apps") or [] if isinstance(item, Mapping)
    ]
    all_apps_installed = len(app_cards) >= 2 and all(
        str(card.get("status")) in {"installed", "verified"} for card in app_cards
    )
    all_apps_verified = len(app_cards) >= 2 and all(
        str(card.get("status")) == "verified" for card in app_cards
    )
    protection_app_status = _check_status(checks, "apps")
    apps_docs = "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/github-app-setup.md"
    apps_why = "adjudicator 不写内容，merger 不写裁决；需要两次安装并通过权限验证。"
    if all_apps_verified or (protection_app_status == "pass" and all_apps_installed):
        apps_task = _phase_task(
            "apps",
            "安装两个 App",
            apps_why,
            "done",
            {"kind": "none", "label": "已完成"},
            detail=(
                "两个 App 已通过创建/安装与权限验证。"
                if all_apps_verified
                else "两个已安装的组织级 App 已通过保护检查。"
            ),
        )
    elif all_apps_installed:
        apps_task = _phase_task(
            "apps",
            "验证两个 App",
            apps_why,
            "pending_verification",
            {"kind": "docs", "label": "查看 GitHub App 设置文档", "docs": apps_docs},
            detail="两个 App 已安装但尚未完成权限验证；完成验证并运行保护检查。",
        )
    elif any(bool(card.get("owner_mismatch")) for card in app_cards):
        repo_owner = str(context.repo).split("/", 1)[0]
        apps_task = _phase_task(
            "apps",
            "重新创建组织下的 App",
            apps_why,
            "needs_operator",
            {"kind": "docs", "label": "查看 GitHub App 设置文档", "docs": apps_docs},
            detail=(
                f"当前 App 创建在个人账号或其他账号下，无法安装到组织仓库 {repo_owner}；"
                "点击“一键修复：恢复已提交的组织 App 登记（推荐）”即可沿用仓库原有的组织 App，"
                f"或删除错误的 App 后点击“重新创建并替换 App”在组织 {repo_owner} 下创建专属 App。"
            ),
        )
    elif any(
        str(card.get("status")) in {"created", "consent_pending"} for card in app_cards
    ):
        apps_task = _phase_task(
            "apps",
            "安装/替换 GitHub App",
            apps_why,
            "needs_operator",
            {"kind": "docs", "label": "查看 GitHub App 设置文档", "docs": apps_docs},
            detail=(
                "App 已在 GitHub 创建，但尚未安装到目标仓库；请在 GitHub 完成 Install。"
                "如果 App 建在了错误的账号下，请点击“重新创建并替换 App”。"
            ),
        )
    elif apps_count >= 2:
        apps_task = _phase_task(
            "apps",
            "完善 App 身份",
            apps_why,
            "needs_operator",
            {"kind": "docs", "label": "查看 GitHub App 设置文档", "docs": apps_docs},
            detail=(
                "2 个 App 仅本地登记，尚未通过创建/安装/权限验证；"
                "可点击“重新创建并替换 App”迁移到本仓库自有身份，或完成 GitHub 安装后重新检查。"
            ),
        )
    else:
        apps_task = _phase_task(
            "apps",
            "安装两个 App",
            apps_why,
            "needs_operator",
            {"kind": "docs", "label": "查看 GitHub App 设置文档", "docs": apps_docs},
            detail=f"当前只有 {apps_count}/2 个 App；按文档创建并安装后重新检查。",
        )

    raw_environment = identity.get("environment")
    environment_doc: Mapping[str, Any] = (
        raw_environment if isinstance(raw_environment, Mapping) else {}
    )
    raw_environment_sync = environment_doc.get("sync")
    environment_sync_doc: Mapping[str, Any] = (
        raw_environment_sync if isinstance(raw_environment_sync, Mapping) else {}
    )
    required_missing_env = [
        str(name)
        for name in (environment_sync_doc.get("required_missing_secret_names") or [])
        if str(name).strip()
    ]
    env_docs = str(
        environment_doc.get("docs")
        or "https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/bootstrap.md"
    )
    env_why = "环境限制保护分支，且管理员不能绕过；密钥只在本机凭据存储与 GitHub environment 中处理。"
    env_check = _check_status(checks, "environment")
    env_check_detail = str((checks.get("environment") or {}).get("detail") or "")
    if env_check == "pass" and not required_missing_env:
        environment_task = _phase_task(
            "environment",
            "创建 admission 环境与密钥",
            env_why,
            "done",
            {"kind": "none", "label": "已完成"},
            detail=env_check_detail or "admission 环境与密钥已确认。",
        )
    elif required_missing_env:
        environment_task = _phase_task(
            "environment",
            "创建 admission 环境与密钥",
            env_why,
            "needs_operator",
            {"kind": "docs", "label": "查看 admission 引导文档", "docs": env_docs},
            detail=(
                "admission 环境尚未同步：本机缺少 "
                + ", ".join(required_missing_env)
                + "；请先完成 App 身份并同步 admission 环境。"
            ),
        )
    elif env_check == "skip" and setup_ready:
        raw_sync_last = environment_sync_doc.get("last_sync")
        sync_last: Mapping[str, Any] = (
            raw_sync_last if isinstance(raw_sync_last, Mapping) else {}
        )
        last_status = str(sync_last.get("status") or "")
        if last_status in {"synced", "partial"}:
            environment_task = _phase_task(
                "environment",
                "创建 admission 环境与密钥",
                env_why,
                "pending_verification",
                {"kind": "refresh", "label": "运行保护检查", "action": "refresh"},
                detail="admission 配置与密钥已同步；等待保护检查确认远程环境和密钥名称。",
            )
        else:
            blockers = [
                str(item).strip()
                for item in (environment_sync_doc.get("blockers") or [])
                if str(item).strip()
            ]
            detail = (
                blockers[0]
                if blockers
                else "admission 环境尚未确认；需要在本机登录 gh 并预览/确认同步密钥。"
            )
            environment_task = _phase_task(
                "environment",
                "创建 admission 环境与密钥",
                env_why,
                "needs_operator",
                {"kind": "docs", "label": "查看 admission 引导文档", "docs": env_docs},
                detail=detail,
            )
    else:
        env_status = (
            "pending_verification"
            if env_check == "skip" and setup_ready
            else "needs_operator"
        )
        environment_task = _phase_task(
            "environment",
            "创建 admission 环境与密钥",
            env_why,
            env_status,
            (
                {"kind": "refresh", "label": "运行保护检查", "action": "refresh"}
                if env_status == "pending_verification"
                else {"kind": "docs", "label": "查看 admission 引导文档", "docs": env_docs}
            ),
            detail=env_check_detail or "admission 环境尚未确认。",
        )

    identity_tasks = [apps_task, environment_task]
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

    root_tasks = [
        check_task(
            "root",
            "完成 root 签名与验证",
            "Root 策略与签名文件已生成；等待保护检查确认签名、指纹与有效期。",
            "root",
            docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/consumer-root.md",
            local_present=policy_exists,
            pending_detail="Root 策略与签名文件已存在；等待保护检查确认签名与指纹。",
        ),
    ]
    root_policy_handoff = _root_policy_handoff(context)
    root_policy_task = _phase_task(
        "root_policy",
        "Root policy 引用与签名",
        "公开发行版 caller 与 root-signed policy 必须对齐；root 私钥仅由 root key holder 持有。",
        "needs_operator" if root_policy_handoff is not None else "done",
        (
            {"kind": "root_policy", "label": "查看 root 签名交接"}
            if root_policy_handoff is not None
            else {"kind": "none", "label": "已完成"}
        ),
        detail=(
            str(root_policy_handoff["why"])
            if root_policy_handoff is not None
            else "root policy 引用与当前公开发行版 caller 对齐。"
        ),
    )
    rules_task = check_task(
        "rules",
        "启用 required check",
        "ruleset 必须要求 change-harness/verdict，且不能破坏已有保护。",
        "rules",
        command="ch consumer-apply apply",
    )
    if rules_task["status"] == "blocked":
        rules_task["action"] = {
            "kind": "automation_pending",
            "label": "等待规则集授权",
            "note": "规则集应用需要可校验 App 安装并具备仓库管理权限的授权；当前无需你复制命令或手工执行。",
        }
        rules_task["detail"] = (
            "规则集尚未启用或无法校验：需要可校验 GitHub App 安装且具备仓库管理权限的授权；"
            "当前无需你复制命令或手工操作。"
        )
    elif rules_task["status"] != "done":
        rules_task["action"] = {
            "kind": "apply_settings",
            "label": "一键应用 GitHub 规则集（推荐）",
        }
    canary_positive = check_task(
        "canary_positive",
        "正 canary 合并",
        "docs-only PR 必须由 merger 合并并写入 ledger。",
        "canary_positive",
        docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/pilot.md",
    )
    canary_negative = check_task(
        "canary_negative",
        "反 canary 拒绝",
        "C0 路径必须被拒绝；只有正例不算验证。",
        "canary_negative",
        docs="https://github.com/Agentic-Harness-Stack/change-harness/blob/main/docs/operations/start/pilot.md",
    )
    canary_run = read_canary_run(context.root, context.repo)
    canary_run_status = str((canary_run or {}).get("status") or "")
    canary_run_step = str((canary_run or {}).get("step") or "")
    for canary_task in (canary_positive, canary_negative):
        if canary_task["status"] != "done":
            if canary_run_status == "running":
                canary_task["action"] = {
                    "kind": "automation_pending",
                    "label": "正/反 canary 正在运行",
                    "note": "后台正在创建真实正/反 canary PR 并等待 CI/verdict；完成后点击“重新检查”刷新保护状态。",
                }
                canary_task["detail"] = f"正/反 canary 运行中（步骤：{canary_run_step or 'starting'}）。"
            elif canary_run_status == "failed":
                canary_task["action"] = {
                    "kind": "canary_run",
                    "label": "重新运行正/反 canary 验证（推荐）",
                    "note": "上次 canary 运行失败；可从 UI 重新运行并查看结果。",
                }
                canary_task["detail"] = f"上次 canary 运行失败：{str((canary_run or {}).get('error') or '未知错误')}"
            elif canary_run_status == "passed":
                canary_task["action"] = {
                    "kind": "refresh",
                    "label": "重新检查保护状态",
                    "action": "refresh",
                }
                canary_task["detail"] = "canary 报告已生成；运行保护检查后刷新受保护状态。"
            else:
                canary_task["action"] = {
                    "kind": "canary_run",
                    "label": "运行正/反 canary 验证（推荐）",
                    "note": "将自动创建真实 docs-only 正向 PR 与 C0 负向 PR，等待 CI/verdict 后写入 canary 报告。",
                }
                canary_task["detail"] = "尚未运行正/反 canary 验证；可由工具自动执行真实 PR 验证。"
    verify_tasks = [
        root_policy_task,
        rules_task,
        canary_positive,
        canary_negative,
        _phase_task(
            "refresh",
            "生成保护快照",
            "运行只读保护检查，写入带时间和 digest 的本地快照；不会修改仓库或规则集。",
            "done" if protection.get("fresh") and protection["state"] == protection_module.STATE_PROTECTED else "needs_operator",
            {
                "kind": "refresh",
                "label": "运行保护检查",
                "action": "refresh",
            },
            detail="快照缺失或过期时不会显示“已受保护”。",
        ),
    ]

    phases = [
        _phase("prepare", "准备", prepare_tasks),
        _phase("identity", "身份与凭据", identity_tasks),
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
        # Do not overwrite per-task evidence states here. A phase whose only
        # remaining tasks are locally configured keeps pending_verification;
        # a phase with an actual unfinished action stays doing/blocked so the
        # next action remains visible.
        current = next((phase for phase in phases if phase["status"] != "done"), phases[0])
    classification = onboard_document.get("classification", "unknown")
    setup_allowed = (
        classification != "self-hosted"
        and not onboard_document.get("refused")
        and _setup_is_consumer(context)
    )
    progress = _setup_progress(phases, current)
    return {
        "schema": "change-harness/setup/v0.1",
        "repo": entry.to_document(redact_path=True),
        "classification": classification,
        "phases": phases,
        "current_phase": current["id"] if current else None,
        "current_task": current["current_task"] if current else None,
        "progress": progress,
        "code_pr_admission": code_pr_admission_status(Path(entry.path), entry.full_name),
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
        "identity": identity,
        "root_policy": root_policy_handoff,
        "protection": protection,
        "refresh_command": "ch protection refresh",
        "safe_actions": (
            ["scaffold", "setup", "apps"] if setup_allowed else []
        ),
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


CONFIG_REPAIR_SCHEMA = "change-harness/ui-config-repair/v0.1"
_VERIFICATION_PROFILE_SCHEMA = "change-harness/verification-profile/v0.1"
_PROFILE_REPAIR_MAX_BYTES = 256_000
_PROFILE_PHASE_RULES: dict[str, tuple[str, str]] = {
    "static": ("static", "REPLACE_WITH_STATIC_COMMAND"),
    "test": ("test", "REPLACE_WITH_TEST_COMMAND"),
    "tests": ("test", "REPLACE_WITH_TEST_COMMAND"),
    "build": ("build", "REPLACE_WITH_BUILD_COMMAND"),
}
_SUPPORTED_PROFILE_PATHS = frozenset(
    {"change-harness.profile.json", ".change-harness/profile.json"}
)


class ConfigRepairError(ValueError):
    """A safe, browser-facing config repair action failure."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


RepairActionError = ConfigRepairError


@dataclass(frozen=True)
class _ConfigRepairState:
    relative: str
    base_digest: str
    changes: tuple[dict[str, Any], ...]
    manual_blockers: tuple[dict[str, Any], ...]
    profile_blockers: tuple[dict[str, Any], ...]
    payload: bytes | None
    already_repaired: bool
    confirmable: bool
    profile_blocked: bool
    suggestions: dict[str, str]


def _is_supported_profile_relative(relative: str) -> bool:
    if relative in _SUPPORTED_PROFILE_PATHS:
        return True
    if not relative.startswith("profiles/") or not relative.endswith(".json"):
        return False
    parts = relative.split("/")
    if len(parts) < 2 or len(parts[-1]) <= len(".json"):
        return False
    return all(part not in {"", ".", ".."} for part in parts)


def _config_repair_profile_relative(context: UiContext) -> str:
    if context.config is None and (context.root / "change-harness.yaml").is_file():
        raise ConfigRepairError(
            "ui.repair.invalid_config",
            "change-harness.yaml could not be loaded safely; fix it manually "
            "before config repair",
        )
    profile = context.config.profile if context.config is not None else "auto"
    if profile in (None, "auto"):
        relative = "profiles/change-harness.json"
    else:
        if not isinstance(profile, str):
            raise ConfigRepairError(
                "ui.repair.invalid_profile_path", "profile path is invalid"
            )
        raw = profile.strip()
        if not raw or any(char in raw for char in "\r\n\0"):
            raise ConfigRepairError(
                "ui.action.unsafe_path",
                "profile path must stay inside the repository",
            )
        normalized = raw.replace("\\", "/")
        if normalized.startswith("/") or re.match(r"^[A-Za-z]:/", normalized):
            raise ConfigRepairError(
                "ui.action.unsafe_path",
                "profile path must stay inside the repository",
            )
        parts = [part for part in normalized.split("/") if part not in {"", "."}]
        if not parts or any(part == ".." for part in parts):
            raise ConfigRepairError(
                "ui.action.unsafe_path",
                "profile path must stay inside the repository",
            )
        relative = "/".join(parts)
        if not _is_supported_profile_relative(relative):
            raise ConfigRepairError(
                "ui.repair.unsupported_profile",
                "config repair only supports verification profile JSON paths",
            )
    try:
        _write_target(context.root, relative)
    except PreviewTokenError as exc:
        raise ConfigRepairError(exc.code, exc.message) from None
    return relative


def _reportable_repair_value(value: Any, root: Path) -> str:
    if not isinstance(value, str):
        return "<redacted>"
    text = value.strip()
    if not text:
        return ""
    if (
        any(char in text for char in "\r\n\0")
        or detection_module._SECRET_LIKE.search(text)
        or detection_module._ABSOLUTE_PATH.search(text)
    ):
        return "<redacted>"
    redacted = _redact(text, root)
    if (
        detection_module._SECRET_LIKE.search(redacted)
        or detection_module._ABSOLUTE_PATH.search(redacted)
    ):
        return "<redacted>"
    return redacted[:300]


def _repair_safe_relative_path(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().replace("\\", "/")
    if not text or text.startswith("/") or re.match(r"^[A-Za-z]:/", text):
        return None
    parts = [part for part in text.split("/") if part not in {"", "."}]
    if not parts or any(part == ".." for part in parts):
        return None
    return "/".join(parts)


def _verified_repair_suggestion(
    detection_document: Mapping[str, Any], kind: str
) -> str | None:
    verification = detection_document.get("verification")
    if not isinstance(verification, Mapping):
        return None
    suggestions = verification.get("suggestions")
    if not isinstance(suggestions, Mapping):
        return None
    values = suggestions.get(kind)
    if not isinstance(values, (list, tuple)):
        return None
    pattern = {
        "static": detection_module._STATIC_COMMAND,
        "test": detection_module._TEST_COMMAND,
        "build": detection_module._BUILD_COMMAND,
    }.get(kind)
    for value in values:
        if not isinstance(value, str):
            continue
        safe = detection_module._safe_command(value)
        if safe is None or detection_module._has_placeholder(safe):
            continue
        if pattern is not None and pattern.search(safe) is None:
            continue
        return safe
    return None


def _repair_blocker(
    path: str,
    *,
    code: str,
    message: str,
    field: str | None = None,
    phase: str | None = None,
    tokens: list[str] | None = None,
    before: str | None = None,
    after: str | None = None,
    placeholder: str | None = None,
) -> dict[str, Any]:
    blocker: dict[str, Any] = {
        "path": path,
        "kind": "manual",
        "action": "manual",
        "manual": True,
        "blocked": True,
        "classification": "manual",
        "code": code,
        "tokens": list(tokens or []),
        "message": message,
    }
    if field is not None:
        blocker["field"] = field
    if phase is not None:
        blocker["phase"] = phase
    if before is not None:
        blocker["before"] = before
    if after is not None:
        blocker["after"] = after
    if placeholder is not None:
        blocker["placeholder"] = placeholder
    return blocker


def _collect_placeholders(
    value: Any, prefix: str, found: list[tuple[str, str, list[str]]]
) -> None:
    if isinstance(value, str):
        tokens = detection_module._placeholder_tokens(value)
        if tokens:
            found.append((prefix, value, tokens))
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key)
            child = f"{prefix}.{key_text}" if prefix else key_text
            if isinstance(key, str):
                key_tokens = detection_module._placeholder_tokens(key)
                if key_tokens:
                    found.append((child, key, key_tokens))
            _collect_placeholders(item, child, found)
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _collect_placeholders(item, f"{prefix}[{index}]", found)


def _compute_config_repair(
    entry: workspace_module.RepoEntry, context: UiContext
) -> _ConfigRepairState:
    root = context.root.resolve()
    relative = _config_repair_profile_relative(context)
    try:
        target = _write_target(root, relative)
    except PreviewTokenError as exc:
        raise ConfigRepairError(exc.code, exc.message) from None
    if target.is_symlink():
        raise ConfigRepairError(
            "ui.action.unsafe_path",
            f"refusing to write through a symlink: {relative}",
        )
    if not target.exists():
        raise ConfigRepairError(
            "ui.repair.profile_missing",
            f"verification profile not found: {relative}",
        )
    if not target.is_file():
        raise ConfigRepairError(
            "ui.repair.invalid_profile",
            f"verification profile is not a file: {relative}",
        )
    try:
        original_bytes = target.read_bytes()
    except OSError:
        raise ConfigRepairError(
            "ui.repair.invalid_profile",
            f"cannot read verification profile: {relative}",
        ) from None
    if len(original_bytes) > _PROFILE_REPAIR_MAX_BYTES:
        raise ConfigRepairError(
            "ui.repair.invalid_profile",
            f"verification profile is too large: {relative}",
        )
    try:
        text = original_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ConfigRepairError(
            "ui.repair.invalid_profile",
            f"verification profile is not UTF-8: {relative}",
        ) from None
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        raise ConfigRepairError(
            "ui.repair.invalid_profile",
            f"verification profile is not valid JSON: {relative}",
        ) from None
    if (
        not isinstance(document, dict)
        or document.get("schema") != _VERIFICATION_PROFILE_SCHEMA
    ):
        raise ConfigRepairError(
            "ui.repair.unsupported_profile",
            f"{relative} is not a change-harness verification profile",
        )
    phases = document.get("phases")
    if not isinstance(phases, Mapping):
        raise ConfigRepairError(
            "ui.repair.invalid_profile",
            f"verification profile has no phases object: {relative}",
        )
    try:
        detection_document = detection_module.build_detection(context, entry)
    except Exception as exc:  # noqa: BLE001 - safe action failure
        raise ConfigRepairError(
            "ui.repair.detection_failed",
            f"repository detection failed ({exc.__class__.__name__})",
        ) from None
    suggestions: dict[str, str] = {}
    for kind in ("static", "test", "build"):
        chosen = _verified_repair_suggestion(detection_document, kind)
        if chosen is not None:
            suggestions[kind] = chosen

    secret_like = bool(detection_module._SECRET_LIKE.search(text))
    changes: list[dict[str, Any]] = []
    profile_blockers: list[dict[str, Any]] = []
    manual_blockers: list[dict[str, Any]] = []
    change_section = detection_document.get("change_harness")
    template_issues = (
        change_section.get("template_issues")
        if isinstance(change_section, Mapping)
        else None
    )
    if isinstance(template_issues, (list, tuple)):
        for issue in template_issues:
            if not isinstance(issue, Mapping):
                continue
            issue_path = _repair_safe_relative_path(issue.get("path"))
            if issue_path is None or issue_path == relative:
                continue
            raw_tokens = issue.get("tokens")
            tokens = (
                [
                    token
                    for token in raw_tokens
                    if isinstance(token, str)
                    and detection_module._PLACEHOLDER.fullmatch(token)
                ][:50]
                if isinstance(raw_tokens, (list, tuple))
                else []
            )
            manual_blockers.append(
                _repair_blocker(
                    issue_path,
                    code="template_placeholder",
                    tokens=tokens,
                    message=(
                        f"{issue_path} still contains template placeholders; "
                        "fix it manually; config repair does not modify this file"
                    ),
                )
            )
    secret_scan_paths: set[str] = set()
    for candidate_relative, candidate_path in detection_module._template_scan_paths(
        root, context
    ):
        safe_relative = _repair_safe_relative_path(candidate_relative)
        if (
            safe_relative is None
            or safe_relative == relative
            or safe_relative in secret_scan_paths
        ):
            continue
        candidate_text = detection_module._read_text(candidate_path)
        if candidate_text is None or not detection_module._SECRET_LIKE.search(
            candidate_text
        ):
            continue
        secret_scan_paths.add(safe_relative)
        manual_blockers.append(
            _repair_blocker(
                safe_relative,
                code="secret_like_content",
                message=(
                    f"{safe_relative} contains secret-like material; "
                    "config repair does not modify it; review it manually"
                ),
            )
        )

    updated = copy.deepcopy(document)
    handled_command_fields: set[str] = set()
    for raw_phase in sorted(phases, key=lambda item: str(item)):
        if not isinstance(raw_phase, str):
            continue
        phase_value = phases.get(raw_phase)
        if not isinstance(phase_value, Mapping):
            continue
        field = f"phases.{raw_phase}.command"
        command_value = phase_value.get("command")
        tokens = detection_module._placeholder_tokens(command_value)
        if not tokens:
            continue
        handled_command_fields.add(field)
        before_value = _reportable_repair_value(command_value, root)
        stripped = command_value.strip() if isinstance(command_value, str) else None
        rule = _PROFILE_PHASE_RULES.get(raw_phase)
        if rule is None:
            profile_blockers.append(
                _repair_blocker(
                    relative,
                    field=field,
                    phase=raw_phase,
                    code="manual_placeholder",
                    tokens=tokens,
                    before=before_value,
                    message=(
                        f"{field} contains placeholder tokens that config repair "
                        "cannot replace; edit it manually"
                    ),
                )
            )
            continue
        kind, expected = rule
        if stripped != expected:
            profile_blockers.append(
                _repair_blocker(
                    relative,
                    field=field,
                    phase=raw_phase,
                    code="placeholder_only",
                    tokens=tokens,
                    before=before_value,
                    placeholder=expected,
                    message=(
                        f"{field} is not an exact {expected} placeholder; "
                        "config repair replaces only exact placeholder commands"
                    ),
                )
            )
            continue
        suggestion = suggestions.get(kind)
        if suggestion is None:
            profile_blockers.append(
                _repair_blocker(
                    relative,
                    field=field,
                    phase=raw_phase,
                    code="missing_suggestion",
                    tokens=tokens,
                    before=before_value,
                    placeholder=expected,
                    message=(
                        f"no verified detected {kind} command suggestion is "
                        f"available for {field}; edit it manually"
                    ),
                )
            )
            continue
        if secret_like:
            continue
        changes.append(
            {
                "path": relative,
                "field": field,
                "phase": raw_phase,
                "command_kind": kind,
                "placeholder": expected,
                "before": command_value,
                "after": suggestion,
                "action": "replace",
                "source": "detected_verification_suggestion",
                "blocked": False,
            }
        )
        updated_phases = updated.get("phases")
        if isinstance(updated_phases, dict):
            updated_phase = updated_phases.get(raw_phase)
            if isinstance(updated_phase, dict):
                updated_phase["command"] = suggestion

    existing_fields: list[tuple[str, str, list[str]]] = []
    _collect_placeholders(document, "", existing_fields)
    for field_path, value, tokens in existing_fields:
        if field_path in handled_command_fields:
            continue
        profile_blockers.append(
            _repair_blocker(
                relative,
                field=field_path,
                code="manual_placeholder",
                tokens=tokens,
                before=_reportable_repair_value(value, root),
                message=(
                    f"{field_path} contains placeholder tokens; config repair "
                    "only replaces exact phase command placeholders"
                ),
            )
        )

    if secret_like:
        profile_blockers.append(
            _repair_blocker(
                relative,
                code="secret_like_content",
                message=(
                    f"{relative} contains secret-like material; config repair "
                    "refuses to modify it; review it manually"
                ),
            )
        )
        changes = []

    changes.sort(key=lambda item: (str(item.get("field")), str(item.get("phase"))))
    profile_blockers.sort(
        key=lambda item: (
            str(item.get("path") or ""),
            str(item.get("field") or ""),
            str(item.get("code") or ""),
            str(item.get("message") or ""),
        )
    )
    manual_blockers.extend(profile_blockers)
    manual_blockers.sort(
        key=lambda item: (
            str(item.get("path") or ""),
            str(item.get("field") or ""),
            str(item.get("code") or ""),
            str(item.get("message") or ""),
        )
    )

    payload: bytes | None = None
    if changes:
        newline = "\n" if text.endswith("\n") else ""
        rendered = json.dumps(updated, indent=2, ensure_ascii=False) + newline
        payload = rendered.encode("utf-8")
    profile_blocked = bool(profile_blockers) or secret_like
    confirmable = not secret_like and (bool(changes) or not profile_blockers)
    already_repaired = not changes and not profile_blockers and not secret_like
    return _ConfigRepairState(
        relative=relative,
        base_digest=_digest_bytes(original_bytes),
        changes=tuple(changes),
        manual_blockers=tuple(manual_blockers),
        profile_blockers=tuple(profile_blockers),
        payload=payload,
        already_repaired=already_repaired,
        confirmable=confirmable,
        profile_blocked=profile_blocked,
        suggestions=suggestions,
    )


def _config_repair_plan(state: _ConfigRepairState) -> PreviewPlan:
    writes: tuple[PreviewWrite, ...] = ()
    if state.payload is not None and state.changes:
        writes = (
            PreviewWrite(
                relative=state.relative,
                payload=state.payload,
                base_digest=state.base_digest,
            ),
        )
    return PreviewPlan(writes=writes, digest=preview_plan_digest(writes))


def _config_repair_document(
    entry: workspace_module.RepoEntry,
    state: _ConfigRepairState,
    *,
    preview: bool,
    changed: bool,
    written: list[str],
    manual_blockers: list[dict[str, Any]] | None = None,
    already_repaired: bool | None = None,
    profile_blocked: bool | None = None,
    confirmable: bool | None = None,
) -> dict[str, Any]:
    blockers = list(
        manual_blockers if manual_blockers is not None else state.manual_blockers
    )
    changes = [dict(change) for change in state.changes]
    before = {str(change["field"]): change["before"] for change in changes}
    after = {str(change["field"]): change["after"] for change in changes}
    repaired = state.already_repaired if already_repaired is None else already_repaired
    allowed = state.confirmable if confirmable is None else confirmable
    profile_blocked_value = (
        state.profile_blocked if profile_blocked is None else profile_blocked
    )
    if changed:
        status = "applied"
    elif not allowed:
        status = "blocked"
    elif changes:
        status = "ready"
    else:
        status = "no_changes"
    return {
        "schema": CONFIG_REPAIR_SCHEMA,
        "repo": entry.to_document(redact_path=True, include_remote=False),
        "profile": state.relative,
        "profile_path": state.relative,
        "preview": preview,
        "writes_repository": bool(changed and written),
        "would_write": [state.relative] if preview and changes else [],
        "written": list(written),
        "changed": changed,
        "applied": changed,
        "idempotent": bool(not changed and repaired),
        "already_repaired": repaired,
        "confirmable": allowed,
        "status": status,
        "blocked": bool(blockers),
        "profile_blocked": profile_blocked_value,
        "changes": changes,
        "before": before,
        "after": after,
        "manual_blockers": blockers,
        "remaining_manual_blockers": [dict(item) for item in blockers],
        "suggestions": dict(state.suggestions),
        "safe_action": "repair-config",
        "network": False,
    }


def preview_repair_config_action(
    entry: workspace_module.RepoEntry,
    context: UiContext | None = None,
) -> tuple[dict[str, Any], PreviewPlan]:
    if context is None:
        context = build_context(Path(entry.path), entry.full_name)
    state = _compute_config_repair(entry, context)
    plan = _config_repair_plan(state)
    document = _config_repair_document(
        entry, state, preview=True, changed=False, written=[]
    )
    return document, plan


def build_repair_plan(
    entry: workspace_module.RepoEntry,
    context: UiContext | None = None,
) -> dict[str, Any]:
    document, _plan = preview_repair_config_action(entry, context)
    return document


def repair_config_preview_plan(
    entry: workspace_module.RepoEntry,
    context: UiContext | None = None,
) -> PreviewPlan:
    if context is None:
        context = build_context(Path(entry.path), entry.full_name)
    return _config_repair_plan(_compute_config_repair(entry, context))


def write_repair_config_action(
    entry: workspace_module.RepoEntry,
    context: UiContext | None = None,
    *,
    plan: PreviewPlan | None = None,
) -> dict[str, Any]:
    if context is None:
        context = build_context(Path(entry.path), entry.full_name)
    state = _compute_config_repair(entry, context)
    if not state.confirmable:
        raise ConfigRepairError(
            "ui.repair.blocked",
            "config repair is blocked by manual placeholders or secret-like content",
        )
    if not state.changes or state.payload is None:
        return _config_repair_document(
            entry,
            state,
            preview=False,
            changed=False,
            written=[],
            already_repaired=True,
        )
    expected_plan = _config_repair_plan(state)
    if plan is not None and plan.digest != expected_plan.digest:
        raise PreviewTokenError(
            "ui.action.preview_invalid",
            "the preview changed; run preview again before writing",
        )
    active_plan = expected_plan if plan is None else plan
    try:
        written = write_preview_plan(context.root, active_plan)
    except PreviewTokenError:
        raise
    except OSError as exc:
        raise ConfigRepairError(
            "ui.repair.write_failed", "config repair write failed"
        ) from exc
    try:
        post_state = _compute_config_repair(entry, context)
    except ConfigRepairError:
        post_state = state
    return _config_repair_document(
        entry,
        state,
        preview=False,
        changed=True,
        written=written,
        manual_blockers=list(post_state.manual_blockers),
        already_repaired=post_state.already_repaired,
        profile_blocked=post_state.profile_blocked,
        confirmable=post_state.confirmable,
    )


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
        r"sk-[A-Za-z0-9]{20,}|ck_[A-Za-z0-9_-]{8,}|AKIA[0-9A-Z]{16})\b"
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
    "api_key",
    "api-key",
    "apikey",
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
        "assurance",
        "reviewer_count",
        "seat_count",
        "branch",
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
