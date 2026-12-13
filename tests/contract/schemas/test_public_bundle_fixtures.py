"""Structural tests for the public receipt/bundle design fixtures."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.contract.schemas.test_schemas import validate

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = ROOT / "spec" / "public" / "schemas"
FIXTURES = ROOT / "docs" / "design" / "verification" / "fixtures" / "public-profile-bundles"
RECEIPT_FIELDS = {
    "decision-receipt.json": {
        "schema", "decision_id", "landing_object_id", "candidate_tree",
        "policy_digest", "evidence_collection_digest", "evidence_summary_digest",
        "verifier_provenance_digest", "root_manifest_digest", "epoch",
        "root_checkpoint_seq", "root_checkpoint_digest", "root_checkpoint_state",
        "freeze_seq", "freeze_record_digest", "ledger_checkpoint_seq",
        "ledger_checkpoint_digest", "seat_registry_digest", "seat_registry_version",
        "seat_registry_epoch", "independence_class", "verdict", "coverage",
        "issued_at", "expires_at", "nonce",
    },
    "landing-receipt.json": {
        "schema", "receipt_id", "decision_receipt_digest", "permit_digest",
        "landing_object_id", "landed_tree", "landed_members", "consumption_seq",
        "ledger_checkpoint_seq", "ledger_checkpoint_digest", "coverage",
        "issued_at", "nonce",
    },
}
BUNDLE_FIELDS = {
    "schema", "bundle_type", "root_manifest", "root_checkpoint", "freeze_record",
    "revocations", "seat_registry", "policy", "evidence_collection",
    "evidence_summary", "landing_object", "ledger_checkpoint",
    "consumption_proof", "permit", "decision_receipt", "landing_receipt", "aca",
    "keys",
}


class PublicBundleFixtureTests(unittest.TestCase):
    def load(self, name: str) -> dict:
        with (FIXTURES / name).open(encoding="utf-8") as handle:
            return json.load(handle)

    def test_receipt_fixtures_have_required_fields(self) -> None:
        for name, required in RECEIPT_FIELDS.items():
            with self.subTest(fixture=name):
                self.assertTrue(required.issubset(self.load(name)))

    def test_bundle_fixtures_have_required_fields_and_stage_receipts(self) -> None:
        for name in ("decision-bundle.json", "landing-bundle.json"):
            with self.subTest(fixture=name):
                data = self.load(name)
                self.assertTrue(BUNDLE_FIELDS.issubset(data))
                if data["bundle_type"] == "decision":
                    self.assertIsNotNone(data["decision_receipt"])
                    self.assertIsNone(data["landing_receipt"])
                else:
                    self.assertIsNotNone(data["decision_receipt"])
                    self.assertIsNotNone(data["landing_receipt"])
                    self.assertIsNotNone(data["consumption_proof"])

    def test_fixtures_validate_against_published_schemas(self) -> None:
        cases = {
            "decision-receipt.json": "decision-receipt.schema.json",
            "landing-receipt.json": "landing-receipt.schema.json",
            "decision-bundle.json": "verification-bundle.schema.json",
            "landing-bundle.json": "verification-bundle.schema.json",
        }
        for fixture_name, schema_name in cases.items():
            with self.subTest(fixture=fixture_name):
                schema = json.loads((SCHEMAS / schema_name).read_text(encoding="utf-8"))
                validate(self.load(fixture_name), schema)

    def test_fixtures_have_no_duplicate_json_keys(self) -> None:
        def no_dupes(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError(f"duplicate key: {key}")
                result[key] = value
            return result
        for path in sorted(FIXTURES.glob("*.json")):
            with self.subTest(fixture=path.name):
                with path.open(encoding="utf-8") as handle:
                    json.load(handle, object_pairs_hook=no_dupes)


if __name__ == "__main__":
    unittest.main()
