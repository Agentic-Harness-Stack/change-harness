"""Pin and verify hidden-test evidence without network access or file writes.

A hidden-test binding names the private repository, immutable ref, and the
expected dotted test IDs.  A trusted runner executes those tests and emits a
result document.  This module joins the two: it validates the binding, pins its
canonical digest, normalises the runner output into a per-ID status mapping, and
compares the result through :mod:`change_harness.verification.hidden_tests`.

The layer is deliberately passive.  It reads two JSON files and returns a
deterministic report; it never writes a file, starts a process, or imports a
network client.  Any unreadable input, wrong schema, missing pin, digest
mismatch, missing expected ID, failed expected ID, or malformed/unsafe extra ID
fails closed.  Safe extra IDs remain advisory, exactly as in
:func:`change_harness.verification.hidden_tests.compare_results`.

A test that disappears from the runner output is always ``missing``.  A runner
document may optionally list deleted IDs in its ``deleted`` outcome list, and a
per-ID result may carry a literal boolean ``deleted: true``; such an ID is
removed from the actual set so it can only fail as missing, never pass.  Any
other ``deleted`` value is rejected rather than guessed at.

Result input has two accepted shapes.  A document must carry one of the known
result schemas; its content is either a ``results`` mapping or runner outcome
lists, never both, and runner documents must assert ``isolated: true``.  A bare
mapping is accepted only when it contains no reserved metadata key at all, so
an unversioned ``tampered``/``error``/``isolated`` field cannot be silently
ignored.  Metadata is checked on every accepted document shape.

Reports contain only digests, counts, and sorted ID sets from the validated
binding or safe runner IDs.  Per-test details, durations, runner paths, and
secrets are never copied, so a hostile result entry cannot leak through the
report.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from . import hidden_tests
from .verify import digest

SCHEMA = "change-harness/hidden-evidence/v0.1"
RESULTS_SCHEMA = "change-harness/hidden-test-results/v0.1"
PASS_STATUS = hidden_tests.PASS_STATUS
_FAIL_STATUS = "fail"

_PINNED_DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
_RUNNER_LIST_FIELDS = (
    "ids",
    "succeeded",
    "skipped",
    "failures",
    "errors",
    "deleted",
)
_RUNNER_OUTCOME_KEYS = frozenset(_RUNNER_LIST_FIELDS)
_RESERVED_METADATA_KEYS = _RUNNER_OUTCOME_KEYS | frozenset(
    {
        "results",
        "tampered",
        "path_additions",
        "foreign_modules",
        "isolated",
        "error",
    }
)
_KNOWN_RESULT_SCHEMAS = frozenset({RESULTS_SCHEMA, SCHEMA})


def _dedupe(reasons: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            unique.append(reason)
    return unique


def binding_digest(document: Mapping[str, Any]) -> str:
    """Return the canonical digest of a validated hidden-test binding.

    This delegates to :func:`change_harness.verification.hidden_tests.binding_digest` so the
    evidence layer and the binding validator can never disagree about the
    canonical bytes, field set, or ID ordering.
    """

    return hidden_tests.binding_digest(document)


def _normalised_entry(
    value: object,
) -> tuple[dict[str, str] | None, str | None]:
    """Normalise one result entry to ``pass``/``fail`` or ``None`` if deleted.

    Only a mapping with ``status: pass`` can pass.  Deletion is signalled only
    by a literal boolean ``deleted: true``; any other ``deleted`` value is
    rejected rather than guessed at, so ``1`` and ``"true"`` cannot silently
    delete a bound test.  A deleted entry is dropped and a bound expected ID
    can then only be reported as missing.  Details, durations, and arbitrary
    status text are discarded.
    """

    if not isinstance(value, Mapping):
        return {"status": _FAIL_STATUS}, None
    if "deleted" in value:
        marker = value["deleted"]
        if not isinstance(marker, bool):
            return (
                {"status": _FAIL_STATUS},
                "hidden evidence results deleted marker must be a boolean",
            )
        if marker:
            return None, None
    status = value.get("status")
    return {"status": PASS_STATUS if status == PASS_STATUS else _FAIL_STATUS}, None


def _normalise_mapping(
    document: Mapping[object, object],
) -> tuple[dict[str, dict[str, str]] | None, list[str]]:
    normalised: dict[str, dict[str, str]] = {}
    errors: list[str] = []
    for key, value in document.items():
        if not isinstance(key, str):
            errors.append("hidden evidence results must use string test ids")
            continue
        entry, entry_error = _normalised_entry(value)
        if entry_error is not None:
            errors.append(entry_error)
        if entry is not None:
            normalised[key] = entry
    if errors:
        return None, _dedupe(errors)
    return normalised, []


def _string_list(
    document: Mapping[object, object], key: str, errors: list[str]
) -> list[str]:
    if key not in document:
        return []
    value = document[key]
    if not isinstance(value, list) or not all(
        isinstance(item, str) for item in value
    ):
        errors.append(f"hidden evidence results {key} must be a list of test ids")
        return []
    items = list(value)
    if len(set(items)) != len(items):
        errors.append(
            f"hidden evidence results {key} must not contain duplicate test ids"
        )
        return []
    return items


def _normalise_runner(
    document: Mapping[object, object], errors: list[str]
) -> dict[str, dict[str, str]] | None:
    """Normalise a runner report with outcome lists into per-ID statuses."""

    values = {
        key: _string_list(document, key, errors) for key in _RUNNER_LIST_FIELDS
    }
    if errors:
        return None

    succeeded = set(values["succeeded"])
    deleted = set(values["deleted"])
    failed = (
        set(values["skipped"])
        | set(values["failures"])
        | set(values["errors"])
    )
    listed = set(values["ids"])

    contradictions = succeeded & (failed | deleted)
    if contradictions:
        errors.append(
            "hidden evidence results classify a test as both passed and not passed"
        )

    normalised: dict[str, dict[str, str]] = {}
    for test_id in sorted(succeeded - deleted - contradictions):
        normalised[test_id] = {"status": PASS_STATUS}
    for test_id in sorted((failed | listed) - deleted - succeeded):
        normalised[test_id] = {"status": _FAIL_STATUS}
    return normalised


def _metadata_errors(
    document: Mapping[object, object],
    errors: list[str],
    *,
    require_isolated: bool,
) -> None:
    """Fail closed on metadata that says the environment was untrusted.

    The values themselves are never copied into the report: a path or secret in
    ``path_additions`` must not become report content.  A runner document must
    positively assert isolation; a wrapper around a bare per-ID mapping may omit
    the field, but may not assert ``false``.
    """

    if document.get("error"):
        errors.append("hidden evidence results report an error")
    if document.get("tampered"):
        errors.append(
            "hidden evidence results were produced with modified test machinery"
        )
    if document.get("path_additions") or document.get("foreign_modules"):
        errors.append(
            "hidden evidence results report an untrusted test environment"
        )
    isolated = document.get("isolated")
    if require_isolated and isolated is not True:
        errors.append(
            "hidden evidence results must be produced in an isolated interpreter"
        )
    elif not require_isolated and isolated is False:
        errors.append(
            "hidden evidence results were not produced in an isolated interpreter"
        )


def _normalise_document(
    document: Mapping[object, object],
) -> tuple[dict[str, dict[str, str]] | None, list[str]]:
    schema = document.get("schema")
    if not isinstance(schema, str) or schema not in _KNOWN_RESULT_SCHEMAS:
        return None, ["hidden evidence results schema mismatch"]

    errors: list[str] = []
    if "results" in document:
        if any(key in document for key in _RUNNER_OUTCOME_KEYS):
            return None, [
                "hidden evidence results must not mix results with runner outcome lists"
            ]
        nested = document["results"]
        if not isinstance(nested, Mapping):
            return None, [
                "hidden evidence results field must be a mapping of test ids"
            ]
        normalised, mapping_errors = _normalise_mapping(nested)
        if normalised is None:
            return None, _dedupe(mapping_errors)
        errors.extend(mapping_errors)
        _metadata_errors(document, errors, require_isolated=False)
    else:
        if not any(key in document for key in _RUNNER_OUTCOME_KEYS):
            return None, ["hidden evidence results document has no results"]
        normalised = _normalise_runner(document, errors)
        if normalised is None:
            return None, _dedupe(errors)
        _metadata_errors(document, errors, require_isolated=True)
    return normalised, _dedupe(errors)


def _normalise_results(
    value: object,
) -> tuple[dict[str, dict[str, str]] | None, list[str]]:
    if not isinstance(value, Mapping):
        return None, ["hidden evidence results must be a JSON object"]
    if "schema" in value:
        return _normalise_document(value)
    if any(key in value for key in _RESERVED_METADATA_KEYS):
        return None, [
            "hidden evidence results metadata requires a known result schema"
        ]
    return _normalise_mapping(value)


def load_binding_and_results(
    binding_path: Path | str, results_path: Path | str
) -> tuple[dict[str, Any] | None, dict[str, dict[str, str]] | None]:
    """Load and validate a binding plus normalised runner results.

    The binding is validated with :func:`hidden_tests.load_binding`, so a
    missing file, malformed JSON, or wrong schema yields ``(None, None)``.  If
    the binding is valid but the results are unreadable, malformed, wrong
    schema, or claim an untrusted environment, the binding is returned with
    ``None`` results so the caller can still report the expected count.  No
    input path or exception text is returned, and nothing is written.
    """

    binding, errors = hidden_tests.load_binding(binding_path)
    if errors or binding is None:
        return None, None

    try:
        raw = json.loads(Path(results_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return binding, None

    normalised, errors = _normalise_results(raw)
    if errors or normalised is None:
        return binding, None
    return binding, normalised


def verify_evidence(
    binding: object,
    results: object,
    *,
    pinned_digest: str | None = None,
) -> dict[str, Any]:
    """Verify hidden-test evidence against an out-of-band binding pin.

    The report always has ``schema``, ``binding_digest``, ``results_digest``,
    ``expected_count``, ``actual_count``, ``missing``, ``failed``, ``extra``,
    and ``ok``; ``errors`` is added when something failed.  ``ok`` is true only
    when the binding is valid, the pinned digest is well-formed and matches, the
    runner results are structurally valid and trusted, every expected ID is
    present with ``status: pass``, and no malformed or unsafe extra ID appeared.
    Safe extra IDs are listed as advisory and do not change the verdict.
    """

    errors: list[str] = []

    binding_ok = False
    binding_document: Mapping[str, Any] | None = None
    if isinstance(binding, Mapping):
        binding_errors = hidden_tests.validate_binding(binding)
        if binding_errors:
            if binding.get("schema") != hidden_tests.SCHEMA:
                errors.append("hidden evidence binding schema mismatch")
            else:
                errors.append("hidden evidence binding is invalid")
        else:
            binding_ok = True
            binding_document = binding
    else:
        errors.append("hidden evidence binding must be a JSON object")

    normalised: dict[str, dict[str, str]] | None
    if results is None:
        normalised = None
        errors.append("hidden evidence results are missing or unreadable")
    else:
        normalised, result_errors = _normalise_results(results)
        errors.extend(result_errors)

    comparison = hidden_tests.compare_results(binding, normalised)
    computed_binding_digest = comparison["binding_digest"]

    if pinned_digest is None:
        errors.append("hidden evidence pinned_digest is missing")
    elif (
        not isinstance(pinned_digest, str)
        or _PINNED_DIGEST.fullmatch(pinned_digest) is None
    ):
        errors.append("hidden evidence pinned_digest is malformed")
    elif binding_ok and pinned_digest != computed_binding_digest:
        errors.append(
            "hidden evidence binding digest does not match the pinned digest"
        )

    if binding_ok and binding_document is not None and normalised is not None:
        expected_ids = set(binding_document["test_ids"])
        safe_extra = set(comparison["extra"])
        if set(normalised) - expected_ids - safe_extra:
            errors.append(
                "hidden evidence results contain malformed or unsafe test ids"
            )

    results_digest = "" if normalised is None else digest(normalised)
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "binding_digest": computed_binding_digest,
        "results_digest": results_digest,
        "expected_count": comparison["expected_count"],
        "actual_count": comparison["actual_count"],
        "missing": comparison["missing"],
        "failed": comparison["failed"],
        "extra": comparison["extra"],
        "ok": bool(
            binding_ok
            and normalised is not None
            and not errors
            and comparison["ok"] is True
        ),
    }
    if errors:
        report["errors"] = _dedupe(errors)
    return report


__all__ = [
    "PASS_STATUS",
    "RESULTS_SCHEMA",
    "SCHEMA",
    "binding_digest",
    "load_binding_and_results",
    "verify_evidence",
]
