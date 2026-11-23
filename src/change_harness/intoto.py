"""In-toto Statement v1 envelope for Change Harness evidence bundles."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Final

STATEMENT_TYPE: Final = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE: Final = "https://changeharness.dev/evidence/v0.1"
BUNDLE_SCHEMA: Final = "change-harness/evidence-bundle/v0.1"

_SHA256 = re.compile(r"sha256:([0-9a-f]{64})")


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _mapping(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def _sha256_hex(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    match = _SHA256.fullmatch(value)
    return match.group(1) if match is not None else None


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _bundle_sha256(bundle: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(bundle).encode("utf-8")).hexdigest()


def _select_digest(bundle: dict[str, Any]) -> str:
    verification = bundle.get("verification")
    if isinstance(verification, dict):
        artifact = _sha256_hex(verification.get("artifact_digest"))
        if artifact is not None:
            return artifact
    subject = bundle.get("subject")
    if isinstance(subject, dict):
        patch = _sha256_hex(subject.get("patch_digest"))
        if patch is not None:
            return patch
    return _bundle_sha256(bundle)


def _predicate(bundle: dict[str, Any]) -> dict[str, Any]:
    subject = _mapping(bundle.get("subject"), "subject")
    policy = _mapping(bundle.get("policy"), "policy")
    tests = _mapping(bundle.get("tests"), "tests")
    verification = bundle.get("verification") or {}
    if not isinstance(verification, dict):
        raise ValueError("verification must be an object")
    predicate_tests: dict[str, Any] = {
        "collected": tests.get("collected"),
        "passed": tests.get("passed"),
        "failed": tests.get("failed"),
        "skipped": tests.get("skipped"),
    }
    for key in ("junit_digest", "log_digest"):
        if key in tests:
            predicate_tests[key] = tests[key]
    return {
        "repo": _text(bundle.get("repo"), "repo"),
        "change_id": _text(bundle.get("change_id"), "change_id"),
        "subject": {
            "base_sha": subject.get("base_sha"),
            "head_sha": subject.get("head_sha"),
            "tree_sha": subject.get("tree_sha"),
            "patch_digest": subject.get("patch_digest"),
        },
        "policy": {
            "risk_class": policy.get("risk_class"),
            "bundle_digest": policy.get("bundle_digest"),
        },
        "tests": predicate_tests,
        "verification": {
            "report_digest": verification.get("report_digest"),
            "cadence": verification.get("cadence"),
            "risk": verification.get("risk"),
            "passed": verification.get("passed"),
            "artifact_digest": verification.get("artifact_digest"),
        },
        "authorizes_merge": False,
    }


def canonical_statement(statement: dict[str, Any]) -> str:
    """Serialize a statement with canonical JSON."""
    if not isinstance(statement, dict):
        raise ValueError("statement must be an object")
    return _canonical_json(statement)


def statement_digest(statement: dict[str, Any]) -> str:
    """Return the canonical sha256 digest of an in-toto statement."""
    return "sha256:" + hashlib.sha256(canonical_statement(statement).encode("utf-8")).hexdigest()


def to_statement(bundle: dict[str, Any], subject_name: str | None = None) -> dict[str, Any]:
    """Build an in-toto Statement v1 for a Change Harness evidence bundle."""
    if not isinstance(bundle, dict):
        raise ValueError("bundle must be an object")
    if bundle.get("schema") != BUNDLE_SCHEMA:
        raise ValueError("bundle schema is not evidence-bundle/v0.1")
    predicate = _predicate(bundle)
    name = (
        _text(subject_name, "subject_name")
        if subject_name is not None
        else f"{predicate['repo']}@{predicate['change_id']}"
    )
    return {
        "_type": STATEMENT_TYPE,
        "subject": [{"name": name, "digest": {"sha256": _select_digest(bundle)}}],
        "predicateType": PREDICATE_TYPE,
        "predicate": predicate,
    }
