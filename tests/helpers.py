"""Shared evidence/permit fixtures for the unittest suite (issue #322).

These builders used to live at the top of ``test_verify.py`` and were imported
by five other test modules via ``from test_verify import ...``. Test-to-test
imports are fragile: they silently load another module's TestCase classes and
force sys.path bootstraps. Keeping the fixtures in a non-test module removes
that coupling without changing any fixture behaviour.
"""

from __future__ import annotations

from change_harness.test_manifest import TestManifest, manifest_digest
from change_harness.verify import digest

# Evidence-fixture constants shared by the trusted-evidence and verification
# report gate suites (issue #322, phase 2). They used to live in
# test_trusted_evidence.py and were pulled into another test module through a
# fragile test-to-test import.
BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
REPO = "Agentic-Harness-Stack/change-harness"
CHANGE = "42"
SUBJECT_SCHEMA = "change-harness/subject-evidence/v0.1"
SUBJECT_PATCH = "sha256:" + "e" * 64


def make_bundle() -> dict:
    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "bundle_id": "bundle-1",
        "repo": "Agentic-Harness-Stack/change-harness",
        "change_id": "1",
        "contract_digest": "sha256:" + "1" * 64,
        "nonce": "n" * 16,
        "subject": {
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "tree_sha": "c" * 40,
            "patch_digest": "sha256:" + "2" * 64,
        },
        "policy": {
            "bundle_digest": "sha256:" + "3" * 64,
            "engine_version": "test",
            "risk_class": "R1",
        },
        "producer": {
            "seat": "primary_reviewer",
            "principal": "agent:kilo",
            "vendor": "kilo",
            "model": "test",
            "framework": "kilo",
        },
        "verifier": {
            "id": "ci",
            "version": "1",
            "kind": "ci",
            "independence": "test",
        },
        "execution": {
            "runner_id": "runner-1",
            "started_at": "2026-11-22T00:00:00Z",
            "ended_at": "2026-11-22T00:01:00Z",
            "commands": [{"argv": ["test"], "exit_code": 0}],
        },
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:test",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": "Agentic-Harness-Stack/change-harness/.github/workflows/verdict.yml@refs/heads/main",
            "ref": "refs/heads/main",
            "sha": "d" * 40,
            "repository": "Agentic-Harness-Stack/change-harness",
            "event_name": "workflow_run",
            "verified": True,
        },
        "gate_verdict": {"verdict": "PASS", "computed_at": "2026-11-22T00:01:00Z"},
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
            "test_files_changed": False,
        },
        "verdict": "PASS",
        "signatures": [],
        "created_at": "2026-11-22T00:01:00Z",
    }


def make_admission(
    ok: bool = True,
    *,
    risk: str = "R0",
    authority: str = "",
) -> dict:
    return {
        "schema": "change-harness/admission-shadow/v0.1",
        "ok": ok,
        "risk": risk,
        "selected": ["docs"],
        "required": ["docs"],
        "missing": [],
        "reasons": [] if ok else ["verification report did not pass"],
        "authorizes_merge": False,
        "authority_set_hash": authority,
        "verification_passed": ok,
    }


def make_verification(**overrides: object) -> dict:
    values: dict[str, object] = {
        "report_digest": "sha256:" + "7" * 64,
        "cadence": "verify",
        "risk": "R1",
        "passed": True,
        "artifact_digest": "sha256:" + "8" * 64,
    }
    values.update(overrides)
    return values


def make_quorum(authority: str | None = None, **overrides: object) -> dict:
    values: dict[str, object] = {
        "verdict_digest": "sha256:" + "b" * 64,
        "authority_set_hash": authority or ("sha256:" + "a" * 64),
        "attestation_set_digest": "sha256:" + "c" * 64,
        "registry_digest": "sha256:" + "d" * 64,
        "registry_version": 1,
        "registry_epoch": 1,
        "registry_signature_key_id": "root-key",
        "accepted_principals": ["agent:alpha"],
        "required_seats": 1,
    }
    values.update(overrides)
    return values


def add_complete_admission(bundle: dict) -> str:
    authority = "sha256:" + "a" * 64
    bundle["admission"] = make_admission(
        ok=True,
        risk=bundle["policy"]["risk_class"],
        authority=authority,
    )
    if not isinstance(bundle.get("verification"), dict):
        bundle["verification"] = make_verification(
            risk=bundle["policy"]["risk_class"]
        )
    bundle["admission_quorum"] = make_quorum(authority)
    return authority


def make_permit(bundle: dict) -> dict:
    permit = {
        "schema": "change-harness/merge-permit/v0.1",
        "permit_id": "permit-1",
        "phase": "consumption",
        "nonce": "p" * 16,
        "repo": bundle["repo"],
        "change_id": bundle["change_id"],
        "contract_digest": bundle["contract_digest"],
        "base_sha": bundle["subject"]["base_sha"],
        "head_sha": bundle["subject"]["head_sha"],
        "head_tree_sha": bundle["subject"]["tree_sha"],
        "result_tree_sha": bundle["subject"]["tree_sha"],
        "merge_group_ref": "refs/heads/gh-readonly-queue/main/pr-1",
        "policy_digest": bundle["policy"]["bundle_digest"],
        "gate_digest": "sha256:" + "4" * 64,
        "evidence_bundle_digest": digest(bundle),
        "authority_set_hash": "sha256:" + "5" * 64,
        "risk_class": "R1",
        "epoch": 1,
        "revocation_digest": "sha256:" + "6" * 64,
        "ledger_seq": 1,
        "issued_at": "2026-11-22T00:02:00Z",
        "expires_at": "2026-11-22T00:12:00Z",
        "consumption_slot": "slot-1",
        "app_id": 1,
        "installation_id": 1,
        "check_run_id": 1,
        "ci_oidc": bundle["ci_oidc"],
        "verification_digest": bundle.get("verification", {}).get("report_digest", ""),
        "artifact_digest": bundle.get("verification", {}).get("artifact_digest", ""),
        "signatures": [{"key_id": "test", "alg": "test", "sig": "test"}],
    }
    admission = bundle.get("admission")
    if admission is not None:
        permit["admission_digest"] = digest(admission)
        permit["admission_ok"] = admission.get("ok") is True
    quorum = bundle.get("admission_quorum")
    if quorum is not None:
        permit["admission_quorum_digest"] = digest(quorum)
    return permit


def expected_manifest(ids: list[str]) -> TestManifest:
    return TestManifest(
        ids=tuple(sorted(ids)),
        digest="sha256:" + "0" * 64,
        file_count=0,
        files=(),
    )


def test_evidence(expected: list[str], actual: list[str], **overrides: object) -> dict:
    expected_ids = sorted(expected)
    actual_ids = sorted(actual)
    manifest = expected_manifest(expected_ids)
    tests = {
        "ran_on_head": True,
        "trusted_test_set": True,
        "collected": len(expected_ids),
        "passed": len(expected_ids),
        "failed": 0,
        "skipped": 0,
        "expected_ids": expected_ids,
        "expected_digest": manifest_digest(manifest),
        "actual_ids": actual_ids,
        "missing_ids": [item for item in expected_ids if item not in actual_ids],
        "unexpected_ids": [item for item in actual_ids if item not in expected_ids],
        # The ids are the source of truth for skips; the count is derived from
        # them so the two fields can never disagree (see trusted_evidence).
        "skipped_ids": [],
        "base_test_ids": expected_ids,
        "head_test_ids": expected_ids,
        "removed_test_ids": [],
        "weakened_test_ids": [],
    }
    tests.update(overrides)
    return {"base_sha": BASE, "head_sha": HEAD, "command": "python -m unittest", "tests": tests}


def subject_evidence(**overrides: object) -> dict:
    data = {
        "schema": SUBJECT_SCHEMA,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "patch_digest": SUBJECT_PATCH,
        "files": [
            {"path": "docs/a.md", "status": "M"},
            {
                "path": "docs/new.md",
                "status": "R100",
                "previous_filename": "docs/old.md",
            },
        ],
        "command": {"tool": "subject-evidence", "version": "0.1"},
    }
    data.update(overrides)
    return data


def make_c0_case() -> tuple[dict, dict, dict, dict]:
    """A C0 permit plus the approval pair that authorizes it (ADR 0013).

    This is the fixture ``tests/test_root_approval.py`` builds inline. It lives
    here because two test modules need the same approval, and test-to-test
    imports are banned (issue #322). The digests are computed by the real
    ``root_approval`` helpers over the real policy, so the pair changes shape
    with the policy rather than with this function.
    """

    from pathlib import Path as _Path

    from change_harness import root_approval
    from change_harness.policy import load_policy

    repo_root = _Path(__file__).resolve().parents[1]
    policy = load_policy(repo_root / "policies/change-harness.policy.json")
    classify = root_approval.default_classifier(policy)

    bundle = make_bundle()
    bundle["policy"]["risk_class"] = "C0"
    authority = add_complete_admission(bundle)
    permit = make_permit(bundle)
    permit["risk_class"] = "C0"
    permit["authority_set_hash"] = authority

    # A path the policy classifies C0, plus one it does not. The key of
    # ``_c0_paths`` is stripped by the caller; it is carried so a verifier call
    # recomputes the C0 set over the same universe the fixture hashed.
    c0_path = "scripts/build_root_approval.py"
    non_c0_path = "docs/adr/0013-c0-change-approval-path.md"
    changed = [c0_path, non_c0_path]

    document = {
        "schema": "change-harness/root-approval/v0.1",
        "repo": permit["repo"],
        "base_sha": permit["base_sha"],
        "head_sha": permit["head_sha"],
        "result_tree_sha": permit["result_tree_sha"],
        "c0_paths_digest": root_approval.c0_paths_digest(policy, classify, changed),
        "policy_digest": root_approval.policy_digest(policy),
        "epoch": 1,
        "nonce": "0123456789abcdef0123456789abcdef",
        "approved_at": "2026-11-22T00:00:00Z",
        "expires_at": "2026-11-23T00:00:00Z",
        "root_key_id": "root-2026-01",
        "signature": {"alg": "cosign-ecdsa-sha2-384", "sig": "test-signature"},
    }
    import json as _json

    envelope = {
        "schema": "change-harness/root-signature/v0.1",
        "document": "root-approval.json",
        "key_id": "root-2026-01",
        "fingerprint": "sha256:"
        + __import__("hashlib").sha256(
            _json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
        "signature": "test-signature",
    }
    bundle["_c0_paths"] = changed
    return bundle, permit, document, envelope
