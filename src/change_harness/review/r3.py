"""Offline R3 readiness preflight.

R3 is not a flag a consumer can set and trust.  It requires a root-signed
three-seat registry, a 2-of-3 review policy, a standing grant,
verification/merge-queue controls and live evidence.  This module only inspects
local artifacts and reports blockers; it never reads private keys, never calls
GitHub, and never claims R3 is live.

Verification provider
---------------------
``root/verification.json`` (schema
``change-harness/verification-provider/v0.1``) selects the test provider:

* ``base-ref`` is the default: the host CI runs the tests on the base ref.  A
  non-trivial ``command`` and an existing repo-relative ``workflow`` under
  ``.github/workflows/`` are required, and ``hidden_suite`` must be ``enabled``
  or ``disabled``.  ``disabled`` makes the hidden binding optional (the check
  reports ``skip`` when absent); ``enabled`` requires the hidden binding and
  pinned evidence.
* ``hidden-tests`` keeps the strict behavior: a valid
  ``root/hidden-tests.json`` binding and pinned ``hidden-evidence.json`` results
  are required.

A present provider document is validated by the blocking ``verification``
check.  When the document is absent this module keeps the legacy behavior for
backward compatibility: no ``verification`` check is emitted and a hidden-test
binding remains required.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping

from .. import protection
from ..custody import registry
from ..hosts import consumer_config
from ..root import grants
from ..verification import hidden_evidence, hidden_tests
from . import review_policy

SCHEMA = "change-harness/r3-readiness/v0.1"
HIDDEN_SCHEMA = hidden_tests.SCHEMA
HIDDEN_EVIDENCE_FILE = "hidden-evidence.json"
VERIFICATION_SCHEMA = "change-harness/verification-provider/v0.1"
VERIFICATION_FILE = "verification.json"
VERIFICATION_PROVIDERS = ("base-ref", "hidden-tests")
_HIDDEN_SUITE_VALUES = ("enabled", "disabled")
_TRIVIAL_COMMANDS = frozenset({"true", "false", ":", "exit 0"})
_EVIDENCE_BINDING_KEYS = (
    "binding",
    "binding_path",
    "binding_file",
    "binding_document",
    "hidden_tests",
    "hidden_tests_path",
)
_EVIDENCE_RESULTS_KEYS = (
    "results",
    "results_path",
    "results_file",
    "results_document",
    "evidence",
    "evidence_path",
    "hidden_evidence",
    "hidden_evidence_path",
)
_EVIDENCE_PIN_KEYS = (
    "pinned_digest",
    "pinned-digest",
    "pinned_binding_digest",
    "binding_digest",
    "pinned",
    "pin",
    "digest",
)
_EVIDENCE_RUNNER_KEYS = (
    "ids",
    "succeeded",
    "skipped",
    "failures",
    "errors",
    "deleted",
)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _check(
    identifier: str,
    status: str,
    detail: str,
    fix: str = "",
) -> dict[str, str]:
    return {"id": identifier, "status": status, "detail": detail, "fix": fix}


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def _has_placeholders(value: Any) -> bool:
    if isinstance(value, str):
        return "REPLACE_WITH" in value
    if isinstance(value, list):
        return any(_has_placeholders(item) for item in value)
    if isinstance(value, dict):
        return any(_has_placeholders(item) for item in value.values())
    return False


def _workflow_texts(root: Path) -> list[tuple[str, str]]:
    directory = root / ".github" / "workflows"
    if not directory.is_dir():
        return []
    texts = []
    for path in sorted(directory.glob("*.y*ml")):
        try:
            texts.append((path.name, path.read_text(encoding="utf-8-sig")))
        except OSError:
            continue
    return texts


def _nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def _grant_window_error(
    grants: Mapping[str, Any], *, bundle_present: bool = False
) -> str | None:
    if not grants.get("signature") and not bundle_present:
        return "signature or detached signature bundle is missing"
    raw_end = grants.get("valid_until")
    if not isinstance(raw_end, str) or not raw_end.strip():
        return "valid_until is missing"
    raw_start = grants.get("valid_from", "1970-01-01T00:00:00Z")
    if not isinstance(raw_start, str) or not raw_start.strip():
        return "valid_from is invalid"
    try:
        start = datetime.fromisoformat(raw_start.replace("Z", "+00:00"))
        end = datetime.fromisoformat(raw_end.replace("Z", "+00:00"))
    except ValueError:
        return "grant validity timestamps are not valid RFC3339 values"
    for value, label in ((start, "valid_from"), (end, "valid_until")):
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            return f"{label} must be UTC"
    if end <= start:
        return "valid_until must be later than valid_from"
    now = datetime.now(UTC)
    if now >= end:
        return "grant is expired"
    if now < start:
        return "grant is not valid yet"
    return None


def _grant_structure_error(document: Mapping[str, Any]) -> str | None:
    required = document.get("required_seats")
    if not isinstance(required, list) or not required:
        return "required_seats is missing or empty"
    if not all(isinstance(seat, str) and seat.strip() for seat in required):
        return "required_seats contains an invalid seat"
    scopes = document.get("scopes")
    if not isinstance(scopes, list) or not scopes:
        return "scopes is missing or empty"
    for index, scope in enumerate(scopes):
        if not isinstance(scope, dict):
            return f"scopes[{index}] is not an object"
        paths = scope.get("paths")
        if not isinstance(paths, list) or not paths:
            return f"scopes[{index}].paths is missing or empty"
        for path in paths:
            if not isinstance(path, str) or not path.strip():
                return f"scopes[{index}].paths contains an invalid path"
            normalized = path.replace("\\", "/")
            if normalized.startswith("/") or normalized.startswith("../") or "/../" in normalized:
                return f"scopes[{index}].paths contains an unsafe path"
            if grants.hard_protected_reason(normalized) is not None:
                return f"scopes[{index}] names a C0-protected path"
            if not normalized:
                return f"scopes[{index}].paths contains an empty path"
        scope_seats = scope.get("required_seats", required)
        if not isinstance(scope_seats, list) or not scope_seats:
            return f"scopes[{index}].required_seats is missing or empty"
        risk = scope.get("risk")
        if isinstance(risk, str) and risk.upper() in {"C0", "C0-CRITICAL"}:
            return f"scopes[{index}] cannot delegate {risk}"
        if isinstance(risk, str) and risk.upper() == "C0-SCOPED":
            if len(set(scope_seats)) < 2:
                return f"scopes[{index}] C0-scoped grant requires two distinct seats"
    forbidden = document.get("forbidden_paths", [])
    if not isinstance(forbidden, list):
        return "forbidden_paths must be a list"
    for path in forbidden:
        if not isinstance(path, str) or not path.strip():
            return "forbidden_paths contains an invalid path"
        normalized = path.replace("\\", "/")
        if normalized.startswith("/") or normalized.startswith("../") or "/../" in normalized:
            return "forbidden_paths contains an unsafe path"
    return None


def _hidden_tests(root: Path) -> dict[str, Any] | None:
    document = _read_json(root / "root" / "hidden-tests.json")
    if document is None:
        return None
    if hidden_tests.validate_binding(document):
        return None
    return document


def _command_error(value: object) -> str | None:
    """Reject empty or trivial base-ref commands without echoing the value."""

    if not isinstance(value, str) or not value.strip():
        return "base-ref provider requires a non-empty command"
    normalized = " ".join(value.split()).lower()
    if normalized in _TRIVIAL_COMMANDS:
        return (
            "base-ref provider command must run a test suite, "
            "not true/false/:/exit 0"
        )
    return None


def _workflow_error(root: Path, value: object) -> str | None:
    """Require an existing workflow file inside the inspected repository."""

    if not isinstance(value, str) or not value.strip():
        return "base-ref provider requires a non-empty workflow"
    text = value.strip()
    parts = text.replace("\\", "/").split("/")
    if (
        text.startswith(("/", "~"))
        or len(parts) < 3
        or parts[0] != ".github"
        or parts[1] != "workflows"
        or any(part in {"", ".", ".."} for part in parts)
    ):
        return (
            "base-ref workflow must be a repo-relative path under "
            ".github/workflows/"
        )
    candidate = root / Path(*parts)
    try:
        candidate.resolve().relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError):
        return "base-ref workflow must stay inside the inspected root"
    if not candidate.is_file():
        return "base-ref workflow is missing under .github/workflows/"
    return None


def _verification(
    root: Path,
) -> tuple[dict[str, Any] | None, bool, list[str]]:
    """Load ``root/verification.json`` and return ``(document, present, errors)``.

    Errors never echo document values, so a path or credential written into the
    provider file cannot leak through the preflight report.
    """

    path = root / "root" / VERIFICATION_FILE
    if not _entry_exists(path):
        return None, False, []
    document = _read_json(path)
    if document is None:
        return None, True, [
            "root/verification.json is unreadable or not a JSON object"
        ]

    errors: list[str] = []
    if _has_placeholders(document):
        errors.append("root/verification.json still has REPLACE_WITH placeholders")
    if document.get("schema") != VERIFICATION_SCHEMA:
        errors.append("verification provider schema mismatch")
    provider = document.get("provider")
    if provider not in VERIFICATION_PROVIDERS:
        errors.append("verification provider must be base-ref or hidden-tests")
    suite = document.get("hidden_suite")
    if suite not in _HIDDEN_SUITE_VALUES and (
        "hidden_suite" in document or provider == "base-ref"
    ):
        errors.append("verification hidden_suite must be enabled or disabled")
    if provider == "base-ref":
        command_error = _command_error(document.get("command"))
        if command_error is not None:
            errors.append(command_error)
        workflow_error = _workflow_error(root, document.get("workflow"))
        if workflow_error is not None:
            errors.append(workflow_error)
        if suite == "enabled" and not _entry_exists(
            root / "root" / "hidden-tests.json"
        ):
            errors.append(
                "base-ref hidden_suite enabled requires root/hidden-tests.json"
            )
    return document, True, errors


def _first_present(
    document: Mapping[str, Any], keys: tuple[str, ...]
) -> tuple[bool, Any]:
    for key in keys:
        if key in document:
            return True, document[key]
    return False, None


def _entry_exists(path: Path) -> bool:
    """True for any directory entry, including a broken symlink."""

    return path.exists() or path.is_symlink()


def _root_evidence_path(root: Path, value: str) -> Path | None:
    """Resolve an evidence path inside ``root`` or return ``None``.

    Absolute paths, ``..`` traversal, and symlinks that resolve outside the
    inspected root are refused.  A relative name may resolve against ``root`` or
    ``root/root`` so a config can name either ``hidden-tests.json`` or
    ``root/hidden-tests.json`` without escaping the root.
    """

    candidate = Path(value)
    if candidate.is_absolute() or ".." in candidate.parts:
        return None
    try:
        direct = root / candidate
        nested = root / "root" / candidate
        path = direct if direct.is_file() or not nested.is_file() else nested
        path.resolve().relative_to(root)
    except (OSError, RuntimeError, ValueError):
        return None
    return path


def _evidence_source(
    root: Path, value: object
) -> tuple[object, str | None]:
    """Resolve a configured evidence document or inline mapping safely."""

    if isinstance(value, Mapping):
        return value, None
    if isinstance(value, str):
        path = _root_evidence_path(root, value)
        if path is None:
            return None, "hidden evidence paths must stay inside the inspected root"
        return _read_json(path), None
    return None, "hidden evidence sources must be a path or an object"


def _root_hidden_binding(
    root: Path,
) -> tuple[dict[str, Any] | None, bool]:
    """Load the authoritative binding; the boolean reports entry presence."""

    path = root / "root" / "hidden-tests.json"
    if not _entry_exists(path):
        return None, False
    document = _read_json(path)
    if document is None or hidden_tests.validate_binding(document):
        return None, True
    return document, True


def _hidden_evidence_failure(detail: str) -> dict[str, str]:
    return _check(
        "hidden_evidence",
        "fail",
        detail,
        "provide pinned results anchored to root/hidden-tests.json",
    )


def _hidden_evidence(root: Path) -> dict[str, str] | None:
    """Return the hidden-evidence check for the configured binding state.

    ``root/hidden-tests.json`` is the authoritative binding: its canonical
    digest is the only accepted pin.  ``hidden-evidence.json`` supplies results
    and a pin, and may repeat the binding only when it is equivalent to the
    root binding.  Evidence is optional only while no root binding exists.
    """

    root = Path(root).resolve()
    config_path = root / HIDDEN_EVIDENCE_FILE
    config_present = _entry_exists(config_path)
    binding, binding_present = _root_hidden_binding(root)

    if not binding_present and not config_present:
        return None
    if not binding_present:
        return _hidden_evidence_failure(
            "hidden evidence requires root/hidden-tests.json as its binding"
        )
    if binding is None:
        return _hidden_evidence_failure(
            "root/hidden-tests.json is invalid; hidden evidence cannot be anchored"
        )
    if not config_present:
        return _hidden_evidence_failure(
            "hidden-evidence.json is required while root/hidden-tests.json is present"
        )
    if config_path.is_symlink():
        try:
            resolved_config = config_path.resolve(strict=True)
            resolved_config.relative_to(root)
            regular_config = resolved_config.is_file()
        except (OSError, RuntimeError, ValueError):
            regular_config = False
        if not regular_config:
            return _hidden_evidence_failure(
                "hidden-evidence.json must resolve to a regular file inside "
                "the inspected root, not a broken symlink or directory"
            )
    elif not config_path.is_file():
        return _hidden_evidence_failure(
            "hidden-evidence.json must be a regular file, not a directory"
        )
    document = _read_json(config_path)
    if document is None:
        return _hidden_evidence_failure(
            "hidden-evidence.json is unreadable or not a JSON object"
        )

    expected_digest = hidden_tests.binding_digest(binding)

    evidence_binding_present, evidence_binding_value = _first_present(
        document, _EVIDENCE_BINDING_KEYS
    )
    if evidence_binding_present:
        evidence_binding, source_error = _evidence_source(
            root, evidence_binding_value
        )
        if source_error is not None:
            return _hidden_evidence_failure(source_error)
        if not isinstance(evidence_binding, Mapping):
            return _hidden_evidence_failure(
                "hidden evidence binding must be a JSON object"
            )
        if hidden_tests.validate_binding(evidence_binding):
            return _hidden_evidence_failure("hidden evidence binding is invalid")
        if hidden_tests.binding_digest(evidence_binding) != expected_digest:
            return _hidden_evidence_failure(
                "hidden evidence binding does not match root/hidden-tests.json"
            )

    _, pinned_value = _first_present(document, _EVIDENCE_PIN_KEYS)
    if not isinstance(pinned_value, str) or pinned_value != expected_digest:
        return _hidden_evidence_failure(
            "hidden evidence pinned_digest does not match root/hidden-tests.json"
        )

    results_present, results_value = _first_present(
        document, _EVIDENCE_RESULTS_KEYS
    )
    results_document: object
    if results_present:
        results_document, source_error = _evidence_source(root, results_value)
        if source_error is not None:
            return _hidden_evidence_failure(source_error)
        if results_document is None:
            return _hidden_evidence_failure(
                "hidden evidence results are missing or unreadable"
            )
    elif document.get("schema") in {
        hidden_evidence.RESULTS_SCHEMA,
        hidden_evidence.SCHEMA,
    } or any(key in document for key in _EVIDENCE_RUNNER_KEYS):
        # The config may itself be the runner result document.
        results_document = document
    else:
        return _hidden_evidence_failure("hidden evidence results are missing")

    report = hidden_evidence.verify_evidence(
        binding, results_document, pinned_digest=expected_digest
    )
    if report["ok"]:
        return _check(
            "hidden_evidence",
            "pass",
            "pinned hidden evidence verified for "
            f"{report['expected_count']} expected test ID(s)",
        )

    errors = [str(item) for item in report.get("errors", [])]
    detail = "hidden evidence is not usable"
    if errors:
        detail = "hidden evidence is not usable: " + "; ".join(errors)
    return _hidden_evidence_failure(detail)


def preflight(root: Path | str, repo: str | None = None) -> dict[str, Any]:
    root = Path(root).resolve()
    checks: list[dict[str, str]] = []
    config = None
    config_path = root / "change-harness.yaml"
    if not config_path.is_file():
        checks.append(
            _check(
                "config",
                "fail",
                "change-harness.yaml is missing",
                "run ch bootstrap for this repository",
            )
        )
    else:
        try:
            config = consumer_config.load_config(
                config_path, infer_from=root, require_repository=False
            )
            checks.append(_check("config", "pass", "change-harness.yaml loads"))
        except consumer_config.ConsumerConfigError as exc:
            checks.append(_check("config", "fail", str(exc), "fix change-harness.yaml"))
    if config is not None:
        if config.mode == "enforce" and config.autonomy == "R3":
            checks.append(_check("config_autonomy", "pass", "mode=enforce autonomy=R3"))
        else:
            checks.append(
                _check(
                    "config_autonomy",
                    "fail",
                    f"mode={config.mode} autonomy={config.autonomy}; R3 requires enforce/R3",
                    "set mode: enforce and autonomy: R3 after root approval",
                )
            )
        profile_path = Path(config.profile)
        if profile_path.is_absolute() is False:
            profile_path = root / profile_path
        profile = _read_json(profile_path)
        if profile is None:
            checks.append(
                _check("profile", "fail", f"profile is missing: {config.profile}", "run ch bootstrap")
            )
        elif profile.get("autonomy_ceiling") == "R3" and isinstance(profile.get("risks"), dict) and profile["risks"].get("R3"):
            checks.append(_check("profile", "pass", "profile ceiling=R3 and R3 risk map exists"))
        else:
            checks.append(
                _check(
                    "profile",
                    "fail",
                    "profile does not declare autonomy_ceiling R3 and an R3 risk map",
                    "update the profile and have it reviewed",
                )
            )
        if "change-harness/verdict" not in config.required_checks:
            checks.append(
                _check(
                    "required_check",
                    "fail",
                    "change-harness/verdict is not in required_checks",
                    "run the Adoption Planner apply step",
                )
            )
        else:
            checks.append(_check("required_check", "pass", "verdict is in required_checks"))

    authority = None
    authority_path = root / "root" / "authority.yaml"
    if authority_path.is_file():
        try:
            authority = consumer_config.load_document(authority_path)
            checks.append(_check("authority", "pass", "root/authority.yaml loads"))
        except consumer_config.ConsumerConfigError as exc:
            checks.append(_check("authority", "fail", str(exc), "fix root/authority.yaml"))
    else:
        checks.append(
            _check(
                "authority",
                "fail",
                "root/authority.yaml is missing",
                "run the consumer root scaffold",
            )
        )
    if isinstance(authority, dict):
        autonomy_value = authority.get("autonomy")
        autonomy = autonomy_value if isinstance(autonomy_value, dict) else {}
        ceiling = autonomy.get("current_risk_ceiling")
        if ceiling == "R3":
            checks.append(_check("authority_ceiling", "pass", "current_risk_ceiling=R3"))
        else:
            checks.append(
                _check(
                    "authority_ceiling",
                    "fail",
                    f"current_risk_ceiling={ceiling!r}; R3 is not authorized",
                    "root must raise the ceiling in a root-signed policy",
                )
            )

    policy = None
    policy_path = root / "root" / "review-policy.json"
    if policy_path.is_file():
        try:
            policy = review_policy.load_policy(policy_path)
            rule = policy.rule_for("R3")
            c0_rule = policy.rule_for("C0")
            if rule.required >= 2 and rule.of >= 3 and len(policy.allowed_seats) >= 3:
                if (
                    c0_rule.required >= 3
                    and c0_rule.of >= 3
                    and c0_rule.required == c0_rule.of
                    and c0_rule.root_required
                    and not c0_rule.waivers
                ):
                    checks.append(
                        _check(
                            "review_policy",
                            "pass",
                            f"R3 quorum={rule.required}-of-{rule.of}; C0 quorum={c0_rule.required}-of-{c0_rule.of} root; seats={len(policy.allowed_seats)}",
                        )
                    )
                else:
                    checks.append(
                        _check(
                            "review_policy",
                            "fail",
                            "C0 policy is weaker than 3-of-3 with root and no waivers",
                            "fix root/review-policy.json",
                        )
                    )
            else:
                checks.append(
                    _check(
                        "review_policy",
                        "fail",
                        f"R3 policy is {rule.required}-of-{rule.of} with {len(policy.allowed_seats)} seats",
                        "use 3 seats with at least 2-of-3 and explicit waivers",
                    )
                )
        except review_policy.ReviewPolicyError as exc:
            checks.append(_check("review_policy", "fail", str(exc), "fix root/review-policy.json"))
    else:
        checks.append(
            _check(
                "review_policy",
                "fail",
                "root/review-policy.json is missing",
                "add the three-seat 2-of-3 policy",
            )
        )

    registry_path = root / "root" / "seat-registry.json"
    try:
        loaded_registry = registry.load_seat_registry(registry_path)
    except (OSError, registry.SeatRegistryError) as exc:
        checks.append(
            _check(
                "seat_registry",
                "fail",
                f"root/seat-registry.json is missing or invalid: {exc}",
                "generate and root-sign the three-seat registry",
            )
        )
    else:
        if len(loaded_registry.bindings) >= 3 and loaded_registry.signature_key_id:
            checks.append(
                _check(
                    "seat_registry",
                    "pass",
                    f"{len(loaded_registry.bindings)} validated bindings and a signature envelope are present; signature is not cryptographically verified here",
                )
            )
        else:
            checks.append(
                _check(
                    "seat_registry",
                    "fail",
                    "registry needs at least three valid bindings and a non-empty signature envelope",
                    "root-sign the registry",
                )
            )

    grant_path = root / "root" / "standing-grants.json"
    try:
        grant_document = grants.load_grants(grant_path)
    except (OSError, grants.GrantError) as exc:
        checks.append(
            _check(
                "standing_grant",
                "fail",
                f"root/standing-grants.json is missing or invalid: {exc}",
                "root-sign a time-bounded R3 standing grant",
            )
        )
    else:
        structure_error = _grant_structure_error(grant_document)
        window_error = _grant_window_error(
            grant_document,
            bundle_present=_nonempty_file(root / "root" / "standing-grants.bundle"),
        )
        if structure_error is None and window_error is None:
            checks.append(
                _check(
                    "standing_grant",
                    "pass",
                    "grant has valid scopes/seats and a signature/bundle inside its validity window; the signature is not cryptographically verified here",
                )
            )
        else:
            checks.append(
                _check(
                    "standing_grant",
                    "fail",
                    f"standing grant is not usable: {structure_error or window_error}",
                    "root-sign a current time-bounded R3 standing grant",
                )
            )

    verification, verification_present, verification_errors = _verification(root)
    provider = None
    if verification_present:
        if verification_errors:
            checks.append(
                _check(
                    "verification",
                    "fail",
                    "; ".join(verification_errors),
                    "fix root/verification.json",
                )
            )
        elif verification is not None:
            provider = verification["provider"]
            checks.append(
                _check(
                    "verification",
                    "pass",
                    f"verification provider is {provider}",
                )
            )

    if provider == "base-ref":
        hidden_suite_enabled = (
            verification is not None
            and verification.get("hidden_suite") == "enabled"
        )
        hidden, hidden_present = _root_hidden_binding(root)
        if not hidden_present and not hidden_suite_enabled:
            checks.append(
                _check(
                    "hidden_tests",
                    "skip",
                    "verification provider is base-ref with hidden_suite "
                    "disabled; the hidden suite is optional",
                )
            )
        elif hidden is None:
            checks.append(
                _check(
                    "hidden_tests",
                    "fail",
                    "root/hidden-tests.json is missing or invalid",
                    "bind the hidden tests or set hidden_suite to disabled",
                )
            )
        else:
            checks.append(
                _check(
                    "hidden_tests",
                    "pass",
                    f"hidden test binding present for {hidden['repo']} with {len(hidden['test_ids'])} IDs",
                )
            )
    else:
        hidden = _hidden_tests(root)
        if hidden is None:
            checks.append(
                _check(
                    "hidden_tests",
                    "fail",
                    "root/hidden-tests.json is missing or invalid",
                    "bind the private hidden-test repo/artifact and test IDs",
                )
            )
        else:
            checks.append(
                _check(
                    "hidden_tests",
                    "pass",
                    f"hidden test binding present for {hidden['repo']} with {len(hidden['test_ids'])} IDs",
                )
            )

    evidence_check = _hidden_evidence(root)
    if evidence_check is not None:
        checks.append(evidence_check)

    root_policy = root / "root" / "lightweight-policy.json"
    if root_policy.is_file():
        policy_doc = _read_json(root_policy)
        if policy_doc is None or _has_placeholders(policy_doc):
            checks.append(
                _check(
                    "root_policy",
                    "fail",
                    "lightweight-policy.json is unreadable or still has REPLACE_WITH placeholders",
                    "fill and root-sign the policy",
                )
            )
        elif not (root / "root" / "trustees.public.pem").is_file():
            checks.append(
                _check(
                    "root_policy",
                    "fail",
                    "root/trustees.public.pem is missing",
                    "commit the public root key only",
                )
            )
        else:
            checks.append(_check("root_policy", "pass", "policy is present and has no placeholders"))
    else:
        checks.append(
            _check(
                "root_policy",
                "fail",
                "root/lightweight-policy.json is missing",
                "run the consumer root scaffold",
            )
        )

    for name, text in _workflow_texts(root):
        lowered = text.lower()
        if "mechanism_token" in lowered:
            checks.append(
                _check(
                    "distribution",
                    "fail",
                    f"{name} references MECHANISM_TOKEN",
                    "use the public distribution Action, not a private source token",
                )
            )
            break
    else:
        checks.append(_check("distribution", "pass", "no MECHANISM_TOKEN reference in workflows"))
    for name, text in _workflow_texts(root):
        if "agentic-harness-stack/change-harness/.github" in text.lower():
            checks.append(
                _check(
                    "distribution_source",
                    "fail",
                    f"{name} references the private change-harness source repository",
                    "generate the workflow against the public Action",
                )
            )
            break
    else:
        checks.append(_check("distribution_source", "pass", "no private harness source reference"))

    repo_id = protection.repo_key(root, repo) if repo else ""
    canary = protection.state_root() / "repos" / repo_id / "canary.json" if repo_id else None
    if canary is None or not canary.is_file():
        checks.append(
            _check(
                "canary",
                "fail",
                "R3 canary report is missing",
                "run R3 positive/negative/replay/hidden-test canaries",
            )
        )
    else:
        document = _read_json(canary)
        positive = (document or {}).get("positive")
        negative = (document or {}).get("negative")
        if (
            isinstance(positive, dict)
            and positive.get("status") == "pass"
            and isinstance(negative, dict)
            and negative.get("status") == "pass"
        ):
            raw_generated = (document or {}).get("generated_at")
            fresh = True
            if isinstance(raw_generated, str) and raw_generated:
                try:
                    generated = datetime.fromisoformat(raw_generated.replace("Z", "+00:00"))
                except ValueError:
                    fresh = False
                else:
                    fresh = (
                        generated.tzinfo is not None
                        and datetime.now(UTC) - generated <= timedelta(days=7)
                    )
            else:
                try:
                    fresh = datetime.now(UTC) - datetime.fromtimestamp(
                        canary.stat().st_mtime, UTC
                    ) <= timedelta(days=7)
                except OSError:
                    fresh = False
            if not fresh:
                checks.append(
                    _check(
                        "canary",
                        "fail",
                        "canary report is older than seven days or has an invalid timestamp",
                        "rerun the R3 canaries and refresh the report",
                    )
                )
            else:
                checks.append(_check("canary", "pass", "positive and negative canary passed"))
        else:
            checks.append(
                _check(
                    "canary",
                    "fail",
                    "canary report does not contain passing positive and negative results",
                    "run the R3 canaries",
                )
            )

    blockers = [item for item in checks if item["status"] not in {"pass", "skip"}]
    return {
        "schema": SCHEMA,
        "repo": repo or root.name,
        "root": root.name,
        "ready": not blockers,
        "checks": checks,
        "blockers": blockers,
        "generated_at": _now(),
        "note": "Offline inspection only; signatures are presence-checked, not verified.",
    }
