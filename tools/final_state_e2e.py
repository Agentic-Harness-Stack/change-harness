#!/usr/bin/env python
"""Local fake end-to-end harness for the final-state activation chain.

The harness runs one deterministic, offline chain with fakes:

1. ``base-ref`` evidence: a local base/head fixture goes through
   :mod:`tools.base_ref_sandbox`, which overlays the trusted base-owned tests,
   runs the trusted command in a temporary workspace, and removes it.
2. ``reviewers``: three fake reviewer seats produce attestations through
   :func:`change_harness.review.reviewers.orchestrate_review`; a fake signature port
   and the trusted seat registry are checked by
   :func:`change_harness.attestation.verify_quorum`.
3. ``publisher``: a deterministic evidence bundle and merge permit are verified
   by :func:`change_harness.verification.publisher.verify_publisher_input` with a fake
   public-key verifier. No private key or real signature is involved.
4. ``verdict``: a ``change-harness/verdict`` decision is built only when the
   base-ref, reviewer, and publisher stages all pass.
5. ``ruleset``: a ruleset plan is built and checked with the offline
   ``ruleset_plan`` and ``ruleset_apply`` review path.
6. ``activation``: a PPTForge activation candidate is built and previewed. Its
   readiness report must be ready and the preview writes no files.

Every stage reports its own status, reasons, evidence, and digests. The combined
result is ``ok`` only when every stage passed. The harness makes no network
call, starts no live GitHub/GitLab/App/root operation, reads no key material,
and writes only below a temporary directory that is removed before it returns.
It is local fake evidence, not a live record and not a merge authority.

Usage::

    PYTHONPATH=src .venv/bin/python tools/final_state_e2e.py --json --require-pass

Exit codes: ``0`` when inspection completed (pass or fail), ``1`` with
``--require-pass`` when the combined result is not ok, and ``2`` when the
harness could not complete.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

_REPOSITORY = Path(__file__).resolve().parents[1]
_SOURCE = _REPOSITORY / "src"
if str(_SOURCE) not in sys.path:
    sys.path.insert(0, str(_SOURCE))

from change_harness.custody import registry as seat_registry  # noqa: E402
from change_harness.verification.attestation import (  # noqa: E402
    Attestation,
    QuorumPolicy,
    SeatRegistry,
    verify_quorum,
)
from change_harness.host_contract import CHECK_NAME, Decision  # noqa: E402
from change_harness.verification.publisher import (  # noqa: E402
    gate_signing_payload,
    verify_publisher_input,
)
from change_harness.review.reviewer_config import ReviewersConfig  # noqa: E402
from change_harness.review.reviewers import (  # noqa: E402
    FakeReviewerAdapter,
    ReviewRequest,
    orchestrate_review,
)
from change_harness.verification.verify import digest  # noqa: E402

SCHEMA = "change-harness/final-state-e2e/v0.1"
PROVIDER = "final-state-e2e"
MODE = "local-fake"
BASE_SCHEMA_PREFIX = "change-harness/base-ref-sandbox/"
STAGE_IDS = (
    "base-ref",
    "reviewers",
    "publisher",
    "verdict",
    "ruleset",
    "activation",
)
BASE_TEST_COMMAND = "python tests/contract.py"
BASE_DIGEST_KEYS = (
    "base_digest",
    "head_digest",
    "test_digest",
    "environment_digest",
    "output_digest",
    "result_digest",
)
DEFAULT_REPO = "acme/final-state"
DEFAULT_CHANGE_ID = "1"
DEFAULT_BASE_SHA = "a" * 40
DEFAULT_HEAD_SHA = "b" * 40
DEFAULT_TREE_SHA = "c" * 40
DEFAULT_POLICY_DIGEST = "sha256:" + "d" * 64
DEFAULT_RISK = "R3"
DEFAULT_NOW = "2030-01-01T00:00:00Z"
PERMIT_EXPIRES = "2030-01-01T00:10:00Z"
REVIEWER_TTL = timedelta(hours=1)
SEATS = ("adversarial_reviewer", "contracts_reviewer", "primary_reviewer")
REVIEWER_KEYS = {
    "adversarial_reviewer": "reviewer-key-adversarial",
    "contracts_reviewer": "reviewer-key-contracts",
    "primary_reviewer": "reviewer-key-primary",
}
ROOT_KEY_ID = "root-key-final-e2e"
ROOT_PRINCIPAL = "human:owner"
GRANT_ID = "final-e2e-grant"
GATE_KEY_ID = "gate-key-final-e2e"
GATE_SIGNATURE = "fixture-gate-signature"
GATE_PUBLIC_KEY = "fixture-public-key"
ADJUDICATOR_APP_ID = 4242
MERGER_APP_ID = 4243
ADJUDICATOR_INSTALLATION_ID = 5242
MERGER_INSTALLATION_ID = 5243
RULESET_ID = 27826412
GRANT_VALID_FROM = "2099-01-01T00:00:00Z"
GRANT_VALID_UNTIL = "2100-01-01T00:00:00Z"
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
_ABSOLUTE_MARKERS = (
    "/tmp/",
    "/var/folders/",
    "/private/var/",
    "/home/",
    "/users/",
    "appdata\\",
    "file://",
)
_TRAVERSAL = re.compile(r"(?:^|[\\/])\.\.(?:[\\/]|$)")
_WINDOWS_ABSOLUTE = re.compile(r"^[A-Za-z]:[\\/]")
_DIGEST = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")


class FinalStateE2EError(ValueError):
    """The harness cannot build or inspect a deterministic report."""


@dataclass(frozen=True)
class FinalStateInputs:
    """The fixed subject and optional fake inputs for one local E2E run."""

    repo: str = DEFAULT_REPO
    change_id: str = DEFAULT_CHANGE_ID
    base_sha: str = DEFAULT_BASE_SHA
    head_sha: str = DEFAULT_HEAD_SHA
    tree_sha: str = DEFAULT_TREE_SHA
    policy_digest: str = DEFAULT_POLICY_DIGEST
    risk: str = DEFAULT_RISK
    now: str = DEFAULT_NOW
    check_name: str = CHECK_NAME
    base_ref_report: Mapping[str, Any] | None = None
    reviewer_verdicts: Mapping[str, str] | None = None
    permit: Mapping[str, Any] | None = None
    publisher_evidence: Mapping[str, Any] | None = None
    ruleset_desired: Mapping[str, Any] | None = None
    activation_plan: Mapping[str, Any] | None = None


def default_inputs(**overrides: Any) -> FinalStateInputs:
    """Return the fixed local inputs, with named overrides for tests."""

    values: dict[str, Any] = {}
    values.update(overrides)
    return FinalStateInputs(**values)


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")


def _sha256_hex(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _digest(value: Any) -> str:
    return "sha256:" + _sha256_hex(value)


def _normalized_digest(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = _DIGEST.fullmatch(value.strip())
    if match is None:
        return None
    return match.group(1).lower()


def _with_prefix(value: Any) -> str:
    normalized = _normalized_digest(value)
    if normalized is None:
        raise FinalStateE2EError("evidence digest is malformed")
    return "sha256:" + normalized


def _now(inputs: FinalStateInputs) -> datetime:
    try:
        parsed = datetime.fromisoformat(inputs.now.replace("Z", "+00:00"))
    except ValueError as exc:
        raise FinalStateE2EError("fixed evaluation time is malformed") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise FinalStateE2EError("fixed evaluation time must include an offset")
    return parsed.astimezone(UTC)


def _load_tool(name: str, filename: str) -> ModuleType:
    candidates = (
        Path(__file__).resolve().with_name(filename),
        _REPOSITORY / "scripts" / "ops" / filename,
    )
    for path in candidates:
        if not path.is_file():
            continue
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            break
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        previous = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(module)
        finally:
            sys.dont_write_bytecode = previous
        return module
    raise FinalStateE2EError(f"{filename} cannot be loaded")


@lru_cache(maxsize=1)
def _base_ref_module() -> ModuleType:
    return _load_tool("final_state_e2e_base_ref", "base_ref_sandbox.py")


@lru_cache(maxsize=1)
def _ruleset_plan_module() -> ModuleType:
    return _load_tool("final_state_e2e_ruleset_plan", "ruleset_plan.py")


@lru_cache(maxsize=1)
def _ruleset_apply_module() -> ModuleType:
    return _load_tool("final_state_e2e_ruleset_apply", "ruleset_apply.py")


@lru_cache(maxsize=1)
def _activation_module() -> ModuleType:
    return _load_tool("final_state_e2e_activation", "pptforge_activate.py")


def _looks_unsafe_text(value: str) -> bool:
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
    if text.startswith(("/", "\\", "~")):
        return True
    if _WINDOWS_ABSOLUTE.match(text):
        return True
    return any(marker in lowered for marker in _ABSOLUTE_MARKERS)


def _safe_text(value: object, roots: Sequence[Path] = ()) -> str:
    text = str(value)
    for root in roots:
        needle = str(root)
        if needle:
            text = text.replace(needle, "<workdir>")
    if any(marker in text.upper() for marker in SECRET_MARKERS):
        return "secret-bearing detail redacted"
    if _looks_unsafe_text(text):
        return "path detail redacted"
    return text


def _stage(
    stage_id: str,
    ok: bool,
    *,
    reasons: Sequence[str] = (),
    digests: Mapping[str, Any] | None = None,
    evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    digest_map = dict(digests or {})
    evidence_map = dict(evidence or {})
    reason_list = list(dict.fromkeys(reason for reason in reasons if reason))
    if not ok and not reason_list:
        reason_list = [f"{stage_id} stage did not pass"]
    payload = {
        "id": stage_id,
        "ok": bool(ok),
        "reasons": reason_list,
        "digests": digest_map,
        "evidence": evidence_map,
    }
    return {
        "id": stage_id,
        "ok": bool(ok),
        "status": "pass" if ok else "fail",
        "reasons": reason_list,
        "digests": digest_map,
        "evidence": evidence_map,
        "digest": _sha256_hex(payload),
    }


def _upstream_failure(stage_id: str, upstream: str) -> dict[str, Any]:
    return _stage(
        stage_id,
        False,
        reasons=[f"requires the {upstream} stage to pass"],
    )


def _write_fixture(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _run_local_base_fixture(workspace: Path) -> Mapping[str, Any]:
    fixture = workspace / "base-ref-fixture"
    base = fixture / "base"
    head = fixture / "head"
    _write_fixture(
        base,
        "tests/contract.py",
        (
            "from sample import value\n"
            "\n"
            "if value() != 7:\n"
            "    print('contract failed')\n"
            "    raise SystemExit(1)\n"
            "print('contract ok')\n"
        ),
    )
    _write_fixture(base, "src/sample.py", "def value():\n    return 0\n")
    _write_fixture(head, "src/sample.py", "def value():\n    return 7\n")
    _write_fixture(head, "tests/contract.py", "print('head test weakened')\n")
    base_ref = _base_ref_module()
    return base_ref.run_sandbox(base, head, BASE_TEST_COMMAND, timeout=120)


def _base_ref_stage(
    inputs: FinalStateInputs, workspace: Path, roots: Sequence[Path]
) -> dict[str, Any]:
    if inputs.base_ref_report is not None:
        report = dict(inputs.base_ref_report)
    else:
        try:
            report = dict(_run_local_base_fixture(workspace))
        except Exception as exc:  # noqa: BLE001 - a fixture failure is a stage result
            return _stage(
                "base-ref",
                False,
                reasons=[
                    "local base-ref fixture failed: " + _safe_text(type(exc).__name__)
                ],
            )

    digests = {key: _normalized_digest(report.get(key)) for key in BASE_DIGEST_KEYS}
    schema = report.get("schema")
    checks = {
        "schema": isinstance(schema, str) and schema.startswith(BASE_SCHEMA_PREFIX),
        "ok": report.get("ok") is True,
        "passed": report.get("passed") is True,
        "ran": report.get("ran") is True,
        "exit_zero": report.get("exit_code") == 0,
        "not_timed_out": report.get("timed_out") is False,
        "not_duplicate": report.get("duplicate") is False,
        "not_replayed": report.get("replayed") is False,
        "no_digest_mismatch": report.get("digest_mismatch") is False,
        "network_false": report.get("network") is False,
        "secrets_false": report.get("secrets") is False,
        "no_reasons": not report.get("reasons"),
        "digests_present": all(digests[key] is not None for key in BASE_DIGEST_KEYS),
    }
    if all(digests[key] is not None for key in BASE_DIGEST_KEYS):
        try:
            checks["result_digest_binds_evidence"] = (
                _base_ref_module().result_digest(report) == digests["result_digest"]
            )
        except (TypeError, ValueError):
            checks["result_digest_binds_evidence"] = False

    failed = [name for name, value in checks.items() if value is not True]
    evidence = {
        "schema": _safe_text(schema, roots) if isinstance(schema, str) else None,
        "provider": _safe_text(report.get("provider"), roots),
        "hidden_suite": _safe_text(report.get("hidden_suite"), roots),
        "command": _safe_text(
            report.get("command", report.get("test_command")), roots
        ),
        "result": _safe_text(report.get("result"), roots),
        "ran": report.get("ran"),
        "passed": report.get("passed"),
        "exit_code": report.get("exit_code"),
    }
    reasons = (
        ["base-ref evidence failed checks: " + ", ".join(failed)] if failed else []
    )
    return _stage(
        "base-ref",
        not failed,
        reasons=reasons,
        digests={key: digests[key] for key in BASE_DIGEST_KEYS},
        evidence=evidence,
    )


def _reviewer_entries() -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    for index, seat in enumerate(SEATS, start=1):
        entries.append(
            {
                "seat": seat,
                "principal": f"agent:reviewer-{index}",
                "vendor": f"vendor-{index}",
                "model_family": f"model-{index}",
                "framework": f"framework-{index}",
                "context": f"context-{index}",
                "key_id": REVIEWER_KEYS[seat],
            }
        )
    return entries


def _fake_attestation(draft: Any) -> Mapping[str, Any]:
    seat = draft.reviewer.seat
    document = dict(draft.statement)
    document["signature"] = f"fixture-signature:{seat}"
    document["key_id"] = REVIEWER_KEYS[seat]
    return document


def _attestation_from_document(document: Mapping[str, Any]) -> Attestation:
    return Attestation(
        attestation_id=document["attestation_id"],
        change_id=document["change_id"],
        repo=document["repo"],
        base_sha=document["base_sha"],
        head_sha=document["head_sha"],
        seat=document["seat"],
        principal=document["principal"],
        vendor=document["vendor"],
        model_family=document["model_family"],
        framework=document["framework"],
        context=document["context"],
        verdict=document["verdict"],
        issued_at=document["issued_at"],
        expires_at=document["expires_at"],
        signature=document["signature"],
        tree_sha=document.get("tree_sha"),
        policy_digest=document.get("policy_digest"),
        evidence_bundle_digest=document.get("evidence_bundle_digest"),
        grant_id=document.get("grant_id"),
        key_id=document.get("key_id"),
        identity=document.get("identity"),
        bundle=document.get("bundle"),
    )


def _reviewer_stage(
    inputs: FinalStateInputs, base_stage: Mapping[str, Any], workspace: Path
) -> dict[str, Any]:
    if base_stage.get("ok") is not True:
        return _upstream_failure("reviewers", "base-ref")

    verdicts = dict(inputs.reviewer_verdicts or {})
    entries = _reviewer_entries()
    config_entries = [
        {**entry, "command": ["fixture-reviewer", entry["seat"]]} for entry in entries
    ]
    outputs = {
        entry["seat"]: {
            "verdict": verdicts.get(entry["seat"], "APPROVE"),
            "findings": [],
            "comments": [],
        }
        for entry in entries
    }
    try:
        config = ReviewersConfig.from_mapping({"reviewers": config_entries})
        request = ReviewRequest(
            repo=inputs.repo,
            change_id=inputs.change_id,
            base_sha=inputs.base_sha,
            head_sha=inputs.head_sha,
            worktree=workspace,
            tree_sha=inputs.tree_sha,
            policy_digest=inputs.policy_digest,
            grant_id=GRANT_ID,
        )
        session = orchestrate_review(
            config=config,
            request=request,
            adapter=FakeReviewerAdapter(outputs),
            attestation_callback=_fake_attestation,
            now=_now(inputs),
            attestation_ttl=REVIEWER_TTL,
        )
        documents = sorted(session.attestations, key=lambda item: item["attestation_id"])
        attestations = [_attestation_from_document(item) for item in documents]
        registry = SeatRegistry.from_dict(
            {
                "bindings": [
                    {
                        "seat": entry["seat"],
                        "principal": entry["principal"],
                        "vendor": entry["vendor"],
                        "model_family": entry["model_family"],
                        "framework": entry["framework"],
                        "context": entry["context"],
                        "key_id": entry["key_id"],
                    }
                    for entry in entries
                ]
            }
        )

        def signature_verifier(attestation: Attestation) -> bool:
            return (
                attestation.signature
                == f"fixture-signature:{attestation.seat}"
                and attestation.key_id == REVIEWER_KEYS.get(attestation.seat)
            )

        quorum = verify_quorum(
            attestations,
            QuorumPolicy(
                required_seats=len(SEATS),
                require_distinct_vendor=True,
                require_distinct_model_family=True,
                require_distinct_framework=True,
                require_distinct_context=True,
                required_seat_names=SEATS,
            ),
            change_id=inputs.change_id,
            repo=inputs.repo,
            base_sha=inputs.base_sha,
            head_sha=inputs.head_sha,
            signature_verifier=signature_verifier,
            now=_now(inputs),
            registry=registry,
            require_registry=True,
            require_key_ids=True,
            tree_sha=inputs.tree_sha,
            policy_digest=inputs.policy_digest,
            grant_id=GRANT_ID,
        )
    except Exception as exc:  # noqa: BLE001 - reviewer inputs are a stage result
        return _stage(
            "reviewers",
            False,
            reasons=[
                "reviewer or attestation input was refused: "
                + _safe_text(exc.__class__.__name__)
            ],
        )

    evidence = {
        "seats": list(SEATS),
        "attestations": len(attestations),
        "accepted": len(quorum.accepted_attestations),
        "required_seats": quorum.required_seats,
        "missing_seats": quorum.missing_seats,
        "authority_set_hash": quorum.authority_set_hash,
        "rejections": [
            {
                "attestation_id": rejection.attestation_id,
                "code": rejection.code,
                "detail": _safe_text(rejection.detail),
            }
            for rejection in quorum.rejections
        ],
        "session_ok": session.ok,
        "session_complete": session.complete,
    }
    checks = {
        "session_ok": session.ok is True,
        "quorum_ok": quorum.ok is True,
        "all_attestations_accepted": (
            len(quorum.accepted_attestations) == len(attestations) == len(SEATS)
        ),
    }
    failed = [name for name, value in checks.items() if value is not True]
    reason_list = (
        ["reviewer quorum failed checks: " + ", ".join(failed)] if failed else []
    )
    quorum_summary = {
        "ok": quorum.ok,
        "accepted_principals": list(quorum.accepted_principals),
        "authority_set_hash": quorum.authority_set_hash,
        "missing_seat_names": list(quorum.missing_seat_names),
        "rejections": [
            {
                "attestation_id": rejection.attestation_id,
                "code": rejection.code,
            }
            for rejection in quorum.rejections
        ],
    }
    return _stage(
        "reviewers",
        not failed,
        reasons=reason_list,
        digests={
            "attestations_digest": _sha256_hex(documents),
            "quorum_digest": _sha256_hex(quorum_summary),
        },
        evidence=evidence,
    )


def _fake_bundle(
    inputs: FinalStateInputs, reviewer_stage: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "bundle_id": "bundle-final-e2e",
        "repo": inputs.repo,
        "change_id": inputs.change_id,
        "contract_digest": "sha256:" + "1" * 64,
        "nonce": "final-state-e2e-bundle-nonce",
        "subject": {
            "base_sha": inputs.base_sha,
            "head_sha": inputs.head_sha,
            "tree_sha": inputs.tree_sha,
            "patch_digest": "sha256:" + "2" * 64,
        },
        "policy": {
            "bundle_digest": inputs.policy_digest,
            "engine_version": "final-state-e2e",
            "risk_class": inputs.risk,
        },
        "producer": {
            "seat": "primary_reviewer",
            "principal": "agent:reviewer-1",
            "vendor": "vendor-1",
            "model": "fixture",
            "framework": "fixture",
        },
        "verifier": {
            "id": "fixture-verifier",
            "version": "1",
            "kind": "ci",
            "independence": "fixture",
        },
        "execution": {
            "runner_id": "fixture-runner",
            "started_at": inputs.now,
            "ended_at": inputs.now,
            "commands": [{"argv": ["base-ref"], "exit_code": 0}],
        },
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:fixture",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": (
                f"{inputs.repo}/.github/workflows/verdict.yml@refs/heads/main"
            ),
            "ref": "refs/heads/main",
            "sha": "d" * 40,
            "repository": inputs.repo,
            "event_name": "workflow_run",
            "verified": True,
        },
        "gate_verdict": {"verdict": "PASS", "computed_at": inputs.now},
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
            "skipped_ids": [],
            "test_files_changed": False,
        },
        "verdict": "PASS",
        "signatures": [],
        "created_at": inputs.now,
        "reviewer_quorum": {
            "ok": reviewer_stage.get("ok") is True,
            "digest": reviewer_stage.get("digests", {}).get("quorum_digest"),
        },
    }


def _fake_permit(bundle: Mapping[str, Any], inputs: FinalStateInputs) -> dict[str, Any]:
    return {
        "schema": "change-harness/merge-permit/v0.1",
        "permit_id": "permit-final-e2e-1",
        "phase": "consumption",
        "nonce": "final-state-e2e-permit-nonce",
        "repo": inputs.repo,
        "change_id": inputs.change_id,
        "contract_digest": bundle["contract_digest"],
        "base_sha": inputs.base_sha,
        "head_sha": inputs.head_sha,
        "head_tree_sha": inputs.tree_sha,
        "result_tree_sha": inputs.tree_sha,
        "merge_group_ref": (
            f"refs/heads/gh-readonly-queue/main/pr-{inputs.change_id}"
        ),
        "policy_digest": inputs.policy_digest,
        "gate_digest": "sha256:" + "5" * 64,
        "evidence_bundle_digest": digest(bundle),
        "authority_set_hash": "sha256:" + "6" * 64,
        "risk_class": inputs.risk,
        "epoch": 1,
        "revocation_digest": "sha256:" + "7" * 64,
        "ledger_seq": 1,
        "issued_at": inputs.now,
        "expires_at": PERMIT_EXPIRES,
        "consumption_slot": "slot-final-e2e",
        "app_id": 0,
        "installation_id": 0,
        "check_run_id": 0,
        "ci_oidc": bundle["ci_oidc"],
        "verification_digest": "sha256:" + "8" * 64,
        "artifact_digest": "sha256:" + "9" * 64,
        "test_set_digest": "sha256:" + "0" * 64,
        "signatures": [],
    }


def _fake_publisher_evidence(bundle: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "signature": GATE_SIGNATURE,
        "key_id": GATE_KEY_ID,
        "evidence_bundle_digest": digest(bundle),
    }


def _publisher_stage(
    inputs: FinalStateInputs,
    base_stage: Mapping[str, Any],
    reviewer_stage: Mapping[str, Any],
    roots: Sequence[Path],
) -> dict[str, Any]:
    if base_stage.get("ok") is not True:
        return _upstream_failure("publisher", "base-ref")
    if reviewer_stage.get("ok") is not True:
        return _upstream_failure("publisher", "reviewers")

    try:
        bundle = _fake_bundle(inputs, reviewer_stage)
        permit = (
            dict(inputs.permit)
            if inputs.permit is not None
            else _fake_permit(bundle, inputs)
        )
        evidence = (
            dict(inputs.publisher_evidence)
            if inputs.publisher_evidence is not None
            else _fake_publisher_evidence(bundle)
        )
        expected_payload = gate_signing_payload(digest(permit), digest(bundle))

        def verifier(payload: bytes, signature: str, public_key: str) -> bool:
            return (
                payload == expected_payload
                and signature == GATE_SIGNATURE
                and public_key == GATE_PUBLIC_KEY
            )

        result = verify_publisher_input(
            bundle,
            permit,
            evidence,
            repo=inputs.repo,
            base_sha=inputs.base_sha,
            head_sha=inputs.head_sha,
            tree_sha=inputs.tree_sha,
            policy_digest=inputs.policy_digest,
            check_name=inputs.check_name,
            now=_now(inputs),
            verifier=verifier,
            public_key=GATE_PUBLIC_KEY,
        )
    except Exception as exc:  # noqa: BLE001 - publisher inputs are a stage result
        return _stage(
            "publisher",
            False,
            reasons=[
                "publisher verification could not run: "
                + _safe_text(exc.__class__.__name__, roots)
            ],
        )

    checks = {
        "ok": result.ok is True,
        "status_success": result.status == "success",
        "signature_verified": result.signature_verification == "verified",
        "cryptographic_trust": result.cryptographic_trust is True,
        "check_name": result.check_name == inputs.check_name,
        "not_merge_authority": result.authorizes_merge is False,
        "repo": result.repo == inputs.repo,
        "base_sha": result.base_sha == inputs.base_sha,
        "head_sha": result.head_sha == inputs.head_sha,
        "tree_sha": result.tree_sha == inputs.tree_sha,
        "policy_digest": result.policy_digest == inputs.policy_digest,
    }
    failed = [name for name, value in checks.items() if value is not True]
    reasons = (
        ["publisher verification failed checks: " + ", ".join(failed)]
        if failed
        else []
    )
    if not failed and result.reasons:
        reasons = [_safe_text(reason, roots) for reason in result.reasons]
    evidence = {
        "status": _safe_text(result.status, roots),
        "signature_verification": _safe_text(result.signature_verification, roots),
        "signature_format": _safe_text(result.signature_format, roots),
        "fake_verifier": True,
        "check_name": _safe_text(result.check_name, roots),
        "repo": _safe_text(result.repo, roots),
        "permit_id": _safe_text(result.permit_id, roots),
        "authorizes_merge": result.authorizes_merge,
    }
    return _stage(
        "publisher",
        not failed,
        reasons=reasons,
        digests={
            "permit_digest": result.permit_digest,
            "evidence_bundle_digest": result.evidence_bundle_digest,
            "gate_signature_digest": result.gate_signature_digest,
            "idempotency_key": result.idempotency_key,
        },
        evidence=evidence,
    )


def _verdict_stage(
    inputs: FinalStateInputs,
    base_stage: Mapping[str, Any],
    reviewer_stage: Mapping[str, Any],
    publisher_stage: Mapping[str, Any],
) -> dict[str, Any]:
    for upstream in ("base-ref", "reviewers", "publisher"):
        stage = {
            "base-ref": base_stage,
            "reviewers": reviewer_stage,
            "publisher": publisher_stage,
        }[upstream]
        if stage.get("ok") is not True:
            return _upstream_failure("verdict", upstream)

    try:
        evidence_digests = (
            _with_prefix(base_stage["digests"]["result_digest"]),
            _with_prefix(reviewer_stage["digests"]["quorum_digest"]),
            _with_prefix(publisher_stage["digests"]["evidence_bundle_digest"]),
        )
        decision = Decision(
            verdict="pass",
            risk=inputs.risk,
            evidence_digests=evidence_digests,
            check_name=inputs.check_name,
        )
    except Exception as exc:  # noqa: BLE001 - verdict input is a stage result
        return _stage(
            "verdict",
            False,
            reasons=["trusted verdict could not be built: " + _safe_text(exc)],
        )

    document = {
        "schema": "change-harness/host-contract/v0.1",
        "verdict": decision.verdict,
        "risk": decision.risk,
        "check_name": decision.check_name,
        "reasons": list(decision.reasons),
        "evidence_digests": list(decision.evidence_digests),
    }
    checks = {
        "verdict_pass": decision.verdict == "pass",
        "risk": decision.risk == inputs.risk,
        "check_name": decision.check_name == inputs.check_name,
        "evidence_bound": len(decision.evidence_digests) == 3,
        "no_reasons": not decision.reasons,
    }
    failed = [name for name, value in checks.items() if value is not True]
    return _stage(
        "verdict",
        not failed,
        reasons=(
            ["trusted verdict failed checks: " + ", ".join(failed)]
            if failed
            else []
        ),
        digests={"verdict_digest": _digest(document)},
        evidence={
            "verdict": decision.verdict,
            "risk": decision.risk,
            "check_name": decision.check_name,
            "evidence_digests": list(decision.evidence_digests),
            "live_publish": False,
            "authorizes_merge": False,
        },
    )


def _fake_ruleset_plan(inputs: FinalStateInputs) -> dict[str, Any]:
    plan_module = _ruleset_plan_module()
    return plan_module.build_ruleset_plan(
        required_checks=("base-ref",),
        required_apps={
            "change-harness/verdict": ADJUDICATOR_APP_ID,
            "change-harness/root-approval": ADJUDICATOR_APP_ID,
        },
        remove_bypass_actors=True,
        merge_queue=True,
        strict=True,
        name="main protection",
        branch="~DEFAULT_BRANCH",
    )


def _ruleset_stage(
    inputs: FinalStateInputs, verdict_stage: Mapping[str, Any], roots: Sequence[Path]
) -> dict[str, Any]:
    if verdict_stage.get("ok") is not True:
        return _upstream_failure("ruleset", "verdict")

    try:
        plan_module = _ruleset_plan_module()
        apply_module = _ruleset_apply_module()
        desired = (
            dict(inputs.ruleset_desired)
            if inputs.ruleset_desired is not None
            else _fake_ruleset_plan(inputs)
        )
        current = copy.deepcopy(desired)
        current["id"] = RULESET_ID
        report = apply_module.check_ruleset_change(
            current,
            desired,
            expected_app={
                "name": "change-harness-adjudicator",
                "app_id": ADJUDICATOR_APP_ID,
            },
        )
        desired_digest = plan_module.ruleset_digest(desired)
    except Exception as exc:  # noqa: BLE001 - ruleset review is a stage result
        code = getattr(exc, "code", None)
        detail = _safe_text(code if isinstance(code, str) else exc, roots)
        return _stage(
            "ruleset",
            False,
            reasons=["ruleset plan or audit was refused: " + detail],
        )

    audit = report.get("audit")
    diff = report.get("diff")
    errors = report.get("errors")
    request = report.get("request")
    request_body = request.get("body") if isinstance(request, Mapping) else None
    checks = {
        "check_ok": report.get("ok") is True,
        "audit_ok": isinstance(audit, Mapping) and audit.get("ok") is True,
        "diff_ok": isinstance(diff, Mapping) and diff.get("ok") is True,
        "no_errors": errors == [],
        "desired_digest": report.get("desired_digest") == desired_digest,
        "request_matches_desired": (
            isinstance(request, Mapping)
            and request.get("body_digest") == desired_digest
        ),
        "no_bypass_actors": (
            isinstance(request_body, Mapping)
            and request_body.get("bypass_actors") == []
        ),
    }
    failed = [name for name, value in checks.items() if value is not True]
    reason_list = (
        ["ruleset plan or audit failed checks: " + ", ".join(failed)]
        if failed
        else []
    )
    evidence = {
        "ruleset_id": report.get("ruleset_id"),
        "current_digest": report.get("current_digest"),
        "desired_digest": report.get("desired_digest"),
        "diff_ok": isinstance(diff, Mapping) and diff.get("ok") is True,
        "audit_ok": isinstance(audit, Mapping) and audit.get("ok") is True,
        "error_codes": [
            str(item.get("code"))
            for item in (errors if isinstance(errors, list) else [])
            if isinstance(item, Mapping)
        ],
    }
    return _stage(
        "ruleset",
        not failed,
        reasons=reason_list,
        digests={
            "current_digest": report.get("current_digest"),
            "desired_digest": report.get("desired_digest"),
            "audit_digest": _digest(audit) if audit is not None else None,
            "diff_digest": _digest(diff) if diff is not None else None,
            "request_digest": (
                report.get("request", {}).get("body_digest")
                if isinstance(report.get("request"), Mapping)
                else None
            ),
        },
        evidence=evidence,
    )


def _fake_grant() -> dict[str, Any]:
    return {
        "grant_id": GRANT_ID,
        "valid_from": GRANT_VALID_FROM,
        "valid_until": GRANT_VALID_UNTIL,
        "scopes": [
            {
                "paths": ["docs/**", "templates/hosts/**"],
                "risk": "R1",
                "required_seats": list(SEATS[:2]),
            }
        ],
    }


def _activation_plan(
    inputs: FinalStateInputs,
    *,
    reviewers: Sequence[Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    entries = [dict(entry) for entry in (reviewers or _reviewer_entries())]
    document = {
        "schema": seat_registry.SEAT_REGISTRY_SCHEMA,
        "version": 1,
        "epoch": 0,
        "description": "Root-signed final-state E2E reviewer registry candidate.",
        "bindings": entries,
    }
    signed = seat_registry.sign_registry(
        document,
        key_id=ROOT_KEY_ID,
        signer=lambda payload: "sig-" + hashlib.sha256(payload).hexdigest(),
    )
    return {
        "repo": inputs.repo,
        "reviewers": entries,
        "grant": _fake_grant(),
        "root_principal": ROOT_PRINCIPAL,
        "base_ref_check": "base-ref / base-ref",
        "apps": {
            "adjudicator": {
                "app_id": ADJUDICATOR_APP_ID,
                "installation_id": ADJUDICATOR_INSTALLATION_ID,
            },
            "merger": {
                "app_id": MERGER_APP_ID,
                "installation_id": MERGER_INSTALLATION_ID,
            },
        },
        "registry": signed,
    }


def _activation_stage(
    inputs: FinalStateInputs,
    ruleset_stage: Mapping[str, Any],
    workspace: Path,
    roots: Sequence[Path],
) -> dict[str, Any]:
    if ruleset_stage.get("ok") is not True:
        return _upstream_failure("activation", "ruleset")

    activation_module = _activation_module()
    try:
        plan = (
            dict(inputs.activation_plan)
            if inputs.activation_plan is not None
            else _activation_plan(inputs)
        )
        activation = activation_module.build_activation(plan)
        activation_module.validate_activation(activation)
        preview = activation_module.preview_activation(workspace, activation)
    except Exception as exc:  # noqa: BLE001 - activation readiness is a stage result
        message = str(exc)
        if "placeholder" in message.lower() or "REPLACE_WITH" in message.upper():
            reason = "activation plan contains a placeholder value"
        else:
            reason = "activation readiness was refused: " + _safe_text(
                message, roots
            )
        return _stage("activation", False, reasons=[reason])

    readiness = activation.get("readiness")
    required_checks = activation.get("required_checks")
    checks = {
        "activation_schema": (
            activation.get("schema") == activation_module.ACTIVATION_SCHEMA
        ),
        "readiness_ready": isinstance(readiness, Mapping)
        and readiness.get("ready") is True,
        "readiness_status": isinstance(readiness, Mapping)
        and readiness.get("status") == "ready",
        "candidate_only": activation.get("candidate_only") is True,
        "live_writes_false": activation.get("live_writes") is False,
        "private_keys_false": activation.get("private_keys") is False,
        "unsigned": activation.get("unsigned") is True,
        "verdict_required": isinstance(required_checks, list)
        and activation_module.VERDICT_CHECK in required_checks,
        "base_ref_required": isinstance(required_checks, list)
        and activation_module._observed_base_ref_check(required_checks)
        is not None,
        "root_approval_required": isinstance(required_checks, list)
        and activation_module.ROOT_APPROVAL_CHECK in required_checks,
        "quality_matrix": isinstance(required_checks, list)
        and all(name in required_checks for name in activation_module.QUALITY_CHECKS),
        "preview_mode": preview.get("mode") == "preview",
        "preview_only": preview.get("dry_run") is True
        and preview.get("candidate_only") is True,
    }
    failed = [name for name, value in checks.items() if value is not True]
    reason_list = (
        ["activation readiness failed checks: " + ", ".join(failed)]
        if failed
        else []
    )
    candidate_paths = activation.get("candidate_paths")
    if not isinstance(candidate_paths, Mapping):
        candidate_paths = {}
    evidence = {
        "status": _safe_text(activation.get("status"), roots),
        "readiness": _safe_text(readiness.get("status"), roots)
        if isinstance(readiness, Mapping)
        else None,
        "ready": isinstance(readiness, Mapping) and readiness.get("ready") is True,
        "candidate_only": activation.get("candidate_only"),
        "live_writes": activation.get("live_writes"),
        "unsigned": activation.get("unsigned"),
        "private_keys": activation.get("private_keys"),
        "candidate_paths": {
            key: _safe_text(value, roots)
            for key, value in candidate_paths.items()
        },
        "required_checks": [
            _safe_text(name, roots)
            for name in (required_checks if isinstance(required_checks, list) else [])
        ],
        "registry_digest": (
            readiness.get("root", {}).get("registry_digest")
            if isinstance(readiness, Mapping)
            and isinstance(readiness.get("root"), Mapping)
            else None
        ),
        "signature_key_id": (
            readiness.get("root", {}).get("signature_key_id")
            if isinstance(readiness, Mapping)
            and isinstance(readiness.get("root"), Mapping)
            else None
        ),
        "external_actions": len(readiness.get("external_actions", []))
        if isinstance(readiness, Mapping)
        and isinstance(readiness.get("external_actions"), list)
        else 0,
    }
    preview_digests = preview.get("digests")
    if not isinstance(preview_digests, Mapping):
        preview_digests = {}
    return _stage(
        "activation",
        not failed,
        reasons=reason_list,
        digests={
            "activation_digest": preview.get("digest"),
            "config_digest": preview_digests.get(activation_module.CONFIG_FILE),
            "profile_digest": preview_digests.get(activation_module.PROFILE_FILE),
            "registry_digest": evidence["registry_digest"],
        },
        evidence=evidence,
    )


def run_final_state_e2e(inputs: FinalStateInputs | None = None) -> dict[str, Any]:
    """Run the complete local fake chain and return one deterministic report."""

    active = inputs or default_inputs()
    if not isinstance(active, FinalStateInputs):
        raise FinalStateE2EError("inputs must be FinalStateInputs")
    try:
        _now(active)
    except FinalStateE2EError:
        raise
    except (TypeError, ValueError) as exc:
        raise FinalStateE2EError("inputs are malformed") from exc

    try:
        with tempfile.TemporaryDirectory(
            prefix="change-harness-final-state-e2e-"
        ) as temporary:
            workspace = Path(temporary)
            roots = (workspace, _REPOSITORY, Path.home())
            base_stage = _base_ref_stage(active, workspace, roots)
            reviewer_stage = _reviewer_stage(active, base_stage, workspace)
            publisher_stage = _publisher_stage(
                active, base_stage, reviewer_stage, roots
            )
            verdict_stage = _verdict_stage(
                active, base_stage, reviewer_stage, publisher_stage
            )
            ruleset_stage = _ruleset_stage(active, verdict_stage, roots)
            activation_stage = _activation_stage(
                active, ruleset_stage, workspace, roots
            )
    except (OSError, ValueError) as exc:
        raise FinalStateE2EError("the temporary E2E workspace failed") from exc

    stages = [
        base_stage,
        reviewer_stage,
        publisher_stage,
        verdict_stage,
        ruleset_stage,
        activation_stage,
    ]
    failed_stages = [stage for stage in stages if stage["ok"] is not True]
    reasons: list[str] = []
    for stage in failed_stages:
        for reason in stage["reasons"]:
            reasons.append(f"{stage['id']}: {reason}")
    reasons = list(dict.fromkeys(reasons))
    ok = not failed_stages
    summary = {
        "total": len(stages),
        "passed": sum(1 for stage in stages if stage["ok"] is True),
        "failed": len(failed_stages),
        "skipped": 0,
    }
    inputs_payload = {
        "repo": active.repo,
        "change_id": active.change_id,
        "base_sha": active.base_sha,
        "head_sha": active.head_sha,
        "tree_sha": active.tree_sha,
        "policy_digest": active.policy_digest,
        "risk": active.risk,
        "now": active.now,
        "check_name": active.check_name,
    }
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "provider": PROVIDER,
        "mode": MODE,
        "network": False,
        "secrets": False,
        "live_writes": False,
        "private_keys": False,
        "inputs": inputs_payload,
        "stages": stages,
        "summary": summary,
        "ok": ok,
        "result": "passed" if ok else "failed",
        "reasons": reasons,
        "digests": {
            stage["id"]: stage["digest"]
            for stage in stages
        },
        "note": (
            "Local fake final-state evidence only. It is not a live GitHub, "
            "GitLab, root, or GitHub App run, involves no real key or "
            "signature, and is not a merge authority."
        ),
    }
    report["digests"]["result"] = _sha256_hex(report)
    return report


def _summary(report: Mapping[str, Any]) -> str:
    summary = report.get("summary", {})
    lines = [
        f"final-state e2e: {'OK' if report.get('ok') else 'FAIL'}",
        "stages: "
        + ", ".join(
            f"{stage['id']}={stage['status']}"
            for stage in report.get("stages", [])
            if isinstance(stage, Mapping)
        ),
        "summary: "
        f"{summary.get('passed', 0)} passed, "
        f"{summary.get('failed', 0)} failed, "
        f"{summary.get('skipped', 0)} skipped",
        f"result_digest: {report.get('digests', {}).get('result')}",
    ]
    reasons = report.get("reasons", [])
    if reasons:
        lines.append("reasons: " + "; ".join(str(reason) for reason in reasons))
    else:
        lines.append("reasons: none")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the JSON report")
    parser.add_argument(
        "--require-pass",
        action="store_true",
        help="exit 1 unless every stage passes",
    )
    args = parser.parse_args(argv)
    try:
        report = run_final_state_e2e()
    except (FinalStateE2EError, OSError, ValueError) as exc:
        print(f"final-state e2e: {exc}", file=sys.stderr)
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
