"""Validate hidden-test bindings and compare them with a trusted run.

The binding is data, not a secret store: it names the private repository and
the immutable ref a trusted runner must execute, plus the expected dotted test
IDs.  Comparison is fail-closed.  Every expected ID must be present and report
``status: pass``; a missing or failing expected ID never becomes a pass.  Extra
reported IDs are recorded as advisory because a runner may legitimately report
tests beyond the pinned set, but they do not satisfy a missing expected ID.

The report contains only the binding digest and sorted ID sets.  It never
copies per-test ``duration`` or ``detail`` values, so a runner detail that
contains a path or credential cannot leak through the comparison report.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from .verify import digest

SCHEMA = "change-harness/hidden-tests/v0.1"
REPORT_SCHEMA = "change-harness/hidden-tests-report/v0.1"
PASS_STATUS = "pass"

_BINDING_FIELDS = frozenset(
    {
        "schema",
        "repo",
        "ref",
        "test_ids",
        "runner",
        "runner_label",
        "expected_minimum",
    }
)

# GitHub owner/name shape.  Anchoring and the character class reject URLs,
# absolute paths, backslash paths, and extra path segments.
_REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
_ABSOLUTE_PATH = re.compile(
    r"^(?:/|\\\\|[A-Za-z]:[\\/]|~[\\/]|file://)", re.IGNORECASE
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_SECRET_PATTERNS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
)
_REF_FORBIDDEN = frozenset(" ~^:?*[\\")
_REF_MAX = 255
_REF_SHA = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
_RUNNER_MAX = 128


def _dedupe(reasons: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            unique.append(reason)
    return unique


def _secret_reason(value: str) -> str | None:
    for pattern in _SECRET_PATTERNS:
        if pattern.search(value):
            return "must not contain a credential"
    return None


def _path_reason(value: str) -> str | None:
    if _ABSOLUTE_PATH.match(value):
        return "must not be an absolute or local path"
    return None


def _valid_test_id(test_id: str) -> bool:
    """A non-empty ID that is neither a path nor a credential.

    The binding does not require unittest's dotted form: short IDs such as
    ``test_alpha`` are legitimate for other runners.  Anything that looks like
    a local path, traversal, whitespace, or a credential is refused because the
    binding must remain public metadata rather than a filesystem or secret map.
    """

    if not test_id or test_id != test_id.strip():
        return False
    if _CONTROL.search(test_id) or any(
        character.isspace() for character in test_id
    ):
        return False
    if "/" in test_id or "\\" in test_id or ".." in test_id:
        return False
    if _ABSOLUTE_PATH.match(test_id):
        return False
    return _secret_reason(test_id) is None


def _validate_repo(value: object) -> str | None:
    if not isinstance(value, str) or not _REPO.fullmatch(value):
        return "hidden-test binding repo must be owner/name"
    name = value.split("/", 1)[1]
    if name in {".", ".."} or ".." in name:
        return "hidden-test binding repo name is not a valid repository name"
    secret = _secret_reason(value)
    if secret is not None:
        return f"hidden-test binding repo {secret}"
    return None


def _validate_ref(value: object) -> str | None:
    if not isinstance(value, str) or not value:
        return "hidden-test binding ref must be a non-empty string"
    if len(value) > _REF_MAX:
        return "hidden-test binding ref is too long"
    if value != value.strip() or _CONTROL.search(value) or any(
        character.isspace() for character in value
    ):
        return "hidden-test binding ref must not contain whitespace or control characters"
    if value.startswith(("-", "/", ".")) or value.endswith(("/", ".")):
        return "hidden-test binding ref is not a valid Git ref"
    if "//" in value or ".." in value or "@{" in value:
        return "hidden-test binding ref is not a valid Git ref"
    if any(character in _REF_FORBIDDEN for character in value):
        return "hidden-test binding ref is not a valid Git ref"
    path = _path_reason(value)
    if path is not None:
        return f"hidden-test binding ref {path}"
    secret = _secret_reason(value)
    if secret is not None:
        return f"hidden-test binding ref {secret}"
    if _REF_SHA.fullmatch(value) is None:
        return (
            "hidden-test binding ref must be an immutable full commit SHA "
            "(40 or 64 lowercase hex characters), not a branch or tag"
        )
    return None


def _validate_runner(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return "hidden-test binding runner must be a non-empty string"
    if len(value) > _RUNNER_MAX:
        return "hidden-test binding runner is too long"
    if value != value.strip() or _CONTROL.search(value):
        return "hidden-test binding runner must not contain control characters"
    if "/" in value or "\\" in value or _ABSOLUTE_PATH.match(value):
        return "hidden-test binding runner must not be a local path"
    secret = _secret_reason(value)
    if secret is not None:
        return f"hidden-test binding runner {secret}"
    return None


def validate_binding(document: object) -> list[str]:
    """Return every reason ``document`` is not a valid hidden-test binding.

    An empty list means the document is a closed-schema binding with a valid
    ``owner/name`` repo, a non-empty Git ref, and a non-empty unique list of
    safe test IDs.  ``runner`` and its ``runner_label`` alias are the same
    optional field and cannot both be present.  Unknown fields fail closed so a
    misspelled field cannot silently disable part of the binding.
    """

    if not isinstance(document, Mapping):
        return ["hidden-test binding must be a JSON object"]

    errors: list[str] = []
    unknown = sorted(str(key) for key in document if key not in _BINDING_FIELDS)
    if unknown:
        errors.append(
            "hidden-test binding has unknown field(s): " + ", ".join(unknown)
        )
    if document.get("schema") != SCHEMA:
        errors.append("hidden-test binding schema mismatch")

    repo_error = _validate_repo(document.get("repo"))
    if repo_error is not None:
        errors.append(repo_error)
    ref_error = _validate_ref(document.get("ref"))
    if ref_error is not None:
        errors.append(ref_error)

    test_ids = document.get("test_ids")
    seen: set[str] = set()
    if not isinstance(test_ids, list) or not test_ids:
        errors.append("hidden-test binding test_ids must be a non-empty list")
    else:
        for index, test_id in enumerate(test_ids):
            if not isinstance(test_id, str) or not _valid_test_id(test_id):
                errors.append(
                    f"hidden-test binding test_ids[{index}] is not a valid test id"
                )
                continue
            if test_id in seen:
                errors.append(
                    "hidden-test binding test_ids contains a duplicate: " + test_id
                )
                continue
            seen.add(test_id)

    if "runner" in document and "runner_label" in document:
        errors.append(
            "hidden-test binding must not declare both runner and runner_label"
        )
    elif "runner" in document:
        runner_error = _validate_runner(document["runner"])
        if runner_error is not None:
            errors.append(runner_error)
    elif "runner_label" in document:
        runner_error = _validate_runner(document["runner_label"])
        if runner_error is not None:
            errors.append(runner_error)

    if "expected_minimum" in document:
        expected_minimum = document["expected_minimum"]
        if (
            isinstance(expected_minimum, bool)
            or not isinstance(expected_minimum, int)
            or expected_minimum < 1
        ):
            errors.append(
                "hidden-test binding expected_minimum must be a positive integer"
            )
        elif isinstance(test_ids, list) and expected_minimum > len(test_ids):
            errors.append(
                "hidden-test binding expected_minimum exceeds the bound test ID count"
            )

    return _dedupe(errors)


def binding_digest(binding: Mapping[str, Any]) -> str:
    """Return a canonical digest over the validated binding fields.

    The digest is independent of JSON formatting and ``test_ids`` order, while
    any semantic change (repo, ref, ID set, runner label, expected minimum)
    changes it.  Callers that pin the digest out of band can therefore detect a
    rewritten binding, including one that quietly removes a hidden test ID.
    """

    errors = validate_binding(binding)
    if errors:
        raise ValueError("hidden-test binding is invalid: " + "; ".join(errors))
    return digest(
        {
            "schema": SCHEMA,
            "repo": binding["repo"],
            "ref": binding["ref"],
            "test_ids": sorted(binding["test_ids"]),
            "runner": binding.get("runner", binding.get("runner_label")),
            "expected_minimum": binding.get("expected_minimum"),
        }
    )


def load_binding(path: Path | str) -> tuple[dict[str, Any] | None, list[str]]:
    """Load and validate a binding without trusting it; any gap fails closed."""

    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, [f"hidden-test binding invalid: {exc}"]
    if not isinstance(raw, dict):
        return None, ["hidden-test binding must be a JSON object"]
    errors = validate_binding(raw)
    if errors:
        return None, errors
    return raw, []


def _empty_report(
    *, expected_count: int, actual_count: int, errors: list[str]
) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "binding_digest": "",
        "expected_count": expected_count,
        "actual_count": actual_count,
        "missing": [],
        "failed": [],
        "extra": [],
        "ok": False,
        "errors": errors,
    }


def compare_results(binding: object, actual_results: object) -> dict[str, Any]:
    """Compare a binding with per-test results and return a deterministic report.

    ``actual_results`` maps a test ID to an object with a ``status`` field.  The
    run passes only when the binding is valid, every expected ID is present,
    and every expected ID has ``status == "pass"``.  Missing expected IDs are
    reported in ``missing`` and fail the run, which is how hidden-test deletion
    or replacement is caught.  Extra IDs are listed in ``extra`` but are
    advisory: they never make up for a missing expected ID.
    """

    errors = validate_binding(binding)
    expected: list[str] = []
    digest_value = ""
    if not errors and isinstance(binding, Mapping):
        expected = sorted(binding["test_ids"])
        digest_value = binding_digest(binding)

    if isinstance(actual_results, Mapping):
        actual_count = len(actual_results)
        non_string = any(not isinstance(key, str) for key in actual_results)
        if non_string:
            errors.append("actual result ids must be strings")
        actual = {
            key: value
            for key, value in actual_results.items()
            if isinstance(key, str)
        }
    else:
        actual_count = 0
        actual = {}
        errors.append("actual results must be a mapping of test id to result")

    if errors and not expected:
        return _empty_report(
            expected_count=0,
            actual_count=actual_count,
            errors=_dedupe(errors),
        )

    actual_ids = set(actual)
    missing = sorted(set(expected) - actual_ids)
    failed = sorted(
        test_id
        for test_id in expected
        if test_id in actual
        and (
            not isinstance(actual[test_id], Mapping)
            or actual[test_id].get("status") != PASS_STATUS
        )
    )
    extra = sorted(
        test_id
        for test_id in actual_ids - set(expected)
        if _valid_test_id(test_id)
    )
    ok = not errors and not missing and not failed
    report: dict[str, Any] = {
        "schema": REPORT_SCHEMA,
        "binding_digest": digest_value,
        "expected_count": len(expected),
        "actual_count": actual_count,
        "missing": missing,
        "failed": failed,
        "extra": extra,
        "ok": ok,
    }
    if errors:
        report["errors"] = _dedupe(errors)
    return report


__all__ = [
    "PASS_STATUS",
    "REPORT_SCHEMA",
    "SCHEMA",
    "binding_digest",
    "compare_results",
    "load_binding",
    "validate_binding",
]
