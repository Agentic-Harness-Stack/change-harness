"""A receipt verifier that passes a bad receipt is worse than no verifier.

Each test below takes a receipt that is valid, changes exactly one thing, and
requires the change to be caught. A test that only ever feeds good input cannot
distinguish this module from one that returns no errors at all, so every rule has a
matching negative case.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.verification import receipt as receipt_module

A = "a" * 40
B = "b" * 40
C = "c" * 40


def valid_receipt(**overrides: object) -> dict:
    base = {
        "schema": "change-harness/receipt/v0.1",
        "receipt_id": "rcpt_1",
        "permit_id": "permit_1",
        "repo": "Agentic-Harness-Stack/change-harness",
        "change_id": "chg_1",
        "base_sha": A,
        "head_sha": B,
        "landed_tree_sha": C,
        "state": "MERGED",
        "previous_receipt": None,
        "signatures": [],
        "permit_bundle_digest": "sha256:" + "d" * 64,
        "recorded_at": "2026-11-30T00:00:00Z",
    }
    base.update(overrides)
    return base


class ShapeTests(unittest.TestCase):
    def test_a_valid_receipt_has_no_errors(self) -> None:
        self.assertEqual(receipt_module.shape_errors(valid_receipt()), [])

    def test_each_required_field_is_enforced(self) -> None:
        for field in receipt_module.REQUIRED_FIELDS:
            with self.subTest(field=field):
                broken = valid_receipt()
                del broken[field]
                errors = receipt_module.shape_errors(broken)
                self.assertTrue(
                    any(field in err for err in errors),
                    f"removing {field} was not reported: {errors}",
                )

    def test_an_unexpected_field_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(approved_by="an agent"))
        self.assertTrue(any("approved_by" in err for err in errors), errors)

    def test_the_schema_id_must_match(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(schema="other/v9"))
        self.assertTrue(any("schema must be" in err for err in errors), errors)

    def test_a_short_tree_sha_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(landed_tree_sha="abc"))
        self.assertTrue(any("landed_tree_sha" in err for err in errors), errors)

    def test_an_uppercase_sha_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(head_sha=C.upper()))
        self.assertTrue(any("head_sha" in err for err in errors), errors)

    def test_an_unknown_state_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(state="APPROVED"))
        self.assertTrue(any("state must be" in err for err in errors), errors)

    def test_every_declared_state_is_accepted(self) -> None:
        for state in receipt_module.RECEIPT_STATES:
            with self.subTest(state=state):
                self.assertEqual(receipt_module.shape_errors(valid_receipt(state=state)), [])

    def test_repo_must_name_an_owner(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(repo="change-harness"))
        self.assertTrue(any("owner/name" in err for err in errors), errors)

    def test_a_receipt_with_no_embedded_signature_is_valid(self) -> None:
        # C: the detached bundle is the only trust input, so an empty array is the
        # correct shape rather than a weaker receipt.
        self.assertEqual(receipt_module.shape_errors(valid_receipt(signatures=[])), [])

    def test_an_embedded_signature_is_rejected(self) -> None:
        # The old positive case. An in-band signature (alg=none being the extreme)
        # must never be read as verification, so carrying one is a failure.
        errors = receipt_module.shape_errors(
            valid_receipt(signatures=[{"key_id": "root", "alg": "ed25519", "sig": "c2ln"}])
        )
        self.assertTrue(any("must be empty" in err for err in errors), errors)

    def test_a_receipt_without_a_permit_bundle_digest_is_rejected(self) -> None:
        broken = valid_receipt()
        del broken["permit_bundle_digest"]
        errors = receipt_module.shape_errors(broken)
        self.assertTrue(any("permit_bundle_digest" in err for err in errors), errors)

    def test_a_malformed_permit_bundle_digest_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(permit_bundle_digest="sha256:abc"))
        self.assertTrue(any("permit_bundle_digest" in err for err in errors), errors)

    def test_a_malformed_signed_payload_digest_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(signed_payload_digest="not-a-digest"))
        self.assertTrue(any("signed_payload_digest" in err for err in errors), errors)


class ChainTests(unittest.TestCase):
    def test_a_single_root_receipt_is_a_valid_chain(self) -> None:
        self.assertEqual(receipt_module.chain_errors([valid_receipt()]), [])

    def test_a_linked_pair_is_accepted(self) -> None:
        first = valid_receipt(receipt_id="rcpt_1")
        second = valid_receipt(receipt_id="rcpt_2", previous_receipt="rcpt_1")
        self.assertEqual(receipt_module.chain_errors([first, second]), [])

    def test_a_broken_link_is_rejected(self) -> None:
        first = valid_receipt(receipt_id="rcpt_1")
        second = valid_receipt(receipt_id="rcpt_2", previous_receipt="rcpt_elsewhere")
        errors = receipt_module.chain_errors([first, second])
        self.assertTrue(any("previous_receipt" in err for err in errors), errors)

    def test_a_first_receipt_that_claims_a_predecessor_is_rejected(self) -> None:
        errors = receipt_module.chain_errors(
            [valid_receipt(previous_receipt="rcpt_0")]
        )
        self.assertTrue(any("first receipt" in err for err in errors), errors)

    def test_a_duplicated_receipt_id_is_rejected(self) -> None:
        first = valid_receipt(receipt_id="rcpt_1")
        second = valid_receipt(receipt_id="rcpt_1", previous_receipt="rcpt_1")
        errors = receipt_module.chain_errors([first, second])
        self.assertTrue(any("more than once" in err for err in errors), errors)

    def test_a_missing_link_is_rejected_not_tolerated(self) -> None:
        first = valid_receipt(receipt_id="rcpt_1")
        second = valid_receipt(receipt_id="rcpt_2", previous_receipt=None)
        errors = receipt_module.chain_errors([first, second])
        self.assertTrue(any("previous_receipt" in err for err in errors), errors)


class LoadingTests(unittest.TestCase):
    def test_a_readable_receipt_loads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            path.write_text(json.dumps(valid_receipt()), encoding="utf-8")
            loaded, errors = receipt_module.load_receipt(path)
        self.assertEqual(errors, [])
        self.assertEqual(receipt_module.shape_errors(loaded), [])

    def test_missing_file_fails_closed(self) -> None:
        loaded, errors = receipt_module.load_receipt(Path("no-such-receipt.json"))
        self.assertIsNone(loaded)
        self.assertTrue(errors)

    def test_json_that_is_not_an_object_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.json"
            path.write_text("[1, 2, 3]", encoding="utf-8")
            loaded, errors = receipt_module.load_receipt(path)
        self.assertIsNone(loaded)
        self.assertTrue(any("JSON object" in err for err in errors), errors)


def valid_permit(**overrides: object) -> dict:
    base = {
        "permit_id": "permit_1",
        "change_id": "chg_1",
        "repo": "Agentic-Harness-Stack/change-harness",
        "base_sha": A,
        "head_sha": B,
        "result_tree_sha": C,
    }
    base.update(overrides)
    return base


class BuildReceiptTests(unittest.TestCase):
    """The receipt must not assume the landed tree equals the approved one.

    That equality is the claim the product exists to check, so a builder that
    derives one from the other cannot fail - it erases the very comparison the
    landed_tree_sha field is there to record.
    """

    def test_the_landed_tree_is_required_not_inferred(self) -> None:
        with self.assertRaises(ValueError) as caught:
            receipt_module.build_receipt(valid_permit(), merge_commit_sha=C)
        self.assertIn("landed_tree_sha", str(caught.exception))

    def test_a_reported_tree_is_recorded_verbatim(self) -> None:
        built = receipt_module.build_receipt(
            valid_permit(result_tree_sha=A),
            merge_commit_sha=C,
            landed_tree_sha=B,
            permit_bundle_digest="sha256:" + "d" * 64,
        )
        self.assertEqual(built["landed_tree_sha"], B)
        self.assertNotEqual(built["landed_tree_sha"], A)

    def test_a_permit_sha_that_is_not_a_sha_is_refused(self) -> None:
        with self.assertRaises(ValueError) as caught:
            receipt_module.build_receipt(
                valid_permit(base_sha=12345), merge_commit_sha=C, landed_tree_sha=B
            )
        self.assertIn("base_sha", str(caught.exception))

    def test_a_malformed_merge_commit_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            receipt_module.build_receipt(
                valid_permit(), merge_commit_sha="nope", landed_tree_sha=B
            )

    def test_a_receipt_without_a_decidable_bundle_fails_strict(self) -> None:
        """A receipt must name the signature it relies on.

        The bundle digest comes from a cosign bundle the owner holds; an agent can
        assemble everything else but cannot produce that value. The strict default
        therefore has to refuse, because the alternative is a receipt that asserts a
        signature exists somewhere without saying which one.
        """

        with self.assertRaises(ValueError) as caught:
            receipt_module.build_receipt(
                valid_permit(), merge_commit_sha=C, landed_tree_sha=C
            )
        self.assertIn("permit_bundle_digest", str(caught.exception))

    def test_a_receipt_with_a_bundle_digest_passes_the_schema(self) -> None:
        digest = "sha256:" + "d" * 64
        built = receipt_module.build_receipt(
            valid_permit(),
            merge_commit_sha=C,
            landed_tree_sha=C,
            permit_bundle_digest=digest,
            strict=False,
        )
        self.assertEqual(receipt_module.shape_errors(built), [])

    def test_a_missing_bundle_is_reported_once(self) -> None:
        built = receipt_module.build_receipt(
            valid_permit(), merge_commit_sha=C, landed_tree_sha=C, strict=False
        )
        errors = receipt_module.shape_errors(built)
        bundle_errors = [e for e in errors if "permit_bundle_digest" in e]
        self.assertEqual(len(bundle_errors), 1, bundle_errors)

    def test_the_returned_object_has_no_private_annotation(self) -> None:
        """Attaching the reasons must not turn the receipt into a different shape."""

        built = receipt_module.build_receipt(
            valid_permit(), merge_commit_sha=C, landed_tree_sha=C, strict=False
        )
        self.assertNotIn("_shape_errors", built)


class LedgerBindingTests(unittest.TestCase):
    """A receipt is only useful if it names the permit and the ledger event."""

    def permit(self) -> dict:
        return valid_permit(
            head_tree_sha="e" * 40,
            result_tree_sha=C,
            consumption_slot="slot-1",
            policy_digest="sha256:" + "1" * 64,
        )

    def event(self, **overrides: object) -> dict:
        base = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": 2,
            "prev": "sha256:" + "2" * 64,
            "type": "MERGED",
            "state": "MERGED",
            "repo": "Agentic-Harness-Stack/change-harness",
            "pr": 7,
            "permit_id": "permit_1",
            "permit_digest": receipt_module.digest(self.permit()),
            "consumption_slot": "slot-1",
            "base_sha": A,
            "head_sha": B,
            "result_tree_sha": C,
            "merge_commit_sha": C,
            "consumed_seq": 1,
            "merge_style": "squash",
            "at": "2026-11-30T00:00:00Z",
        }
        base.update(overrides)
        return base

    def build(self, **overrides: object) -> dict:
        values = {
            "merge_commit_sha": C,
            "landed_tree_sha": C,
            "permit_bundle_digest": "sha256:" + "d" * 64,
            "ledger_event": self.event(),
            "recorded_at": "2026-11-30T00:00:00Z",
        }
        values.update(overrides)
        return receipt_module.build_receipt(self.permit(), **values)

    def test_build_records_permit_and_ledger_binding_fields(self) -> None:
        checkpoint = {
            "schema": "change-harness/ledger-checkpoint/v0.1",
            "seq": 2,
            "records_digest": "sha256:" + "3" * 64,
        }
        built = self.build(ledger_checkpoint=checkpoint)
        self.assertEqual(built["permit_digest"], receipt_module.digest(self.permit()))
        self.assertEqual(built["head_tree_sha"], "e" * 40)
        self.assertEqual(built["result_tree_sha"], C)
        self.assertEqual(built["consumption_slot"], "slot-1")
        self.assertEqual(built["pr"], 7)
        self.assertEqual(built["consumed_seq"], 1)
        self.assertEqual(built["merge_style"], "squash")
        self.assertEqual(
            built["ledger_records_digest"], checkpoint["records_digest"]
        )
        self.assertEqual(receipt_module.shape_errors(built), [])
        self.assertEqual(
            receipt_module.binding_errors(
                built,
                permit=self.permit(),
                ledger_event=self.event(),
                checkpoint=checkpoint,
            ),
            [],
        )

    def test_build_refuses_an_event_for_another_permit(self) -> None:
        with self.assertRaisesRegex(ValueError, "permit_id"):
            self.build(ledger_event=self.event(permit_id="permit-other"))

    def test_build_refuses_a_result_tree_mismatch(self) -> None:
        with self.assertRaisesRegex(ValueError, "result tree"):
            self.build(landed_tree_sha="f" * 40)

    def test_build_refuses_a_pr_mismatch(self) -> None:
        permit = self.permit()
        permit["change_id"] = "7"
        with self.assertRaisesRegex(ValueError, "change id"):
            receipt_module.build_receipt(
                permit,
                merge_commit_sha=C,
                landed_tree_sha=C,
                permit_bundle_digest="sha256:" + "d" * 64,
                ledger_event=self.event(pr=8),
            )

    def test_build_refuses_a_checkpoint_below_the_consumed_seq(self) -> None:
        with self.assertRaisesRegex(ValueError, "cover"):
            self.build(
                ledger_checkpoint={
                    "schema": "change-harness/ledger-checkpoint/v0.1",
                    "seq": 0,
                    "records_digest": "sha256:" + "3" * 64,
                }
            )

    def test_binding_errors_catch_a_changed_permit(self) -> None:
        built = self.build()
        changed = self.permit()
        changed["result_tree_sha"] = "f" * 40
        errors = receipt_module.binding_errors(built, permit=changed)
        self.assertTrue(any("permit_digest" in error for error in errors), errors)

    def test_binding_errors_catch_a_swapped_ledger_event(self) -> None:
        built = self.build()
        errors = receipt_module.binding_errors(
            built, ledger_event=self.event(result_tree_sha="f" * 40)
        )
        self.assertTrue(any("landed tree" in error for error in errors), errors)

    def test_binding_errors_catch_a_checkpoint_for_another_record_set(self) -> None:
        built = self.build(
            ledger_checkpoint={
                "schema": "change-harness/ledger-checkpoint/v0.1",
                "seq": 2,
                "records_digest": "sha256:" + "3" * 64,
            }
        )
        errors = receipt_module.binding_errors(
            built,
            checkpoint={
                "schema": "change-harness/ledger-checkpoint/v0.1",
                "seq": 2,
                "records_digest": "sha256:" + "4" * 64,
            },
        )
        self.assertTrue(
            any("ledger_records_digest" in error for error in errors), errors
        )

    def test_a_malformed_ledger_records_digest_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(
            valid_receipt(ledger_records_digest="sha256:abc")
        )
        self.assertTrue(any("ledger_records_digest" in error for error in errors))


class FixtureTests(unittest.TestCase):
    def test_checked_in_receipt_binding_fixture_verifies(self) -> None:
        fixture = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "fixtures"
                / "ledger-receipt-binding.json"
            ).read_text(encoding="utf-8")
        )
        receipt = fixture["receipt"]
        self.assertEqual(receipt_module.shape_errors(receipt), [])
        self.assertEqual(
            receipt_module.binding_errors(
                receipt,
                permit=fixture["permit"],
                ledger_event=fixture["merged_event"],
                checkpoint=fixture["checkpoint"],
            ),
            [],
        )
        self.assertEqual(
            receipt_module.build_receipt(
                fixture["permit"],
                merge_commit_sha="e" * 40,
                landed_tree_sha="d" * 40,
                recorded_at="2026-12-11T00:00:00Z",
                permit_bundle_digest="sha256:" + "f" * 64,
                ledger_event=fixture["merged_event"],
                ledger_checkpoint=fixture["checkpoint"],
            ),
            receipt,
        )


if __name__ == "__main__":
    unittest.main()
