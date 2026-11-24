"""Deterministic JUnit XML build and parse helpers for test evidence.

The module only uses the standard library and never executes or fetches
anything.  A built report is canonical: test cases are ordered by ID, counters
are derived from the cases, and no timestamps or other ambient values are
included.  Parsing is deliberately strict so trusted test evidence cannot
claim counters that the testcase entries do not support.
"""

from __future__ import annotations

import math
import os
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

PASSED = "passed"
FAILED = "failed"
ERROR = "error"
SKIPPED = "skipped"

_STATUS_ALIASES = {
    "passed": PASSED,
    "pass": PASSED,
    "ok": PASSED,
    "success": PASSED,
    "failed": FAILED,
    "fail": FAILED,
    "failure": FAILED,
    "error": ERROR,
    "errors": ERROR,
    "skipped": SKIPPED,
    "skip": SKIPPED,
}
_COUNTER_NAMES = ("tests", "failures", "errors", "skipped")
_OUTCOME_TAGS = frozenset({"failure", "error", "skipped"})


class JunitError(ValueError):
    """Raised when JUnit evidence is malformed or internally inconsistent."""


class JunitParseError(JunitError, ET.ParseError):
    """Raised when the XML document itself cannot be parsed."""

    def __str__(self) -> str:
        return self.args[0] if self.args else ""


JunitValidationError = JunitError


class JunitReport(dict[str, Any]):
    """Parsed report with mapping and attribute access."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


def _local_name(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _field(item: object, names: tuple[str, ...], default: Any = None) -> Any:
    if isinstance(item, Mapping):
        for name in names:
            if name in item:
                return item[name]
        return default
    for name in names:
        if hasattr(item, name):
            return getattr(item, name)
    return default


def _check_xml_text(value: str, label: str) -> None:
    for character in value:
        code = ord(character)
        if (
            code in (0x9, 0xA, 0xD)
            or 0x20 <= code <= 0xD7FF
            or 0xE000 <= code <= 0xFFFD
            or 0x10000 <= code <= 0x10FFFF
        ):
            continue
        raise JunitError(f"{label} contains a character that XML cannot represent")


def _number(value: object, label: str) -> float:
    if isinstance(value, bool):
        raise JunitError(f"{label} must be a finite non-negative number")
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise JunitError(f"{label} must be a finite non-negative number") from exc
    if not math.isfinite(number):
        raise JunitError(f"{label} must be finite")
    if number < 0:
        raise JunitError(f"{label} must not be negative")
    return 0.0 if number == 0 else number


def _format_seconds(value: float) -> str:
    return "0" if value == 0 else repr(value)


def _normalize_case(item: object) -> dict[str, Any]:
    test_id = _field(item, ("id", "test_id", "name"))
    if not isinstance(test_id, str) or not test_id.strip():
        raise JunitError("test case id must be a non-empty string")
    _check_xml_text(test_id, f"test case id {test_id!r}")
    status_value = _field(item, ("status", "outcome", "result"))
    if status_value is None:
        raise JunitError(f"test case {test_id!r} is missing a status")
    status_name = getattr(status_value, "value", status_value)
    status = _STATUS_ALIASES.get(str(status_name).strip().lower())
    if status is None:
        raise JunitError(f"test case {test_id!r} has an unknown status: {status_value!r}")
    duration = _number(
        _field(item, ("duration", "time", "duration_s"), 0.0),
        f"duration for {test_id!r}",
    )
    message = _field(item, ("message", "detail", "output"), "")
    if message is None:
        message = ""
    elif not isinstance(message, str):
        message = str(message)
    _check_xml_text(message, f"message for {test_id!r}")
    return {"id": test_id, "status": status, "duration": duration, "message": message}


def _normalize_results(results: object) -> list[dict[str, Any]]:
    if isinstance(results, Mapping):
        for key in ("testcases", "results", "cases"):
            if key in results:
                results = results[key]
                break
        else:
            if any(key in results for key in ("id", "test_id", "name")):
                results = [results]
            else:
                raise JunitError("results mapping must contain testcases")
    if isinstance(results, (str, bytes, bytearray)):
        raise JunitError("results must be an iterable of test cases")
    try:
        iterator = iter(results)  # type: ignore[arg-type]
    except TypeError as exc:
        raise JunitError("results must be an iterable of test cases") from exc

    normalized = [_normalize_case(item) for item in iterator]
    counts = Counter(case["id"] for case in normalized)
    duplicates = sorted(test_id for test_id, count in counts.items() if count > 1)
    if duplicates:
        raise JunitError("duplicate test ids: " + ", ".join(duplicates))
    return sorted(normalized, key=lambda case: case["id"])


def _classname(test_id: str) -> str:
    prefix, separator, _ = test_id.rpartition(".")
    return prefix if separator else ""


def build_junit(results: object, *, suite_name: str = "tests") -> str:
    """Return canonical JUnit XML for ``results`` as UTF-8 text.

    Each result may be a mapping or an object with ``id``, ``status``,
    ``duration`` and ``message`` attributes.  Statuses are ``passed``,
    ``failed``, ``error`` and ``skipped`` (common aliases are accepted).
    """

    if not isinstance(suite_name, str) or not suite_name.strip():
        raise JunitError("suite_name must be a non-empty string")
    _check_xml_text(suite_name, "suite_name")
    cases = _normalize_results(results)
    failures = sum(1 for case in cases if case["status"] == FAILED)
    errors = sum(1 for case in cases if case["status"] == ERROR)
    skipped = sum(1 for case in cases if case["status"] == SKIPPED)
    total_time = math.fsum(case["duration"] for case in cases)
    if not math.isfinite(total_time):
        raise JunitError("total duration must be finite")
    counters = {
        "tests": str(len(cases)),
        "failures": str(failures),
        "errors": str(errors),
        "skipped": str(skipped),
        "time": _format_seconds(total_time),
    }

    root = ET.Element("testsuites", counters)
    suite = ET.SubElement(root, "testsuite", {"name": suite_name, **counters})
    for case in cases:
        element = ET.SubElement(
            suite,
            "testcase",
            {
                "classname": _classname(case["id"]),
                "name": case["id"],
                "time": _format_seconds(case["duration"]),
            },
        )
        if case["status"] == FAILED:
            outcome = ET.SubElement(element, "failure", {"message": case["message"]})
        elif case["status"] == ERROR:
            outcome = ET.SubElement(element, "error", {"message": case["message"]})
        elif case["status"] == SKIPPED:
            outcome = ET.SubElement(element, "skipped", {"message": case["message"]})
        else:
            continue
        if case["message"]:
            outcome.text = case["message"]

    body = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + body + "\n"


def build_junit_bytes(results: object, *, suite_name: str = "tests") -> bytes:
    """Return :func:`build_junit` output encoded as UTF-8 bytes."""

    return build_junit(results, suite_name=suite_name).encode("utf-8")


def _read_source(source: object) -> bytes:
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if isinstance(source, os.PathLike):
        path = Path(source)
    elif isinstance(source, str):
        if source.lstrip().startswith("<"):
            return source.encode("utf-8")
        path = Path(source)
    else:
        raise JunitError("parse_junit source must be a path, XML text, or XML bytes")
    try:
        return path.read_bytes()
    except OSError as exc:
        raise JunitError(f"cannot read junit xml: {path}: {exc}") from exc


def _declared_count(element: ET.Element, name: str) -> int:
    raw = element.get(name)
    if raw is None:
        return 0
    try:
        value = int(raw.strip())
    except (TypeError, ValueError) as exc:
        raise JunitError(f"invalid {name} counter: {raw!r}") from exc
    if value < 0:
        raise JunitError(f"{name} counter must not be negative")
    return value


def _element_time(element: ET.Element, label: str) -> None:
    raw = element.get("time")
    if raw is None or not raw.strip():
        return
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise JunitError(f"invalid {label} time: {raw!r}") from exc
    if not math.isfinite(value):
        raise JunitError(f"{label} time must be finite")
    if value < 0:
        raise JunitError(f"{label} time must not be negative")


def _case_outcome(case: ET.Element) -> ET.Element | None:
    outcomes = [
        child for child in list(case) if _local_name(child.tag) in _OUTCOME_TAGS
    ]
    if len(outcomes) > 1:
        raise JunitError("testcase has multiple outcome elements")
    return outcomes[0] if outcomes else None


def _case_id(case: ET.Element) -> str:
    explicit = case.get("id")
    if explicit is not None:
        if not explicit.strip():
            raise JunitError("testcase id must be a non-empty string")
        return explicit
    name = case.get("name")
    if name is None or not name.strip():
        raise JunitError("testcase name must be a non-empty string")
    classname = case.get("classname") or case.get("class") or ""
    if classname and classname != name and not name.startswith(classname + "."):
        return f"{classname}.{name}"
    return name


def _case_record(case: ET.Element) -> dict[str, Any]:
    test_id = _case_id(case)
    outcome = _case_outcome(case)
    status = PASSED
    message = ""
    if outcome is not None:
        tag = _local_name(outcome.tag)
        if tag == "failure":
            status = FAILED
        elif tag == "error":
            status = ERROR
        else:
            status = SKIPPED
        message = outcome.text or outcome.get("message", "")
    raw_time = case.get("time")
    if raw_time is None or not raw_time.strip():
        duration = 0.0
    else:
        try:
            duration = float(raw_time)
        except (TypeError, ValueError) as exc:
            raise JunitError(f"invalid duration for {test_id!r}: {raw_time!r}") from exc
        if not math.isfinite(duration):
            raise JunitError(f"duration for {test_id!r} must be finite")
        if duration < 0:
            raise JunitError(f"duration for {test_id!r} must not be negative")
    return {
        "id": test_id,
        "status": status,
        "duration": duration,
        "message": message,
    }


def _count_records(records: Iterable[dict[str, Any]]) -> dict[str, int]:
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for record in records:
        counts["tests"] += 1
        if record["status"] == FAILED:
            counts["failures"] += 1
        elif record["status"] == ERROR:
            counts["errors"] += 1
        elif record["status"] == SKIPPED:
            counts["skipped"] += 1
    return counts


def _validate_counter_match(
    element: ET.Element,
    counts: Mapping[str, int],
    label: str,
) -> None:
    for name in _COUNTER_NAMES:
        declared = _declared_count(element, name)
        actual = counts[name]
        if declared != actual:
            raise JunitError(
                f"{label} {name} counter {declared} does not match "
                f"{actual} testcase entries"
            )


def parse_junit(
    source: object,
    total_count: int | None = None,
    *,
    expected_total: int | None = None,
    expected_count: int | None = None,
    expected_ids: Iterable[str] | None = None,
) -> JunitReport:
    """Parse and validate a JUnit XML document.

    ``source`` may be a filesystem path, XML text, or XML bytes.  Suite and
    root counters must agree with the testcase entries, IDs must be unique,
    XML must be well formed, and durations must be finite and non-negative.
    Optional expected counts/IDs fail closed when they disagree.
    """

    data = _read_source(source)
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise JunitParseError(f"malformed junit xml: {exc}") from exc

    root_tag = _local_name(root.tag)
    if root_tag not in {"testsuites", "testsuite"}:
        raise JunitError(f"unexpected junit root element: {root_tag!r}")

    suite_elements = [
        element for element in root.iter() if _local_name(element.tag) == "testsuite"
    ]
    case_elements = [
        element for element in root.iter() if _local_name(element.tag) == "testcase"
    ]
    if root_tag == "testsuites" and case_elements and not suite_elements:
        raise JunitError("testcase entries must be inside a testsuite")

    records = [_case_record(case) for case in case_elements]
    counts = _count_records(records)

    for suite in suite_elements:
        suite_cases = [
            element for element in suite.iter() if _local_name(element.tag) == "testcase"
        ]
        suite_records = [_case_record(case) for case in suite_cases]
        suite_counts = _count_records(suite_records)
        name = suite.get("name") or "testsuite"
        _validate_counter_match(suite, suite_counts, f"testsuite {name!r}")
        _element_time(suite, f"testsuite {name!r}")

    if root_tag == "testsuites":
        if any(root.get(name) is not None for name in _COUNTER_NAMES):
            _validate_counter_match(root, counts, "testsuites")
        _element_time(root, "testsuites")

    ids = [record["id"] for record in records]
    duplicate_counts = Counter(ids)
    duplicates = sorted(test_id for test_id, count in duplicate_counts.items() if count > 1)
    if duplicates:
        raise JunitError("duplicate test ids: " + ", ".join(duplicates))

    expected_totals = [
        value
        for value in (total_count, expected_total, expected_count)
        if value is not None
    ]
    for expected in expected_totals:
        if isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
            raise JunitError("expected total count must be a non-negative integer")
    if len(set(expected_totals)) > 1:
        raise JunitError("conflicting expected total counts")
    if expected_totals and expected_totals[0] != len(records):
        raise JunitError(
            f"expected {expected_totals[0]} testcases but found {len(records)}"
        )

    if expected_ids is not None:
        if isinstance(expected_ids, (str, bytes)):
            raise JunitError("expected_ids must be an iterable of test ids")
        expected = list(expected_ids)
        if not all(isinstance(item, str) for item in expected):
            raise JunitError("expected_ids must contain strings")
        if len(set(expected)) != len(expected):
            raise JunitError("expected_ids must be unique")
        missing = sorted(set(expected) - set(ids))
        unexpected = sorted(set(ids) - set(expected))
        if missing or unexpected:
            details = []
            if missing:
                details.append("missing: " + ", ".join(missing))
            if unexpected:
                details.append("unexpected: " + ", ".join(unexpected))
            raise JunitError("test id mismatch (" + "; ".join(details) + ")")

    suite_reports = []
    for suite in suite_elements:
        suite_reports.append(
            {
                "name": suite.get("name") or "",
                "tests": _declared_count(suite, "tests"),
                "failures": _declared_count(suite, "failures"),
                "errors": _declared_count(suite, "errors"),
                "skipped": _declared_count(suite, "skipped"),
            }
        )

    report = JunitReport(
        tests=len(records),
        total_count=len(records),
        passed=len(records) - counts["failures"] - counts["errors"] - counts["skipped"],
        failures=counts["failures"],
        errors=counts["errors"],
        skipped=counts["skipped"],
        testcases=records,
        results=records,
        cases=records,
        suites=suite_reports,
    )
    return report


__all__ = [
    "ERROR",
    "FAILED",
    "JunitError",
    "JunitParseError",
    "JunitReport",
    "JunitValidationError",
    "PASSED",
    "SKIPPED",
    "build_junit",
    "build_junit_bytes",
    "parse_junit",
]