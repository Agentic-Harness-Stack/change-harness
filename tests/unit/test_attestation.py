from __future__ import annotations

import unittest
from collections.abc import Callable
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime

from change_harness.verification.attestation import (
    APPROVE,
    REJECT,
    REASON_DUPLICATE_CONTEXT,
    REASON_DUPLICATE_FRAMEWORK,
    REASON_DUPLICATE_MODEL_FAMILY,
    REASON_DUPLICATE_PRINCIPAL,
    REASON_DUPLICATE_PRINCIPAL_SEAT,
    REASON_DUPLICATE_SEAT,
    REASON_DUPLICATE_VENDOR,
    REASON_EXPIRED,
    REASON_INVALID_SIGNATURE,
    REASON_NOT_APPROVE,
    REASON_NOT_YET_VALID,
    REASON_SEAT_BINDING_MISMATCH,
    REASON_SUBJECT_MISMATCH,
    REASON_UNTRUSTED_SEAT,
    Attestation,
    QuorumPolicy,
    SeatBinding,
    SeatRegistry,
    verify_quorum,
)

BASE = "a" * 40
HEAD = "b" * 40
WRONG = "c" * 40
NOW = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)
ISSUED = "2026-11-23T06:00:00Z"
EXPIRES = "2026-11-23T18:00:00Z"
VALID_SIGNATURE = "sig:valid"

SECOND = {
    "attestation_id": "att-2",
    "seat": "reviewer-2",
    "principal": "agent-beta",
    "vendor": "vendor-b",
    "model_family": "model-b",
    "framework": "framework-b",
    "context": "ctx-b",
}


def make_attestation(**overrides: object) -> Attestation:
    values: dict[str, object] = {
        "attestation_id": "att-1",
        "change_id": "42",
        "repo": "github:example/change-harness",
        "base_sha": BASE,
        "head_sha": HEAD,
        "seat": "reviewer-1",
        "principal": "agent-alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "verdict": APPROVE,
        "issued_at": ISSUED,
        "expires_at": EXPIRES,
        "signature": VALID_SIGNATURE,
    }
    values.update(overrides)
    return Attestation(**values)


def make_policy(**overrides: object) -> QuorumPolicy:
    values: dict[str, object] = {
        "required_seats": 2,
        "require_distinct_vendor": True,
        "require_distinct_model_family": True,
        "require_distinct_framework": True,
        "require_distinct_context": True,
    }
    values.update(overrides)
    return QuorumPolicy(**values)


def valid_signature(attestation: Attestation) -> bool:
    return attestation.signature == VALID_SIGNATURE


SUBJECT: dict[str, str] = {
    "change_id": "42",
    "repo": "github:example/change-harness",
    "base_sha": BASE,
    "head_sha": HEAD,
}


def verify(
    attestations: list[Attestation],
    policy: QuorumPolicy,
    *,
    verifier: Callable[[Attestation], bool] = valid_signature,
    now: datetime = NOW,
    registry: SeatRegistry | None = None,
    require_registry: bool = False,
    require_key_ids: bool = False,
    **subject: str,
):
    expected = dict(SUBJECT)
    expected.update(subject)
    return verify_quorum(
        attestations,
        policy,
        signature_verifier=verifier,
        now=now,
        registry=registry,
        require_registry=require_registry,
        require_key_ids=require_key_ids,
        **expected,
    )


class AttestationValidationTests(unittest.TestCase):
    def test_rejects_empty_required_text(self) -> None:
        fields = (
            "attestation_id",
            "change_id",
            "repo",
            "seat",
            "principal",
            "vendor",
            "model_family",
            "framework",
            "context",
            "signature",
        )
        for field in fields:
            for value in ("", "   "):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        make_attestation(**{field: value})

    def test_rejects_invalid_shas(self) -> None:
        for field in ("base_sha", "head_sha"):
            for value in ("abc", "g" * 40, "a" * 39, "a" * 41):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        make_attestation(**{field: value})

    def test_rejects_non_utc_or_unparseable_timestamps(self) -> None:
        for field in ("issued_at", "expires_at"):
            for value in ("", "not-a-time", "2026-11-23T06:00:00"):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        make_attestation(**{field: value})

    def test_accepts_offset_timestamps(self) -> None:
        attestation = make_attestation(
            issued_at="2026-11-23T14:00:00+08:00",
            expires_at="2026-11-24T02:00:00+08:00",
        )
        self.assertEqual(attestation.issued_at, "2026-11-23T14:00:00+08:00")

    def test_rejects_unknown_verdict(self) -> None:
        with self.assertRaises(ValueError):
            make_attestation(verdict="MAYBE")
        self.assertEqual(make_attestation(verdict=REJECT).verdict, REJECT)

    def test_is_frozen(self) -> None:
        attestation = make_attestation()
        with self.assertRaises(FrozenInstanceError):
            attestation.seat = "reviewer-2"  # type: ignore[misc]

    def test_key_id_is_optional_and_validated(self) -> None:
        self.assertIsNone(make_attestation().key_id)
        self.assertEqual(make_attestation(key_id="key-a").key_id, "key-a")
        for value in ("", "   ", 5, b"key"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    make_attestation(key_id=value)


class SeatBindingValidationTests(unittest.TestCase):
    def test_key_id_is_optional_and_validated(self) -> None:
        binding = SeatBinding(
            "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
        )
        self.assertIsNone(binding.key_id)
        keyed = SeatBinding(
            "reviewer-1",
            "agent-alpha",
            "vendor-a",
            "model-a",
            "framework-a",
            "ctx-a",
            key_id="key-a",
        )
        self.assertEqual(keyed.key_id, "key-a")
        for value in ("", "   ", 5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    SeatBinding(
                        "reviewer-1",
                        "agent-alpha",
                        "vendor-a",
                        "model-a",
                        "framework-a",
                        "ctx-a",
                        key_id=value,
                    )


class QuorumPolicyValidationTests(unittest.TestCase):
    def test_requires_positive_integer_seats(self) -> None:
        for value in (0, -1, "2", True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    make_policy(required_seats=value)

    def test_requires_boolean_flags(self) -> None:
        with self.assertRaises(ValueError):
            make_policy(require_distinct_vendor="true")

    def test_rejects_removed_author_and_fixer_fields(self) -> None:
        with self.assertRaises(TypeError):
            QuorumPolicy(
                required_seats=1,
                require_distinct_vendor=True,
                require_distinct_model_family=True,
                require_distinct_framework=True,
                require_distinct_context=True,
                author_principal="author",
            )
        with self.assertRaises(TypeError):
            QuorumPolicy(
                required_seats=1,
                require_distinct_vendor=True,
                require_distinct_model_family=True,
                require_distinct_framework=True,
                require_distinct_context=True,
                fixer_principals=("fixer",),
            )

    def test_required_seat_names_are_normalized_and_unique(self) -> None:
        policy = make_policy(required_seat_names=["reviewer-1", "reviewer-2"])
        self.assertEqual(policy.required_seat_names, ("reviewer-1", "reviewer-2"))
        self.assertEqual(make_policy().required_seat_names, ())
        invalid = (
            "reviewer-1",
            ("reviewer-1", "reviewer-1"),
            ("reviewer-1", ""),
            ("reviewer-1", "   "),
            ("reviewer-1", 5),
            5,
        )
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    make_policy(required_seat_names=value)

    def test_required_seat_names_allow_zero_required_seats(self) -> None:
        policy = make_policy(
            required_seats=0,
            required_seat_names=("reviewer-1", "reviewer-2"),
        )
        self.assertEqual(policy.required_seats, 0)
        self.assertEqual(policy.required_seat_names, ("reviewer-1", "reviewer-2"))


class VerifyQuorumTests(unittest.TestCase):
    def test_accepts_valid_quorum(self) -> None:
        first = make_attestation()
        second = make_attestation(**SECOND)
        result = verify([first, second], make_policy())
        self.assertTrue(result.ok)
        self.assertEqual(result.accepted_principals, ("agent-alpha", "agent-beta"))
        self.assertEqual(result.required_seats, 2)
        self.assertEqual(result.missing_seats, 0)
        self.assertEqual(result.rejections, ())
        self.assertEqual(len(result.accepted_attestations), 2)
        self.assertRegex(result.authority_set_hash, r"^sha256:[0-9a-f]{64}$")

    def test_result_is_deterministic_across_input_order(self) -> None:
        first = make_attestation()
        second = make_attestation(**SECOND)
        forward = verify([first, second], make_policy())
        reverse = verify([second, first], make_policy())
        self.assertEqual(forward.accepted_principals, reverse.accepted_principals)
        self.assertEqual(forward.authority_set_hash, reverse.authority_set_hash)
        self.assertEqual(
            [item.attestation_id for item in forward.accepted_attestations],
            [item.attestation_id for item in reverse.accepted_attestations],
        )

    def test_authority_hash_changes_with_key_id(self) -> None:
        unkeyed = verify(
            [make_attestation(), make_attestation(**SECOND)], make_policy()
        )
        keyed = verify(
            [
                make_attestation(key_id="key-a"),
                make_attestation(**SECOND, key_id="key-b"),
            ],
            make_policy(),
        )
        changed = verify(
            [
                make_attestation(key_id="key-c"),
                make_attestation(**SECOND, key_id="key-b"),
            ],
            make_policy(),
        )
        self.assertTrue(unkeyed.ok)
        self.assertTrue(keyed.ok)
        self.assertTrue(changed.ok)
        self.assertNotEqual(unkeyed.authority_set_hash, keyed.authority_set_hash)
        self.assertNotEqual(keyed.authority_set_hash, changed.authority_set_hash)

    def test_rejects_shortfall(self) -> None:
        result = verify([make_attestation()], make_policy())
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ("agent-alpha",))
        self.assertEqual(result.missing_seats, 1)
        self.assertEqual(result.rejections, ())

    def test_requires_distinct_vendor_model_family_framework_context(self) -> None:
        cases = (
            ("vendor", "vendor-a", REASON_DUPLICATE_VENDOR),
            ("model_family", "model-a", REASON_DUPLICATE_MODEL_FAMILY),
            ("framework", "framework-a", REASON_DUPLICATE_FRAMEWORK),
            ("context", "ctx-a", REASON_DUPLICATE_CONTEXT),
        )
        for field, duplicate_value, code in cases:
            with self.subTest(field=field):
                second = make_attestation(**{**SECOND, field: duplicate_value})
                result = verify([make_attestation(), second], make_policy())
                self.assertFalse(result.ok)
                self.assertEqual(result.accepted_principals, ("agent-alpha",))
                self.assertEqual(result.missing_seats, 1)
                self.assertEqual([item.code for item in result.rejections], [code])

    def test_ignores_distinctness_when_policy_does_not_require_it(self) -> None:
        first = make_attestation()
        second = make_attestation(
            attestation_id="att-2",
            seat="reviewer-2",
            principal="agent-beta",
        )
        policy = make_policy(
            require_distinct_vendor=False,
            require_distinct_model_family=False,
            require_distinct_framework=False,
            require_distinct_context=False,
        )
        result = verify([first, second], policy)
        self.assertTrue(result.ok)
        self.assertEqual(result.rejections, ())

    def test_attestation_binds_policy_evidence_tree_and_grant(self) -> None:
        extra = {
            "tree_sha": "c" * 40,
            "policy_digest": "sha256:" + "1" * 64,
            "evidence_bundle_digest": "sha256:" + "2" * 64,
            "grant_id": "grant-1",
        }
        first = make_attestation(**extra)
        second = make_attestation(**{**SECOND, **extra})
        result = verify_quorum(
            [first, second],
            make_policy(),
            change_id="42",
            repo="github:example/change-harness",
            base_sha=BASE,
            head_sha=HEAD,
            signature_verifier=valid_signature,
            now=NOW,
            **extra,
        )
        self.assertTrue(result.ok)
        bad = dict(extra)
        bad["grant_id"] = "other"
        rejected = verify_quorum(
            [first, second],
            make_policy(),
            change_id="42",
            repo="github:example/change-harness",
            base_sha=BASE,
            head_sha=HEAD,
            signature_verifier=valid_signature,
            now=NOW,
            **bad,
        )
        self.assertFalse(rejected.ok)
        self.assertIn("BINDING_MISMATCH", [item.code for item in rejected.rejections])

    def test_registry_binds_seat_identity(self) -> None:
        first = make_attestation()
        second = make_attestation(**SECOND)
        registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
                ),
                ("reviewer-2", "agent-beta"): SeatBinding(
                    "reviewer-2", "agent-beta", "vendor-b", "model-b", "framework-b", "ctx-b"
                ),
            }
        )
        result = verify([first, second], make_policy(), registry=registry, require_registry=True)
        self.assertTrue(result.ok)

    def test_registry_rejects_spoofed_independence(self) -> None:
        first = make_attestation()
        spoofed = make_attestation(**{**SECOND, "vendor": "vendor-a"})
        registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
                ),
                ("reviewer-2", "agent-beta"): SeatBinding(
                    "reviewer-2", "agent-beta", "vendor-b", "model-b", "framework-b", "ctx-b"
                ),
            }
        )
        result = verify([first, spoofed], make_policy(), registry=registry, require_registry=True)
        self.assertFalse(result.ok)
        self.assertIn(REASON_SEAT_BINDING_MISMATCH, [item.code for item in result.rejections])

    def test_registry_rejects_unknown_principal(self) -> None:
        first = make_attestation()
        second = make_attestation(**SECOND)
        registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
                )
            }
        )
        result = verify([first, second], make_policy(), registry=registry, require_registry=True)
        self.assertFalse(result.ok)
        self.assertIn(REASON_UNTRUSTED_SEAT, [item.code for item in result.rejections])

    def test_registry_key_id_must_match_attestation(self) -> None:
        registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1",
                    "agent-alpha",
                    "vendor-a",
                    "model-a",
                    "framework-a",
                    "ctx-a",
                    key_id="key-a",
                ),
                ("reviewer-2", "agent-beta"): SeatBinding(
                    "reviewer-2",
                    "agent-beta",
                    "vendor-b",
                    "model-b",
                    "framework-b",
                    "ctx-b",
                    key_id="key-b",
                ),
            }
        )
        accepted = verify(
            [
                make_attestation(key_id="key-a"),
                make_attestation(**SECOND, key_id="key-b"),
            ],
            make_policy(),
            registry=registry,
            require_registry=True,
        )
        self.assertTrue(accepted.ok)

        mismatched = verify(
            [
                make_attestation(key_id="key-x"),
                make_attestation(**SECOND, key_id="key-b"),
            ],
            make_policy(),
            registry=registry,
            require_registry=True,
        )
        self.assertFalse(mismatched.ok)
        self.assertIn(
            REASON_SEAT_BINDING_MISMATCH,
            [item.code for item in mismatched.rejections],
        )

        omitted = verify(
            [make_attestation(), make_attestation(**SECOND, key_id="key-b")],
            make_policy(),
            registry=registry,
            require_registry=True,
        )
        self.assertFalse(omitted.ok)
        self.assertIn(
            REASON_SEAT_BINDING_MISMATCH,
            [item.code for item in omitted.rejections],
        )

    def test_registry_is_required_when_requested(self) -> None:
        with self.assertRaises(ValueError):
            verify([make_attestation()], make_policy(), require_registry=True)

    def test_registry_rejects_two_principals_sharing_one_seat(self) -> None:
        first = make_attestation()
        shared_seat = make_attestation(
            attestation_id="att-shared-seat",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
                ),
                ("reviewer-1", "agent-beta"): SeatBinding(
                    "reviewer-1", "agent-beta", "vendor-b", "model-b", "framework-b", "ctx-b"
                ),
            }
        )
        result = verify(
            [first, shared_seat],
            make_policy(),
            registry=registry,
            require_registry=True,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ("agent-alpha",))
        self.assertEqual(
            [item.code for item in result.rejections],
            [REASON_DUPLICATE_SEAT],
        )

    def test_registry_rejects_unregistered_seat_even_when_required(self) -> None:
        first = make_attestation()
        second = make_attestation(**SECOND)
        registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
                )
            }
        )
        result = verify(
            [first, second],
            make_policy(required_seat_names=("reviewer-1", "reviewer-2")),
            registry=registry,
            require_registry=True,
        )
        self.assertFalse(result.ok)
        self.assertIn(REASON_UNTRUSTED_SEAT, [item.code for item in result.rejections])
        self.assertEqual(result.missing_seat_names, ("reviewer-2",))

    def test_registry_accepts_distinct_registered_seats(self) -> None:
        registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
                ),
                ("reviewer-2", "agent-beta"): SeatBinding(
                    "reviewer-2", "agent-beta", "vendor-b", "model-b", "framework-b", "ctx-b"
                ),
            }
        )
        result = verify(
            [make_attestation(), make_attestation(**SECOND)],
            make_policy(required_seat_names=("reviewer-1", "reviewer-2")),
            registry=registry,
            require_registry=True,
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.missing_seats, 0)

    def test_registry_key_ids_can_be_required(self) -> None:
        keyed_registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1",
                    "agent-alpha",
                    "vendor-a",
                    "model-a",
                    "framework-a",
                    "ctx-a",
                    key_id="key-a",
                ),
                ("reviewer-2", "agent-beta"): SeatBinding(
                    "reviewer-2",
                    "agent-beta",
                    "vendor-b",
                    "model-b",
                    "framework-b",
                    "ctx-b",
                    key_id="key-b",
                ),
            }
        )
        keyed = verify(
            [
                make_attestation(key_id="key-a"),
                make_attestation(**SECOND, key_id="key-b"),
            ],
            make_policy(),
            registry=keyed_registry,
            require_registry=True,
            require_key_ids=True,
        )
        self.assertTrue(keyed.ok)

        unkeyed_registry = SeatRegistry(
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1", "agent-alpha", "vendor-a", "model-a", "framework-a", "ctx-a"
                ),
                ("reviewer-2", "agent-beta"): SeatBinding(
                    "reviewer-2", "agent-beta", "vendor-b", "model-b", "framework-b", "ctx-b"
                ),
            }
        )
        unkeyed = verify(
            [make_attestation(), make_attestation(**SECOND)],
            make_policy(),
            registry=unkeyed_registry,
            require_registry=True,
            require_key_ids=True,
        )
        self.assertFalse(unkeyed.ok)
        self.assertIn(
            REASON_SEAT_BINDING_MISMATCH,
            [item.code for item in unkeyed.rejections],
        )

    def test_registered_author_like_principals_are_accepted(self) -> None:
        for principal in ("author", "fixer"):
            with self.subTest(principal=principal):
                attestation = make_attestation(
                    principal=principal,
                    seat=f"reviewer-{principal}",
                )
                registry = SeatRegistry(
                    {
                        (attestation.seat, principal): SeatBinding(
                            attestation.seat,
                            principal,
                            attestation.vendor,
                            attestation.model_family,
                            attestation.framework,
                            attestation.context,
                        )
                    }
                )
                result = verify(
                    [attestation],
                    make_policy(required_seats=1),
                    registry=registry,
                    require_registry=True,
                )
                self.assertTrue(result.ok)
                self.assertEqual(result.accepted_principals, (principal,))
                self.assertEqual(result.rejections, ())

    def test_rejects_expired_attestation(self) -> None:
        result = verify(
            [make_attestation(expires_at="2026-11-23T11:59:59Z")],
            make_policy(required_seats=1),
        )
        self.assertFalse(result.ok)
        self.assertEqual([item.code for item in result.rejections], [REASON_EXPIRED])

    def test_rejects_not_yet_valid_attestation(self) -> None:
        result = verify(
            [make_attestation(issued_at="2026-11-23T12:00:01Z")],
            make_policy(required_seats=1),
        )
        self.assertFalse(result.ok)
        self.assertEqual([item.code for item in result.rejections], [REASON_NOT_YET_VALID])

    def test_rejects_subject_mismatch(self) -> None:
        cases = (
            {"change_id": "43"},
            {"repo": "github:other/change-harness"},
            {"base_sha": WRONG},
            {"head_sha": WRONG},
        )
        for subject in cases:
            with self.subTest(subject=subject):
                result = verify(
                    [make_attestation()],
                    make_policy(required_seats=1),
                    **subject,
                )
                self.assertFalse(result.ok)
                self.assertEqual(
                    [item.code for item in result.rejections],
                    [REASON_SUBJECT_MISMATCH],
                )

    def test_rejects_forged_signature(self) -> None:
        result = verify(
            [make_attestation(signature="sig:forged")],
            make_policy(required_seats=1),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ())
        self.assertEqual([item.code for item in result.rejections], [REASON_INVALID_SIGNATURE])

    def test_rejects_verifier_false_and_exceptions(self) -> None:
        def reject_all(_: Attestation) -> bool:
            return False

        def explode(_: Attestation) -> bool:
            raise RuntimeError("verifier unavailable")

        for verifier in (reject_all, explode):
            with self.subTest(verifier=verifier.__name__):
                result = verify(
                    [make_attestation()],
                    make_policy(required_seats=1),
                    verifier=verifier,
                )
                self.assertFalse(result.ok)
                self.assertEqual(
                    [item.code for item in result.rejections],
                    [REASON_INVALID_SIGNATURE],
                )

    def test_calls_signature_verifier_for_every_candidate(self) -> None:
        seen: list[str] = []

        def recording(attestation: Attestation) -> bool:
            seen.append(attestation.attestation_id)
            return True

        valid = make_attestation(attestation_id="att-valid")
        expired = make_attestation(
            attestation_id="att-expired",
            expires_at="2026-11-23T11:00:00Z",
        )
        result = verify(
            [expired, valid],
            make_policy(required_seats=1),
            verifier=recording,
        )
        self.assertEqual(seen, ["att-expired", "att-valid"])
        self.assertTrue(result.ok)
        self.assertEqual(result.accepted_principals, ("agent-alpha",))

    def test_rejects_duplicate_principal(self) -> None:
        first = make_attestation()
        second = make_attestation(
            attestation_id="att-2",
            seat="reviewer-2",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        result = verify([first, second], make_policy())
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ("agent-alpha",))
        self.assertEqual(result.missing_seats, 1)
        self.assertEqual(
            [item.code for item in result.rejections],
            [REASON_DUPLICATE_PRINCIPAL],
        )

    def test_rejects_duplicate_principal_seat(self) -> None:
        first = make_attestation()
        duplicate = make_attestation(attestation_id="att-2")
        result = verify([first, duplicate], make_policy())
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ("agent-alpha",))
        self.assertEqual(
            [item.code for item in result.rejections],
            [REASON_DUPLICATE_PRINCIPAL_SEAT],
        )

    def test_rejects_two_principals_sharing_one_seat(self) -> None:
        first = make_attestation()
        shared_seat = make_attestation(
            attestation_id="att-shared-seat",
            principal="agent-beta",
            vendor="vendor-b",
            model_family="model-b",
            framework="framework-b",
            context="ctx-b",
        )
        result = verify([first, shared_seat], make_policy())
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ("agent-alpha",))
        self.assertEqual(result.missing_seats, 1)
        self.assertEqual(
            [item.code for item in result.rejections],
            [REASON_DUPLICATE_SEAT],
        )

    def test_required_seat_names_must_all_be_present(self) -> None:
        first = make_attestation()
        second = make_attestation(**SECOND)
        accepted = verify(
            [first, second],
            make_policy(required_seat_names=("reviewer-1", "reviewer-2")),
        )
        self.assertTrue(accepted.ok)
        self.assertEqual(accepted.required_seats, 2)

        missing_name = verify(
            [first, second],
            make_policy(required_seat_names=("reviewer-1", "reviewer-3")),
        )
        self.assertFalse(missing_name.ok)
        self.assertEqual(missing_name.missing_seats, 1)
        self.assertEqual(missing_name.missing_seat_names, ("reviewer-3",))

    def test_required_seat_names_raise_the_effective_seat_requirement(self) -> None:
        first = make_attestation()
        second = make_attestation(**SECOND)
        result = verify(
            [first, second],
            make_policy(
                required_seats=0,
                required_seat_names=("reviewer-1", "reviewer-2"),
            ),
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.required_seats, 2)
        self.assertEqual(result.missing_seats, 0)
        self.assertEqual(result.missing_seat_names, ())

    def test_rejects_non_approve_verdict(self) -> None:
        result = verify(
            [make_attestation(verdict=REJECT)],
            make_policy(required_seats=1),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.accepted_principals, ())
        self.assertEqual([item.code for item in result.rejections], [REASON_NOT_APPROVE])

    def test_rejects_naive_now(self) -> None:
        with self.assertRaises(ValueError):
            verify_quorum(
                [make_attestation()],
                make_policy(required_seats=1),
                change_id="42",
                repo="github:example/change-harness",
                base_sha=BASE,
                head_sha=HEAD,
                signature_verifier=valid_signature,
                now=datetime(2026, 11, 23, 12, 0, 0),
            )


if __name__ == "__main__":
    unittest.main()