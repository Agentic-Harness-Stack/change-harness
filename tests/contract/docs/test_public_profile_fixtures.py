"""Executable design fixtures for the draft public evidence profile.

These tests validate the *design contract*, not a production verifier. They
check that the R2 fixture and its negative variants are internally consistent:
required types, subject binding, functionary mapping, review quorum, and the
summary result hidden in each fixture.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from datetime import datetime
from pathlib import Path

from change_harness.evidence.canonical import canonical_bytes

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "docs" / "design" / "verification" / "fixtures" / "public-profile"
KIND_TO_STAGE = {
    "verifier": "verifier",
    "test": "verifier",
    "policy": "verifier",
    "scan": "security",
    "review": "review",
}
KIND_TO_REQUIREMENT = {
    "verifier": "verifier_provenance",
    "test": "test",
    "policy": "policy_decision",
    "scan": "dependency_scan",
    "review": "review_attestation",
}
REQUIRED_TO_KIND = {
    "verifier_provenance": "verifier",
    "test": "test",
    "policy_decision": "policy",
    "dependency_scan": "scan",
    "review_attestation": "review",
}
SUBJECT_FIELDS = (
    "repo",
    "base",
    "head",
    "head_tree",
    "candidate_tree",
    "diff_digest",
    "policy_digest",
)


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


class PublicProfileFixtureTests(unittest.TestCase):
    def load(self, name: str) -> dict:
        with (FIXTURES / name).open(encoding="utf-8") as handle:
            return json.load(handle, object_pairs_hook=_no_duplicate_keys)

    def collection_digest(self, collection: dict) -> str:
        header = {
            key: value
            for key, value in collection.items()
            if key not in ("items", "conflicts", "collection_digest", "trust", "summary")
        }
        seen = set()
        items = []
        for item in sorted(
            collection["items"],
            key=lambda value: (
                value["kind"],
                value["type"],
                value["signer"]["key_id"],
                value["digest"],
            ),
        ):
            key = (item["signer"]["key_id"], item["digest"])
            if key not in seen:
                seen.add(key)
                items.append(item)
        payload = {
            "header": header,
            "items": items,
            "conflicts": collection["conflicts"],
        }
        return "sha256:" + hashlib.sha256(canonical_bytes(payload)).hexdigest()

    def evaluate(self, fixture: dict) -> tuple[str, list[str]]:
        policy = fixture["policy"]
        collection = fixture["collection"]
        summary = fixture["summary"]
        items = collection["items"]
        missing: list[str] = []
        hard_fail = False

        self.assertEqual(
            collection["collection_digest"],
            self.collection_digest(collection),
            "fixture collection_digest is not canonical",
        )
        self.assertEqual(
            summary["collection_digest"],
            collection["collection_digest"],
        )
        self.assertEqual(
            fixture["summary_envelope"]["payloadType"],
            "application/vnd.change-harness.evidence-summary.v1+json",
        )

        required = []
        for stage in policy["stages"].values():
            required.extend(stage.get("required", []))
        trust_by_digest = {
            item["digest"]: item["trust"] for item in summary["items"]
        }
        seen_keys = set()
        for item in items:
            key = (item["signer"]["key_id"], item["digest"])
            if key in seen_keys:
                hard_fail = True
            seen_keys.add(key)
        for required_type in required:
            kind = REQUIRED_TO_KIND.get(required_type)
            matching = [item for item in items if item.get("kind") == kind]
            if not matching:
                missing.append(required_type)
            elif not any(
                trust_by_digest.get(item["digest"]) == "verified"
                for item in matching
            ):
                hard_fail = True
        if policy["audience"]["repo"] != collection["repo"]:
            hard_fail = True
        if policy["expires"] <= "2026-12-13T00:00:00Z":
            hard_fail = True

        header_subject = {
            "repo": collection["repo"],
            "base": collection["base"]["commit"],
            "head": collection["head"]["commit"],
            "head_tree": collection["head"]["tree"],
            "candidate_tree": collection["candidate_tree"]["tree"],
            "diff_digest": collection["diff_digest"],
            "policy_digest": collection["policy"]["digest"],
        }
        invalid_digests = set()
        for item in items:
            subject = item.get("subject", {})
            for field in SUBJECT_FIELDS:
                if subject.get(field) != header_subject[field]:
                    hard_fail = True
                    invalid_digests.add(item["digest"])
            stage_name = KIND_TO_STAGE.get(item.get("kind"))
            stage = policy["stages"].get(stage_name, {})
            allowed = {entry["id"] for entry in stage.get("functionaries", [])}
            if item.get("signer", {}).get("key_id") not in allowed:
                hard_fail = True
                invalid_digests.add(item["digest"])
        for item in summary["items"]:
            if item["digest"] in invalid_digests and item["trust"] == "verified":
                hard_fail = True

        review_stage = policy["stages"].get("review", {})
        review_keys = {
            item["signer"]["key_id"]
            for item in items
            if item.get("kind") == "review"
        }
        if len(review_keys) < review_stage.get("min_seats", 1):
            hard_fail = True

        if missing or hard_fail:
            return "INCOMPLETE", missing
        return summary["summary_result"], []

    def test_all_fixtures_validate_their_expected_result(self) -> None:
        for path in sorted(FIXTURES.glob("*.json")):
            with self.subTest(fixture=path.name):
                fixture = self.load(path.name)
                result, missing = self.evaluate(fixture)
                expected = fixture["expected"]
                self.assertEqual(result, expected["result"])
                self.assertEqual(sorted(missing), sorted(expected["missing"]))
                if result != "PASS":
                    self.assertTrue(
                        fixture["summary"]["coverage"]["incomplete_reasons"],
                        "negative fixture must state a reason",
                    )

    def test_positive_fixture_has_two_distinct_review_seats(self) -> None:
        fixture = self.load("r2-positive.json")
        keys = {
            item["signer"]["key_id"]
            for item in fixture["collection"]["items"]
            if item["kind"] == "review"
        }
        self.assertGreaterEqual(len(keys), 2)

    def test_fixtures_reject_duplicate_json_keys(self) -> None:
        with self.assertRaises(ValueError):
            json.loads('{"a": 1, "a": 2}', object_pairs_hook=_no_duplicate_keys)


if __name__ == "__main__":
    unittest.main()
