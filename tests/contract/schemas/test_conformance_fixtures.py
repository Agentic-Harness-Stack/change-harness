"""Replay tests for the recorded conformance fixtures.

The tests load inert JSON from ``spec/admission/conformance/fixtures`` and parse it with the
existing ``change_harness`` modules. They use no network and perform no
cryptography or signature verification; the DSSE signature is a fake test
marker.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import json
import re
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from change_harness.evidence.dsse import PAYLOAD_TYPE, envelope_digest, envelope_statement
from change_harness.policy.identity import Principal, normalize_oidc_claims
from change_harness.evidence.intoto import STATEMENT_TYPE, canonical_statement, statement_digest
from change_harness.review.merge_queue import QueueEntry, SerialMergeQueue

REPO_ROOT = repo_root()
FIXTURE_DIR = REPO_ROOT / "spec" / "admission" / "conformance" / "fixtures"

DSSE_FIXTURE = "dsse-envelope.json"
INTOTO_FIXTURE = "intoto-statement.json"
IDENTITY_FIXTURE = "identity-claims.json"
MERGE_QUEUE_FIXTURE = "merge-queue-candidate.json"
README_FIXTURE = "README.md"

JSON_FIXTURES = (
    DSSE_FIXTURE,
    INTOTO_FIXTURE,
    IDENTITY_FIXTURE,
    MERGE_QUEUE_FIXTURE,
)
REQUIRED_FILES = JSON_FIXTURES + (README_FIXTURE,)

# Canonical digests pinned from the recorded fixtures. A deliberate fixture
# change updates these only after review; the tests must not reserialize a
# fixture just to make an assertion pass.
PINNED_STATEMENT_DIGEST = (
    "sha256:5fe9ad4a5f06978ba3675c6d583adf044d12fa8dee89891b2afcf8348df6256e"
)
PINNED_ENVELOPE_DIGEST = (
    "sha256:8a8f35cc80da11f8f44c78731a66bb0f021debfed9192fb81cf842f76dbda846"
)
PINNED_DSSE_KEYID = "test-keyid-dsse-0001"
PINNED_DSSE_SIG = "dGVzdC1vbmx5LW5vdC1hLXJlYWwtc2lnbmF0dXJl"
PINNED_SIGNATURE_MARKER = b"test-only-not-a-real-signature"
PINNED_PREDICATE_TYPE = "https://changeharness.dev/conformance/fixture/v0.1"

SHA256_HEX = re.compile(r"[0-9a-f]{64}")
SHA_PATTERN = re.compile(r"[0-9a-fA-F]{40}")
FORBIDDEN_CLAIM_KEYS = frozenset(
    {
        "access_token",
        "client_secret",
        "id_token",
        "password",
        "private_key",
        "refresh_token",
        "token",
    }
)


def load_fixture(name: str) -> Any:
    path = FIXTURE_DIR / name
    if not path.is_file():
        raise AssertionError(f"missing conformance fixture: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def walk_keys(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from walk_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_keys(child)


class FixtureInventoryTests(unittest.TestCase):
    def test_required_fixture_files_exist(self) -> None:
        for name in REQUIRED_FILES:
            with self.subTest(fixture=name):
                self.assertTrue((FIXTURE_DIR / name).is_file())

    def test_every_json_fixture_parses_as_an_object(self) -> None:
        for name in JSON_FIXTURES:
            with self.subTest(fixture=name):
                self.assertIsInstance(load_fixture(name), dict)

    def test_fixtures_do_not_carry_obvious_secret_keys(self) -> None:
        for name in JSON_FIXTURES:
            with self.subTest(fixture=name):
                document = load_fixture(name)
                forbidden = sorted(
                    {
                        key
                        for key in walk_keys(document)
                        if key.lower() in FORBIDDEN_CLAIM_KEYS
                    }
                )
                self.assertEqual(forbidden, [])

    def test_readme_states_the_fixtures_are_recorded_and_test_only(self) -> None:
        text = (FIXTURE_DIR / README_FIXTURE).read_text(encoding="utf-8").lower()

        self.assertIn("test-only", text)
        self.assertIn("not live attestations", text)
        self.assertIn("extend", text)


class DsseFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.envelope = load_fixture(DSSE_FIXTURE)
        self.statement = load_fixture(INTOTO_FIXTURE)

    def test_envelope_has_exactly_the_dsse_fields(self) -> None:
        self.assertEqual(set(self.envelope), {"payloadType", "payload", "signatures"})
        self.assertEqual(self.envelope["payloadType"], PAYLOAD_TYPE)
        self.assertEqual(len(self.envelope["signatures"]), 1)
        self.assertEqual(
            set(self.envelope["signatures"][0]),
            {"keyid", "sig"},
        )

    def test_signature_is_a_clear_test_double(self) -> None:
        signature = self.envelope["signatures"][0]

        self.assertEqual(signature["keyid"], PINNED_DSSE_KEYID)
        self.assertEqual(signature["sig"], PINNED_DSSE_SIG)
        self.assertEqual(
            base64.b64decode(signature["sig"], validate=True),
            PINNED_SIGNATURE_MARKER,
        )
        self.assertIn("test", signature["keyid"])

    def test_payload_decodes_to_the_recorded_statement(self) -> None:
        payload = base64.b64decode(self.envelope["payload"], validate=True)

        self.assertEqual(
            payload.decode("utf-8"),
            canonical_statement(self.statement),
        )
        self.assertEqual(envelope_statement(self.envelope), self.statement)

    def test_envelope_digest_is_pinned(self) -> None:
        digest = envelope_digest(self.envelope)

        self.assertEqual(digest, PINNED_ENVELOPE_DIGEST)
        self.assertIsNotNone(re.fullmatch(r"sha256:[0-9a-f]{64}", digest))


class IntotoFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.statement = load_fixture(INTOTO_FIXTURE)

    def test_statement_uses_statement_v1_with_a_custom_predicate(self) -> None:
        self.assertEqual(
            set(self.statement),
            {"_type", "subject", "predicateType", "predicate"},
        )
        self.assertEqual(self.statement["_type"], STATEMENT_TYPE)
        self.assertEqual(self.statement["predicateType"], PINNED_PREDICATE_TYPE)

    def test_subject_has_a_name_and_a_sha256_digest(self) -> None:
        self.assertEqual(len(self.statement["subject"]), 1)
        subject = self.statement["subject"][0]

        self.assertEqual(set(subject), {"name", "digest"})
        self.assertEqual(subject["name"], "conformance/fixture-change")
        self.assertIsNotNone(SHA256_HEX.fullmatch(subject["digest"]["sha256"]))

    def test_predicate_is_test_only_and_authorizes_nothing(self) -> None:
        predicate = self.statement["predicate"]

        self.assertTrue(predicate["test_only"])
        self.assertEqual(predicate["fixture"], "intoto-statement")
        self.assertEqual(predicate["fixture_version"], "v0.1")
        self.assertFalse(predicate["authorizes_merge"])

    def test_statement_digest_is_pinned(self) -> None:
        digest = statement_digest(self.statement)

        self.assertEqual(digest, PINNED_STATEMENT_DIGEST)
        self.assertIsNotNone(re.fullmatch(r"sha256:[0-9a-f]{64}", digest))


class IdentityFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = load_fixture(IDENTITY_FIXTURE)
        self.providers = self.fixture["providers"]

    def test_fixture_declares_two_provider_like_cases(self) -> None:
        self.assertTrue(self.fixture["test_only"])
        self.assertEqual(self.fixture["fixture"], "identity-claims")
        self.assertEqual(set(self.providers), {"github", "gitlab"})

    def test_claims_do_not_carry_a_token_key(self) -> None:
        for provider, case in self.providers.items():
            with self.subTest(provider=provider):
                forbidden = sorted(
                    {
                        key
                        for key in walk_keys(case["claims"])
                        if key.lower() in FORBIDDEN_CLAIM_KEYS
                    }
                )
                self.assertEqual(forbidden, [])

    def test_github_like_claims_normalize_to_a_service_principal(self) -> None:
        case = self.providers["github"]
        claims = case["claims"]
        expected = case["expected"]

        principal = normalize_oidc_claims(
            claims,
            expected_issuer=expected["issuer"],
            expected_audience=expected["audience"],
        )

        self.assertIsInstance(principal, Principal)
        self.assertEqual(principal.principal, expected["subject"])
        self.assertEqual(principal.kind, "service")
        self.assertEqual(principal.issuer, expected["issuer"])
        self.assertEqual(principal.subject, expected["subject"])
        self.assertEqual(principal.audience, expected["audience"])
        self.assertIsNone(principal.seat)
        self.assertIsNone(principal.spiffe_id)
        self.assertEqual(dict(principal.claims), claims)
        self.assertEqual(claims["repository"], "example/change-harness")

    def test_gitlab_like_claims_normalize_with_an_audience_list(self) -> None:
        case = self.providers["gitlab"]
        claims = case["claims"]
        expected = case["expected"]

        principal = normalize_oidc_claims(
            claims,
            expected_issuer=expected["issuer"],
            expected_audience=expected["audience"],
        )

        self.assertEqual(principal.kind, "agent")
        self.assertEqual(principal.issuer, "https://gitlab.example.com")
        self.assertEqual(principal.subject, expected["subject"])
        self.assertEqual(principal.audience, "change-harness")
        self.assertEqual(principal.seat, "reviewer-1")
        self.assertIsNone(principal.spiffe_id)
        self.assertEqual(
            claims["aud"],
            ["https://gitlab.example.com", "change-harness"],
        )

    def test_provider_claims_normalize_without_sharing_identity(self) -> None:
        github_case = self.providers["github"]
        gitlab_case = self.providers["gitlab"]
        github = normalize_oidc_claims(
            github_case["claims"],
            expected_issuer=github_case["expected"]["issuer"],
            expected_audience=github_case["expected"]["audience"],
        )
        gitlab = normalize_oidc_claims(
            gitlab_case["claims"],
            expected_issuer=gitlab_case["expected"]["issuer"],
            expected_audience=gitlab_case["expected"]["audience"],
        )

        self.assertNotEqual(github.issuer, gitlab.issuer)
        self.assertNotEqual(github.subject, gitlab.subject)
        self.assertNotEqual(github.kind, gitlab.kind)
        self.assertNotEqual(github.seat, gitlab.seat)


class MergeQueueFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = load_fixture(MERGE_QUEUE_FIXTURE)
        self.entry_data = self.fixture["entry"]
        self.expected = self.fixture["expected"]

    def test_fixture_declares_a_test_only_candidate_entry(self) -> None:
        self.assertTrue(self.fixture["test_only"])
        self.assertEqual(self.fixture["fixture"], "merge-queue-candidate")

    def test_candidate_entry_carries_shas_and_epoch(self) -> None:
        entry = QueueEntry(**self.entry_data)

        for name in ("base_sha", "head_sha", "candidate_tree_sha"):
            with self.subTest(field=name):
                self.assertIsNotNone(SHA_PATTERN.fullmatch(getattr(entry, name)))
        self.assertEqual(entry.entry_id, "fixture-entry-1")
        self.assertEqual(entry.repo, "example/change-harness")
        self.assertEqual(entry.batch_id, "fixture-batch-1")
        self.assertEqual(entry.queue_epoch, self.expected["queue_epoch"])
        self.assertEqual(entry.base_sha, self.expected["base_sha"])
        self.assertEqual(
            entry.enqueued_at,
            datetime(2026, 11, 23, 12, 0, tzinfo=UTC),
        )
        self.assertEqual(entry.enqueued_at.tzinfo, UTC)

    def test_recorded_entry_replays_through_the_serial_queue(self) -> None:
        entry = QueueEntry(**self.entry_data)
        queue = SerialMergeQueue(
            base_sha=entry.base_sha,
            queue_epoch=entry.queue_epoch,
        )

        enqueued = queue.enqueue(entry)
        self.assertTrue(enqueued.ok)
        self.assertEqual(enqueued.reason, self.expected["enqueue_reason"])

        planned = queue.plan()
        self.assertTrue(planned.ok)
        self.assertEqual(planned.reason, self.expected["plan_reason"])
        self.assertIs(planned.entry, entry)
        self.assertEqual(planned.candidate_tree_sha, entry.candidate_tree_sha)

        merged = queue.merge(entry, entry.candidate_tree_sha)
        self.assertTrue(merged.ok)
        self.assertEqual(merged.reason, self.expected["merge_reason"])

        after_merge = queue.plan()
        self.assertFalse(after_merge.ok)
        self.assertEqual(
            after_merge.reason,
            self.expected["post_merge_plan_reason"],
        )
        self.assertEqual(queue.base_sha, self.expected["base_sha"])
        self.assertEqual(queue.queue_epoch, self.expected["queue_epoch"])


if __name__ == "__main__":
    unittest.main()