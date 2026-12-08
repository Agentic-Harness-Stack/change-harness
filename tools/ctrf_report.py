#!/usr/bin/env python3
"""Validate CTRF reports and convert JUnit XML to CTRF.

CTRF (Common Test Report Format) is an open JSON standard for test results. This
tool is an evidence helper: it validates the shape and converts the JUnit XML
that the gate already consumes into CTRF for consumers that prefer the JSON
format. It never decides admission.

Examples::

    python3 tools/ctrf_report.py validate --report /tmp/report.json
    python3 tools/ctrf_report.py from-junit --junit /tmp/junit.xml --out /tmp/report.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

CTRF_SPEC_VERSION = "0.3.0"
STATUSES = frozenset({"passed", "failed", "skipped", "pending", "other"})
_SEMVER = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")


class ReportError(RuntimeError):
    """The report cannot be read, parsed, or validated."""


def _int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ReportError(f"{name} must be a non-negative integer")
    return value


def _number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ReportError(f"{name} must be a non-negative number")
    return float(value)


def validate(document: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(document, Mapping):
        return ["report must be a JSON object"]
    if document.get("reportFormat") != "CTRF":
        errors.append("reportFormat must be 'CTRF'")
    spec = document.get("specVersion")
    if not isinstance(spec, str) or _SEMVER.fullmatch(spec) is None:
        errors.append("specVersion must be semver MAJOR.MINOR.PATCH")
    results = document.get("results")
    if not isinstance(results, Mapping):
        return errors + ["results must be an object"]
    tool = results.get("tool")
    if not isinstance(tool, Mapping) or not isinstance(tool.get("name"), str) or not tool["name"].strip():
        errors.append("results.tool.name must be a non-empty string")
    summary = results.get("summary")
    tests = results.get("tests")
    if not isinstance(tests, list):
        errors.append("results.tests must be a list")
        tests = []
    counts = {status: 0 for status in STATUSES}
    for index, test in enumerate(tests):
        if not isinstance(test, Mapping):
            errors.append(f"results.tests[{index}] must be an object")
            continue
        name = test.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"results.tests[{index}].name must be a non-empty string")
        status = test.get("status")
        if status not in STATUSES:
            errors.append(f"results.tests[{index}].status is invalid")
        else:
            counts[status] += 1
        if "duration" in test:
            try:
                _number(test["duration"], f"results.tests[{index}].duration")
            except ReportError as exc:
                errors.append(str(exc))
    if not isinstance(summary, Mapping):
        return errors + ["results.summary must be an object"]
    required = ("tests", "passed", "failed", "skipped", "pending", "other", "start", "stop")
    parsed: dict[str, int] = {}
    for key in required:
        try:
            parsed[key] = _int(summary.get(key), f"results.summary.{key}")
        except ReportError as exc:
            errors.append(str(exc))
    if len(parsed) == len(required):
        if parsed["tests"] != len(tests):
            errors.append("summary.tests does not match the test list length")
        expected = {
            "passed": counts["passed"],
            "failed": counts["failed"],
            "skipped": counts["skipped"],
            "pending": counts["pending"],
            "other": counts["other"],
        }
        for key, value in expected.items():
            if parsed[key] != value:
                errors.append(f"summary.{key} does not match the test list")
        if parsed["stop"] < parsed["start"]:
            errors.append("summary.stop must be >= summary.start")
    return errors


def _message(element: ET.Element | None) -> tuple[str, str]:
    if element is None:
        return "", ""
    message = element.get("message") or ""
    text = element.text or ""
    return message, text


def from_junit(path: Path, tool: str = "junit", timestamp: str | None = None) -> dict[str, Any]:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ReportError(f"cannot parse JUnit XML: {exc}") from exc
    cases = list(root.iter("testcase"))
    tests: list[dict[str, Any]] = []
    counts = {status: 0 for status in STATUSES}
    total_ms = 0.0
    for case in cases:
        name = case.get("name") or "unnamed"
        classname = case.get("classname")
        full_name = f"{classname}.{name}" if classname else name
        try:
            duration_ms = float(case.get("time") or 0) * 1000.0
        except ValueError:
            duration_ms = 0.0
        total_ms += duration_ms
        failure = case.find("failure")
        error = case.find("error")
        skipped = case.find("skipped")
        if failure is not None or error is not None:
            status = "failed"
            message, trace = _message(failure if failure is not None else error)
        elif skipped is not None:
            status = "skipped"
            message, trace = _message(skipped)
        else:
            status = "passed"
            message, trace = "", ""
        counts[status] += 1
        item: dict[str, Any] = {
            "name": full_name,
            "status": status,
            "duration": round(duration_ms, 3),
        }
        if message:
            item["message"] = message
        if trace:
            item["trace"] = trace
        tests.append(item)
    if timestamp is None:
        stop = int(datetime.now(UTC).timestamp() * 1000)
    else:
        stop = int(datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp() * 1000)
    start = max(0, stop - int(total_ms))
    return {
        "reportFormat": "CTRF",
        "specVersion": CTRF_SPEC_VERSION,
        "timestamp": datetime.fromtimestamp(stop / 1000, UTC).isoformat().replace("+00:00", "Z"),
        "generatedBy": "change-harness/tools/ctrf_report.py",
        "results": {
            "tool": {"name": tool},
            "summary": {
                "tests": len(tests),
                "passed": counts["passed"],
                "failed": counts["failed"],
                "skipped": counts["skipped"],
                "pending": counts["pending"],
                "other": counts["other"],
                "start": start,
                "stop": stop,
            },
            "tests": tests,
        },
    }


def _emit(document: Mapping[str, Any], out: Path | None) -> None:
    text = json.dumps(document, indent=2, sort_keys=True) + "\n"
    if out is not None:
        out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    validate_cmd = sub.add_parser("validate", help="validate a CTRF JSON report")
    validate_cmd.add_argument("--report", type=Path, required=True)
    validate_cmd.add_argument("--json", action="store_true")
    convert = sub.add_parser("from-junit", help="convert JUnit XML to CTRF")
    convert.add_argument("--junit", type=Path, required=True)
    convert.add_argument("--out", type=Path)
    convert.add_argument("--tool", default="junit")
    convert.add_argument("--timestamp", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            document = json.loads(args.report.read_text(encoding="utf-8"))
            errors = validate(document)
            if args.json:
                _emit({"ok": not errors, "errors": errors, "report": str(args.report)}, None)
            else:
                if errors:
                    for error in errors:
                        sys.stderr.write(f"ctrf: {error}\n")
                else:
                    sys.stdout.write(f"CTRF report ok: {args.report}\n")
            return 0 if not errors else 1
        document = from_junit(args.junit, args.tool, args.timestamp)
        _emit(document, args.out)
        return 0
    except (OSError, json.JSONDecodeError, ReportError) as exc:
        sys.stderr.write(f"ctrf: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
