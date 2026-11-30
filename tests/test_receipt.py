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

from change_harness import receipt as receipt_module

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
        "signatures": [{"key_id": "root", "alg": "ed25519", "sig": "c2ln"}],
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

    def test_an_empty_signature_list_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(valid_receipt(signatures=[]))
        self.assertTrue(any("at least one signature" in err for err in errors), errors)

    def test_a_signature_missing_a_field_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(
            valid_receipt(signatures=[{"key_id": "root", "alg": "ed25519"}])
        )
        self.assertTrue(any("missing 'sig'" in err for err in errors), errors)

    def test_an_unknown_signature_algorithm_is_rejected(self) -> None:
        errors = receipt_module.shape_errors(
            valid_receipt(signatures=[{"key_id": "k", "alg": "md5", "sig": "x"}])
        )
        self.assertTrue(any("alg" in err for err in errors), errors)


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


if __name__ == "__main__":
    unittest.main()
