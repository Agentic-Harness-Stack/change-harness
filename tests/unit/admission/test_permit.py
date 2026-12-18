from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import json
import sys
import unittest
import uuid
from datetime import UTC, datetime

from change_harness.verification.permit import build_permit
from change_harness.verification.verify import digest
# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs. See #317 for the layering change that would
# remove it entirely.
sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_admission, make_bundle  # noqa: E402

NOW = datetime(2026, 11, 22, tzinfo=UTC)


class PermitTests(unittest.TestCase):
    def test_build_from_bundle(self) -> None:
        bundle = make_bundle()
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["repo"], bundle["repo"])
        self.assertEqual(permit["head_sha"], bundle["subject"]["head_sha"])
        self.assertEqual(permit["result_tree_sha"], bundle["subject"]["tree_sha"])
        self.assertEqual(permit["evidence_bundle_digest"], digest(bundle))
        self.assertEqual(permit["policy_digest"], bundle["policy"]["bundle_digest"])
        self.assertEqual(permit["expires_at"], "2026-11-22T00:10:00Z")
        self.assertEqual(permit["signatures"], [])
        self.assertIn("gh-readonly-queue/main/pr-1", permit["merge_group_ref"])

    def test_v02_candidate_tree_is_explicit_and_bound(self) -> None:
        bundle = make_bundle()
        head_tree = bundle["subject"]["tree_sha"]
        candidate = "d" * 40
        permit = build_permit(
            bundle,
            now=NOW,
            candidate_tree_sha=candidate,
            require_candidate_tree=True,
        )
        self.assertEqual(permit["schema"], "change-harness/merge-permit/v0.2")
        self.assertEqual(permit["head_tree_sha"], head_tree)
        self.assertEqual(permit["candidate_tree_sha"], candidate)
        self.assertEqual(permit["result_tree_sha"], candidate)
        self.assertNotEqual(permit["result_tree_sha"], permit["head_tree_sha"])

    def test_v02_candidate_tree_is_required_when_requested(self) -> None:
        with self.assertRaisesRegex(ValueError, "candidate_tree_sha is required"):
            build_permit(
                make_bundle(), now=NOW, require_candidate_tree=True
            )

    def test_v02_candidate_tree_must_be_a_tree_sha(self) -> None:
        with self.assertRaisesRegex(ValueError, "candidate_tree_sha must be"):
            build_permit(
                make_bundle(),
                now=NOW,
                candidate_tree_sha="sha256:" + "a" * 64,
                require_candidate_tree=True,
            )

    def test_v01_legacy_keeps_the_head_tree_binding(self) -> None:
        permit = build_permit(make_bundle(), now=NOW)
        self.assertEqual(permit["schema"], "change-harness/merge-permit/v0.1")
        self.assertNotIn("candidate_tree_sha", permit)
        self.assertEqual(
            permit["result_tree_sha"], permit["head_tree_sha"]
        )

    def test_ci_oidc_matches_permit_schema(self) -> None:
        schema = json.loads((repo_root() / "spec" / "admission" / "schemas" / "merge-permit.schema.json").read_text(encoding="utf-8"))
        allowed = set(schema["properties"]["ci_oidc"]["properties"])
        permit = build_permit(make_bundle(), now=NOW)
        self.assertLessEqual(set(permit["ci_oidc"]), allowed)

    def test_admission_fields_match_permit_schema(self) -> None:
        schema = json.loads((repo_root() / "spec" / "admission" / "schemas" / "merge-permit.schema.json").read_text(encoding="utf-8"))
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        permit = build_permit(bundle, now=NOW)
        self.assertLessEqual(set(permit), set(schema["properties"]))
        self.assertIn("admission_digest", permit)
        self.assertIn("admission_ok", permit)

    def test_permit_risk_class_is_bound_for_candidate_gate(self) -> None:
        for risk in ("R0", "R1"):
            with self.subTest(risk=risk):
                bundle = make_bundle()
                bundle["policy"]["risk_class"] = risk
                permit = build_permit(bundle, now=NOW)
                self.assertEqual(permit["risk_class"], risk)

    def test_root_key_id_is_copied_and_typed(self) -> None:
        # Explicit null when no root was involved. This is a statement, not an
        # absence: a permit that needs a root and carries null must be refused
        # downstream, so "field missing" and "no root" have to be different.
        permit = build_permit(make_bundle(), now=NOW)
        self.assertIn("root_key_id", permit)
        self.assertIsNone(permit["root_key_id"])

        bundle = make_bundle()
        bundle["root_key_id"] = "zeren-root-2026-12"
        bound = build_permit(bundle, now=NOW)
        self.assertEqual(bound["root_key_id"], "zeren-root-2026-12")

        bad = make_bundle()
        bad["root_key_id"] = 12345
        with self.assertRaises(ValueError):
            build_permit(bad, now=NOW)

    def test_verification_binding(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["verification_digest"], bundle["verification"]["report_digest"])
        self.assertEqual(permit["artifact_digest"], bundle["verification"]["artifact_digest"])

    def test_admission_binding_records_digest_and_ok(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=authority
        )
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["admission_digest"], digest(bundle["admission"]))
        self.assertIs(permit["admission_ok"], True)
        self.assertEqual(permit["authority_set_hash"], authority)

    def test_r1_shadow_admission_is_not_recorded_ok(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission(ok=True, risk="R1", authority="")
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["admission_digest"], digest(bundle["admission"]))
        self.assertIs(permit["admission_ok"], False)

    def test_r1_shadow_admission_without_verification_is_not_ok(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority="sha256:" + "a" * 64
        )
        bundle["admission"]["verification_passed"] = False
        permit = build_permit(bundle, now=NOW)
        self.assertIs(permit["admission_ok"], False)

    def test_r1_legacy_placeholder_is_not_recorded_ok(self) -> None:
        placeholder = digest({"seats": ["author", "reviewer", "verifier"]})
        bundle = make_bundle()
        bundle["admission"] = make_admission(
            ok=True, risk="R1", authority=placeholder
        )
        permit = build_permit(bundle, now=NOW)
        self.assertIs(permit["admission_ok"], False)

    def test_r0_shadow_admission_stays_ok(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        bundle["admission"] = make_admission(ok=True, risk="R0", authority="")
        permit = build_permit(bundle, now=NOW)
        self.assertIs(permit["admission_ok"], True)

    def test_admission_binding_records_failed_shadow(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission(ok=False)
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["admission_digest"], digest(bundle["admission"]))
        self.assertIs(permit["admission_ok"], False)

    def test_admission_empty_authority_keeps_legacy_default(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        self.assertEqual(bundle["admission"]["authority_set_hash"], "")
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(
            permit["authority_set_hash"],
            digest({"seats": ["author", "reviewer", "verifier"]}),
        )

    def test_admission_authority_hash_propagates_to_permit(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["risk"] = "R1"
        bundle["admission"]["authority_set_hash"] = authority
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["authority_set_hash"], authority)

    def test_matching_explicit_authority_for_admission_is_accepted(self) -> None:
        authority = "sha256:" + "a" * 64
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = authority
        permit = build_permit(bundle, now=NOW, authority_set_hash=authority)
        self.assertEqual(permit["authority_set_hash"], authority)

    def test_admission_authority_mismatch_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = "sha256:" + "a" * 64
        with self.assertRaises(ValueError):
            build_permit(bundle, now=NOW, authority_set_hash="sha256:" + "b" * 64)

    def test_malformed_admission_authority_is_rejected(self) -> None:
        invalid = (
            "sha256:" + "a" * 63,
            "sha256:" + "A" * 64,
            "a" * 64,
            "sha256:zz",
            "md5:" + "a" * 64,
            123,
        )
        for value in invalid:
            with self.subTest(value=value):
                bundle = make_bundle()
                bundle["admission"] = make_admission()
                bundle["admission"]["authority_set_hash"] = value
                with self.assertRaises(ValueError):
                    build_permit(bundle, now=NOW)

    def test_no_admission_keeps_legacy_permit_shape(self) -> None:
        permit = build_permit(make_bundle(), now=NOW)
        self.assertNotIn("admission_digest", permit)
        self.assertNotIn("admission_ok", permit)

    def test_custom_ttl_and_ref(self) -> None:
        permit = build_permit(make_bundle(), now=NOW, ttl_seconds=30, merge_group_ref="refs/heads/queue/x")
        self.assertEqual(permit["expires_at"], "2026-11-22T00:00:30Z")
        self.assertEqual(permit["merge_group_ref"], "refs/heads/queue/x")

    def test_ttl_ceiling_rejects_out_of_range_values(self) -> None:
        bundle = make_bundle()
        for ttl in (0, -1, 601, 86400, 999999999):
            with self.subTest(ttl=ttl):
                with self.assertRaisesRegex(ValueError, "ttl_seconds must be in"):
                    build_permit(bundle, now=NOW, ttl_seconds=ttl)

    def test_ttl_rejects_non_integer_and_bool(self) -> None:
        bundle = make_bundle()
        for ttl in (True, 1.5, "600", None):
            with self.subTest(ttl=ttl):
                with self.assertRaisesRegex(ValueError, "ttl_seconds must be an int"):
                    build_permit(bundle, now=NOW, ttl_seconds=ttl)

    def test_ttl_ceiling_is_configurable_from_trust_policy(self) -> None:
        permit = build_permit(make_bundle(), now=NOW, ttl_seconds=300, max_ttl_seconds=300)
        self.assertEqual(permit["expires_at"], "2026-11-22T00:05:00Z")
        with self.assertRaises(ValueError):
            build_permit(make_bundle(), now=NOW, ttl_seconds=301, max_ttl_seconds=300)
        with self.assertRaisesRegex(ValueError, "max_ttl_seconds must be a positive int"):
            build_permit(make_bundle(), now=NOW, max_ttl_seconds=0)

    def test_default_ttl_ceiling_is_bound_to_ten_minutes(self) -> None:
        with self.assertRaises(ValueError):
            build_permit(make_bundle(), now=NOW, ttl_seconds=601)

    def test_optional_values_propagate(self) -> None:
        authority = "sha256:" + "a" * 64
        verification = "sha256:" + "b" * 64
        artifact = "sha256:" + "c" * 64
        revocation = "sha256:" + "d" * 64
        gate = "sha256:" + "e" * 64
        permit = build_permit(
            make_bundle(),
            now=NOW,
            authority_set_hash=authority,
            verification_digest=verification,
            artifact_digest=artifact,
            epoch=4,
            revocation_digest=revocation,
            ledger_seq=9,
            gate_digest=gate,
            app_id=11,
            installation_id=22,
            check_run_id=33,
        )
        self.assertEqual(permit["authority_set_hash"], authority)
        self.assertEqual(permit["verification_digest"], verification)
        self.assertEqual(permit["artifact_digest"], artifact)
        self.assertEqual(permit["epoch"], 4)
        self.assertEqual(permit["revocation_digest"], revocation)
        self.assertEqual(permit["ledger_seq"], 9)
        self.assertEqual(permit["gate_digest"], gate)
        self.assertEqual(permit["app_id"], 11)
        self.assertEqual(permit["installation_id"], 22)
        self.assertEqual(permit["check_run_id"], 33)

    def test_defaults_preserved_without_optional_values(self) -> None:
        permit = build_permit(make_bundle(), now=NOW)
        self.assertEqual(
            permit["authority_set_hash"],
            digest({"seats": ["author", "reviewer", "verifier"]}),
        )
        self.assertEqual(permit["epoch"], 1)
        self.assertEqual(permit["revocation_digest"], digest({"revoked": []}))
        self.assertEqual(permit["ledger_seq"], 1)
        self.assertEqual(
            permit["gate_digest"],
            digest({"gate": "change-harness", "version": "0.3.2"}),
        )
        self.assertEqual(permit["verification_digest"], "")
        self.assertEqual(permit["artifact_digest"], "")

    def test_audit_required_rejects_missing_app_fields(self) -> None:
        with self.assertRaises(ValueError):
            build_permit(make_bundle(), now=NOW, audit_required=True)

    def test_audit_fields_are_recorded_when_required(self) -> None:
        gate = "sha256:" + "f" * 64
        permit = build_permit(
            make_bundle(),
            now=NOW,
            audit_required=True,
            app_id=101,
            installation_id=202,
            epoch=7,
            gate_digest=gate,
        )
        self.assertEqual(permit["app_id"], 101)
        self.assertEqual(permit["installation_id"], 202)
        self.assertEqual(permit["epoch"], 7)
        self.assertEqual(permit["gate_digest"], gate)

    def test_r0_does_not_require_audit_fields(self) -> None:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        permit = build_permit(bundle, now=NOW, audit_required=True)
        self.assertEqual(permit["app_id"], 0)
        self.assertEqual(permit["installation_id"], 0)

    def test_invalid_authority_set_hash_is_rejected(self) -> None:
        invalid = (
            "",
            "sha256:" + "a" * 63,
            "sha256:" + "A" * 64,
            "a" * 64,
            "sha256:zz",
            "md5:" + "a" * 64,
        )
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    build_permit(make_bundle(), now=NOW, authority_set_hash=value)

    def test_invalid_epoch_and_ledger_seq_are_rejected(self) -> None:
        cases = (
            {"epoch": -1},
            {"epoch": True},
            {"epoch": "1"},
            {"epoch": 1.5},
            {"ledger_seq": -1},
            {"ledger_seq": True},
            {"ledger_seq": "1"},
            {"ledger_seq": 1.5},
        )
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    build_permit(make_bundle(), now=NOW, **kwargs)

    def test_verification_mismatch_with_bundle_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        with self.assertRaises(ValueError):
            build_permit(bundle, now=NOW, verification_digest="sha256:" + "9" * 64)
        with self.assertRaises(ValueError):
            build_permit(bundle, now=NOW, artifact_digest="sha256:" + "9" * 64)

    def test_matching_verification_values_are_accepted(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "cadence": "verify",
            "risk": "R1",
            "passed": True,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        permit = build_permit(
            bundle,
            now=NOW,
            verification_digest="sha256:" + "7" * 64,
            artifact_digest="sha256:" + "8" * 64,
        )
        self.assertEqual(permit["verification_digest"], "sha256:" + "7" * 64)
        self.assertEqual(permit["artifact_digest"], "sha256:" + "8" * 64)

    def test_admission_quorum_digest_is_bound(self) -> None:
        quorum = {
            "verdict_digest": "sha256:" + "b" * 64,
            "authority_set_hash": "sha256:" + "a" * 64,
            "attestation_set_digest": "sha256:" + "c" * 64,
            "registry_digest": "sha256:" + "d" * 64,
            "accepted_principals": ["agent:alpha"],
            "required_seats": 1,
        }
        bundle = make_bundle()
        bundle["admission_quorum"] = quorum
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["admission_quorum_digest"], digest(quorum))

    def test_malformed_admission_quorum_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["admission_quorum"] = "not-an-object"
        with self.assertRaises(ValueError):
            build_permit(bundle, now=NOW)


    def test_permit_identity_and_wire_fields_are_exact(self) -> None:
        bundle = make_bundle()
        bundle["test_set_digest"] = "sha256:" + "e" * 64
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(permit["phase"], "consumption")
        self.assertEqual(permit["issued_at"], "2026-11-22T00:00:00Z")
        self.assertEqual(permit["test_set_digest"], "sha256:" + "e" * 64)
        self.assertEqual(permit["check_run_id"], 0)
        self.assertEqual(len(permit["nonce"]), 32)
        self.assertEqual(len(permit["consumption_slot"]), 32)
        uuid.UUID(permit["permit_id"])
        default = build_permit(make_bundle(), now=NOW)
        self.assertEqual(default["test_set_digest"], "")

    def test_audit_missing_fields_message_and_exact_identity_errors(self) -> None:
        with self.assertRaisesRegex(
            ValueError,
            r"^non-R0 permits require explicit app_id, installation_id, gate_digest, epoch$",
        ):
            build_permit(make_bundle(), now=NOW, audit_required=True)
        with self.assertRaisesRegex(ValueError, r"^app_id must be a non-negative integer$"):
            build_permit(make_bundle(), now=NOW, app_id=-1)
        with self.assertRaisesRegex(
            ValueError, r"^installation_id must be a non-negative integer$"
        ):
            build_permit(make_bundle(), now=NOW, installation_id=-1)
        with self.assertRaisesRegex(ValueError, r"^epoch must be a non-negative integer$"):
            build_permit(make_bundle(), now=NOW, epoch=-1)
        with self.assertRaisesRegex(
            ValueError, r"^ledger_seq must be a non-negative integer$"
        ):
            build_permit(make_bundle(), now=NOW, ledger_seq=-1)

    def test_zero_audit_epoch_and_ledger_values_are_accepted(self) -> None:
        permit = build_permit(
            make_bundle(),
            now=NOW,
            app_id=0,
            installation_id=0,
            epoch=0,
            ledger_seq=0,
            audit_required=True,
            gate_digest="sha256:" + "f" * 64,
        )
        self.assertEqual(permit["app_id"], 0)
        self.assertEqual(permit["installation_id"], 0)
        self.assertEqual(permit["epoch"], 0)
        self.assertEqual(permit["ledger_seq"], 0)

    def test_ttl_boundaries_and_max_type_validation(self) -> None:
        permit = build_permit(make_bundle(), now=NOW, ttl_seconds=1, max_ttl_seconds=1)
        self.assertEqual(permit["expires_at"], "2026-11-22T00:00:01Z")
        for max_ttl in (True, "600", 1.5, None):
            with self.subTest(max_ttl=max_ttl):
                with self.assertRaisesRegex(
                    ValueError, r"^max_ttl_seconds must be a positive int$"
                ):
                    build_permit(make_bundle(), now=NOW, max_ttl_seconds=max_ttl)
        with self.assertRaisesRegex(ValueError, r"^ttl_seconds must be an int$"):
            build_permit(make_bundle(), now=NOW, ttl_seconds=True)

    def test_validation_error_messages_are_specific(self) -> None:
        bundle = make_bundle()
        bundle["root_key_id"] = 123
        with self.assertRaisesRegex(
            ValueError, r"^root_key_id must be a string or None$"
        ):
            build_permit(bundle, now=NOW)
        with self.assertRaisesRegex(
            ValueError, r"^candidate_tree_sha is required for this permit$"
        ):
            build_permit(make_bundle(), now=NOW, require_candidate_tree=True)
        with self.assertRaisesRegex(
            ValueError, r"^candidate_tree_sha must be 40 lowercase hex characters$"
        ):
            build_permit(
                make_bundle(),
                now=NOW,
                candidate_tree_sha="sha256:" + "a" * 64,
            )
        with self.assertRaisesRegex(
            ValueError, r"^authority_set_hash must be sha256:<64 lowercase hex>$"
        ):
            build_permit(make_bundle(), now=NOW, authority_set_hash="bad")

    def test_admission_authority_defaults_and_error_messages(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"].pop("authority_set_hash")
        permit = build_permit(bundle, now=NOW)
        self.assertEqual(
            permit["authority_set_hash"],
            digest({"seats": ["author", "reviewer", "verifier"]}),
        )
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = 123
        with self.assertRaisesRegex(
            ValueError, r"^bundle admission authority_set_hash must be a string$"
        ):
            build_permit(bundle, now=NOW)
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = "bad"
        with self.assertRaisesRegex(
            ValueError, r"^bundle admission authority_set_hash must be sha256:<64 lowercase hex>$"
        ):
            build_permit(bundle, now=NOW)

    def test_authority_mismatch_and_invalid_authority_messages(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = "sha256:" + "a" * 64
        with self.assertRaisesRegex(
            ValueError,
            r"^authority_set_hash does not match bundle admission authority_set_hash$",
        ):
            build_permit(bundle, now=NOW, authority_set_hash="sha256:" + "b" * 64)
        with self.assertRaisesRegex(
            ValueError, r"^authority_set_hash must be sha256:<64 lowercase hex>$"
        ):
            build_permit(make_bundle(), now=NOW, authority_set_hash="sha256:" + "A" * 64)

    def test_digest_mismatch_messages_and_r0_bypass(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "artifact_digest": "sha256:" + "8" * 64,
        }
        with self.assertRaisesRegex(
            ValueError,
            r"^verification_digest does not match bundle verification verification_digest$",
        ):
            build_permit(bundle, now=NOW, verification_digest="sha256:" + "9" * 64)
        with self.assertRaisesRegex(
            ValueError,
            r"^artifact_digest does not match bundle verification artifact_digest$",
        ):
            build_permit(bundle, now=NOW, artifact_digest="sha256:" + "9" * 64)

        r0 = make_bundle()
        r0["policy"]["risk_class"] = "R0"
        r0["verification"] = {"report_digest": "not-a-digest", "artifact_digest": "not-a-digest"}
        permit = build_permit(r0, now=NOW)
        self.assertEqual(permit["verification_digest"], "not-a-digest")
        self.assertEqual(permit["artifact_digest"], "not-a-digest")
        r1 = make_bundle()
        r1["policy"]["risk_class"] = "R1"
        r1["verification"] = r0["verification"]
        with self.assertRaisesRegex(
            ValueError, r"^verification_digest must be sha256:<64 lowercase hex>$"
        ):
            build_permit(r1, now=NOW)

    def test_bundle_section_errors_are_specific(self) -> None:
        for key, message in (
            ("verification", r"^bundle verification must be an object$"),
            ("admission", r"^bundle admission must be an object$"),
            ("admission_quorum", r"^bundle admission_quorum must be an object$"),
        ):
            with self.subTest(key=key):
                bundle = make_bundle()
                bundle[key] = "not-an-object"
                with self.assertRaisesRegex(ValueError, message):
                    build_permit(bundle, now=NOW)



    def test_provided_authority_is_validated_when_admission_has_one(self) -> None:
        bundle = make_bundle()
        bundle["admission"] = make_admission()
        bundle["admission"]["authority_set_hash"] = "sha256:" + "a" * 64
        with self.assertRaisesRegex(
            ValueError, r"^authority_set_hash must be sha256:<64 lowercase hex>$"
        ):
            build_permit(bundle, now=NOW, authority_set_hash="bad")

    def test_invalid_artifact_digest_is_named_on_r1(self) -> None:
        bundle = make_bundle()
        bundle["verification"] = {
            "report_digest": "sha256:" + "7" * 64,
            "artifact_digest": "not-a-digest",
        }
        with self.assertRaisesRegex(
            ValueError, r"^artifact_digest must be sha256:<64 lowercase hex>$"
        ):
            build_permit(bundle, now=NOW)

    def test_default_now_emits_utc_zulu_timestamps(self) -> None:
        permit = build_permit(make_bundle())
        self.assertTrue(permit["issued_at"].endswith("Z"))
        self.assertTrue(permit["expires_at"].endswith("Z"))
        self.assertEqual(permit["issued_at"].count("+00:00"), 0)
        datetime.fromisoformat(permit["issued_at"])
        datetime.fromisoformat(permit["expires_at"])
    def test_decision_receipt_digest_is_bound_when_supplied(self) -> None:
        digest_value = "sha256:" + "9" * 64
        permit = build_permit(make_bundle(), now=NOW, decision_receipt_digest=digest_value)
        self.assertEqual(permit["decision_receipt_digest"], digest_value)
        with self.assertRaises(ValueError):
            build_permit(make_bundle(), now=NOW, decision_receipt_digest="sha256:bad")

    def test_decision_receipt_is_required_when_requested(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            build_permit(make_bundle(), now=NOW, require_decision_receipt=True)
        self.assertIn("decision_receipt_digest is required", str(ctx.exception))
        permit = build_permit(
            make_bundle(),
            now=NOW,
            decision_receipt_digest="sha256:" + "9" * 64,
            require_decision_receipt=True,
        )
        self.assertIn("decision_receipt_digest", permit)


    def test_decision_receipt_digest_binding(self) -> None:
        digest = "sha256:" + "7" * 64
        permit = build_permit(make_bundle(), now=NOW, decision_receipt_digest=digest)
        self.assertEqual(permit["decision_receipt_digest"], digest)
        self.assertNotIn(
            "decision_receipt_digest",
            build_permit(make_bundle(), now=NOW),
        )
        with self.assertRaisesRegex(
            ValueError, r"^decision_receipt_digest is required for this permit$"
        ):
            build_permit(make_bundle(), now=NOW, require_decision_receipt=True)
        with self.assertRaisesRegex(
            ValueError, r"^decision_receipt_digest must be sha256:<64 lowercase hex>$"
        ):
            build_permit(make_bundle(), now=NOW, decision_receipt_digest="bad")


if __name__ == "__main__":
    unittest.main()