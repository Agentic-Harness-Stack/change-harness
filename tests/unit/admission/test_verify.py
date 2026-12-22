from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from change_harness.verification.verify import (
    digest,
    load_live_bindings,
    load_live_bindings_lightweight,
    live_binding_errors,
    verify_documents,
    verify_files,
)

# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs. See #317 for the layering change that would
# remove it entirely.
sys.path.insert(0, str(TESTS_ROOT))
from helpers import (  # noqa: E402
    add_complete_admission,
    make_admission,
    make_bundle,
    make_permit,
    make_quorum,
    make_verification,
)

NOW = datetime(2026, 11, 22, tzinfo=UTC)


class VerifyTests(unittest.TestCase):
    def test_valid_bundle_and_permit(self) -> None:
        bundle = make_bundle()
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_adjudicator_identity_is_required_when_configured(self) -> None:
        bundle = make_bundle()
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(
            verify_documents(
                bundle,
                permit,
                now=NOW,
                expected_app_id=1,
                expected_installation_id=1,
            ),
            [],
        )
        permit["app_id"] = 0
        self.assertIn(
            "permit is missing a valid adjudicator app_id",
            verify_documents(
                bundle,
                permit,
                now=NOW,
                expected_app_id=1,
                expected_installation_id=1,
            ),
        )
        permit["app_id"] = 2
        self.assertIn(
            "permit app_id does not match the configured adjudicator App",
            verify_documents(
                bundle,
                permit,
                now=NOW,
                expected_app_id=1,
                expected_installation_id=1,
            ),
        )
        permit["app_id"] = 1
        permit["installation_id"] = 2
        self.assertIn(
            "permit installation_id does not match the configured "
            "adjudicator installation",
            verify_documents(
                bundle,
                permit,
                now=NOW,
                expected_app_id=1,
                expected_installation_id=1,
            ),
        )

    def test_admission_binding_passes(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        bundle["admission"] = make_admission()
        permit = make_permit(bundle)
        permit["risk_class"] = "R0"
        self.assertEqual(permit["admission_digest"], digest(bundle["admission"]))
        self.assertIs(permit["admission_ok"], True)
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_admission_digest_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        permit = make_permit(bundle)
        permit["admission_digest"] = "sha256:" + "0" * 64
        self.assertIn(
            "bundle admission digest does not match permit",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_failed_admission_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission(ok=False)
        permit = make_permit(bundle)
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn("bundle admission did not pass", errors)
        self.assertIn("permit admission_ok is not true", errors)

    def test_permit_cannot_launder_failed_admission(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission(ok=False)
        permit = make_permit(bundle)
        permit["admission_ok"] = True
        self.assertIn(
            "bundle admission did not pass",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_missing_admission_binding_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        permit = make_permit(bundle)
        permit.pop("admission_digest")
        permit.pop("admission_ok")
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn("permit has no admission_digest", errors)
        self.assertIn("permit admission_ok is not true", errors)

    def test_r1_without_admission_fails(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        self.assertIn(
            "R1 change requires an admission object",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_r2_and_r3_without_admission_fail(self) -> None:
        for risk in ("R2", "R3"):
            with self.subTest(risk=risk):
                bundle = make_bundle()
                bundle["policy"]["risk_class"] = risk
                permit = make_permit(bundle)
                permit["risk_class"] = risk
                self.assertIn(
                    f"{risk} change requires an admission object",
                    verify_documents(bundle, permit, now=NOW),
                )

    def test_r1_admission_not_ok_fails(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=False,
            risk="R1",
            authority="sha256:" + "a" * 64,
        )
        permit = make_permit(bundle)
        permit["authority_set_hash"] = "sha256:" + "a" * 64
        self.assertIn(
            "bundle admission did not pass",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_r1_admission_verification_failure_fails(self) -> None:
        bundle = make_bundle()
        admission = make_admission(
            ok=True,
            risk="R1",
            authority="sha256:" + "a" * 64,
        )
        admission["verification_passed"] = False
        bundle["admission"] = admission
        permit = make_permit(bundle)
        permit["authority_set_hash"] = "sha256:" + "a" * 64
        self.assertIn(
            "bundle admission verification did not pass",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_r1_admission_empty_authority_fails(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission(ok=True, risk="R1")
        permit = make_permit(bundle)
        self.assertIn(
            "R1 change requires a non-empty admission authority_set_hash",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_r1_admission_legacy_authority_placeholder_fails(self) -> None:
        placeholder = digest({"seats": ["author", "reviewer", "verifier"]})
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True,
            risk="R1",
            authority=placeholder,
        )
        permit = make_permit(bundle)
        permit["authority_set_hash"] = placeholder
        self.assertIn(
            "R1 change admission authority_set_hash is the legacy placeholder",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_r1_complete_admission_passes(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True,
            risk="R1",
            authority=authority,
        )
        bundle["verification"] = make_verification()
        bundle["admission_quorum"] = make_quorum(authority)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_r0_shadow_admission_without_authority_passes(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        admission = make_admission(ok=True, risk="R0")
        admission["verification_passed"] = False
        bundle["admission"] = admission
        permit = make_permit(bundle)
        permit["risk_class"] = "R0"
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_admission_empty_authority_does_not_require_placeholder_equality(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        bundle["admission"] = make_admission()
        permit = make_permit(bundle)
        permit["risk_class"] = "R0"
        self.assertEqual(bundle["admission"]["authority_set_hash"], "")
        permit["authority_set_hash"] = digest(
            {"seats": ["author", "reviewer", "verifier"]}
        )
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_admission_authority_hash_binds_permit(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = authority
        bundle["verification"] = make_verification()
        bundle["admission_quorum"] = make_quorum(authority)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_admission_authority_hash_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = "sha256:" + "a" * 64
        permit = make_permit(bundle)
        permit["authority_set_hash"] = "sha256:" + "b" * 64
        self.assertIn(
            "bundle admission authority_set_hash does not match permit",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_malformed_admission_authority_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = "sha256:zz"
        permit = make_permit(bundle)
        permit["authority_set_hash"] = "sha256:zz"
        self.assertIn(
            "bundle admission authority_set_hash is not sha256:<64 lowercase hex>",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_missing_admission_authority_permit_binding_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = "sha256:" + "a" * 64
        permit = make_permit(bundle)
        permit.pop("authority_set_hash")
        self.assertIn(
            "permit has no authority_set_hash",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_r0_legacy_bundle_without_admission_passes(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        permit = make_permit(bundle)
        permit["risk_class"] = "R0"
        self.assertNotIn("admission_digest", permit)
        self.assertNotIn("admission_ok", permit)
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_verification_digest_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])
        permit["artifact_digest"] = "sha256:" + "9" * 64
        self.assertIn("bundle artifact digest does not match permit", verify_documents(bundle, permit, now=NOW))

    def test_stale_head_is_rejected(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["head_sha"] = "d" * 40
        self.assertIn("bundle head_sha does not match permit", verify_documents(bundle, permit, now=NOW))

    def test_expired_permit_is_rejected(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["expires_at"] = "2026-11-21T23:59:00Z"
        self.assertIn("permit is expired", verify_documents(bundle, permit, now=NOW))

    def test_test_change_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["tests"]["test_files_changed"] = True
        permit = make_permit(bundle)
        self.assertIn("test files changed in a behavior-bearing change", verify_documents(bundle, permit, now=NOW))

    def test_permit_bundle_digest_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["evidence_bundle_digest"] = "sha256:" + "0" * 64
        self.assertIn("permit evidence_bundle_digest does not match bundle", verify_documents(bundle, permit, now=NOW))

    def test_repo_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["repo"] = "Agentic-Harness-Stack/other"
        self.assertIn("bundle repo does not match permit", verify_documents(bundle, permit, now=NOW))

    def test_base_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["base_sha"] = "d" * 40
        self.assertIn("bundle base_sha does not match permit", verify_documents(bundle, permit, now=NOW))

    def test_ci_oidc_unverified_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["ci_oidc"]["verified"] = False
        permit = make_permit(bundle)
        self.assertIn("CI OIDC is not verified", verify_documents(bundle, permit, now=NOW))

    def test_ci_oidc_verified_merge_ref_is_accepted(self) -> None:
        bundle = make_bundle()
        bundle["ci_oidc"].update(
            {
                "verified": True,
                "repository": bundle["repo"],
                "ref": "refs/heads/main",
                "sha": "d" * 40,
            }
        )
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])

    def test_ci_oidc_verified_wrong_ref_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["ci_oidc"].update(
            {
                "verified": True,
                "repository": bundle["repo"],
                "ref": "refs/pull/2/merge",
                "sha": "d" * 40,
            }
        )
        permit = make_permit(bundle)
        self.assertIn("CI OIDC ref is not the protected main ref", verify_documents(bundle, permit, now=NOW))

    def test_ci_oidc_wrong_event_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["ci_oidc"]["event_name"] = "pull_request"
        permit = make_permit(bundle)
        self.assertIn("CI OIDC event is not workflow_run", verify_documents(bundle, permit, now=NOW))

    def test_ci_oidc_wrong_workflow_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["ci_oidc"]["workflow_ref"] = "Agentic-Harness-Stack/change-harness/.github/workflows/evidence.yml@refs/heads/main"
        permit = make_permit(bundle)
        self.assertIn("CI OIDC workflow is not the main verdict workflow", verify_documents(bundle, permit, now=NOW))

    def test_ci_oidc_wrong_ref_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["ci_oidc"]["ref"] = "refs/pull/2/merge"
        permit = make_permit(bundle)
        self.assertIn("CI OIDC ref is not the protected main ref", verify_documents(bundle, permit, now=NOW))

    def test_admission_phase_is_rejected(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["phase"] = "admission"
        self.assertIn("permit phase is not consumption", verify_documents(bundle, permit, now=NOW))

    def test_risk_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        permit = make_permit(bundle)
        permit["risk_class"] = "R3"
        self.assertIn("bundle risk_class does not match permit", verify_documents(bundle, permit, now=NOW))

    def test_c0_requires_root_approval(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "C0"
        permit = make_permit(bundle)
        permit["risk_class"] = "C0"
        self.assertIn("C0 change requires root approval", verify_documents(bundle, permit, now=NOW))

    def test_c0_minimal_profile_does_not_require_root_approval(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "C0"
        permit = make_permit(bundle)
        permit["risk_class"] = "C0"
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval_policy={"c0_profile": "minimal"},
        )
        self.assertEqual(errors, [])

    def test_c0_single_owner_profile_name_is_accepted(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "C0"
        permit = make_permit(bundle)
        permit["risk_class"] = "C0"
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval_policy={"c0_profile": "single-owner"},
        )
        self.assertEqual(errors, [])

    def test_c0_unknown_profile_fails_closed(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "C0"
        permit = make_permit(bundle)
        permit["risk_class"] = "C0"
        errors = verify_documents(
            bundle,
            permit,
            now=NOW,
            root_approval_policy={"c0_profile": "unexpected"},
        )
        self.assertIn("C0 change requires root approval", errors)
        self.assertIn("unknown C0 profile: 'unexpected'", errors)

    def test_zero_tests_are_rejected(self) -> None:
        bundle = make_bundle()
        bundle["tests"].update({"collected": 0, "passed": 0, "failed": 0, "skipped": 0})
        permit = make_permit(bundle)
        self.assertIn("tests collected zero cases", verify_documents(bundle, permit, now=NOW))

    def test_verify_files(self) -> None:
        bundle = make_bundle()
        authority = add_complete_admission(bundle)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle_path = root / "bundle.json"
            permit_path = root / "permit.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            permit_path.write_text(json.dumps(permit), encoding="utf-8")
            self.assertEqual(verify_files(bundle_path, permit_path, now=NOW), [])

    def test_verification_report_digest_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        permit = make_permit(bundle)
        permit["verification_digest"] = "sha256:" + "9" * 64
        self.assertIn(
            "bundle verification digest does not match permit",
            verify_documents(bundle, permit, now=NOW),
        )

    def test_r1_shadow_admission_is_rejected(self) -> None:
        bundle = make_bundle()
        admission = make_admission(ok=True, risk="R1", authority="")
        admission["verification_passed"] = True
        bundle["admission"] = admission
        permit = make_permit(bundle)
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn(
            "R1 change requires a non-empty admission authority_set_hash", errors
        )
        self.assertIn(
            "R1 change requires a gate admission, not a shadow admission", errors
        )

    def test_r1_gate_admission_binds_verification_and_artifact(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        bundle["admission_quorum"] = make_quorum(authority)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        self.assertEqual(verify_documents(bundle, permit, now=NOW), [])
        self.assertEqual(
            permit["verification_digest"], bundle["verification"]["report_digest"]
        )
        self.assertEqual(
            permit["artifact_digest"], bundle["verification"]["artifact_digest"]
        )

    def test_missing_verification_binding_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        permit = make_permit(bundle)
        permit["verification_digest"] = ""
        permit["artifact_digest"] = ""
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn("permit has no verification_digest", errors)
        self.assertIn("permit has no artifact_digest", errors)

    def test_r1_without_verification_block_is_rejected(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        bundle["admission_quorum"] = make_quorum(authority)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn("R1 change requires a verification block", errors)

    def test_r1_without_quorum_evidence_is_rejected(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        bundle["verification"] = make_verification()
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn(
            "R1 change requires admission_quorum or an equivalent gate admission",
            errors,
        )

    def test_r1_admission_quorum_authority_mismatch_is_rejected(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        bundle["verification"] = make_verification()
        bundle["admission_quorum"] = make_quorum("sha256:" + "b" * 64)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn(
            "R1 change admission_quorum authority_set_hash does not match admission",
            errors,
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash does not match permit",
            errors,
        )

    def test_r1_admission_quorum_duplicate_principals_is_rejected(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        bundle["verification"] = make_verification()
        bundle["admission_quorum"] = make_quorum(
            authority, accepted_principals=["agent:alpha", "agent:alpha"]
        )
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn(
            "R1 change admission_quorum has duplicate accepted principals", errors
        )

    def test_r1_admission_quorum_seat_shortfall_is_rejected(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        bundle["verification"] = make_verification()
        bundle["admission_quorum"] = make_quorum(authority, required_seats=2)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn(
            "R1 change admission_quorum accepted 1 principals for 2 required seats",
            errors,
        )

    def test_r1_admission_quorum_digest_mismatch_is_rejected(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        bundle["verification"] = make_verification()
        bundle["admission_quorum"] = make_quorum(authority)
        permit = make_permit(bundle)
        permit["authority_set_hash"] = authority
        permit["admission_quorum_digest"] = "sha256:" + "0" * 64
        errors = verify_documents(bundle, permit, now=NOW)
        self.assertIn("bundle admission_quorum digest does not match permit", errors)


class LiveBindingTests(unittest.TestCase):
    """A signed permit must still match the anchors at consumption time."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.gates = self.root / "gates.lock"
        self.gates.write_text(
            "schema: change-harness/gates-lock/v0.1\nepoch: 1\n",
            encoding="utf-8",
        )
        self.revocations = self.root / "revocations.json"
        self.revocations.write_text(
            json.dumps(
                {"schema": "change-harness/revocations/v0.1", "revoked": []}
            ),
            encoding="utf-8",
        )
        self.bindings = load_live_bindings(self.gates, self.revocations)
        self.bundle = make_bundle()
        self.permit = make_permit(self.bundle)
        # Simulate permit_issue.py copying the live anchors into the permit.
        for field in ("epoch", "revocation_digest", "gate_digest"):
            self.permit[field] = self.bindings[field]

    def binding_errors(self, bindings: dict | None = None) -> list[str]:
        errors = verify_documents(
            self.bundle,
            self.permit,
            now=NOW,
            live_bindings=bindings if bindings is not None else self.bindings,
        )
        return [e for e in errors if "live " in e or "trust anchor" in e]

    def test_current_permit_matches_live_anchors(self) -> None:
        self.assertEqual(self.binding_errors(), [])

    def test_revoking_a_key_rejects_an_already_signed_permit(self) -> None:
        doc = json.loads(self.revocations.read_text(encoding="utf-8"))
        doc["revoked"].append(
            {
                "key_id": "compromised-key",
                "reason": "key compromise",
                "revoked_at": "2026-11-26T00:00:00Z",
            }
        )
        self.revocations.write_text(json.dumps(doc), encoding="utf-8")
        stale = load_live_bindings(self.gates, self.revocations)
        self.assertIn(
            "permit revocation_digest does not match the live trust anchor",
            self.binding_errors(stale),
        )

    def test_advancing_epoch_rejects_an_already_signed_permit(self) -> None:
        self.gates.write_text(
            "schema: change-harness/gates-lock/v0.1\nepoch: 2\n",
            encoding="utf-8",
        )
        stale = load_live_bindings(self.gates, self.revocations)
        self.assertIn(
            "permit epoch does not match the live trust anchor",
            self.binding_errors(stale),
        )

    def test_revoked_root_key_rejects_the_permit(self) -> None:
        self.permit["root_key_id"] = "compromised-root"
        bindings = dict(self.bindings)
        bindings["revoked_key_ids"] = ("compromised-root",)
        self.assertIn(
            "permit root_key_id is revoked",
            live_binding_errors(self.permit, bindings),
        )

    def test_epoch_floor_rejects_a_rolled_back_permit(self) -> None:
        errors = verify_documents(
            self.bundle,
            self.permit,
            now=NOW,
            live_bindings=self.bindings,
            epoch_floor=2,
        )
        self.assertTrue(
            any("below the ledger floor" in error for error in errors), errors
        )

    def test_changing_gate_scripts_rejects_an_already_signed_permit(self) -> None:
        self.gates.write_text(
            self.gates.read_text(encoding="utf-8") + "# gate scripts changed\n",
            encoding="utf-8",
        )
        stale = load_live_bindings(self.gates, self.revocations)
        self.assertIn(
            "permit gate_digest does not match the live trust anchor",
            self.binding_errors(stale),
        )

    def test_missing_live_anchor_value_is_rejected(self) -> None:
        incomplete = dict(self.bindings)
        del incomplete["epoch"]
        self.assertIn("live epoch is unavailable", self.binding_errors(incomplete))

    def test_non_object_bindings_are_rejected(self) -> None:
        self.assertEqual(
            live_binding_errors(self.permit, "not-a-dict"),
            ["live trust bindings are not an object"],
        )

    def test_no_bindings_keeps_legacy_verification_behavior(self) -> None:
        self.assertEqual(live_binding_errors(self.permit, None), [])
        errors = verify_documents(self.bundle, self.permit, now=NOW)
        self.assertFalse([e for e in errors if "trust anchor" in e])

    def test_missing_anchor_files_fail_closed(self) -> None:
        self.revocations.unlink()
        with self.assertRaisesRegex(ValueError, "revocation list is missing"):
            load_live_bindings(self.gates, self.revocations)
        self.gates.unlink()
        with self.assertRaisesRegex(ValueError, "gates lock is missing"):
            load_live_bindings(self.gates, self.revocations)

    def test_malformed_gates_lock_fails_closed(self) -> None:
        self.gates.write_text("no epoch here\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "has no epoch"):
            load_live_bindings(self.gates, self.revocations)


class LightweightBindingTests(unittest.TestCase):
    """The signed lightweight policy is the single anchor on a consumer tree."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.policy = self.root / "lightweight-policy.json"
        self.policy.write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1",
                        "epoch": 1}),
            encoding="utf-8",
        )
        self.bindings = load_live_bindings_lightweight(self.policy)
        self.bundle = make_bundle()
        # The lightweight canary is a documentation-only R0 change.
        self.bundle["policy"]["risk_class"] = "R0"
        # On a consumer tree the OIDC subject is the thin workflow_run caller,
        # not the factory's standalone verdict.yml.
        self.bundle["ci_oidc"]["workflow_ref"] = (
            "Agentic-Harness-Stack/change-harness/"
            ".github/workflows/change-harness-verdict.yml@refs/heads/main"
        )
        self.permit = make_permit(self.bundle)
        self.permit["risk_class"] = "R0"
        for field in ("epoch", "revocation_digest", "gate_digest"):
            self.permit[field] = self.bindings[field]

    def test_current_policy_matches(self) -> None:
        errors = verify_documents(
            self.bundle, self.permit, now=NOW,
            live_bindings=self.bindings,
            expected_workflow_path=".github/workflows/change-harness-verdict.yml",
        )
        self.assertEqual(errors, [])

    def test_empty_revocation_digest_is_the_known_constant(self) -> None:
        self.assertEqual(self.bindings["revocation_digest"],
                         digest({"revoked": []}))

    def test_re_signing_the_policy_rejects_the_permit(self) -> None:
        self.policy.write_text(
            self.policy.read_text(encoding="utf-8").replace(
                '"epoch": 1', '"epoch": 1, "note": "rotated"'),
            encoding="utf-8",
        )
        rotated = load_live_bindings_lightweight(self.policy)
        errors = verify_documents(
            self.bundle, self.permit, now=NOW, live_bindings=rotated,
            expected_workflow_path=".github/workflows/change-harness-verdict.yml",
        )
        self.assertIn(
            "permit gate_digest does not match the live trust anchor", errors)

    def test_advancing_epoch_rejects_the_permit(self) -> None:
        self.policy.write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1",
                        "epoch": 2}),
            encoding="utf-8",
        )
        stale = load_live_bindings_lightweight(self.policy)
        errors = verify_documents(
            self.bundle, self.permit, now=NOW, live_bindings=stale,
            expected_workflow_path=".github/workflows/change-harness-verdict.yml",
        )
        self.assertIn(
            "permit epoch does not match the live trust anchor", errors)

    def test_missing_policy_fails_closed(self) -> None:
        self.policy.unlink()
        with self.assertRaisesRegex(ValueError, "policy is missing"):
            load_live_bindings_lightweight(self.policy)

    def test_malformed_policy_fails_closed(self) -> None:
        self.policy.write_text("not json", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unreadable"):
            load_live_bindings_lightweight(self.policy)

    def test_policy_without_epoch_fails_closed(self) -> None:
        self.policy.write_text(
            json.dumps({"schema": "change-harness/lightweight-policy/v0.1"}),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(TypeError, "no valid epoch"):
            load_live_bindings_lightweight(self.policy)


if __name__ == "__main__":
    unittest.main()
