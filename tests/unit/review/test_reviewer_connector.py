from __future__ import annotations

import base64
import hashlib
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.review.reviewer_config import ReviewerSpec
from change_harness.review.reviewers import (
    CommandReviewerAdapter,
    CommandReviewerConnector,
    LiveCommandReviewerConnector,
    ConnectorBatch,
    FixtureReviewerConnector,
    ReviewRequest,
    ReviewerConnector,
    ReviewerConnectorAdvisoryError,
    ReviewerConnectorError,
    SeatIdentity,
    canonical_attestation_bytes,
    collect_connector_attestations,
    signed_attestation_bytes,
)
from change_harness.verification.attestation import (
    Attestation,
    QuorumPolicy,
    verify_quorum,
)

SECRET = b"fixture-reviewer-key"
PRIVATE_MARKER = "-----BEGIN " + "PRIVATE KEY-----"
PUBLIC_KEY = b"-----BEGIN PUBLIC KEY-----\nUkVWSUVXRVI=\n-----END PUBLIC KEY-----\n"
BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "1" * 64
EVIDENCE = "sha256:" + "2" * 64
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
IDENTITY = SeatIdentity(
    principal="agent:alpha",
    vendor="vendor-a",
    model_family="model-a",
    framework="framework-a",
    context="ctx-a",
)


def signer(payload: bytes) -> str:
    return base64.b64encode(
        hashlib.sha256(SECRET + payload).digest()
    ).decode("ascii")


def verifier(payload: bytes, signature: str) -> bool:
    try:
        raw = base64.b64decode(signature, validate=True)
    except ValueError:
        return False
    return raw == hashlib.sha256(SECRET + payload).digest()


def make_request(**overrides: object) -> ReviewRequest:
    values: dict[str, object] = {
        "repo": "owner/repo",
        "change_id": "7",
        "base_sha": BASE,
        "head_sha": HEAD,
        "worktree": Path("."),
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "evidence_bundle_digest": EVIDENCE,
        "grant_id": "grant-1",
    }
    values.update(overrides)
    return ReviewRequest(**values)  # type: ignore[arg-type]


def make_connector(**overrides: object) -> FixtureReviewerConnector:
    values: dict[str, object] = {
        "seat": "primary_reviewer",
        "identity": IDENTITY,
        "key_id": "key-alpha",
        "public_key": PUBLIC_KEY,
        "signer": signer,
        "clock": lambda: NOW,
        "ttl": timedelta(hours=1),
    }
    values.update(overrides)
    return FixtureReviewerConnector(**values)  # type: ignore[arg-type]


def attestation_verifier(attestation: Attestation) -> bool:
    return verifier(signed_attestation_bytes(attestation), attestation.signature)


class FixtureReviewerConnectorTests(unittest.TestCase):
    def test_connector_satisfies_the_port(self) -> None:
        self.assertIsInstance(make_connector(), ReviewerConnector)

    def test_review_binds_the_request_and_identity(self) -> None:
        connector = make_connector()
        request = make_request()
        attestation = connector.review(request)

        self.assertIsInstance(attestation, Attestation)
        self.assertEqual(attestation.change_id, "7")
        self.assertEqual(attestation.repo, "owner/repo")
        self.assertEqual(attestation.base_sha, BASE)
        self.assertEqual(attestation.head_sha, HEAD)
        self.assertEqual(attestation.tree_sha, TREE)
        self.assertEqual(attestation.policy_digest, POLICY)
        self.assertEqual(attestation.evidence_bundle_digest, EVIDENCE)
        self.assertEqual(attestation.grant_id, "grant-1")
        self.assertEqual(attestation.seat, "primary_reviewer")
        self.assertEqual(attestation.principal, IDENTITY.principal)
        self.assertEqual(attestation.vendor, IDENTITY.vendor)
        self.assertEqual(attestation.model_family, IDENTITY.model_family)
        self.assertEqual(attestation.framework, IDENTITY.framework)
        self.assertEqual(attestation.context, IDENTITY.context)
        self.assertEqual(attestation.verdict, "APPROVE")
        self.assertEqual(attestation.key_id, "key-alpha")
        self.assertEqual(attestation.issued_at, "2026-12-11T12:00:00Z")
        self.assertEqual(attestation.expires_at, "2026-12-11T13:00:00Z")

    def test_signature_verifies_over_dsse_pae(self) -> None:
        attestation = make_connector().review(make_request())
        signed = signed_attestation_bytes(attestation)
        self.assertTrue(signed.startswith(b"DSSEv1 "))
        self.assertTrue(
            verifier(signed, attestation.signature),
            "the injected verifier must accept the signed DSSE PAE bytes",
        )

    def test_canonical_payload_excludes_the_signature(self) -> None:
        attestation = make_connector().review(make_request())
        changed_signature = replace(attestation, signature="c2lnbmF0dXJl")
        self.assertEqual(
            canonical_attestation_bytes(attestation),
            canonical_attestation_bytes(changed_signature),
        )

    def test_default_clock_is_timezone_aware(self) -> None:
        connector = make_connector(clock=None)
        attestation = connector.review(make_request())
        self.assertTrue(attestation.issued_at.endswith("Z"))

    def test_missing_tree_binding_is_refused(self) -> None:
        connector = make_connector()
        with self.assertRaises(ReviewerConnectorError):
            connector.review(make_request(tree_sha=None))

    def test_missing_policy_binding_is_refused(self) -> None:
        connector = make_connector()
        with self.assertRaises(ReviewerConnectorError):
            connector.review(make_request(policy_digest=None))

    def test_missing_evidence_binding_is_refused(self) -> None:
        connector = make_connector()
        with self.assertRaises(ReviewerConnectorError):
            connector.review(make_request(evidence_bundle_digest=None))

    def test_token_as_signature_is_refused(self) -> None:
        connector = make_connector(signer=lambda _payload: "ghp_" + "a" * 36)
        with self.assertRaises(ReviewerConnectorError):
            connector.review(make_request())

    def test_unsigned_marker_is_refused(self) -> None:
        connector = make_connector(signer=lambda _payload: "UNSIGNED")
        with self.assertRaises(ReviewerConnectorError):
            connector.review(make_request())

    def test_private_key_signature_is_refused(self) -> None:
        connector = make_connector(
            signer=lambda _payload: PRIVATE_MARKER
        )
        with self.assertRaises(ReviewerConnectorError):
            connector.review(make_request())

    def test_advisory_fixture_review_refuses_to_sign(self) -> None:
        connector = make_connector(can_sign=False)
        with self.assertRaises(ReviewerConnectorAdvisoryError):
            connector.review(make_request())

    def test_public_key_is_exposed(self) -> None:
        connector = make_connector()
        self.assertEqual(connector.public_key(), PUBLIC_KEY)


class CollectConnectorAttestationsTests(unittest.TestCase):
    def test_signing_connector_is_collected(self) -> None:
        batch = collect_connector_attestations(
            [make_connector()], make_request()
        )
        self.assertIsInstance(batch, ConnectorBatch)
        self.assertTrue(batch.ok)
        self.assertEqual(len(batch.attestations), 1)
        self.assertEqual(batch.advisory, ())
        self.assertEqual(batch.errors, ())

    def test_advisory_connector_is_never_asked_to_review(self) -> None:
        class AdvisoryConnector:
            def __init__(self) -> None:
                self.review_calls = 0

            def identity(self) -> SeatIdentity:
                return IDENTITY

            def public_key(self) -> bytes:
                return PUBLIC_KEY

            def can_sign(self) -> bool:
                return False

            def review(self, _request: ReviewRequest) -> Attestation:
                self.review_calls += 1
                raise AssertionError("an advisory connector must not be reviewed")

        advisor = AdvisoryConnector()
        batch = collect_connector_attestations([advisor], make_request())
        self.assertEqual(advisor.review_calls, 0)
        self.assertEqual(batch.attestations, ())
        self.assertEqual(batch.advisory, ("agent:alpha",))
        self.assertEqual(batch.errors, ())
        self.assertFalse(batch.ok)

    def test_advisory_connector_cannot_enter_quorum(self) -> None:
        valid_attestation = make_connector().review(make_request())

        class AdvisoryConnector:
            def identity(self) -> SeatIdentity:
                return IDENTITY

            def public_key(self) -> bytes:
                return PUBLIC_KEY

            def can_sign(self) -> bool:
                return False

            def review(self, _request: ReviewRequest) -> Attestation:
                return valid_attestation

        batch = collect_connector_attestations(
            [AdvisoryConnector()], make_request()
        )
        result = verify_quorum(
            batch.attestations,
            QuorumPolicy(
                required_seats=1,
                require_distinct_vendor=True,
                require_distinct_model_family=True,
                require_distinct_framework=True,
                require_distinct_context=True,
            ),
            change_id="7",
            repo="owner/repo",
            base_sha=BASE,
            head_sha=HEAD,
            signature_verifier=attestation_verifier,
            now=NOW,
            tree_sha=TREE,
            policy_digest=POLICY,
            evidence_bundle_digest=EVIDENCE,
            grant_id="grant-1",
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ())
        self.assertEqual(result.missing_seats, 1)

    def test_identity_mismatch_is_an_error(self) -> None:
        attestation = make_connector().review(make_request())
        other = replace(attestation, principal="agent:beta")

        class LyingConnector:
            def identity(self) -> SeatIdentity:
                return IDENTITY

            def public_key(self) -> bytes:
                return PUBLIC_KEY

            def can_sign(self) -> bool:
                return True

            def review(self, _request: ReviewRequest) -> Attestation:
                return other

        batch = collect_connector_attestations(
            [LyingConnector()], make_request()
        )
        self.assertEqual(batch.attestations, ())
        self.assertEqual(len(batch.errors), 1)
        self.assertIn("identity mismatch", batch.errors[0])

    def test_non_attestation_output_is_an_error(self) -> None:
        class BadConnector:
            def identity(self) -> SeatIdentity:
                return IDENTITY

            def public_key(self) -> bytes:
                return PUBLIC_KEY

            def can_sign(self) -> bool:
                return True

            def review(self, _request: ReviewRequest) -> object:
                return {"not": "an attestation"}

        batch = collect_connector_attestations([BadConnector()], make_request())
        self.assertEqual(batch.attestations, ())
        self.assertIn("did not return an Attestation", batch.errors[0])

    def test_signing_and_advisory_connectors_keep_only_signed_output(self) -> None:
        advisory = make_connector(
            identity=replace(IDENTITY, principal="agent:observer"),
            can_sign=False,
        )
        batch = collect_connector_attestations(
            [make_connector(), advisory], make_request()
        )
        self.assertEqual(len(batch.attestations), 1)
        self.assertEqual(batch.attestations[0].principal, "agent:alpha")
        self.assertEqual(batch.advisory, ("agent:observer",))
        self.assertTrue(batch.ok)


class CommandReviewerConnectorTests(unittest.TestCase):
    def test_command_connector_is_advisory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reviewer = ReviewerSpec(
                seat="primary_reviewer",
                principal="agent:alpha",
                command=("true",),
                vendor="vendor-a",
                model_family="model-a",
                framework="framework-a",
                context="ctx-a",
            )
            adapter = CommandReviewerAdapter(runner=lambda *a, **k: None)
            connector = CommandReviewerConnector(
                identity=IDENTITY,
                reviewer=reviewer,
                adapter=adapter,
            )
            self.assertFalse(connector.can_sign())
            self.assertIsInstance(connector, ReviewerConnector)
            with self.assertRaises(ReviewerConnectorAdvisoryError):
                connector.review(
                    make_request(worktree=Path(tmp))
                )


class LiveCommandReviewerConnectorTests(unittest.TestCase):
    def test_command_output_is_signed_through_the_live_connector(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reviewer = ReviewerSpec(
                seat="primary_reviewer",
                principal="agent:alpha",
                command=("true",),
                vendor="vendor-a",
                model_family="model-a",
                framework="framework-a",
                context="ctx-a",
            )

            def runner(_command, **kwargs):
                Path(kwargs["env"]["CH_REVIEW_FINDINGS_PATH"]).write_text(
                    '{"verdict":"APPROVE","findings":[]}', encoding="utf-8"
                )
                return type(
                    "Completed",
                    (),
                    {"returncode": 0, "stdout": "", "stderr": ""},
                )()

            connector = LiveCommandReviewerConnector(
                identity=IDENTITY,
                reviewer=reviewer,
                adapter=CommandReviewerAdapter(runner=runner),
                key_id="key-alpha",
                public_key=PUBLIC_KEY,
                signer=signer,
                clock=lambda: NOW,
            )
            attestation = connector.review(make_request(worktree=Path(tmp)))
            self.assertEqual(attestation.verdict, "APPROVE")
            self.assertEqual(attestation.key_id, "key-alpha")
            self.assertTrue(
                verifier(
                    signed_attestation_bytes(attestation),
                    attestation.signature,
                )
            )


if __name__ == "__main__":
    unittest.main()
