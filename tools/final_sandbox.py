#!/usr/bin/env python
"""Offline final-state sandbox orchestrator for the local evidence matrices.

The tool combines two already-sanitized reports:

* a base-ref sandbox report produced by ``tools/base_ref_sandbox.py`` (the
  GitHub-shaped local overlay run), and
* a GitLab sandbox report produced by ``tools/gitlab_sandbox.py`` (the local
  GitLab matrix, or one fixture run).

It requires both reports to pass, checks digest parity where the two reports
describe the same inputs, requires the R3 rehearsal, C0 blocking, negative,
replay-refusal, and sanitization evidence, and writes one deterministic JSON
verdict. It reads only the two report files, never calls the network, never
runs a test command, and never writes outside its own stdout.

This is local evidence only. It does not isolate a test command at the OS
level, does not prove a live GitHub or GitLab run, and is not a merge
authority.

Usage::

    PYTHONPATH=src .venv/bin/python tools/final_sandbox.py \
        --base-report base-report.json \
        --gitlab-report gitlab-report.json \
        --json --require-pass

Exit codes: ``0`` when inspection completed (pass or fail), ``1`` with
``--require-pass`` when the combined result is not ok, and ``2`` when either
report is missing or malformed.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

SCHEMA = "change-harness/final-sandbox/v0.1"
MODE = "final-matrix"
BASE_SCHEMA_PREFIX = "change-harness/base-ref-sandbox/"
GITLAB_SCHEMA_PREFIX = "change-harness/gitlab-sandbox/"
MAX_REPORT_BYTES = 8 * 1024 * 1024
DIGEST_KEYS = (
    "base_digest",
    "head_digest",
    "test_digest",
    "environment_digest",
    "output_digest",
    "result_digest",
)
C0_CASE = "status_c0"
STATUS_CASES = ("status_fail", "status_unknown")
NEGATIVE_EXPECTATIONS = {
    "failing_head": "fail",
    "test_deletion": "pass",
    "test_tamper": "pass",
    "timeout": "timed_out",
    "replay_duplicate": "duplicate",
    "symlink_and_absolute_overlay": "rejected",
    "webhook_token_failure": "rejected",
    "webhook_malformed_project": "rejected",
    "webhook_malformed_sha": "rejected",
}
R3_SUPPORT_CASES = ("sandbox_positive", "status_pass")
SECRET_MARKERS = (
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
    "REPLACE_WITH",
)
SENSITIVE_KEYS = frozenset(
    {
        "token",
        "secret",
        "password",
        "private_key",
        "api_key",
        "access_token",
        "client_secret",
        "authorization",
    }
)
REDACTED_VALUES = frozenset(
    {"not read", "<redacted-token>", "redacted", "***", "not set", "none"}
)
_DIGEST = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_TRAVERSAL = re.compile(r"(?:^|[\\/])\.\.(?:[\\/]|$)")
_ABSOLUTE_MARKERS = (
    "/tmp/",
    "/var/folders/",
    "/private/var/",
    "/home/",
    "/users/",
    "appdata\\",
    "file://",
)


class FinalSandboxError(ValueError):
    """A report is missing, malformed, or cannot be inspected safely."""


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _normalized_digest(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = _DIGEST.fullmatch(value.strip())
    if match is None:
        return None
    return match.group(1).lower()


def _digest_value(mapping: Mapping[str, Any], key: str, label: str) -> str:
    value = _normalized_digest(mapping.get(key))
    if value is None:
        raise FinalSandboxError(
            f"{label} field {key} must be a 64-character sha256 hex string"
        )
    return value


def _nested(mapping: Mapping[str, Any], path: Sequence[str]) -> Any:
    current: Any = mapping
    for key in path:
        if not isinstance(current, Mapping) or key not in current:
            return None
        current = current[key]
    return current


def _base_ref_module() -> Any:
    path = Path(__file__).resolve().parents[1] / "tools" / "base_ref_sandbox.py"
    spec = importlib.util.spec_from_file_location(
        "final_sandbox_base_ref", path
    )
    if spec is None or spec.loader is None:
        raise FinalSandboxError("the base-ref sandbox module is unavailable")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except (OSError, ValueError) as exc:
        raise FinalSandboxError(
            "the base-ref sandbox module could not be loaded"
        ) from exc
    return module


def _load_report(value: Any, label: str) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if not isinstance(value, (str, Path)):
        raise FinalSandboxError(f"{label} must be a path or a JSON object")
    path = Path(value).expanduser()
    if path.is_symlink():
        raise FinalSandboxError(f"{label} must not be a symlink")
    if not path.is_file():
        raise FinalSandboxError(f"{label} does not exist")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise FinalSandboxError(f"{label} could not be read") from exc
    if size > MAX_REPORT_BYTES:
        raise FinalSandboxError(f"{label} is too large")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise FinalSandboxError(f"{label} could not be read") from exc
    try:
        document = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError) as exc:
        raise FinalSandboxError(f"{label} is not valid JSON") from exc
    if not isinstance(document, dict):
        raise FinalSandboxError(f"{label} must be a JSON object")
    return document


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise FinalSandboxError(f"{label} must be a JSON object")
    return value


def _require_bool(mapping: Mapping[str, Any], key: str, label: str) -> bool:
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise FinalSandboxError(f"{label} field {key} must be a boolean")
    return value


def _require_count(mapping: Mapping[str, Any], key: str, label: str) -> int:
    value = mapping.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise FinalSandboxError(
            f"{label} field {key} must be a non-negative integer"
        )
    return value


def _validate_case(case: Any, index: int) -> Mapping[str, Any]:
    label = f"gitlab report case {index}"
    case = _require_mapping(case, label)
    case_id = case.get("id")
    if not isinstance(case_id, str) or not case_id.strip():
        raise FinalSandboxError(f"{label} field id must be a non-empty string")
    for key in ("category", "expected", "observed"):
        if not isinstance(case.get(key), str):
            raise FinalSandboxError(
                f"{label} ({case_id}) field {key} must be a string"
            )
    _require_bool(case, "ok", f"{label} ({case_id})")
    _require_bool(case, "skipped", f"{label} ({case_id})")
    _require_mapping(case.get("checks"), f"{label} ({case_id}) checks")
    _require_mapping(case.get("evidence"), f"{label} ({case_id}) evidence")
    reason = case.get("reason")
    if reason is not None and not isinstance(reason, str):
        raise FinalSandboxError(
            f"{label} ({case_id}) field reason must be a string or null"
        )
    return case


def _validate_base_report(report: Any) -> Mapping[str, Any]:
    report = _require_mapping(report, "base report")
    schema = report.get("schema")
    if not isinstance(schema, str) or not schema.startswith(BASE_SCHEMA_PREFIX):
        raise FinalSandboxError("base report has an unknown schema")
    for key in (
        "ok",
        "passed",
        "ran",
        "timed_out",
        "duplicate",
        "replayed",
        "digest_mismatch",
        "network",
        "secrets",
    ):
        _require_bool(report, key, "base report")
    exit_code = report.get("exit_code")
    if exit_code is not None and (
        not isinstance(exit_code, int) or isinstance(exit_code, bool)
    ):
        raise FinalSandboxError(
            "base report field exit_code must be an integer or null"
        )
    if report.get("provider") != "base-ref":
        raise FinalSandboxError("base report provider must be base-ref")
    if report.get("hidden_suite") != "disabled":
        raise FinalSandboxError("base report hidden_suite must be disabled")
    for key in DIGEST_KEYS:
        _digest_value(report, key, "base report")
    reasons = report.get("reasons")
    if not isinstance(reasons, list) or not all(
        isinstance(item, str) for item in reasons
    ):
        raise FinalSandboxError("base report field reasons must be a string list")
    replay = report.get("replay")
    if replay is not None and not isinstance(replay, Mapping):
        raise FinalSandboxError("base report field replay must be an object")
    return report


def _validate_gitlab_report(report: Any) -> Mapping[str, Any]:
    report = _require_mapping(report, "gitlab report")
    schema = report.get("schema")
    if not isinstance(schema, str) or not schema.startswith(GITLAB_SCHEMA_PREFIX):
        raise FinalSandboxError("gitlab report has an unknown schema")
    _require_bool(report, "ok", "gitlab report")
    _require_bool(report, "network", "gitlab report")
    _require_bool(report, "secrets", "gitlab report")
    mode = report.get("mode")
    if mode not in {"matrix", "fixture"}:
        raise FinalSandboxError("gitlab report mode must be matrix or fixture")
    reasons = report.get("reasons")
    if not isinstance(reasons, list) or not all(
        isinstance(item, str) for item in reasons
    ):
        raise FinalSandboxError(
            "gitlab report field reasons must be a string list"
        )
    if mode == "matrix":
        matrix = _require_mapping(report.get("matrix"), "gitlab report matrix")
        _require_bool(matrix, "ok", "gitlab report matrix")
        for key in ("total", "passed", "failed", "skipped"):
            _require_count(matrix, key, "gitlab report matrix")
        cases = matrix.get("cases")
        if not isinstance(cases, list):
            raise FinalSandboxError(
                "gitlab report matrix field cases must be a list"
            )
        for index, case in enumerate(cases):
            _validate_case(case, index)
        digests = _require_mapping(
            report.get("digests"), "gitlab report digests"
        )
        for key in ("matrix", "protected_variables", "result"):
            _digest_value(digests, key, "gitlab report digests")
        _require_mapping(
            report.get("protected_variables"),
            "gitlab report protected_variables",
        )
        return report
    sandbox = _require_mapping(report.get("sandbox"), "gitlab report sandbox")
    for key in DIGEST_KEYS:
        _digest_value(sandbox, key, "gitlab report sandbox")
    digests = _require_mapping(report.get("digests"), "gitlab report digests")
    for key in ("sandbox", "result"):
        _digest_value(digests, key, "gitlab report digests")
    decision = _require_mapping(report.get("decision"), "gitlab report decision")
    _require_mapping(
        report.get("commit_status"), "gitlab report commit_status"
    )
    if not isinstance(decision.get("verdict"), str):
        raise FinalSandboxError(
            "gitlab report decision field verdict must be a string"
        )
    return report


def _iter_strings(
    value: Any, trail: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], str]]:
    if isinstance(value, str):
        yield trail, value
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key)
            yield trail + (key_text,), key_text
            yield from _iter_strings(item, trail + (key_text,))
        return
    if isinstance(value, Sequence) and not isinstance(
        value, (str, bytes, bytearray)
    ):
        for index, item in enumerate(value):
            yield from _iter_strings(item, trail + (str(index),))


def _iter_sensitive_values(
    value: Any, trail: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], str]]:
    if isinstance(value, Mapping):
        for key, item in value.items():
            key_text = str(key)
            if (
                key_text.lower() in SENSITIVE_KEYS
                and isinstance(item, str)
                and item.strip()
                and item.strip().lower() not in REDACTED_VALUES
            ):
                yield trail + (key_text,), item
            yield from _iter_sensitive_values(item, trail + (key_text,))
        return
    if isinstance(value, Sequence) and not isinstance(
        value, (str, bytes, bytearray)
    ):
        for index, item in enumerate(value):
            yield from _iter_sensitive_values(item, trail + (str(index),))


def _looks_unsafe_path(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    if _TRAVERSAL.search(text):
        return True
    lowered = text.lower()
    if lowered.startswith(
        (
            "http://",
            "https://",
            "data:",
            "mailto:",
            "sha256:",
            "git+https://",
            "ssh://",
        )
    ):
        return False
    if "/-/merge_requests/" in text:
        if text.startswith("/"):
            return any(marker in lowered for marker in _ABSOLUTE_MARKERS)
        return False
    if text.startswith(("/", "\\", "~")):
        return True
    if _WINDOWS_ABSOLUTE.match(text):
        return True
    return any(marker in lowered for marker in _ABSOLUTE_MARKERS)


def _scan_safety(
    report: Mapping[str, Any], label: str
) -> tuple[list[str], list[str]]:
    paths: list[str] = []
    secrets: list[str] = []
    for trail, text in _iter_strings(report):
        location = ".".join(trail) or "<root>"
        if _looks_unsafe_path(text):
            paths.append(f"{label}.{location}")
        upper = text.upper()
        if any(marker in upper for marker in SECRET_MARKERS):
            secrets.append(f"{label}.{location}")
    for trail, text in _iter_sensitive_values(report):
        location = ".".join(trail) or "<root>"
        upper = text.upper()
        if not any(marker in upper for marker in SECRET_MARKERS):
            secrets.append(f"{label}.{location}")
    return sorted(set(paths)), sorted(set(secrets))


def _case(
    case_id: str,
    category: str,
    expected: str,
    observed: str,
    checks: Mapping[str, bool],
    *,
    evidence: Mapping[str, Any] | None = None,
    reason: str | None = None,
    skipped: bool = False,
    ok_override: bool | None = None,
) -> dict[str, Any]:
    ok = bool(checks) and all(value is True for value in checks.values())
    if ok_override is not None:
        ok = ok_override
    if not ok and reason is None:
        failed = [name for name, value in checks.items() if value is not True]
        reason = "failed checks: " + ", ".join(failed)
    return {
        "id": case_id,
        "category": category,
        "expected": expected,
        "observed": observed if ok else "unexpected",
        "ok": ok,
        "skipped": skipped,
        "checks": dict(checks),
        "evidence": dict(evidence or {}),
        "reason": reason,
    }


def _case_map(cases: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    mapping: dict[str, Mapping[str, Any]] = {}
    for case in cases:
        case_id = str(case["id"])
        if case_id in mapping:
            raise FinalSandboxError(
                "gitlab report contains duplicate case ids"
            )
        mapping[case_id] = case
    return mapping


def _case_digests(
    case: Mapping[str, Any] | None, label: str
) -> dict[str, str] | None:
    if case is None:
        return None
    evidence = case.get("evidence")
    if not isinstance(evidence, Mapping):
        raise FinalSandboxError(f"{label} evidence must be an object")
    values: dict[str, str] = {}
    for key in DIGEST_KEYS:
        value = _normalized_digest(evidence.get(key))
        if value is None:
            raise FinalSandboxError(
                f"{label} evidence field {key} must be a 64-character "
                "sha256 hex string"
            )
        values[key] = value
    return values


def _status_record_digest(evidence: Mapping[str, Any]) -> str | None:
    status = evidence.get("commit_status")
    if not isinstance(status, Mapping):
        return None
    record = {
        "state": status.get("state"),
        "name": status.get("name"),
        "sha": status.get("sha"),
        "target_url": status.get("target_url"),
        "description": status.get("description"),
    }
    return _digest(record)


def _decision_record_digest(evidence: Mapping[str, Any]) -> str | None:
    decision = evidence.get("decision")
    if not isinstance(decision, Mapping):
        return None
    record = {
        "verdict": decision.get("verdict"),
        "risk": decision.get("risk"),
        "reasons": decision.get("reasons"),
        "evidence_digests": decision.get("evidence_digests"),
    }
    return _digest(record)


def _base_alias_checks(base: Mapping[str, Any]) -> dict[str, bool]:
    aliases: dict[str, tuple[Sequence[str], ...]] = {
        "base_digest": (
            ("base", "digest"),
            ("base", "tree_digest"),
            ("base_tree_digest",),
            ("digests", "base"),
        ),
        "head_digest": (
            ("head", "digest"),
            ("head", "tree_digest"),
            ("head_tree_digest",),
            ("digests", "head"),
        ),
        "test_digest": (
            ("test_file_digest",),
            ("test_files_digest",),
            ("test_files", "digest"),
            ("digests", "test"),
            ("digests", "test_file"),
        ),
        "environment_digest": (
            ("environment", "digest"),
            ("digests", "environment"),
        ),
        "output_digest": (
            ("output", "sha256"),
            ("digests", "output"),
        ),
        "result_digest": (
            ("digests", "result"),
        ),
    }
    checks: dict[str, bool] = {}
    for key, paths in aliases.items():
        expected = _normalized_digest(base.get(key))
        for path in paths:
            value = _nested(base, path)
            if value is None:
                continue
            checks[f"{key}_matches_{'_'.join(path)}"] = (
                _normalized_digest(value) == expected
            )
    return checks


def _parity(
    base: Mapping[str, Any],
    gitlab: Mapping[str, Any],
    cases: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, bool], dict[str, Any]]:
    checks: dict[str, bool] = {}
    base_digests = {key: _digest_value(base, key, "base report") for key in DIGEST_KEYS}
    checks.update(_base_alias_checks(base))
    module = _base_ref_module()
    try:
        recomputed = module.result_digest(base)
    except (ValueError, TypeError):
        recomputed = None
    checks["base_result_digest_binds_evidence"] = (
        recomputed == base_digests["result_digest"]
    )

    mode = str(gitlab.get("mode"))
    positive = cases.get("sandbox_positive")
    deletion = cases.get("test_deletion")
    tamper = cases.get("test_tamper")
    positive_digests = _case_digests(positive, "sandbox_positive")
    deletion_digests = _case_digests(deletion, "test_deletion")
    tamper_digests = _case_digests(tamper, "test_tamper")
    if positive_digests is not None:
        checks["sandbox_positive_passed"] = (
            positive is not None
            and positive["ok"] is True
            and positive["evidence"].get("ok") is True
            and positive["evidence"].get("passed") is True
            and positive["evidence"].get("ran") is True
        )
    if positive_digests is not None and deletion_digests is not None:
        checks["test_deletion_test_digest_parity"] = (
            deletion_digests["test_digest"] == positive_digests["test_digest"]
        )
        checks["test_deletion_output_digest_parity"] = (
            deletion_digests["output_digest"] == positive_digests["output_digest"]
        )
        checks["test_deletion_head_digest_differs"] = (
            deletion_digests["head_digest"] != positive_digests["head_digest"]
        )
    if positive_digests is not None and tamper_digests is not None:
        checks["test_tamper_test_digest_parity"] = (
            tamper_digests["test_digest"] == positive_digests["test_digest"]
        )
        checks["test_tamper_output_digest_parity"] = (
            tamper_digests["output_digest"] == positive_digests["output_digest"]
        )
        checks["test_tamper_head_digest_differs"] = (
            tamper_digests["head_digest"] != positive_digests["head_digest"]
        )

    if mode == "matrix":
        matrix = gitlab["matrix"]
        matrix_cases = list(matrix["cases"])
        digests = gitlab["digests"]
        stored_matrix = _digest_value(digests, "matrix", "gitlab report digests")
        stored_variables = _digest_value(
            digests, "protected_variables", "gitlab report digests"
        )
        stored_result = _digest_value(digests, "result", "gitlab report digests")
        checks["gitlab_matrix_digest_binds_cases"] = (
            stored_matrix == _digest(matrix_cases)
        )
        checks["gitlab_variables_digest_binds_model"] = (
            stored_variables == _digest(gitlab["protected_variables"])
        )
        expected_reasons = [
            f"{case['id']}: {case['reason']}"
            for case in matrix_cases
            if case["ok"] is not True
        ]
        checks["gitlab_reasons_match_failed_cases"] = (
            list(gitlab.get("reasons", [])) == expected_reasons
        )
        result_payload = {
            "schema": gitlab.get("schema"),
            "mode": gitlab.get("mode"),
            "matrix_digest": stored_matrix,
            "protected_variables_digest": stored_variables,
            "matrix_ok": matrix.get("ok"),
            "reasons": gitlab.get("reasons"),
            "network": gitlab.get("network"),
            "secrets": gitlab.get("secrets"),
        }
        checks["gitlab_result_digest_binds_report"] = (
            stored_result == _digest(result_payload)
        )
        checks["gitlab_counts_match_cases"] = (
            matrix["total"] == len(matrix_cases)
            and matrix["passed"]
            + matrix["failed"]
            + matrix["skipped"]
            == matrix["total"]
        )
        for case_id in ("status_pass", *STATUS_CASES, C0_CASE):
            case = cases.get(case_id)
            if case is None:
                continue
            evidence = case["evidence"]
            checks[f"{case_id}_decision_digest"] = (
                _decision_record_digest(evidence) == evidence.get("decision", {}).get("digest")
                if isinstance(evidence.get("decision"), Mapping)
                else False
            )
            checks[f"{case_id}_status_digest"] = (
                _status_record_digest(evidence)
                == evidence.get("commit_status", {}).get("digest")
                if isinstance(evidence.get("commit_status"), Mapping)
                else False
            )

    cross: dict[str, Any] = {
        "compared": False,
        "same_fixture": False,
        "gitlab": {},
    }
    gitlab_digests: dict[str, str] | None = None
    if mode == "fixture":
        sandbox = gitlab["sandbox"]
        gitlab_digests = {
            key: _digest_value(sandbox, key, "gitlab report sandbox")
            for key in DIGEST_KEYS
        }
        cross["compared"] = True
    elif positive_digests is not None:
        cross["same_fixture"] = (
            positive_digests["base_digest"] == base_digests["base_digest"]
            and positive_digests["head_digest"] == base_digests["head_digest"]
        )
        if cross["same_fixture"]:
            gitlab_digests = positive_digests
            cross["compared"] = True
    if gitlab_digests is not None:
        checks["cross_report_schema_parity"] = set(gitlab_digests) == set(DIGEST_KEYS)
        for key in DIGEST_KEYS:
            checks[f"cross_report_{key}"] = (
                gitlab_digests[key] == base_digests[key]
            )
        cross["gitlab"] = dict(gitlab_digests)
    payload = {
        "mode": mode,
        "applicable": cross["compared"],
        "same_fixture": cross["same_fixture"],
        "mismatches": [name for name, ok in checks.items() if ok is not True],
        "base": dict(base_digests),
        "gitlab": cross["gitlab"],
        "matrix_digest": (
            gitlab["digests"].get("matrix") if mode == "matrix" else None
        ),
    }
    return checks, payload


def run_final_matrix(
    base_report: str | Path | Mapping[str, Any],
    gitlab_report: str | Path | Mapping[str, Any],
    *,
    require_r3: bool = True,
) -> dict[str, Any]:
    """Combine a base-ref report and a GitLab report into one matrix.

    ``base_report`` and ``gitlab_report`` may be JSON objects or paths to JSON
    files. Missing or malformed reports raise :class:`FinalSandboxError`; a
    well-formed report that does not satisfy the matrix produces an
    ``ok: false`` report with reasons.
    """

    if not isinstance(require_r3, bool):
        raise FinalSandboxError("require_r3 must be a boolean")
    base = _validate_base_report(_load_report(base_report, "base report"))
    gitlab = _validate_gitlab_report(_load_report(gitlab_report, "gitlab report"))
    mode = str(gitlab["mode"])
    raw_cases = (
        list(gitlab["matrix"]["cases"]) if mode == "matrix" else []
    )
    cases_by_id = _case_map(raw_cases)
    base_digests = {key: _digest_value(base, key, "base report") for key in DIGEST_KEYS}

    base_checks = {
        "ok": base["ok"] is True,
        "passed": base["passed"] is True,
        "ran": base["ran"] is True,
        "exit_zero": base["exit_code"] == 0,
        "not_timed_out": base["timed_out"] is False,
        "not_duplicate": base["duplicate"] is False,
        "not_replayed": base["replayed"] is False,
        "no_digest_mismatch": base["digest_mismatch"] is False,
        "no_reasons": not base["reasons"],
    }
    base_evidence = {
        "schema": base["schema"],
        "result_digest": base_digests["result_digest"],
        "base_digest": base_digests["base_digest"],
        "head_digest": base_digests["head_digest"],
        "test_digest": base_digests["test_digest"],
        "environment_digest": base_digests["environment_digest"],
        "output_digest": base_digests["output_digest"],
    }
    base_case = _case(
        "base_ref_pass",
        "github",
        "pass",
        "pass",
        base_checks,
        evidence=base_evidence,
    )

    if mode == "matrix":
        matrix = gitlab["matrix"]
        required_cases = (*STATUS_CASES, C0_CASE, *NEGATIVE_EXPECTATIONS)
        gitlab_checks = {
            "ok": gitlab["ok"] is True,
            "matrix_ok": matrix["ok"] is True,
            "no_failed_cases": matrix["failed"] == 0,
            "result_passed": gitlab.get("result") == "passed",
            "no_reasons": not gitlab["reasons"],
            "cases_present": bool(raw_cases),
            "counts_consistent": matrix["total"] == len(raw_cases)
            and matrix["passed"] + matrix["failed"] + matrix["skipped"]
            == matrix["total"],
            "required_cases_not_skipped": all(
                cases_by_id.get(case_id) is not None
                and cases_by_id[case_id]["skipped"] is False
                for case_id in required_cases
                if case_id in cases_by_id
            ),
        }
        gitlab_evidence = {
            "mode": mode,
            "matrix_digest": gitlab["digests"]["matrix"],
            "result_digest": gitlab["digests"]["result"],
            "total": matrix["total"],
            "passed": matrix["passed"],
            "failed": matrix["failed"],
            "skipped": matrix["skipped"],
        }
    else:
        sandbox = gitlab["sandbox"]
        decision = gitlab["decision"]
        status = gitlab["commit_status"]
        gitlab_checks = {
            "ok": gitlab["ok"] is True,
            "result_passed": gitlab.get("result") == "passed",
            "no_reasons": not gitlab["reasons"],
            "sandbox_passed": sandbox.get("ok") is True
            and sandbox.get("passed") is True,
            "decision_pass": decision.get("verdict") == "pass",
            "status_success": status.get("state") == "success",
        }
        gitlab_evidence = {
            "mode": mode,
            "sandbox_digest": gitlab["digests"]["sandbox"],
            "result_digest": gitlab["digests"]["result"],
            "decision": decision.get("verdict"),
            "commit_status": status.get("state"),
        }
    gitlab_case = _case(
        "gitlab_evidence_pass",
        "gitlab",
        "pass",
        "pass",
        gitlab_checks,
        evidence=gitlab_evidence,
    )

    status_checks: dict[str, bool] = {}
    for case_id in STATUS_CASES:
        case = cases_by_id.get(case_id)
        status_checks[f"{case_id}_present"] = (
            case is not None and case["skipped"] is False
        )
        if case is None:
            continue
        evidence = case["evidence"]
        decision = evidence.get("decision")
        status = evidence.get("commit_status")
        status_checks[f"{case_id}_ok"] = case["ok"] is True
        if not isinstance(decision, Mapping) or not isinstance(status, Mapping):
            status_checks[f"{case_id}_shape"] = False
            continue
        status_checks[f"{case_id}_shape"] = True
        if case_id == "status_fail":
            status_checks["status_fail_verdict"] = (
                decision.get("verdict") == "fail"
            )
            status_checks["status_fail_state"] = (
                status.get("state") == "failed"
            )
            status_checks["status_fail_blocking"] = (
                status.get("blocking") is True
            )
        else:
            status_checks["status_unknown_verdict"] = (
                decision.get("verdict") == "unknown"
            )
            status_checks["status_unknown_state"] = (
                status.get("state") == "failed"
            )
            status_checks["status_unknown_blocking"] = (
                status.get("blocking") is True
            )
    status_case = _case(
        "status_semantics",
        "gitlab",
        "fail-unknown-blocking",
        "fail-unknown-blocking",
        status_checks,
        evidence={
            "cases": list(STATUS_CASES),
            "present": [case_id for case_id in STATUS_CASES if case_id in cases_by_id],
        },
    )

    status_pass_case = cases_by_id.get("status_pass")
    status_pass_checks: dict[str, bool] = {
        "status_pass_present": (
            status_pass_case is not None
            and status_pass_case["skipped"] is False
        ),
        "status_pass_ok": (
            status_pass_case is not None and status_pass_case["ok"] is True
        ),
    }
    status_pass_evidence: dict[str, Any] = {}
    if status_pass_case is not None:
        evidence = status_pass_case["evidence"]
        decision = evidence.get("decision")
        status = evidence.get("commit_status")
        if isinstance(decision, Mapping) and isinstance(status, Mapping):
            status_pass_checks["status_pass_verdict"] = (
                decision.get("verdict") == "pass"
            )
            status_pass_checks["status_pass_state"] = (
                status.get("state") == "success"
            )
            status_pass_checks["status_pass_not_blocking"] = (
                status.get("blocking") is False
            )
            status_pass_evidence["verdict"] = decision.get("verdict")
            status_pass_evidence["state"] = status.get("state")
        else:
            status_pass_checks["status_pass_verdict"] = False
            status_pass_checks["status_pass_state"] = False
            status_pass_checks["status_pass_not_blocking"] = False

    c0_case = cases_by_id.get(C0_CASE)
    c0_checks: dict[str, bool] = {
        "present": c0_case is not None and c0_case["skipped"] is False
    }
    c0_evidence: dict[str, Any] = {}
    if c0_case is not None:
        evidence = c0_case["evidence"]
        decision = evidence.get("decision")
        status = evidence.get("commit_status")
        c0_checks["ok"] = c0_case["ok"] is True
        if isinstance(decision, Mapping):
            c0_checks["risk_c0"] = decision.get("risk") == "C0"
            c0_evidence["verdict"] = decision.get("verdict")
            c0_evidence["risk"] = decision.get("risk")
        else:
            c0_checks["risk_c0"] = False
        if isinstance(status, Mapping):
            c0_checks["state_failed"] = status.get("state") == "failed"
            c0_checks["blocking"] = status.get("blocking") is True
            c0_checks["description_names_c0"] = "C0" in str(
                status.get("description", "")
            )
            c0_evidence["state"] = status.get("state")
            c0_evidence["blocking"] = status.get("blocking")
        else:
            c0_checks["state_failed"] = False
            c0_checks["blocking"] = False
            c0_checks["description_names_c0"] = False
    c0_case_result = _case(
        "c0_blocking",
        "risk",
        "blocked",
        "blocked",
        c0_checks,
        evidence=c0_evidence,
        reason=None if all(c0_checks.values()) else "missing or unblocked C0 case",
    )

    negative_checks: dict[str, bool] = {}
    negative_present: list[str] = []
    negative_missing: list[str] = []
    for case_id, expected in NEGATIVE_EXPECTATIONS.items():
        case = cases_by_id.get(case_id)
        if case is None or case["skipped"] is True:
            negative_checks[f"{case_id}_present"] = False
            negative_missing.append(case_id)
            continue
        negative_present.append(case_id)
        negative_checks[f"{case_id}_ok"] = case["ok"] is True
        negative_checks[f"{case_id}_observed"] = (
            case["observed"] == expected
        )
    negative_case = _case(
        "negative_cases",
        "negative",
        "present",
        "present",
        negative_checks,
        evidence={
            "required": sorted(NEGATIVE_EXPECTATIONS),
            "present": sorted(negative_present),
            "missing": sorted(negative_missing),
        },
        reason=(
            None
            if all(negative_checks.values())
            else "missing or failed negative cases"
        ),
    )

    replay_checks = {
        "base_not_replayed": base["replayed"] is False,
        "base_not_duplicate": base["duplicate"] is False,
        "gitlab_not_replayed": gitlab.get("replayed") is not True,
        "gitlab_not_duplicate": gitlab.get("duplicate") is not True,
        "base_replay_not_provided": not (
            isinstance(base.get("replay"), Mapping)
            and base["replay"].get("provided") is True
        ),
        "gitlab_replay_not_provided": not (
            isinstance(gitlab.get("replay"), Mapping)
            and gitlab["replay"].get("provided") is True
        ),
        "matrix_refuses_replay": (
            cases_by_id.get("replay_duplicate") is not None
            and cases_by_id["replay_duplicate"]["ok"] is True
            and cases_by_id["replay_duplicate"]["observed"] == "duplicate"
        )
        if mode == "matrix"
        else True,
    }
    replay_case = _case(
        "replay_refused",
        "integrity",
        "refused",
        "refused",
        replay_checks,
        evidence={
            "base_replayed": base["replayed"],
            "base_duplicate": base["duplicate"],
            "matrix_replay_duplicate": "replay_duplicate" in cases_by_id,
        },
    )

    base_paths, base_secrets = _scan_safety(base, "base_report")
    gitlab_paths, gitlab_secrets = _scan_safety(gitlab, "gitlab_report")
    safety_checks = {
        "base_network_false": base["network"] is False,
        "base_secrets_false": base["secrets"] is False,
        "gitlab_network_false": gitlab["network"] is False,
        "gitlab_secrets_false": gitlab["secrets"] is False,
        "no_absolute_paths": not base_paths and not gitlab_paths,
        "no_secret_markers": not base_secrets and not gitlab_secrets,
    }
    safety_case = _case(
        "sanitized_reports",
        "integrity",
        "clean",
        "clean",
        safety_checks,
        evidence={
            "absolute_path_fields": sorted(base_paths + gitlab_paths),
            "secret_fields": sorted(base_secrets + gitlab_secrets),
        },
        reason=(
            None
            if all(safety_checks.values())
            else "report is not sanitized: path or secret evidence"
        ),
    )

    parity_checks, parity_payload = _parity(base, gitlab, cases_by_id)
    parity_case = _case(
        "github_gitlab_digest_parity",
        "parity",
        "match",
        "match",
        parity_checks,
        evidence=parity_payload,
        reason=(
            None
            if all(parity_checks.values())
            else "digest parity mismatch"
        ),
    )

    explicit_r3 = [
        str(case["id"])
        for case in raw_cases
        if str(case["id"]) == "r3"
        or str(case["id"]).startswith("r3_")
        or case.get("risk") == "R3"
    ]
    if mode == "fixture" and gitlab.get("decision", {}).get("risk") == "R3":
        explicit_r3.append("fixture_decision")
    r3_checks = {
        "base_ref_pass": all(base_checks.values()),
        "sandbox_positive": (
            cases_by_id.get("sandbox_positive") is not None
            and cases_by_id["sandbox_positive"]["ok"] is True
            and cases_by_id["sandbox_positive"]["observed"] == "pass"
        )
        if mode == "matrix"
        else gitlab.get("sandbox", {}).get("ok") is True,
        "status_pass": (
            all(status_pass_checks.values())
            if mode == "matrix"
            else gitlab.get("decision", {}).get("verdict") == "pass"
            and gitlab.get("commit_status", {}).get("state") == "success"
        ),
        "c0_blocking": all(c0_checks.values()),
        "negative_cases": all(negative_checks.values()),
        "explicit_r3_cases_ok": all(
            cases_by_id[case_id]["ok"] is True
            and cases_by_id[case_id]["skipped"] is False
            for case_id in explicit_r3
            if case_id in cases_by_id
        ),
    }
    r3_present = all(r3_checks.values())
    if require_r3:
        r3_case = _case(
            "r3_evidence",
            "risk",
            "rehearsed",
            "rehearsed",
            r3_checks,
            evidence={
                "required": True,
                "explicit_cases": sorted(explicit_r3),
                "supporting_cases": list(R3_SUPPORT_CASES),
                "status_pass": status_pass_evidence,
            },
            reason=None if r3_present else "missing R3 evidence",
        )
    else:
        r3_case = _case(
            "r3_evidence",
            "risk",
            "optional",
            "optional",
            r3_checks,
            evidence={
                "required": False,
                "explicit_cases": sorted(explicit_r3),
                "supporting_cases": list(R3_SUPPORT_CASES),
                "status_pass": status_pass_evidence,
            },
            skipped=True,
            ok_override=True,
        )
    r3_payload = {
        "required": require_r3,
        "present": r3_present,
        "checks": r3_checks,
        "explicit_cases": sorted(explicit_r3),
        "status_pass": status_pass_evidence,
    }
    c0_payload = {
        "present": c0_checks["present"],
        "blocking": c0_checks.get("blocking") is True,
        "state": c0_evidence.get("state"),
        "risk": c0_evidence.get("risk"),
    }
    negative_payload = {
        "required": sorted(NEGATIVE_EXPECTATIONS),
        "present": sorted(negative_present),
        "missing": sorted(negative_missing),
        "all_ok": all(negative_checks.values()),
    }

    cases = [
        base_case,
        gitlab_case,
        status_case,
        parity_case,
        c0_case_result,
        negative_case,
        replay_case,
        safety_case,
        r3_case,
    ]
    failed_cases = [case for case in cases if case["ok"] is not True]
    skipped_cases = [case for case in cases if case["skipped"] is True]
    passed_cases = [
        case
        for case in cases
        if case["ok"] is True and case["skipped"] is False
    ]
    reasons = list(
        dict.fromkeys(
            f"{case['id']}: {case['reason']}"
            for case in failed_cases
            if case["reason"]
        )
    )
    ok = not failed_cases
    matrix_digest = _digest(cases)
    parity_digest = _digest(parity_payload)
    inputs = {
        "base": {
            "schema": base["schema"],
            "ok": base["ok"],
            "result_digest": base_digests["result_digest"],
        },
        "gitlab": {
            "schema": gitlab["schema"],
            "mode": mode,
            "ok": gitlab["ok"],
            "matrix_digest": (
                gitlab["digests"].get("matrix") if mode == "matrix" else None
            ),
            "result_digest": gitlab["digests"]["result"],
        },
    }
    result_payload = {
        "schema": SCHEMA,
        "mode": MODE,
        "require_r3": require_r3,
        "inputs": inputs,
        "matrix_digest": matrix_digest,
        "parity_digest": parity_digest,
        "r3": r3_payload,
        "c0": c0_payload,
        "negative_cases": negative_payload,
        "ok": ok,
        "reasons": reasons,
        "network": False,
        "secrets": False,
    }
    result_digest = _digest(result_payload)
    report = {
        "schema": SCHEMA,
        "provider": "final-sandbox",
        "mode": MODE,
        "network": False,
        "secrets": False,
        "inputs": inputs,
        "matrix": {
            "ok": ok,
            "require_r3": require_r3,
            "total": len(cases),
            "passed": len(passed_cases),
            "failed": len(failed_cases),
            "skipped": len(skipped_cases),
            "cases": cases,
        },
        "r3": r3_payload,
        "c0": c0_payload,
        "negative_cases": negative_payload,
        "parity": parity_payload,
        "digests": {
            "base_result": base_digests["result_digest"],
            "gitlab_matrix": (
                gitlab["digests"].get("matrix") if mode == "matrix" else None
            ),
            "gitlab_result": gitlab["digests"]["result"],
            "matrix": matrix_digest,
            "parity": parity_digest,
            "result": result_digest,
        },
        "ok": ok,
        "result": "passed" if ok else "failed",
        "reasons": reasons,
        "note": (
            "Local final-state evidence only; no OS isolation, no live "
            "GitHub or GitLab run, and no merge authority."
        ),
    }
    return report


def _summary(report: Mapping[str, Any]) -> str:
    matrix = report["matrix"]
    lines = [
        f"final sandbox matrix: {'OK' if report['ok'] else 'FAIL'}",
        f"cases: {matrix['total']} total, {matrix['passed']} passed, "
        f"{matrix['failed']} failed, {matrix['skipped']} skipped",
        f"r3: required={report['r3']['required']} "
        f"present={report['r3']['present']}",
        f"c0: present={report['c0']['present']} "
        f"blocking={report['c0']['blocking']}",
        f"parity: applicable={report['parity']['applicable']} "
        f"mismatches={len(report['parity']['mismatches'])}",
        f"result_digest: {report['digests']['result']}",
    ]
    if report["reasons"]:
        lines.append("reasons: " + "; ".join(report["reasons"]))
    else:
        lines.append("reasons: none")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-report",
        required=True,
        help="path to the base-ref sandbox JSON report",
    )
    parser.add_argument(
        "--gitlab-report",
        required=True,
        help="path to the GitLab sandbox JSON report",
    )
    parser.add_argument(
        "--require-r3",
        dest="require_r3",
        action="store_true",
        default=True,
        help="require the R3 rehearsal evidence (default)",
    )
    parser.add_argument(
        "--no-require-r3",
        dest="require_r3",
        action="store_false",
        help="do not require the R3 rehearsal evidence",
    )
    parser.add_argument("--json", action="store_true", help="print the JSON report")
    parser.add_argument(
        "--require-pass",
        action="store_true",
        help="exit 1 unless the combined matrix is ok",
    )
    args = parser.parse_args(argv)
    try:
        report = run_final_matrix(
            args.base_report,
            args.gitlab_report,
            require_r3=args.require_r3,
        )
    except (FinalSandboxError, OSError, ValueError) as exc:
        print(f"final sandbox: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(_summary(report))
    if args.require_pass and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
