#!/usr/bin/env python
"""Dry-run PPTForge consumer-config activation planner.

The planner sits on top of :mod:`scripts.ops.pptforge_kit`: it accepts the same kit
plan (or a plan that wraps an already built kit) and derives the consumer
``change-harness.yaml`` and target verification-profile candidates. The target
is derived from the plan's explicit ``target_risk`` or the config's
``autonomy`` and must be ``R2`` or ``R3``. An R2 activation writes
``profiles/r2.json`` and never activates an R3 profile path. It validates both
documents with the existing :mod:`change_harness.consumer_config` and
:mod:`change_harness.verification` loaders, requires the target enforce policy,
the preserved ``quality (3.11/3.12/3.13)`` matrix, an explicit observed
base-ref check name, ``change-harness/verdict``,
``change-harness/root-approval``, an advisory-only ``render-preview``, and a
base-ref verification provider with the hidden suite disabled. The bare
``base-ref`` name and missing App IDs, observed base-ref names, or signed
registry are refused rather than invented.

Activation readiness is mandatory: the plan must carry an explicit root
principal, a root-signed seat-registry candidate with a consistent signature
envelope, three reviewer principals with distinct public key ids, and distinct
adjudicator/merger App and installation ids. Missing, placeholder, or
ambiguous values are refused. The activation document reports every readiness
check and renders a human checklist of the remaining external root, App, and
live actions with the evidence to attach. No live config, root document, key,
workflow, or policy is ever written.

``build_activation`` is pure data construction. ``preview_activation`` describes
the exact candidate bytes and touches no filesystem path under the caller root.
``write_activation`` is opt-in (``confirm=True``) and writes only
``change-harness.candidate.yaml`` and the target profile candidate
(``profiles/r2.candidate.json`` or ``profiles/r3.candidate.json``) below the
caller root. Live consumer files, ``root/`` documents, key material, workflows,
and policies are never written. Existing non-empty candidates are refused
unless ``force=True``. The write is atomic with rollback. No network access is
performed and nothing is signed or activated.
"""

from __future__ import annotations

import argparse
import base64
import binascii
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

_REPOSITORY = Path(__file__).resolve().parents[2]
_SOURCE = _REPOSITORY / "src"
if str(_SOURCE) not in sys.path:
    sys.path.insert(0, str(_SOURCE))

from change_harness import consumer_config, verification  # noqa: E402
from change_harness.custody import registry as seat_registry  # noqa: E402
from change_harness.review.r3_provision import (  # noqa: E402
    build_verification_provider,
    validate_verification_provider,
)

ACTIVATION_SCHEMA = "change-harness/pptforge-activation/v0.1"
PLAN_SCHEMA = "change-harness/pptforge-activation-plan/v0.1"
PREVIEW_SCHEMA = "change-harness/pptforge-activation-preview/v0.1"
WRITE_SCHEMA = "change-harness/pptforge-activation-write/v0.1"
ROOT_PLAN_SCHEMA = "change-harness/pptforge-root-activation-plan/v0.1"
READINESS_SCHEMA = "change-harness/pptforge-activation-readiness/v0.1"

APP_ROLES = ("adjudicator", "merger")
TARGETS = ("R2", "R3")
DEFAULT_TARGET = "R3"
PROFILE_FILES = {
    "R2": "profiles/r2.json",
    "R3": "profiles/r3.json",
}
_CHECKLIST_IDS = (
    "root",
    "reviewers",
    "apps",
    "required-checks",
    "auto-merge",
    "break-glass",
)

LIVE_CONFIG_FILE = "change-harness.yaml"
LIVE_PROFILE_FILE = PROFILE_FILES[DEFAULT_TARGET]
CONFIG_FILE = "change-harness.candidate.yaml"
PROFILE_FILE = "profiles/r3.candidate.json"

ACTIVATION_FILES: tuple[tuple[str, str], ...] = (
    ("config", CONFIG_FILE),
    ("profile", PROFILE_FILE),
)

QUALITY_CHECKS = ("quality (3.11)", "quality (3.12)", "quality (3.13)")
BASE_REF_CHECK = "base-ref"
VERDICT_CHECK = "change-harness/verdict"
ROOT_APPROVAL_CHECK = "change-harness/root-approval"
ADVISORY_CHECK = "render-preview"
REQUIRED_CHECKS = (
    *QUALITY_CHECKS,
    BASE_REF_CHECK,
    VERDICT_CHECK,
    ROOT_APPROVAL_CHECK,
)
BASE_REF_WORKFLOW = ".github/workflows/base-ref.yml"
DEFAULT_ROOT_PRINCIPAL = "human:root"

READINESS_CHECK_IDS = (
    "root-principal",
    "root-signed-registry",
    "reviewer-seats",
    "reviewer-keys",
    "app-identities",
    "app-installations",
    "required-check-names",
    "quality-matrix",
    "base-ref",
    "verdict",
    "root-approval",
    "target-first",
    "c0-root-only",
    "auto-merge",
    "merge-queue",
    "break-glass",
)

_R3_EXTERNAL_ACTION_IDS = (
    "root-registry-signing",
    "root-verification",
    "reviewer-keys",
    "app-registration",
    "required-checks",
    "auto-merge",
    "c0-root-approval",
    "break-glass",
    "first-live-r3",
)


def external_action_ids(target: str) -> tuple[str, ...]:
    """Return the external action ids for an activation target."""

    return (*_R3_EXTERNAL_ACTION_IDS[:-1], f"first-live-{target.lower()}")


EXTERNAL_ACTION_IDS = external_action_ids(DEFAULT_TARGET)

_EXTERNAL_ACTION_FIELDS = frozenset({"id", "action", "evidence"})
_REGISTRY_BINDING_FIELDS = (
    "seat",
    "principal",
    "vendor",
    "model_family",
    "framework",
    "context",
    "key_id",
)
_REGISTRY_REQUIRED_FIELDS = frozenset(
    {"schema", "version", "epoch", "bindings", "signature"}
)
_REGISTRY_FIELDS = _REGISTRY_REQUIRED_FIELDS | frozenset({"description"})
_REGISTRY_SIGNATURE_FIELDS = frozenset(
    {"key_id", "payload", "digest", "value"}
)
_PLACEHOLDER_TOKENS = (
    "replace_with",
    "replace-with",
    "replace_me",
    "replace-me",
    "changeme",
    "change-me",
    "placeholder",
    "your_",
    "your-",
    "todo",
    "tbd",
)
_PLACEHOLDER_EXACT = frozenset(
    {
        "",
        "example",
        "none",
        "null",
        "nil",
        "unset",
        "unknown",
        "pending",
    }
)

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
        "target_risk",
        "live_config_path",
        "live_profile_path",
        "root",
        "kit",
        "apps",
        "registry",
        "seat_registry",
        "root_registry",
        "signed_registry",
        "root_key_id",
    }
)
_ACTIVATION_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "target_risk",
        "status",
        "candidate_only",
        "live_writes",
        "unsigned",
        "private_keys",
        "config",
        "profile",
        "verification",
        "required_checks",
        "live_paths",
        "candidate_paths",
        "apps",
        "activation_plan",
        "checks",
        "readiness",
        "checklist",
    }
)
_APP_FIELDS = frozenset(
    {
        "role",
        "app_id",
        "installation_id",
        "manifest_path",
        "manifest",
    }
)
_APP_ID_FIELDS = frozenset({"app_id", "installation_id"})
_ACTIVATION_CHECK_FIELDS = frozenset(
    {
        "mode",
        "autonomy",
        "target_first",
        "r3_first",
        "quality_matrix",
        "verification_provider",
        "hidden_suite",
        "render_preview",
        "verdict",
        "root_approval",
    }
)
_ROOT_PLAN_FIELDS = frozenset({"principal", "actions"})
_REVIEWER_PLAN_FIELDS = frozenset({"seat", "principal", "key_id", "actions"})
_APP_PLAN_FIELDS = frozenset(
    {
        "app_id",
        "installation_id",
        "manifest_path",
        "required_permissions",
        "events",
        "capability",
    }
)
_AUTO_MERGE_FIELDS = frozenset(
    {"enabled", "merge_method", "merger_app", "target_risk", "r3_first"}
)
_BREAK_GLASS_FIELDS = frozenset(
    {"owner", "app_bypass", "requires_record", "requires_rehearsal"}
)
_CHECKLIST_FIELDS = frozenset({"id", "status", "detail"})
_ACTIVATION_PLAN_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "status",
        "live_writes",
        "root",
        "reviewers",
        "apps",
        "required_checks",
        "auto_merge",
        "break_glass",
        "checklist",
        "readiness",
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


def _default_profile(target: str) -> dict[str, Any]:
    document = copy.deepcopy(_DEFAULT_PROFILE)
    document["autonomy_ceiling"] = target
    if target == "R2":
        document["risks"].pop("R3", None)
    return document


_KIT_MODULE: Any | None = None


class PPTForgeActivationError(ValueError):
    """A PPTForge activation cannot be built, previewed, or written safely."""


ActivationError = PPTForgeActivationError


def _fail(message: str) -> NoReturn:
    raise PPTForgeActivationError(message)


def _target_value(value: object, name: str) -> str:
    if value not in TARGETS:
        _fail(f"{name} must be R2 or R3")
    return str(value)


_R3_PATH = re.compile(r"(?:^|[/_.-])r3(?:$|[/_.-])", re.IGNORECASE)


def _r3_path(value: str) -> bool:
    return _R3_PATH.search(value.replace("\\", "/")) is not None


def _kit_present(plan: Mapping[str, Any]) -> bool:
    kit = _load_kit_module()
    if plan.get("schema") == kit.KIT_SCHEMA or "kit" in plan:
        return True
    return plan.get("reviewers") is not None and plan.get("grant") is not None


def _declared_target(
    plan: Mapping[str, Any],
    config: Mapping[str, Any] | None,
    profile: Mapping[str, Any] | None,
    kit_present: bool,
) -> str:
    sources: list[tuple[str, str]] = []
    if plan.get("target_risk") is not None:
        sources.append(
            ("plan.target_risk", _target_value(plan["target_risk"], "plan.target_risk"))
        )
    if config is not None and config.get("autonomy") is not None:
        sources.append(
            ("config.autonomy", _target_value(config["autonomy"], "config.autonomy"))
        )
    if profile is not None and profile.get("autonomy_ceiling") is not None:
        sources.append(
            (
                "profile.autonomy_ceiling",
                _target_value(
                    profile["autonomy_ceiling"], "profile.autonomy_ceiling"
                ),
            )
        )
    if kit_present:
        sources.append(("kit authority", "R3"))
    if not sources:
        return DEFAULT_TARGET
    first_name, first = sources[0]
    for name, value in sources[1:]:
        if value != first:
            _fail(
                "target risk sources conflict: "
                f"{first_name}={first}, {name}={value}"
            )
    return first


def _placeholder_text(value: object, name: str) -> str:
    if not isinstance(value, str):
        _fail(f"{name} must be a string")
    if not value or value != value.strip():
        _fail(f"{name} must be a non-empty string without surrounding whitespace")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        _fail(f"{name} must not contain control characters")
    lowered = value.lower()
    if lowered in _PLACEHOLDER_EXACT:
        _fail(f"{name} must not be a placeholder or default value")
    for token in _PLACEHOLDER_TOKENS:
        if token in lowered:
            _fail(f"{name} must not contain the placeholder {token!r}")
    if "<" in value or ">" in value:
        _fail(f"{name} must not contain an angle-bracket placeholder")
    if "REPLACE_WITH" in value.upper():
        _fail(f"{name} must not contain a REPLACE_WITH placeholder")
    _reject_unsafe_strings(value, name)
    return value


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
        _fail("scripts/ops/pptforge_kit.py is required to build an activation")
    spec = importlib.util.spec_from_file_location(
        "_pptforge_activation_kit", path
    )
    if spec is None or spec.loader is None:
        _fail("cannot load scripts/ops/pptforge_kit.py")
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
    if base_ref is None:
        _fail(
            "base_ref_check is required: use the exact observed base-ref check "
            "name; the bare 'base-ref' name is a guess"
        )
    if quality is None:
        versions = ["3.11", "3.12", "3.13"]
    else:
        versions = _text_list(quality, "plan.quality_versions")
    checks = [f"quality ({version})" for version in versions]
    checks.append(_single_check(base_ref, "plan.base_ref_check"))
    checks.extend((VERDICT_CHECK, ROOT_APPROVAL_CHECK))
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


def _observed_base_ref_check(checks: Sequence[str]) -> str | None:
    for name in checks:
        if _base_ref_check(name):
            return name
    return None


def _render_preview_check(name: str) -> bool:
    return name == ADVISORY_CHECK or name.startswith(ADVISORY_CHECK + " ")


def _validate_required_checks(checks: object) -> list[str]:
    names = _check_list(checks, "required_checks")
    for name in names:
        _placeholder_text(name, "required_checks entry")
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
    base_ref = _observed_base_ref_check(names)
    if base_ref is None:
        _fail("required_checks must include the observed base-ref check")
    if base_ref == BASE_REF_CHECK:
        _fail(
            "required_checks must use the observed base-ref check name, not the "
            "bare 'base-ref' guess"
        )
    if VERDICT_CHECK not in checked:
        _fail(f"required_checks must include {VERDICT_CHECK!r}")
    if ROOT_APPROVAL_CHECK not in checked:
        _fail(f"required_checks must include {ROOT_APPROVAL_CHECK!r}")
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
    plan: Mapping[str, Any], config: object, target: str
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
    resolved = str(explicit or configured or PROFILE_FILES[target])
    if resolved == consumer_config.DEFAULT_PROFILE:
        _fail("profile must name a concrete activation profile, not 'auto'")
    if target == "R2" and _r3_path(resolved):
        _fail(f"R2 activation must not target the R3 path {resolved!r}")
    return resolved


def _app_id_value(value: object, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        _fail(f"{name} must be a positive integer or null")
    if isinstance(value, int):
        if value <= 0:
            _fail(f"{name} must be a positive integer or null")
        return value
    if isinstance(value, str):
        if value != value.strip():
            _fail(f"{name} must not have surrounding whitespace")
        if not value.isdigit():
            _fail(f"{name} must be a positive integer or null")
        number = int(value)
        if number <= 0:
            _fail(f"{name} must be a positive integer or null")
        if value != str(number):
            _fail(f"{name} must not use leading zeros or non-canonical digits")
        return number
    _fail(f"{name} must be a positive integer or null")


def _app_id_entry(value: object, name: str) -> dict[str, int | None]:
    if not isinstance(value, Mapping):
        _fail(f"{name} must be an object")
    unknown = sorted(set(value) - _APP_ID_FIELDS)
    if unknown:
        _fail(f"{name} has unknown fields: {', '.join(map(str, unknown))}")
    _reject_unsafe_strings(value, name)
    return {
        field: _app_id_value(value.get(field), f"{name}.{field}")
        for field in ("app_id", "installation_id")
    }


def _check_distinct_app_ids(
    identifiers: Mapping[str, Mapping[str, int | None]],
) -> None:
    seen_all: dict[int, str] = {}
    for role in APP_ROLES:
        for field in ("app_id", "installation_id"):
            value = identifiers[role][field]
            if value is None:
                continue
            label = f"apps.{role}.{field}"
            if value in seen_all:
                _fail(
                    f"{label} must not share an identifier with "
                    f"{seen_all[value]}"
                )
            seen_all[value] = label


def _complete_app_ids(
    identifiers: Mapping[str, Mapping[str, int | None]],
) -> None:
    missing = [
        f"apps.{role}.{field}"
        for role in APP_ROLES
        for field in ("app_id", "installation_id")
        if identifiers[role][field] is None
    ]
    if missing:
        _fail(
            "activation readiness requires installed App IDs; missing: "
            + ", ".join(missing)
        )
    _check_distinct_app_ids(identifiers)


def _app_identifiers(value: object) -> dict[str, dict[str, int | None]]:
    identifiers: dict[str, dict[str, int | None]] = {
        role: {"app_id": None, "installation_id": None}
        for role in APP_ROLES
    }
    if value is None:
        return identifiers
    if not isinstance(value, Mapping):
        _fail("plan.apps must be an object keyed by App role")
    unknown = sorted(set(value) - set(APP_ROLES))
    if unknown:
        _fail(f"plan.apps has unknown roles: {', '.join(map(str, unknown))}")
    for role in APP_ROLES:
        if role in value:
            identifiers[role] = _app_id_entry(value[role], f"apps.{role}")
    _check_distinct_app_ids(identifiers)
    return identifiers


def _app_manifests(
    kit: Mapping[str, Any] | None, repo: str
) -> dict[str, dict[str, Any]]:
    if kit is not None:
        manifests = kit.get("app_manifests")
        if isinstance(manifests, Mapping):
            return copy.deepcopy(dict(manifests))
    kit_module = _load_kit_module()
    return _call(kit_module.build_app_manifests, repo)


_REGISTRY_PLAN_FIELDS = (
    "registry",
    "seat_registry",
    "root_registry",
    "signed_registry",
)


def _plan_registry_input(plan: Mapping[str, Any]) -> object:
    values = [
        (name, plan[name])
        for name in _REGISTRY_PLAN_FIELDS
        if plan.get(name) is not None
    ]
    if not values:
        _fail(
            "activation readiness requires a root-signed seat registry "
            "candidate in plan.registry"
        )
    if len(values) != 1:
        names = ", ".join(name for name, _value in values)
        _fail(f"plan must set exactly one signed registry field, not {names}")
    return values[0][1]


def _registry_binding(raw: object, index: int) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        _fail(f"plan.registry bindings[{index}] must be an object")
    unknown = sorted(set(raw) - set(_REGISTRY_BINDING_FIELDS))
    if unknown:
        _fail(
            f"plan.registry bindings[{index}] has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    missing = [
        field for field in _REGISTRY_BINDING_FIELDS if field not in raw
    ]
    if missing:
        _fail(
            f"plan.registry bindings[{index}] is missing fields: "
            + ", ".join(missing)
        )
    return {
        field: _placeholder_text(
            raw[field], f"plan.registry bindings[{index}].{field}"
        )
        for field in _REGISTRY_BINDING_FIELDS
    }


def _signed_registry_document(
    value: object, expected_root_key_id: object = None
) -> dict[str, Any]:
    if value is None:
        _fail(
            "activation readiness requires a root-signed seat registry "
            "candidate in plan.registry"
        )
    document = _mapping_value(value, "plan.registry")
    unknown = sorted(set(document) - _REGISTRY_FIELDS)
    if unknown:
        _fail(
            "plan.registry has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    missing = sorted(_REGISTRY_REQUIRED_FIELDS - set(document))
    if missing:
        _fail(
            "plan.registry is missing fields: " + ", ".join(missing)
        )
    if document.get("schema") != seat_registry.SEAT_REGISTRY_SCHEMA:
        _fail(
            "plan.registry schema must be "
            f"{seat_registry.SEAT_REGISTRY_SCHEMA}"
        )
    version = document.get("version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        _fail("plan.registry.version must be an integer >= 1")
    epoch = document.get("epoch")
    if isinstance(epoch, bool) or not isinstance(epoch, int) or epoch < 0:
        _fail("plan.registry.epoch must be an integer >= 0")
    if "description" in document:
        _placeholder_text(document["description"], "plan.registry.description")

    raw_bindings = document.get("bindings")
    if isinstance(raw_bindings, (str, bytes, bytearray)) or not isinstance(
        raw_bindings, Sequence
    ):
        _fail("plan.registry.bindings must be a sequence")
    if len(raw_bindings) != 3:
        _fail(
            "plan.registry must bind exactly three reviewer seats; got "
            f"{len(raw_bindings)}"
        )
    bindings = [
        _registry_binding(raw, index)
        for index, raw in enumerate(raw_bindings)
    ]
    for field in ("seat", "principal", "key_id"):
        values = [binding[field] for binding in bindings]
        if len(set(values)) != len(values):
            _fail(f"plan.registry reviewer {field} values must be distinct")
    for field in ("vendor", "model_family", "framework", "context"):
        values = [binding[field] for binding in bindings]
        if len(set(values)) != len(values):
            _fail(f"plan.registry reviewer {field} values must be distinct")

    signature = document.get("signature")
    if not isinstance(signature, Mapping):
        _fail("plan.registry must carry a root signature envelope")
    unknown = sorted(set(signature) - _REGISTRY_SIGNATURE_FIELDS)
    if unknown:
        _fail(
            "plan.registry.signature has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    missing = sorted(_REGISTRY_SIGNATURE_FIELDS - set(signature))
    if missing:
        _fail(
            "plan.registry.signature is missing fields: "
            + ", ".join(missing)
        )
    signature_key_id = _placeholder_text(
        signature.get("key_id"), "plan.registry.signature.key_id"
    )
    signature_value = signature.get("value")
    if not isinstance(signature_value, str) or not signature_value:
        _fail("plan.registry.signature.value must be a non-empty string")
    if signature_value != signature_value.strip():
        _fail(
            "plan.registry.signature.value must not have surrounding "
            "whitespace"
        )
    upper_signature = signature_value.upper()
    if "PRIVATE" in upper_signature or "BEGIN " in upper_signature:
        _fail(
            "plan.registry.signature.value must not contain private key "
            "material"
        )
    lowered_signature = signature_value.lower()
    if (
        lowered_signature in _PLACEHOLDER_EXACT
        or "replace_with" in lowered_signature
        or "placeholder" in lowered_signature
    ):
        _fail("plan.registry.signature.value must not be a placeholder")
    payload_text = signature.get("payload")
    if not isinstance(payload_text, str) or not payload_text:
        _fail("plan.registry.signature.payload must be a non-empty string")
    digest = signature.get("digest")
    if not isinstance(digest, str) or not digest:
        _fail("plan.registry.signature.digest must be a non-empty string")
    try:
        payload = base64.b64decode(payload_text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PPTForgeActivationError(
            "plan.registry.signature.payload must be valid base64"
        ) from exc
    canonical = _call(seat_registry.canonical_registry_bytes, document)
    if payload != canonical:
        _fail(
            "plan.registry.signature.payload must cover the exact signed "
            "registry bytes"
        )
    expected_digest = _call(seat_registry.registry_digest, document)
    if digest != expected_digest:
        _fail(
            "plan.registry.signature.digest must cover the exact signed "
            "registry bytes"
        )
    if expected_root_key_id is not None:
        expected = _placeholder_text(
            expected_root_key_id, "plan.root_key_id"
        )
        if expected != signature_key_id:
            _fail(
                "plan.root_key_id must match plan.registry.signature.key_id"
            )
    reviewer_key_ids = {binding["key_id"] for binding in bindings}
    if signature_key_id in reviewer_key_ids:
        _fail(
            "the root registry signing key must be distinct from every "
            "reviewer key"
        )
    return {
        "document": document,
        "bindings": bindings,
        "signature_key_id": signature_key_id,
        "signature_value": signature_value,
        "digest": expected_digest,
        "version": version,
        "epoch": epoch,
    }


def _apps_document(
    manifests: Mapping[str, Any],
    identifiers: Mapping[str, Mapping[str, int | None]],
) -> dict[str, Any]:
    kit_module = _load_kit_module()
    apps: dict[str, Any] = {}
    for role in APP_ROLES:
        apps[role] = {
            "role": role,
            "app_id": identifiers[role]["app_id"],
            "installation_id": identifiers[role]["installation_id"],
            "manifest_path": kit_module.APP_MANIFEST_FILES[role],
            "manifest": copy.deepcopy(manifests[role]),
        }
    return apps


def _config_reviewer_plan(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = config.get("reviewers")
    entries: list[dict[str, Any]] = []
    if isinstance(raw, Mapping):
        for seat in sorted(raw, key=str):
            value = raw[seat]
            if isinstance(value, Mapping):
                principal = value.get("principal")
                key_id = value.get("key_id")
            else:
                principal = value
                key_id = None
            entries.append(
                {"seat": str(seat), "principal": principal, "key_id": key_id}
            )
    elif isinstance(raw, Sequence) and not isinstance(
        raw, (str, bytes, bytearray)
    ):
        for index, value in enumerate(raw):
            if not isinstance(value, Mapping):
                continue
            entries.append(
                {
                    "seat": value.get("seat", f"reviewer_{index}"),
                    "principal": value.get("principal"),
                    "key_id": value.get("key_id"),
                }
            )
    return entries


def _plan_reviewers(
    kit: Mapping[str, Any] | None,
    config: Mapping[str, Any],
    registry_bindings: Sequence[Mapping[str, str]] | None = None,
) -> list[dict[str, Any]]:
    if kit is None:
        reviewers = _config_reviewer_plan(config)
    else:
        registry = kit.get("seat_registry")
        if not isinstance(registry, Mapping):
            _fail("kit seat_registry must be an object")
        bindings = registry.get("bindings")
        if isinstance(bindings, (str, bytes, bytearray)) or not isinstance(
            bindings, Sequence
        ):
            _fail("kit seat_registry bindings must be a sequence")
        reviewers = []
        for binding in bindings:
            if not isinstance(binding, Mapping):
                _fail("kit seat binding must be an object")
            reviewers.append(
                {
                    "seat": binding.get("seat"),
                    "principal": binding.get("principal"),
                    "key_id": binding.get("key_id"),
                }
            )
        reviewers = sorted(reviewers, key=lambda item: str(item["seat"]))

    if registry_bindings is not None:
        signed = {binding["seat"]: binding for binding in registry_bindings}
        merged: list[dict[str, Any]] = []
        for reviewer in reviewers:
            seat = reviewer.get("seat")
            if not isinstance(seat, str) or seat not in signed:
                _fail(
                    "signed registry seats must match the configured "
                    "reviewers"
                )
            binding = signed[seat]
            principal = reviewer.get("principal")
            if principal is not None and principal != binding["principal"]:
                _fail(
                    f"reviewer {seat} principal must match the root-signed "
                    "registry"
                )
            key_id = reviewer.get("key_id")
            if key_id is not None and key_id != binding["key_id"]:
                _fail(
                    f"reviewer {seat} key_id must match the root-signed "
                    "registry"
                )
            merged.append(
                {
                    "seat": seat,
                    "principal": binding["principal"],
                    "key_id": binding["key_id"],
                }
            )
        reviewers = sorted(merged, key=lambda item: str(item["seat"]))
    return reviewers


def _root_principal(
    kit: Mapping[str, Any] | None, plan: Mapping[str, Any]
) -> str:
    plan_root = plan.get("root_principal")
    kit_root: str | None = None
    if kit is not None:
        authority = kit.get("authority")
        if not isinstance(authority, Mapping):
            _fail("kit authority must be an object")
        seats = authority.get("seats")
        if not isinstance(seats, Mapping):
            _fail("kit authority seats must be an object")
        root = seats.get("root")
        if not isinstance(root, Mapping):
            _fail("kit authority must name the root seat")
        principals = root.get("principals")
        if (
            isinstance(principals, (str, bytes, bytearray))
            or not isinstance(principals, Sequence)
            or len(principals) != 1
            or not isinstance(principals[0], str)
        ):
            _fail("kit authority must name exactly one root principal")
        kit_root = _placeholder_text(
            principals[0], "kit authority root principal"
        )
    if plan_root is not None:
        plan_root = _placeholder_text(plan_root, "root_principal")
    if kit_root is not None and plan_root is not None:
        if kit_root != plan_root:
            _fail("root_principal must match the kit authority root principal")
    value = plan_root if plan_root is not None else kit_root
    if value is None:
        _fail(
            "root_principal is required; activation readiness needs the "
            "deployment root"
        )
    if value == DEFAULT_ROOT_PRINCIPAL:
        _fail(
            "root_principal must name the deployment root, not the default "
            "human:root placeholder"
        )
    return value


def _merge_method(config: Mapping[str, Any]) -> str:
    merge_queue = config.get("merge_queue")
    if isinstance(merge_queue, Mapping):
        value = merge_queue.get("merge_method")
        if isinstance(value, str) and value:
            return value
    return "SQUASH"


def _validate_root_readiness(
    kit: Mapping[str, Any] | None,
    root_principal: str,
    reviewers: Sequence[Mapping[str, Any]],
    registry: Mapping[str, Any],
) -> None:
    reviewer_principals = {
        reviewer["principal"] for reviewer in reviewers
    }
    reviewer_keys = {reviewer["key_id"] for reviewer in reviewers}
    if root_principal in reviewer_principals:
        _fail("the root principal must be distinct from every reviewer")
    if registry["signature_key_id"] in reviewer_keys:
        _fail("the root registry signing key must be distinct from reviewer keys")
    if kit is None:
        return
    authority = kit.get("authority")
    if not isinstance(authority, Mapping):
        _fail("kit authority must be an object")
    risk = authority.get("risk")
    if not isinstance(risk, Mapping):
        _fail("kit authority risk must be an object")
    classes = risk.get("classes")
    if not isinstance(classes, Mapping):
        _fail("kit authority risk.classes must be an object")
    c0 = classes.get("C0")
    if not isinstance(c0, Mapping):
        _fail("kit authority must define C0")
    if c0.get("auto_merge") is not False:
        _fail("C0 must never auto-merge")
    if c0.get("requires_root") is not True:
        _fail("C0 must require the root principal")
    seats = authority.get("seats")
    if not isinstance(seats, Mapping):
        _fail("kit authority seats must be an object")
    root = seats.get("root")
    if not isinstance(root, Mapping):
        _fail("kit authority must name the root seat")
    if root.get("principals") != [root_principal]:
        _fail("kit authority root must name only the activation root principal")

    kit_registry = kit.get("seat_registry")
    if not isinstance(kit_registry, Mapping):
        _fail("kit seat_registry must be an object")
    raw_bindings = kit_registry.get("bindings")
    if isinstance(raw_bindings, (str, bytes, bytearray)) or not isinstance(
        raw_bindings, Sequence
    ):
        _fail("kit seat_registry bindings must be a sequence")
    kit_bindings: dict[str, Mapping[str, Any]] = {}
    for binding in raw_bindings:
        if not isinstance(binding, Mapping):
            _fail("kit seat binding must be an object")
        seat = binding.get("seat")
        if not isinstance(seat, str):
            _fail("kit seat binding must name a seat")
        kit_bindings[seat] = binding
    signed = {binding["seat"]: binding for binding in registry["bindings"]}
    if set(kit_bindings) != set(signed):
        _fail("signed registry seats must match the kit seat registry")
    for seat, binding in signed.items():
        kit_binding = kit_bindings[seat]
        for field in ("principal", "key_id"):
            if kit_binding.get(field) != binding[field]:
                _fail(
                    f"signed registry {seat} {field} must match the kit "
                    "seat registry"
                )


def _external_actions(
    repo: str,
    root_principal: str,
    reviewers: Sequence[Mapping[str, Any]],
    apps: Mapping[str, Any],
    checks: Sequence[str],
    registry: Mapping[str, Any],
    target: str,
) -> list[dict[str, str]]:
    reviewer_details = ", ".join(
        f"{reviewer['seat']}={reviewer['principal']} ({reviewer['key_id']})"
        for reviewer in reviewers
    )
    adjudicator = apps["adjudicator"]
    merger = apps["merger"]
    root_key_id = registry["signature_key_id"]
    actions = [
        {
            "id": "root-registry-signing",
            "action": (
                f"Offline root signs the {repo} seat registry candidate with "
                f"root key {root_key_id} and publishes root/seat-registry.json "
                "plus its bundle through the C0/root path."
            ),
            "evidence": (
                f"Signed registry digest {registry['digest']}, signature key "
                f"id {root_key_id}, cosign verify-blob output against the root "
                "public key, and the C0/root approval record."
            ),
        },
        {
            "id": "root-verification",
            "action": (
                f"Root reviews and installs root/verification.json for {repo} "
                "with provider base-ref, command python -m pytest, workflow "
                f"{BASE_REF_WORKFLOW}, and hidden_suite disabled."
            ),
            "evidence": (
                "The signed root/verification.json digest, provider document, "
                "and the C0/root approval record."
            ),
        },
        {
            "id": "reviewer-keys",
            "action": (
                "Each reviewer owner generates and keeps its own signing key "
                "material offline, publishes only the public key, and proves "
                "the pair: "
                f"{reviewer_details}."
            ),
            "evidence": (
                "One agent_key_check.py ok result and public key id per seat, "
                "with no secret material or password in any artifact."
            ),
        },
        {
            "id": "app-registration",
            "action": (
                "Create and install two separate GitHub Apps: adjudicator App "
                f"{adjudicator['app_id']} installation "
                f"{adjudicator['installation_id']} with checks: write and no "
                "contents: write, and merger App "
                f"{merger['app_id']} installation "
                f"{merger['installation_id']} with contents: write and no "
                "checks: write."
            ),
            "evidence": (
                "App settings pages, installation URLs with the recorded "
                "installation ids, permission tables, and the distinct App ids."
            ),
        },
        {
            "id": "required-checks",
            "action": (
                "Apply the repository ruleset with exactly these required "
                "checks: " + ", ".join(checks) + "."
            ),
            "evidence": (
                "The ruleset export or API response showing each required "
                "check name, the verdict and root-approval checks bound to the "
                "adjudicator App, no bypass actors, and render-preview still "
                "advisory."
            ),
        },
        {
            "id": "auto-merge",
            "action": (
                "Enable repository auto-merge and the merge queue; only the "
                f"merger App {merger['app_id']} may merge, starting with the "
                f"first live {target} pull request in {repo}."
            ),
            "evidence": (
                f"Repository settings export, the first {target} merge-queue "
                "run, and the ledger CONSUMED then MERGED sequence."
            ),
        },
        {
            "id": "c0-root-approval",
            "action": (
                f"Wire C0 root approval for {repo}; the root principal "
                f"{root_principal} is the only approver and C0 never "
                "auto-merges."
            ),
            "evidence": (
                "A C0 counterexample pull request rejected with a root/C0 "
                "reason, no permit consumption, and no merge."
            ),
        },
        {
            "id": "break-glass",
            "action": (
                "Rehearse root-only break-glass and rollback; do not add an "
                "App bypass actor or disable a required check silently."
            ),
            "evidence": (
                "The rehearsal record with reason, expiry, affected pull "
                "request, approver, and the restored required-check set."
            ),
        },
        {
            "id": f"first-live-{target.lower()}",
            "action": (
                f"Open the first live {target} pull request in {repo} and "
                "verify the quality matrix, observed base-ref, verdict, "
                "root-approval, auto-merge, and ledger."
            ),
            "evidence": (
                "Workflow run ids and conclusions, check-run identities, the "
                "base-ref-result artifact, and the ledger tree binding."
            ),
        },
    ]
    return actions


def _checklist_lines(actions: Sequence[Mapping[str, str]]) -> list[str]:
    return [
        f"[ ] {item['id']}: {item['action']} Evidence: {item['evidence']}"
        for item in actions
    ]


def _readiness_document(
    repo: str,
    target: str,
    root_principal: str,
    registry: Mapping[str, Any],
    reviewers: Sequence[Mapping[str, Any]],
    apps: Mapping[str, Any],
    checks: Sequence[str],
    activity: Sequence[str],
    actions: Sequence[Mapping[str, str]],
) -> dict[str, Any]:
    reviewer_entries = [
        {
            "seat": reviewer["seat"],
            "principal": reviewer["principal"],
            "key_id": reviewer["key_id"],
        }
        for reviewer in reviewers
    ]
    details = {
        "root-principal": (
            f"root principal {root_principal} is explicit and distinct from "
            "every reviewer"
        ),
        "root-signed-registry": (
            "registry carries a root signature envelope over the exact "
            f"canonical bytes ({registry['digest']})"
        ),
        "reviewer-seats": "exactly three distinct reviewer seats are bound",
        "reviewer-keys": (
            "all three reviewer principals carry distinct public key ids"
        ),
        "app-identities": (
            "adjudicator and merger App ids are present and distinct"
        ),
        "app-installations": (
            "adjudicator and merger installation ids are present and distinct"
        ),
        "required-check-names": (
            "required check names are unique and carry no placeholder"
        ),
        "quality-matrix": (
            "the 3.11/3.12/3.13 quality matrix is preserved"
        ),
        "base-ref": "the observed base-ref required check is present",
        "verdict": f"{VERDICT_CHECK} is required",
        "root-approval": f"{ROOT_APPROVAL_CHECK} is required",
        "target-first": (
            f"{target} is the first live path and auto-merge is {target}-first"
        ),
        "c0-root-only": "C0 requires the root principal and never auto-merges",
        "auto-merge": "repository auto-merge is enabled",
        "merge-queue": "the merge queue is enabled",
        "break-glass": "break-glass is root-only with no App bypass",
    }
    return {
        "schema": READINESS_SCHEMA,
        "repo": repo,
        "target_risk": target,
        "status": "ready",
        "ready": True,
        "live_writes": False,
        "root": {
            "principal": root_principal,
            "registry_signed": True,
            "registry_digest": registry["digest"],
            "signature_key_id": registry["signature_key_id"],
            "signature_check": "envelope-consistent",
            "cryptographic_verification": "external-root-step",
            "c0_root_only": True,
        },
        "reviewers": reviewer_entries,
        "apps": {
            "adjudicator": {
                "app_id": apps["adjudicator"]["app_id"],
                "installation_id": apps["adjudicator"]["installation_id"],
            },
            "merger": {
                "app_id": apps["merger"]["app_id"],
                "installation_id": apps["merger"]["installation_id"],
            },
        },
        "required_checks": list(checks),
        "quality_matrix": list(QUALITY_CHECKS),
        "base_ref": _observed_base_ref_check(checks),
        "verdict": VERDICT_CHECK,
        "root_approval": ROOT_APPROVAL_CHECK,
        "target_first": True,
        "r3_first": target == "R3",
        "auto_merge": {
            "enabled": True,
            "merge_queue": True,
            "merger_app": "merger",
        },
        "checks": [
            {
                "id": check_id,
                "status": "pass",
                "detail": details[check_id],
            }
            for check_id in READINESS_CHECK_IDS
        ],
        "blockers": [],
        "activity": list(activity),
        "external_actions": [dict(item) for item in actions],
    }


def _activation_plan_document(
    repo: str,
    target: str,
    root_principal: str,
    reviewers: Sequence[Mapping[str, Any]],
    apps: Mapping[str, Any],
    checks: Sequence[str],
    merge_method: str,
    readiness: Mapping[str, Any],
) -> dict[str, Any]:
    reviewer_entries = []
    for reviewer in reviewers:
        reviewer_entries.append(
            {
                "seat": reviewer["seat"],
                "principal": reviewer["principal"],
                "key_id": reviewer["key_id"],
                "actions": [
                    "hold an independent reviewer key",
                    "publish an independent attestation",
                ],
            }
        )
    app_entries: dict[str, Any] = {}
    capabilities = {
        "adjudicator": [
            f"publish {VERDICT_CHECK} and {ROOT_APPROVAL_CHECK} with no "
            "contents write",
        ],
        "merger": [
            "merge only after a consumed permit and a passing verdict",
        ],
    }
    for role in APP_ROLES:
        manifest = apps[role]["manifest"]
        app_entries[role] = {
            "app_id": apps[role]["app_id"],
            "installation_id": apps[role]["installation_id"],
            "manifest_path": apps[role]["manifest_path"],
            "required_permissions": copy.deepcopy(
                manifest["default_permissions"]
            ),
            "events": list(manifest["default_events"]),
            "capability": list(capabilities[role]),
        }
    checklist = [
        {
            "id": "root",
            "status": "pending",
            "detail": (
                "review, install, and sign the per-deployment root offline; "
                "the root owns C0 approval and break-glass"
            ),
        },
        {
            "id": "reviewers",
            "status": "pending",
            "detail": (
                "register three independent reviewer seats with their own keys; "
                "no shared principal, key, vendor, model, framework, or context"
            ),
        },
        {
            "id": "apps",
            "status": "pending",
            "detail": (
                "create and install the adjudicator and merger Apps separately; "
                "record both App IDs and installation IDs; never share credentials"
            ),
        },
        {
            "id": "required-checks",
            "status": "pending",
            "detail": (
                "require the quality matrix, the observed base-ref check, "
                f"{VERDICT_CHECK}, and {ROOT_APPROVAL_CHECK}; keep "
                "render-preview advisory and add no bypass actor"
            ),
        },
        {
            "id": "auto-merge",
            "status": "pending",
            "detail": (
                "enable repository auto-merge and the merge queue; only the "
                f"merger identity merges, starting with the first live {target} "
                "PR"
            ),
        },
        {
            "id": "break-glass",
            "status": "pending",
            "detail": (
                "rehearse root-only break-glass and rollback; never add an App "
                "bypass actor and never disable a required check silently"
            ),
        },
    ]
    return {
        "schema": ROOT_PLAN_SCHEMA,
        "repo": repo,
        "status": "not-live",
        "live_writes": False,
        "root": {
            "principal": root_principal,
            "actions": [
                "own the only break-glass bypass",
                "require root approval for C0 changes",
            ],
        },
        "reviewers": reviewer_entries,
        "apps": app_entries,
        "required_checks": list(checks),
        "auto_merge": {
            "enabled": True,
            "merge_method": merge_method,
            "merger_app": "merger",
            "target_risk": target,
            "r3_first": target == "R3",
        },
        "break_glass": {
            "owner": "root",
            "app_bypass": False,
            "requires_record": True,
            "requires_rehearsal": True,
        },
        "checklist": checklist,
        "readiness": copy.deepcopy(dict(readiness)),
    }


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
    target: str,
) -> dict[str, Any]:
    config: dict[str, Any] = (
        copy.deepcopy(dict(explicit)) if explicit is not None else {}
    )
    config.setdefault("schema", consumer_config.SCHEMA_CONSUMER)
    if "repo" not in config and "repository" not in config:
        config["repo"] = repo
    config.setdefault("mode", "enforce")
    config.setdefault("autonomy", target)
    config.setdefault("profile", live_profile)
    if "reviewers" not in config:
        reviewers = _default_reviewers(kit)
        if not reviewers:
            _fail("reviewers are required (plan reviewers or plan.config.reviewers)")
        config["reviewers"] = reviewers
    explicit_checks = _explicit_required_checks(plan)
    if "required_checks" not in config:
        if explicit_checks is None:
            _fail(
                "base_ref_check or required_checks is required: use the exact "
                "observed base-ref check name; the bare 'base-ref' name is a "
                "guess"
            )
        config["required_checks"] = explicit_checks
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


def _profile_input_document(
    plan: Mapping[str, Any],
) -> dict[str, Any] | None:
    raw = plan.get("profile")
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        return copy.deepcopy(dict(raw))
    if isinstance(raw, (str, Path)):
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
        return copy.deepcopy(dict(loaded))
    _fail("plan.profile must be an object or a local JSON path")


def _profile_document(
    raw: Mapping[str, Any] | None, repo: str, target: str
) -> dict[str, Any]:
    if raw is None:
        document = _default_profile(target)
    else:
        document = copy.deepcopy(dict(raw))
    document.setdefault("schema", verification.SCHEMA)
    if not document.get("project"):
        document["project"] = repo.split("/", 1)[1]
    document.setdefault("autonomy_ceiling", target)
    return document


def _validate_config_document(
    config: object,
    live_profile: str,
    verification_document: Mapping[str, Any],
    target: str,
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
    if loaded.autonomy != target:
        _fail(f"activation config must use autonomy: {target}")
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
    profile: object,
    verification_document: Mapping[str, Any],
    target: str,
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
            path = Path(name) / f"{target.lower()}.json"
            path.write_text(text, encoding="utf-8")
            loaded = _call(verification.load_profile, path)
    except OSError as exc:
        raise PPTForgeActivationError(str(exc)) from exc
    if loaded.autonomy_ceiling != target:
        _fail(f"activation profile must declare autonomy_ceiling {target}")
    if target == "R2" and "R3" in loaded.risks:
        _fail(
            "R2 activation profile must not define an R3 risk path; "
            "lower the profile ceiling and remove the R3 map"
        )
    target_risk = loaded.risks.get(target)
    if not target_risk:
        _fail(f"activation profile must define the {target} risk map")
    if "tests" not in target_risk:
        _fail(f"activation profile {target} map must include the tests phase")
    planned = _call(verification.plan, loaded, "merge", target)
    if not planned.ok:
        _fail(f"activation profile merge/{target} plan is not executable")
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
    if document.get("config") is not None and document.get("config_path") is not None:
        _fail("plan must not set both config and config_path")
    raw_config = document.get("config", document.get("config_path"))
    config_input = (
        _mapping_value(raw_config, "plan.config")
        if raw_config is not None
        else None
    )
    profile_input = _profile_input_document(document)
    kit_present = _kit_present(document)
    target = _declared_target(
        document, config_input, profile_input, kit_present
    )
    kit = _kit_document(document)
    if kit is None and config_input is None:
        _fail(
            "plan must be a kit plan with reviewers and grant, a built kit, "
            "or carry a config object"
        )
    repo = _resolve_repo(document, kit, config_input)
    registry = _signed_registry_document(
        _plan_registry_input(document), document.get("root_key_id")
    )
    verification_document = _verification_document(
        kit["verification"] if kit is not None else document.get("verification")
    )
    live_profile = _live_profile_path(document, config_input, target)
    config = _config_document(
        document, kit, repo, live_profile, config_input, target
    )
    profile = _profile_document(profile_input, repo, target)
    _validate_config_document(config, live_profile, verification_document, target)
    _validate_profile_document(profile, verification_document, target)
    checks = _validate_required_checks(config["required_checks"])
    live_config = _relative_path(
        document.get("live_config_path", LIVE_CONFIG_FILE),
        "live_config_path",
    )
    identifiers = _app_identifiers(document.get("apps"))
    _complete_app_ids(identifiers)
    app_manifests = _app_manifests(kit, repo)
    apps = _apps_document(app_manifests, identifiers)
    planners = _plan_reviewers(kit, config, registry["bindings"])
    if len(planners) != 3:
        _fail("activation readiness requires exactly three reviewer seats")
    for reviewer in planners:
        for field in ("seat", "principal", "key_id"):
            _placeholder_text(reviewer.get(field), f"reviewer {field}")
    root_principal = _root_principal(kit, document)
    _validate_root_readiness(kit, root_principal, planners, registry)
    actions = _external_actions(
        repo,
        root_principal,
        planners,
        apps,
        checks,
        registry,
        target,
    )
    readiness = _readiness_document(
        repo,
        target,
        root_principal,
        registry,
        planners,
        apps,
        checks,
        [
            "root registry signature envelope is structurally consistent",
            "reviewer principals and public key ids are distinct",
            "adjudicator and merger identities are installed and distinct",
            f"required checks, {target}-first, C0 root-only, and break-glass "
            "are set",
        ],
        actions,
    )
    activation_plan = _activation_plan_document(
        repo,
        target,
        root_principal,
        planners,
        apps,
        checks,
        _merge_method(config),
        readiness,
    )
    activation: dict[str, Any] = {
        "schema": ACTIVATION_SCHEMA,
        "repo": repo,
        "target_risk": target,
        "status": "unsigned-candidate",
        "candidate_only": True,
        "live_writes": False,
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
        "apps": apps,
        "activation_plan": activation_plan,
        "checks": {
            "mode": "enforce",
            "autonomy": target,
            "target_first": True,
            "r3_first": target == "R3",
            "quality_matrix": list(QUALITY_CHECKS),
            "verification_provider": "base-ref",
            "hidden_suite": "disabled",
            "render_preview": "advisory",
            "verdict": VERDICT_CHECK,
            "root_approval": ROOT_APPROVAL_CHECK,
        },
        "readiness": readiness,
        "checklist": _checklist_lines(actions),
    }
    validate_activation(activation)
    return activation


def build_readiness(plan: object) -> dict[str, Any]:
    """Build activation and return only its deterministic readiness report."""

    activation = build_activation(plan)
    return copy.deepcopy(dict(activation["readiness"]))


def _validate_apps_document(value: object) -> None:
    if not isinstance(value, Mapping):
        _fail("activation.apps must be an object")
    if set(value) != set(APP_ROLES):
        _fail("activation.apps must define exactly adjudicator and merger")
    kit_module = _load_kit_module()
    identifiers: dict[str, dict[str, int | None]] = {}
    manifests: dict[str, Any] = {}
    for role in APP_ROLES:
        entry = value[role]
        if not isinstance(entry, Mapping):
            _fail(f"activation.apps.{role} must be an object")
        unknown = sorted(set(entry) - _APP_FIELDS)
        if unknown:
            _fail(
                f"activation.apps.{role} has unknown fields: "
                + ", ".join(map(str, unknown))
            )
        if entry.get("role") != role:
            _fail(f"activation.apps.{role}.role must be {role!r}")
        expected_path = kit_module.APP_MANIFEST_FILES[role]
        if entry.get("manifest_path") != expected_path:
            _fail(
                f"activation.apps.{role}.manifest_path must be {expected_path}"
            )
        identifiers[role] = _app_id_entry(
            {
                "app_id": entry.get("app_id"),
                "installation_id": entry.get("installation_id"),
            },
            f"activation.apps.{role}",
        )
        manifests[role] = entry.get("manifest")
    _complete_app_ids(identifiers)
    _call(kit_module.validate_app_manifests, manifests)


def _validate_activation_plan_reviewers(
    value: object, config: Mapping[str, Any]
) -> None:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(
        value, Sequence
    ):
        _fail("activation_plan.reviewers must be a sequence")
    if len(value) != 3:
        _fail("activation_plan.reviewers must name exactly three seats")
    seats: list[str] = []
    principals: list[str] = []
    for index, entry in enumerate(value):
        if not isinstance(entry, Mapping):
            _fail(f"activation_plan.reviewers[{index}] must be an object")
        unknown = sorted(set(entry) - _REVIEWER_PLAN_FIELDS)
        if unknown:
            _fail(
                f"activation_plan.reviewers[{index}] has unknown fields: "
                + ", ".join(map(str, unknown))
            )
        missing = [
            field for field in _REVIEWER_PLAN_FIELDS if field not in entry
        ]
        if missing:
            _fail(
                f"activation_plan.reviewers[{index}] is missing fields: "
                + ", ".join(sorted(missing))
            )
        seat = entry["seat"]
        principal = entry["principal"]
        key_id = entry["key_id"]
        if not isinstance(seat, str) or not seat:
            _fail(f"activation_plan.reviewers[{index}].seat must be a string")
        if not isinstance(principal, str) or not principal:
            _fail(
                f"activation_plan.reviewers[{index}].principal must be a string"
            )
        _placeholder_text(
            principal, f"activation_plan.reviewers[{index}].principal"
        )
        if not isinstance(key_id, str) or not key_id:
            _fail(
                f"activation_plan.reviewers[{index}].key_id must name the "
                "reviewer public key"
            )
        _placeholder_text(
            key_id, f"activation_plan.reviewers[{index}].key_id"
        )
        actions = entry["actions"]
        if isinstance(actions, (str, bytes, bytearray)) or not isinstance(
            actions, Sequence
        ) or not actions:
            _fail(
                f"activation_plan.reviewers[{index}].actions must be a "
                "non-empty sequence"
            )
        for action in actions:
            if not isinstance(action, str) or not action:
                _fail(
                    f"activation_plan.reviewers[{index}].actions entries must "
                    "be non-empty strings"
                )
        seats.append(seat)
        principals.append(principal)
    if len(set(seats)) != len(seats):
        _fail("activation_plan.reviewers must use distinct seats")
    if len(set(principals)) != len(principals):
        _fail("activation_plan.reviewers must use distinct principals")
    expected = _config_reviewer_plan(config)
    actual = {
        entry["seat"]: entry["principal"] for entry in value
    }
    expected_map = {
        entry["seat"]: entry["principal"]
        for entry in expected
        if isinstance(entry["seat"], str)
    }
    if actual != expected_map:
        _fail("activation_plan.reviewers must match the config reviewers")


def _validate_activation_plan_document(
    value: object,
    apps: Mapping[str, Any],
    checks: Sequence[str],
    config: Mapping[str, Any],
    repo: str,
    target: str,
) -> None:
    if not isinstance(value, Mapping):
        _fail("activation.activation_plan must be an object")
    unknown = sorted(set(value) - _ACTIVATION_PLAN_FIELDS)
    if unknown:
        _fail(
            "activation.activation_plan has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    missing = sorted(_ACTIVATION_PLAN_FIELDS - set(value))
    if missing:
        _fail(
            "activation.activation_plan is missing fields: "
            + ", ".join(missing)
        )
    if value.get("schema") != ROOT_PLAN_SCHEMA:
        _fail(f"activation_plan schema must be {ROOT_PLAN_SCHEMA}")
    if value.get("repo") != repo:
        _fail("activation_plan repo must match the activation repo")
    if value.get("status") != "not-live":
        _fail("activation_plan status must be 'not-live'")
    if value.get("live_writes") is not False:
        _fail("activation_plan must declare live_writes false")

    root = value["root"]
    if not isinstance(root, Mapping):
        _fail("activation_plan.root must be an object")
    unknown = sorted(set(root) - _ROOT_PLAN_FIELDS)
    if unknown:
        _fail(
            "activation_plan.root has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    principal = root.get("principal")
    if not isinstance(principal, str) or not principal:
        _fail("activation_plan.root.principal must be a non-empty string")
    _placeholder_text(principal, "activation_plan.root.principal")
    actions = root.get("actions")
    if isinstance(actions, (str, bytes, bytearray)) or not isinstance(
        actions, Sequence
    ) or not actions:
        _fail("activation_plan.root.actions must be a non-empty sequence")
    for action in actions:
        if not isinstance(action, str) or not action:
            _fail("activation_plan.root.actions entries must be strings")

    _validate_activation_plan_reviewers(value["reviewers"], config)

    plan_apps = value["apps"]
    if not isinstance(plan_apps, Mapping) or set(plan_apps) != set(APP_ROLES):
        _fail("activation_plan.apps must define adjudicator and merger")
    for role in APP_ROLES:
        entry = plan_apps[role]
        if not isinstance(entry, Mapping):
            _fail(f"activation_plan.apps.{role} must be an object")
        unknown = sorted(set(entry) - _APP_PLAN_FIELDS)
        if unknown:
            _fail(
                f"activation_plan.apps.{role} has unknown fields: "
                + ", ".join(map(str, unknown))
            )
        missing = sorted(_APP_PLAN_FIELDS - set(entry))
        if missing:
            _fail(
                f"activation_plan.apps.{role} is missing fields: "
                + ", ".join(missing)
            )
        activation_app = apps[role]
        if entry["app_id"] != activation_app["app_id"]:
            _fail(
                f"activation_plan.apps.{role}.app_id must match "
                "activation.apps"
            )
        if entry["installation_id"] != activation_app["installation_id"]:
            _fail(
                f"activation_plan.apps.{role}.installation_id must match "
                "activation.apps"
            )
        if entry["manifest_path"] != activation_app["manifest_path"]:
            _fail(
                f"activation_plan.apps.{role}.manifest_path must match "
                "activation.apps"
            )
        manifest = activation_app["manifest"]
        permissions = entry["required_permissions"]
        if not isinstance(permissions, Mapping):
            _fail(
                f"activation_plan.apps.{role}.required_permissions must be an "
                "object"
            )
        if dict(permissions) != manifest["default_permissions"]:
            _fail(
                f"activation_plan.apps.{role}.required_permissions must match "
                "the App manifest"
            )
        events = entry["events"]
        if isinstance(events, (str, bytes, bytearray)) or not isinstance(
            events, Sequence
        ):
            _fail(
                f"activation_plan.apps.{role}.events must be a sequence"
            )
        if list(events) != list(manifest["default_events"]):
            _fail(
                f"activation_plan.apps.{role}.events must match the App "
                "manifest"
            )
        capability = entry["capability"]
        if isinstance(capability, (str, bytes, bytearray)) or not isinstance(
            capability, Sequence
        ) or not capability:
            _fail(
                f"activation_plan.apps.{role}.capability must be a non-empty "
                "sequence"
            )
        for item in capability:
            if not isinstance(item, str) or not item:
                _fail(
                    f"activation_plan.apps.{role}.capability entries must be "
                    "non-empty strings"
                )

    plan_checks = value["required_checks"]
    if isinstance(plan_checks, (str, bytes, bytearray)) or not isinstance(
        plan_checks, Sequence
    ):
        _fail("activation_plan.required_checks must be a sequence")
    if list(plan_checks) != list(checks):
        _fail("activation_plan.required_checks must match required_checks")

    auto_merge = value["auto_merge"]
    if not isinstance(auto_merge, Mapping):
        _fail("activation_plan.auto_merge must be an object")
    unknown = sorted(set(auto_merge) - _AUTO_MERGE_FIELDS)
    if unknown:
        _fail(
            "activation_plan.auto_merge has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    if auto_merge.get("enabled") is not True:
        _fail("activation_plan.auto_merge.enabled must be true")
    if auto_merge.get("merge_method") != _merge_method(config):
        _fail("activation_plan.auto_merge.merge_method must match the config")
    if auto_merge.get("merger_app") != "merger":
        _fail("activation_plan.auto_merge.merger_app must be 'merger'")
    if auto_merge.get("target_risk") != target:
        _fail(
            f"activation_plan.auto_merge.target_risk must be {target}"
        )
    if auto_merge.get("r3_first") is not (target == "R3"):
        _fail(
            "activation_plan.auto_merge.r3_first must be "
            f"{target == 'R3'}"
        )

    break_glass = value["break_glass"]
    if not isinstance(break_glass, Mapping):
        _fail("activation_plan.break_glass must be an object")
    unknown = sorted(set(break_glass) - _BREAK_GLASS_FIELDS)
    if unknown:
        _fail(
            "activation_plan.break_glass has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    if break_glass.get("owner") != "root":
        _fail("activation_plan.break_glass.owner must be 'root'")
    if break_glass.get("app_bypass") is not False:
        _fail("activation_plan.break_glass.app_bypass must be false")
    if break_glass.get("requires_record") is not True:
        _fail("activation_plan.break_glass.requires_record must be true")
    if break_glass.get("requires_rehearsal") is not True:
        _fail("activation_plan.break_glass.requires_rehearsal must be true")

    checklist = value["checklist"]
    if isinstance(checklist, (str, bytes, bytearray)) or not isinstance(
        checklist, Sequence
    ):
        _fail("activation_plan.checklist must be a sequence")
    ids: list[str] = []
    for index, item in enumerate(checklist):
        if not isinstance(item, Mapping):
            _fail(f"activation_plan.checklist[{index}] must be an object")
        unknown = sorted(set(item) - _CHECKLIST_FIELDS)
        if unknown:
            _fail(
                f"activation_plan.checklist[{index}] has unknown fields: "
                + ", ".join(map(str, unknown))
            )
        if set(item) != _CHECKLIST_FIELDS:
            _fail(
                f"activation_plan.checklist[{index}] must carry id, status, "
                "and detail"
            )
        if item["status"] != "pending":
            _fail("activation_plan.checklist entries must stay pending")
        if not isinstance(item["detail"], str) or not item["detail"]:
            _fail("activation_plan.checklist details must be strings")
        ids.append(str(item["id"]))
    if tuple(ids) != _CHECKLIST_IDS:
        _fail(
            "activation_plan.checklist must cover root, reviewers, apps, "
            "required-checks, auto-merge, and break-glass in order"
        )
    _reject_unsafe_strings(value, "activation_plan")


def _validate_activation_checks(
    value: object,
    checks: Sequence[str],
    config: Mapping[str, Any],
    target: str,
) -> None:
    if not isinstance(value, Mapping):
        _fail("activation.checks must be an object")
    if set(value) != _ACTIVATION_CHECK_FIELDS:
        _fail(
            "activation.checks must carry mode, autonomy, target_first, "
            "r3_first, quality_matrix, verification_provider, hidden_suite, "
            "render_preview, verdict, and root_approval"
        )
    if value.get("mode") != "enforce":
        _fail("activation.checks.mode must be enforce")
    if value.get("autonomy") != target:
        _fail(f"activation.checks.autonomy must be {target}")
    if value.get("target_first") is not True:
        _fail("activation.checks.target_first must be true")
    if value.get("r3_first") is not (target == "R3"):
        _fail(f"activation.checks.r3_first must be {target == 'R3'}")
    if list(value.get("quality_matrix", [])) != list(QUALITY_CHECKS):
        _fail("activation.checks must preserve the quality matrix")
    if value.get("verification_provider") != "base-ref":
        _fail("activation.checks.verification_provider must be base-ref")
    if value.get("hidden_suite") != "disabled":
        _fail("activation.checks.hidden_suite must be disabled")
    if value.get("render_preview") != "advisory":
        _fail("activation.checks.render_preview must stay advisory")
    if value.get("verdict") != VERDICT_CHECK:
        _fail("activation.checks.verdict must be change-harness/verdict")
    if value.get("root_approval") != ROOT_APPROVAL_CHECK:
        _fail(
            "activation.checks.root_approval must be "
            "change-harness/root-approval"
        )
    merge_queue = config.get("merge_queue")
    if not isinstance(merge_queue, Mapping) or merge_queue.get("enabled") is not True:
        _fail("activation readiness requires the merge queue")
    _reject_unsafe_strings(value, "activation.checks")


def _validate_readiness_document(
    value: object,
    activation: Mapping[str, Any],
    checks: Sequence[str],
    target: str,
) -> None:
    if not isinstance(value, Mapping):
        _fail("activation.readiness must be an object")
    if value.get("schema") != READINESS_SCHEMA:
        _fail(f"activation.readiness schema must be {READINESS_SCHEMA}")
    if value.get("target_risk") != target:
        _fail(f"activation.readiness.target_risk must be {target}")
    if value.get("status") != "ready":
        _fail("activation.readiness status must be 'ready'")
    if value.get("ready") is not True:
        _fail("activation.readiness must declare ready true")
    if value.get("live_writes") is not False:
        _fail("activation.readiness must declare live_writes false")
    if value.get("repo") != activation.get("repo"):
        _fail("activation.readiness repo must match the activation repo")

    root = value.get("root")
    if not isinstance(root, Mapping):
        _fail("activation.readiness.root must be an object")
    principal = root.get("principal")
    if not isinstance(principal, str) or not principal:
        _fail("activation.readiness.root.principal must be a string")
    _placeholder_text(principal, "activation.readiness.root.principal")
    activation_plan = activation.get("activation_plan")
    if isinstance(activation_plan, Mapping):
        plan_root = activation_plan.get("root")
        if isinstance(plan_root, Mapping) and plan_root.get("principal") != principal:
            _fail("activation.readiness root must match activation_plan.root")
    if root.get("registry_signed") is not True:
        _fail("activation.readiness.root must declare a signed registry")
    if root.get("c0_root_only") is not True:
        _fail("activation.readiness.root must declare C0 root-only")
    if root.get("signature_key_id") in {
        entry.get("key_id")
        for entry in value.get("reviewers", [])
        if isinstance(entry, Mapping)
    }:
        _fail(
            "activation.readiness root signing key must be distinct from "
            "reviewer keys"
        )
    digest = root.get("registry_digest")
    if not isinstance(digest, str) or not re.fullmatch(
        r"sha256:[0-9a-f]{64}", digest
    ):
        _fail(
            "activation.readiness.root.registry_digest must be sha256:<64 hex>"
        )

    reviewers = value.get("reviewers")
    if isinstance(reviewers, (str, bytes, bytearray)) or not isinstance(
        reviewers, Sequence
    ) or len(reviewers) != 3:
        _fail("activation.readiness.reviewers must name exactly three seats")
    seats: list[str] = []
    principals: list[str] = []
    key_ids: list[str] = []
    for index, entry in enumerate(reviewers):
        if not isinstance(entry, Mapping) or set(entry) != {
            "seat",
            "principal",
            "key_id",
        }:
            _fail(
                f"activation.readiness.reviewers[{index}] must carry seat, "
                "principal, and key_id"
            )
        seat = _placeholder_text(
            entry["seat"], f"activation.readiness.reviewers[{index}].seat"
        )
        reviewer_principal = _placeholder_text(
            entry["principal"],
            f"activation.readiness.reviewers[{index}].principal",
        )
        key_id = _placeholder_text(
            entry["key_id"],
            f"activation.readiness.reviewers[{index}].key_id",
        )
        seats.append(seat)
        principals.append(reviewer_principal)
        key_ids.append(key_id)
    reviewer_entries = [
        {
            "seat": seats[index],
            "principal": principals[index],
            "key_id": key_ids[index],
        }
        for index in range(len(seats))
    ]
    for values, label in (
        (seats, "seat"),
        (principals, "principal"),
        (key_ids, "key_id"),
    ):
        if len(set(values)) != len(values):
            _fail(f"activation.readiness reviewer {label} values must be distinct")
    if principal in principals:
        _fail("activation.readiness root principal must not be a reviewer")
    if isinstance(activation_plan, Mapping):
        plan_reviewers = activation_plan.get("reviewers")
        if isinstance(plan_reviewers, Sequence):
            plan_entries = [
                {
                    "seat": entry.get("seat"),
                    "principal": entry.get("principal"),
                    "key_id": entry.get("key_id"),
                }
                for entry in plan_reviewers
                if isinstance(entry, Mapping)
            ]
            if plan_entries != reviewer_entries:
                _fail(
                    "activation.readiness reviewers must match "
                    "activation_plan.reviewers"
                )

    apps = value.get("apps")
    if not isinstance(apps, Mapping) or set(apps) != set(APP_ROLES):
        _fail("activation.readiness.apps must name adjudicator and merger")
    identifiers: dict[str, dict[str, int | None]] = {}
    for role in APP_ROLES:
        entry = apps[role]
        if not isinstance(entry, Mapping) or set(entry) != {
            "app_id",
            "installation_id",
        }:
            _fail(
                f"activation.readiness.apps.{role} must carry app_id and "
                "installation_id"
            )
        identifiers[role] = _app_id_entry(entry, f"activation.readiness.apps.{role}")
    _complete_app_ids(identifiers)
    activation_apps = activation.get("apps")
    if isinstance(activation_apps, Mapping):
        for role in APP_ROLES:
            entry = activation_apps.get(role)
            if not isinstance(entry, Mapping) or (
                entry.get("app_id") != identifiers[role]["app_id"]
                or entry.get("installation_id")
                != identifiers[role]["installation_id"]
            ):
                _fail(
                    "activation.readiness apps must match activation.apps"
                )

    if list(value.get("required_checks", [])) != list(checks):
        _fail("activation.readiness required checks must match the activation")
    if list(value.get("quality_matrix", [])) != list(QUALITY_CHECKS):
        _fail("activation.readiness must preserve the quality matrix")
    base_ref = value.get("base_ref")
    if (
        not isinstance(base_ref, str)
        or base_ref not in checks
        or not _base_ref_check(base_ref)
        or base_ref == BASE_REF_CHECK
    ):
        _fail(
            "activation.readiness.base_ref must name the observed base-ref "
            "required check"
        )
    if value.get("verdict") != VERDICT_CHECK:
        _fail("activation.readiness.verdict must be change-harness/verdict")
    if value.get("root_approval") != ROOT_APPROVAL_CHECK:
        _fail(
            "activation.readiness.root_approval must be "
            "change-harness/root-approval"
        )
    if value.get("target_first") is not True:
        _fail("activation.readiness must declare target-first")
    if value.get("r3_first") is not (target == "R3"):
        _fail(
            f"activation.readiness must declare r3_first {target == 'R3'}"
        )
    auto_merge = value.get("auto_merge")
    if not isinstance(auto_merge, Mapping):
        _fail("activation.readiness.auto_merge must be an object")
    if auto_merge.get("enabled") is not True:
        _fail("activation.readiness.auto_merge must be enabled")
    if auto_merge.get("merge_queue") is not True:
        _fail("activation.readiness merge queue must be enabled")
    if auto_merge.get("merger_app") != "merger":
        _fail("activation.readiness auto-merge must use the merger App")

    checks_value = value.get("checks")
    if isinstance(checks_value, (str, bytes, bytearray)) or not isinstance(
        checks_value, Sequence
    ):
        _fail("activation.readiness.checks must be a sequence")
    check_ids = []
    for index, entry in enumerate(checks_value):
        if not isinstance(entry, Mapping):
            _fail(f"activation.readiness.checks[{index}] must be an object")
        if set(entry) != {"id", "status", "detail"}:
            _fail(
                f"activation.readiness.checks[{index}] must carry id, status, "
                "and detail"
            )
        if entry.get("status") != "pass":
            _fail("activation.readiness checks must all pass")
        if not isinstance(entry.get("detail"), str) or not entry["detail"]:
            _fail("activation.readiness check details must be strings")
        check_ids.append(str(entry.get("id")))
    if tuple(check_ids) != READINESS_CHECK_IDS:
        _fail("activation.readiness must report every readiness check in order")
    if value.get("blockers") != []:
        _fail("activation.readiness must not carry blockers when ready")
    activity = value.get("activity")
    if isinstance(activity, (str, bytes, bytearray)) or not isinstance(
        activity, Sequence
    ) or not activity:
        _fail("activation.readiness.activity must be a non-empty sequence")

    actions = value.get("external_actions")
    if isinstance(actions, (str, bytes, bytearray)) or not isinstance(
        actions, Sequence
    ):
        _fail("activation.readiness.external_actions must be a sequence")
    action_ids: list[str] = []
    for index, entry in enumerate(actions):
        if not isinstance(entry, Mapping):
            _fail(
                f"activation.readiness.external_actions[{index}] must be an "
                "object"
            )
        if set(entry) != _EXTERNAL_ACTION_FIELDS:
            _fail(
                "activation.readiness external actions must carry id, action, "
                "and evidence"
            )
        for field in ("id", "action", "evidence"):
            _placeholder_text(
                entry[field],
                f"activation.readiness.external_actions[{index}].{field}",
            )
        action_ids.append(str(entry["id"]))
    if tuple(action_ids) != external_action_ids(target):
        _fail(
            "activation.readiness must list the exact remaining external "
            "actions in order"
        )
    _reject_unsafe_strings(value, "activation.readiness")


def _validate_checklist(value: object, actions: Sequence[Mapping[str, str]]) -> None:
    lines = _text_list(value, "activation.checklist")
    expected = _checklist_lines(actions)
    if lines != expected:
        _fail("activation.checklist must match the readiness external actions")
    _reject_unsafe_strings(lines, "activation.checklist")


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
    if activation.get("live_writes") is not False:
        _fail("activation must declare live_writes false")
    target = _target_value(activation.get("target_risk"), "activation.target_risk")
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
    if target == "R2":
        for path in (live_profile, str(candidate_paths["profile"])):
            if _r3_path(path):
                _fail(f"R2 activation must not activate the R3 path {path!r}")
    _assert_candidate_path(candidate_paths["config"])
    _assert_candidate_path(candidate_paths["profile"])
    _validate_verification_document(verification_document)
    loaded_config = _validate_config_document(
        config, live_profile, verification_document, target
    )
    _validate_profile_document(profile, verification_document, target)
    checks = _validate_required_checks(activation["required_checks"])
    if list(loaded_config.required_checks) != checks:
        _fail("activation.required_checks must match the config required checks")
    config_repo = _config_repo(config)
    if config_repo != repo:
        _fail("activation config repo must match the activation repo")
    apps = activation["apps"]
    _validate_apps_document(apps)
    if not isinstance(config, Mapping):
        _fail("activation config must be an object")
    _validate_activation_checks(activation["checks"], checks, config, target)
    _validate_activation_plan_document(
        activation["activation_plan"], apps, checks, config, repo, target
    )
    _validate_readiness_document(
        activation["readiness"], activation, checks, target
    )
    readiness = activation["readiness"]
    plan_readiness = activation["activation_plan"].get("readiness")
    if plan_readiness != readiness:
        _fail("activation_plan.readiness must match activation.readiness")
    _validate_checklist(
        activation["checklist"], readiness["external_actions"]
    )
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
        "# PPTForge consumer config candidate generated by scripts/ops/pptforge_activate.py.",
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
        "target_risk": activation["target_risk"],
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
        "target_risk": activation["target_risk"],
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


def human_checklist(activation: object) -> str:
    """Render the exact remaining external actions and evidence as text."""

    validate_activation(activation)
    if not isinstance(activation, Mapping):
        _fail("activation must be an object")
    readiness = activation["readiness"]
    lines = [
        "PPTForge activation readiness checklist",
        f"repo: {activation['repo']}",
        f"target risk: {activation['target_risk']}",
        "status: ready for the external root, App, and live steps below",
        f"root registry signing key: {readiness['root']['signature_key_id']}",
        f"root registry digest: {readiness['root']['registry_digest']}",
        "external actions:",
    ]
    lines.extend(activation["checklist"])
    return "\n".join(lines)


render_checklist = human_checklist
checklist = human_checklist


def _human_preview(document: Mapping[str, Any]) -> str:
    lines = [
        "PPTForge activation candidate (dry run; nothing written)",
        f"repo: {document.get('repo')}",
        f"target risk: {document.get('target_risk')}",
        "candidate files:",
    ]
    for item in document.get("files", []):
        lines.append(
            f"  {item['path']}  {item['digest']}  {item['bytes']} bytes"
        )
    lines.append(f"activation digest: {document.get('digest')}")
    lines.append("readiness: ready; no live, root, key, workflow, or policy write")
    lines.append("pass --checklist for the remaining external actions and evidence")
    lines.append("pass --write to write these consumer candidate files")
    return "\n".join(lines)


def _human_write(document: Mapping[str, Any]) -> str:
    lines = [
        "PPTForge activation candidates written (unsigned only)",
        f"repo: {document.get('repo')}",
        f"target risk: {document.get('target_risk')}",
        "written files:",
    ]
    for relative in document.get("written", []):
        lines.append(f"  {relative}")
    lines.append(f"activation digest: {document.get('digest')}")
    lines.append(
        "root review, App installation, ruleset changes, and the first live "
        f"{document.get('target_risk')} PR remain required"
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pptforge-activate",
        description=(
            "Build, preview, or write the PPTForge consumer config and target "
            "profile candidates. The target is R2 or R3, derived from "
            "plan.target_risk or config.autonomy; R2 plans produce "
            "profiles/r2.candidate.json and never an R3 path. Required checks "
            "must include the observed base-ref name, change-harness/verdict, "
            "and change-harness/root-approval, with App IDs and a signed "
            "registry present. The default is a dry run; nothing is written "
            "without --write."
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
        help=(
            "kit/activation plan document (JSON or the supported YAML subset); "
            "set target_risk to R2 or R3, and base_ref_check to the exact "
            "observed base-ref check name"
        ),
    )
    parser.add_argument(
        "--target",
        choices=TARGETS,
        default=None,
        help=(
            "explicit R2 or R3 target; must match plan.target_risk, "
            "config.autonomy, and the profile ceiling"
        ),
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
    parser.add_argument(
        "--checklist",
        action="store_true",
        help="print the human readiness checklist and exit without writing",
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    if args.force and not args.write:
        parser.error("--force requires --write")
    if args.checklist and args.write:
        parser.error("--checklist cannot be combined with --write")

    try:
        input_plan: object = args.plan
        if args.target is not None:
            loaded = _load_plan_document(args.plan)
            kit = _load_kit_module()
            if loaded.get("schema") == kit.KIT_SCHEMA:
                if args.target != "R3":
                    _fail(
                        "R2 activation cannot use the R3 final-state kit; "
                        "provide a config and profile instead"
                    )
                input_plan = loaded
            else:
                target_plan = copy.deepcopy(dict(loaded))
                declared = target_plan.get("target_risk")
                if declared is not None and declared != args.target:
                    _fail(
                        f"plan.target_risk={declared} conflicts with "
                        f"--target {args.target}"
                    )
                target_plan["target_risk"] = args.target
                input_plan = target_plan
        activation = build_activation(input_plan)
        if args.checklist:
            print(human_checklist(activation))
            return 0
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
    "APP_ROLES",
    "ActivationError",
    "BASE_REF_CHECK",
    "BASE_REF_WORKFLOW",
    "CONFIG_FILE",
    "EXTERNAL_ACTION_IDS",
    "LIVE_CONFIG_FILE",
    "LIVE_PROFILE_FILE",
    "PLAN_SCHEMA",
    "PPTForgeActivationError",
    "PREVIEW_SCHEMA",
    "PROFILE_FILE",
    "PROFILE_FILES",
    "QUALITY_CHECKS",
    "READINESS_CHECK_IDS",
    "READINESS_SCHEMA",
    "REQUIRED_CHECKS",
    "ROOT_APPROVAL_CHECK",
    "ROOT_PLAN_SCHEMA",
    "TARGETS",
    "VERDICT_CHECK",
    "WRITE_SCHEMA",
    "build_activation",
    "build_readiness",
    "checklist",
    "external_action_ids",
    "human_checklist",
    "main",
    "plan",
    "preview",
    "preview_activation",
    "render_checklist",
    "validate_activation",
    "write",
    "write_activation",
]


if __name__ == "__main__":
    raise SystemExit(main())
