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


class ReceiptExactShapeMatrixTests(unittest.TestCase):
    def test_every_required_field_has_exact_missing_error(self) -> None:
        for field in receipt_module.REQUIRED_FIELDS:
            with self.subTest(field=field):
                receipt = valid_receipt()
                receipt.pop(field)
                self.assertIn(
                    f"missing required field {field!r}",
                    receipt_module.shape_errors(receipt),
                )

    def test_single_field_shape_errors_are_exact(self) -> None:
        cases = (
            ("unexpected", {"unexpected_field": 1}, "unexpected field 'unexpected_field'"),
            ("schema", {"schema": "wrong"}, "schema must be 'change-harness/receipt/v0.1', got 'wrong'"),
            ("receipt_id", {"receipt_id": ""}, "receipt_id must be a non-empty string"),
            ("permit_id", {"permit_id": 1}, "permit_id must be a non-empty string"),
            ("change_id", {"change_id": ""}, "change_id must be a non-empty string"),
            ("repo", {"repo": "bad"}, "repo must look like owner/name, got 'bad'"),
            ("base_sha", {"base_sha": "short"}, "base_sha must be 40 lowercase hex characters, got 'short'"),
            ("head_sha", {"head_sha": "A" * 40}, "head_sha must be 40 lowercase hex characters, got 'AAA"),
            ("landed_tree_sha", {"landed_tree_sha": "z" * 40}, "landed_tree_sha must be 40 lowercase hex characters, got '"),
            ("head_tree_sha", {"head_tree_sha": "A" * 40}, "head_tree_sha must be 40 lowercase hex characters, got 'AAA"),
            ("result_tree_sha", {"result_tree_sha": "short"}, "result_tree_sha must be 40 lowercase hex characters, got 'short'"),
            ("consumed_seq", {"consumed_seq": True}, "consumed_seq must be a positive integer, got True"),
            ("consumed_seq_zero", {"consumed_seq": 0}, "consumed_seq must be a positive integer, got 0"),
            ("pr", {"pr": False}, "pr must be a positive integer, got False"),
            ("pr_zero", {"pr": 0}, "pr must be a positive integer, got 0"),
            ("consumption_slot", {"consumption_slot": " "}, "consumption_slot must be a non-empty string"),
            ("merge_style", {"merge_style": "ff"}, "merge_style must be one of ('merge', 'squash', 'rebase'), got 'ff'"),
            ("state", {"state": "BAD"}, "state must be one of ('ISSUED', 'CONSUMED', 'MERGED', 'REVOKED', 'EXPIRED', 'FAILED'), got 'BAD'"),
            ("recorded_at", {"recorded_at": ""}, "recorded_at must be a non-empty string"),
            ("previous_receipt", {"previous_receipt": ""}, "previous_receipt must be null or a non-empty string"),
            ("signatures", {"signatures": "bad"}, "signatures must be a list"),
            ("embedded_signature", {"signatures": ["sig"]}, "signatures must be empty; a detached bundle is the only trust input (got 1 embedded signature(s))"),
            ("permit_bundle_digest", {"permit_bundle_digest": "bad"}, "permit_bundle_digest must be sha256:<64 hex>, got 'bad'"),
            ("signed_payload_digest", {"signed_payload_digest": "bad"}, "signed_payload_digest must be sha256:<64 hex>, got 'bad'"),
            ("permit_digest", {"permit_digest": "bad"}, "permit_digest must be sha256:<64 hex>, got 'bad'"),
            ("ledger_records_digest", {"ledger_records_digest": "bad"}, "ledger_records_digest must be sha256:<64 hex>, got 'bad'"),
        )
        for name, override, expected in cases:
            with self.subTest(name=name):
                errors = receipt_module.shape_errors(valid_receipt(**override))
                self.assertTrue(
                    any(error == expected or error.startswith(expected) for error in errors),
                    (errors, expected),
                )

    def test_non_object_and_chain_errors_are_exact(self) -> None:
        self.assertEqual(receipt_module.shape_errors([]), ["receipt must be a JSON object"])
        self.assertEqual(
            receipt_module.chain_errors([
                {"receipt_id": "a", "previous_receipt": "x"},
            ]),
            ["first receipt must have previous_receipt null, got 'x'"],
        )
        self.assertEqual(
            receipt_module.chain_errors([
                {"receipt_id": "a", "previous_receipt": None},
                {"receipt_id": "a", "previous_receipt": "a"},
                {"receipt_id": "a", "previous_receipt": "a"},
            ]),
            ["receipt_id 'a' appears more than once", "receipt_id 'a' appears more than once"],
        )
        self.assertEqual(
            receipt_module.chain_errors([
                {"receipt_id": "a", "previous_receipt": None},
                {"receipt_id": "b", "previous_receipt": "wrong"},
            ]),
            ["receipts[1] previous_receipt is 'wrong', but the preceding receipt is 'a'"],
        )
        self.assertEqual(
            receipt_module.chain_errors([{"receipt_id": "", "previous_receipt": None}]),
            ["receipts[0] has no usable receipt_id"],
        )


    def test_boundary_and_name_variants(self) -> None:
        self.assertEqual(receipt_module.shape_errors(valid_receipt(pr=1)), [])
        self.assertEqual(
            receipt_module.shape_errors(valid_receipt(pr=True)),
            ["pr must be a positive integer, got True"],
        )
        self.assertEqual(
            receipt_module.shape_errors(valid_receipt(previous_receipt=1)),
            ["previous_receipt must be null or a non-empty string"],
        )

    def test_build_receipt_error_messages_are_exact(self) -> None:
        with self.assertRaisesRegex(ValueError, r"^permit must be a mapping$"):
            receipt_module.build_receipt("bad", merge_commit_sha=C, landed_tree_sha=C)  # type: ignore[arg-type]
        with self.assertRaisesRegex(ValueError, r"^permit is missing "):
            receipt_module.build_receipt({}, merge_commit_sha=C, landed_tree_sha=C)
        with self.assertRaisesRegex(ValueError, r"^merge_commit_sha must be 40 lowercase hex characters$"):
            receipt_module.build_receipt(valid_permit(), merge_commit_sha="bad", landed_tree_sha=C)
        with self.assertRaisesRegex(ValueError, r"^landed_tree_sha must be reported by the forge"):
            receipt_module.build_receipt(valid_permit(), merge_commit_sha=C)
        with self.assertRaisesRegex(ValueError, r"^landed_tree_sha must be 40 lowercase hex characters$"):
            receipt_module.build_receipt(valid_permit(), merge_commit_sha=C, landed_tree_sha="bad")
        for name in ("head_tree_sha", "result_tree_sha"):
            permit = valid_permit(**{name: "bad"})
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, rf"^permit {name} must be 40 lowercase hex characters, got 'bad'$"):
                    receipt_module.build_receipt(permit, merge_commit_sha=C, landed_tree_sha=C)
        permit = valid_permit(head_tree_sha="e" * 40, result_tree_sha=C)
        built = receipt_module.build_receipt(
            permit,
            merge_commit_sha=C,
            landed_tree_sha=C,
            permit_bundle_digest="sha256:" + "d" * 64,
            signed_payload_digest="sha256:" + "5" * 64,
        )
        self.assertEqual(built["head_tree_sha"], "e" * 40)
        self.assertEqual(built["result_tree_sha"], C)
        self.assertEqual(built["signed_payload_digest"], "sha256:" + "5" * 64)
        strict = receipt_module.build_receipt(
            valid_permit(),
            merge_commit_sha=C,
            landed_tree_sha=C,
            permit_bundle_digest="sha256:" + "d" * 64,
            strict=False,
        )
        self.assertEqual(receipt_module.shape_errors(strict), [])
        with self.assertRaisesRegex(ValueError, r"^built receipt does not match the schema: "):
            receipt_module.build_receipt(
                valid_permit(), merge_commit_sha=C, landed_tree_sha=C
            )

class ReceiptExactBindingMatrixTests(LedgerBindingTests):
    def _event_error(self, message: str, **overrides: object) -> None:
        with self.assertRaises(ValueError) as caught:
            self.build(ledger_event=self.event(**overrides))
        self.assertEqual(str(caught.exception), message)

    def _checkpoint_error(self, message: str, checkpoint: object) -> None:
        with self.assertRaises(ValueError) as caught:
            self.build(ledger_checkpoint=checkpoint)  # type: ignore[arg-type]
        self.assertEqual(str(caught.exception), message)

    def test_ledger_event_validation_messages_are_exact(self) -> None:
        with self.assertRaises(ValueError) as caught:
            self.build(ledger_event="bad")  # type: ignore[arg-type]
        self.assertEqual(str(caught.exception), "ledger_event must be a mapping")
        self._event_error("ledger_event must be a MERGED event", type="MERGED2")
        self._event_error("ledger_event state is not MERGED", state="OPEN")
        self._event_error("ledger_event permit_id does not match the permit", permit_id="other")
        self._event_error("ledger_event repo does not match the permit", repo="other/repo")
        self._event_error("ledger_event head_sha does not match the permit", head_sha="d" * 40)
        self._event_error("ledger_event merge commit does not match", merge_commit_sha="d" * 40)
        self._event_error("ledger_event result tree does not match the landed tree", result_tree_sha="d" * 40)
        self._event_error("ledger_event pr must be a positive integer", pr=0)
        self._event_error("ledger_event consumed_seq must be a positive integer", consumed_seq=0)
        self._event_error("ledger_event permit_digest does not match the permit", permit_digest="sha256:" + "9" * 64)
        self._event_error("ledger_event consumption_slot is malformed", consumption_slot=" ")
        self._event_error("ledger_event consumption_slot does not match the permit", consumption_slot="slot-2")
        self._event_error("ledger_event merge_style is not supported", merge_style="ff")
        permit = self.permit()
        permit["change_id"] = "7"
        with self.assertRaises(ValueError) as caught:
            receipt_module.build_receipt(
                permit,
                merge_commit_sha=C,
                landed_tree_sha=C,
                permit_bundle_digest="sha256:" + "d" * 64,
                ledger_event=self.event(pr=8),
            )
        self.assertEqual(str(caught.exception), "ledger_event pr does not match the permit change id")

    def test_checkpoint_validation_messages_are_exact(self) -> None:
        self._checkpoint_error("ledger_checkpoint must be a mapping", "bad")
        self._checkpoint_error(
            "ledger_checkpoint schema is not supported",
            {"schema": "bad", "seq": 1, "records_digest": "sha256:" + "3" * 64},
        )
        self._checkpoint_error(
            "ledger_checkpoint records_digest must be sha256:<64 hex>",
            {"seq": 1, "records_digest": "bad"},
        )
        self._checkpoint_error(
            "ledger_checkpoint seq must be a non-negative integer",
            {"seq": True, "records_digest": "sha256:" + "3" * 64},
        )
        self._checkpoint_error(
            "ledger_checkpoint does not cover the receipt consumed_seq",
            {"seq": 0, "records_digest": "sha256:" + "3" * 64},
        )

    def test_binding_errors_messages_are_exact(self) -> None:
        built = self.build(
            ledger_checkpoint={
                "schema": "change-harness/ledger-checkpoint/v0.1",
                "seq": 2,
                "records_digest": "sha256:" + "3" * 64,
            }
        )
        self.assertIn(
            "receipt permit_digest does not match the permit",
            receipt_module.binding_errors(built, permit={**self.permit(), "repo": "other/repo"}),
        )
        for field in ("repo", "change_id", "base_sha", "head_sha"):
            changed = self.permit()
            changed[field] = "changed" if field in {"repo", "change_id"} else "d" * 40
            self.assertIn(
                f"receipt {field} does not match the permit",
                receipt_module.binding_errors(built, permit=changed),
            )
        changed = self.permit()
        changed["consumption_slot"] = "slot-2"
        self.assertIn(
            "receipt consumption_slot does not match the permit",
            receipt_module.binding_errors(built, permit=changed),
        )
        self.assertEqual(
            receipt_module.binding_errors(None), ["receipt must be a JSON object"]  # type: ignore[arg-type]
        )
        self.assertEqual(
            receipt_module.binding_errors(built, permit="bad"), ["permit must be a mapping"]  # type: ignore[arg-type]
        )
        self.assertEqual(
            receipt_module.binding_errors(built, ledger_event="bad"), ["ledger_event must be a mapping"]  # type: ignore[arg-type]
        )
        self.assertEqual(
            receipt_module.binding_errors(built, checkpoint="bad"), ["checkpoint must be a mapping"]  # type: ignore[arg-type]
        )
        for message, event_override in (
            ("ledger_event is not a MERGED event", {"type": "OTHER"}),
            ("receipt permit_id does not match the ledger event", {"permit_id": "other"}),
            ("receipt repo does not match the ledger event", {"repo": "other/repo"}),
            ("receipt head_sha does not match the ledger event", {"head_sha": "d" * 40}),
            ("receipt merge commit does not match the ledger event", {"merge_commit_sha": "d" * 40}),
            ("receipt landed tree does not match the ledger event", {"result_tree_sha": "d" * 40}),
            ("ledger_event consumed_seq is malformed", {"consumed_seq": 0}),
            ("receipt consumed_seq does not match the ledger event", {"consumed_seq": 2}),
            ("receipt pr does not match the ledger event", {"pr": 8}),
            ("ledger_event pr is malformed", {"pr": "x"}),
            ("receipt permit_digest does not match the ledger event", {"permit_digest": "sha256:" + "9" * 64}),
            ("receipt consumption_slot does not match the ledger event", {"consumption_slot": "slot-2"}),
            ("receipt merge_style does not match the ledger event", {"merge_style": "merge"}),
        ):
            with self.subTest(message=message):
                event = self.event(**event_override)
                errors = receipt_module.binding_errors(built, ledger_event=event)
                self.assertIn(message, errors)
        errors = receipt_module.binding_errors(
            built,
            checkpoint={
                "schema": "bad",
                "records_digest": "sha256:" + "4" * 64,
                "seq": 0,
            },
        )
        for message in (
            "checkpoint schema is not supported",
            "receipt ledger_records_digest does not match the checkpoint",
            "checkpoint does not cover the receipt consumed_seq",
        ):
            self.assertIn(message, errors)
        errors = receipt_module.binding_errors(
            built,
            checkpoint={"records_digest": "bad", "seq": "bad"},
        )
        for message in (
            "checkpoint records_digest is malformed",
            "receipt ledger_records_digest does not match the checkpoint",
            "checkpoint seq is malformed",
        ):
            self.assertIn(message, errors)

    def test_binding_name_variants_and_pr_change_id(self) -> None:
        built = self.build()
        for field, value in (("head_tree_sha", "f" * 40), ("result_tree_sha", "f" * 40)):
            permit = self.permit()
            permit[field] = value
            self.assertIn(
                f"receipt {field} does not match the permit",
                receipt_module.binding_errors(built, permit=permit),
            )
        built = self.build()
        built["change_id"] = "9"
        errors = receipt_module.binding_errors(built, ledger_event=self.event(pr=7))
        self.assertIn("receipt change_id does not match the ledger event pr", errors)
        built = self.build()
        self.assertIn(
            "ledger_event consumed_seq is malformed",
            receipt_module.binding_errors(built, ledger_event=self.event(consumed_seq=True)),
        )
        self.assertIn(
            "ledger_event pr is malformed",
            receipt_module.binding_errors(built, ledger_event=self.event(pr=True)),
        )
        errors = receipt_module.binding_errors(
            built,
            checkpoint={"records_digest": "sha256:" + "3" * 64, "seq": -1},
        )
        self.assertIn("checkpoint seq is malformed", errors)
        with self.assertRaisesRegex(ValueError, r"^ledger_event pr must be a positive integer$"):
            self.build(ledger_event=self.event(pr=True))
        with self.assertRaisesRegex(ValueError, r"^ledger_event consumed_seq must be a positive integer$"):
            self.build(ledger_event=self.event(consumed_seq=True))
        with self.assertRaisesRegex(ValueError, r"^ledger_checkpoint seq must be a non-negative integer$"):
            self.build(ledger_checkpoint={"records_digest": "sha256:" + "3" * 64, "seq": -1})


    def test_load_receipt_bom_and_exact_object_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bom = root / "bom.json"
            bom.write_bytes(b"\xef\xbb\xbf" + json.dumps(valid_receipt()).encode("utf-8"))
            loaded, errors = receipt_module.load_receipt(bom)
            self.assertEqual(errors, [])
            self.assertIsNotNone(loaded)
            array = root / "array.json"
            array.write_text("[1, 2]", encoding="utf-8")
            loaded, errors = receipt_module.load_receipt(array)
            self.assertEqual(loaded, None)
            self.assertEqual(errors, ["receipt must be a JSON object"])

    def test_chain_continues_after_missing_id(self) -> None:
        errors = receipt_module.chain_errors([
            {"receipt_id": "", "previous_receipt": None},
            {"receipt_id": "b", "previous_receipt": "wrong"},
        ])
        self.assertIn("receipts[0] has no usable receipt_id", errors)
        self.assertIn("receipts[1] previous_receipt is 'wrong', but the preceding receipt is ''", errors)

    def test_build_exact_messages_and_optional_types(self) -> None:
        with self.assertRaises(ValueError) as caught:
            receipt_module.build_receipt({}, merge_commit_sha=C, landed_tree_sha=C)
        self.assertEqual(
            str(caught.exception),
            "permit is missing permit_id, change_id, repo, base_sha, head_sha",
        )
        with self.assertRaises(ValueError) as caught:
            receipt_module.build_receipt(valid_permit(), merge_commit_sha=C)
        self.assertEqual(
            str(caught.exception),
            "landed_tree_sha must be reported by the forge; the landed tree must not "
            "be assumed to equal the permit's result_tree_sha",
        )
        permit = valid_permit(
            policy_digest=123,
            evidence_bundle_digest=456,
            consumption_slot=789,
            head_tree_sha=1,
            result_tree_sha=2,
        )
        # Non-string optional permit metadata must not be copied into a receipt.
        with self.assertRaises(ValueError):
            receipt_module.build_receipt(
                permit,
                merge_commit_sha=C,
                landed_tree_sha=C,
                permit_bundle_digest="sha256:" + "d" * 64,
                strict=False,
            )
        clean = valid_permit(policy_digest=123, evidence_bundle_digest=456, consumption_slot=789)
        built = receipt_module.build_receipt(
            clean,
            merge_commit_sha=C,
            landed_tree_sha=C,
            permit_bundle_digest="sha256:" + "d" * 64,
        )
        self.assertNotIn("policy_digest", built)
        self.assertNotIn("evidence_bundle_digest", built)
        self.assertNotIn("consumption_slot", built)
        with self.assertRaises(ValueError) as caught:
            receipt_module.build_receipt(
                valid_permit(),
                merge_commit_sha=C,
                landed_tree_sha=C,
                permit_bundle_digest="bad",
                signed_payload_digest="also-bad",
            )
        self.assertEqual(
            str(caught.exception),
            "built receipt does not match the schema: permit_bundle_digest must be sha256:<64 hex>, got 'bad'; signed_payload_digest must be sha256:<64 hex>, got 'also-bad'",
        )

    def test_default_timestamp_and_event_pr_one(self) -> None:
        built = receipt_module.build_receipt(
            valid_permit(),
            merge_commit_sha=C,
            landed_tree_sha=C,
            permit_bundle_digest="sha256:" + "d" * 64,
        )
        self.assertRegex(built["recorded_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        permit = self.permit()
        permit["change_id"] = "1"
        # event pr=1 and matching numeric change_id must be accepted.
        built_one = receipt_module.build_receipt(
            permit,
            merge_commit_sha=C,
            landed_tree_sha=C,
            permit_bundle_digest="sha256:" + "d" * 64,
            ledger_event=self.event(pr=1, permit_digest=receipt_module.digest(permit)),
        )
        self.assertEqual(built_one["pr"], 1)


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


class NonAsciiDigitChangeIdTests(unittest.TestCase):
    """A numeric change id built from non-ASCII digits must fail closed.

    str.isdigit() accepts '²', '③', '１', '١٢' but int() either raises
    ('²') or coerces to a different number ('１' -> 1). A ledger binding must
    refuse such an id cleanly instead of crashing or silently binding to a
    different PR number.
    """

    NON_ASCII_DIGITS = ("²", "③", "１", "١٢")

    def setUp(self) -> None:
        self.permit = valid_permit(
            head_tree_sha="e" * 40,
            result_tree_sha=C,
            consumption_slot="slot-1",
            policy_digest="sha256:" + "1" * 64,
        )

    def event(self, pr: int = 7) -> dict:
        return {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": 2,
            "prev": "sha256:" + "2" * 64,
            "type": "MERGED",
            "state": "MERGED",
            "repo": "Agentic-Harness-Stack/change-harness",
            "pr": pr,
            "permit_id": "permit_1",
            "permit_digest": receipt_module.digest(self.permit),
            "consumption_slot": "slot-1",
            "base_sha": A,
            "head_sha": B,
            "result_tree_sha": C,
            "merge_commit_sha": C,
            "consumed_seq": 1,
            "merge_style": "squash",
            "at": "2026-11-30T00:00:00Z",
        }

    def build(self) -> dict:
        return receipt_module.build_receipt(
            self.permit,
            merge_commit_sha=C,
            landed_tree_sha=C,
            permit_bundle_digest="sha256:" + "d" * 64,
            ledger_event=self.event(pr=7),
        )

    def test_build_refuses_non_ascii_digit_change_id_without_crashing(self) -> None:
        for change_id in self.NON_ASCII_DIGITS:
            with self.subTest(change_id=change_id):
                permit = dict(self.permit)
                permit["change_id"] = change_id
                with self.assertRaises(ValueError) as caught:
                    receipt_module.build_receipt(
                        permit,
                        merge_commit_sha=C,
                        landed_tree_sha=C,
                        permit_bundle_digest="sha256:" + "d" * 64,
                        ledger_event=self.event(pr=7),
                    )
                self.assertEqual(
                    str(caught.exception),
                    "ledger_event pr does not match the permit change id",
                )

    def test_binding_errors_flag_non_ascii_digit_change_id_without_crashing(self) -> None:
        built = self.build()
        for change_id in self.NON_ASCII_DIGITS:
            with self.subTest(change_id=change_id):
                receipt = dict(built)
                receipt["change_id"] = change_id
                errors = receipt_module.binding_errors(
                    receipt, ledger_event=self.event(pr=7)
                )
                self.assertIn(
                    "receipt change_id does not match the ledger event pr", errors
                )

    def test_ascii_numeric_and_symbolic_ids_keep_their_behavior(self) -> None:
        built = self.build()
        self.assertEqual(
            receipt_module.binding_errors(built, ledger_event=self.event(pr=7)), []
        )
        # A symbolic id is not a number; the numeric guard never fires for it.
        receipt = dict(built)
        receipt["change_id"] = "chg_1"
        self.assertNotIn(
            "receipt change_id does not match the ledger event pr",
            receipt_module.binding_errors(
                receipt,
                permit=self.permit,
                ledger_event=self.event(pr=7),
            ),
        )


if __name__ == "__main__":
    unittest.main()
