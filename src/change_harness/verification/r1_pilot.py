"""R1 design-partner pilot scope and reviewer-seat guard.

The R1 pilot accepts only tests-only + docs changes on a v0.2 candidate-tree
permit bound to a DecisionReceipt digest and one registered reviewer seat from
a verified seat registry. It is a fail-closed policy slice for R1; R2+ remains
out of scope until author/operator exclusion and role quorum exist.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .permit import build_permit

_R1_RISK = "R1"
_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_ALLOWED_PREFIXES = ("tests/", "docs/")
_STARTUP_HOOKS = (
    "conftest.py",
    "sitecustomize*.py",
    "usercustomize*.py",
    "*.pth",
    "pytest.ini",
    "tox.ini",
    "setup.cfg",
    "setup.py",
    "pyproject.toml",
)


class R1PilotError(ValueError):
    """The request cannot issue an R1 pilot permit."""


def _normalise_path(raw: object) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    path = raw.replace("\\", "/")
    if path.startswith("/") or ".." in Path(path).parts:
        return None
    if path.startswith("./"):
        path = path[2:]
    if not path:
        return None
    return path


def _is_startup_hook(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in _STARTUP_HOOKS)


def _scope_errors(changed_paths: object) -> list[str]:
    if isinstance(changed_paths, (str, bytes)) or not isinstance(
        changed_paths, Sequence
    ):
        return ["R1 pilot requires changed_paths"]
    if not changed_paths:
        return ["R1 pilot requires at least one changed path"]
    errors: list[str] = []
    for raw in changed_paths:
        path = _normalise_path(raw)
        if path is None:
            errors.append(f"R1 pilot changed path is invalid: {raw!r}")
            continue
        if not path.startswith(_ALLOWED_PREFIXES):
            errors.append(
                f"R1 pilot scope is tests-only + docs; path is out of scope: {path}"
            )
            continue
        if _is_startup_hook(path):
            errors.append(
                f"R1 pilot cannot include test startup/config path: {path}; requires C0"
            )
    return errors


def _registry_bindings(seat_registry: object) -> Mapping[object, object] | None:
    bindings = getattr(seat_registry, "bindings", None)
    return bindings if isinstance(bindings, Mapping) else None


def _seat_errors(
    *,
    reviewer_seat: object,
    seat_registry: object,
    reviewer_key_id: object,
) -> list[str]:
    errors: list[str] = []
    bindings = _registry_bindings(seat_registry)
    if bindings is None or getattr(seat_registry, "signature_verified", False) is not True:
        errors.append("R1 pilot requires a verified root-signed seat registry")
    if not isinstance(reviewer_seat, str) or not reviewer_seat.strip():
        errors.append("R1 pilot requires one registered reviewer seat")
        return errors
    if bindings is None:
        return errors
    matches = [
        binding
        for binding in bindings.values()
        if getattr(binding, "seat", None) == reviewer_seat
    ]
    if not matches:
        errors.append(f"R1 pilot reviewer seat is not registered: {reviewer_seat}")
        return errors
    active = [binding for binding in matches if getattr(binding, "key_id", None)]
    if not active:
        errors.append(
            f"R1 pilot reviewer seat has no content-signing key: {reviewer_seat}"
        )
        return errors
    if len(active) != 1:
        errors.append(
            f"R1 pilot reviewer seat must resolve to one registered principal: {reviewer_seat}"
        )
        return errors
    registered_key = getattr(active[0], "key_id", None)
    if reviewer_key_id is not None and reviewer_key_id != registered_key:
        errors.append("R1 pilot reviewer key does not match the registered seat")
    return errors


def r1_pilot_errors(
    permit: Mapping[str, Any],
    *,
    changed_paths: Iterable[str],
    reviewer_seat: object,
    seat_registry: object,
    reviewer_key_id: object = None,
    evidence_digest: str | None = None,
) -> list[str]:
    """Return fail-closed errors for an R1 pilot permit."""

    if not isinstance(permit, Mapping):
        return ["R1 pilot permit must be an object"]
    errors: list[str] = []
    if str(permit.get("risk_class", "")).strip().upper() != _R1_RISK:
        errors.append("R1 pilot permits only R1 changes")
    if permit.get("schema") != "change-harness/merge-permit/v0.2":
        errors.append("R1 pilot requires a v0.2 candidate_tree permit; head-tree permit denied")
    candidate = permit.get("candidate_tree_sha")
    if not isinstance(candidate, str) or re.fullmatch(r"[0-9a-f]{40}", candidate) is None:
        errors.append("R1 pilot requires candidate_tree_sha")
    elif candidate != permit.get("result_tree_sha"):
        errors.append("R1 pilot result_tree_sha does not match candidate_tree_sha")
    receipt = permit.get("decision_receipt_digest")
    if not isinstance(receipt, str) or _SHA256_RE.fullmatch(receipt) is None:
        errors.append("R1 pilot requires a DecisionReceipt digest")
    evidence = permit.get("evidence_bundle_digest")
    if not isinstance(evidence, str) or _SHA256_RE.fullmatch(evidence) is None:
        errors.append("R1 pilot requires evidence binding")
    elif evidence_digest is not None and evidence_digest != evidence:
        errors.append("R1 pilot evidence digest mismatch")
    errors.extend(_scope_errors(list(changed_paths)))
    errors.extend(
        _seat_errors(
            reviewer_seat=reviewer_seat,
            seat_registry=seat_registry,
            reviewer_key_id=reviewer_key_id,
        )
    )
    return errors


def build_r1_pilot_permit(
    bundle: dict[str, Any],
    *,
    changed_paths: Iterable[str],
    reviewer_seat: object,
    seat_registry: object,
    reviewer_key_id: object = None,
    candidate_tree_sha: str | None,
    decision_receipt_digest: str | None,
    now: Any = None,
    ttl_seconds: int = 600,
    max_ttl_seconds: int = 600,
    **kwargs: Any,
) -> dict[str, Any]:
    """Build a permit constrained to the R1 design-partner pilot contract."""

    policy = bundle.get("policy") if isinstance(bundle, Mapping) else None
    risk = str((policy or {}).get("risk_class", "")).strip().upper()
    if risk != _R1_RISK:
        raise R1PilotError("R1 pilot permits only R1 changes")
    paths = list(changed_paths)
    errors = _scope_errors(paths)
    errors.extend(
        _seat_errors(
            reviewer_seat=reviewer_seat,
            seat_registry=seat_registry,
            reviewer_key_id=reviewer_key_id,
        )
    )
    if not candidate_tree_sha:
        errors.append("R1 pilot requires candidate_tree_sha")
    if not decision_receipt_digest:
        errors.append("R1 pilot requires a DecisionReceipt digest")
    if errors:
        raise R1PilotError("; ".join(dict.fromkeys(errors)))
    try:
        permit = build_permit(
            bundle,
            now=now,
            ttl_seconds=ttl_seconds,
            max_ttl_seconds=max_ttl_seconds,
            candidate_tree_sha=candidate_tree_sha,
            require_candidate_tree=True,
            decision_receipt_digest=decision_receipt_digest,
            require_decision_receipt=True,
            **kwargs,
        )
    except ValueError as exc:
        raise R1PilotError(str(exc)) from None
    final_errors = r1_pilot_errors(
        permit,
        changed_paths=paths,
        reviewer_seat=reviewer_seat,
        seat_registry=seat_registry,
        reviewer_key_id=reviewer_key_id,
    )
    if final_errors:
        raise R1PilotError("; ".join(dict.fromkeys(final_errors)))
    return permit


__all__ = [
    "R1PilotError",
    "build_r1_pilot_permit",
    "r1_pilot_errors",
]
