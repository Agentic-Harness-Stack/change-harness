#!/usr/bin/env python
"""Dry-run PPTForge final-state candidate root-kit generator.

The generator turns validated deployment inputs into seven unsigned candidate
documents: an authority document, the review policy, the seat registry, the
standing grant, the verification provider, and the two per-deployment GitHub
App manifests (adjudicator and merger). The App manifests carry permissions,
the pull-request event, and placeholder callback/webhook URLs; they contain no
credentials. It never reads or writes private key material, performs no network
access, signs nothing, and never claims that the root or R3 is live. Root
review, App installation, and offline signing remain separate operations.

``build_kit`` is pure data construction. ``preview_kit`` describes the exact
bytes that would be written, reports the remaining external root-signing and
App-installation readiness actions, and touches no filesystem. ``write_kit`` is
opt-in (``confirm=True``) and writes only ``root/*.candidate.json`` files below
the caller root; live ``root/*.json``/``root/*.yaml`` names are never replaced.
Existing non-empty candidate files require ``force=True``. The write is atomic
with rollback, so a failure cannot leave a partial kit.

The tool is usable without the ``ch`` command::

    python scripts/ops/pptforge_kit.py --repo acme/pptforge --plan kit-plan.json --json
    python scripts/ops/pptforge_kit.py --repo acme/pptforge --plan kit-plan.json --write

Both forms accept the same deployment inputs, either from one plan document or
from separate ``--reviewers``, ``--grant``, and ``--verification`` files.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NoReturn

_REPOSITORY = Path(__file__).resolve().parents[2]
_SOURCE = _REPOSITORY / "src"
if str(_SOURCE) not in sys.path:
    sys.path.insert(0, str(_SOURCE))

from change_harness.review.r3_provision import (  # noqa: E402
    REVIEW_POLICY_FILE,
    SEAT_REGISTRY_FILE,
    STANDING_GRANT_FILE,
    VERIFICATION_FILE,
    R3ProvisionError,
    build_verification_provider,
    validate_kit as validate_r3_kit,
)
from change_harness.review.r3_seats import (  # noqa: E402
    R3SeatsError,
    STANDING_GRANT_SCHEMA,
    build_review_policy,
    build_seat_registry_candidate,
    build_standing_grant_candidate,
    validate_standing_grant_candidate,
)

KIT_SCHEMA = "change-harness/pptforge-final-state-kit/v0.1"
PLAN_SCHEMA = "change-harness/pptforge-final-state-kit-plan/v0.1"
WRITE_SCHEMA = "change-harness/pptforge-final-state-kit-write/v0.1"
AUTHORITY_SCHEMA = "change-harness/authority/v0.1"
READINESS_SCHEMA = "change-harness/pptforge-final-state-kit-readiness/v0.1"

AUTHORITY_FILE = "root/authority.candidate.json"

APP_ROLES = ("adjudicator", "merger")
APP_MANIFEST_PERMISSIONS: dict[str, dict[str, str]] = {
    "adjudicator": {
        "checks": "write",
        "contents": "read",
        "pull_requests": "read",
        "metadata": "read",
    },
    "merger": {
        "contents": "write",
        "pull_requests": "read",
        "metadata": "read",
    },
}
APP_MANIFEST_EVENTS: dict[str, tuple[str, ...]] = {
    "adjudicator": ("pull_request",),
    "merger": (),
}
APP_MANIFEST_FILES: dict[str, str] = {
    "adjudicator": "apps/adjudicator.candidate.json",
    "merger": "apps/merger.candidate.json",
}
_APP_MANIFEST_FIELDS = frozenset(
    {
        "name",
        "url",
        "hook_attributes",
        "redirect_url",
        "callback_urls",
        "setup_url",
        "description",
        "public",
        "default_permissions",
        "default_events",
        "request_oauth_on_install",
        "setup_on_update",
    }
)
_APP_HOOK_FIELDS = frozenset({"url", "active"})
_APP_CREDENTIAL_FIELDS = frozenset(
    {
        "app_id",
        "client_id",
        "client_secret",
        "installation_id",
        "pem",
        "private_key",
        "token",
        "webhook_secret",
    }
)
_APP_PERMISSION_VALUES = frozenset({"read", "write"})

KIT_FILES: tuple[tuple[str, str], ...] = (
    ("authority", AUTHORITY_FILE),
    ("review_policy", REVIEW_POLICY_FILE),
    ("seat_registry", SEAT_REGISTRY_FILE),
    ("standing_grant", STANDING_GRANT_FILE),
    ("verification", VERIFICATION_FILE),
    ("app_manifests.adjudicator", APP_MANIFEST_FILES["adjudicator"]),
    ("app_manifests.merger", APP_MANIFEST_FILES["merger"]),
)

REVIEWER_FIELDS = (
    "seat",
    "principal",
    "vendor",
    "model_family",
    "framework",
    "context",
    "key_id",
)
_INDEPENDENCE_FIELDS = ("vendor", "model_family", "framework", "context")
_GRANT_INPUT_FIELDS = frozenset(
    {
        "grant_id",
        "valid_from",
        "valid_until",
        "scopes",
        "required_seats",
        "forbidden_paths",
        "root_principal",
        "author_principal",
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
    }
)
_RESERVED_SEATS = frozenset({"author", "root"})
_DEFAULT_ROOT_PRINCIPAL = "human:root"
_DEFAULT_AUTHOR_PRINCIPAL = "agent:author"
_DEFAULT_FORBIDDEN_PATHS = (
    "root/**",
    "gate/**",
    "spec/**",
    "policies/**",
    ".github/**",
    "src/**",
    "scripts/**",
)

_REPO_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_SEAT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@+-]*\Z")
_PRINCIPAL = re.compile(r"(?:human|agent|service):[A-Za-z0-9][A-Za-z0-9._@+-]*\Z")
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


class PPTForgeKitError(R3ProvisionError):
    """A PPTForge final-state kit cannot be built, previewed, or written safely."""


KitError = PPTForgeKitError


def _fail(message: str) -> NoReturn:
    raise PPTForgeKitError(message)


def _call(function: object, *args: object, **kwargs: object) -> Any:
    try:
        return function(*args, **kwargs)  # type: ignore[operator]
    except (R3SeatsError, R3ProvisionError) as exc:
        raise PPTForgeKitError(str(exc)) from exc


def _text(value: object, name: str) -> str:
    if not isinstance(value, str):
        _fail(f"{name} must be a string")
    if not value.strip():
        _fail(f"{name} must be a non-empty string")
    if value != value.strip():
        _fail(f"{name} must not have leading or trailing whitespace")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        _fail(f"{name} must not contain control characters")
    upper = value.upper()
    for marker in _SECRET_MARKERS:
        if marker in upper:
            _fail(f"{name} must not contain private key or secret material")
    if "REPLACE_WITH" in upper:
        _fail(f"{name} must not contain a REPLACE_WITH placeholder")
    return value


def _seat_name(value: object, name: str) -> str:
    text = _text(value, name)
    if _SEAT_NAME.fullmatch(text) is None:
        _fail(
            f"{name} must be a seat name such as 'primary_reviewer' "
            "(letters, digits, '.', '_', or '-')"
        )
    return text


def _token(value: object, name: str) -> str:
    text = _text(value, name)
    if _TOKEN.fullmatch(text) is None:
        _fail(
            f"{name} must be a single token without spaces or path separators"
        )
    return text


def _principal(value: object, name: str) -> str:
    text = _text(value, name)
    if _TOKEN.fullmatch(text) is None:
        _fail(
            f"{name} must be a single principal token without spaces or path "
            "separators"
        )
    return text


def _repo_name(value: object) -> str:
    text = _text(value, "repo")
    if _REPO_NAME.fullmatch(text) is None:
        _fail(
            "repo must be an 'owner/name' repository identifier, not an absolute "
            "path, traversal, URL, or path with extra segments"
        )
    return text


def _reject_unsafe_strings(value: object, label: str = "kit") -> None:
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


def _app_name(repo_name: str, role: str) -> str:
    return f"{repo_name.replace('/', '-')}-{role}"


def _app_placeholder_url(role: str, leaf: str) -> str:
    return f"https://pptforge-{role}.invalid/github/app/{leaf}"


def _https_url(value: object, name: str) -> str:
    text = _text(value, name)
    if not text.startswith("https://") or len(text) <= len("https://"):
        _fail(f"{name} must be an absolute https:// URL")
    if "*" in text:
        _fail(f"{name} must not contain a wildcard")
    return text


def build_app_manifests(repo: object) -> dict[str, dict[str, Any]]:
    """Build deterministic, unsigned, credential-free GitHub App manifests.

    The adjudicator manifest carries ``checks: write``, ``contents: read``, and
    ``pull_requests: read`` plus the ``pull_request`` event. The merger manifest
    carries ``contents: write`` and ``pull_requests: read`` and no
    ``checks: write``. ``metadata: read`` is the mandatory GitHub permission.
    Callback and webhook URLs are explicit ``.invalid`` placeholders that a
    human replaces at registration time; no App ID, installation ID, secret,
    private key, or wildcard permission is embedded.
    """

    repo_name = _repo_name(repo)
    manifests: dict[str, dict[str, Any]] = {}
    for role in APP_ROLES:
        manifests[role] = {
            "name": _app_name(repo_name, role),
            "url": f"https://github.com/{repo_name}",
            "hook_attributes": {
                "url": _app_placeholder_url(role, "webhook"),
                "active": False,
            },
            "redirect_url": _app_placeholder_url(role, "callback"),
            "public": False,
            "default_permissions": dict(APP_MANIFEST_PERMISSIONS[role]),
            "default_events": list(APP_MANIFEST_EVENTS[role]),
        }
    validate_app_manifests(manifests)
    return manifests


def _validate_app_manifest(value: object, role: str) -> None:
    if not isinstance(value, Mapping):
        _fail(f"{role} App manifest must be an object")
    _reject_unsafe_strings(value, f"{role} App manifest")
    credentials = sorted(set(value) & _APP_CREDENTIAL_FIELDS)
    if credentials:
        _fail(
            f"{role} App manifest must not embed App credentials: "
            + ", ".join(credentials)
        )
    unknown = sorted(set(value) - _APP_MANIFEST_FIELDS)
    if unknown:
        _fail(
            f"{role} App manifest has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    required = (
        "name",
        "url",
        "hook_attributes",
        "redirect_url",
        "public",
        "default_permissions",
        "default_events",
    )
    missing = [field for field in required if field not in value]
    if missing:
        _fail(
            f"{role} App manifest is missing fields: " + ", ".join(missing)
        )

    name = _text(value["name"], f"{role} App manifest.name")
    if not name.endswith("-" + role):
        _fail(f"{role} App manifest.name must end with -{role}")
    homepage = _https_url(value["url"], f"{role} App manifest.url")
    if not homepage.startswith("https://github.com/"):
        _fail(f"{role} App manifest.url must be the GitHub repository URL")
    _https_url(value["redirect_url"], f"{role} App manifest.redirect_url")

    hook = value["hook_attributes"]
    if not isinstance(hook, Mapping):
        _fail(f"{role} App manifest.hook_attributes must be an object")
    unknown = sorted(set(hook) - _APP_HOOK_FIELDS)
    if unknown:
        _fail(
            f"{role} App manifest.hook_attributes has unknown fields: "
            + ", ".join(map(str, unknown))
        )
    _https_url(hook.get("url"), f"{role} App manifest.hook_attributes.url")
    if hook.get("active") is not False:
        _fail(
            f"{role} App manifest.hook_attributes.active must be false until "
            "the deployment owns a webhook receiver"
        )

    if value["public"] is not False:
        _fail(f"{role} App manifest must set public false")

    permissions = value["default_permissions"]
    if not isinstance(permissions, Mapping) or not permissions:
        _fail(f"{role} App manifest.default_permissions must be an object")
    for key, access in permissions.items():
        if not isinstance(key, str) or "*" in key:
            _fail(f"{role} App manifest permissions must not use wildcards")
        if not isinstance(access, str) or "*" in access:
            _fail(f"{role} App manifest permissions must not use wildcards")
        if access not in _APP_PERMISSION_VALUES:
            _fail(
                f"{role} App manifest permission {key!r} must be read or write"
            )
    if dict(permissions) != APP_MANIFEST_PERMISSIONS[role]:
        allowed = ", ".join(
            f"{key}: {access}"
            for key, access in APP_MANIFEST_PERMISSIONS[role].items()
        )
        _fail(
            f"{role} App manifest permissions must be exactly {allowed}"
        )

    events = value["default_events"]
    if isinstance(events, (str, bytes, bytearray)) or not isinstance(
        events, Sequence
    ):
        _fail(f"{role} App manifest.default_events must be a sequence")
    normalized: list[str] = []
    for index, event in enumerate(events):
        if not isinstance(event, str) or not event:
            _fail(
                f"{role} App manifest.default_events[{index}] must be a "
                "non-empty event name"
            )
        if "*" in event:
            _fail(f"{role} App manifest.default_events must not use wildcards")
        if event in normalized:
            _fail(
                f"{role} App manifest.default_events must not repeat {event!r}"
            )
        normalized.append(event)
    if tuple(normalized) != APP_MANIFEST_EVENTS[role]:
        expected = ", ".join(APP_MANIFEST_EVENTS[role]) or "none"
        _fail(f"{role} App manifest.default_events must be: {expected}")


def validate_app_manifests(manifests: object) -> None:
    """Validate App manifest candidates and their identity separation.

    Both roles must be present with exact, least-privilege permission sets:
    the adjudicator writes checks but not contents, and the merger writes
    contents but not checks. Credentials, unknown fields, wildcards, and
    shared App names or identifiers are refused.
    """

    if not isinstance(manifests, Mapping):
        _fail("App manifests must be an object keyed by role")
    if set(manifests) != set(APP_ROLES):
        _fail("App manifests must define exactly the adjudicator and merger roles")
    for role in APP_ROLES:
        _validate_app_manifest(manifests[role], role)

    names = [manifests[role]["name"] for role in APP_ROLES]
    if len(set(names)) != len(names):
        _fail("adjudicator and merger App manifests must use distinct names")

    adjudicator = manifests["adjudicator"]["default_permissions"]
    merger = manifests["merger"]["default_permissions"]
    if adjudicator.get("checks") != "write":
        _fail("adjudicator App manifest must write checks")
    if adjudicator.get("contents") == "write":
        _fail("adjudicator App manifest must not write contents")
    if merger.get("contents") != "write":
        _fail("merger App manifest must write contents")
    if merger.get("checks") == "write":
        _fail("merger App manifest must not write checks")


def _reviewer_entries(reviewers: object) -> list[tuple[str, Mapping[str, Any]]]:
    entries: list[tuple[str, Mapping[str, Any]]] = []
    if isinstance(reviewers, Mapping):
        if not reviewers:
            _fail("reviewers must not be empty")
        for name, raw in reviewers.items():
            label = _text(name, "reviewer name")
            if not isinstance(raw, Mapping):
                _fail(f"reviewer {label} must be an object")
            spec = dict(raw)
            spec.setdefault("seat", label)
            entries.append((f"reviewer {label}", spec))
    elif isinstance(reviewers, (str, bytes, bytearray)) or not isinstance(
        reviewers, Sequence
    ):
        _fail("reviewers must be a sequence of three specs or an object of name -> spec")
    else:
        entries = [
            (f"reviewers[{index}]", raw)
            for index, raw in enumerate(reviewers)
        ]

    if len(entries) != 3:
        _fail(f"exactly three reviewer specs are required; got {len(entries)}")

    bindings: list[dict[str, str]] = []
    for label, raw in entries:
        if not isinstance(raw, Mapping):
            _fail(f"{label} must be an object")
        _reject_unsafe_strings(raw, label)
        unknown = sorted(set(raw) - set(REVIEWER_FIELDS))
        if unknown:
            _fail(f"{label} has unknown fields: {', '.join(map(str, unknown))}")
        missing = [field for field in REVIEWER_FIELDS if field not in raw]
        if missing:
            _fail(f"{label} is missing required fields: {', '.join(missing)}")
        binding: dict[str, str] = {}
        for field in REVIEWER_FIELDS:
            if field == "seat":
                binding[field] = _seat_name(raw[field], f"{label}.seat")
            elif field == "key_id":
                binding[field] = _token(raw[field], f"{label}.key_id")
            else:
                binding[field] = _text(raw[field], f"{label}.{field}")
        if binding["seat"] in _RESERVED_SEATS:
            _fail(f"{label}.seat must not use the reserved seat {binding['seat']!r}")
        bindings.append(binding)

    _check_reviewer_independence(bindings)
    bindings.sort(key=lambda item: (item["seat"], item["principal"]))
    return [(item["seat"], item) for item in bindings]


def _check_reviewer_independence(bindings: Sequence[Mapping[str, str]]) -> None:
    for field in ("seat", "principal", "key_id"):
        values = [binding[field] for binding in bindings]
        if len(set(values)) != len(values):
            _fail(f"reviewer {field} values must be distinct across all three seats")
    for field in _INDEPENDENCE_FIELDS:
        values = [binding[field] for binding in bindings]
        if len(set(values)) != len(values):
            _fail(
                f"reviewer {field} values must be distinct across all three seats"
            )


def _resolve_principal(
    explicit: object,
    grant: object,
    field: str,
    default: str,
    root_value: object,
) -> str:
    if explicit is not None:
        return _principal(explicit, field)
    if isinstance(grant, Mapping) and grant.get(field) is not None:
        return _principal(grant[field], field)
    if field == "root_principal" and isinstance(root_value, str):
        if _PRINCIPAL.fullmatch(root_value) is not None:
            return _principal(root_value, field)
    return default


def _binding_seats(bindings: Sequence[Mapping[str, str]]) -> list[str]:
    return [binding["seat"] for binding in bindings]


def _grant_document(
    bindings: Sequence[Mapping[str, str]],
    grant: object,
) -> dict[str, Any]:
    if not isinstance(grant, Mapping):
        _fail("grant must be an object")
    document = dict(grant)
    if document.get("schema") == STANDING_GRANT_SCHEMA:
        _call(validate_standing_grant_candidate, document)
        return document
    if "schema" in document:
        _fail(f"grant schema must be {STANDING_GRANT_SCHEMA}")

    _reject_unsafe_strings(document, "grant")
    unknown = sorted(set(document) - _GRANT_INPUT_FIELDS)
    if unknown:
        _fail(f"grant has unknown fields: {', '.join(map(str, unknown))}")
    missing = [
        field
        for field in ("grant_id", "valid_from", "valid_until", "scopes")
        if field not in document
    ]
    if missing:
        _fail(f"grant is missing required fields: {', '.join(missing)}")

    reviewer_seats = set(_binding_seats(bindings))
    if document.get("required_seats") is None:
        required_seats = sorted(reviewer_seats)
    else:
        required_seats = _seat_list(
            document["required_seats"], "grant.required_seats"
        )
        unknown_seats = sorted(set(required_seats) - reviewer_seats)
        if unknown_seats:
            _fail(
                "grant.required_seats names seats absent from the reviewers: "
                + ", ".join(unknown_seats)
            )

    forbidden_paths = document.get("forbidden_paths", _DEFAULT_FORBIDDEN_PATHS)
    if forbidden_paths is None:
        forbidden_paths = _DEFAULT_FORBIDDEN_PATHS

    built = _call(
        build_standing_grant_candidate,
        grant_id=document["grant_id"],
        scopes=copy.deepcopy(document["scopes"]),
        valid_from=document["valid_from"],
        valid_until=document["valid_until"],
        required_seats=required_seats,
        forbidden_paths=copy.deepcopy(forbidden_paths),
    )
    return built


def _seat_list(value: object, name: str) -> list[str]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        _fail(f"{name} must be a sequence of seat names")
    seats: list[str] = []
    for index, item in enumerate(value):
        seat = _seat_name(item, f"{name}[{index}]")
        if seat in seats:
            _fail(f"{name} must not contain duplicate seat {seat!r}")
        seats.append(seat)
    return seats


def _verification_document(verification: object) -> dict[str, Any]:
    document = _call(build_verification_provider, verification)
    if document.get("provider") != "base-ref":
        _fail("PPTForge final-state kit requires the base-ref verification provider")
    if document.get("hidden_suite") != "disabled":
        _fail("PPTForge final-state kit requires hidden_suite disabled")
    return document


def _authority_document(
    bindings: Sequence[Mapping[str, str]],
    root_principal: str,
    author_principal: str,
) -> dict[str, Any]:
    seats: dict[str, Any] = {
        "author": {
            "principals": [author_principal],
            "write": ["branch"],
        }
    }
    for binding in bindings:
        seats[binding["seat"]] = {
            "principals": [binding["principal"]],
            "write": ["attestation"],
        }
    seats["root"] = {
        "principals": [root_principal],
        "write": ["c0", "revoke", "freeze", "policy"],
    }
    return {
        "schema": AUTHORITY_SCHEMA,
        "autonomy": {
            "current_mode": "final-state-r3",
            "target": "L5-agent-native",
            "current_risk_ceiling": "R3",
            "target_risk_ceiling": "R3",
            "human_per_change": (
                "none for R0-R2 with a valid verdict; C0 requires the root principal"
            ),
        },
        "risk": {
            "classes": {
                "R0": {
                    "description": "docs-only and provenance-bearing dependency changes",
                    "auto_merge": True,
                },
                "R1": {
                    "description": "tests-only changes",
                    "auto_merge": True,
                },
                "R2": {
                    "description": "ordinary source changes",
                    "auto_merge": True,
                },
                "R3": {
                    "description": (
                        "release, deploy, infrastructure, and other high-risk changes"
                    ),
                    "auto_merge": True,
                },
                "C0": {
                    "description": (
                        "constitutional changes to gate, policy, root, agent "
                        "permissions, or keys"
                    ),
                    "auto_merge": False,
                    "requires_root": True,
                },
            }
        },
        "seats": seats,
        "constraints": {
            "author_may_not_review": True,
            "author_may_not_merge": True,
            "fixer_may_not_review_own_fix": True,
            "independent_review": {
                "require_distinct_vendor": True,
                "require_distinct_model_family": True,
                "require_distinct_framework": True,
                "require_distinct_context": True,
            },
        },
    }


def build_kit(
    root: object,
    repo: object,
    reviewers: object,
    grant: object,
    verification: object = None,
    *,
    root_principal: object = None,
    author_principal: object = None,
) -> dict[str, Any]:
    """Build a deterministic unsigned PPTForge final-state candidate kit.

    ``root`` is the caller checkout that later preview/write calls operate on;
    it is not embedded in any document (a principal-like string is also
    accepted as the root principal for convenience). ``reviewers`` is exactly three complete
    binding specs; each seat, principal, key id, vendor, model family,
    framework, and context must be distinct across the three seats. ``grant`` is
    either a standing-grant candidate or the inputs used to build one. The
    verification provider is always ``base-ref`` with the hidden suite disabled.
    The kit also carries credential-free adjudicator and merger App manifest
    candidates with placeholder callback/webhook URLs. ``root_principal`` and
    ``author_principal`` are optional authority inputs; the grant may carry the
    same fields. No private key is read or emitted.
    """

    repo_name = _repo_name(repo)
    root_principal_value = _resolve_principal(
        root_principal, grant, "root_principal", _DEFAULT_ROOT_PRINCIPAL, root
    )
    author_principal_value = _resolve_principal(
        author_principal, grant, "author_principal", _DEFAULT_AUTHOR_PRINCIPAL, root
    )
    named_bindings = _reviewer_entries(reviewers)
    bindings = [binding for _seat, binding in named_bindings]

    registry = _call(build_seat_registry_candidate, bindings)
    allowed_seats = _binding_seats(registry["bindings"])
    policy = _call(build_review_policy, allowed_seats)
    standing_grant = _grant_document(registry["bindings"], grant)
    verification_document = _verification_document(verification)
    authority = _authority_document(
        registry["bindings"], root_principal_value, author_principal_value
    )
    app_manifests = build_app_manifests(repo_name)
    kit: dict[str, Any] = {
        "schema": KIT_SCHEMA,
        "repo": repo_name,
        "status": "unsigned-candidate",
        "unsigned": True,
        "private_keys": False,
        "authority": authority,
        "review_policy": policy,
        "seat_registry": registry,
        "standing_grant": standing_grant,
        "verification": verification_document,
        "app_manifests": app_manifests,
    }
    validate_kit(kit)
    return kit


_TOP_LEVEL_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "status",
        "unsigned",
        "private_keys",
        "authority",
        "review_policy",
        "seat_registry",
        "standing_grant",
        "verification",
        "app_manifests",
    }
)
_AUTHORITY_FIELDS = frozenset({"schema", "autonomy", "risk", "seats", "constraints"})
_AUTONOMY_FIELDS = frozenset(
    {
        "current_mode",
        "target",
        "current_risk_ceiling",
        "target_risk_ceiling",
        "human_per_change",
    }
)
_RISK_FIELDS = frozenset({"classes"})
_RISK_CLASS_FIELDS = frozenset({"description", "auto_merge", "requires_root"})
_SEAT_ENTRY_FIELDS = frozenset({"principals", "write"})
_CONSTRAINT_FIELDS = frozenset(
    {
        "author_may_not_review",
        "author_may_not_merge",
        "fixer_may_not_review_own_fix",
        "independent_review",
    }
)
_INDEPENDENCE_FIELDS_SET = frozenset(
    {
        "require_distinct_vendor",
        "require_distinct_model_family",
        "require_distinct_framework",
        "require_distinct_context",
    }
)


def _mapping(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail(f"{name} must be an object")
    return value


def _reject_unknown_fields(
    value: Mapping[str, Any], allowed: frozenset[str], name: str
) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        _fail(f"{name} has unknown fields: {', '.join(map(str, unknown))}")


def _validate_authority(
    authority: Mapping[str, Any], bindings: Sequence[Mapping[str, Any]]
) -> None:
    _reject_unknown_fields(authority, _AUTHORITY_FIELDS, "authority")
    if authority.get("schema") != AUTHORITY_SCHEMA:
        _fail(f"authority schema must be {AUTHORITY_SCHEMA}")

    autonomy = _mapping(authority.get("autonomy"), "authority.autonomy")
    _reject_unknown_fields(autonomy, _AUTONOMY_FIELDS, "authority.autonomy")
    for field in ("current_risk_ceiling", "target_risk_ceiling"):
        if autonomy.get(field) != "R3":
            _fail(f"authority.autonomy.{field} must be R3")

    risk = _mapping(authority.get("risk"), "authority.risk")
    _reject_unknown_fields(risk, _RISK_FIELDS, "authority.risk")
    classes = _mapping(risk.get("classes"), "authority.risk.classes")
    _reject_unknown_fields(
        classes, frozenset({"R0", "R1", "R2", "R3", "C0"}), "authority.risk.classes"
    )
    for name in ("R0", "R1", "R2", "R3", "C0"):
        if name not in classes:
            _fail(f"authority.risk.classes must define {name}")
        _reject_unknown_fields(
            _mapping(classes[name], f"authority.risk.classes.{name}"),
            _RISK_CLASS_FIELDS,
            f"authority.risk.classes.{name}",
        )
    c0 = _mapping(classes["C0"], "authority.risk.classes.C0")
    if c0.get("auto_merge") is not False or c0.get("requires_root") is not True:
        _fail("authority C0 must require root and must not auto-merge")

    seats = _mapping(authority.get("seats"), "authority.seats")
    for binding in bindings:
        seat = binding["seat"]
        entry = _mapping(seats.get(seat), f"authority.seats.{seat}")
        _reject_unknown_fields(entry, _SEAT_ENTRY_FIELDS, f"authority.seats.{seat}")
        if entry.get("principals") != [binding["principal"]]:
            _fail(
                f"authority.seats.{seat} principals must match the seat registry"
            )
    root = _mapping(seats.get("root"), "authority.seats.root")
    _reject_unknown_fields(root, _SEAT_ENTRY_FIELDS, "authority.seats.root")
    raw_root = root.get("principals")
    if (
        isinstance(raw_root, (str, bytes, bytearray))
        or not isinstance(raw_root, Sequence)
        or len(raw_root) != 1
    ):
        _fail("authority.seats.root must name exactly one root principal")
    _principal(raw_root[0], "authority.seats.root.principals[0]")

    constraints = _mapping(authority.get("constraints"), "authority.constraints")
    _reject_unknown_fields(
        constraints, _CONSTRAINT_FIELDS, "authority.constraints"
    )
    for name in ("author_may_not_review", "author_may_not_merge"):
        if constraints.get(name) is not True:
            _fail(f"authority.constraints.{name} must be true")
    independence = _mapping(
        constraints.get("independent_review"),
        "authority.constraints.independent_review",
    )
    _reject_unknown_fields(
        independence,
        _INDEPENDENCE_FIELDS_SET,
        "authority.constraints.independent_review",
    )
    for name in (
        "require_distinct_vendor",
        "require_distinct_model_family",
        "require_distinct_framework",
        "require_distinct_context",
    ):
        if independence.get(name) is not True:
            _fail(f"authority.constraints.independent_review.{name} must be true")


def _validate_reviewer_set(bindings: Sequence[Mapping[str, Any]]) -> None:
    if len(bindings) != 3:
        _fail("PPTForge final-state kit requires exactly three reviewer seats")
    normalized: list[dict[str, str]] = []
    for index, binding in enumerate(bindings):
        missing = [field for field in REVIEWER_FIELDS if field not in binding]
        if missing:
            _fail(
                f"kit.seat_registry.bindings[{index}] is missing fields: "
                + ", ".join(missing)
            )
        normalized.append(
            {
                field: _text(
                    binding[field], f"kit.seat_registry.bindings[{index}].{field}"
                )
                for field in REVIEWER_FIELDS
            }
        )
    _check_reviewer_independence(normalized)


def validate_kit(kit: object) -> None:
    """Validate a PPTForge final-state candidate kit and its coherence.

    The review policy must keep R3 at 2-of-3 or stronger and C0 at 3-of-3 with
    root; the three reviewer seats, principals, key ids, vendors, model
    families, frameworks, and contexts must be distinct; the grant must not
    name registry-absent seats, expire, or cover C0/protected paths; the
    verification provider must be ``base-ref`` with the hidden suite disabled;
    and no document may contain a placeholder, secret, or private key.
    """

    if not isinstance(kit, Mapping):
        _fail("kit must be an object")
    unknown = sorted(set(kit) - _TOP_LEVEL_FIELDS)
    if unknown:
        _fail(f"kit has unknown fields: {', '.join(map(str, unknown))}")
    missing = sorted(_TOP_LEVEL_FIELDS - set(kit))
    if missing:
        _fail(f"kit is missing fields: {', '.join(missing)}")
    if kit.get("schema") != KIT_SCHEMA:
        _fail(f"kit schema must be {KIT_SCHEMA}")
    if kit.get("status") != "unsigned-candidate":
        _fail("kit status must be 'unsigned-candidate'")
    if kit.get("unsigned") is not True:
        _fail("kit must be marked unsigned")
    if kit.get("private_keys") is not False:
        _fail("kit must be marked as containing no private keys")

    repo_name = _repo_name(kit["repo"])
    authority = _mapping(kit["authority"], "kit.authority")
    policy = _mapping(kit["review_policy"], "kit.review_policy")
    registry = _mapping(kit["seat_registry"], "kit.seat_registry")
    grant = _mapping(kit["standing_grant"], "kit.standing_grant")
    verification = _mapping(kit["verification"], "kit.verification")
    app_manifests = kit["app_manifests"]

    bindings = registry.get("bindings")
    if isinstance(bindings, (str, bytes, bytearray)) or not isinstance(
        bindings, Sequence
    ):
        _fail("kit.seat_registry.bindings must be a sequence")
    for index, binding in enumerate(bindings):
        if not isinstance(binding, Mapping):
            _fail(f"kit.seat_registry.bindings[{index}] must be an object")
    _validate_reviewer_set(bindings)
    _validate_authority(authority, bindings)

    if verification.get("provider") != "base-ref":
        _fail("kit verification provider must be base-ref")
    if verification.get("hidden_suite") != "disabled":
        _fail("kit verification hidden_suite must be disabled")
    validate_app_manifests(app_manifests)

    _call(
        validate_r3_kit,
        {
            "schema": "change-harness/r3-root-kit/v0.1",
            "repo": repo_name,
            "status": "unsigned-candidate",
            "unsigned": True,
            "private_keys": False,
            "review_policy": policy,
            "seat_registry": registry,
            "standing_grant": grant,
            "verification": verification,
        },
    )
    _reject_unsafe_strings(kit)


def _readiness_report(kit: Mapping[str, Any]) -> dict[str, Any]:
    bindings = kit["seat_registry"]["bindings"]
    root_principals = kit["authority"]["seats"]["root"]["principals"]
    root_principal = root_principals[0]
    reviewer_keys = [binding["key_id"] for binding in bindings]
    checks = [
        {
            "id": "reviewer-seats",
            "status": "pass",
            "detail": "exactly three reviewer seats are bound",
        },
        {
            "id": "reviewer-keys",
            "status": "pass",
            "detail": (
                "three distinct reviewer public key ids are present: "
                + ", ".join(reviewer_keys)
            ),
        },
        {
            "id": "root-principal",
            "status": (
                "pass"
                if root_principal != _DEFAULT_ROOT_PRINCIPAL
                else "pending"
            ),
            "detail": (
                f"root principal is {root_principal}"
                if root_principal != _DEFAULT_ROOT_PRINCIPAL
                else "root principal is still the default placeholder"
            ),
        },
        {
            "id": "registry-signature",
            "status": "pending",
            "detail": (
                "the seat registry candidate is unsigned; offline root "
                "signing and the C0/root path are external actions"
            ),
        },
        {
            "id": "app-registration",
            "status": "pending",
            "detail": (
                "the adjudicator and merger App manifests are registration "
                "candidates; App ids and installation ids are still external"
            ),
        },
        {
            "id": "activation-readiness",
            "status": "pending",
            "detail": (
                "scripts/ops/pptforge_activate.py must refuse activation until the "
                "signed registry, three reviewer keys, distinct App and "
                "installation ids, required checks, auto-merge, and "
                "break-glass are provided"
            ),
        },
    ]
    actions = [
        {
            "id": "root-sign-registry",
            "action": (
                "Root reviews the roster and public keys, then signs the "
                "seat registry candidate offline and publishes it through "
                "the C0/root path."
            ),
            "evidence": (
                "Signed registry digest, signature key id, and cosign "
                "verification output against the root public key."
            ),
        },
        {
            "id": "install-apps",
            "action": (
                "Create and install the adjudicator and merger Apps, then "
                "record both App ids and installation ids for the activation "
                "plan."
            ),
            "evidence": (
                "App settings pages, installation URLs with ids, and "
                "permission tables for both Apps."
            ),
        },
        {
            "id": "promote-candidates",
            "action": (
                "Review and promote the signed registry and candidate "
                "documents; do not rename a candidate into a live path "
                "without the root and ruleset evidence."
            ),
            "evidence": (
                "The reviewed C0/root change, signed artifacts, and the "
                "activation readiness report."
            ),
        },
    ]
    checklist = [
        f"[ ] {item['id']}: {item['action']} Evidence: {item['evidence']}"
        for item in actions
    ]
    return {
        "schema": READINESS_SCHEMA,
        "repo": kit["repo"],
        "status": (
            "ready-for-signing"
            if root_principal != _DEFAULT_ROOT_PRINCIPAL
            else "pending-root"
        ),
        "live_writes": False,
        "checks": checks,
        "external_actions": actions,
        "checklist": checklist,
    }


def _json_text(document: object) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def _kit_value(kit: Mapping[str, Any], key: str) -> Any:
    if key.startswith("app_manifests."):
        return kit["app_manifests"][key.split(".", 1)[1]]
    return kit[key]


def build_readiness(kit: object) -> dict[str, Any]:
    """Return the pending external root-signing and App-installation readiness."""

    validate_kit(kit)
    if not isinstance(kit, Mapping):
        _fail("kit must be an object")
    return copy.deepcopy(_readiness_report(kit))


def _rendered_files(kit: Mapping[str, Any]) -> list[tuple[str, str]]:
    return [
        (relative, _json_text(_kit_value(kit, key)))
        for key, relative in KIT_FILES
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


def preview_kit(root: object, kit: object) -> dict[str, Any]:
    """Describe the five candidate files without touching the filesystem.

    The report uses only root-relative ``root/...`` paths. ``writes`` maps each
    candidate path to the exact JSON text, ``files`` carries per-file digests
    and byte counts, and ``digest`` is the combined SHA-256 digest.
    """

    del root
    validate_kit(kit)
    if not isinstance(kit, Mapping):
        _fail("kit must be an object")
    entries = _rendered_files(kit)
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
        "schema": PLAN_SCHEMA,
        "mode": "preview",
        "dry_run": True,
        "candidate_only": True,
        "repo": kit["repo"],
        "files": files,
        "writes": writes,
        "digests": digests,
        "digest": "sha256:" + digest_hex,
        "sha256": digest_hex,
        "unsigned": True,
        "private_keys": False,
        "readiness": _readiness_report(kit),
    }


def _caller_root(root: object) -> Path:
    try:
        path = Path(root)  # type: ignore[arg-type]
    except TypeError:
        _fail("caller root must be a path")
    if path.is_symlink():
        _fail("caller root must not be a symlink")
    if not path.exists():
        _fail("caller root must be an existing directory")
    if not path.is_dir():
        _fail("caller root must be an existing directory")
    return path.resolve()


def _safe_targets(
    root: Path, entries: Sequence[tuple[str, str]], force: bool
) -> list[tuple[Path, str]]:
    plans: list[tuple[Path, str]] = []
    for relative, text in entries:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            _fail(f"refusing unsafe kit path: {relative}")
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


def write_kit(
    root: object,
    kit: object,
    *,
    confirm: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Write exactly the five candidate ``root/`` files after full preflight.

    Nothing is written unless ``confirm=True``. Only ``*.candidate.json`` names
    are targeted, so live root documents are never replaced. Existing non-empty
    candidate files are refused unless ``force=True``; symlinks, non-file
    targets, absolute or traversal paths, and targets resolving outside the
    caller root are always refused. The written documents remain unsigned.
    """

    if confirm is not True:
        _fail("write_kit requires confirm=True; no files were written")
    if not isinstance(force, bool):
        _fail("force must be a boolean")
    validate_kit(kit)
    if not isinstance(kit, Mapping):
        _fail("kit must be an object")
    root_path = _caller_root(root)
    entries = _rendered_files(kit)
    plans = _safe_targets(root_path, entries, force)
    _atomic_write(plans)
    written = [relative for relative, _ in entries]
    digest_hex = _combined_digest(entries)
    return {
        "schema": WRITE_SCHEMA,
        "mode": "write",
        "dry_run": False,
        "candidate_only": True,
        "repo": kit["repo"],
        "written": written,
        "files": written,
        "digests": {
            relative: "sha256:" + _sha256_hex(text) for relative, text in entries
        },
        "digest": "sha256:" + digest_hex,
        "sha256": digest_hex,
        "unsigned": True,
        "private_keys": False,
        "readiness": _readiness_report(kit),
    }


preview = preview_kit
write = write_kit
plan = preview_kit


def _load_json(path: object, label: str) -> Any:
    try:
        target = Path(path)  # type: ignore[arg-type]
    except TypeError:
        raise PPTForgeKitError(f"{label} document path must be a path") from None
    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise PPTForgeKitError(
            f"cannot read {label} document {target.name}: {exc.strerror or exc}"
        ) from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise PPTForgeKitError(
            f"{label} document {target.name} is not valid JSON: {exc.msg}"
        ) from exc


def _plan_document(value: object) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        _fail("plan document must be a JSON object")
    unknown = sorted(set(value) - _PLAN_FIELDS)
    if unknown:
        _fail(f"plan document has unknown fields: {', '.join(map(str, unknown))}")
    _reject_unsafe_strings(value, "plan document")
    return value


def _cli_inputs(args: argparse.Namespace) -> dict[str, Any]:
    plan_document: Mapping[str, Any] = {}
    if isinstance(args.plan, str):
        plan_document = _plan_document(_load_json(args.plan, "plan"))

    repo = args.repo if args.repo is not None else plan_document.get("repo")
    reviewers = plan_document.get("reviewers")
    grant = plan_document.get("grant")
    verification = plan_document.get("verification")

    if args.reviewers is not None:
        reviewers = _load_json(args.reviewers, "reviewers")
    if args.grant is not None:
        grant = _load_json(args.grant, "grant")
    if args.verification is not None:
        verification = _load_json(args.verification, "verification")

    root_principal = (
        args.root_principal
        if args.root_principal is not None
        else plan_document.get("root_principal")
    )
    author_principal = (
        args.author_principal
        if args.author_principal is not None
        else plan_document.get("author_principal")
    )

    if repo is None:
        _fail("--repo is required (or 'repo' in the plan document)")
    if reviewers is None:
        _fail("reviewers are required (--reviewers or 'reviewers' in the plan)")
    if grant is None:
        _fail("grant is required (--grant or 'grant' in the plan)")

    return {
        "root": args.root,
        "repo": repo,
        "reviewers": reviewers,
        "grant": grant,
        "verification": verification,
        "root_principal": root_principal,
        "author_principal": author_principal,
    }


def _human_plan(document: Mapping[str, Any]) -> str:
    lines = [
        "PPTForge final-state kit (dry run; nothing written)",
        f"repo: {document.get('repo')}",
        "candidate files:",
    ]
    for item in document.get("files", []):
        lines.append(
            f"  {item['path']}  {item['digest']}  {item['bytes']} bytes"
        )
    lines.append(f"kit digest: {document.get('digest')}")
    lines.append("pass --write to write these candidate files")
    return "\n".join(lines)


def _human_write(document: Mapping[str, Any]) -> str:
    lines = [
        "PPTForge final-state kit written (unsigned candidates only)",
        f"repo: {document.get('repo')}",
        "written files:",
    ]
    for relative in document.get("written", []):
        lines.append(f"  {relative}")
    lines.append(f"kit digest: {document.get('digest')}")
    lines.append("root review and offline signing remain required")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pptforge-kit",
        description=(
            "Build, preview, or write the unsigned PPTForge final-state candidate "
            "root kit. The default is a dry run; nothing is written without --write."
        ),
    )
    parser.add_argument(
        "--root",
        default=".",
        help="target checkout whose root/ directory receives candidates (default: .)",
    )
    parser.add_argument("--repo", help="repository identifier, owner/name")
    parser.add_argument(
        "--plan",
        nargs="?",
        const=True,
        default=False,
        metavar="FILE",
        help=(
            "dry-run mode; optionally load repo/reviewers/grant/verification "
            "from one JSON plan document"
        ),
    )
    parser.add_argument("--reviewers", metavar="FILE", help="reviewer specs JSON")
    parser.add_argument("--grant", metavar="FILE", help="standing-grant inputs JSON")
    parser.add_argument(
        "--verification", metavar="FILE", help="verification-provider inputs JSON"
    )
    parser.add_argument("--root-principal", help="authority root principal")
    parser.add_argument("--author-principal", help="authority author principal")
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
    if args.plan is False and not args.write:
        args.plan = True

    try:
        inputs = _cli_inputs(args)
        kit = build_kit(
            inputs["root"],
            inputs["repo"],
            inputs["reviewers"],
            inputs["grant"],
            inputs["verification"],
            root_principal=inputs["root_principal"],
            author_principal=inputs["author_principal"],
        )
        if args.write:
            document = write_kit(
                inputs["root"], kit, confirm=True, force=args.force
            )
        else:
            document = preview_kit(inputs["root"], kit)
    except PPTForgeKitError as exc:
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
        print(_human_plan(document))
    return 0


__all__ = [
    "APP_MANIFEST_EVENTS",
    "APP_MANIFEST_FILES",
    "APP_MANIFEST_PERMISSIONS",
    "APP_ROLES",
    "AUTHORITY_FILE",
    "AUTHORITY_SCHEMA",
    "KIT_FILES",
    "KIT_SCHEMA",
    "PLAN_SCHEMA",
    "PPTForgeKitError",
    "KitError",
    "READINESS_SCHEMA",
    "WRITE_SCHEMA",
    "build_app_manifests",
    "build_kit",
    "build_readiness",
    "main",
    "plan",
    "preview",
    "preview_kit",
    "validate_app_manifests",
    "validate_kit",
    "write",
    "write_kit",
]


if __name__ == "__main__":
    raise SystemExit(main())
