"""Structural checks for the published public profile schemas."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.contract.schemas.test_schemas import validate

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = ROOT / "spec" / "public" / "schemas"
FIXTURES = ROOT / "docs" / "design" / "verification" / "fixtures" / "public-profile"
REQUIRED_TOP_LEVEL = {
    "evidence-collection": {
        "schema", "repo", "change_ref", "base", "head", "candidate_tree",
        "diff_digest", "policy", "root_manifest_digest", "epoch",
        "root_checkpoint_seq", "root_checkpoint_digest", "root_checkpoint_state",
        "freeze_seq", "freeze_record_digest", "ledger_checkpoint_seq",
        "ledger_checkpoint_digest", "seat_registry_digest", "seat_registry_version",
        "seat_registry_epoch", "coverage", "items", "conflicts", "collection_digest",
    },
    "evidence-policy": {
        "schema", "id", "version", "expires", "audience", "root_manifest_digest",
        "epoch", "requirements", "stages", "artifacts",
    },
    "evidence-summary": {
        "schema", "collection_digest", "verifier_key_id", "coverage", "items",
        "summary_result",
    },
}


class PublicSchemaTests(unittest.TestCase):
    def test_published_schemas_have_stable_identity(self) -> None:
        names = set()
        for path in sorted(SCHEMAS.glob("*.schema.json")):
            with self.subTest(schema=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                names.add(path.name.removesuffix(".schema.json"))
                self.assertEqual(data["$schema"], "https://json-schema.org/draft/2020-12/schema")
                self.assertEqual(data["type"], "object")
                self.assertTrue(data["title"])
                self.assertTrue(data["$id"].startswith("https://changeharness.dev/spec/public/v1/"))
        self.assertEqual(
            names,
            {
                "evidence-collection", "evidence-policy", "evidence-summary",
                "decision-receipt", "landing-receipt", "verification-bundle",
                "dsse-envelope",
            },
        )

    def test_decision_envelope_validates_and_wraps_a_valid_payload(self) -> None:
        import base64
        envelope = json.loads((FIXTURES.parent / "public-profile-bundles" / "decision-envelope.json").read_text(encoding="utf-8"))
        envelope_schema = json.loads((SCHEMAS / "dsse-envelope.schema.json").read_text(encoding="utf-8"))
        validate(envelope, envelope_schema)
        payload = json.loads(base64.b64decode(envelope["payload"]))
        receipt_schema = json.loads((SCHEMAS / "decision-receipt.schema.json").read_text(encoding="utf-8"))
        validate(payload, receipt_schema)

    def test_r2_fixtures_validate_against_published_schemas(self) -> None:
        schemas = {
            "evidence-collection": json.loads((SCHEMAS / "evidence-collection.schema.json").read_text(encoding="utf-8")),
            "evidence-policy": json.loads((SCHEMAS / "evidence-policy.schema.json").read_text(encoding="utf-8")),
            "evidence-summary": json.loads((SCHEMAS / "evidence-summary.schema.json").read_text(encoding="utf-8")),
        }
        positive = json.loads((FIXTURES / "r2-positive.json").read_text(encoding="utf-8"))
        for name, instance in (
            ("evidence-collection", positive["collection"]),
            ("evidence-policy", positive["policy"]),
            ("evidence-summary", positive["summary"]),
        ):
            with self.subTest(schema=name):
                validate(instance, schemas[name])

    def test_r2_fixtures_carry_the_published_collection_policy_summary_fields(self) -> None:
        positive = json.loads((FIXTURES / "r2-positive.json").read_text(encoding="utf-8"))
        for name, instance in (
            ("evidence-collection", positive["collection"]),
            ("evidence-policy", positive["policy"]),
            ("evidence-summary", positive["summary"]),
        ):
            with self.subTest(schema=name):
                self.assertTrue(REQUIRED_TOP_LEVEL[name].issubset(instance))


if __name__ == "__main__":
    unittest.main()
