"""Local UI CI binding state, preview/confirm actions, and observation view.

The local console can confirm a non-secret binding target (exact repository,
protected branch, workflow/job and expected check names) outside the checkout.
It never stores tokens, App keys, headers, or check-run output.  Reading the
binding view optionally invokes the injected GitHub check-run observer for a
specific head SHA; without a real matching check-run the binding stays
``bound`` or ``awaiting_auth`` and never claims protection or passing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..cli import adoption as adoption_module
from ..hosts import ci_binding as model
from ..hosts.ci_binding import (
    CiBindingError,
    GitHubCheckRunObserver,
    host_ci_support,
    safe_check_name,
)
from . import ci_guidance as ci_guidance_module
from . import detection as detection_module

if TYPE_CHECKING:
    from .api import UiContext
    from .workspace import RepoEntry

SCHEMA = model.SCHEMA
ACTION_SCHEMA = "change-harness/ui-ci-binding-action/v0.1"
STATE_SCHEMA = "change-harness/local-ci-binding-state/v0.1"

_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*")
_BRANCH = re.compile(r"[A-Za-z0-9._/-]{1,200}")
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_WORKFLOW_PATH = re.compile(r"\.github/workflows/[A-Za-z0-9._-]+\.ya?ml")
_SECRET_KEY_MARKERS = (
    "private",
    "secret",
    "password",
    "passwd",
    "credential",
    "token",
    "api_key",
    "apikey",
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
_ACTION_FIELDS = frozenset(
    {
        "preview",
        "preview_token",
        "branch",
        "protected_branch",
        "workflow",
        "job",
        "expected_check_names",
        "check_names",
        "expected_app_id",
        "app_id",
        "expected_installation_id",
        "installation_id",
        "binding",
    }
)
_BINDING_FIELDS = frozenset(
    {
        "repo",
        "branch",
        "protected_branch",
        "workflow",
        "job",
        "expected_check_names",
        "expected_app_id",
        "expected_installation_id",
    }
)
_MAX_STATE_BYTES = 65536


def _now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def default_ci_binding_state_dir(workspace_path: Path | str | None) -> Path:
    from .. import resources

    if workspace_path is not None:
        return Path(workspace_path).expanduser().resolve().parent / "ci-binding"
    return resources.state_home() / "ci-binding"


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        # Non-ASCII decimal digits (Arabic-Indic "١٢٣", fullwidth "１５３６８")
        # satisfy isdigit()/isdecimal() and are silently coerced by int(), so
        # a malformed identity string could bind the wrong App. Only ASCII
        # decimals are valid GitHub ids; non-decimal numerals (e.g. "²", "③")
        # are excluded too, and the bounded try/except contains Python 3.11+'s
        # integer-string conversion limit. Malformed input never crashes or
        # coerces.
        if text.isascii() and text.isdecimal():
            try:
                parsed = int(text)
            except ValueError:
                return None
            return parsed if parsed > 0 else None
    return None


def _clean_repo(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith(".git"):
        text = text[:-4]
    text = text.strip("/")
    if _REPOSITORY.fullmatch(text) is None:
        return None
    return text


def _clean_branch(value: Any, *, default: str) -> str:
    if value is None:
        return default
    if not isinstance(value, str):
        raise CiBindingError(
            "ui.ci_binding.invalid_branch", "branch must be a string"
        )
    text = value.strip()
    if _BRANCH.fullmatch(text) is None or ".." in text or text.startswith("/"):
        raise CiBindingError(
            "ui.ci_binding.invalid_branch", "branch name is not safe"
        )
    return text


def _head_sha(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    text = result.stdout.strip()
    if _SHA.fullmatch(text) is None:
        return None
    return text.lower()


def _context_for(entry: RepoEntry, context: UiContext | None) -> UiContext:
    if context is not None:
        return context
    from .api import build_context

    return build_context(Path(entry.path), entry.full_name)


def _repository_full_name(context: UiContext, entry: RepoEntry) -> str | None:
    config = context.config
    candidates = (
        config.repository if config is not None else None,
        entry.full_name,
        context.repo,
    )
    for candidate in candidates:
        cleaned = _clean_repo(candidate)
        if cleaned is not None:
            return cleaned
    try:
        state = detection_module._git_state(Path(entry.path))
    except Exception:  # noqa: BLE001 - missing git state degrades to no repo
        return None
    return _clean_repo(state.remote_full_name)


def _read_text(path: Path, max_bytes: int = 1_000_000) -> str | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _workflow_files(root: Path) -> list[Path]:
    directory = root / ".github" / "workflows"
    try:
        if not directory.is_dir() or directory.is_symlink():
            return []
        entries = sorted(directory.iterdir(), key=lambda item: item.name)
    except OSError:
        return []
    files: list[Path] = []
    for path in entries:
        if path.suffix.lower() not in {".yml", ".yaml"}:
            continue
        try:
            if path.is_symlink() or not path.is_file():
                continue
            path.resolve().relative_to(root.resolve())
        except (OSError, RuntimeError, ValueError):
            continue
        files.append(path)
    return files


def _workflow_relative(path: Path, root: Path) -> str | None:
    try:
        relative = path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, RuntimeError, ValueError):
        return None
    if _WORKFLOW_PATH.fullmatch(relative) is None:
        return None
    return relative


def _matrix_versions(text: str) -> dict[str, tuple[str, ...]]:
    try:
        jobs = detection_module._workflow_job_versions(text)
    except Exception:  # noqa: BLE001 - malformed workflow has no versions
        return {}
    versions: dict[str, tuple[str, ...]] = {}
    for name, values in jobs:
        cleaned = [value for value in values if isinstance(value, str) and value]
        if cleaned:
            versions[name] = tuple(cleaned)
    return versions


def _workflow_candidates(root: Path) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for path in _workflow_files(root):
        relative = _workflow_relative(path, root)
        if relative is None:
            continue
        try:
            jobs = adoption_module.parse_workflow(path)
        except Exception:  # noqa: BLE001 - malformed workflow is not bindable
            jobs = []
        text = _read_text(path) or ""
        versions_by_name = _matrix_versions(text)
        for job in jobs:
            job_key = safe_check_name(job.job)
            display = safe_check_name(job.name or job.job)
            if job_key is None or display is None:
                continue
            versions = versions_by_name.get(display) or versions_by_name.get(job_key) or ()
            if versions:
                check_names = [
                    name
                    for version in versions
                    for name in (safe_check_name(f"{display} ({version})"),)
                    if name is not None
                ]
            else:
                check_names = [display]
            if not check_names:
                continue
            candidates.append(
                {
                    "workflow": relative,
                    "job": job_key,
                    "name": display,
                    "check_names": list(dict.fromkeys(check_names)),
                    "continue_on_error": bool(job.continue_on_error),
                }
            )
    return candidates


def _candidate_check_names(
    context: UiContext, root: Path, candidates: Sequence[Mapping[str, Any]]
) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()

    def add(value: Any) -> None:
        checked = safe_check_name(value)
        if checked is not None and checked not in seen:
            seen.add(checked)
            names.append(checked)

    try:
        _present, existing = ci_guidance_module._existing_ci(context, root)
        for value in existing:
            add(value)
    except Exception:  # noqa: BLE001 - guidance failure must not break binding
        pass
    try:
        for value in detection_module._ci_checks(context, root):
            add(value)
    except Exception:  # noqa: BLE001 - detection failure must not break binding
        pass
    for candidate in candidates:
        for value in candidate.get("check_names") or ():
            add(value)
    return names


def _parse_apps(path: Path) -> list[dict[str, Any]]:
    text = _read_text(path, max_bytes=200_000)
    if text is None:
        return []
    apps: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in text.splitlines():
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
        if key in {"app_id", "installation_id"}:
            # Match _positive_int: only ASCII decimals are ids. Non-ASCII
            # digits would either crash int() ("²") or be coerced to a
            # different id ("١٢٣" -> 123); keep the raw text so downstream
            # validation fails closed instead.
            if value.isascii() and value.isdecimal():
                try:
                    current[key] = int(value)
                except ValueError:
                    current[key] = value
            else:
                current[key] = value
        elif key in {"role", "slug"}:
            current[key] = value
    if current is not None:
        apps.append(current)
    return apps


def _adjudicator_identity(
    root: Path, context: UiContext | None
) -> dict[str, Any]:
    for app in _parse_apps(root / "root" / "apps.yaml"):
        if str(app.get("role") or "").strip().lower() != "adjudicator":
            continue
        app_id = _positive_int(app.get("app_id"))
        installation_id = _positive_int(app.get("installation_id"))
        slug = app.get("slug")
        if app_id is not None:
            return {
                "app_id": app_id,
                "installation_id": installation_id,
                "slug": slug if isinstance(slug, str) and slug else None,
                "source": "root/apps.yaml",
            }
    if context is not None and context.config is not None:
        app_config = context.config.app
        app_id = _positive_int(getattr(app_config, "app_id", None))
        installation_id = _positive_int(
            getattr(app_config, "installation_id", None)
        )
        slug = getattr(app_config, "slug", None)
        if app_id is not None:
            return {
                "app_id": app_id,
                "installation_id": installation_id,
                "slug": slug if isinstance(slug, str) and slug else None,
                "source": "change-harness.yaml",
            }
    return {
        "app_id": None,
        "installation_id": None,
        "slug": None,
        "source": None,
    }


def _secret_key(key: Any) -> bool:
    lowered = str(key).lower()
    return any(marker in lowered for marker in _SECRET_KEY_MARKERS)


def _contains_secret_value(value: Any) -> bool:
    if isinstance(value, str):
        upper = value.upper()
        if any(marker in upper for marker in _SECRET_VALUE_MARKERS):
            return True
        return bool(
            re.search(
                r"\b(?:password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S+",
                value,
                re.IGNORECASE,
            )
        )
    if isinstance(value, Mapping):
        return any(
            _secret_key(key) or _contains_secret_value(item)
            for key, item in value.items()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_secret_value(item) for item in value)
    return False


def _validate_action_payload(payload: Mapping[str, Any]) -> None:
    for key in payload:
        if key == "preview_token":
            continue
        if _secret_key(key):
            raise CiBindingError(
                "ui.ci_binding.secret_material",
                "CI binding requests never accept secret material",
            )
    unknown = set(payload) - _ACTION_FIELDS
    if unknown:
        raise CiBindingError(
            "ui.ci_binding.invalid",
            "unsupported CI binding fields are present",
        )
    for key, value in payload.items():
        if key == "preview_token":
            continue
        if _contains_secret_value(value):
            raise CiBindingError(
                "ui.ci_binding.secret_material",
                "CI binding requests never accept secret material",
            )


def _select_candidate(
    candidates: Sequence[Mapping[str, Any]],
    *,
    workflow: Any,
    job: Any,
) -> Mapping[str, Any]:
    if not candidates:
        raise CiBindingError(
            "ui.ci_binding.no_candidates",
            "no GitHub workflow jobs were detected to bind",
        )
    workflow_filter: str | None = None
    if workflow is not None:
        if not isinstance(workflow, str) or not workflow.strip():
            raise CiBindingError(
                "ui.ci_binding.invalid_workflow", "workflow must be a non-empty string"
            )
        raw = workflow.strip().replace("\\", "/")
        if raw.startswith("/") or ".." in raw.split("/"):
            raise CiBindingError(
                "ui.ci_binding.invalid_workflow", "workflow path must stay in the repository"
            )
        if "/" in raw:
            if _WORKFLOW_PATH.fullmatch(raw) is None:
                raise CiBindingError(
                    "ui.ci_binding.invalid_workflow",
                    "workflow must be a .github/workflows/*.yml or *.yaml path",
                )
            workflow_filter = raw
        else:
            workflow_matches = [
                str(candidate["workflow"])
                for candidate in candidates
                if Path(str(candidate["workflow"])).name == raw
            ]
            if len(workflow_matches) == 1:
                workflow_filter = workflow_matches[0]
            elif not workflow_matches:
                raise CiBindingError(
                    "ui.ci_binding.unknown_workflow",
                    "workflow does not match a detected workflow file",
                )
            else:
                raise CiBindingError(
                    "ui.ci_binding.ambiguous_workflow",
                    "workflow basename matches multiple workflow files; use the full path",
                )
    job_filter: str | None = None
    if job is not None:
        cleaned = safe_check_name(job)
        if cleaned is None:
            raise CiBindingError(
                "ui.ci_binding.invalid_job", "job must be a safe workflow job name"
            )
        job_filter = cleaned
    matching = [
        candidate
        for candidate in candidates
        if (workflow_filter is None or candidate["workflow"] == workflow_filter)
        and (
            job_filter is None
            or job_filter in {candidate["job"], candidate["name"]}
        )
    ]
    if not matching:
        raise CiBindingError(
            "ui.ci_binding.job_not_found",
            "no detected workflow job matches the requested binding target",
        )
    if len(matching) > 1 and (workflow_filter is None or job_filter is None):
        raise CiBindingError(
            "ui.ci_binding.selection_required",
            "bind an exact workflow and job from the detected candidates",
        )
    if len(matching) > 1:
        raise CiBindingError(
            "ui.ci_binding.ambiguous_job",
            "workflow job name matches multiple candidate jobs",
        )
    return matching[0]


def resolve_ci_binding(
    entry: RepoEntry,
    payload: Mapping[str, Any],
    *,
    context: UiContext | None = None,
) -> dict[str, Any]:
    """Validate a preview/confirm request into one exact non-secret target."""

    if not isinstance(payload, Mapping):
        raise CiBindingError(
            "ui.ci_binding.invalid", "CI binding request must be an object"
        )
    _validate_action_payload(payload)
    context = _context_for(entry, context)
    root = Path(entry.path)
    effective_payload: dict[str, Any] = {
        key: value
        for key, value in payload.items()
        if key not in {"preview", "preview_token", "binding"}
    }
    nested = payload.get("binding")
    if nested is not None:
        if not isinstance(nested, Mapping):
            raise CiBindingError(
                "ui.ci_binding.invalid", "binding must be an object"
            )
        unknown_nested = set(nested) - _BINDING_FIELDS
        if unknown_nested:
            raise CiBindingError(
                "ui.ci_binding.invalid",
                "unsupported CI binding target fields are present",
            )
        nested_repo = _clean_repo(nested.get("repo")) if "repo" in nested else None
        expected_repo = _repository_full_name(context, entry)
        if "repo" in nested and (
            nested_repo is None
            or expected_repo is None
            or nested_repo.casefold() != expected_repo.casefold()
        ):
            raise CiBindingError(
                "ui.ci_binding.repo_mismatch",
                "binding repository must match the selected repository",
            )
        for key in _BINDING_FIELDS - {"repo"}:
            if key not in nested:
                continue
            if key in effective_payload and effective_payload[key] != nested[key]:
                raise CiBindingError(
                    "ui.ci_binding.invalid",
                    "top-level binding fields conflict with the binding object",
                )
            effective_payload[key] = nested[key]
    payload = effective_payload
    platform = ci_guidance_module._resolve_platform(context, root)
    support = host_ci_support(platform)
    if not support.get("binding_supported"):
        raise CiBindingError(
            "ui.ci_binding.unsupported_host",
            f"CI binding is not supported for host '{platform}': {support.get('reason')}",
        )
    repo = _repository_full_name(context, entry)
    if repo is None:
        raise CiBindingError(
            "ui.ci_binding.repo_required",
            "an exact owner/name GitHub repository is required to bind CI",
        )
    protected = detection_module.protected_branch(context)
    protected = _clean_branch(protected, default="main")
    branch_value = payload.get("branch")
    protected_value = payload.get("protected_branch")
    selected_branch = protected
    if branch_value is not None or protected_value is not None:
        if (
            branch_value is not None
            and protected_value is not None
            and str(branch_value).strip() != str(protected_value).strip()
        ):
            raise CiBindingError(
                "ui.ci_binding.branch_mismatch",
                "branch and protected_branch must agree",
            )
        selected_branch = _clean_branch(
            branch_value if branch_value is not None else protected_value,
            default=protected,
        )
    if selected_branch != protected:
        raise CiBindingError(
            "ui.ci_binding.branch_mismatch",
            f"binding branch must match the protected branch '{protected}'",
        )
    candidates = _workflow_candidates(root)
    candidate = _select_candidate(
        candidates,
        workflow=payload.get("workflow"),
        job=payload.get("job"),
    )
    raw_expected = payload.get("expected_check_names")
    raw_alias = payload.get("check_names")
    if raw_expected is not None and raw_alias is not None:
        if raw_expected != raw_alias:
            raise CiBindingError(
                "ui.ci_binding.invalid_check_names",
                "expected_check_names and check_names disagree",
            )
    if raw_expected is None:
        raw_expected = raw_alias
    if raw_expected is None:
        raw_names: Sequence[Any] = candidate.get("check_names") or [
            candidate.get("name")
        ]
    elif isinstance(raw_expected, (list, tuple)) and not isinstance(raw_expected, str):
        raw_names = raw_expected
    else:
        raise CiBindingError(
            "ui.ci_binding.invalid_check_names",
            "expected_check_names must be a list of check names",
        )
    names: list[str] = []
    for raw in raw_names:
        name = safe_check_name(raw)
        if name is None:
            raise CiBindingError(
                "ui.ci_binding.invalid_check_names",
                "expected check names must be safe, non-empty exact names",
            )
        if name not in names:
            names.append(name)
    if not names or len(names) > model._MAX_CHECK_NAMES:
        raise CiBindingError(
            "ui.ci_binding.invalid_check_names",
            "bind between 1 and 50 exact expected check names",
        )
    raw_app = payload.get("expected_app_id")
    app_alias = payload.get("app_id")
    if raw_app is not None and app_alias is not None and raw_app != app_alias:
        raise CiBindingError(
            "ui.ci_binding.invalid_app_identity",
            "expected_app_id and app_id disagree",
        )
    if raw_app is None:
        raw_app = app_alias
    app_id = None
    if raw_app is not None:
        app_id = _positive_int(raw_app)
        if app_id is None:
            raise CiBindingError(
                "ui.ci_binding.invalid_app_identity",
                "expected_app_id must be a positive integer",
            )
    raw_installation = payload.get("expected_installation_id")
    installation_alias = payload.get("installation_id")
    if (
        raw_installation is not None
        and installation_alias is not None
        and raw_installation != installation_alias
    ):
        raise CiBindingError(
            "ui.ci_binding.invalid_app_identity",
            "expected_installation_id and installation_id disagree",
        )
    if raw_installation is None:
        raw_installation = installation_alias
    installation_id = None
    if raw_installation is not None:
        installation_id = _positive_int(raw_installation)
        if installation_id is None:
            raise CiBindingError(
                "ui.ci_binding.invalid_app_identity",
                "expected_installation_id must be a positive integer",
            )
    target = model.CiBindingTarget(
        repo=repo,
        branch=protected,
        workflow=str(candidate["workflow"]),
        job=str(candidate["job"]),
        expected_check_names=tuple(names),
        expected_app_id=app_id,
        expected_installation_id=installation_id,
    )
    return target.to_dict()


def binding_digest(binding: Mapping[str, Any]) -> str:
    canonical = {
        "repo": binding.get("repo"),
        "branch": binding.get("branch"),
        "workflow": binding.get("workflow"),
        "job": binding.get("job"),
        "expected_check_names": list(binding.get("expected_check_names") or ()),
        "expected_app_id": binding.get("expected_app_id"),
        "expected_installation_id": binding.get("expected_installation_id"),
    }
    payload = json.dumps(
        canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _validate_binding(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise CiBindingError(
            "ui.ci_binding.state_invalid", "stored CI binding is not an object"
        )
    for key, item in value.items():
        if _secret_key(key) and key not in {"expected_check_names"}:
            raise CiBindingError(
                "ui.ci_binding.state_invalid", "stored CI binding contains a secret field"
            )
        if _contains_secret_value(item):
            raise CiBindingError(
                "ui.ci_binding.state_invalid", "stored CI binding contains secret material"
            )
    repo = _clean_repo(value.get("repo"))
    branch = value.get("branch")
    workflow = value.get("workflow")
    job = safe_check_name(value.get("job"))
    raw_names = value.get("expected_check_names")
    if repo is None or not isinstance(branch, str) or _BRANCH.fullmatch(branch) is None:
        raise CiBindingError(
            "ui.ci_binding.state_invalid", "stored CI binding target is malformed"
        )
    if (
        not isinstance(workflow, str)
        or _WORKFLOW_PATH.fullmatch(workflow) is None
        or job is None
        or not isinstance(raw_names, list)
        or not raw_names
        or len(raw_names) > model._MAX_CHECK_NAMES
    ):
        raise CiBindingError(
            "ui.ci_binding.state_invalid", "stored CI binding target is malformed"
        )
    names: list[str] = []
    for raw in raw_names:
        name = safe_check_name(raw)
        if name is None:
            raise CiBindingError(
                "ui.ci_binding.state_invalid", "stored CI binding check name is malformed"
            )
        if name not in names:
            names.append(name)
    app_id = value.get("expected_app_id")
    installation_id = value.get("expected_installation_id")
    if app_id is not None and _positive_int(app_id) is None:
        raise CiBindingError(
            "ui.ci_binding.state_invalid", "stored CI binding App id is malformed"
        )
    if installation_id is not None and _positive_int(installation_id) is None:
        raise CiBindingError(
            "ui.ci_binding.state_invalid",
            "stored CI binding installation id is malformed",
        )
    cleaned = {
        "repo": repo,
        "branch": branch,
        "protected_branch": branch,
        "workflow": workflow,
        "job": job,
        "expected_check_names": names,
        "expected_app_id": _positive_int(app_id),
        "expected_installation_id": _positive_int(installation_id),
    }
    if isinstance(value.get("bound_at"), str) and value["bound_at"]:
        cleaned["bound_at"] = value["bound_at"]
    return cleaned


class CiBindingStore:
    """Non-secret local binding records outside the repository."""

    def __init__(self, state_dir: Path | str) -> None:
        self.state_dir = Path(state_dir).expanduser()

    def _path(self, repo_id: str) -> Path:
        digest = hashlib.sha256(repo_id.encode("utf-8")).hexdigest()[:24]
        return self.state_dir / f"ci-binding-{digest}.json"

    def load(self, repo_id: str) -> dict[str, Any] | None:
        if not repo_id:
            return None
        path = self._path(repo_id)
        try:
            if path.is_symlink():
                raise CiBindingError(
                    "ui.ci_binding.state_invalid", "stored CI binding path is a symlink"
                )
            if not path.is_file():
                return None
            if path.stat().st_size > _MAX_STATE_BYTES:
                raise CiBindingError(
                    "ui.ci_binding.state_invalid", "stored CI binding is too large"
                )
            document = json.loads(path.read_text(encoding="utf-8"))
        except CiBindingError:
            raise
        except (OSError, UnicodeDecodeError, ValueError):
            raise CiBindingError(
                "ui.ci_binding.state_invalid", "stored CI binding state could not be read"
            ) from None
        if (
            not isinstance(document, Mapping)
            or document.get("schema") != STATE_SCHEMA
        ):
            raise CiBindingError(
                "ui.ci_binding.state_invalid", "stored CI binding state has an unknown schema"
            )
        return _validate_binding(document.get("binding"))

    def save(self, repo_id: str, binding: Mapping[str, Any]) -> dict[str, Any]:
        if not repo_id:
            raise CiBindingError(
                "ui.ci_binding.state_invalid", "repository id is required"
            )
        cleaned = _validate_binding(binding)
        cleaned["bound_at"] = _now()
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.state_dir, 0o700)
        except OSError:
            pass
        target = self._path(repo_id)
        if target.is_symlink():
            raise CiBindingError(
                "ui.ci_binding.state_invalid", "CI binding state target is a symlink"
            )
        payload = json.dumps(
            {"schema": STATE_SCHEMA, "binding": cleaned},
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
        return cleaned


def _preview_document(
    entry: RepoEntry,
    binding: Mapping[str, Any],
    *,
    state_dir: Path | str | None,
    context: UiContext,
) -> dict[str, Any]:
    stored: dict[str, Any] | None = None
    if state_dir is not None:
        try:
            stored = CiBindingStore(state_dir).load(entry.repo_id)
        except CiBindingError:
            stored = None
    current_status = "bound" if stored is not None else "unbound"
    workflow = str(binding["workflow"])
    job = str(binding["job"])
    names = list(binding["expected_check_names"])
    digest = binding_digest(binding)
    local_head = _head_sha(Path(entry.path))
    return {
        "schema": ACTION_SCHEMA,
        "safe_action": "ci-binding",
        "preview": True,
        "repo": binding["repo"],
        "host": "github",
        "status": current_status,
        "evidence_obs": "unobserved",
        "protected_branch": binding["branch"],
        "workflow": workflow,
        "job": job,
        "expected_check_names": names,
        "local_head_sha": local_head,
        "candidate_check_names": _candidate_check_names(
            context, Path(entry.path), _workflow_candidates(Path(entry.path))
        ),
        "observed_check_names": [],
        "binding": dict(binding),
        "digest": digest,
        "writes_repository": False,
        "writes_local_state": True,
        "writes": ["local ci-binding state (outside repository)"],
        "would_write": ["ci-binding local state"],
        "protected": False,
        "passing": False,
        "authorizes_merge": False,
        "claims_protection": False,
        "claims_passing_verdict": False,
        "notes": [
            "Preview only; confirming records a local non-secret binding outside the repository.",
            "A binding never enables protection, required checks, or merge authority, and never claims passing before a matching check-run is observed.",
        ],
        "generated_at": _now(),
    }


def preview_ci_binding(
    entry: RepoEntry,
    payload: Mapping[str, Any],
    *,
    state_dir: Path | str | None = None,
    context: UiContext | None = None,
) -> dict[str, Any]:
    context = _context_for(entry, context)
    binding = resolve_ci_binding(entry, payload, context=context)
    return _preview_document(
        entry, binding, state_dir=state_dir, context=context
    )


def confirm_ci_binding(
    entry: RepoEntry,
    binding: Mapping[str, Any],
    *,
    state_dir: Path | str,
) -> dict[str, Any]:
    cleaned = CiBindingStore(state_dir).save(entry.repo_id, binding)
    return {
        "schema": ACTION_SCHEMA,
        "safe_action": "ci-binding",
        "preview": False,
        "bound": True,
        "written": True,
        "repo": cleaned["repo"],
        "host": "github",
        "status": "bound",
        "evidence_obs": "unobserved",
        "protected_branch": cleaned["branch"],
        "workflow": cleaned["workflow"],
        "job": cleaned["job"],
        "expected_check_names": list(cleaned["expected_check_names"]),
        "observed_check_names": [],
        "binding": _binding_view(cleaned, ()),
        "writes_repository": False,
        "writes_local_state": True,
        "written_paths": ["local ci-binding state (outside repository)"],
        "protected": False,
        "passing": False,
        "authorizes_merge": False,
        "claims_protection": False,
        "claims_passing_verdict": False,
        "notes": [
            "Binding confirmed locally; it does not imply protection or a passing verdict.",
            "Observed evidence appears only after a matching provider check-run is read for the bound head SHA.",
        ],
        "generated_at": _now(),
    }


def _binding_view(
    binding: Mapping[str, Any], observed_names: Sequence[str]
) -> dict[str, Any]:
    view = dict(binding)
    view["protected_branch"] = binding.get("branch")
    view["observed_check_names"] = list(observed_names)
    return view


def _base_document(
    *,
    context: UiContext,
    entry: RepoEntry,
    platform: str,
    support: Mapping[str, Any],
    candidates: Sequence[Mapping[str, Any]],
    candidate_names: Sequence[str],
) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "repo": _repository_full_name(context, entry) or entry.full_name,
        "host": platform,
        "platform": platform,
        "protected_branch": _clean_branch(
            detection_module.protected_branch(context), default="main"
        ),
        "workflow": None,
        "job": None,
        "status": "unbound",
        "evidence_obs": "unobserved",
        "binding": None,
        "expected_check_names": [],
        "candidate_check_names": list(candidate_names),
        "candidates": [dict(candidate) for candidate in candidates],
        "observed_check_names": [],
        "observed_checks": [],
        "missing_check_names": [],
        "head_sha": None,
        "reasons": [],
        "reason": None,
        "reason_code": "unbound",
        "supported": bool(support.get("supported")),
        "binding_supported": bool(support.get("binding_supported")),
        "observation_supported": bool(
            support.get("check_run_observation_supported")
        ),
        "support_status": support.get("status"),
        "live_support": support.get("live_support"),
        "capability": dict(support),
        "protected": False,
        "passing": False,
        "passes_verification": False,
        "authorizes_merge": False,
        "claims_protection": False,
        "claims_passing_verdict": False,
        "read_only": True,
        "network": False,
        "notes": [
            "A CI binding is a local, non-secret statement of the exact repository, protected branch, workflow/job and expected check names.",
            "Candidate check names come from local detection only and are kept separate from observed check names.",
            "Observed evidence requires a real check-run for the bound head SHA with the expected name and verified App identity; binding never implies protection or a passing verdict.",
        ],
        "generated_at": _now(),
    }


def build_ci_binding(
    entry: RepoEntry,
    *,
    state_dir: Path | str | None = None,
    transport: Any = None,
    token_provider: Any = None,
    head_sha: str | None = None,
    observer: Any = None,
    context: UiContext | None = None,
) -> dict[str, Any]:
    """Build the host-neutral CI binding/observation document for one repo."""

    context = _context_for(entry, context)
    root = Path(entry.path)
    platform = ci_guidance_module._resolve_platform(context, root)
    support = host_ci_support(platform)
    candidates = _workflow_candidates(root)
    candidate_names = _candidate_check_names(context, root, candidates)
    local_head = _head_sha(root)
    document = _base_document(
        context=context,
        entry=entry,
        platform=platform,
        support=support,
        candidates=candidates,
        candidate_names=candidate_names,
    )
    document["local_head_sha"] = local_head
    if not support.get("binding_supported"):
        reason = str(support.get("reason") or "CI binding is unsupported for this host")
        document["status"] = "unbound"
        document["evidence_obs"] = "unobserved"
        document["reason"] = reason
        document["reasons"] = [reason]
        document["reason_code"] = "unsupported_host"
        return document
    repo = _clean_repo(document["repo"])
    if repo is None:
        document["status"] = "error"
        document["evidence_obs"] = "error"
        document["reason"] = "an exact owner/name GitHub repository is required"
        document["reasons"] = [document["reason"]]
        document["reason_code"] = "repo_required"
        return document
    document["repo"] = repo
    stored: dict[str, Any] | None = None
    if state_dir is not None:
        try:
            stored = CiBindingStore(state_dir).load(entry.repo_id)
        except CiBindingError as exc:
            document["status"] = "error"
            document["evidence_obs"] = "error"
            document["reason"] = exc.message
            document["reasons"] = [exc.message]
            document["reason_code"] = "state_invalid"
            return document
    if stored is None:
        document["reason"] = (
            "no CI check binding is confirmed; candidate check names are local "
            "detection only, not observed evidence"
        )
        document["reasons"] = [document["reason"]]
        document["reason_code"] = "unbound"
        return document
    document["binding"] = _binding_view(stored, ())
    document["workflow"] = stored["workflow"]
    document["job"] = stored["job"]
    document["expected_check_names"] = list(stored["expected_check_names"])
    document["status"] = "bound"
    document["reason_code"] = "evidence_not_observed"
    if (
        stored["repo"].casefold() != repo.casefold()
        or stored["branch"] != document["protected_branch"]
    ):
        reason = "stored binding target does not match the current repository or protected branch"
        document["status"] = "mismatch"
        document["evidence_obs"] = "mismatch"
        document["reason"] = reason
        document["reasons"] = [reason]
        document["reason_code"] = "target_mismatch"
        return document
    selected_head: str | None
    if head_sha is not None:
        if not isinstance(head_sha, str) or _SHA.fullmatch(head_sha.strip()) is None:
            reason = "head_sha must be a 40-character commit SHA"
            document["status"] = "error"
            document["evidence_obs"] = "error"
            document["reason"] = reason
            document["reasons"] = [reason]
            document["reason_code"] = "invalid_head_sha"
            return document
        selected_head = head_sha.strip().lower()
    else:
        selected_head = local_head
    if selected_head is None:
        reason = "no local HEAD commit SHA is available for check-run observation"
        document["status"] = "bound"
        document["evidence_obs"] = "unobserved"
        document["reason"] = reason
        document["reasons"] = [reason]
        document["reason_code"] = "head_sha_required"
        return document
    document["head_sha"] = selected_head
    adjudicator = _adjudicator_identity(root, context)
    if observer is None:
        try:
            observer = GitHubCheckRunObserver(
                transport=transport, token_provider=token_provider
            )
        except ValueError as exc:
            reason = str(exc)
            document["status"] = "error"
            document["evidence_obs"] = "error"
            document["reason"] = reason
            document["reasons"] = [reason]
            document["reason_code"] = "observer_invalid"
            return document
    try:
        result = observer.observe(
            repo=repo,
            head_sha=selected_head,
            expected_check_names=stored["expected_check_names"],
            expected_app_id=stored.get("expected_app_id"),
            expected_installation_id=stored.get("expected_installation_id"),
            adjudicator_app_id=adjudicator.get("app_id"),
            adjudicator_installation_id=adjudicator.get("installation_id"),
        )
    except Exception as exc:  # noqa: BLE001 - never surface observer exception details
        reason = f"check-run observer failed ({exc.__class__.__name__})"
        document["status"] = "error"
        document["evidence_obs"] = "error"
        document["reason"] = reason
        document["reasons"] = [reason]
        document["reason_code"] = "observer_failed"
        return document
    document["network"] = getattr(result, "reason_code", None) not in {
        "auth_required",
        "token_provider_failed",
    }
    status = str(getattr(result, "status", "error"))
    evidence_obs = str(getattr(result, "evidence_obs", "unobserved"))
    if status not in model.STATUSES:
        status = "error"
        evidence_obs = "error"
    if evidence_obs not in model.EVIDENCE_OBS_STATES:
        evidence_obs = "error"
    if evidence_obs == "observed" and status != "observed":
        evidence_obs = "unobserved"
    if status == "observed" and evidence_obs != "observed":
        status = "error"
        evidence_obs = "error"
    observed_names_raw = getattr(result, "observed_check_names", ()) or ()
    observed_names = [
        name for value in observed_names_raw if (name := safe_check_name(value)) is not None
    ]
    observed_checks_raw = getattr(result, "observed_checks", ()) or ()
    observed_checks: list[dict[str, Any]] = []
    for item in observed_checks_raw:
        if hasattr(item, "to_dict"):
            value = item.to_dict()
            if isinstance(value, Mapping):
                observed_checks.append(dict(value))
        elif isinstance(item, Mapping):
            observed_checks.append(dict(item))
    missing_raw = getattr(result, "missing_check_names", ()) or ()
    missing_names = [
        name for value in missing_raw if (name := safe_check_name(value)) is not None
    ]
    reasons_raw = getattr(result, "reasons", ()) or ()
    reasons = [str(value) for value in reasons_raw if isinstance(value, str) and value]
    reason_code = getattr(result, "reason_code", None)
    document["status"] = status
    document["evidence_obs"] = evidence_obs
    document["observed_check_names"] = observed_names
    document["observed_checks"] = observed_checks
    document["missing_check_names"] = missing_names
    document["reasons"] = reasons
    document["reason"] = "; ".join(reasons) if reasons else None
    document["reason_code"] = reason_code if isinstance(reason_code, str) else None
    document["binding"] = _binding_view(stored, observed_names)
    if evidence_obs == "observed":
        document["observed_at"] = _now()
    return document


__all__ = [
    "ACTION_SCHEMA",
    "CiBindingError",
    "CiBindingStore",
    "SCHEMA",
    "STATE_SCHEMA",
    "binding_digest",
    "build_ci_binding",
    "confirm_ci_binding",
    "default_ci_binding_state_dir",
    "preview_ci_binding",
    "resolve_ci_binding",
]
