#!/usr/bin/env python
"""Dry-run PPTForge consumer-config activation planner.

The planner sits on top of :mod:`tools.pptforge_kit`: it accepts the same kit
plan (or an already built kit) and derives the final-state consumer
``change-harness.yaml`` and ``profiles/r3.json`` candidates. It validates both
documents with the existing :mod:`change_harness.consumer_config` and
:mod:`change_harness.verification` loaders, requires the R3 enforce policy, the
preserved ``quality (3.11/3.12/3.13)`` matrix, a base-ref check,
``change-harness/verdict``, an advisory-only ``render-preview``, and a base-ref
verification provider with the hidden suite disabled.

``build_activation`` is pure data construction. ``preview_activation`` describes
the exact candidate bytes and touches no filesystem path under the caller root.
``write_activation`` is opt-in (``confirm=True``) and writes only
``change-harness.candidate.yaml`` and ``profiles/r3.candidate.json`` below the
caller root. Live consumer files, ``root/`` documents, key material, workflows,
and policies are never written. Existing non-empty candidates are refused
unless ``force=True``. The write is atomic with rollback. No network access is
performed and nothing is signed or activated.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import os
import re
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any, NoReturn

_REPOSITORY = Path(__file__).resolve().parents[1]
_SOURCE = _REPOSITORY / "src"
if str(_SOURCE) not in sys.path:
    sys.path.insert(0, str(_SOURCE))

from change_harness import consumer_config, verification  # noqa: E402
from change_harness.r3_provision import (  # noqa: E402
    build_verification_provider,
    validate_verification_provider,
)

ACTIVATION_SCHEMA = "change-harness/pptforge-activation/v0.1"
PLAN_SCHEMA = "change-harness/pptforge-activation-plan/v0.1"
PREVIEW_SCHEMA = "change-harness/pptforge-activation-preview/v0.1"
WRITE_SCHEMA = "change-harness/pptforge-activation-write/v0.1"

LIVE_CONFIG_FILE = "change-harness.yaml"
LIVE_PROFILE_FILE = "profiles/r3.json"
CONFIG_FILE = "change-harness.candidate.yaml"
PROFILE_FILE = "profiles/r3.candidate.json"

ACTIVATION_FILES: tuple[tuple[str, str], ...] = (
    ("config", CONFIG_FILE),
    ("profile", PROFILE_FILE),
)

QUALITY_CHECKS = ("quality (3.11)", "quality (3.12)", "quality (3.13)")
BASE_REF_CHECK = "base-ref"
VERDICT_CHECK = "change-harness/verdict"
ADVISORY_CHECK = "render-preview"
REQUIRED_CHECKS = (*QUALITY_CHECKS, BASE_REF_CHECK, VERDICT_CHECK)
BASE_REF_WORKFLOW = ".github/workflows/base-ref.yml"

_PLAN_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "reviewers",
        "grant",
        "verification",
        "root_principal",
        "author_principal",
        "config",
        "config_path",
        "profile",
        "profile_path",
        "required_checks",
        "quality_versions",
        "base_ref_check",
        "live_config_path",
        "live_profile_path",
        "root",
        "kit",
    }
)
_ACTIVATION_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "status",
        "candidate_only",
        "unsigned",
        "private_keys",
        "config",
        "profile",
        "verification",
        "required_checks",
        "live_paths",
        "candidate_paths",
        "checks",
    }
)
_PROFILE_FIELDS = frozenset(
    {
        "schema",
        "project",
        "phases",
        "cadences",
        "risks",
        "capability",
        "autonomy_ceiling",
        "externally_satisfied",
        "external_tests",
    }
)
_PHASE_FIELDS = frozenset({"command", "timeout", "junit"})
_REVIEWER_FIELDS = (
    "seat",
    "principal",
    "command",
    "adapter",
    "vendor",
    "model_family",
    "framework",
    "context",
)
_CONFIG_ORDER = (
    "schema",
    "repo",
    "repository",
    "mode",
    "layout",
    "autonomy",
    "author",
    "profile",
    "reviewers",
    "root",
    "app",
    "runner",
    "ownership",
    "protected_paths",
    "policy",
    "policy_overlay",
    "overlay",
    "reuse",
    "detected",
    "branch",
    "required_checks",
    "environment",
    "merge_queue",
    "protections",
)

_REPO_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_YAML_SAFE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:/@+-]*\Z")
_YAML_RESERVED = frozenset(
    {"null", "true", "false", "yes", "no", "on", "off", "~"}
)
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
_FORBIDDEN_PREFIXES = frozenset({"root", "keys", "secrets", ".github"})

_DEFAULT_PROFILE: dict[str, Any] = {
    "schema": "change-harness/verification-profile/v0.1",
    "phases": {
        "static": {
            "command": "python -m ruff check src tests",
            "timeout": 600,
        },
        "format": {
            "command": "python -m ruff format --check src tests",
            "timeout": 300,
        },
        "build": {
            "command": "python -m build",
            "timeout": 900,
        },
        "tests": {
            "command": "python -m pytest",
            "timeout": 1800,
        },
        "render": {
            "command": "python -m pptforge render examples/sample_spec.yaml --check",
            "timeout": 900,
        },
    },
    "cadences": {
        "verify": ["static", "format", "build", "tests"],
        "merge": ["static", "format", "build", "tests", "render"],
        "daily": ["static", "format", "build", "tests", "render"],
        "weekly": ["merge"],
    },
    "risks": {
        "R0": ["static", "format"],
        "R1": ["tests"],
        "R2": ["static", "format", "build", "tests"],
        "R3": ["static", "format", "build", "tests", "render"],
    },
    "capability": {
        "build": True,
        "tests": True,
        "docs": False,
        "e2e": True,
        "nonfunctional": False,
    },
    "autonomy_ceiling": "R3",
}

_KIT_MODULE: Any | None = None


class PPTForgeActivationError(ValueError):
    """A PPTForge activation cannot be built, previewed, or written safely."""


ActivationError = PPTForgeActivationError


def _fail(message: str) -> NoReturn:
    raise PPTForgeActivationError(message)


def _call(function: Any, *args: object, **kwargs: object) -> Any:
    try:
        return function(*args, **kwargs)
    except (consumer_config.ConsumerConfigError, ValueError, OSError) as exc:
        raise PPTForgeActivationError(str(exc)) from exc


def _load_kit_module() -> Any:
    global _KIT_MODULE
    if _KIT_MODULE is not None:
        return _KIT_MODULE
    path = Path(__file__).resolve().with_name("pptforge_kit.py")
    if not path.is_file():
        _fail("tools/pptforge_kit.py is required to build an activation")
    spec = importlib.util.spec_from_file_location(
        "_pptforge_activation_kit", path
    )
    if spec is None or spec.loader is None:
        _fail("cannot load tools/pptforge_kit.py")
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    _KIT_MODULE = module
    return module


def _reject_unsafe_strings(value: object, label: str = "activation") -> None:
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
    if isinstance(value, (bytes, bytearray)):
        return
    if isinstance(value, Sequence):
        for index, item in enumerate(value):
            _reject_unsafe_strings(item, f"{label}[{index}]")


def _repo_text(value: object, name: str = "repo") -> str:
    if not isinstance(value, str):
        _fail(f"{name} must be a string")
    if not value or value != value.strip():
        _fail(f"{name} must be a non-empty string without surrounding whitespace")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        _fail(f"{name} must not contain control characters")
    if _REPO_NAME.fullmatch(value) is None:
        _fail(f"{name} must be an 'owner/name' repository identifier")
    return value


def _relative_path(value: object, name: str) -> str:
    if not isinstance(value, str):
        _fail(f"{name} must be a relative path string")
    if not value or value != value.strip():
        _fail(f"{name} must be a non-empty relative path without whitespace")
    if value.startswith(("/", "\\")) or _WINDOWS_ABSOLUTE.match(value):
        _fail(f"{name} must be relative to the repository root")
    parts = re.split(r"[\\/]+", value)
    if any(part in {"", ".", ".."} for part in parts):
        _fail(f"{name} must stay inside the repository root")
    return value


def _candidate_path(live: str) -> str:
    path = PurePosixPath(live)
    name = path.name
    if name.endswith(".yaml"):
        candidate = name[: -len(".yaml")] + ".candidate.yaml"
    elif name.endswith(".yml"):
        candidate = name[: -len(".yml")] + ".candidate.yml"
    elif name.endswith(".json"):
        candidate = name[: -len(".json")] + ".candidate.json"
    else:
        _fail(f"cannot derive a candidate name for {live!r}")
    return str(path.with_name(candidate))


def _load_plan_document(plan: object) -> Mapping[str, Any]:
    if isinstance(plan, Mapping):
        return plan
    if isinstance(plan, (str, Path)):
        try:
            document = consumer_config.load_document(plan)
        except consumer_config.ConsumerConfigError as exc:
            raise PPTForgeActivationError(str(exc)) from exc
        if not isinstance(document, Mapping):
            _fail("plan document must be an object")
        return document
    _fail("plan must be a mapping or a local JSON/YAML file path")


def _plan_document(plan: object) -> Mapping[str, Any]:
    document = _load_plan_document(plan)
    kit = _load_kit_module()
    if document.get("schema") == kit.KIT_SCHEMA:
        _call(kit.validate_kit, document)
        _reject_unsafe_strings(document, "plan document")
        return document
    unknown = sorted(set(document) - _PLAN_FIELDS)
    if unknown:
        _fail(f"plan document has unknown fields: {', '.join(map(str, unknown))}")
    schema = document.get("schema")
    if schema is not None and schema not in (PLAN_SCHEMA, kit.PLAN_SCHEMA):
        _fail(f"plan schema must be {PLAN_SCHEMA} or {kit.PLAN_SCHEMA}")
    _reject_unsafe_strings(document, "plan document")
    return document


def _kit_document(plan: Mapping[str, Any]) -> Mapping[str, Any] | None:
    kit = _load_kit_module()
    if plan.get("schema") == kit.KIT_SCHEMA:
        _call(kit.validate_kit, plan)
        return plan
    if "kit" in plan:
        candidate = plan["kit"]
        _call(kit.validate_kit, candidate)
        if not isinstance(candidate, Mapping):
            _fail("kit must be an object")
        return candidate
    reviewers = plan.get("reviewers")
    grant = plan.get("grant")
    if reviewers is None or grant is None:
        return None
    repo = plan.get("repo")
    if repo is None:
        _fail("repo is required with reviewers and grant")
    built = _call(
        kit.build_kit,
        plan.get("root", "."),
        repo,
        reviewers,
        grant,
        plan.get("verification"),
        root_principal=plan.get("root_principal"),
        author_principal=plan.get("author_principal"),
    )
    return built


def _mapping_value(value: object, name: str) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return copy.deepcopy(dict(value))
    if isinstance(value, (str, Path)):
        try:
            document = consumer_config.load_document(value)
        except consumer_config.ConsumerConfigError as exc:
            raise PPTForgeActivationError(str(exc)) from exc
        if not isinstance(document, Mapping):
            _fail(f"{name} must be an object")
        return copy.deepcopy(dict(document))
    _fail(f"{name} must be an object or a local JSON/YAML path")


def _config_repo(config: object) -> str | None:
    if not isinstance(config, Mapping):
        return None
    repository = config.get("repository")
    repo = config.get("repo")
    if (
        isinstance(repository, str)
        and isinstance(repo, str)
        and repository != repo
    ):
        _fail("config repository and repo conflict")
    value = repository if isinstance(repository, str) else repo
    return value if isinstance(value, str) else None


def _resolve_repo(
    plan: Mapping[str, Any],
    kit: Mapping[str, Any] | None,
    config: object,
) -> str:
    values: list[tuple[str, str]] = []
    if plan.get("repo") is not None:
        values.append(("plan repo", _repo_text(plan["repo"], "plan repo")))
    if kit is not None:
        values.append(("kit repo", _repo_text(kit["repo"], "kit repo")))
    configured = _config_repo(config)
    if configured is not None:
        values.append(("config repo", _repo_text(configured, "config repo")))
    if not values:
        _fail("repo is required")
    first = values[0][1]
    for name, value in values[1:]:
        if value != first:
            _fail(f"{name} must match the plan repo {first!r}")
    return first


def _explicit_required_checks(plan: Mapping[str, Any]) -> list[str] | None:
    if plan.get("required_checks") is not None:
        return _check_list(plan["required_checks"], "plan.required_checks")
    quality = plan.get("quality_versions")
    base_ref = plan.get("base_ref_check")
    if quality is None and base_ref is None:
        return None
    if quality is None:
        versions = ["3.11", "3.12", "3.13"]
    else:
        versions = _text_list(quality, "plan.quality_versions")
    checks = [f"quality ({version})" for version in versions]
    checks.append(
        _single_check(base_ref, "plan.base_ref_check")
        if base_ref is not None
        else BASE_REF_CHECK
    )
    checks.append(VERDICT_CHECK)
    return checks


def _text_list(value: object, name: str) -> list[str]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(
        value, Sequence
    ):
        _fail(f"{name} must be a list of strings")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            _fail(f"{name}[{index}] must be a non-empty string")
        if item != item.strip():
            _fail(f"{name}[{index}] must not have surrounding whitespace")
        result.append(item)
    return result


def _check_list(value: object, name: str) -> list[str]:
    checks = _text_list(value, name)
    if len(set(checks)) != len(checks):
        _fail(f"{name} must not contain duplicate check names")
    return checks


def _single_check(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{name} must be a non-empty string")
    if value != value.strip():
        _fail(f"{name} must not have surrounding whitespace")
    return value


def _base_ref_check(name: str) -> bool:
    return name == BASE_REF_CHECK or name.startswith(BASE_REF_CHECK + " ")


def _render_preview_check(name: str) -> bool:
    return name == ADVISORY_CHECK or name.startswith(ADVISORY_CHECK + " ")


def _validate_required_checks(checks: object) -> list[str]:
    names = _check_list(checks, "required_checks")
    checked = set(names)
    missing_quality = [name for name in QUALITY_CHECKS if name not in checked]
    if missing_quality:
        _fail(
            "required_checks must keep the quality matrix: "
            + ", ".join(missing_quality)
        )
    for name in names:
        if name.startswith("quality (") and name not in QUALITY_CHECKS:
            _fail(f"unexpected quality check: {name}")
    if not any(_base_ref_check(name) for name in names):
        _fail("required_checks must include the base-ref check")
    if VERDICT_CHECK not in checked:
        _fail(f"required_checks must include {VERDICT_CHECK!r}")
    for name in names:
        if _render_preview_check(name):
            _fail("render-preview must stay advisory, not required")
        if "hidden" in name.lower():
            _fail("the hidden suite is disabled; no hidden check may be required")
    _reject_unsafe_strings(names, "required_checks")
    return names


def _verification_document(value: object) -> dict[str, Any]:
    document = _call(build_verification_provider, value)
    _call(validate_verification_provider, document)
    if document.get("provider") != "base-ref":
        _fail("PPTForge activation requires the base-ref verification provider")
    if document.get("hidden_suite") != "disabled":
        _fail("PPTForge activation requires hidden_suite disabled")
    if document.get("workflow") != BASE_REF_WORKFLOW:
        _fail(f"verification workflow must be {BASE_REF_WORKFLOW}")
    _reject_unsafe_strings(document, "verification provider")
    return document


def _live_profile_path(
    plan: Mapping[str, Any], config: object
) -> str:
    explicit = plan.get("profile_path", plan.get("live_profile_path"))
    configured = config.get("profile") if isinstance(config, Mapping) else None
    if explicit is not None:
        explicit = _relative_path(explicit, "profile_path")
    if configured is not None:
        if not isinstance(configured, str) or not configured:
            _fail("config profile must be a relative path")
        configured = _relative_path(configured, "config profile")
    if explicit is not None and configured is not None and explicit != configured:
        _fail("profile_path and config profile conflict")
    resolved = str(explicit or configured or LIVE_PROFILE_FILE)
    if resolved == consumer_config.DEFAULT_PROFILE:
        _fail("profile must name a concrete activation profile, not 'auto'")
    return resolved


def _default_reviewers(kit: Mapping[str, Any] | None) -> dict[str, Any]:
    if kit is None:
        return {}
    registry = kit.get("seat_registry")
    if not isinstance(registry, Mapping):
        _fail("kit seat_registry must be an object")
    bindings = registry.get("bindings")
    if isinstance(bindings, (str, bytes, bytearray)) or not isinstance(
        bindings, Sequence
    ):
        _fail("kit seat_registry bindings must be a sequence")
    reviewers: dict[str, Any] = {}
    for binding in bindings:
        if not isinstance(binding, Mapping):
            _fail("kit seat binding must be an object")
        seat = binding.get("seat")
        principal = binding.get("principal")
        if not isinstance(seat, str) or not isinstance(principal, str):
            _fail("kit seat binding must name a seat and principal")
        reviewers[seat] = {"principal": principal}
    return reviewers


def _canonical_reviewers(value: object) -> Any:
    if not isinstance(value, Mapping):
        return value
    result: dict[str, Any] = {}
    for seat in sorted(value):
        entry = value[seat]
        if isinstance(entry, Mapping):
            ordered: dict[str, Any] = {}
            for field in _REVIEWER_FIELDS:
                if field in entry:
                    ordered[field] = entry[field]
            for field in sorted(set(entry) - set(_REVIEWER_FIELDS)):
                ordered[field] = entry[field]
            result[seat] = ordered
        else:
            result[seat] = entry
    return result


def _canonical_config(config: Mapping[str, Any]) -> dict[str, Any]:
    ordered: dict[str, Any] = {}
    for key in _CONFIG_ORDER:
        if key in config:
            ordered[key] = copy.deepcopy(config[key])
    for key in sorted(set(config) - set(_CONFIG_ORDER)):
        ordered[key] = copy.deepcopy(config[key])
    if "reviewers" in ordered:
        ordered["reviewers"] = _canonical_reviewers(ordered["reviewers"])
    return ordered


def _config_document(
    plan: Mapping[str, Any],
    kit: Mapping[str, Any] | None,
    repo: str,
    live_profile: str,
    explicit: Mapping[str, Any] | None,
) -> dict[str, Any]:
    config: dict[str, Any] = (
        copy.deepcopy(dict(explicit)) if explicit is not None else {}
    )
    config.setdefault("schema", consumer_config.SCHEMA_CONSUMER)
    if "repo" not in config and "repository" not in config:
        config["repo"] = repo
    config.setdefault("mode", "enforce")
    config.setdefault("autonomy", "R3")
    config.setdefault("profile", live_profile)
    if "reviewers" not in config:
        reviewers = _default_reviewers(kit)
        if not reviewers:
            _fail("reviewers are required (plan reviewers or plan.config.reviewers)")
        config["reviewers"] = reviewers
    explicit_checks = _explicit_required_checks(plan)
    if "required_checks" not in config:
        config["required_checks"] = explicit_checks or list(REQUIRED_CHECKS)
    elif explicit_checks is not None:
        configured = _check_list(config["required_checks"], "config.required_checks")
        if configured != explicit_checks:
            _fail("plan.required_checks and config.required_checks conflict")
    config.setdefault("merge_queue", {"enabled": True, "merge_method": "SQUASH"})
    config.setdefault(
        "protections",
        {
            "block_force_push": True,
            "block_deletion": True,
            "require_linear_history": True,
        },
    )
    config.setdefault(
        "environment",
        {
            "name": "admission",
            "deployment_branch": "main",
            "can_admins_bypass": False,
        },
    )
    return _canonical_config(config)


def _profile_document(plan: Mapping[str, Any], repo: str) -> dict[str, Any]:
    raw = plan.get("profile")
    if raw is None:
        document = copy.deepcopy(_DEFAULT_PROFILE)
    elif isinstance(raw, Mapping):
        document = copy.deepcopy(dict(raw))
    elif isinstance(raw, (str, Path)):
        try:
            text = Path(raw).read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise PPTForgeActivationError(
                f"cannot read profile: {exc.strerror or exc}"
            ) from exc
        try:
            loaded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PPTForgeActivationError(
                f"profile is not valid JSON: {exc.msg}"
            ) from exc
        if not isinstance(loaded, Mapping):
            _fail("profile must be an object")
        document = copy.deepcopy(dict(loaded))
    else:
        _fail("plan.profile must be an object or a local JSON path")
    document.setdefault("schema", verification.SCHEMA)
    if not document.get("project"):
        document["project"] = repo.split("/", 1)[1]
    document.setdefault("autonomy_ceiling", "R3")
    return document


def _validate_config_document(
    config: object,
    live_profile: str,
    verification_document: Mapping[str, Any],
) -> consumer_config.ConsumerConfig:
    if not isinstance(config, Mapping):
        _fail("activation config must be an object")
    _reject_unsafe_strings(config, "config")
    text = _config_text(config)
    try:
        with tempfile.TemporaryDirectory(prefix="pptforge-activate-") as name:
            path = Path(name) / LIVE_CONFIG_FILE
            path.write_text(text, encoding="utf-8")
            loaded = _call(
                consumer_config.load_config,
                path,
                require_repository=False,
            )
    except OSError as exc:
        raise PPTForgeActivationError(str(exc)) from exc
    if loaded.mode != "enforce":
        _fail("activation config must use mode: enforce")
    if loaded.autonomy != "R3":
        _fail("activation config must use autonomy: R3")
    if loaded.profile != live_profile:
        _fail(f"activation config profile must be {live_profile!r}")
    if len(loaded.reviewers) != 3:
        _fail("activation config requires exactly three reviewer seats")
    if not loaded.merge_queue_enabled:
        _fail("activation config requires the merge queue")
    checks = _validate_required_checks(loaded.required_checks)
    if tuple(checks) != loaded.required_checks:
        _fail("activation required_checks must be a list of unique names")
    _validate_verification_document(verification_document)
    return loaded


def _validate_profile_document(
    profile: object, verification_document: Mapping[str, Any]
) -> verification.VerificationProfile:
    if not isinstance(profile, Mapping):
        _fail("activation profile must be an object")
    unknown = sorted(set(profile) - _PROFILE_FIELDS)
    if unknown:
        _fail(f"profile has unknown fields: {', '.join(map(str, unknown))}")
    phases = profile.get("phases")
    if not isinstance(phases, Mapping) or not phases:
        _fail("profile.phases must be a non-empty object")
    for name, phase in phases.items():
        if not isinstance(phase, Mapping):
            _fail(f"profile phase {name} must be an object")
        extra = sorted(set(phase) - _PHASE_FIELDS)
        if extra:
            _fail(f"profile phase {name} has unknown fields: {', '.join(extra)}")
    _reject_unsafe_strings(profile, "profile")
    text = _profile_text(profile)
    try:
        with tempfile.TemporaryDirectory(prefix="pptforge-activate-") as name:
            path = Path(name) / "r3.json"
            path.write_text(text, encoding="utf-8")
            loaded = _call(verification.load_profile, path)
    except OSError as exc:
        raise PPTForgeActivationError(str(exc)) from exc
    if loaded.autonomy_ceiling != "R3":
        _fail("activation profile must declare autonomy_ceiling R3")
    r3 = loaded.risks.get("R3")
    if not r3:
        _fail("activation profile must define the R3 risk map")
    if "tests" not in r3:
        _fail("activation profile R3 map must include the tests phase")
    planned = _call(verification.plan, loaded, "merge", "R3")
    if not planned.ok:
        _fail("activation profile merge/R3 plan is not executable")
    _validate_verification_document(verification_document)
    if "tests" not in loaded.phases:
        _fail("activation profile must define the tests phase")
    return loaded


def _validate_verification_document(document: object) -> None:
    if not isinstance(document, Mapping):
        _fail("activation verification must be an object")
    _call(validate_verification_provider, document)
    if document.get("provider") != "base-ref":
        _fail("PPTForge activation requires the base-ref verification provider")
    if document.get("hidden_suite") != "disabled":
        _fail("PPTForge activation requires hidden_suite disabled")
    if document.get("workflow") != BASE_REF_WORKFLOW:
        _fail(f"verification workflow must be {BASE_REF_WORKFLOW}")
    _reject_unsafe_strings(document, "verification provider")


def build_activation(plan: object) -> dict[str, Any]:
    """Build and validate one deterministic PPTForge activation candidate."""

    document = _plan_document(plan)
    kit = _kit_document(document)
    if document.get("config") is not None and document.get("config_path") is not None:
        _fail("plan must not set both config and config_path")
    raw_config = document.get("config", document.get("config_path"))
    config_input = (
        _mapping_value(raw_config, "plan.config")
        if raw_config is not None
        else None
    )
    if kit is None and config_input is None:
        _fail(
            "plan must be a kit plan with reviewers and grant, a built kit, "
            "or carry a config object"
        )
    repo = _resolve_repo(document, kit, config_input)
    verification_document = _verification_document(
        kit["verification"] if kit is not None else document.get("verification")
    )
    live_profile = _live_profile_path(document, config_input)
    config = _config_document(
        document, kit, repo, live_profile, config_input
    )
    profile = _profile_document(document, repo)
    _validate_config_document(config, live_profile, verification_document)
    _validate_profile_document(profile, verification_document)
    checks = _validate_required_checks(config["required_checks"])
    live_config = _relative_path(
        document.get("live_config_path", LIVE_CONFIG_FILE),
        "live_config_path",
    )
    activation: dict[str, Any] = {
        "schema": ACTIVATION_SCHEMA,
        "repo": repo,
        "status": "unsigned-candidate",
        "candidate_only": True,
        "unsigned": True,
        "private_keys": False,
        "config": config,
        "profile": profile,
        "verification": verification_document,
        "required_checks": checks,
        "live_paths": {
            "config": live_config,
            "profile": live_profile,
        },
        "candidate_paths": {
            "config": _candidate_path(live_config),
            "profile": _candidate_path(live_profile),
        },
        "checks": {
            "mode": "enforce",
            "autonomy": "R3",
            "r3_first": True,
            "quality_matrix": list(QUALITY_CHECKS),
            "verification_provider": "base-ref",
            "hidden_suite": "disabled",
            "render_preview": "advisory",
            "verdict": VERDICT_CHECK,
        },
    }
    validate_activation(activation)
    return activation


def validate_activation(activation: object) -> None:
    """Validate a PPTForge activation candidate; return ``None``."""

    if not isinstance(activation, Mapping):
        _fail("activation must be an object")
    unknown = sorted(set(activation) - _ACTIVATION_FIELDS)
    if unknown:
        _fail(f"activation has unknown fields: {', '.join(map(str, unknown))}")
    missing = sorted(_ACTIVATION_FIELDS - set(activation))
    if missing:
        _fail(f"activation is missing fields: {', '.join(missing)}")
    if activation.get("schema") != ACTIVATION_SCHEMA:
        _fail(f"activation schema must be {ACTIVATION_SCHEMA}")
    if activation.get("status") != "unsigned-candidate":
        _fail("activation status must be 'unsigned-candidate'")
    if activation.get("candidate_only") is not True:
        _fail("activation must be marked candidate_only")
    if activation.get("unsigned") is not True:
        _fail("activation must be marked unsigned")
    if activation.get("private_keys") is not False:
        _fail("activation must be marked as containing no private keys")
    repo = _repo_text(activation["repo"], "activation.repo")
    config = activation["config"]
    profile = activation["profile"]
    verification_document = activation["verification"]
    live_paths = activation["live_paths"]
    candidate_paths = activation["candidate_paths"]
    if not isinstance(live_paths, Mapping) or not isinstance(
        candidate_paths, Mapping
    ):
        _fail("activation paths must be objects")
    if set(live_paths) != {"config", "profile"}:
        _fail("activation.live_paths must name config and profile")
    if set(candidate_paths) != {"config", "profile"}:
        _fail("activation.candidate_paths must name config and profile")
    live_config = _relative_path(live_paths["config"], "live_paths.config")
    live_profile = _relative_path(live_paths["profile"], "live_paths.profile")
    if _candidate_path(live_config) != candidate_paths["config"]:
        _fail("activation.candidate_paths.config does not match the live path")
    if _candidate_path(live_profile) != candidate_paths["profile"]:
        _fail("activation.candidate_paths.profile does not match the live path")
    _assert_candidate_path(candidate_paths["config"])
    _assert_candidate_path(candidate_paths["profile"])
    _validate_verification_document(verification_document)
    loaded_config = _validate_config_document(
        config, live_profile, verification_document
    )
    _validate_profile_document(profile, verification_document)
    checks = _validate_required_checks(activation["required_checks"])
    if list(loaded_config.required_checks) != checks:
        _fail("activation.required_checks must match the config required checks")
    config_repo = _config_repo(config)
    if config_repo != repo:
        _fail("activation config repo must match the activation repo")
    _reject_unsafe_strings(activation)


def _yaml_scalar(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = str(value)
    if _YAML_SAFE.fullmatch(text) and text.lower() not in _YAML_RESERVED:
        return text
    return json.dumps(text, ensure_ascii=True)


def _yaml_key(value: object) -> str:
    text = str(value)
    if _YAML_SAFE.fullmatch(text) and text.lower() not in _YAML_RESERVED:
        return text
    return json.dumps(text, ensure_ascii=True)


def _emit_mapping(
    mapping: Mapping[str, Any], indent: int, lines: list[str]
) -> None:
    pad = "  " * indent
    for key, value in mapping.items():
        name = _yaml_key(key)
        if isinstance(value, Mapping):
            lines.append(f"{pad}{name}:")
            _emit_mapping(value, indent + 1, lines)
        elif isinstance(value, (list, tuple)):
            if not value:
                lines.append(f"{pad}{name}: []")
            else:
                lines.append(f"{pad}{name}:")
                _emit_sequence(value, indent + 1, lines)
        else:
            lines.append(f"{pad}{name}: {_yaml_scalar(value)}")


def _emit_sequence(
    items: Sequence[Any], indent: int, lines: list[str]
) -> None:
    pad = "  " * indent
    for item in items:
        if isinstance(item, Mapping):
            if not item:
                lines.append(f"{pad}- {{}}")
                continue
            first = True
            for key, value in item.items():
                name = _yaml_key(key)
                prefix = f"{pad}- " if first else f"{pad}  "
                if isinstance(value, Mapping):
                    lines.append(f"{prefix}{name}:")
                    _emit_mapping(value, indent + 2, lines)
                elif isinstance(value, (list, tuple)):
                    if not value:
                        lines.append(f"{prefix}{name}: []")
                    else:
                        lines.append(f"{prefix}{name}:")
                        _emit_sequence(value, indent + 2, lines)
                else:
                    lines.append(f"{prefix}{name}: {_yaml_scalar(value)}")
                first = False
        elif isinstance(item, (list, tuple)):
            lines.append(f"{pad}-")
            _emit_sequence(item, indent + 1, lines)
        else:
            lines.append(f"{pad}- {_yaml_scalar(item)}")


def _config_text(config: Mapping[str, Any]) -> str:
    lines = [
        "# PPTForge consumer config candidate generated by tools/pptforge_activate.py.",
        "# Unsigned candidate only: it is not live and does not activate anything.",
    ]
    _emit_mapping(config, 0, lines)
    return "\n".join(lines) + "\n"


def _profile_text(profile: Mapping[str, Any]) -> str:
    return json.dumps(profile, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def _rendered_files(
    activation: Mapping[str, Any],
) -> list[tuple[str, str]]:
    candidate_paths = activation["candidate_paths"]
    text_for = {
        "config": _config_text(activation["config"]),
        "profile": _profile_text(activation["profile"]),
    }
    return [
        (candidate_paths[key], text_for[key]) for key, _path in ACTIVATION_FILES
    ]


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


def preview_activation(root: object, activation: object) -> dict[str, Any]:
    """Describe the two candidate files without touching the filesystem."""

    del root
    validate_activation(activation)
    if not isinstance(activation, Mapping):
        _fail("activation must be an object")
    entries = _rendered_files(activation)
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
        "mode": "preview",
        "dry_run": True,
        "candidate_only": True,
        "repo": activation["repo"],
        "files": files,
        "writes": writes,
        "digests": digests,
        "digest": "sha256:" + digest_hex,
        "sha256": digest_hex,
        "unsigned": True,
        "private_keys": False,
        "required_checks": list(activation["required_checks"]),
        "verification": copy.deepcopy(activation["verification"]),
    }


def _caller_root(root: object) -> Path:
    try:
        path = Path(root)  # type: ignore[arg-type]
    except TypeError:
        _fail("caller root must be a path")
    if path.is_symlink():
        _fail("caller root must not be a symlink")
    if not path.exists() or not path.is_dir():
        _fail("caller root must be an existing directory")
    return path.resolve()


def _assert_candidate_path(relative: object) -> None:
    if not isinstance(relative, str) or not relative:
        _fail("candidate path must be a non-empty string")
    if relative.startswith(("/", "\\")) or _WINDOWS_ABSOLUTE.match(relative):
        _fail(f"refusing unsafe candidate path: {relative}")
    parts = PurePosixPath(relative).parts
    if not parts or ".." in parts:
        _fail(f"refusing unsafe candidate path: {relative}")
    if parts[0] in _FORBIDDEN_PREFIXES:
        _fail(
            "refusing to write a root, key, secret, or workflow path: "
            f"{relative}"
        )
    if not relative.endswith(
        (".candidate.yaml", ".candidate.yml", ".candidate.json")
    ):
        _fail(f"refusing non-candidate activation path: {relative}")


def _safe_targets(
    root: Path, entries: Sequence[tuple[str, str]], force: bool
) -> list[tuple[Path, str]]:
    plans: list[tuple[Path, str]] = []
    for relative, text in entries:
        _assert_candidate_path(relative)
        path = Path(relative)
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
                    "pass --force (force=True) to replace it"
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


def write_activation(
    root: object,
    activation: object,
    *,
    confirm: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Write only the two consumer activation candidates after full preflight."""

    if confirm is not True:
        _fail("write_activation requires confirm=True; no files were written")
    if not isinstance(force, bool):
        _fail("force must be a boolean")
    validate_activation(activation)
    if not isinstance(activation, Mapping):
        _fail("activation must be an object")
    root_path = _caller_root(root)
    entries = _rendered_files(activation)
    plans = _safe_targets(root_path, entries, force)
    _atomic_write(plans)
    written = [relative for relative, _ in entries]
    digest_hex = _combined_digest(entries)
    return {
        "schema": WRITE_SCHEMA,
        "mode": "write",
        "dry_run": False,
        "candidate_only": True,
        "repo": activation["repo"],
        "written": written,
        "files": written,
        "digests": {
            relative: "sha256:" + _sha256_hex(text) for relative, text in entries
        },
        "digest": "sha256:" + digest_hex,
        "sha256": digest_hex,
        "unsigned": True,
        "private_keys": False,
        "required_checks": list(activation["required_checks"]),
    }


preview = preview_activation
write = write_activation
plan = preview_activation


def _human_preview(document: Mapping[str, Any]) -> str:
    lines = [
        "PPTForge activation candidate (dry run; nothing written)",
        f"repo: {document.get('repo')}",
        "candidate files:",
    ]
    for item in document.get("files", []):
        lines.append(
            f"  {item['path']}  {item['digest']}  {item['bytes']} bytes"
        )
    lines.append(f"activation digest: {document.get('digest')}")
    lines.append("pass --write to write these consumer candidate files")
    return "\n".join(lines)


def _human_write(document: Mapping[str, Any]) -> str:
    lines = [
        "PPTForge activation candidates written (unsigned only)",
        f"repo: {document.get('repo')}",
        "written files:",
    ]
    for relative in document.get("written", []):
        lines.append(f"  {relative}")
    lines.append(f"activation digest: {document.get('digest')}")
    lines.append(
        "root review, App installation, ruleset changes, and the first live R3 "
        "PR remain required"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pptforge-activate",
        description=(
            "Build, preview, or write the PPTForge consumer config and profile "
            "candidates. The default is a dry run; nothing is written without "
            "--write."
        ),
    )
    parser.add_argument(
        "--root",
        default=".",
        help="target checkout that receives the candidate files (default: .)",
    )
    parser.add_argument(
        "--plan",
        required=True,
        metavar="FILE",
        help="kit/activation plan document (JSON or the supported YAML subset)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="write the candidate files; without this flag the command is a dry run",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace existing non-empty candidate files (requires --write)",
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    if args.force and not args.write:
        parser.error("--force requires --write")

    try:
        activation = build_activation(args.plan)
        if args.write:
            document = write_activation(
                args.root, activation, confirm=True, force=args.force
            )
        else:
            document = preview_activation(args.root, activation)
    except PPTForgeActivationError as exc:
        if args.json:
            print(
                json.dumps({"ok": False, "error": str(exc)}, sort_keys=True),
                file=sys.stderr,
            )
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(document, indent=2, sort_keys=True))
    elif args.write:
        print(_human_write(document))
    else:
        print(_human_preview(document))
    return 0


__all__ = [
    "ACTIVATION_FILES",
    "ACTIVATION_SCHEMA",
    "ActivationError",
    "BASE_REF_CHECK",
    "BASE_REF_WORKFLOW",
    "CONFIG_FILE",
    "LIVE_CONFIG_FILE",
    "LIVE_PROFILE_FILE",
    "PLAN_SCHEMA",
    "PPTForgeActivationError",
    "PREVIEW_SCHEMA",
    "PROFILE_FILE",
    "QUALITY_CHECKS",
    "REQUIRED_CHECKS",
    "VERDICT_CHECK",
    "WRITE_SCHEMA",
    "build_activation",
    "main",
    "plan",
    "preview",
    "preview_activation",
    "validate_activation",
    "write",
    "write_activation",
]


if __name__ == "__main__":
    raise SystemExit(main())
