#!/usr/bin/env python3
"""Fail-closed local acceptance matrix for the v0.2 single-repository release.

The v0.2 release scope is one GitHub repository at R0/R1/R2, a C0 root-approval
block, reviewer quorum, publisher/merger separation, and a single-tenant
control plane. Most of those gates need live GitHub, App, OAuth, or root
credentials. This tool runs every part that can be tested deterministically and
offline, and it reports the rest as ``blocked`` or ``skipped`` with an explicit
reason. It never turns a missing external material into a pass.

Checks:

* ``policy_overlay_r2`` -- the PPTForge Phase B overlay keeps the ceiling at R2,
  leaves no effective R3 path, keeps the C0 floor, and ``ch policy calibrate``
  plus ``ch demo`` produce the expected overlay.
* ``reviewer_plan_quorum`` -- the Phase B reviewer plan is accepted, three
  fixture seats form a quorum through the real registry/quorum code, and
  expired, forged, wrong-binding, duplicate, and missing-seat fixtures fail.
* ``c0_grant_positive_negative`` -- a signed standing grant authorizes an
  in-scope C0 docs path, and missing signature/quorum/seat, expiry, protected
  paths, traversal, and out-of-scope paths fail closed.
* ``publication_merger_fail_closed`` -- the real publisher and merger role
  packages run against fake hosts, audits, verifiers, and the control-plane
  publication wire. A success never authorizes a merge, and host/audit/verifier
  failures never reach the write.
* ``upgrade_drill_local`` -- the control-plane backup/upgrade/rollback drill in
  ``--runtime local`` mode, when its documented preconditions are available.
* ``docs_pins_trust`` -- docs integrity, live gate pins, trust policy, plan,
  encoding, and OSS integration readiness.
* ``artifact_manifest`` -- the supplied release artifact manifest is present,
  parseable, non-empty, and has unique artifact names.
* live checks are always ``blocked``: real R0/R1/R2 canaries, root approval,
  hosted Remote UI/OAuth (out of v0.2 scope), live ruleset application, and a
  host publisher/merger drill.

The report is local evidence only. It is not a release authorization, not a
live GitHub/App/root run, and not a merge authority.

Usage::

    python3 tools/v02_release_acceptance.py --json --require-pass
    python3 tools/v02_release_acceptance.py --json --require-pass \\
        --artifact-manifest /path/to/release-artifacts.json

Exit codes: ``0`` when the local matrix passed, ``1`` with ``--require-pass``
when it did not, and ``2`` when the harness could not run.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_REPOSITORY = Path(__file__).resolve().parents[1]
for _entry in (
    _REPOSITORY / "src",
    _REPOSITORY / "services" / "publisher" / "src",
    _REPOSITORY / "services" / "merger" / "src",
    _REPOSITORY / "services" / "control-plane" / "src",
):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

SCHEMA = "change-harness/v02-release-acceptance/v0.1"
PROVIDER = "v02-release-acceptance"
MODE = "local-deterministic"
NOW_TEXT = "2026-12-11T00:00:00Z"
NOW = datetime(2026, 12, 11, tzinfo=UTC)
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
CHECK_ID = "change-harness/verdict"
REPO = "acme/v02-canary"
APP_ID = 4242
INSTALLATION_ID = 99
CHANGE = "pr-2"
BASE_SHA = "a" * 40
HEAD_SHA = "b" * 40
TREE_SHA = "c" * 40
POLICY_DIGEST = "sha256:" + "d" * 64
PERMIT_DIGEST = "sha256:" + "e" * 64
EVIDENCE_DIGEST = "sha256:" + "f" * 64
GATE_DIGEST = "sha256:" + "1" * 64
MERGE_COMMIT = "9" * 40
REVIEWER_SEATS = ("primary_reviewer", "adversarial_reviewer", "contracts_reviewer")
REVIEWER_KEYS = {seat: f"fixture-key-{seat}" for seat in REVIEWER_SEATS}
C0_PATH = "docs/design/canary.md"
C0_GRANT_SCOPE = "docs/design/**"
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
ABSOLUTE_MARKERS = (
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
_EXTERNAL_BLOCKERS = (
    (
        "live_github_r0_r1_r2_canaries",
        "live R0/R1/R2 canaries require a pilot GitHub repository, real reviewer "
        "keys, and installed Apps",
    ),
    (
        "live_c0_root_approval",
        "the C0 root-approval canary requires the consumer offline root key and a "
        "live approval artifact",
    ),
    (
        "live_ruleset_apply",
        "live ruleset export/diff/apply requires the repository, App installation, "
        "and C0 root approval",
    ),
    (
        "live_publisher_merger_host",
        "a real publisher/merger host drill requires separate App installations and "
        "a disposable repository",
    ),
    (
        "live_release_signing",
        "tagging, artifact signing, and publishing are release operations and are "
        "outside this local harness",
    ),
)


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
    return "sha256:" + match.group(1).lower()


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
    return any(marker in lowered for marker in ABSOLUTE_MARKERS)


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


def _record(
    check_id: str,
    status: str,
    *,
    required: bool,
    reasons: Sequence[str] = (),
    digests: Mapping[str, Any] | None = None,
    evidence: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if status not in ("pass", "fail", "skipped", "blocked"):
        raise ValueError("unknown check status")
    ok = True if status == "pass" else False if status == "fail" else None
    reason_list = list(dict.fromkeys(reason for reason in reasons if reason))
    if status in ("fail", "skipped", "blocked") and not reason_list:
        reason_list = [f"{check_id} did not pass"]
    payload = {
        "id": check_id,
        "required": bool(required),
        "status": status,
        "reasons": reason_list,
        "digests": dict(digests or {}),
        "evidence": dict(evidence or {}),
    }
    return {
        "id": check_id,
        "required": bool(required),
        "ok": ok,
        "status": status,
        "reasons": reason_list,
        "digests": dict(digests or {}),
        "evidence": dict(evidence or {}),
        "digest": _sha256_hex(payload),
    }


def _pass(check_id: str, *, required: bool = True, reasons: Sequence[str] = (),
          digests: Mapping[str, Any] | None = None,
          evidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return _record(
        check_id,
        "pass",
        required=required,
        reasons=reasons,
        digests=digests,
        evidence=evidence,
    )


def _fail(check_id: str, reasons: Sequence[str], *,
          required: bool = True,
          digests: Mapping[str, Any] | None = None,
          evidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return _record(
        check_id,
        "fail",
        required=required,
        reasons=reasons,
        digests=digests,
        evidence=evidence,
    )


def _skipped(check_id: str, reasons: Sequence[str], *,
             required: bool = False,
             evidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return _record(
        check_id,
        "skipped",
        required=required,
        reasons=reasons,
        evidence=evidence,
    )


def _blocked(check_id: str, reasons: Sequence[str]) -> dict[str, Any]:
    return _record(
        check_id,
        "blocked",
        required=False,
        reasons=reasons,
        evidence={"live_external": True, "local_substitute": False},
    )


def _run_check(
    check_id: str, required: bool, func: Callable[[], dict[str, Any]]
) -> dict[str, Any]:
    try:
        result = func()
    except Exception as exc:  # noqa: BLE001 - a fixture failure is a check result
        return _fail(
            check_id,
            [f"{check_id} could not run: {_safe_text(type(exc).__name__)}"],
            required=required,
        )
    if not isinstance(result, dict) or result.get("id") != check_id:
        return _fail(
            check_id,
            [f"{check_id} returned an invalid result"],
            required=required,
        )
    return result


def _probe(pattern: str) -> str:
    if pattern.endswith("/**"):
        return pattern[:-3] + "/probe.txt"
    return pattern


def _check_policy(root: Path) -> dict[str, Any]:
    from change_harness.demo import run_demo
    from change_harness.policy import classify, load_policy
    from change_harness.policy.calibration import calibrate

    overlay_path = root / "examples" / "pptforge" / "phase-b" / "consumer.policy.json"
    universal_path = root / "policies" / "universal.policy.json"
    overlay = json.loads(overlay_path.read_text(encoding="utf-8-sig"))
    universal = load_policy(universal_path)
    merged = load_policy(overlay_path)

    expected_risk = {
        "README.md": "R0",
        "docs/design/probe.txt": "R0",
        "docs/reviews/probe.txt": "R0",
        "docs/status.md": "R0",
        "docs/plan.json": "R0",
        "docs/roadmap.md": "R0",
        "src/pptforge/app.py": "R2",
        "tests/test_app.py": "R1",
        ".github/workflows/ci.yml": "C0",
        "root/authority.yaml": "C0",
        "policies/consumer.policy.json": "C0",
        "ops/deploy.sh": "C0",
        "unknown/path.bin": "C0",
    }
    observed = {
        path: classify([path], merged)["risk"] for path in expected_risk
    }
    checks: dict[str, bool] = {
        "overlay_schema": overlay.get("schema")
        == "change-harness/policy-overlay/v0.1",
        "extends_universal": overlay.get("extends") == "universal",
        "overlay_ceiling_r2": overlay.get("risk_ceiling") == "R2",
        "merged_ceiling_r2": merged.get("risk_ceiling") == "R2",
        "overlay_default_c0": overlay.get("default_risk") == "C0",
        "merged_default_c0": merged.get("default_risk") == "C0",
        "no_r3_override": not overlay.get("r3")
        and all(
            value != "R3"
            for value in (overlay.get("risk_overrides") or {}).values()
        ),
        "classification_matches": observed == expected_risk,
        "no_effective_r3": all(
            risk != "R3" for risk in observed.values()
        ),
    }

    overrides = overlay.get("risk_overrides") or {}
    demotions = set(overlay.get("demotions") or [])
    universal_r3 = [
        str(pattern) for pattern in (universal.get("r3") or [])
    ]
    checks["demotions_match_overrides"] = all(
        key.startswith("risk_overrides[")
        and key.endswith("]")
        and key[len("risk_overrides[") : -1] in overrides
        for key in demotions
    ) and all(
        f"risk_overrides[{pattern}]" in demotions for pattern in universal_r3
    )

    probe_paths = [
        *(
            "README.md",
            "docs/design/probe.txt",
            "docs/reviews/probe.txt",
            "docs/status.md",
            "docs/plan.json",
            "docs/roadmap.md",
        ),
        *(_probe(str(pattern)) for pattern in overrides),
    ]
    effective_r3 = sorted(
        {
            path
            for path in probe_paths
            if classify([path], merged)["risk"] == "R3"
        }
    )
    checks["probe_paths_not_r3"] = not effective_r3

    plan = {
        "profile": "v02-release-canary",
        "risk_overrides": {
            "README.md": "R0",
            "docs/**": "R0",
            "src/demo/**": "R2",
            "tests/**": "R1",
        },
        "demotions": [
            "risk_overrides[README.md]",
            "risk_overrides[docs/**]",
        ],
        "risk_ceiling": "R2",
        "default_risk": "C0",
        "c0": ["policies/**"],
    }
    with tempfile.TemporaryDirectory(prefix="v02-policy-") as temporary:
        base = Path(temporary)
        written = base / "policies" / "consumer.policy.json"
        calibration = calibrate(plan, write=True, out=written)
        calibrated = load_policy(written)
        calibrated_risks = {
            "src/demo/probe.py": classify(["src/demo/probe.py"], calibrated)["risk"],
            "docs/guide.md": classify(["docs/guide.md"], calibrated)["risk"],
            "tests/test_app.py": classify(["tests/test_app.py"], calibrated)["risk"],
            "unknown/path.bin": classify(["unknown/path.bin"], calibrated)["risk"],
        }
        checks["calibration_ok"] = calibration.get("ok") is True
        checks["calibration_written"] = calibration.get("written") is True
        checks["calibration_r2"] = calibration.get("risk_ceiling") == "R2"
        checks["calibration_risks"] = calibrated_risks == {
            "src/demo/probe.py": "R2",
            "docs/guide.md": "R0",
            "tests/test_app.py": "R1",
            "unknown/path.bin": "C0",
        }

        demo = run_demo(base / "demo")
        demo_policy_path = Path(demo["root"]) / "policies" / "consumer.policy.json"
        demo_policy = load_policy(demo_policy_path)
        demo_risks = {
            "src/demo/probe.py": classify(["src/demo/probe.py"], demo_policy)["risk"],
            "docs/guide.md": classify(["docs/guide.md"], demo_policy)["risk"],
            "tests/test_app.py": classify(["tests/test_app.py"], demo_policy)["risk"],
            "unknown/path.bin": classify(["unknown/path.bin"], demo_policy)["risk"],
        }
        demo_reviewers = demo.get("reviewers") or {}
        checks["demo_ok"] = demo.get("ok") is True
        checks["demo_risks"] = demo_risks == {
            "src/demo/probe.py": "R2",
            "docs/guide.md": "R0",
            "tests/test_app.py": "R1",
            "unknown/path.bin": "C0",
        }
        checks["demo_reviewer_plan"] = (
            demo_reviewers.get("plan", {}).get("target_risk") == "R2"
            if isinstance(demo_reviewers.get("plan"), Mapping)
            else demo_reviewers.get("target_risk") == "R2"
        )
        demo_policy_payload = json.loads(
            demo_policy_path.read_text(encoding="utf-8")
        )

    failed = [name for name, value in checks.items() if value is not True]
    reasons = (
        ["policy or calibration checks failed: " + ", ".join(failed)]
        if failed
        else []
    )
    return _record(
        "policy_overlay_r2",
        "pass" if not failed else "fail",
        required=True,
        reasons=reasons,
        digests={
            "overlay_digest": _digest(overlay),
            "merged_policy_digest": _digest(merged),
            "calibrated_overlay_digest": _digest(calibration.get("overlay")),
            "demo_policy_digest": _digest(demo_policy_payload),
        },
        evidence={
            "checks": checks,
            "observed_risk": observed,
            "effective_r3_probes": effective_r3,
            "calibration_profile": plan["profile"],
            "base_ceiling": universal.get("risk_ceiling"),
            "merged_ceiling": merged.get("risk_ceiling"),
            "demo_schema": demo.get("schema"),
            "demo_reviewer_target": (
                demo_reviewers.get("plan", {}).get("target_risk")
                if isinstance(demo_reviewers.get("plan"), Mapping)
                else demo_reviewers.get("target_risk")
            ),
        },
    )


def _reviewer_plan_negative(document: Mapping[str, Any]) -> dict[str, bool]:
    from change_harness.review.reviewer_onboarding import (
        ReviewerOnboardingError,
        build_reviewer_plan,
    )

    def rejected(mutator: Callable[[dict[str, Any]], None]) -> bool:
        candidate = copy.deepcopy(dict(document))
        mutator(candidate)
        try:
            build_reviewer_plan(candidate)
        except ReviewerOnboardingError:
            return True
        return False

    def duplicate_vendor(plan: dict[str, Any]) -> None:
        plan["seats"][1]["vendor"] = plan["seats"][0]["vendor"]

    def missing_seat(plan: dict[str, Any]) -> None:
        plan["seats"].pop()

    def secret_material(plan: dict[str, Any]) -> None:
        plan["private_key"] = "fixture-not-a-real-key"

    return {
        "duplicate_vendor": rejected(duplicate_vendor),
        "missing_seat": rejected(missing_seat),
        "secret_material": rejected(secret_material),
    }


def _attestation(document: Mapping[str, Any]) -> Any:
    from change_harness.verification.attestation import Attestation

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


def _check_reviewers(root: Path) -> dict[str, Any]:
    from change_harness.review.reviewer_config import ReviewersConfig
    from change_harness.review.reviewer_onboarding import build_reviewer_plan
    from change_harness.review.reviewers import (
        FakeReviewerAdapter,
        ReviewRequest,
        orchestrate_review,
    )
    from change_harness.verification.attestation import (
        REASON_DUPLICATE_PRINCIPAL,
        REASON_DUPLICATE_VENDOR,
        REASON_EXPIRED,
        REASON_INVALID_SIGNATURE,
        REASON_NOT_APPROVE,
        REASON_SUBJECT_MISMATCH,
        REASON_UNTRUSTED_SEAT,
        QuorumPolicy,
        SeatRegistry,
        verify_quorum,
    )

    plan_path = (
        root / "examples" / "pptforge" / "phase-b" / "reviewer-plan.example.json"
    )
    raw_plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    normalized = build_reviewer_plan(raw_plan)
    seats = list(normalized["seats"])
    checks: dict[str, bool] = {
        "target_r2": normalized.get("target_risk") == "R2",
        "three_seats": len(seats) == 3,
        "canonical_seats": sorted(seat["seat"] for seat in seats)
        == sorted(REVIEWER_SEATS),
        "independent_dimensions": all(
            len({str(seat[field]) for seat in seats}) == len(seats)
            for field in ("principal", "vendor", "model_family", "framework", "context")
        ),
        "principal_unique": len({str(seat["principal"]) for seat in seats})
        == len(seats),
    }
    negative_plan = _reviewer_plan_negative(raw_plan)
    checks.update({f"plan_{name}": value for name, value in negative_plan.items()})

    config_entries = [
        {
            "seat": seat["seat"],
            "principal": seat["principal"],
            "vendor": seat["vendor"],
            "model_family": seat["model_family"],
            "framework": seat["framework"],
            "context": seat["context"],
            "command": ["fixture-reviewer", seat["seat"]],
        }
        for seat in seats
    ]
    config = ReviewersConfig.from_mapping({"reviewers": config_entries})
    outputs = {
        seat["seat"]: {
            "verdict": "APPROVE",
            "findings": [],
            "comments": [],
        }
        for seat in seats
    }

    def callback(draft: Any) -> Mapping[str, Any]:
        document = dict(draft.statement)
        document["signature"] = f"fixture-signature:{draft.reviewer.seat}"
        document["key_id"] = REVIEWER_KEYS[draft.reviewer.seat]
        return document

    with tempfile.TemporaryDirectory(prefix="v02-review-") as temporary:
        request = ReviewRequest(
            repo=REPO,
            change_id=CHANGE,
            base_sha=BASE_SHA,
            head_sha=HEAD_SHA,
            worktree=Path(temporary),
            tree_sha=TREE_SHA,
            policy_digest=POLICY_DIGEST,
            evidence_bundle_digest=EVIDENCE_DIGEST,
            grant_id="fixture-grant",
        )
        session = orchestrate_review(
            config=config,
            request=request,
            adapter=FakeReviewerAdapter(outputs),
            attestation_callback=callback,
            now=NOW,
            attestation_ttl=timedelta(hours=1),
        )

    documents = sorted(session.attestations, key=lambda item: item["attestation_id"])
    attestations = [_attestation(document) for document in documents]
    registry = SeatRegistry.from_dict(
        {
            "bindings": [
                {
                    "seat": seat["seat"],
                    "principal": seat["principal"],
                    "vendor": seat["vendor"],
                    "model_family": seat["model_family"],
                    "framework": seat["framework"],
                    "context": seat["context"],
                    "key_id": REVIEWER_KEYS[seat["seat"]],
                }
                for seat in seats
            ]
        }
    )

    def verifier(attestation: Any) -> bool:
        return (
            attestation.signature
            == f"fixture-signature:{attestation.seat}"
            and attestation.key_id == REVIEWER_KEYS.get(attestation.seat)
        )

    quorum_policy = QuorumPolicy(
        required_seats=len(REVIEWER_SEATS),
        require_distinct_vendor=True,
        require_distinct_model_family=True,
        require_distinct_framework=True,
        require_distinct_context=True,
        required_seat_names=REVIEWER_SEATS,
    )

    def verify(
        candidates: Sequence[Any],
        *,
        with_registry: bool = True,
    ) -> Any:
        return verify_quorum(
            candidates,
            quorum_policy,
            change_id=CHANGE,
            repo=REPO,
            base_sha=BASE_SHA,
            head_sha=HEAD_SHA,
            signature_verifier=verifier,
            now=NOW,
            registry=registry if with_registry else None,
            require_registry=with_registry,
            require_key_ids=with_registry,
            tree_sha=TREE_SHA,
            policy_digest=POLICY_DIGEST,
            evidence_bundle_digest=EVIDENCE_DIGEST,
            grant_id="fixture-grant",
        )

    positive = verify(attestations)
    checks["session_ok"] = session.ok is True
    checks["session_complete"] = session.complete is True
    checks["quorum_ok"] = positive.ok is True
    checks["all_seats_accepted"] = (
        len(positive.accepted_attestations) == len(attestations) == 3
    )

    negative_quorum: dict[str, bool] = {}
    negative_details: dict[str, Any] = {}

    def record_negative(
        name: str,
        result: Any,
        expected_code: str | None,
        *,
        expected_missing: bool = False,
    ) -> None:
        codes = sorted({rejection.code for rejection in result.rejections})
        ok = result.ok is False
        if expected_code is not None:
            ok = ok and expected_code in codes
        if expected_missing:
            ok = ok and result.missing_seats > 0
        negative_quorum[name] = ok
        negative_details[name] = {
            "codes": codes,
            "missing_seats": result.missing_seats,
        }

    record_negative(
        "expired",
        verify(
            [
                replace(attestations[0], expires_at="2026-12-10T23:59:59Z"),
                *attestations[1:],
            ]
        ),
        REASON_EXPIRED,
    )
    record_negative(
        "wrong_binding",
        verify(
            [
                replace(attestations[0], head_sha="f" * 40),
                *attestations[1:],
            ]
        ),
        REASON_SUBJECT_MISMATCH,
    )
    record_negative(
        "forged_signature",
        verify(
            [
                replace(attestations[0], signature="fixture-signature:forged"),
                *attestations[1:],
            ]
        ),
        REASON_INVALID_SIGNATURE,
    )
    record_negative(
        "reject_verdict",
        verify(
            [
                replace(attestations[0], verdict="REJECT"),
                *attestations[1:],
            ]
        ),
        REASON_NOT_APPROVE,
    )
    record_negative(
        "revoked_or_unregistered_seat",
        verify(
            [
                replace(attestations[0], principal="agent:revoked"),
                *attestations[1:],
            ]
        ),
        REASON_UNTRUSTED_SEAT,
    )
    record_negative(
        "missing_seat",
        verify(attestations[:2]),
        None,
        expected_missing=True,
    )
    record_negative(
        "duplicate_principal",
        verify(
            [
                attestations[0],
                replace(attestations[1], principal=attestations[0].principal),
                attestations[2],
            ],
            with_registry=False,
        ),
        REASON_DUPLICATE_PRINCIPAL,
    )
    record_negative(
        "duplicate_vendor",
        verify(
            [
                attestations[0],
                replace(attestations[1], vendor=attestations[0].vendor),
                attestations[2],
            ],
            with_registry=False,
        ),
        REASON_DUPLICATE_VENDOR,
    )
    checks.update({f"quorum_{name}": value for name, value in negative_quorum.items()})

    failed = [name for name, value in checks.items() if value is not True]
    reasons = (
        ["reviewer plan or quorum checks failed: " + ", ".join(failed)]
        if failed
        else []
    )
    quorum_summary = {
        "ok": positive.ok,
        "accepted_seats": sorted(
            attestation.seat for attestation in positive.accepted_attestations
        ),
        "accepted_principals": list(positive.accepted_principals),
        "authority_set_hash": positive.authority_set_hash,
        "missing_seats": positive.missing_seats,
        "rejections": [
            {"attestation_id": item.attestation_id, "code": item.code}
            for item in positive.rejections
        ],
    }
    return _record(
        "reviewer_plan_quorum",
        "pass" if not failed else "fail",
        required=True,
        reasons=reasons,
        digests={
            "plan_digest": _digest(normalized),
            "attestations_digest": _sha256_hex(documents),
            "quorum_digest": _digest(quorum_summary),
            "negative_cases_digest": _digest(negative_quorum),
        },
        evidence={
            "checks": checks,
            "plan_target": normalized.get("target_risk"),
            "seats": [seat["seat"] for seat in seats],
            "quorum": quorum_summary,
            "negative_quorum": negative_quorum,
            "negative_details": negative_details,
            "negative_plan": negative_plan,
        },
    )


def _grant_fixture() -> dict[str, Any]:
    return {
        "schema": "change-harness/standing-grant/v0.1",
        "grant_id": "v02-local-canary-grant",
        "valid_from": "2026-11-01T00:00:00Z",
        "valid_until": "2027-02-28T23:59:59Z",
        "scopes": [
            {
                "paths": [C0_GRANT_SCOPE],
                "risk": "C0-scoped",
                "required_seats": ["primary_reviewer", "contracts_reviewer"],
            }
        ],
        "forbidden_paths": ["root/**", ".github/**", "scripts/**", "gate/**"],
        "signature": "fixture-detached-signature",
        "required_seats": ["primary_reviewer", "contracts_reviewer"],
    }


def _grant_seats() -> list[dict[str, str]]:
    return [
        {
            "seat": "primary_reviewer",
            "principal": "agent:primary",
            "key_id": "key-primary",
        },
        {
            "seat": "contracts_reviewer",
            "principal": "agent:contracts",
            "key_id": "key-contracts",
        },
    ]


def _check_c0_grant() -> dict[str, Any]:
    from change_harness.root.grants import GrantError, authorize_c0, verify_grant

    grant = _grant_fixture()
    seats = _grant_seats()
    positive_ok, positive_reason = authorize_c0(
        grant,
        [C0_PATH],
        now=NOW,
        signature_verified=True,
        quorum_ok=True,
        seats=seats,
    )
    checks: dict[str, bool] = {
        "positive": positive_ok is True
        and positive_reason == "authorized by standing grant"
    }
    details: dict[str, Any] = {}

    def negative(
        name: str,
        func: Callable[[], tuple[bool, str]],
        expected: str,
    ) -> None:
        try:
            ok, reason = func()
        except GrantError as exc:
            ok, reason = False, str(exc)
        passed = ok is False and expected in reason
        checks[name] = passed
        details[name] = {
            "ok": ok,
            "reason": _safe_text(reason),
        }

    unsigned = dict(grant)
    unsigned.pop("signature", None)
    negative(
        "missing_signature",
        lambda: authorize_c0(
            unsigned,
            [C0_PATH],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=seats,
        ),
        "signature",
    )
    negative(
        "unverified_signature",
        lambda: authorize_c0(
            grant,
            [C0_PATH],
            now=NOW,
            signature_verified=False,
            quorum_ok=True,
            seats=seats,
        ),
        "signature is not verified",
    )
    negative(
        "no_quorum",
        lambda: authorize_c0(
            grant,
            [C0_PATH],
            now=NOW,
            signature_verified=True,
            quorum_ok=False,
            seats=seats,
        ),
        "quorum",
    )
    negative(
        "missing_seat",
        lambda: authorize_c0(
            grant,
            [C0_PATH],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=seats[:1],
        ),
        "has no attestation",
    )
    duplicate_principal = [seats[0], {**seats[1], "principal": seats[0]["principal"]}]
    negative(
        "duplicate_principal",
        lambda: authorize_c0(
            grant,
            [C0_PATH],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=duplicate_principal,
        ),
        "distinct principals",
    )
    duplicate_key = [seats[0], {**seats[1], "key_id": seats[0]["key_id"]}]
    negative(
        "duplicate_key",
        lambda: authorize_c0(
            grant,
            [C0_PATH],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=duplicate_key,
        ),
        "distinct key ids",
    )
    negative(
        "expired",
        lambda: authorize_c0(
            grant,
            [C0_PATH],
            now=datetime(2027, 3, 1, tzinfo=UTC),
            signature_verified=True,
            quorum_ok=True,
            seats=seats,
        ),
        "validity window",
    )
    negative(
        "not_yet_valid",
        lambda: authorize_c0(
            grant,
            [C0_PATH],
            now=datetime(2026, 10, 1, tzinfo=UTC),
            signature_verified=True,
            quorum_ok=True,
            seats=seats,
        ),
        "validity window",
    )
    negative(
        "protected_root_path",
        lambda: authorize_c0(
            grant,
            ["root/trustees.yaml"],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=seats,
        ),
        "not delegable",
    )
    negative(
        "traversal_to_protected_path",
        lambda: authorize_c0(
            grant,
            ["docs/../root/trustees.yaml"],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=seats,
        ),
        "not delegable",
    )
    negative(
        "outside_scope",
        lambda: authorize_c0(
            grant,
            ["src/core.py"],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=seats,
        ),
        "not covered",
    )
    negative(
        "signature_verifier_false",
        lambda: verify_grant(
            grant,
            [C0_PATH],
            lambda _grant: False,
            now=NOW,
            quorum_ok=True,
            seats=seats,
        ),
        "signature failed",
    )
    single_seat_scope = copy.deepcopy(grant)
    single_seat_scope["scopes"][0]["required_seats"] = ["primary_reviewer"]
    single_seat_scope["required_seats"] = ["primary_reviewer"]
    negative(
        "one_seat_c0_scope",
        lambda: authorize_c0(
            single_seat_scope,
            [C0_PATH],
            now=NOW,
            signature_verified=True,
            quorum_ok=True,
            seats=seats[:1],
        ),
        "two distinct seats",
    )

    failed = [name for name, value in checks.items() if value is not True]
    reasons = (
        ["C0 grant checks failed: " + ", ".join(failed)] if failed else []
    )
    return _record(
        "c0_grant_positive_negative",
        "pass" if not failed else "fail",
        required=True,
        reasons=reasons,
        digests={
            "grant_digest": _digest(grant),
            "seats_digest": _digest(seats),
            "cases_digest": _digest(checks),
        },
        evidence={
            "checks": checks,
            "positive_reason": _safe_text(positive_reason),
            "case_details": details,
        },
    )


class _PublisherHost:
    def __init__(self, *, current: Any = None, fail: bool = False) -> None:
        from publisher import HostChange

        self.current = current or HostChange(
            base_sha=BASE_SHA, head_sha=HEAD_SHA, tree_sha=TREE_SHA
        )
        self.fail = fail
        self.published: list[dict[str, Any]] = []
        self.current_calls = 0

    def current_change(self, target: Any) -> Any:
        self.current_calls += 1
        return self.current

    def publish_status(self, target: Any, decision: Mapping[str, Any]) -> object:
        if self.fail:
            raise RuntimeError("fixture host down")
        self.published.append(dict(decision))
        return {"id": 1}


class _AuditSink:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.events: list[dict[str, Any]] = []

    def record(self, event: Mapping[str, Any]) -> None:
        if self.fail:
            raise RuntimeError("fixture audit down")
        self.events.append(dict(event))


def _publisher_result(**overrides: Any) -> Any:
    from change_harness.verification.publisher import PublisherResult

    values: dict[str, Any] = {
        "ok": True,
        "status": "success",
        "reasons": ("verified",),
        "check_name": CHECK_ID,
        "repo": REPO,
        "base_sha": BASE_SHA,
        "head_sha": HEAD_SHA,
        "tree_sha": TREE_SHA,
        "policy_digest": POLICY_DIGEST,
        "permit_id": "fixture-permit",
        "permit_digest": PERMIT_DIGEST,
        "evidence_bundle_digest": EVIDENCE_DIGEST,
        "gate_signature_digest": GATE_DIGEST,
        "idempotency_key": "fixture-delivery",
        "signature_verification": "verified",
        "signature_format": "dsse",
    }
    values.update(overrides)
    return PublisherResult(**values)


def _publisher_request() -> Any:
    from publisher import PublicationRequest, PublicationTarget

    target = PublicationTarget(
        provider="github",
        repo=REPO,
        change_id=CHANGE,
        base_sha=BASE_SHA,
        head_sha=HEAD_SHA,
        tree_sha=TREE_SHA,
        policy_digest=POLICY_DIGEST,
        check_name=CHECK_ID,
    )
    return PublicationRequest(
        target=target,
        bundle={"schema": "change-harness/evidence-bundle/v0.1", "id": "fixture"},
        permit={"schema": "change-harness/merge-permit/v0.1", "id": "fixture"},
        evidence={"signature": "fixture-signature"},
        delivery_id="fixture-delivery",
        now=NOW,
    )


def _publisher_case(
    *,
    result_factory: Callable[[], Any] = _publisher_result,
    host: _PublisherHost | None = None,
    audit: _AuditSink | None = None,
) -> tuple[Any, _PublisherHost, _AuditSink]:
    from publisher import Publisher

    chosen_host = host or _PublisherHost()
    chosen_audit = audit or _AuditSink()
    subject = Publisher(
        chosen_host,
        audit=chosen_audit,
        verify=lambda *args, **kwargs: result_factory(),
        clock=lambda: NOW,
    )
    return subject.publish(_publisher_request()), chosen_host, chosen_audit


def _merge_target() -> Any:
    from merger import MergeTarget

    return MergeTarget(
        provider="github",
        repo=REPO,
        change_id=CHANGE,
        base_sha=BASE_SHA,
        head_sha=HEAD_SHA,
        tree_sha=TREE_SHA,
        policy_digest=POLICY_DIGEST,
        check_name=CHECK_ID,
    )


def _permit_state(**overrides: Any) -> Any:
    from merger import PermitState

    values: dict[str, Any] = {
        "consumed": True,
        "verdict": "PASS",
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE_SHA,
        "head_sha": HEAD_SHA,
        "result_tree_sha": TREE_SHA,
        "policy_digest": POLICY_DIGEST,
        "expires_at": NOW + timedelta(hours=1),
        "permit_digest": PERMIT_DIGEST,
        "permit_id": "fixture-permit",
        "app_id": APP_ID,
        "installation_id": INSTALLATION_ID,
        "signature_verified": True,
    }
    values.update(overrides)
    return PermitState(**values)


class _MergeVerifier:
    def __init__(self, state: Any = None, *, fail: bool = False) -> None:
        self.state = state or _permit_state()
        self.fail = fail
        self.calls: list[Any] = []

    def verify(self, permit: Any, target: Any, now: datetime) -> Any:
        if self.fail:
            raise RuntimeError("fixture verifier down")
        self.calls.append((permit, target, now))
        return self.state


class _MergeHost:
    def __init__(self, *, current: Any = None, fail: bool = False) -> None:
        from merger import HostChange

        self.current = current or HostChange(
            base_sha=BASE_SHA, head_sha=HEAD_SHA, tree_sha=TREE_SHA
        )
        self.fail = fail
        self.merges: list[dict[str, Any]] = []
        self.current_calls = 0

    def current_change(self, target: Any) -> Any:
        self.current_calls += 1
        return self.current

    def merge(self, target: Any, *, expected_head: str) -> object:
        if self.fail:
            raise RuntimeError("fixture merge failed")
        self.merges.append({"target": target, "expected_head": expected_head})
        return {"sha": MERGE_COMMIT}


def _merger_case(
    *,
    verifier: _MergeVerifier | None = None,
    host: _MergeHost | None = None,
    audit: _AuditSink | None = None,
) -> tuple[Any, _MergeHost, _MergeVerifier]:
    from merger import MergeRequest, Merger

    chosen_verifier = verifier or _MergeVerifier()
    chosen_host = host or _MergeHost()
    subject = Merger(
        chosen_host,
        chosen_verifier,
        audit=audit or _AuditSink(),
        clock=lambda: NOW,
        expected_app_id=APP_ID,
        expected_installation_id=INSTALLATION_ID,
    )
    request = MergeRequest(
        target=_merge_target(),
        permit={"id": "fixture-permit"},
        now=NOW,
    )
    return subject.merge(request), chosen_host, chosen_verifier


class _WirePublisher:
    def __init__(self) -> None:
        self.calls = 0

    def publish(self, row: Any, artifacts: Any) -> Any:
        from change_harness.verification.verify import digest

        self.calls += 1
        result = {
            "repo": row.repo,
            "base_sha": row.base_sha,
            "head_sha": row.head_sha,
            "tree_sha": row.tree_sha,
            "policy_digest": row.policy_digest,
            "check_name": row.check_name,
            "permit_digest": digest(artifacts.permit),
            "evidence_bundle_digest": digest(artifacts.bundle),
            "authorizes_merge": False,
            "merge": "not_performed",
        }
        return SimpleNamespace(
            published=True,
            status="success",
            reasons=("verified",),
            error=None,
            idempotent_replay=False,
            result=result,
        )


class _WireMerger:
    def __init__(self) -> None:
        self.calls = 0

    def merge(self, row: Any, permit: Any, now: Any) -> Any:
        self.calls += 1
        return SimpleNamespace(
            merged=True,
            reasons=("consumed permit verified",),
            merge_commit_sha=MERGE_COMMIT,
            error=None,
        )


def _wire_row(wire: Any, **overrides: Any) -> Any:
    from change_harness.verification.verify import digest

    bundle = {"schema": "change-harness/evidence-bundle/v0.1", "id": "wire"}
    permit = {"schema": "change-harness/merge-permit/v0.1", "id": "wire"}
    values: dict[str, Any] = {
        "tenant_id": "tenant-v02",
        "provider": "github",
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE_SHA,
        "head_sha": HEAD_SHA,
        "tree_sha": TREE_SHA,
        "policy_digest": POLICY_DIGEST,
        "delivery_id": "delivery-v02",
        "evidence_digest": digest(bundle),
        "permit_digest": digest(permit),
        "check_name": CHECK_ID,
        "created_at": NOW,
        "state": "pending",
    }
    values.update(overrides)
    return wire.PublicationRequest(**values), bundle, permit


def _check_publication_merger() -> dict[str, Any]:
    from control_plane import publication_requests as wire

    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}

    publisher_outcome, publisher_host, _ = _publisher_case()
    checks["publisher_positive"] = (
        publisher_outcome.published is True
        and publisher_outcome.status == "success"
        and publisher_outcome.to_dict()["ok"] is True
        and publisher_outcome.to_dict()["authorizes_merge"] is False
        and len(publisher_host.published) == 1
    )
    details["publisher_positive"] = publisher_outcome.to_dict()

    from merger import HostChange as MergerHostChange
    from publisher import HostChange

    changed_host = _PublisherHost(
        current=HostChange(
            base_sha=BASE_SHA, head_sha="8" * 40, tree_sha=TREE_SHA
        )
    )
    changed_outcome, changed_host, _ = _publisher_case(host=changed_host)
    checks["publisher_host_changed"] = (
        changed_outcome.published is False
        and changed_outcome.error == "host_state_changed"
        and not changed_host.published
    )
    details["publisher_host_changed"] = {
        "error": changed_outcome.error,
        "host_writes": len(changed_host.published),
    }

    audit_outcome, audit_host, _ = _publisher_case(audit=_AuditSink(fail=True))
    checks["publisher_audit_down"] = (
        audit_outcome.published is False
        and audit_outcome.error == "audit_unavailable"
        and not audit_host.published
    )
    details["publisher_audit_down"] = {
        "error": audit_outcome.error,
        "host_writes": len(audit_host.published),
    }

    host_outcome, _, _ = _publisher_case(host=_PublisherHost(fail=True))
    checks["publisher_host_down"] = (
        host_outcome.published is False
        and host_outcome.error == "publish_failed"
    )
    details["publisher_host_down"] = {"error": host_outcome.error}

    untrusted_outcome, _, _ = _publisher_case(
        result_factory=lambda: _publisher_result(
            signature_verification="unavailable", signature_format="none"
        )
    )
    checks["publisher_untrusted_signature"] = (
        untrusted_outcome.status != "success"
        and untrusted_outcome.to_dict()["ok"] is False
    )
    details["publisher_untrusted_signature"] = {
        "status": untrusted_outcome.status,
        "error": untrusted_outcome.error,
    }

    wrong_binding_outcome, _, _ = _publisher_case(
        result_factory=lambda: _publisher_result(head_sha="7" * 40)
    )
    checks["publisher_binding_mismatch"] = (
        wrong_binding_outcome.status == "blocking"
        and wrong_binding_outcome.to_dict()["ok"] is False
    )
    details["publisher_binding_mismatch"] = {
        "status": wrong_binding_outcome.status,
        "error": wrong_binding_outcome.error,
    }

    merge_outcome, merge_host, _ = _merger_case()
    checks["merger_positive"] = (
        merge_outcome.merged is True
        and merge_outcome.merge_commit_sha == MERGE_COMMIT
        and len(merge_host.merges) == 1
        and merge_host.merges[0]["expected_head"] == HEAD_SHA
        and merge_outcome.to_dict()["authorizes_merge"] is True
        and merge_outcome.to_dict()["creates_check_run"] is False
    )
    details["merger_positive"] = merge_outcome.to_dict()

    unconsumed, unconsumed_host, _ = _merger_case(
        verifier=_MergeVerifier(_permit_state(consumed=False))
    )
    checks["merger_unconsumed"] = (
        unconsumed.merged is False
        and unconsumed.error == "permit_not_consumed"
        and not unconsumed_host.merges
    )
    details["merger_unconsumed"] = {"error": unconsumed.error}

    not_pass, _, _ = _merger_case(
        verifier=_MergeVerifier(_permit_state(verdict="FAIL"))
    )
    checks["merger_not_pass"] = (
        not_pass.merged is False and not_pass.error == "permit_not_pass"
    )
    details["merger_not_pass"] = {"error": not_pass.error}

    expired, _, _ = _merger_case(
        verifier=_MergeVerifier(
            _permit_state(expires_at=NOW - timedelta(seconds=1))
        )
    )
    checks["merger_expired"] = (
        expired.merged is False and expired.error == "permit_expired"
    )
    details["merger_expired"] = {"error": expired.error}

    wrong_tree, wrong_tree_host, _ = _merger_case(
        verifier=_MergeVerifier(_permit_state(result_tree_sha="6" * 40))
    )
    checks["merger_binding_mismatch"] = (
        wrong_tree.merged is False
        and wrong_tree.error == "permit_binding_mismatch"
        and not wrong_tree_host.merges
    )
    details["merger_binding_mismatch"] = {"error": wrong_tree.error}

    merge_changed_host = _MergeHost(
        current=MergerHostChange(
            base_sha=BASE_SHA, head_sha="5" * 40, tree_sha=TREE_SHA
        )
    )
    merge_changed, _, _ = _merger_case(host=merge_changed_host)
    checks["merger_host_changed"] = (
        merge_changed.merged is False
        and merge_changed.error == "host_state_changed"
        and not merge_changed_host.merges
    )
    details["merger_host_changed"] = {"error": merge_changed.error}

    merge_audit, merge_audit_host, _ = _merger_case(audit=_AuditSink(fail=True))
    checks["merger_audit_down"] = (
        merge_audit.merged is False
        and merge_audit.error == "audit_unavailable"
        and not merge_audit_host.merges
    )
    details["merger_audit_down"] = {"error": merge_audit.error}

    verifier_failed, _, _ = _merger_case(verifier=_MergeVerifier(fail=True))
    checks["merger_verifier_failed"] = (
        verifier_failed.merged is False
        and verifier_failed.error == "permit_verification_failed"
    )
    details["merger_verifier_failed"] = {"error": verifier_failed.error}

    from merger import Merger

    checks["merger_no_check_surface"] = (
        not hasattr(Merger, "create_check_run")
        and not hasattr(Merger, "publish_status")
    )

    store = wire.InMemoryPublicationRequestStore()
    row, _, _ = _wire_row(wire)
    store.submit(row)
    publisher_port = _WirePublisher()
    publication = wire.PublicationCoordinator(store, publisher_port, clock=lambda: NOW)
    run = publication.publish(row.tenant_id, row.delivery_id, wire.PublicationArtifacts(
        bundle={"schema": "change-harness/evidence-bundle/v0.1", "id": "wire"},
        permit={"schema": "change-harness/merge-permit/v0.1", "id": "wire"},
        evidence={"signature": "fixture-signature"},
        now=NOW,
    ))
    checks["wire_publication_positive"] = (
        run.published is True
        and run.row_state == "published"
        and run.to_dict()["authorizes_merge"] is False
        and publisher_port.calls == 1
    )
    details["wire_publication_positive"] = run.to_dict()

    mismatch_store = wire.InMemoryPublicationRequestStore()
    mismatch_row, _, _ = _wire_row(
        wire, permit_digest="sha256:" + "0" * 64
    )
    mismatch_store.submit(mismatch_row)
    mismatch_port = _WirePublisher()
    mismatch_publication = wire.PublicationCoordinator(
        mismatch_store, mismatch_port, clock=lambda: NOW
    )
    mismatch_run = mismatch_publication.publish(
        mismatch_row.tenant_id,
        mismatch_row.delivery_id,
        wire.PublicationArtifacts(
            bundle={"schema": "change-harness/evidence-bundle/v0.1", "id": "wire"},
            permit={"schema": "change-harness/merge-permit/v0.1", "id": "wire"},
            evidence={"signature": "fixture-signature"},
            now=NOW,
        ),
    )
    checks["wire_publication_digest_mismatch"] = (
        mismatch_run.published is False
        and mismatch_run.error == "artifact_binding_mismatch"
        and mismatch_port.calls == 0
        and mismatch_store.get(
            mismatch_row.tenant_id, mismatch_row.delivery_id
        ).state
        == "failed"
    )
    details["wire_publication_digest_mismatch"] = {
        "error": mismatch_run.error,
        "publisher_calls": mismatch_port.calls,
    }

    merge_store = wire.InMemoryPublicationRequestStore()
    merge_row, merge_bundle, merge_permit = _wire_row(wire)
    merge_store.submit(merge_row)
    merger_port = _WireMerger()
    merge_coordinator = wire.MergeCoordinator(
        merge_store, merger_port, clock=lambda: NOW
    )
    merge_run = merge_coordinator.merge(
        merge_row.tenant_id, merge_row.delivery_id, merge_permit, now=NOW
    )
    checks["wire_merge_positive"] = (
        merge_run.merged is True
        and merge_run.merge_commit_sha == MERGE_COMMIT
        and merge_run.to_dict()["control_plane_authorizes_merge"] is False
        and merger_port.calls == 1
    )
    details["wire_merge_positive"] = merge_run.to_dict()

    merge_mismatch_store = wire.InMemoryPublicationRequestStore()
    merge_mismatch_row, _, _ = _wire_row(wire)
    merge_mismatch_store.submit(merge_mismatch_row)
    merge_mismatch_port = _WireMerger()
    merge_mismatch = wire.MergeCoordinator(
        merge_mismatch_store, merge_mismatch_port, clock=lambda: NOW
    ).merge(
        merge_mismatch_row.tenant_id,
        merge_mismatch_row.delivery_id,
        {"schema": "change-harness/merge-permit/v0.1", "id": "other"},
        now=NOW,
    )
    checks["wire_merge_digest_mismatch"] = (
        merge_mismatch.merged is False
        and merge_mismatch.error == "permit_digest_mismatch"
        and merge_mismatch_port.calls == 0
    )
    details["wire_merge_digest_mismatch"] = {
        "error": merge_mismatch.error,
        "merger_calls": merge_mismatch_port.calls,
    }

    failed = [name for name, value in checks.items() if value is not True]
    reasons = (
        ["publication/merger checks failed: " + ", ".join(failed)]
        if failed
        else []
    )
    return _record(
        "publication_merger_fail_closed",
        "pass" if not failed else "fail",
        required=True,
        reasons=reasons,
        digests={
            "publisher_cases_digest": _digest(
                {
                    name: value
                    for name, value in checks.items()
                    if name.startswith("publisher_")
                }
            ),
            "merger_cases_digest": _digest(
                {
                    name: value
                    for name, value in checks.items()
                    if name.startswith("merger_")
                }
            ),
            "wire_cases_digest": _digest(
                {
                    name: value
                    for name, value in checks.items()
                    if name.startswith("wire_")
                }
            ),
        },
        evidence={"checks": checks, "case_details": details},
    )


def _drill_command(root: Path) -> list[str]:
    return [
        sys.executable,
        str(root / "deploy" / "control-plane" / "drill" / "control_plane_upgrade_drill.py"),
        "--runtime",
        "local",
        "--python",
        sys.executable,
        "--timeout",
        "45",
    ]


def _parse_json_document(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if stripped:
        try:
            document = json.loads(stripped)
        except json.JSONDecodeError:
            pass
        else:
            if isinstance(document, dict):
                return document
    for line in reversed([line for line in text.splitlines() if line.strip()]):
        try:
            document = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(document, dict):
            return document
    return None


def _drill_env(root: Path) -> dict[str, str]:
    env = dict(os.environ)
    entries = [
        str(root / "src"),
        str(root / "services" / "control-plane" / "src"),
    ]
    existing = env.get("PYTHONPATH")
    if existing:
        entries.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(entries)
    return env


def _check_upgrade_drill(root: Path) -> dict[str, Any]:
    script = (
        root / "deploy" / "control-plane" / "drill" / "control_plane_upgrade_drill.py"
    )
    if not script.is_file():
        return _fail(
            "upgrade_drill_local",
            ["upgrade drill script is missing"],
            required=False,
        )
    try:
        completed = subprocess.run(
            _drill_command(root),
            cwd=root,
            env=_drill_env(root),
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _fail(
            "upgrade_drill_local",
            ["upgrade drill local mode timed out"],
            required=False,
        )
    report = _parse_json_document(completed.stdout) or _parse_json_document(
        completed.stderr
    )
    if report is None:
        return _fail(
            "upgrade_drill_local",
            [
                "upgrade drill local mode produced no JSON report "
                f"(exit {completed.returncode})"
            ],
            required=False,
        )
    status = str(report.get("status") or "")
    stable_checks = sorted(
        (
            str(item.get("id")),
            item.get("ok") is True,
        )
        for item in report.get("checks") or []
        if isinstance(item, Mapping) and item.get("id")
    )
    stable = {
        "schema": report.get("schema"),
        "runtime": report.get("runtime"),
        "status": status,
        "checks": stable_checks,
    }
    passed = sum(1 for _, ok in stable_checks if ok)
    failed = len(stable_checks) - passed
    evidence = {
        "runtime": report.get("runtime"),
        "status": status,
        "check_count": len(stable_checks),
        "checks_passed": passed,
        "checks_failed": failed,
        "local_only": True,
        "limitations": [
            _safe_text(item, (root,))
            for item in (report.get("limitations") or [])
            if isinstance(item, str)
        ][:6],
    }
    digests = {"drill_report_digest": _digest(stable)}
    if completed.returncode == 0 and status == "passed" and failed == 0:
        return _pass(
            "upgrade_drill_local",
            required=False,
            digests=digests,
            evidence=evidence,
        )
    if completed.returncode == 2 or status == "skipped":
        reason = " ".join(
            _safe_text(
                report.get("reason") or "a precondition was unavailable", (root,)
            ).split()
        )[:500]
        return _skipped(
            "upgrade_drill_local",
            ["upgrade drill local mode skipped: " + reason],
            required=False,
            evidence=evidence,
        )
    reason = " ".join(
        _safe_text(
            report.get("reason")
            or f"upgrade drill exited {completed.returncode}",
            (root,),
        ).split()
    )[:500]
    return _fail(
        "upgrade_drill_local",
        ["upgrade drill local mode failed: " + reason],
        required=False,
        digests=digests,
        evidence=evidence,
    )


def _tool_env(root: Path) -> dict[str, str]:
    env = dict(os.environ)
    entries = [str(root / "src"), str(root / "scripts")]
    existing = env.get("PYTHONPATH")
    if existing:
        entries.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(entries)
    return env


def _run_tool(
    root: Path,
    relative: str,
    args: Sequence[str],
    *,
    timeout: int = 180,
) -> tuple[int, str, str]:
    completed = subprocess.run(
        [sys.executable, str(root / relative), *args],
        cwd=root,
        env=_tool_env(root),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return completed.returncode, completed.stdout, completed.stderr


def _selected_document(
    name: str,
    code: int,
    stdout: str,
    stderr: str,
    *,
    roots: Sequence[Path],
) -> tuple[dict[str, Any] | None, str]:
    document = _parse_json_document(stdout)
    if document is None:
        document = _parse_json_document(stderr)
    if document is None:
        detail = _safe_text((stderr or stdout or "").strip()[-400:], roots)
        return None, f"{name} produced no JSON report (exit {code}){': ' + detail if detail else ''}"
    return document, ""


def _check_docs_pins_trust(root: Path) -> dict[str, Any]:
    roots = (root, Path.home(), Path(tempfile.gettempdir()))
    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}
    tool_digests: dict[str, str] = {}
    reasons: list[str] = []

    code, stdout, stderr = _run_tool(
        root, "tools/check_docs_integrity.py", ["--root", str(root), "--json"]
    )
    document, detail = _selected_document(
        "check_docs_integrity", code, stdout, stderr, roots=roots
    )
    if document is None:
        checks["docs_integrity"] = False
        reasons.append(detail)
    else:
        selected = {
            "ok": document.get("ok") is True,
            "counts": document.get("counts"),
            "drift": document.get("drift"),
        }
        checks["docs_integrity"] = code == 0 and selected["ok"] and not selected["drift"]
        details["docs_integrity"] = selected
        tool_digests["docs_integrity"] = _digest(selected)
        if not checks["docs_integrity"]:
            reasons.append(
                "docs integrity failed: "
                + _safe_text(sorted((document.get("drift") or {}).keys()), roots)
            )

    code, stdout, stderr = _run_tool(
        root, "tools/live_pins.py", ["--root", str(root), "--json"]
    )
    document, detail = _selected_document(
        "live_pins", code, stdout, stderr, roots=roots
    )
    if document is None:
        checks["live_pins"] = False
        reasons.append(detail)
    else:
        selected = {
            "ok": document.get("ok") is True,
            "declared": document.get("declared"),
            "expected": document.get("expected"),
            "drift": document.get("drift"),
            "missing": document.get("missing"),
        }
        checks["live_pins"] = code == 0 and selected["ok"] and not selected["drift"]
        details["live_pins"] = selected
        tool_digests["live_pins"] = _digest(selected)
        if not checks["live_pins"]:
            reasons.append("live pins drifted or were missing")

    code, stdout, stderr = _run_tool(
        root,
        "tools/check_trust_policy.py",
        [
            "--root-dir",
            str(root),
            "--policy",
            "root/trust-policy.json",
            "--gates",
            "root/gates.lock",
            "--trustees",
            "root/trustees.yaml",
            "--evidence-pub",
            "root/trusted-evidence.pub",
            "--permit-pub",
            "root/trusted-permit.pub",
        ],
    )
    document, detail = _selected_document(
        "check_trust_policy", code, stdout, stderr, roots=roots
    )
    if document is None:
        checks["trust_policy"] = False
        reasons.append(detail)
    else:
        selected = {
            "ok": document.get("ok") is True,
            "code_pins_checked": document.get("code_pins_checked"),
            "evidence": document.get("evidence"),
            "permit": document.get("permit"),
            "gate_scripts": document.get("gate_scripts"),
            "gate_workflows": document.get("gate_workflows"),
            "failed": document.get("failed"),
        }
        checks["trust_policy"] = code == 0 and selected["ok"] is True
        details["trust_policy"] = selected
        tool_digests["trust_policy"] = _digest(selected)
        if not checks["trust_policy"]:
            reasons.append(
                "trust policy failed: "
                + _safe_text(", ".join(document.get("failed") or []), roots)
            )

    code, stdout, stderr = _run_tool(root, "scripts/check_plan.py", [])
    checks["plan"] = code == 0
    details["plan"] = {"exit_code": code}
    tool_digests["plan"] = _sha256_hex({"exit_code": code})
    if code != 0:
        reasons.append("scripts/check_plan.py failed")

    code, stdout, stderr = _run_tool(
        root, "tools/check_encoding.py", ["--root", str(root), "--json"]
    )
    document, detail = _selected_document(
        "check_encoding", code, stdout, stderr, roots=roots
    )
    if document is None:
        checks["encoding"] = False
        reasons.append(detail)
    else:
        selected = {
            "ok": document.get("ok") is True,
            "scanned": document.get("scanned"),
            "unexpected": document.get("unexpected"),
        }
        checks["encoding"] = code == 0 and selected["ok"] is True
        details["encoding"] = selected
        tool_digests["encoding"] = _digest(selected)
        if not checks["encoding"]:
            reasons.append("encoding guard failed")

    code, stdout, stderr = _run_tool(
        root,
        "tools/integration_readiness.py",
        ["--root", str(root), "--json", "--fail-on-p0"],
    )
    document, detail = _selected_document(
        "integration_readiness", code, stdout, stderr, roots=roots
    )
    if document is None:
        checks["integration_readiness"] = False
        reasons.append(detail)
    else:
        summary = document.get("summary") or {}
        selected = {
            "p0_candidates": summary.get("p0_candidates"),
            "p0_gaps": summary.get("p0_gaps"),
            "workflow_findings_total": summary.get("workflow_findings_total"),
            "missing": summary.get("missing"),
        }
        checks["integration_readiness"] = (
            code == 0
            and summary.get("p0_gaps") == 0
            and summary.get("workflow_findings_total") == 0
        )
        details["integration_readiness"] = selected
        tool_digests["integration_readiness"] = _digest(selected)
        if not checks["integration_readiness"]:
            reasons.append("OSS integration readiness has P0 gaps or mutable pins")

    failed = [name for name, value in checks.items() if value is not True]
    if failed and not reasons:
        reasons = ["docs/pins/trust checks failed: " + ", ".join(failed)]
    return _record(
        "docs_pins_trust",
        "pass" if not failed else "fail",
        required=True,
        reasons=reasons,
        digests={"tool_digests": tool_digests, "checks_digest": _digest(checks)},
        evidence={"checks": checks, "details": details},
    )


def _artifact_entries(document: Mapping[str, Any]) -> list[Any] | None:
    for key in ("artifacts", "files"):
        value = document.get(key)
        if isinstance(value, list):
            return value
    return None


def _check_artifact_manifest(root: Path, manifest_path: Path | None) -> dict[str, Any]:
    if manifest_path is None:
        return _skipped(
            "artifact_manifest",
            [
                "no artifact manifest supplied; pass --artifact-manifest to check "
                "release artifact presence"
            ],
            required=False,
        )
    path = manifest_path.expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    checks: dict[str, bool] = {"present": path.is_file()}
    evidence: dict[str, Any] = {
        "supplied": True,
        "name": path.name,
    }
    digests: dict[str, Any] = {}
    if not checks["present"]:
        return _fail(
            "artifact_manifest",
            ["supplied artifact manifest is missing"],
            required=True,
            evidence=evidence,
        )
    try:
        size = path.stat().st_size
    except OSError:
        size = MAX_MANIFEST_BYTES + 1
    checks["size_bounded"] = size <= MAX_MANIFEST_BYTES
    if not checks["size_bounded"]:
        return _fail(
            "artifact_manifest",
            ["supplied artifact manifest is too large"],
            required=True,
            evidence=evidence,
        )
    try:
        raw = path.read_text(encoding="utf-8-sig")
        document = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _fail(
            "artifact_manifest",
            ["supplied artifact manifest is not valid JSON"],
            required=True,
            evidence=evidence,
        )
    checks["object"] = isinstance(document, dict)
    entries = _artifact_entries(document) if checks["object"] else None
    checks["entries"] = isinstance(entries, list) and bool(entries)
    names: list[str] = []
    digest_entries = 0
    malformed = 0
    if isinstance(entries, list):
        for item in entries:
            if isinstance(item, str):
                name = item.strip()
                if name:
                    names.append(name)
                else:
                    malformed += 1
                continue
            if not isinstance(item, Mapping):
                malformed += 1
                continue
            name = item.get("name") or item.get("path")
            if not isinstance(name, str) or not name.strip():
                malformed += 1
                continue
            names.append(name.strip())
            value = item.get("sha256") or item.get("digest")
            if value is not None:
                if _normalized_digest(value) is None:
                    malformed += 1
                else:
                    digest_entries += 1
    checks["names_present"] = bool(names) and malformed == 0
    checks["unique_names"] = len(names) == len(set(names))
    failed = [name for name, value in checks.items() if value is not True]
    evidence.update(
        {
            "schema": document.get("schema") if isinstance(document, dict) else None,
            "artifact_count": len(names),
            "digest_entries": digest_entries,
            "malformed_entries": malformed,
        }
    )
    digests["manifest_digest"] = _digest(document)
    if failed:
        return _fail(
            "artifact_manifest",
            ["artifact manifest checks failed: " + ", ".join(failed)],
            required=True,
            digests=digests,
            evidence=evidence,
        )
    return _pass(
        "artifact_manifest",
        required=True,
        digests=digests,
        evidence=evidence,
    )


def _repo_sha(root: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    value = completed.stdout.strip()
    return value if re.fullmatch(r"[0-9a-f]{40}", value) else None


def run_acceptance(
    root: Path | str | None = None,
    *,
    artifact_manifest: Path | str | None = None,
    include_upgrade_drill: bool = True,
    require_upgrade_drill: bool = False,
) -> dict[str, Any]:
    """Run the local v0.2 acceptance matrix and return one deterministic report."""

    repo = (Path(root) if root is not None else _REPOSITORY).resolve()
    if not repo.is_dir() or not (repo / "pyproject.toml").is_file():
        raise ValueError("root is not a Change Harness checkout")
    manifest = Path(artifact_manifest) if artifact_manifest is not None else None

    checks: list[dict[str, Any]] = []
    checks.append(
        _run_check("policy_overlay_r2", True, lambda: _check_policy(repo))
    )
    checks.append(
        _run_check("reviewer_plan_quorum", True, lambda: _check_reviewers(repo))
    )
    checks.append(
        _run_check("c0_grant_positive_negative", True, _check_c0_grant)
    )
    checks.append(
        _run_check(
            "publication_merger_fail_closed", True, _check_publication_merger
        )
    )
    if include_upgrade_drill:
        upgrade = _run_check(
            "upgrade_drill_local", require_upgrade_drill,
            lambda: _check_upgrade_drill(repo),
        )
        if require_upgrade_drill and upgrade["status"] == "skipped":
            upgrade = _fail(
                "upgrade_drill_local",
                upgrade["reasons"] + ["--require-upgrade-drill treats a skip as a failure"],
                required=True,
                evidence=upgrade["evidence"],
            )
        checks.append(upgrade)
    else:
        checks.append(
            _skipped(
                "upgrade_drill_local",
                ["upgrade drill disabled for this run"],
                required=require_upgrade_drill,
            )
        )
    checks.append(
        _run_check(
            "docs_pins_trust", True, lambda: _check_docs_pins_trust(repo)
        )
    )
    checks.append(
        _run_check(
            "artifact_manifest",
            manifest is not None,
            lambda: _check_artifact_manifest(repo, manifest),
        )
    )
    for check_id, reason in _EXTERNAL_BLOCKERS:
        checks.append(_blocked(check_id, [reason]))

    counts = Counter(check["status"] for check in checks)
    failed = [check for check in checks if check["status"] == "fail"]
    skipped_required = [
        check
        for check in checks
        if check["status"] == "skipped" and check["required"]
    ]
    ok = not failed and not skipped_required
    release_blockers = [
        check["id"]
        for check in checks
        if check["status"] in ("blocked", "skipped")
    ]
    release_ready = ok and not release_blockers
    reasons = [
        f"{check['id']}: {reason}"
        for check in [*failed, *skipped_required]
        for reason in check["reasons"]
    ]
    reasons = list(dict.fromkeys(reasons))
    summary = {
        "total": len(checks),
        "required": sum(1 for check in checks if check["required"]),
        "passed": counts.get("pass", 0),
        "failed": counts.get("fail", 0),
        "skipped": counts.get("skipped", 0),
        "blocked": counts.get("blocked", 0),
        "local_only": True,
    }
    report: dict[str, Any] = {
        "schema": SCHEMA,
        "provider": PROVIDER,
        "mode": MODE,
        "network": False,
        "secrets": False,
        "live_writes": False,
        "private_keys": False,
        "inputs": {
            "repo_sha": _repo_sha(repo),
            "artifact_manifest": (
                "supplied" if manifest is not None else "not-supplied"
            ),
            "upgrade_drill": (
                "run" if include_upgrade_drill else "disabled"
            ),
        },
        "checks": checks,
        "summary": summary,
        "ok": ok,
        "release_ready": release_ready,
        "release_blockers": release_blockers,
        "result": "passed" if ok else "failed",
        "reasons": reasons,
        "digests": {
            "checks": _sha256_hex(
                [
                    {
                        "id": check["id"],
                        "status": check["status"],
                        "digest": check["digest"],
                    }
                    for check in checks
                ]
            )
        },
        "note": (
            "Local deterministic acceptance evidence only. Live GitHub, App, "
            "root, ruleset, and publisher/merger host checks are "
            "blocked, not passed. This report is not a release authorization "
            "and not a merge authority."
        ),
    }
    report["digests"]["result"] = _sha256_hex(report)
    return report


def _summary(report: Mapping[str, Any]) -> str:
    lines = [
        f"v0.2 release acceptance: {'OK' if report.get('ok') else 'FAIL'}",
        "checks: "
        + ", ".join(
            f"{check['id']}={check['status']}"
            for check in report.get("checks", [])
            if isinstance(check, Mapping)
        ),
        "summary: "
        f"{report['summary']['passed']} passed, "
        f"{report['summary']['failed']} failed, "
        f"{report['summary']['skipped']} skipped, "
        f"{report['summary']['blocked']} blocked",
        f"release_ready: {report.get('release_ready')}",
        f"result_digest: {report.get('digests', {}).get('result')}",
    ]
    if report.get("reasons"):
        lines.append("reasons: " + "; ".join(str(reason) for reason in report["reasons"]))
    else:
        lines.append("reasons: none")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root (default: the checkout containing this tool)",
    )
    parser.add_argument(
        "--artifact-manifest",
        type=Path,
        default=None,
        help="JSON release artifact manifest to check (optional)",
    )
    parser.add_argument(
        "--skip-upgrade-drill",
        action="store_true",
        help="do not run the control-plane local upgrade drill",
    )
    parser.add_argument(
        "--require-upgrade-drill",
        action="store_true",
        help="fail when the local upgrade drill is skipped or unavailable",
    )
    parser.add_argument("--json", action="store_true", help="print the JSON report")
    parser.add_argument("--out", type=Path, help="write the JSON report to this path")
    parser.add_argument(
        "--require-pass",
        action="store_true",
        help="exit 1 unless every required local check passed",
    )
    parser.add_argument(
        "--require-release-ready",
        action="store_true",
        help="exit 1 unless the local matrix passed and no external check is blocked",
    )
    args = parser.parse_args(argv)
    if args.skip_upgrade_drill and args.require_upgrade_drill:
        parser.error("--skip-upgrade-drill and --require-upgrade-drill are exclusive")

    try:
        report = run_acceptance(
            args.root,
            artifact_manifest=args.artifact_manifest,
            include_upgrade_drill=not args.skip_upgrade_drill,
            require_upgrade_drill=args.require_upgrade_drill,
        )
    except (OSError, ValueError) as exc:
        print(f"v0.2 release acceptance: {exc}", file=sys.stderr)
        return 2

    document = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out is not None:
        args.out.write_text(document, encoding="utf-8")
    if args.json:
        sys.stdout.write(document)
    else:
        print(_summary(report))
    if args.require_release_ready and not report["release_ready"]:
        return 1
    if args.require_pass and not report["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
