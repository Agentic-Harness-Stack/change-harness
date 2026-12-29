#!/usr/bin/env python
"""Local, offline GitLab merge-request sandbox and evidence matrix.

The tool simulates the private GitLab path without contacting a GitLab
instance.  It reuses the existing GitLab host adapter for webhook validation
and commit-status payloads, and reuses ``tools/base_ref_sandbox.py`` for the
protected base-ref CI overlay.  Timestamps, durations, secret values, and
absolute temporary paths are not written to the report.

Usage::

    PYTHONPATH=src .venv/bin/python tools/gitlab_sandbox.py --matrix --json --require-pass

    PYTHONPATH=src .venv/bin/python tools/gitlab_sandbox.py \
        --base /path/to/base --head /path/to/head \
        --test-command "python -m pytest" --json

Exit codes: ``0`` when a completed run or matrix matched its expectations,
``1`` with ``--require-pass`` when it did not, and ``2`` when the input could
not be inspected safely.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import re
import shutil
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

SCHEMA = "change-harness/gitlab-sandbox/v0.1"
PROVIDER = "gitlab"
CHECK_NAME = "change-harness/verdict"
GITLAB_VALID_STATES = frozenset(
    {"pending", "running", "success", "failed", "canceled", "skipped"}
)
FIXTURE_PROJECT = "group/project"
FIXTURE_BASE_SHA = "1" * 40
FIXTURE_HEAD_SHA = "2" * 40
FIXTURE_OTHER_SHA = "3" * 40
FIXTURE_TOKEN = "sandbox-fixture-token"
FIXTURE_ACTOR = "sandbox-author"
FIXTURE_CHANGE_ID = "7"
POSITIVE_COMMAND = "python tests/contract.py"
TIMEOUT_COMMAND = "python -c 'import time; time.sleep(30)'"
_DIGEST = re.compile(r"[0-9a-fA-F]{64}")
_MODULES: SimpleNamespace | None = None

_PROTECTED_VARIABLES = (
    {
        "name": "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN",
        "protected": True,
        "masked": True,
        "credential": True,
        "scope": "protected refs only",
        "used_by": "control-plane webhook verification",
    },
    {
        "name": "CHANGE_HARNESS_GITLAB_API_TOKEN",
        "protected": True,
        "masked": True,
        "credential": True,
        "scope": "protected refs only",
        "used_by": "commit status publisher",
    },
    {
        "name": "CHANGE_HARNESS_TEST_COMMAND",
        "protected": True,
        "masked": False,
        "credential": False,
        "scope": "protected refs only",
        "used_by": "base-ref test job",
    },
    {
        "name": "CHANGE_HARNESS_STATUS_NAME",
        "protected": True,
        "masked": False,
        "credential": False,
        "scope": "protected refs only",
        "used_by": "status job",
    },
    {
        "name": "CHANGE_HARNESS_INSTALL_BASE_DEPS",
        "protected": True,
        "masked": False,
        "credential": False,
        "scope": "protected refs only",
        "used_by": "optional base dependency install",
    },
)

_BASE_CONTRACT = (
    "from pathlib import Path\n"
    "from sample import value\n"
    "\n"
    "config = Path('change-harness.yaml').read_text(encoding='utf-8')\n"
    "if config != 'mode: enforce\\n':\n"
    "    print('config overlay missing')\n"
    "    raise SystemExit(3)\n"
    "if value() != 7:\n"
    "    print('contract failed')\n"
    "    raise SystemExit(1)\n"
    "print('gitlab base contract ok')\n"
)

_HEAD_TEST = "print('head test weakened')\n"


class IgnoredWebhookEvent:
    """A verified GitLab lifecycle event acknowledged without a status write."""

    def __init__(self, action: str) -> None:
        self.ignored = True
        self.action = action


class GitLabSandboxError(ValueError):
    """The local GitLab simulation input or evidence is not usable."""


def _load_modules() -> SimpleNamespace:
    global _MODULES
    if _MODULES is not None:
        return _MODULES
    root = Path(__file__).resolve().parents[1]
    for entry in (
        root / "services" / "control-plane",
        root / "src",
        root,
        root / "tools",
    ):
        text = str(entry)
        if entry.is_dir() and text not in sys.path:
            sys.path.insert(0, text)
    try:
        base_ref_sandbox = importlib.import_module("tools.base_ref_sandbox")
    except ModuleNotFoundError:
        spec = importlib.util.spec_from_file_location(
            "gitlab_sandbox_base_ref", root / "tools" / "base_ref_sandbox.py"
        )
        if spec is None or spec.loader is None:
            raise GitLabSandboxError("the base-ref sandbox module is unavailable")
        base_ref_sandbox = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(base_ref_sandbox)
    _MODULES = SimpleNamespace(
        base_ref_sandbox=base_ref_sandbox,
        host_contract=importlib.import_module("change_harness.host_contract"),
        gitlab=importlib.import_module("change_harness.hosts.gitlab"),
        webhook=importlib.import_module("change_harness.hosts.webhook"),
    )
    return _MODULES


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _sanitize_text(
    text: str,
    temp_root: Path | None = None,
    token: str | bytes | None = None,
) -> str:
    result = str(text)
    if temp_root is not None:
        candidates = [str(temp_root)]
        try:
            candidates.append(str(temp_root.resolve()))
        except OSError:
            pass
        for candidate in sorted(set(candidates), key=len, reverse=True):
            if candidate:
                result = result.replace(candidate, "<sandbox-tmp>")
    if token is not None:
        if isinstance(token, (bytes, bytearray, memoryview)):
            secret = bytes(token).decode("utf-8", errors="ignore")
        else:
            secret = token
        if secret:
            result = result.replace(secret, "<redacted-token>")
    return result


def protected_variables_model() -> dict[str, Any]:
    """Return the documented GitLab protected-variable model without values."""

    return {
        "schema": "change-harness/gitlab-protected-variables/v0.1",
        "provider": PROVIDER,
        "model": "protected on protected refs; credentials also masked",
        "values": "not read",
        "variables": [dict(item) for item in _PROTECTED_VARIABLES],
    }


def build_decision(
    verdict: str,
    risk: str,
    reasons: Sequence[str] = (),
    evidence_digests: Sequence[str] = (),
) -> Any:
    """Build a host-contract Decision through the shared contract."""

    modules = _load_modules()
    try:
        return modules.host_contract.Decision(
            verdict=verdict,
            risk=risk,
            reasons=tuple(reasons),
            evidence_digests=tuple(evidence_digests),
        )
    except ValueError as exc:
        raise GitLabSandboxError(_sanitize_text(str(exc))) from None


def parse_webhook(
    headers: Mapping[str, str],
    body: bytes,
    token: str | bytes,
    *,
    expected_project: str,
) -> Any:
    """Validate a GitLab merge-request webhook through the host adapter."""

    modules = _load_modules()
    try:
        adapter = modules.gitlab.GitLabHostAdapter(
            token, expected_project=expected_project
        )
        return adapter.parse_event(headers, body)
    except modules.gitlab.GitLabIgnoredEvent as exc:
        return IgnoredWebhookEvent(exc.action)
    except (
        modules.webhook.WebhookVerificationError,
        modules.gitlab.GitLabWebhookError,
    ) as exc:
        raise GitLabSandboxError(
            _sanitize_text(str(exc), token=token)
        ) from None


def event_record(event: Any) -> dict[str, Any]:
    """Return the non-secret, normalized evidence for one HostEvent."""

    return {
        "provider": event.provider,
        "repo": event.repo,
        "change_id": event.change_id,
        "base_sha": event.base_sha,
        "head_sha": event.head_sha,
        "actor": event.actor,
        "labels": list(event.labels),
        "raw_digest": event.raw_digest,
    }


def _c0_description(decision: Any) -> str:
    text = (
        f"C0 blocked pending root approval: "
        f"{decision.verdict} ({decision.risk})"
    )
    reasons = tuple(getattr(decision, "reasons", ()))
    if reasons:
        text += ": " + "; ".join(str(item) for item in reasons)
    return text[:255]


def commit_status(event: Any, decision: Any) -> dict[str, Any]:
    """Build a GitLab commit-status payload and enforce blocking semantics."""

    modules = _load_modules()
    try:
        payload = modules.gitlab.build_commit_status(event, decision)
    except (modules.gitlab.GitLabWebhookError, ValueError) as exc:
        raise GitLabSandboxError(_sanitize_text(str(exc))) from None
    if not isinstance(payload, dict):
        raise GitLabSandboxError("GitLab commit status payload must be an object")
    state = payload.get("state")
    if state not in GITLAB_VALID_STATES:
        raise GitLabSandboxError(
            "GitLab commit status state is not a documented GitLab state"
        )
    if decision.verdict != "pass" and state == "success":
        payload["state"] = "failed"
        state = "failed"
    if decision.risk == "C0":
        payload["state"] = "failed"
        payload["description"] = _c0_description(decision)
        state = "failed"
    if state not in GITLAB_VALID_STATES:
        raise GitLabSandboxError(
            "GitLab commit status state is not a documented GitLab state"
        )
    if payload.get("sha") != event.head_sha:
        raise GitLabSandboxError(
            "GitLab commit status SHA does not match the head SHA"
        )
    if payload.get("name") != decision.check_name:
        raise GitLabSandboxError(
            "GitLab commit status name does not match the decision check name"
        )
    return payload


def status_blocking(payload: Mapping[str, Any]) -> bool:
    """Return whether a commit-status payload blocks success."""

    return payload.get("state") != "success"


def _verdict_from_report(report: Mapping[str, Any]) -> str:
    if report.get("ok") is True:
        return "pass"
    if (
        report.get("timed_out") is True
        or report.get("duplicate") is True
        or report.get("digest_mismatch") is True
        or report.get("replayed") is True
    ):
        return "unknown"
    if report.get("ran") is True:
        exit_code = report.get("exit_code")
        if (
            isinstance(exit_code, int)
            and not isinstance(exit_code, bool)
            and exit_code != 0
        ):
            return "fail"
    return "unknown"


def decision_from_report(
    report: Mapping[str, Any], *, risk: str = "R1"
) -> Any:
    """Map sandbox evidence to a host-contract Decision."""

    modules = _load_modules()
    if not isinstance(report, Mapping):
        raise GitLabSandboxError("the sandbox report must be a mapping")
    verdict = _verdict_from_report(report)
    raw_reasons = report.get("reasons")
    reason_items: list[Any]
    if isinstance(raw_reasons, str):
        reason_items = [raw_reasons]
    elif isinstance(raw_reasons, Sequence) and not isinstance(
        raw_reasons, (str, bytes, bytearray)
    ):
        reason_items = list(raw_reasons)
    else:
        reason_items = []
    reasons: list[str] = []
    for item in reason_items:
        text = _sanitize_text(str(item))[:1000]
        if text and text not in reasons:
            reasons.append(text)
    evidence: list[str] = []
    for key in (
        "result_digest",
        "base_digest",
        "head_digest",
        "test_digest",
        "environment_digest",
        "output_digest",
    ):
        value = report.get(key)
        if isinstance(value, str) and _DIGEST.fullmatch(value.strip()):
            candidate = "sha256:" + value.strip().lower()
            if candidate not in evidence:
                evidence.append(candidate)
    digests = report.get("digests")
    if isinstance(digests, Mapping):
        for key in sorted(digests):
            value = digests[key]
            if isinstance(value, str) and _DIGEST.fullmatch(value.strip()):
                candidate = "sha256:" + value.strip().lower()
                if candidate not in evidence:
                    evidence.append(candidate)
    try:
        return modules.host_contract.Decision(
            verdict=verdict,
            risk=risk,
            reasons=tuple(reasons),
            evidence_digests=tuple(evidence),
        )
    except ValueError as exc:
        raise GitLabSandboxError(_sanitize_text(str(exc))) from None


def _sandbox_evidence(
    report: Mapping[str, Any], temp_root: Path | None = None
) -> dict[str, Any]:
    raw_reasons = report.get("reasons")
    if isinstance(raw_reasons, str):
        reason_items = [raw_reasons]
    elif isinstance(raw_reasons, Sequence) and not isinstance(
        raw_reasons, (str, bytes, bytearray)
    ):
        reason_items = list(raw_reasons)
    else:
        reason_items = []
    policy = report.get("policy")
    policy_sha256 = report.get("policy_sha256")
    if policy_sha256 is None and isinstance(policy, Mapping):
        policy_sha256 = policy.get("sha256")
    overlay = report.get("overlay")
    overlay_evidence = None
    if isinstance(overlay, Mapping):
        overlay_evidence = {
            "paths": list(overlay.get("paths", [])),
            "from_base": list(overlay.get("from_base", [])),
            "absent_in_base": list(overlay.get("absent_in_base", [])),
        }
    return {
        "schema": report.get("schema"),
        "command": report.get("command", report.get("test_command")),
        "test_command": report.get("test_command"),
        "policy_sha256": policy_sha256,
        "overlay": overlay_evidence,
        "ok": report.get("ok") is True,
        "passed": report.get("passed") is True,
        "ran": report.get("ran") is True,
        "exit_code": report.get("exit_code"),
        "timed_out": report.get("timed_out") is True,
        "duplicate": report.get("duplicate") is True,
        "replayed": report.get("replayed") is True,
        "digest_mismatch": report.get("digest_mismatch") is True,
        "base_digest": report.get("base_digest"),
        "head_digest": report.get("head_digest"),
        "test_digest": report.get("test_digest"),
        "environment_digest": report.get("environment_digest"),
        "output_digest": report.get("output_digest"),
        "result_digest": report.get("result_digest"),
        "reasons": [
            _sanitize_text(str(item), temp_root) for item in reason_items
        ],
    }


def _decision_evidence(decision: Any) -> dict[str, Any]:
    record = {
        "verdict": decision.verdict,
        "risk": decision.risk,
        "reasons": list(decision.reasons),
        "evidence_digests": list(decision.evidence_digests),
    }
    return {**record, "digest": _digest(record)}


def _status_evidence(
    payload: Mapping[str, Any], temp_root: Path | None = None
) -> dict[str, Any]:
    record = {
        "state": payload.get("state"),
        "name": payload.get("name"),
        "sha": payload.get("sha"),
        "target_url": payload.get("target_url"),
        "description": _sanitize_text(
            str(payload.get("description", "")), temp_root
        ),
    }
    return {
        **record,
        "blocking": record["state"] != "success",
        "digest": _digest(record),
    }


def _write_text(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fixture_pair(
    root: Path,
    *,
    head_value: int = 7,
    head_tests: str | None = None,
    include_head_tests: bool = True,
) -> tuple[Path, Path]:
    base = root / "base"
    head = root / "head"
    _write_text(base, "tests/contract.py", _BASE_CONTRACT)
    _write_text(base, "src/sample.py", "def value():\n    return 0\n")
    _write_text(
        base,
        "profiles/r3.json",
        json.dumps({"schema": "change-harness/verification-profile/v0.1"})
        + "\n",
    )
    _write_text(base, "change-harness.yaml", "mode: enforce\n")
    _write_text(head, "src/sample.py", f"def value():\n    return {head_value}\n")
    _write_text(head, "change-harness.yaml", "mode: shadow\n")
    if include_head_tests:
        _write_text(head, "tests/contract.py", head_tests or _HEAD_TEST)
    return base, head


def _try_sandbox(
    modules: SimpleNamespace,
    base: str | Path,
    head: str | Path,
    test_command: str | None,
    **kwargs: Any,
) -> tuple[dict[str, Any] | None, BaseException | None]:
    try:
        return (
            modules.base_ref_sandbox.run_sandbox(
                base, head, test_command, **kwargs
            ),
            None,
        )
    except modules.base_ref_sandbox.SandboxError as exc:
        return None, exc


def _sandbox_error(
    modules: SimpleNamespace,
    base: str | Path,
    head: str | Path,
    test_command: str | None,
    **kwargs: Any,
) -> BaseException | None:
    try:
        modules.base_ref_sandbox.run_sandbox(
            base, head, test_command, **kwargs
        )
    except modules.base_ref_sandbox.SandboxError as exc:
        return exc
    return None


def _merge_request_payload() -> dict[str, Any]:
    return {
        "object_kind": "merge_request",
        "user": {"username": FIXTURE_ACTOR},
        "project": {"path_with_namespace": FIXTURE_PROJECT},
        "object_attributes": {
            "iid": int(FIXTURE_CHANGE_ID),
            "action": "open",
            "diff_refs": {
                "base_sha": FIXTURE_BASE_SHA,
                "head_sha": FIXTURE_HEAD_SHA,
                "start_sha": FIXTURE_BASE_SHA,
            },
            "last_commit": {"id": FIXTURE_HEAD_SHA},
            "labels": [{"title": "sandbox"}],
        },
        "labels": [{"title": "sandbox"}],
    }


def _json_body(payload: Mapping[str, Any]) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _merge_request_headers(
    token: str = FIXTURE_TOKEN,
    event: str = "Merge Request Hook",
) -> dict[str, str]:
    return {"X-Gitlab-Token": token, "X-Gitlab-Event": event}


def _fixture_event() -> Any:
    return parse_webhook(
        _merge_request_headers(),
        _json_body(_merge_request_payload()),
        FIXTURE_TOKEN,
        expected_project=FIXTURE_PROJECT,
    )


def _rejects(headers: Mapping[str, str], body: bytes) -> bool:
    try:
        parse_webhook(
            headers, body, FIXTURE_TOKEN, expected_project=FIXTURE_PROJECT
        )
    except GitLabSandboxError:
        return True
    return False


def _case(
    case_id: str,
    category: str,
    expected: str,
    observed: str,
    ok: bool,
    *,
    evidence: Mapping[str, Any] | None = None,
    checks: Mapping[str, bool] | None = None,
    reason: str | None = None,
    skipped: bool = False,
) -> dict[str, Any]:
    return {
        "id": case_id,
        "category": category,
        "expected": expected,
        "observed": observed,
        "ok": bool(ok),
        "skipped": bool(skipped),
        "checks": dict(checks or {}),
        "evidence": dict(evidence or {}),
        "reason": reason,
    }


def _case_from_checks(
    case_id: str,
    category: str,
    expected: str,
    checks: Mapping[str, bool],
    *,
    evidence: Mapping[str, Any] | None = None,
    observed: str | None = None,
    error: BaseException | None = None,
    temp_root: Path | None = None,
    skipped: bool = False,
) -> dict[str, Any]:
    ok = bool(checks) and all(checks.values())
    message = (
        _sanitize_text(str(error), temp_root) if error is not None else None
    )
    if not ok:
        failed = [
            name for name, value in checks.items() if value is not True
        ]
        reason = message or "failed checks: " + ", ".join(failed)
    else:
        reason = None
    if observed is None:
        observed = expected if ok else "unexpected"
    return _case(
        case_id,
        category,
        expected,
        observed,
        ok,
        evidence=evidence,
        checks=checks,
        reason=reason,
        skipped=skipped,
    )


def _matrix_cases(
    modules: SimpleNamespace, temp_root: Path
) -> list[dict[str, Any]]:
    body = _json_body(_merge_request_payload())
    headers = _merge_request_headers()
    events = parse_webhook(
        headers, body, FIXTURE_TOKEN, expected_project=FIXTURE_PROJECT
    )
    body_sha = modules.host_contract.body_digest(body)
    cases: list[dict[str, Any]] = []

    positive_webhook_checks = {
        "provider": events.provider == PROVIDER,
        "project": events.repo == FIXTURE_PROJECT,
        "change_id": events.change_id == FIXTURE_CHANGE_ID,
        "base_sha": events.base_sha == FIXTURE_BASE_SHA,
        "head_sha": events.head_sha == FIXTURE_HEAD_SHA,
        "actor": events.actor == FIXTURE_ACTOR,
        "labels": list(events.labels) == ["sandbox"],
        "raw_digest": events.raw_digest.startswith("sha256:"),
    }
    cases.append(
        _case_from_checks(
            "webhook_positive",
            "webhook",
            "accepted",
            positive_webhook_checks,
            evidence={
                "body_digest": body_sha,
                "event": event_record(events),
            },
            observed=(
                "accepted"
                if all(positive_webhook_checks.values())
                else "mismatch"
            ),
        )
    )

    missing_token = dict(headers)
    missing_token.pop("X-Gitlab-Token")
    token_checks: dict[str, bool] = {}
    token_rejections: list[dict[str, Any]] = []
    for name, candidate_headers in (
        ("missing_header", missing_token),
        ("wrong_value", _merge_request_headers("wrong-sandbox-token")),
        ("empty_value", _merge_request_headers("")),
    ):
        rejected = False
        try:
            parse_webhook(
                candidate_headers,
                body,
                FIXTURE_TOKEN,
                expected_project=FIXTURE_PROJECT,
            )
        except GitLabSandboxError as exc:
            rejected = FIXTURE_TOKEN not in str(exc)
        token_checks[name] = rejected
        token_rejections.append({"name": name, "rejected": rejected})
    cases.append(
        _case_from_checks(
            "webhook_token_failure",
            "webhook",
            "rejected",
            token_checks,
            evidence={
                "body_digest": body_sha,
                "rejections": token_rejections,
            },
            observed=(
                "rejected"
                if all(token_checks.values())
                else "accepted-invalid-token"
            ),
        )
    )

    header_checks: dict[str, bool] = {}
    for action in ("open", "update", "reopen"):
        payload = _merge_request_payload()
        payload["object_attributes"]["action"] = action
        try:
            parsed = parse_webhook(
                headers,
                _json_body(payload),
                FIXTURE_TOKEN,
                expected_project=FIXTURE_PROJECT,
            )
            header_checks[f"accept_action_{action}"] = (
                parsed.head_sha == FIXTURE_HEAD_SHA
            )
        except GitLabSandboxError:
            header_checks[f"accept_action_{action}"] = False
    missing_event = dict(headers)
    missing_event.pop("X-Gitlab-Event")
    header_checks["reject_missing_event_header"] = _rejects(
        missing_event, body
    )
    header_checks["reject_push_hook"] = _rejects(
        _merge_request_headers(event="Push Hook"), body
    )
    unknown = _merge_request_payload()
    unknown["object_attributes"]["action"] = "not_a_lifecycle_action"
    header_checks["reject_unknown_action"] = _rejects(
        headers, _json_body(unknown)
    )
    for action in ("merge", "close", "approved", "unapproved"):
        payload = _merge_request_payload()
        payload["object_attributes"]["action"] = action
        try:
            parsed = parse_webhook(
                headers,
                _json_body(payload),
                FIXTURE_TOKEN,
                expected_project=FIXTURE_PROJECT,
            )
            header_checks[f"acknowledge_ignored_{action}"] = bool(
                getattr(parsed, "ignored", False)
            )
        except GitLabSandboxError:
            header_checks[f"acknowledge_ignored_{action}"] = False
    cases.append(
        _case_from_checks(
            "webhook_header_and_action",
            "webhook",
            "accepts-open-update-reopen-acknowledges-lifecycle",
            header_checks,
            evidence={
                "body_digest": body_sha,
                "actions": [
                    "open",
                    "update",
                    "reopen",
                    "merge",
                    "close",
                    "approved",
                    "unapproved",
                ],
            },
            observed=(
                "accepts-open-update-reopen-acknowledges-lifecycle"
                if all(header_checks.values())
                else "validation-mismatch"
            ),
        )
    )

    project_checks: dict[str, bool] = {}
    for name, value in (
        ("mismatched_project", "other/project"),
        ("missing_namespace", "project"),
        ("empty_segment", "group//project"),
        ("traversal", "group/../project"),
        ("non_string", 42),
    ):
        payload = _merge_request_payload()
        payload["project"]["path_with_namespace"] = value
        project_checks[f"reject_{name}"] = _rejects(
            headers, _json_body(payload)
        )
    cases.append(
        _case_from_checks(
            "webhook_malformed_project",
            "webhook",
            "rejected",
            project_checks,
            evidence={"body_digest": body_sha, "variants": list(project_checks)},
            observed=(
                "rejected"
                if all(project_checks.values())
                else "accepted-invalid-project"
            ),
        )
    )

    sha_checks: dict[str, bool] = {}
    for name, field, value in (
        ("short_base", "base_sha", "bad"),
        ("empty_head", "head_sha", ""),
        ("short_head", "head_sha", "0" * 39),
        ("non_hex_head", "head_sha", "z" * 40),
        ("null_head", "head_sha", None),
    ):
        payload = _merge_request_payload()
        payload["object_attributes"]["diff_refs"][field] = value
        sha_checks[f"reject_{name}"] = _rejects(
            headers, _json_body(payload)
        )
    payload = _merge_request_payload()
    payload["object_attributes"]["last_commit"]["id"] = FIXTURE_OTHER_SHA
    sha_checks["reject_last_commit_mismatch"] = _rejects(
        headers, _json_body(payload)
    )
    cases.append(
        _case_from_checks(
            "webhook_malformed_sha",
            "webhook",
            "rejected",
            sha_checks,
            evidence={"body_digest": body_sha, "variants": list(sha_checks)},
            observed=(
                "rejected"
                if all(sha_checks.values())
                else "accepted-invalid-sha"
            ),
        )
    )

    variables = protected_variables_model()
    variable_names = [
        str(item["name"]) for item in variables["variables"]
    ]
    credentials = [
        item
        for item in variables["variables"]
        if item.get("credential") is True
    ]
    variable_checks = {
        "unique_names": len(variable_names) == len(set(variable_names)),
        "required_names": {
            "CHANGE_HARNESS_GITLAB_WEBHOOK_TOKEN",
            "CHANGE_HARNESS_GITLAB_API_TOKEN",
            "CHANGE_HARNESS_TEST_COMMAND",
        }
        <= set(variable_names),
        "credentials_protected": bool(credentials)
        and all(item.get("protected") is True for item in credentials),
        "credentials_masked": bool(credentials)
        and all(item.get("masked") is True for item in credentials),
        "values_not_read": variables.get("values") == "not read",
        "fixture_token_absent": FIXTURE_TOKEN
        not in json.dumps(variables, sort_keys=True),
    }
    cases.append(
        _case_from_checks(
            "protected_variables",
            "variables",
            "documented",
            variable_checks,
            evidence={
                "digest": _digest(variables),
                "variables": variable_names,
            },
            observed=(
                "documented"
                if all(variable_checks.values())
                else "mismatch"
            ),
        )
    )

    positive_base, positive_head = _fixture_pair(
        temp_root / "positive",
        head_tests="print('head test candidate')\n",
    )
    positive, positive_error = _try_sandbox(
        modules, positive_base, positive_head, POSITIVE_COMMAND
    )
    positive_evidence = _sandbox_evidence(positive or {}, temp_root)
    positive_checks = {
        "ran": positive is not None and positive.get("ok") is True,
        "exit_zero": positive is not None
        and positive.get("exit_code") == 0,
        "base_tests_overlaid": positive is not None
        and "tests"
        in positive.get("overlay", {}).get("from_base", []),
        "base_config_overlaid": positive is not None
        and "change-harness.yaml"
        in positive.get("overlay", {}).get("from_base", []),
        "result_bound": positive is not None
        and isinstance(positive.get("result_digest"), str),
    }
    cases.append(
        _case_from_checks(
            "sandbox_positive",
            "ci",
            "pass",
            positive_checks,
            evidence=positive_evidence,
            observed="pass" if all(positive_checks.values()) else "blocked",
            error=positive_error,
            temp_root=temp_root,
        )
    )

    failing_base, failing_head = _fixture_pair(
        temp_root / "failing", head_value=8
    )
    failing, failing_error = _try_sandbox(
        modules, failing_base, failing_head, POSITIVE_COMMAND
    )
    failing_decision = decision_from_report(failing or {}, risk="R1")
    failing_status = commit_status(events, failing_decision)
    failing_checks = {
        "blocked": failing is not None and failing.get("ok") is False,
        "nonzero_exit": failing is not None
        and failing.get("exit_code") == 1,
        "decision_fail": failing_decision.verdict == "fail",
        "status_failed": failing_status.get("state") == "failed",
    }
    cases.append(
        _case_from_checks(
            "failing_head",
            "ci",
            "fail",
            failing_checks,
            evidence={
                "sandbox": _sandbox_evidence(failing or {}, temp_root),
                "decision": _decision_evidence(failing_decision),
                "commit_status": _status_evidence(
                    failing_status, temp_root
                ),
            },
            observed="fail" if all(failing_checks.values()) else "blocked",
            error=failing_error,
            temp_root=temp_root,
        )
    )

    deletion_base, deletion_head = _fixture_pair(
        temp_root / "deletion", include_head_tests=False
    )
    deletion, deletion_error = _try_sandbox(
        modules, deletion_base, deletion_head, POSITIVE_COMMAND
    )
    deletion_checks = {
        "passed": deletion is not None and deletion.get("ok") is True,
        "test_digest_unchanged": positive is not None
        and deletion is not None
        and deletion.get("test_digest") == positive.get("test_digest"),
        "output_digest_unchanged": positive is not None
        and deletion is not None
        and deletion.get("output_digest") == positive.get("output_digest"),
        "head_digest_changed": positive is not None
        and deletion is not None
        and deletion.get("head_digest") != positive.get("head_digest"),
    }
    cases.append(
        _case_from_checks(
            "test_deletion",
            "ci",
            "pass",
            deletion_checks,
            evidence=_sandbox_evidence(deletion or {}, temp_root),
            observed="pass" if all(deletion_checks.values()) else "blocked",
            error=deletion_error,
            temp_root=temp_root,
        )
    )

    tamper_base, tamper_head = _fixture_pair(temp_root / "tamper")
    tamper, tamper_error = _try_sandbox(
        modules, tamper_base, tamper_head, POSITIVE_COMMAND
    )
    tamper_checks = {
        "passed": tamper is not None and tamper.get("ok") is True,
        "test_digest_unchanged": positive is not None
        and tamper is not None
        and tamper.get("test_digest") == positive.get("test_digest"),
        "output_digest_unchanged": positive is not None
        and tamper is not None
        and tamper.get("output_digest") == positive.get("output_digest"),
        "head_digest_changed": positive is not None
        and tamper is not None
        and tamper.get("head_digest") != positive.get("head_digest"),
    }
    cases.append(
        _case_from_checks(
            "test_tamper",
            "ci",
            "pass",
            tamper_checks,
            evidence=_sandbox_evidence(tamper or {}, temp_root),
            observed="pass" if all(tamper_checks.values()) else "blocked",
            error=tamper_error,
            temp_root=temp_root,
        )
    )

    timeout_report, timeout_error = _try_sandbox(
        modules, positive_base, positive_head, TIMEOUT_COMMAND, timeout=1
    )
    timeout_decision = decision_from_report(timeout_report or {}, risk="R1")
    timeout_status = commit_status(events, timeout_decision)
    timeout_checks = {
        "timed_out": timeout_report is not None
        and timeout_report.get("timed_out") is True,
        "no_exit_code": timeout_report is not None
        and timeout_report.get("exit_code") is None,
        "decision_unknown": timeout_decision.verdict == "unknown",
        "status_failed": timeout_status.get("state") == "failed",
    }
    cases.append(
        _case_from_checks(
            "timeout",
            "ci",
            "timed_out",
            timeout_checks,
            evidence={
                "sandbox": _sandbox_evidence(timeout_report or {}, temp_root),
                "decision": _decision_evidence(timeout_decision),
                "commit_status": _status_evidence(
                    timeout_status, temp_root
                ),
            },
            observed="timed_out" if all(timeout_checks.values()) else "blocked",
            error=timeout_error,
            temp_root=temp_root,
        )
    )

    replay: dict[str, Any] | None = None
    replay_error: BaseException | None = None
    if positive is not None:
        replay, replay_error = _try_sandbox(
            modules,
            positive_base,
            positive_head,
            POSITIVE_COMMAND,
            replay_result=positive,
        )
    replay_decision = decision_from_report(replay or {}, risk="R1")
    replay_status = commit_status(events, replay_decision)
    replay_checks = {
        "replayed": replay is not None and replay.get("replayed") is True,
        "duplicate": replay is not None and replay.get("duplicate") is True,
        "blocked": replay is not None and replay.get("ok") is False,
        "status_failed": replay_status.get("state") == "failed",
    }
    cases.append(
        _case_from_checks(
            "replay_duplicate",
            "ci",
            "duplicate",
            replay_checks,
            evidence={
                "sandbox": _sandbox_evidence(replay or {}, temp_root),
                "decision": _decision_evidence(replay_decision),
                "commit_status": _status_evidence(
                    replay_status, temp_root
                ),
            },
            observed=(
                "duplicate" if all(replay_checks.values()) else "blocked"
            ),
            error=replay_error,
            temp_root=temp_root,
        )
    )

    absolute_base, absolute_head = _fixture_pair(
        temp_root / "absolute_overlay"
    )
    absolute_error = _sandbox_error(
        modules,
        absolute_base,
        absolute_head,
        POSITIVE_COMMAND,
        overlay_paths=["/etc"],
    )
    symlink_base, symlink_head = _fixture_pair(temp_root / "symlink_overlay")
    symlink_skipped = False
    symlink_error: BaseException | None = None
    try:
        (symlink_head / "tests" / "escape").symlink_to(
            symlink_base, target_is_directory=True
        )
    except OSError:
        symlink_skipped = True
    if not symlink_skipped:
        symlink_error = _sandbox_error(
            modules, symlink_base, symlink_head, POSITIVE_COMMAND
        )
    absolute_rejected = absolute_error is not None
    symlink_rejected = symlink_skipped or (
        symlink_error is not None
        and "symlink" in str(symlink_error).lower()
    )
    overlay_checks = {
        "absolute_rejected": absolute_rejected,
        "symlink_rejected": symlink_rejected,
    }
    overlay_evidence = {
        "absolute_rejected": absolute_rejected,
        "symlink_rejected": symlink_rejected,
        "symlink_skipped": symlink_skipped,
        "absolute_reason": (
            _sanitize_text(str(absolute_error), temp_root)
            if absolute_error is not None
            else None
        ),
        "symlink_reason": (
            _sanitize_text(str(symlink_error), temp_root)
            if symlink_error is not None
            else None
        ),
    }
    cases.append(
        _case_from_checks(
            "symlink_and_absolute_overlay",
            "ci",
            "rejected",
            overlay_checks,
            evidence=overlay_evidence,
            observed="rejected" if all(overlay_checks.values()) else "accepted",
            skipped=symlink_skipped,
            temp_root=temp_root,
        )
    )

    pass_decision = decision_from_report(positive or {}, risk="R1")
    pass_status = commit_status(events, pass_decision)
    pass_checks = {
        "decision_pass": pass_decision.verdict == "pass",
        "state_success": pass_status.get("state") == "success",
        "not_blocking": status_blocking(pass_status) is False,
    }
    cases.append(
        _case_from_checks(
            "status_pass",
            "status",
            "success",
            pass_checks,
            evidence={
                "decision": _decision_evidence(pass_decision),
                "commit_status": _status_evidence(pass_status, temp_root),
            },
            observed=str(pass_status.get("state")),
        )
    )

    fail_checks = {
        "decision_fail": failing_decision.verdict == "fail",
        "state_failed": failing_status.get("state") == "failed",
        "blocking": status_blocking(failing_status) is True,
    }
    cases.append(
        _case_from_checks(
            "status_fail",
            "status",
            "failed",
            fail_checks,
            evidence={
                "decision": _decision_evidence(failing_decision),
                "commit_status": _status_evidence(
                    failing_status, temp_root
                ),
            },
            observed=str(failing_status.get("state")),
        )
    )

    unknown_checks = {
        "decision_unknown": timeout_decision.verdict == "unknown",
        "state_failed": timeout_status.get("state") == "failed",
        "not_success": timeout_status.get("state") != "success",
        "blocking": status_blocking(timeout_status) is True,
    }
    cases.append(
        _case_from_checks(
            "status_unknown",
            "status",
            "failed",
            unknown_checks,
            evidence={
                "decision": _decision_evidence(timeout_decision),
                "commit_status": _status_evidence(
                    timeout_status, temp_root
                ),
            },
            observed=str(timeout_status.get("state")),
        )
    )

    c0_decision = decision_from_report(positive or {}, risk="C0")
    c0_status = commit_status(events, c0_decision)
    c0_checks = {
        "decision_c0": c0_decision.risk == "C0",
        "state_failed": c0_status.get("state") == "failed",
        "not_success": c0_status.get("state") != "success",
        "blocking": status_blocking(c0_status) is True,
        "description_names_c0": "C0"
        in str(c0_status.get("description", "")),
    }
    cases.append(
        _case_from_checks(
            "status_c0",
            "status",
            "failed",
            c0_checks,
            evidence={
                "decision": _decision_evidence(c0_decision),
                "commit_status": _status_evidence(c0_status, temp_root),
            },
            observed=str(c0_status.get("state")),
        )
    )
    return cases


def run_matrix() -> dict[str, Any]:
    """Run the built-in local GitLab evidence matrix."""

    modules = _load_modules()
    temp_root = Path(
        tempfile.mkdtemp(prefix="change-harness-gitlab-sandbox-")
    )
    try:
        cases = _matrix_cases(modules, temp_root)
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
    failed = [case for case in cases if not case["ok"]]
    skipped = [case for case in cases if case["skipped"]]
    passed = [
        case for case in cases if case["ok"] and not case["skipped"]
    ]
    reasons = [
        f"{case['id']}: {case['reason']}" for case in failed
    ]
    matrix_ok = not failed
    matrix_digest = _digest(cases)
    variables = protected_variables_model()
    variables_digest = _digest(variables)
    result_payload = {
        "schema": SCHEMA,
        "mode": "matrix",
        "matrix_digest": matrix_digest,
        "protected_variables_digest": variables_digest,
        "matrix_ok": matrix_ok,
        "reasons": reasons,
        "network": False,
        "secrets": False,
    }
    result_digest = _digest(result_payload)
    return {
        "schema": SCHEMA,
        "provider": PROVIDER,
        "mode": "matrix",
        "network": False,
        "secrets": False,
        "protected_variables": variables,
        "matrix": {
            "ok": matrix_ok,
            "total": len(cases),
            "passed": len(passed),
            "failed": len(failed),
            "skipped": len(skipped),
            "cases": cases,
        },
        "digests": {
            "matrix": matrix_digest,
            "protected_variables": variables_digest,
            "result": result_digest,
        },
        "ok": matrix_ok,
        "result": "passed" if matrix_ok else "failed",
        "reasons": reasons,
        "note": (
            "Local GitLab simulation only; no GitLab API call, no live "
            "runner, and no merge authority."
        ),
    }


def run_fixture(
    base: str | Path,
    head: str | Path,
    test_command: str | None = None,
    *,
    repo: str | Path | None = None,
    policy: str | Path | None = None,
    overlay_paths: Sequence[str] | None = None,
    timeout: int = 600,
    risk: str = "R1",
    replay_result: str | Path | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run one local base-ref fixture and derive its GitLab status evidence."""

    modules = _load_modules()
    try:
        sandbox = modules.base_ref_sandbox.run_sandbox(
            base,
            head,
            test_command,
            repo=repo,
            policy=policy,
            overlay_paths=overlay_paths,
            timeout=timeout,
            replay_result=replay_result,
        )
    except modules.base_ref_sandbox.SandboxError as exc:
        raise GitLabSandboxError(_sanitize_text(str(exc))) from None
    events = _fixture_event()
    decision = decision_from_report(sandbox, risk=risk)
    status = commit_status(events, decision)
    evidence = _sandbox_evidence(sandbox)
    blocking = status_blocking(status)
    reasons = list(evidence["reasons"])
    if blocking:
        reasons.append("commit status is blocking")
    ok = evidence["ok"] and not blocking
    decision_evidence = _decision_evidence(decision)
    status_evidence = _status_evidence(status)
    safe_status = {
        "name": status.get("name"),
        "state": status.get("state"),
        "sha": status.get("sha"),
        "target_url": status.get("target_url"),
        "description": _sanitize_text(
            str(status.get("description", ""))
        ),
    }
    webhook = {
        "body_digest": modules.host_contract.body_digest(
            _json_body(_merge_request_payload())
        ),
        "event": event_record(events),
    }
    result_payload = {
        "schema": SCHEMA,
        "mode": "fixture",
        "sandbox_digest": evidence["result_digest"],
        "decision_digest": decision_evidence["digest"],
        "commit_status_digest": status_evidence["digest"],
        "ok": ok,
        "reasons": reasons,
        "network": False,
        "secrets": False,
    }
    result_digest = _digest(result_payload)
    return {
        "schema": SCHEMA,
        "provider": PROVIDER,
        "mode": "fixture",
        "network": False,
        "secrets": False,
        "webhook": webhook,
        "sandbox": evidence,
        "decision": decision_evidence,
        "commit_status": safe_status,
        "status_blocking": blocking,
        "protected_variables": protected_variables_model(),
        "ok": ok,
        "result": "passed" if ok else "failed",
        "reasons": reasons,
        "digests": {
            "sandbox": evidence["result_digest"],
            "decision": decision_evidence["digest"],
            "commit_status": status_evidence["digest"],
            "result": result_digest,
        },
        "note": (
            "Local GitLab simulation only; no GitLab API call and no merge "
            "authority."
        ),
    }


def _summary(report: Mapping[str, Any]) -> str:
    if report.get("mode") == "matrix":
        matrix = report["matrix"]
        lines = [
            f"gitlab sandbox matrix: "
            f"{'OK' if report['ok'] else 'FAIL'}",
            f"cases: {matrix['total']} total, {matrix['passed']} passed, "
            f"{matrix['failed']} failed, {matrix['skipped']} skipped",
            f"matrix_digest: {report['digests']['matrix']}",
            f"result_digest: {report['digests']['result']}",
        ]
        for case in matrix["cases"]:
            if not case["ok"]:
                lines.append(
                    f"failed: {case['id']}: {case['reason']}"
                )
        return "\n".join(lines)
    sandbox = report["sandbox"]
    lines = [
        f"gitlab sandbox: {'OK' if report['ok'] else 'FAIL'}",
        f"exit_code: {sandbox['exit_code']} ran={sandbox['ran']} "
        f"timed_out={sandbox['timed_out']}",
        f"commit_status: {report['commit_status']['state']} "
        f"(blocking={report['status_blocking']})",
        f"result_digest: {report['digests']['result']}",
    ]
    if report["reasons"]:
        lines.append(
            "reasons: " + "; ".join(str(item) for item in report["reasons"])
        )
    else:
        lines.append("reasons: none")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=None)
    parser.add_argument("--head", default=None)
    parser.add_argument("--test-command", default=None)
    parser.add_argument("--repo", default=None)
    parser.add_argument("--policy", default=None)
    parser.add_argument(
        "--overlay-path",
        action="append",
        dest="overlay_paths",
        metavar="PATH",
    )
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument(
        "--risk",
        choices=("R0", "R1", "R2", "R3", "C0"),
        default="R1",
    )
    parser.add_argument("--replay-result", default=None)
    parser.add_argument("--matrix", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-pass", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.matrix and (args.base is not None or args.head is not None):
            raise GitLabSandboxError(
                "--matrix cannot be combined with --base or --head"
            )
        if args.base is None and args.head is None:
            report = run_matrix()
        else:
            if args.base is None or args.head is None:
                raise GitLabSandboxError(
                    "both --base and --head are required"
                )
            report = run_fixture(
                args.base,
                args.head,
                args.test_command,
                repo=args.repo,
                policy=args.policy,
                overlay_paths=args.overlay_paths,
                timeout=args.timeout,
                risk=args.risk,
                replay_result=args.replay_result,
            )
    except (GitLabSandboxError, OSError, ValueError) as exc:
        print(
            f"gitlab sandbox: {_sanitize_text(str(exc))}",
            file=sys.stderr,
        )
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
