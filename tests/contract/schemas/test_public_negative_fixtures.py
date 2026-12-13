"""Published public schemas reject the negative design fixtures."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from tests.contract.schemas.test_schemas import ValidationError, validate

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "docs" / "design" / "verification" / "fixtures" / "public-profile-negative"
SCHEMAS = ROOT / "spec" / "public" / "schemas"
CASES = {
    "collection-missing-ledger-digest.json": "evidence-collection.schema.json",
    "collection-invalid-signer-kind.json": "evidence-collection.schema.json",
    "decision-invalid-verdict.json": "decision-receipt.schema.json",
    "landing-missing-permit.json": "landing-receipt.schema.json",
    "bundle-decision-missing-receipt.json": "verification-bundle.schema.json",
    "policy-missing-stages.json": "evidence-policy.schema.json",
    "summary-invalid-result.json": "evidence-summary.schema.json",
    "summary-missing-verifier.json": "evidence-summary.schema.json",
}


class PublicNegativeFixtureTests(unittest.TestCase):
    def test_negative_fixtures_are_rejected(self) -> None:
        for fixture_name, schema_name in CASES.items():
            with self.subTest(fixture=fixture_name):
                instance = json.loads((FIXTURES / fixture_name).read_text(encoding="utf-8"))
                schema = json.loads((SCHEMAS / schema_name).read_text(encoding="utf-8"))
                with self.assertRaises(ValidationError):
                    validate(instance, schema)


if __name__ == "__main__":
    unittest.main()
