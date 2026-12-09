from __future__ import annotations

import copy
import hashlib
import json
import re
import unittest
from typing import Any

from change_harness.evidence.intoto import (
    BUNDLE_SCHEMA,
    PREDICATE_TYPE,
    STATEMENT_TYPE,
    canonical_statement,
    statement_digest,
    to_statement,
)

SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def make_bundle() -> dict[str, Any]:
    return {
        "schema": BUNDLE_SCHEMA,
        "bundle_id": "bundle-1",
        "repo": "Agentic-Harness-Stack/change-harness",
        "change_id": "42",
        "contract_digest": "sha256:" + "1" * 64,
        "nonce": "n" * 16,
        "subject": {
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "tree_sha": "c" * 40,
            "patch_digest": "sha256:" + "2" * 64,
        },
        "policy": {
            "bundle_digest": "sha256:" + "3" * 64,
            "engine_version": "test",
            "risk_class": "R2",
        },
        "producer": {
            "seat": "reviewer",
            "principal": "agent:kilo",
            "vendor": "kilo",
            "model": "test",
            "framework": "kilo",
        },
        "verifier": {"id": "ci", "version": "1", "kind": "ci", "independence": "test"},
        "execution": {
            "runner_id": "runner-1",
            "started_at": "2026-11-22T00:00:00Z",
            "ended_at": "2026-11-22T00:01:00Z",
            "commands": [{"argv": ["test"], "exit_code": 0}],
        },
        "verification": {
            "report_digest": "sha256:" + "6" * 64,
            "cadence": "merge",
            "risk": "R2",
            "passed": True,
            "artifact_digest": "sha256:" + "7" * 64,
        },
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:test",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": "Agentic-Harness-Stack/change-harness/.github/workflows/verdict.yml@refs/heads/main",
            "ref": "refs/heads/main",
            "sha": "d" * 40,
            "repository": "Agentic-Harness-Stack/change-harness",
            "event_name": "workflow_run",
            "verified": True,
            "token": "ci-secret-token",
        },
        "tests": {
            "ran_on_head": True,
            "trusted_test_set": True,
            "collected": 9,
            "passed": 8,
            "failed": 0,
            "skipped": 1,
            "junit_digest": "sha256:" + "4" * 64,
            "log_digest": "sha256:" + "5" * 64,
            "test_files_changed": False,
        },
        "attestations": [
            {
                "type": "independent-review",
                "subject_digest": "sha256:" + "8" * 64,
                "signature": "review-signature",
            }
        ],
        "gate_verdict": {"verdict": "PASS", "computed_at": "2026-11-22T00:01:00Z"},
        "verdict": "PASS",
        "signatures": [{"key_id": "k1", "alg": "ed25519", "sig": "bundle-signature"}],
        "created_at": "2026-11-22T00:01:00Z",
    }


def canonical_bundle_digest(bundle: dict[str, Any]) -> str:
    payload = json.dumps(
        bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def expected_predicate(bundle: dict[str, Any]) -> dict[str, Any]:
    return {
        "repo": bundle["repo"],
        "change_id": bundle["change_id"],
        "subject": {
            "base_sha": bundle["subject"]["base_sha"],
            "head_sha": bundle["subject"]["head_sha"],
            "tree_sha": bundle["subject"]["tree_sha"],
            "patch_digest": bundle["subject"]["patch_digest"],
        },
        "policy": {
            "risk_class": bundle["policy"]["risk_class"],
            "bundle_digest": bundle["policy"]["bundle_digest"],
        },
        "tests": {
            "collected": bundle["tests"]["collected"],
            "passed": bundle["tests"]["passed"],
            "failed": bundle["tests"]["failed"],
            "skipped": bundle["tests"]["skipped"],
            "junit_digest": bundle["tests"]["junit_digest"],
            "log_digest": bundle["tests"]["log_digest"],
        },
        "verification": {
            "report_digest": bundle["verification"]["report_digest"],
            "cadence": bundle["verification"]["cadence"],
            "risk": bundle["verification"]["risk"],
            "passed": bundle["verification"]["passed"],
            "artifact_digest": bundle["verification"]["artifact_digest"],
        },
        "authorizes_merge": False,
    }


class StatementTests(unittest.TestCase):
    def test_valid_envelope(self) -> None:
        bundle = make_bundle()
        statement = to_statement(bundle)
        self.assertEqual(set(statement), {"_type", "subject", "predicateType", "predicate"})
        self.assertEqual(statement["_type"], STATEMENT_TYPE)
        self.assertEqual(statement["predicateType"], PREDICATE_TYPE)
        self.assertEqual(len(statement["subject"]), 1)
        self.assertEqual(statement["subject"][0]["name"], "Agentic-Harness-Stack/change-harness@42")
        digest = statement["subject"][0]["digest"]["sha256"]
        self.assertEqual(digest, "7" * 64)
        self.assertIsNotNone(SHA256_HEX.fullmatch(digest))
        self.assertEqual(statement["predicate"], expected_predicate(bundle))
        self.assertEqual(set(statement["predicate"]), {
            "repo", "change_id", "subject", "policy", "tests", "verification", "authorizes_merge"
        })
        self.assertFalse(statement["predicate"]["authorizes_merge"])

    def test_bundle_without_verification_is_supported(self) -> None:
        bundle = make_bundle()
        del bundle["verification"]
        statement = to_statement(bundle)
        self.assertIsNone(statement["predicate"]["verification"]["artifact_digest"])
        self.assertFalse(statement["predicate"]["authorizes_merge"])

    def test_artifact_digest_is_preferred(self) -> None:
        bundle = make_bundle()
        bundle["verification"]["artifact_digest"] = "sha256:" + "e" * 64
        statement = to_statement(bundle)
        self.assertEqual(statement["subject"][0]["digest"], {"sha256": "e" * 64})

    def test_patch_digest_fallback(self) -> None:
        bundle = make_bundle()
        bundle["verification"]["artifact_digest"] = "artifact-not-a-digest"
        bundle["subject"]["patch_digest"] = "sha256:" + "f" * 64
        statement = to_statement(bundle)
        self.assertEqual(statement["subject"][0]["digest"], {"sha256": "f" * 64})

    def test_malformed_schema_is_rejected(self) -> None:
        bundle = make_bundle()
        bundle["schema"] = "change-harness/evidence-bundle/v9.9"
        with self.assertRaises(ValueError):
            to_statement(bundle)
        missing = make_bundle()
        del missing["schema"]
        with self.assertRaises(ValueError):
            to_statement(missing)

    def test_non_sha_digest_falls_back_to_bundle_digest(self) -> None:
        bundle = make_bundle()
        bundle["verification"]["artifact_digest"] = "sha1:" + "a" * 40
        bundle["subject"]["patch_digest"] = "md5:abc"
        statement = to_statement(bundle)
        digest = statement["subject"][0]["digest"]["sha256"]
        self.assertEqual(digest, canonical_bundle_digest(bundle))
        self.assertIsNotNone(SHA256_HEX.fullmatch(digest))
        self.assertEqual(digest, digest.lower())

    def test_ci_token_and_signatures_are_excluded(self) -> None:
        bundle = make_bundle()
        statement = to_statement(bundle)
        serialized = canonical_statement(statement)
        for secret in ("ci-secret-token", "bundle-signature", "review-signature"):
            self.assertNotIn(secret, serialized)
        for key in ("ci_oidc", "signatures", "attestations", '"token"'):
            self.assertNotIn(key, serialized)

    def test_statement_is_deterministic_and_does_not_mutate_bundle(self) -> None:
        bundle = make_bundle()
        snapshot = copy.deepcopy(bundle)
        first = to_statement(bundle)
        second = to_statement(copy.deepcopy(bundle))
        self.assertEqual(bundle, snapshot)
        self.assertEqual(first, second)
        self.assertEqual(canonical_statement(first), canonical_statement(second))
        self.assertEqual(statement_digest(first), statement_digest(second))
        self.assertIsNotNone(re.match(r"sha256:[0-9a-f]{64}", statement_digest(first)))
        reordered = copy.deepcopy(bundle)
        for key in ("subject", "policy", "tests", "verification"):
            reordered[key] = dict(reversed(list(reordered[key].items())))
        reordered = dict(reversed(list(reordered.items())))
        self.assertEqual(canonical_statement(to_statement(reordered)), canonical_statement(first))
        self.assertEqual(to_statement(reordered), first)

    def test_subject_name_override(self) -> None:
        statement = to_statement(make_bundle(), subject_name="custom/evidence.json")
        self.assertEqual(statement["subject"][0]["name"], "custom/evidence.json")


if __name__ == "__main__":
    unittest.main()
