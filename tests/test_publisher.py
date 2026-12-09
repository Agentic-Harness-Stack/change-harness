from __future__ import annotations

import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness import dsse
from change_harness.permit import build_permit
from change_harness.publisher import (
    PublisherResult,
    verify_publisher_input,
)
from change_harness.verify import digest

# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded bootstrap
# lets the shared `helpers` module resolve in BOTH discovery and
# package-style runs. See #317 for the layering change that would remove it.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import make_bundle  # noqa: E402

BUILT_AT = datetime(2026, 11, 22, 0, 3, tzinfo=UTC)
VALID_AT = BUILT_AT + timedelta(minutes=1)


def signer(_pae: bytes) -> tuple[str, bytes]:
    return "gate-key", b"test-signature-bytes"


def make_evidence(bundle: dict) -> dict:
    return dsse.create_envelope(bundle, signer)


def make_detached(bundle: dict, **extra: object) -> dict:
    evidence: dict[str, object] = {
        "signature": "c2ln",
        "key_id": "gate-key",
        "evidence_bundle_digest": digest(bundle),
    }
    evidence.update(extra)
    return evidence


def scope(bundle: dict) -> dict:
    return {
        "repo": bundle["repo"],
        "base_sha": bundle["subject"]["base_sha"],
        "head_sha": bundle["subject"]["head_sha"],
        "tree_sha": bundle["subject"]["tree_sha"],
        "policy_digest": bundle["policy"]["bundle_digest"],
        "check_name": "change-harness/verdict",
    }


class PublisherVerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bundle = make_bundle()
        self.permit = build_permit(self.bundle, now=BUILT_AT)
        self.evidence = make_evidence(self.bundle)

    def verify(
        self,
        *,
        bundle: object | None = None,
        permit: object | None = None,
        evidence: object | None = None,
        now: datetime | str | None = None,
        extra: dict | None = None,
    ) -> PublisherResult:
        arguments = scope(self.bundle)
        if extra:
            arguments.update(extra)
        return verify_publisher_input(
            self.bundle if bundle is None else bundle,
            self.permit if permit is None else permit,
            self.evidence if evidence is None else evidence,
            now=VALID_AT if now is None else now,
            **arguments,
        )

    def test_valid_match_succeeds_with_signature_verification_unavailable(self) -> None:
        result = self.verify()

        self.assertTrue(result.ok)
        self.assertEqual(result.status, "success")
        self.assertEqual(result.signature_verification, "unavailable")
        self.assertEqual(result.signature_format, "dsse")
        self.assertEqual(result.evidence_bundle_digest, digest(self.bundle))
        self.assertEqual(result.repo, self.bundle["repo"])
        self.assertEqual(result.tree_sha, self.bundle["subject"]["tree_sha"])
        self.assertEqual(result.permit_digest, digest(self.permit))
        self.assertTrue(result.idempotency_key.startswith("sha256:"))
        document = result.to_dict()
        self.assertFalse(document["cryptographic_trust"])
        self.assertFalse(document["authorizes_merge"])
        self.assertEqual(document["policy_decision"], "not_evaluated")
        self.assertEqual(document["merge"], "not_performed")

    def test_repo_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"repo": "other/repo"})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("repo" in reason for reason in result.reasons))

    def test_base_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"base_sha": "d" * 40})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("base_sha" in reason for reason in result.reasons))

    def test_head_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"head_sha": "d" * 40})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("head_sha" in reason for reason in result.reasons))

    def test_tree_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"tree_sha": "d" * 40})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("tree" in reason for reason in result.reasons))

    def test_policy_mismatch_is_action_required(self) -> None:
        result = self.verify(extra={"policy_digest": "sha256:" + "9" * 64})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("policy_digest" in reason for reason in result.reasons))

    def test_permit_tree_mismatch_is_action_required(self) -> None:
        permit = dict(self.permit)
        permit["result_tree_sha"] = "d" * 40
        result = self.verify(permit=permit)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(any("tree" in reason for reason in result.reasons))

    def test_missing_permit_is_blocking(self) -> None:
        result = self.verify(permit={})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("permit" in reason for reason in result.reasons))

    def test_missing_evidence_is_blocking(self) -> None:
        result = self.verify(evidence={})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("evidence" in reason for reason in result.reasons))

    def test_missing_gate_signature_is_blocking(self) -> None:
        result = self.verify(evidence=dict(self.bundle))
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(
            any("signature" in reason for reason in result.reasons),
            result.reasons,
        )

    def test_expired_permit_is_action_required(self) -> None:
        result = self.verify(now=BUILT_AT + timedelta(minutes=11))
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("permit is expired", result.reasons)

    def test_not_yet_valid_permit_is_action_required(self) -> None:
        result = self.verify(now=BUILT_AT - timedelta(minutes=1))
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("permit is not yet valid", result.reasons)

    def test_malformed_event_digest_is_blocking(self) -> None:
        result = self.verify(extra={"policy_digest": "not-a-digest"})
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("digest" in reason for reason in result.reasons))

    def test_malformed_permit_digest_is_blocking(self) -> None:
        permit = dict(self.permit)
        permit["policy_digest"] = "sha256:ABC"
        result = self.verify(permit=permit)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("policy_digest" in reason for reason in result.reasons))

    def test_seen_delivery_id_is_action_required(self) -> None:
        result = verify_publisher_input(
            self.bundle,
            self.permit,
            self.evidence,
            now=VALID_AT,
            delivery_id="delivery-1",
            seen_delivery_ids=("delivery-1",),
            **scope(self.bundle),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("replay or duplicate signal", result.reasons)

    def test_evidence_duplicate_signal_is_action_required(self) -> None:
        result = self.verify(
            evidence=make_detached(self.bundle, duplicate=True),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("replay or duplicate signal", result.reasons)

    def test_seen_nonce_is_action_required(self) -> None:
        result = verify_publisher_input(
            self.bundle,
            self.permit,
            self.evidence,
            now=VALID_AT,
            seen_nonces=(self.bundle["nonce"],),
            **scope(self.bundle),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertIn("replay or duplicate signal", result.reasons)

    def test_secret_bearing_evidence_is_blocking_and_not_echoed(self) -> None:
        token = "ghp_" + "a" * 30
        result = self.verify(
            evidence=make_detached(self.bundle, token=token),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("secret" in reason for reason in result.reasons))
        self.assertNotIn(token, result.to_json())

    def test_absolute_path_evidence_is_blocking_and_not_echoed(self) -> None:
        path = "/home/owner/private/report.json"
        result = self.verify(
            evidence=make_detached(self.bundle, path=path),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "blocking")
        self.assertTrue(any("absolute path" in reason for reason in result.reasons))
        self.assertNotIn(path, result.to_json())

    def test_evidence_binding_mismatch_is_action_required(self) -> None:
        result = self.verify(
            evidence=make_detached(
                self.bundle, evidence_bundle_digest="sha256:" + "f" * 64
            ),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "action_required")
        self.assertTrue(
            any("does not match" in reason for reason in result.reasons)
        )

    def test_detached_signature_is_structurally_accepted_but_unavailable(self) -> None:
        result = self.verify(evidence=make_detached(self.bundle))
        self.assertTrue(result.ok)
        self.assertEqual(result.signature_verification, "unavailable")
        self.assertEqual(result.signature_format, "detached")

    def test_result_is_deterministic(self) -> None:
        first = self.verify()
        second = self.verify()
        self.assertEqual(first.to_json(), second.to_json())
        self.assertEqual(json.loads(first.to_json()), first.to_dict())

        reversed_bundle = dict(reversed(list(self.bundle.items())))
        third = self.verify(bundle=reversed_bundle)
        self.assertEqual(first.to_json(), third.to_json())


if __name__ == "__main__":
    unittest.main()
