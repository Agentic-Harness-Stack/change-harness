"""Characterization tests for verify.py::verify_documents and its helpers.

Part of #321 (one hotspot per PR): ``verify_documents`` is 223 lines with
cyclomatic complexity ~61 and is the final fail-closed document verifier for
every merge permit. The module had 83% branch coverage with 51 uncovered
lines, concentrated in the C0 root-approval path (#378 / ADR 0013), the
admission-quorum validators and single-field mismatch branches.

These tests pin CURRENT behaviour before any behaviour-preserving refactor.
They are strictly read-only with respect to the repository: all fixtures are
built in memory, the C0 path is exercised through its injected ports (no
filesystem tree, no cosign, no network), and the only filesystem writes are
inside ``tempfile.TemporaryDirectory`` for the live-anchor fail-closed cases.
There are no test-to-test imports and no dependency on ``helpers.py``, so the
zero-tolerance ratchet in tests/contract/test_helpers_contract.py stays satisfied.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.verification.verify import (
    C0_APPROVAL_ERROR,
    _LEGACY_AUTHORITY_SET_HASH,
    _admission_gate_authority,
    _quorum_principal_errors,
    _risk_class,
    _verification_errors,
    admission_quorum_errors,
    digest,
    live_binding_errors,
    load_live_bindings,
    verify_documents,
)

NOW = datetime(2026, 11, 22, 0, 5, 0, tzinfo=UTC)
REPO = "Agentic-Harness-Stack/change-harness"
EXPECTED_WORKFLOW = f"{REPO}/.github/workflows/verdict.yml@refs/heads/main"
AUTHORITY = "sha256:" + "a" * 64


def sha(char: str) -> str:
    return "sha256:" + char * 64


def make_bundle(*, risk: str = "R0") -> dict:
    """A minimal, self-consistent R0 evidence bundle."""

    return {
        "schema": "change-harness/evidence-bundle/v0.1",
        "repo": REPO,
        "change_id": "1",
        "contract_digest": sha("1"),
        "subject": {
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "tree_sha": "c" * 40,
        },
        "policy": {"bundle_digest": sha("3"), "risk_class": risk},
        "verdict": "PASS",
        "gate_verdict": {"verdict": "PASS"},
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "repository": REPO,
            "event_name": "workflow_run",
            "ref": "refs/heads/main",
            "workflow_ref": EXPECTED_WORKFLOW,
            "verified": True,
        },
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": 1,
            "passed": 1,
            "failed": 0,
            "skipped": 0,
            "test_files_changed": False,
        },
        "verification": {
            "report_digest": sha("7"),
            "artifact_digest": sha("8"),
            "cadence": "verify",
            "risk": risk,
            "passed": True,
        },
    }


def make_permit(bundle: dict) -> dict:
    """A permit bound to ``bundle`` by construction (all digests recomputed)."""

    permit = {
        "schema": "change-harness/merge-permit/v0.1",
        "phase": "consumption",
        "repo": bundle["repo"],
        "change_id": bundle["change_id"],
        "contract_digest": bundle["contract_digest"],
        "base_sha": bundle["subject"]["base_sha"],
        "head_sha": bundle["subject"]["head_sha"],
        "head_tree_sha": bundle["subject"]["tree_sha"],
        "result_tree_sha": bundle["subject"]["tree_sha"],
        "policy_digest": bundle["policy"]["bundle_digest"],
        "risk_class": bundle["policy"]["risk_class"],
        "evidence_bundle_digest": digest(bundle),
        "authority_set_hash": AUTHORITY,
        "ci_oidc": bundle["ci_oidc"],
        "verification_digest": bundle["verification"]["report_digest"],
        "artifact_digest": bundle["verification"]["artifact_digest"],
        "expires_at": "2026-11-22T00:12:00Z",
    }
    admission = bundle.get("admission")
    if admission is not None:
        permit["admission_digest"] = digest(admission)
        permit["admission_ok"] = admission.get("ok") is True
        permit["authority_set_hash"] = admission.get("authority_set_hash", "")
    quorum = bundle.get("admission_quorum")
    if quorum is not None:
        permit["admission_quorum_digest"] = digest(quorum)
    return permit


def rebind(bundle: dict, permit: dict) -> dict:
    """Re-derive every permit digest after a bundle mutation."""

    permit["evidence_bundle_digest"] = digest(bundle)
    admission = bundle.get("admission")
    if admission is not None:
        permit["admission_digest"] = digest(admission)
    quorum = bundle.get("admission_quorum")
    if quorum is not None:
        permit["admission_quorum_digest"] = digest(quorum)
    return permit


def quorum(**overrides: object) -> dict:
    values: dict[str, object] = {
        "verdict_digest": sha("b"),
        "authority_set_hash": AUTHORITY,
        "attestation_set_digest": sha("c"),
        "registry_digest": sha("d"),
        "registry_version": 1,
        "registry_epoch": 1,
        "registry_signature_key_id": "root-key",
        "accepted_principals": ["agent:alpha"],
        "required_seats": 1,
    }
    values.update(overrides)
    return values


def make_r1() -> tuple[dict, dict]:
    """A complete, passing R1 pair (admission + bound quorum summary)."""

    bundle = make_bundle(risk="R1")
    bundle["admission"] = {
        "schema": "change-harness/admission-shadow/v0.1",
        "ok": True,
        "risk": "R1",
        "verification_passed": True,
        "authority_set_hash": AUTHORITY,
    }
    bundle["admission_quorum"] = quorum()
    return bundle, make_permit(bundle)


def verify(bundle: dict, permit: dict, **kwargs: object) -> list[str]:
    return verify_documents(bundle, permit, now=NOW, **kwargs)


class VerifyDocumentsCharacterizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle, self.permit = make_bundle(), make_permit(make_bundle())

    def test_clean_r0_pair_has_no_errors(self) -> None:
        self.assertEqual(verify(self.bundle, self.permit), [])

    def test_bundle_schema_mismatch_is_single_error(self) -> None:
        self.bundle["schema"] = "other"
        rebind(self.bundle, self.permit)
        self.assertEqual(
            verify(self.bundle, self.permit),
            ["bundle schema is not evidence-bundle/v0.1"],
        )

    def test_permit_schema_mismatch_is_reported(self) -> None:
        self.permit["schema"] = "other"
        self.assertEqual(
            verify(self.bundle, self.permit),
            ["permit schema is not merge-permit/v0.1 or v0.2"],
        )

    def test_v02_candidate_tree_is_accepted_and_mismatch_is_reported(self) -> None:
        self.permit["schema"] = "change-harness/merge-permit/v0.2"
        self.permit["candidate_tree_sha"] = self.permit["result_tree_sha"]
        self.assertEqual(verify(self.bundle, self.permit), [])
        self.permit["candidate_tree_sha"] = "d" * 40
        self.assertEqual(
            verify(self.bundle, self.permit),
            ["permit result_tree_sha does not match candidate_tree_sha"],
        )

    def test_v02_without_candidate_tree_is_reported(self) -> None:
        self.permit["schema"] = "change-harness/merge-permit/v0.2"
        self.assertIn(
            "permit v0.2 has no candidate_tree_sha", verify(self.bundle, self.permit)
        )

    def test_verdict_and_gate_verdict_must_both_pass(self) -> None:
        self.bundle["verdict"] = "FAIL"
        self.bundle["gate_verdict"] = {"verdict": "FAIL"}
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        self.assertIn("bundle verdict is not PASS", errors)
        self.assertIn("gate verdict is not PASS", errors)

    def test_subject_binding_mismatches_are_reported_by_field(self) -> None:
        self.bundle["change_id"] = "2"
        self.bundle["subject"]["tree_sha"] = "d" * 40
        self.bundle["contract_digest"] = sha("9")
        self.bundle["policy"]["bundle_digest"] = sha("e")
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        for expected in (
            "bundle change_id does not match permit",
            "bundle tree_sha does not match permit",
            "bundle contract_digest does not match permit",
            "bundle policy digest does not match permit",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, errors)

    def test_permit_side_ci_oidc_mismatch_is_one_error(self) -> None:
        self.permit["ci_oidc"] = dict(self.permit["ci_oidc"], extra=1)
        self.assertEqual(
            verify(self.bundle, self.permit),
            ["bundle CI OIDC does not match permit"],
        )

    def test_optional_test_set_digest_is_checked_when_present(self) -> None:
        self.bundle["test_set_digest"] = sha("f")
        self.permit["test_set_digest"] = sha("0")
        rebind(self.bundle, self.permit)
        self.assertEqual(
            verify(self.bundle, self.permit),
            ["bundle test_set_digest does not match permit"],
        )

    def test_non_object_admission_is_rejected_before_its_fields(self) -> None:
        self.bundle["admission"] = "not-an-object"
        rebind(self.bundle, self.permit)
        self.assertEqual(
            verify(self.bundle, self.permit),
            ["bundle admission is not an object"],
        )

    def test_admission_authority_that_is_not_a_string(self) -> None:
        self.bundle["admission"] = {
            "ok": True,
            "authority_set_hash": 123,
        }
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        self.assertIn("bundle admission authority_set_hash is not a string", errors)
        self.assertNotIn("permit has no authority_set_hash", errors)

    def test_admission_authority_with_wrong_shape(self) -> None:
        self.bundle["admission"] = {
            "ok": True,
            "authority_set_hash": "not-a-digest",
        }
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        self.assertIn(
            "bundle admission authority_set_hash is not "
            "sha256:<64 lowercase hex>",
            errors,
        )

    def test_admission_authority_must_match_permit(self) -> None:
        self.bundle["admission"] = {"ok": True, "authority_set_hash": sha("5")}
        rebind(self.bundle, self.permit)
        self.permit["authority_set_hash"] = sha("6")
        self.assertIn(
            "bundle admission authority_set_hash does not match permit",
            verify(self.bundle, self.permit),
        )

    def test_r1_requires_an_admission_object(self) -> None:
        bundle = make_bundle(risk="R1")
        permit = make_permit(bundle)
        # No admission short-circuits the whole quorum block: every other
        # document check still passes, so this is the ONLY error.
        self.assertEqual(
            verify(bundle, permit), ["R1 change requires an admission object"]
        )

    def test_complete_r1_pair_passes_and_uses_quorum_summary(self) -> None:
        bundle, permit = make_r1()
        self.assertEqual(verify(bundle, permit), [])

    def test_r1_shadow_admission_is_rejected(self) -> None:
        bundle, permit = make_r1()
        bundle["admission"]["authority_set_hash"] = ""
        rebind(bundle, permit)
        permit["authority_set_hash"] = ""
        errors = verify(bundle, permit)
        self.assertIn(
            "R1 change requires a gate admission, not a shadow admission", errors
        )
        self.assertIn(
            "R1 change requires a non-empty admission authority_set_hash", errors
        )

    def test_r1_legacy_authority_placeholder_is_rejected(self) -> None:
        bundle, permit = make_r1()
        bundle["admission"]["authority_set_hash"] = _LEGACY_AUTHORITY_SET_HASH
        bundle["admission_quorum"]["authority_set_hash"] = _LEGACY_AUTHORITY_SET_HASH
        rebind(bundle, permit)
        permit["authority_set_hash"] = _LEGACY_AUTHORITY_SET_HASH
        errors = verify(bundle, permit)
        self.assertIn(
            "R1 change admission authority_set_hash is the legacy placeholder",
            errors,
        )

    def test_r1_without_quorum_or_equivalent_gate_admission(self) -> None:
        bundle, permit = make_r1()
        del bundle["admission_quorum"]
        del permit["admission_quorum_digest"]
        rebind(bundle, permit)
        errors = verify(bundle, permit)
        self.assertIn(
            "R1 change requires admission_quorum or an equivalent gate admission",
            errors,
        )

    def test_permit_phase_and_expiry_edges(self) -> None:
        self.permit["phase"] = "admission"
        self.permit["expires_at"] = "not-a-timestamp"
        errors = verify(self.bundle, self.permit)
        self.assertIn("permit phase is not consumption", errors)
        self.assertIn("permit expiry is not a valid timestamp", errors)

    def test_expired_permit_and_missing_expiry(self) -> None:
        self.permit["expires_at"] = "2026-11-22T00:04:00Z"
        self.assertIn("permit is expired", verify(self.bundle, self.permit))
        self.permit.pop("expires_at")
        self.assertIn("permit has no expiry", verify(self.bundle, self.permit))

    def test_missing_result_tree_and_invalid_phase(self) -> None:
        self.permit["result_tree_sha"] = ""
        self.permit["phase"] = "draft"
        errors = verify(self.bundle, self.permit)
        self.assertIn("permit has no result_tree_sha", errors)
        self.assertIn("permit phase is invalid", errors)

    def test_ci_oidc_unverified_short_circuits_inner_checks(self) -> None:
        self.bundle["ci_oidc"]["verified"] = False
        self.permit["ci_oidc"] = self.bundle["ci_oidc"]
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        self.assertIn("CI OIDC is not verified", errors)
        self.assertNotIn("CI OIDC issuer is not GitHub Actions", errors)

    def test_ci_oidc_issuer_and_repository_are_bound(self) -> None:
        self.bundle["ci_oidc"]["issuer"] = "https://evil.example"
        self.bundle["ci_oidc"]["repository"] = "someone/else"
        self.permit["ci_oidc"] = self.bundle["ci_oidc"]
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        self.assertIn("CI OIDC issuer is not GitHub Actions", errors)
        self.assertIn("CI OIDC repository does not match bundle repo", errors)

    def test_ci_oidc_event_ref_and_workflow_are_bound(self) -> None:
        self.bundle["ci_oidc"]["event_name"] = "push"
        self.bundle["ci_oidc"]["ref"] = "refs/heads/feature"
        self.bundle["ci_oidc"]["workflow_ref"] = "other/workflow.yml@refs/heads/main"
        self.permit["ci_oidc"] = self.bundle["ci_oidc"]
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        self.assertIn("CI OIDC event is not workflow_run", errors)
        self.assertIn("CI OIDC ref is not the protected main ref", errors)
        self.assertIn("CI OIDC workflow is not the main verdict workflow", errors)

    def test_custom_expected_workflow_path_is_honoured(self) -> None:
        self.bundle["ci_oidc"]["workflow_ref"] = f"{REPO}/gate/other.yml@refs/heads/main"
        self.permit["ci_oidc"] = self.bundle["ci_oidc"]
        rebind(self.bundle, self.permit)
        errors = verify(
            self.bundle, self.permit, expected_workflow_path="gate/other.yml"
        )
        self.assertNotIn("CI OIDC workflow is not the main verdict workflow", errors)

    def test_test_summary_edges(self) -> None:
        self.bundle["tests"]["ran_on_head"] = False
        self.bundle["tests"]["trusted_test_set"] = False
        self.bundle["tests"]["failed"] = 1
        self.bundle["tests"]["skipped"] = 1
        self.bundle["tests"]["test_files_changed"] = True
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        for expected in (
            "tests did not run on the exact head",
            "tests are not from a trusted test set",
            "tests report failures",
            "tests report skipped cases",
            "test files changed in a behavior-bearing change",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, errors)

    def test_test_counts_must_be_consistent_and_nonzero(self) -> None:
        self.bundle["tests"]["collected"] = 0
        self.bundle["tests"]["passed"] = 0
        rebind(self.bundle, self.permit)
        errors = verify(self.bundle, self.permit)
        self.assertIn("tests collected zero cases", errors)
        self.bundle["tests"].update(collected=5, passed=2)
        rebind(self.bundle, self.permit)
        self.assertIn("test counts are inconsistent", verify(self.bundle, self.permit))

    def test_evidence_bundle_digest_is_recomputed(self) -> None:
        self.permit["evidence_bundle_digest"] = sha("0")
        self.assertEqual(
            verify(self.bundle, self.permit),
            ["permit evidence_bundle_digest does not match bundle"],
        )


class C0ApprovalCharacterizationTests(unittest.TestCase):
    """Pin the ADR 0013 C0 branch through its injected ports only."""

    def setUp(self) -> None:
        self.bundle = make_bundle(risk="C0")
        self.permit = make_permit(self.bundle)
        self.permit["risk_class"] = "C0"
        self.reasons = (
            "a root-approval document is required and was not supplied",
            "a root-approval signature bundle is required and was not supplied",
            "the trusted root key id is unavailable",
            "the live revocation epoch is unavailable",
        )

    def test_c0_without_any_approval_input_returns_all_four_reasons(self) -> None:
        errors = verify(self.bundle, self.permit)
        self.assertEqual(errors, [C0_APPROVAL_ERROR, *self.reasons])

    def test_c0_missing_schema_and_policy_are_two_distinct_reasons(self) -> None:
        errors = verify(
            self.bundle,
            self.permit,
            root_approval={},
            root_approval_bundle={},
            root_key_id="root-key",
            root_approval_epoch=1,
        )
        self.assertEqual(
            errors,
            [
                C0_APPROVAL_ERROR,
                "the pinned root-approval schema is unavailable",
                "the base-tree policy is unavailable",
            ],
        )

    def test_c0_with_schema_but_without_base_policy(self) -> None:
        errors = verify(
            self.bundle,
            self.permit,
            root_approval={},
            root_approval_bundle={},
            root_key_id="root-key",
            root_approval_epoch=1,
            root_approval_schema={"type": "object"},
        )
        self.assertEqual(
            errors,
            [C0_APPROVAL_ERROR, "the base-tree policy is unavailable"],
        )

    def test_c0_unreadable_schema_path_fails_closed(self) -> None:
        errors = verify(
            self.bundle,
            self.permit,
            root_approval={},
            root_approval_bundle={},
            root_key_id="root-key",
            root_approval_epoch=1,
            root_approval_schema_path=Path("/nonexistent/root-approval.schema.json"),
        )
        self.assertEqual(len(errors), 2)
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertTrue(
            errors[1].startswith(
                "root approval cannot be evaluated: "
                "root-approval schema is unreadable:"
            )
        )

    def test_c0_base_tree_without_policy_file_fails_closed(self) -> None:
        errors = verify(
            self.bundle,
            self.permit,
            root_approval={},
            root_approval_bundle={},
            root_key_id="root-key",
            root_approval_epoch=1,
            base_tree=Path("/nonexistent/base-tree"),
        )
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertIn("root approval cannot be evaluated:", errors[1])

    def test_c0_malformed_injected_schema_is_wrapped(self) -> None:
        errors = verify(
            self.bundle,
            self.permit,
            root_approval={},
            root_approval_bundle={},
            root_key_id="root-key",
            root_approval_epoch=1,
            root_approval_schema={},
            root_approval_policy={},
            root_approval_classify=lambda path: "C0",
            root_cosign_verifier=lambda *args, **kwargs: False,
        )
        self.assertEqual(errors[0], C0_APPROVAL_ERROR)
        self.assertIn("root approval cannot be evaluated:", errors[1])

    def test_c0_error_constant_is_the_exact_sentence(self) -> None:
        self.assertEqual(C0_APPROVAL_ERROR, "C0 change requires root approval")


class VerifyHelpersCharacterizationTests(unittest.TestCase):
    def test_risk_class_falls_back_to_permit_when_policy_has_none(self) -> None:
        self.assertEqual(_risk_class({"policy": {}}, {"risk_class": " r2 "}), "R2")
        self.assertEqual(
            _risk_class({"policy": "not-a-dict"}, {"risk_class": "r3"}), "R3"
        )
        self.assertEqual(_risk_class({}, {"risk_class": None}), "")

    def test_risk_class_from_policy_is_normalized(self) -> None:
        self.assertEqual(
            _risk_class({"policy": {"risk_class": " c0 "}}, {"risk_class": "R0"}),
            "C0",
        )

    def test_quorum_principal_summary_rejects_missing_and_duplicates(self) -> None:
        for accepted in (None, [], ["agent:alpha", ""], "not-a-list"):
            with self.subTest(accepted=accepted):
                self.assertEqual(
                    _quorum_principal_errors("R1", accepted, 1, source="gate"),
                    ["R1 change gate has no accepted principals"],
                )
        self.assertEqual(
            _quorum_principal_errors(
                "R1", ["agent:alpha", "agent:alpha"], 1, source="gate"
            ),
            ["R1 change gate has duplicate accepted principals"],
        )

    def test_quorum_principal_summary_rejects_bad_required_seats(self) -> None:
        for required in (0, -1, True, "2", None):
            with self.subTest(required=required):
                self.assertEqual(
                    _quorum_principal_errors(
                        "R1", ["agent:alpha"], required, source="gate"
                    ),
                    ["R1 change gate has no positive required_seats"],
                )
        self.assertEqual(
            _quorum_principal_errors(
                "R1", ["agent:alpha"], 2, source="gate"
            ),
            ["R1 change gate accepted 1 principals for 2 required seats"],
        )

    def test_quorum_principal_summary_accepts_a_clean_record(self) -> None:
        self.assertEqual(
            _quorum_principal_errors(
                "R1", ["agent:alpha", "agent:beta"], 2, source="gate"
            ),
            [],
        )

    def test_verification_block_type_errors(self) -> None:
        self.assertEqual(
            _verification_errors(
                "not-an-object", {}, risk_class="R0", required=False
            ),
            ["bundle verification block is not an object"],
        )
        self.assertEqual(
            _verification_errors(None, {}, risk_class="R0", required=False), []
        )
        self.assertEqual(
            _verification_errors(None, {}, risk_class="R1", required=True),
            ["R1 change requires a verification block"],
        )

    def test_verification_required_branch_validates_shape_and_bindings(self) -> None:
        errors = _verification_errors(
            {"report_digest": "bad", "artifact_digest": "bad", "passed": False,
             "risk": "R0"},
            {"verification_digest": sha("7"), "artifact_digest": sha("8")},
            risk_class="R1",
            required=True,
        )
        for expected in (
            "R1 change verification report_digest is not "
            "sha256:<64 lowercase hex>",
            "R1 change verification artifact_digest is not "
            "sha256:<64 lowercase hex>",
            "bundle verification did not pass",
            "bundle verification risk does not match risk_class",
            "bundle verification digest does not match permit",
            "bundle artifact digest does not match permit",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, errors)

    def test_verification_non_required_branch_still_checks_permit_bindings(self) -> None:
        errors = _verification_errors(
            {"report_digest": sha("7"), "artifact_digest": sha("8")},
            {},
            risk_class="R0",
            required=False,
        )
        self.assertEqual(
            errors,
            [
                "permit has no verification_digest",
                "permit has no artifact_digest",
                "bundle verification digest does not match permit",
                "bundle artifact digest does not match permit",
            ],
        )

    def test_admission_gate_authority_predicate(self) -> None:
        self.assertTrue(
            _admission_gate_authority(
                {"authority_set_hash": AUTHORITY, "verification_passed": True}
            )
        )
        for admission in (
            {"authority_set_hash": "", "verification_passed": True},
            {"authority_set_hash": _LEGACY_AUTHORITY_SET_HASH,
             "verification_passed": True},
            {"authority_set_hash": AUTHORITY, "verification_passed": False},
            {"authority_set_hash": None, "verification_passed": True},
        ):
            with self.subTest(admission=admission):
                self.assertFalse(_admission_gate_authority(admission))


class AdmissionQuorumCharacterizationTests(unittest.TestCase):
    def test_non_object_quorum_is_rejected_immediately(self) -> None:
        self.assertEqual(
            admission_quorum_errors("not-an-object", risk_class="R1"),
            ["R1 change admission_quorum is not an object"],
        )

    def test_clean_quorum_summary_has_no_errors(self) -> None:
        self.assertEqual(admission_quorum_errors(quorum(), risk_class="R1"), [])

    def test_digest_fields_must_be_lowercase_sha256(self) -> None:
        errors = admission_quorum_errors(
            quorum(verdict_digest="SHA256:" + "b" * 64), risk_class="R1"
        )
        self.assertIn(
            "R1 change admission_quorum verdict_digest is not "
            "sha256:<64 lowercase hex>",
            errors,
        )

    def test_empty_and_legacy_authority_are_distinct(self) -> None:
        errors = admission_quorum_errors(
            quorum(authority_set_hash=""), risk_class="R1"
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash is empty", errors
        )
        errors = admission_quorum_errors(
            quorum(authority_set_hash=_LEGACY_AUTHORITY_SET_HASH), risk_class="R1"
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash is the legacy "
            "placeholder",
            errors,
        )

    def test_non_string_authority_skips_its_comparison_block(self) -> None:
        errors = admission_quorum_errors(
            quorum(authority_set_hash=123), risk_class="R1"
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash is not "
            "sha256:<64 lowercase hex>",
            errors,
        )
        self.assertNotIn(
            "R1 change admission_quorum authority_set_hash is empty", errors
        )

    def test_authority_must_match_admission_and_permit(self) -> None:
        errors = admission_quorum_errors(
            quorum(), risk_class="R1", admission={"authority_set_hash": sha("9")}
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash does not match admission",
            errors,
        )
        errors = admission_quorum_errors(quorum(), risk_class="R1", permit={})
        self.assertIn("permit has no authority_set_hash", errors)
        errors = admission_quorum_errors(
            quorum(), risk_class="R1", permit={"authority_set_hash": sha("9")}
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash does not match permit",
            errors,
        )

    def test_registry_numbers_and_key_id_are_validated(self) -> None:
        for name, value in (
            ("registry_version", -1),
            ("registry_epoch", True),
            ("registry_version", "1"),
        ):
            with self.subTest(name=name, value=value):
                errors = admission_quorum_errors(
                    quorum(**{name: value}), risk_class="R1"
                )
                self.assertIn(
                    f"R1 change admission_quorum {name} is not a "
                    "non-negative integer",
                    errors,
                )
        for key_id in ("", 123):
            with self.subTest(key_id=key_id):
                self.assertIn(
                    "R1 change admission_quorum registry_signature_key_id "
                    "is invalid",
                    admission_quorum_errors(
                        quorum(registry_signature_key_id=key_id), risk_class="R1"
                    ),
                )

    def test_permit_quorum_digest_binding(self) -> None:
        self.assertIn(
            "permit has no admission_quorum_digest",
            admission_quorum_errors(quorum(), risk_class="R1", permit={}),
        )
        self.assertIn(
            "bundle admission_quorum digest does not match permit",
            admission_quorum_errors(
                quorum(), risk_class="R1",
                permit={"authority_set_hash": AUTHORITY,
                        "admission_quorum_digest": sha("0")},
            ),
        )


class LiveAnchorCharacterizationTests(unittest.TestCase):
    def test_live_binding_errors_are_fail_closed(self) -> None:
        self.assertEqual(live_binding_errors({}, None), [])
        self.assertEqual(
            live_binding_errors({}, "not-an-object"),
            ["live trust bindings are not an object"],
        )
        self.assertIn(
            "live epoch is unavailable", live_binding_errors({}, {})
        )
        self.assertEqual(
            live_binding_errors({"epoch": 1}, {"epoch": 2}),
            ["permit epoch does not match the live trust anchor",
             "live revocation_digest is unavailable",
             "live gate_digest is unavailable"],
        )

    def test_matching_live_bindings_produce_no_errors(self) -> None:
        bindings = {
            "epoch": 1,
            "revocation_digest": sha("6"),
            "gate_digest": sha("4"),
        }
        permit = dict(bindings)
        self.assertEqual(live_binding_errors(permit, bindings), [])

    def test_gates_lock_decoding_failure_is_a_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gates = root / "gates.lock"
            revocations = root / "revocations.json"
            gates.write_bytes(b"\xff\xfeepoch: 1\n")
            revocations.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError) as context:
                load_live_bindings(gates, revocations)
            self.assertIn("live gates lock is not UTF-8", str(context.exception))

    def test_unreadable_revocations_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gates = root / "gates.lock"
            revocations = root / "revocations.json"
            gates.write_text("epoch: 7\n", encoding="utf-8")
            revocations.write_text("{not-json", encoding="utf-8")
            with self.assertRaises(ValueError) as context:
                load_live_bindings(gates, revocations)
            self.assertIn(
                "live revocation list is unreadable", str(context.exception)
            )

    def test_readable_live_anchors_are_derived_from_raw_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gates = root / "gates.lock"
            revocations = root / "revocations.json"
            raw = b"epoch: 9\nother: value\n"
            gates.write_bytes(raw)
            revocations.write_text('{"revoked": []}', encoding="utf-8")
            bindings = load_live_bindings(gates, revocations)
            self.assertEqual(bindings["epoch"], 9)
            self.assertEqual(bindings["revocation_digest"], digest({"revoked": []}))
            self.assertEqual(
                bindings["gate_digest"],
                "sha256:" + __import__("hashlib").sha256(raw).hexdigest(),
            )


if __name__ == "__main__":
    unittest.main()
