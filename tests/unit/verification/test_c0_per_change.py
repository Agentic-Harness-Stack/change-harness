from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest

from change_harness.policy import load_policy
from change_harness.root.c0_approval import C0Proof, InMemoryNonceStore
from change_harness.verification import root_approval
from change_harness.verification.verify import (
    _c0_approval_errors,
    _c0_per_change_errors,
    digest,
)

REPO = Path(__file__).resolve().parents[3]
CHANGED = ["src/change_harness/root/c0_approval.py"]


def _policy() -> dict:
    policy = deepcopy(load_policy(REPO / "policies/change-harness.policy.json"))
    policy["c0_approval"] = {"root_threshold": 2, "seat_threshold": 2}
    return policy


def _payload(policy: dict) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "repo": "Agentic-Harness-Stack/change-harness",
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "candidate_tree": "c" * 40,
        "policy_digest": "sha256:" + "3" * 64,
        "epoch": 1,
        "c0_paths_digest": root_approval.c0_paths_digest(
            policy, root_approval.default_classifier(policy), CHANGED
        ),
        "evidence_collection_digest": digest({"collected": ["a"]}),
        "evidence_summary_digest": digest({"summary": "s"}),
        "verifier_provenance_digest": digest({"provenance": "p"}),
        "seat_registry_digest": digest({"registry": 1}),
        "seat_registry_version": 3,
        "seat_registry_epoch": 5,
        "nonce": "nonce-1",
        "issued_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=5)).isoformat(),
    }


def _bundle(payload: dict) -> dict:
    return {
        "repo": "Agentic-Harness-Stack/change-harness",
        "subject": {"base_sha": "a" * 40, "head_sha": "b" * 40, "tree_sha": "c" * 40},
        "policy": {"bundle_digest": "sha256:" + "3" * 64},
        "evidence_collection": {"collected": ["a"]},
        "evidence_summary": {"summary": "s"},
        "verifier_provenance": {"provenance": "p"},
        "seat_registry_digest": digest({"registry": 1}),
        "seat_registry_version": 3,
        "seat_registry_epoch": 5,
    }


def _permit(payload: dict) -> dict:
    return {
        "repo": payload["repo"],
        "base_sha": payload["base_sha"],
        "head_sha": payload["head_sha"],
        "result_tree_sha": payload["candidate_tree"],
        "policy_digest": payload["policy_digest"],
        "epoch": payload["epoch"],
    }


def _proofs() -> list[C0Proof]:
    return [
        C0Proof("root", "root-a", Path("a.pub"), "sig-a"),
        C0Proof("root", "root-b", Path("b.pub"), "sig-b"),
        C0Proof("c0-seat", "seat-a", Path("sa.pub"), "sig-sa", "seat-a", "principal-a"),
        C0Proof("c0-seat", "seat-b", Path("sb.pub"), "sig-sb", "seat-b", "principal-b", "verified"),
    ]


class C0PerChangeTests(unittest.TestCase):
    def _run(
        self,
        *,
        payload=None,
        proofs=None,
        binding=True,
        policy=None,
        permit=None,
        bundle=None,
        changed_paths=CHANGED,
        nonce_store=None,
        shared_store=None,
        seat_registry=None,
    ):
        active_policy = policy if policy is not None else _policy()
        current_payload = payload if payload is not None else _payload(active_policy)
        current_bundle = bundle if bundle is not None else _bundle(current_payload)
        current_permit = permit if permit is not None else _permit(current_payload)
        live = {}
        if binding:
            live["c0_approval"] = {
                "payload": current_payload,
                "proofs": proofs if proofs is not None else _proofs(),
                "verify_signature": lambda payload, sig, key: True,
                "nonce_store": shared_store if shared_store is not None else (
                    nonce_store if nonce_store is not None else InMemoryNonceStore()
                ),
            }
            if seat_registry is not None:
                live["c0_approval"]["seat_registry"] = seat_registry
        return _c0_per_change_errors(
            active_policy,
            live,
            now=datetime.now(timezone.utc),
            permit=current_permit,
            bundle=current_bundle,
            changed_paths=changed_paths,
            classify=None,
        )

    def test_valid_per_change_approval(self) -> None:
        policy = _policy()
        payload = _payload(policy)
        permit = _permit(payload)
        self.assertEqual(
            _c0_per_change_errors(
                policy,
                {
                    "c0_approval": {
                        "payload": payload,
                        "proofs": _proofs(),
                        "verify_signature": lambda payload, sig, key: True,
                        "nonce_store": InMemoryNonceStore(),
                    }
                },
                now=datetime.now(timezone.utc),
                permit=permit,
                bundle=_bundle(payload),
                changed_paths=CHANGED,
                classify=None,
            ),
            [],
        )
        self.assertEqual(permit["c0_approval"]["path"], "per-change-root-plus-seats")
        self.assertEqual(
            permit["c0_approval"]["seat_registry_digest"],
            payload["seat_registry_digest"],
        )
        self.assertEqual(permit["c0_approval"]["seat_registry_version"], 3)
        self.assertEqual(permit["c0_approval"]["seat_registry_epoch"], 5)
        self.assertTrue(
            permit["c0_approval"]["payload_digest"].startswith("sha256:")
        )

    def test_missing_binding_fails_closed(self) -> None:
        errors = self._run(binding=False)
        self.assertTrue(any("live binding" in error for error in errors))

    def test_missing_or_none_nonce_store_fails_closed(self) -> None:
        for nonce_store in (None, object()):
            with self.subTest(nonce_store=type(nonce_store).__name__):
                policy = _policy()
                payload = _payload(policy)
                bucket = {
                    "payload": payload,
                    "proofs": _proofs(),
                    "verify_signature": lambda payload, sig, key: True,
                }
                if nonce_store is not None:
                    bucket["nonce_store"] = nonce_store
                errors = _c0_per_change_errors(
                    policy,
                    {"c0_approval": bucket},
                    now=datetime.now(timezone.utc),
                    permit=_permit(payload),
                    bundle=_bundle(payload),
                    changed_paths=CHANGED,
                    classify=None,
                )
                self.assertIn("C0 approval has no nonce store", " ".join(errors))

    def test_shipped_policy_fails_closed_without_binding_or_nonce_store(self) -> None:
        policy = load_policy(REPO / "policies/change-harness.policy.json")
        payload = _payload(policy)
        permit = _permit(payload)
        bundle = _bundle(payload)
        errors = _c0_per_change_errors(
            policy,
            {},
            now=datetime.now(timezone.utc),
            permit=permit,
            bundle=bundle,
            changed_paths=CHANGED,
            classify=None,
        )
        self.assertTrue(any("live binding" in error for error in errors), errors)
        errors = _c0_per_change_errors(
            policy,
            {
                "c0_approval": {
                    "payload": payload,
                    "proofs": _proofs(),
                    "verify_signature": lambda payload, sig, key: True,
                }
            },
            now=datetime.now(timezone.utc),
            permit=permit,
            bundle=bundle,
            changed_paths=CHANGED,
            classify=None,
        )
        self.assertTrue(any("no nonce store" in error for error in errors), errors)

    def test_payload_binding_rejects_every_other_change_field(self) -> None:
        policy = _policy()
        for field, value in (
            ("repo", "other/repo"),
            ("base_sha", "d" * 40),
            ("head_sha", "e" * 40),
            ("candidate_tree", "f" * 40),
            ("policy_digest", "sha256:" + "4" * 64),
            ("epoch", 2),
            ("c0_paths_digest", digest({"c0": []})),
            ("evidence_collection_digest", digest({"collected": ["other"]})),
            ("evidence_summary_digest", digest({"summary": "other"})),
            ("verifier_provenance_digest", digest({"provenance": "other"})),
            ("seat_registry_digest", digest({"registry": 2})),
            ("seat_registry_version", 4),
            ("seat_registry_epoch", 6),
        ):
            with self.subTest(field=field):
                original = _payload(policy)
                bundle = _bundle(original)
                permit = _permit(original)
                payload = dict(original)
                payload[field] = value
                errors = self._run(
                    policy=policy,
                    payload=payload,
                    permit=permit,
                    bundle=bundle,
                )
                self.assertTrue(
                    any(field in error for error in errors), errors
                )

    def test_missing_evidence_binding_or_changed_paths_fails_closed(self) -> None:
        policy = _policy()
        payload = _payload(policy)
        bundle = _bundle(payload)
        bundle.pop("evidence_collection")
        bundle.pop("evidence_summary")
        self.assertTrue(
            any("cannot bind evidence_collection_digest" in e for e in self._run(policy=policy, payload=payload, bundle=bundle))
        )
        provenance_bundle = _bundle(payload)
        provenance_bundle.pop("verifier_provenance")
        self.assertTrue(
            any("verifier_provenance_digest" in e for e in self._run(policy=policy, payload=payload, bundle=provenance_bundle))
        )
        self.assertTrue(
            any("without changed paths" in e for e in self._run(policy=policy, payload=payload, changed_paths=None))
        )

    def test_one_seat_or_one_root_fails(self) -> None:
        proofs = _proofs()
        self.assertTrue(any("root threshold" in e for e in self._run(proofs=proofs[1:])))
        self.assertTrue(any("seat threshold" in e for e in self._run(proofs=proofs[:3])))

    def test_signature_failure_fails(self) -> None:
        policy = _policy()
        payload = _payload(policy)
        errors = _c0_per_change_errors(
            policy,
            {
                "c0_approval": {
                    "payload": payload,
                    "proofs": _proofs(),
                    "verify_signature": lambda payload, sig, key: False,
                    "nonce_store": InMemoryNonceStore(),
                }
            },
            now=datetime.now(timezone.utc),
            permit=_permit(payload),
            bundle=_bundle(payload),
            changed_paths=CHANGED,
            classify=None,
        )
        self.assertTrue(any("invalid signature" in error for error in errors))

    def test_shared_nonce_store_rejects_replay(self) -> None:
        policy = _policy()
        payload = _payload(policy)
        store = InMemoryNonceStore()
        binding = {
            "c0_approval": {
                "payload": payload,
                "proofs": _proofs(),
                "verify_signature": lambda payload, sig, key: True,
                "nonce_store": store,
            }
        }
        permit = _permit(payload)
        self.assertEqual(
            _c0_per_change_errors(
                policy, binding, now=datetime.now(timezone.utc), permit=permit,
                bundle=_bundle(payload), changed_paths=CHANGED, classify=None,
            ),
            [],
        )
        errors = _c0_per_change_errors(
            policy, binding, now=datetime.now(timezone.utc), permit=permit,
            bundle=_bundle(payload), changed_paths=CHANGED, classify=None,
        )
        self.assertTrue(any("nonce" in error for error in errors))

    def test_missing_seat_registry_binding_fails_closed(self) -> None:
        policy = _policy()
        payload = _payload(policy)
        bundle = _bundle(payload)
        for field in (
            "seat_registry_digest",
            "seat_registry_version",
            "seat_registry_epoch",
        ):
            bundle.pop(field)
        errors = self._run(policy=policy, payload=payload, bundle=bundle)
        self.assertTrue(
            any("seat_registry" in error for error in errors), errors
        )

    def test_seat_registry_section_is_derived_when_explicit_fields_absent(self) -> None:
        policy = _policy()
        payload = _payload(policy)
        bundle = _bundle(payload)
        registry = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 3,
            "epoch": 5,
            "bindings": [],
            "digest": payload["seat_registry_digest"],
        }
        for field in (
            "seat_registry_digest",
            "seat_registry_version",
            "seat_registry_epoch",
        ):
            bundle.pop(field)
        bundle["seat_registry"] = registry
        errors = self._run(policy=policy, payload=payload, bundle=bundle)
        self.assertFalse(any("seat_registry" in error for error in errors), errors)

    def test_root_only_approval_cannot_satisfy_c0_approval_policy(self) -> None:
        policy = _policy()
        errors = _c0_approval_errors(
            {},
            {},
            now=datetime.now(timezone.utc),
            root_approval={},
            root_approval_bundle={},
            root_cosign_verifier=None,
            root_key_id="root-key",
            root_approval_paths=CHANGED,
            base_tree=None,
            root_approval_schema={},
            root_approval_policy=policy,
            root_approval_classify=None,
            root_approval_schema_path=None,
            root_approval_policy_path=None,
            root_approval_epoch=1,
        )
        self.assertTrue(
            any("root-only approval is not sufficient" in error for error in errors),
            errors,
        )

    def test_live_binding_seat_registry_membership_is_enforced(self) -> None:
        class Registry:
            signature_verified = True
            bindings = {
                (proof.seat, proof.principal): SimpleNamespace(
                    seat=proof.seat,
                    principal=proof.principal,
                    key_id=proof.key_id,
                )
                for proof in _proofs()[2:]
            }
        self.assertEqual(self._run(seat_registry=Registry()), [])
        class WrongSeat(Registry):
            bindings = {
                ("seat-a", "principal-a"): SimpleNamespace(
                    seat="seat-a", principal="principal-a", key_id="wrong-key"
                )
            }
        errors = self._run(seat_registry=WrongSeat())
        self.assertTrue(
            any("does not match the seat registry" in error for error in errors),
            errors,
        )


if __name__ == "__main__":
    unittest.main()
