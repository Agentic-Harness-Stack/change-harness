from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

from change_harness.evidence.canonical import digest
from change_harness.forge import ChangeRef, Commit, MemoryForge
from change_harness.merge_queue import (
    ForgeLandingPort,
    GitHubMergeGroupFixture,
    GitHubMergeGroupLandingPort,
    LandingCapabilities,
    LandingError,
    LandingMismatch,
    LandingObject,
    LandingObservation,
    LandingPort,
    LandingResult,
    SerialLandingPort,
    UnsupportedLandingOperation,
    landing_check_document,
    reconcile_landing,
)

BASE = "a" * 40
BASE2 = "9" * 40
HEAD = "b" * 40
HEAD_TREE = "c" * 40
RESULT_TREE = "d" * 40
LANDED_COMMIT = "e" * 40
OTHER_TREE = "f" * 40
REPO = "example/change-harness"
CHANGE = "7"
NOW = datetime(2026, 12, 11, 0, 0, tzinfo=UTC)
EXPIRES = NOW + timedelta(minutes=10)


def make_permit(**overrides: object) -> dict:
    permit: dict[str, object] = {
        "schema": "change-harness/merge-permit/v0.2",
        "permit_id": "permit-7",
        "phase": "consumption",
        "nonce": "n" * 16,
        "repo": REPO,
        "change_id": CHANGE,
        "contract_digest": "sha256:" + "1" * 64,
        "base_sha": BASE,
        "head_sha": HEAD,
        "head_tree_sha": HEAD_TREE,
        "result_tree_sha": RESULT_TREE,
        "candidate_tree_sha": RESULT_TREE,
        "merge_group_ref": "refs/heads/gh-readonly-queue/main/pr-7",
        "policy_digest": "sha256:" + "2" * 64,
        "gate_digest": "sha256:" + "3" * 64,
        "evidence_bundle_digest": "sha256:" + "4" * 64,
        "authority_set_hash": "sha256:" + "5" * 64,
        "risk_class": "R1",
        "epoch": 1,
        "revocation_digest": "sha256:" + "6" * 64,
        "ledger_seq": 1,
        "issued_at": "2026-12-11T00:00:00Z",
        "expires_at": "2026-12-11T00:10:00Z",
        "consumption_slot": "slot-7",
        "app_id": 1,
        "installation_id": 1,
        "check_run_id": 9,
        "ci_oidc": {},
        "signatures": [],
    }
    permit.update(overrides)
    return permit


def make_observation(**overrides: object) -> LandingObservation:
    values: dict[str, object] = {
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE,
        "head_sha": HEAD,
        "head_tree": HEAD_TREE,
        "candidate_tree": RESULT_TREE,
        "observed_at": NOW,
    }
    values.update(overrides)
    return LandingObservation(**values)  # type: ignore[arg-type]


def make_landed(**overrides: object) -> LandingResult:
    values: dict[str, object] = {
        "landed_commit": LANDED_COMMIT,
        "landed_tree": RESULT_TREE,
    }
    values.update(overrides)
    return LandingResult(**values)  # type: ignore[arg-type]


class LandingObjectTests(unittest.TestCase):
    def test_v02_permit_derives_an_explicit_candidate_tree(self) -> None:
        permit = make_permit()
        landing_object = LandingObject.from_permit(permit)
        self.assertEqual(landing_object.candidate_tree, RESULT_TREE)
        self.assertTrue(landing_object.explicit_candidate)
        self.assertEqual(landing_object.permit_digest, digest(permit))
        self.assertTrue(landing_object.landing_object_id.startswith("sha256:"))

    def test_v01_permit_uses_result_tree_as_a_legacy_candidate(self) -> None:
        permit = make_permit(
            schema="change-harness/merge-permit/v0.1",
            candidate_tree_sha=None,
            result_tree_sha=HEAD_TREE,
        )
        del permit["candidate_tree_sha"]
        landing_object = LandingObject.from_permit(permit)
        self.assertEqual(landing_object.candidate_tree, HEAD_TREE)
        self.assertFalse(landing_object.explicit_candidate)

    def test_a_v02_candidate_mismatch_is_refused(self) -> None:
        with self.assertRaises(LandingError):
            LandingObject.from_permit(
                make_permit(result_tree_sha=OTHER_TREE)
            )

    def test_a_permit_without_a_candidate_or_result_tree_is_refused(self) -> None:
        permit = make_permit(schema="change-harness/merge-permit/v0.1")
        del permit["candidate_tree_sha"]
        del permit["result_tree_sha"]
        with self.assertRaises(LandingError):
            LandingObject.from_permit(permit)

    def test_landing_object_id_ignores_permit_lifetime_fields(self) -> None:
        first = LandingObject.from_permit(make_permit())
        second = LandingObject.from_permit(
            make_permit(
                permit_id="permit-8",
                nonce="m" * 16,
                expires_at="2026-12-11T00:20:00Z",
            )
        )
        self.assertEqual(first.landing_object_id, second.landing_object_id)
        self.assertNotEqual(first.permit_digest, second.permit_digest)

    def test_observation_requires_an_explicit_candidate_tree(self) -> None:
        with self.assertRaises(LandingError):
            LandingObject.from_observation(
                make_observation(candidate_tree=None)
            )

    def test_object_is_frozen(self) -> None:
        landing_object = LandingObject.from_permit(make_permit())
        with self.assertRaises(FrozenInstanceError):
            landing_object.candidate_tree = OTHER_TREE

    def test_capabilities_are_explicit_and_batch_guarded(self) -> None:
        capabilities = LandingCapabilities(
            serial=False,
            batch=True,
            reservation_supported=True,
            candidate_tree_computable=True,
            landing_observed=True,
            batch_atomic=True,
            batch_enumerable=True,
        )
        self.assertTrue(capabilities.batch_atomic)
        self.assertTrue(capabilities.as_dict()["batch_enumerable"])
        with self.assertRaises(LandingError):
            LandingCapabilities(serial=True, batch=True)
        with self.assertRaises(LandingError):
            LandingCapabilities(batch_atomic=True)
        with self.assertRaises(LandingError):
            LandingCapabilities(batch_enumerable=True)

    def test_capabilities_have_no_authority_field(self) -> None:
        document = LandingCapabilities().as_dict()
        self.assertNotIn("authorizes_merge", document)
        self.assertFalse(document["batch"])


class SerialLandingPortTests(unittest.TestCase):
    def test_reserve_is_idempotent_and_reuses_the_queue_candidate(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        observation = make_observation()
        first = port.reserve(observation, idempotency_key="reserve-1")
        second = port.reserve(observation, idempotency_key="reserve-1")
        self.assertEqual(first, second)
        self.assertEqual(first.candidate_tree, RESULT_TREE)
        self.assertEqual(port.queue.base_sha, BASE)
        planned = port.queue.plan()
        self.assertTrue(planned.ok)
        self.assertEqual(planned.candidate_tree_sha, RESULT_TREE)

    def test_reserve_rejects_a_reused_key_for_another_landing(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        port.reserve(make_observation(), idempotency_key="reserve-1")
        with self.assertRaises(LandingError):
            port.reserve(
                make_observation(candidate_tree=OTHER_TREE),
                idempotency_key="reserve-1",
            )

    def test_reserve_requires_a_candidate_tree(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        with self.assertRaises(UnsupportedLandingOperation):
            port.reserve(
                make_observation(candidate_tree=None),
                idempotency_key="reserve-1",
            )

    def test_activation_and_enqueue_are_non_authoritative(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        landing_object = LandingObject.from_permit(make_permit())
        reservation = port.reserve(
            make_observation(), idempotency_key="reserve-1"
        )
        self.assertEqual(
            port.activate(
                reservation.entry_ref,
                landing_object.landing_object_id,
                landing_object.permit_digest or "",
            ),
            reservation.entry_ref,
        )
        self.assertEqual(
            port.enqueue(
                landing_object.landing_object_id,
                reservation.entry_ref,
                "enqueue-1",
            ),
            reservation.entry_ref,
        )
        with self.assertRaises(LandingError):
            port.enqueue(
                landing_object.landing_object_id,
                reservation.entry_ref,
                "enqueue-2",
            )
        self.assertFalse(hasattr(port, "authorizes_merge"))
        self.assertFalse(hasattr(port.queue, "authorize"))

    def test_activation_is_idempotent_only_for_the_same_object(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        first = LandingObject.from_permit(make_permit())
        second = LandingObject.from_permit(
            make_permit(candidate_tree_sha=OTHER_TREE, result_tree_sha=OTHER_TREE)
        )
        reservation = port.reserve(
            make_observation(), idempotency_key="reserve-1"
        )
        port.activate(
            reservation.entry_ref,
            first.landing_object_id,
            first.permit_digest or "",
        )
        with self.assertRaises(LandingError):
            port.activate(
                reservation.entry_ref,
                second.landing_object_id,
                second.permit_digest or "",
            )

    def test_record_landing_requires_activation(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        reservation = port.reserve(
            make_observation(), idempotency_key="reserve-1"
        )
        with self.assertRaises(LandingError):
            port.record_landing(
                reservation.entry_ref,
                landed_commit=LANDED_COMMIT,
                landed_tree=RESULT_TREE,
            )

    def test_record_landing_reuses_the_candidate_tree_check(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        landing_object = LandingObject.from_permit(make_permit())
        reservation = port.reserve(
            make_observation(), idempotency_key="reserve-1"
        )
        port.activate(
            reservation.entry_ref,
            landing_object.landing_object_id,
            landing_object.permit_digest or "",
        )
        with self.assertRaises(LandingMismatch):
            port.record_landing(
                reservation.entry_ref,
                landed_commit=LANDED_COMMIT,
                landed_tree=OTHER_TREE,
            )
        result = port.record_landing(
            reservation.entry_ref,
            landed_commit=LANDED_COMMIT,
            landed_tree=RESULT_TREE,
        )
        self.assertEqual(result.landed_tree, RESULT_TREE)
        self.assertEqual(port.landing(reservation.entry_ref), result)

    def test_a_landed_entry_cannot_be_reactivated(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        landing_object = LandingObject.from_permit(make_permit())
        reservation = port.reserve(
            make_observation(), idempotency_key="reserve-1"
        )
        port.activate(
            reservation.entry_ref,
            landing_object.landing_object_id,
            landing_object.permit_digest or "",
        )
        port.record_landing(
            reservation.entry_ref,
            landed_commit=LANDED_COMMIT,
            landed_tree=RESULT_TREE,
        )
        with self.assertRaises(LandingError):
            port.activate(
                reservation.entry_ref,
                landing_object.landing_object_id,
                landing_object.permit_digest or "",
            )
        with self.assertRaises(LandingError):
            port.enqueue(
                landing_object.landing_object_id,
                reservation.entry_ref,
                "enqueue-1",
            )

    def test_candidate_lookup_by_group(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        reservation = port.reserve(
            make_observation(group_id="group-1"),
            idempotency_key="reserve-1",
        )
        self.assertEqual(port.candidate("group-1"), reservation)
        with self.assertRaises(LandingError):
            port.candidate("missing")

    def test_base_advance_makes_reservations_stale(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        landing_object = LandingObject.from_permit(make_permit())
        reservation = port.reserve(
            make_observation(group_id="group-1"),
            idempotency_key="reserve-1",
        )
        self.assertTrue(port.queue.advance_base(BASE2).ok)
        with self.assertRaises(LandingError):
            port.reserve(
                make_observation(group_id="group-1"),
                idempotency_key="reserve-1",
            )
        with self.assertRaises(LandingError):
            port.activate(
                reservation.entry_ref,
                landing_object.landing_object_id,
                landing_object.permit_digest or "",
            )
        with self.assertRaises(LandingError):
            port.candidate("group-1")

    def test_unsupported_operations_fail_closed(self) -> None:
        port = SerialLandingPort(base_sha=BASE)
        with self.assertRaises(UnsupportedLandingOperation):
            port.observe(
                ChangeRef(
                    provider="github",
                    repository=REPO,
                    change_id=CHANGE,
                    base_sha=BASE,
                    head_sha=HEAD,
                )
            )
        with self.assertRaises(UnsupportedLandingOperation):
            port.invalidate("entry")
        with self.assertRaises(UnsupportedLandingOperation):
            port.revert("landing")

    def test_serial_port_satisfies_the_landing_port(self) -> None:
        self.assertIsInstance(SerialLandingPort(base_sha=BASE), LandingPort)


class ForgeLandingPortTests(unittest.TestCase):
    def make_forge(self) -> MemoryForge:
        reference = ChangeRef(
            provider="github",
            repository=REPO,
            change_id=CHANGE,
            base_sha=BASE,
            head_sha=HEAD,
        )
        return MemoryForge(
            [reference],
            {CHANGE: [Commit(sha=HEAD, tree_sha=HEAD_TREE)]},
        )

    def test_observes_the_head_tree_from_the_forge(self) -> None:
        reference = self.make_forge().get_change(CHANGE)
        port = ForgeLandingPort(self.make_forge())
        observation = port.observe(reference)
        self.assertEqual(observation.head_tree, HEAD_TREE)
        self.assertIsNone(observation.candidate_tree)
        self.assertFalse(port.capabilities().candidate_tree_computable)

    def test_missing_head_commit_is_refused(self) -> None:
        reference = self.make_forge().get_change(CHANGE)
        port = ForgeLandingPort(
            MemoryForge(
                [reference],
                {CHANGE: [Commit(sha="9" * 40, tree_sha=HEAD_TREE)]},
            )
        )
        with self.assertRaises(LandingError):
            port.observe(reference)

    def test_forge_port_cannot_reserve_or_land(self) -> None:
        port = ForgeLandingPort(self.make_forge())
        observation = make_observation()
        with self.assertRaises(UnsupportedLandingOperation):
            port.reserve(observation, idempotency_key="reserve-1")
        with self.assertRaises(UnsupportedLandingOperation):
            port.landing("entry")
        self.assertIsInstance(port, LandingPort)


class GitHubMergeGroupFixtureTests(unittest.TestCase):
    def event(self, **overrides: object) -> dict:
        group: dict[str, object] = {
            "head_ref": "refs/heads/gh-readonly-queue/main/pr-7",
            "base_ref": "refs/heads/main",
            "base_sha": BASE,
            "head_sha": HEAD,
            "head_tree_sha": HEAD_TREE,
            "candidate_tree_sha": RESULT_TREE,
        }
        group.update(overrides)
        return {
            "repository": {"full_name": REPO},
            "merge_group": group,
        }

    def test_fixture_parses_the_queue_ref_and_trees(self) -> None:
        fixture = GitHubMergeGroupFixture.from_event(self.event())
        self.assertEqual(fixture.repo, REPO)
        self.assertEqual(fixture.change_id, CHANGE)
        self.assertEqual(fixture.candidate_tree, RESULT_TREE)
        self.assertEqual(fixture.group_id, "github-merge-group-7")
        observation = fixture.observation()
        self.assertEqual(observation.strategy, "merge_group")
        self.assertEqual(observation.candidate_tree, RESULT_TREE)

    def test_fixture_requires_explicit_tree_data(self) -> None:
        event = self.event()
        event["merge_group"].pop("head_tree_sha")
        event["merge_group"].pop("candidate_tree_sha")
        with self.assertRaises(LandingError):
            GitHubMergeGroupFixture.from_event(event)
        fixture = GitHubMergeGroupFixture.from_event(
            event, head_tree=HEAD_TREE, candidate_tree=RESULT_TREE
        )
        self.assertEqual(fixture.head_tree, HEAD_TREE)

    def test_fixture_rejects_a_non_queue_ref_or_mismatched_base(self) -> None:
        with self.assertRaises(LandingError):
            GitHubMergeGroupFixture.from_event(
                self.event(head_ref="refs/heads/feature")
            )
        with self.assertRaises(LandingError):
            GitHubMergeGroupFixture.from_event(
                self.event(base_ref="refs/heads/other")
            )

    def test_fixture_reuses_the_candidate_tree_check(self) -> None:
        fixture = GitHubMergeGroupFixture.from_event(self.event())
        self.assertTrue(fixture.verify_candidate(RESULT_TREE).ok)
        check = fixture.verify_candidate(OTHER_TREE)
        self.assertFalse(check.ok)
        self.assertEqual(check.reason, "candidate tree mismatch")

    def test_merge_group_port_observes_only_the_bound_change(self) -> None:
        fixture = GitHubMergeGroupFixture.from_event(self.event())
        port = GitHubMergeGroupLandingPort(fixture)
        reference = ChangeRef(
            provider="github",
            repository=REPO,
            change_id=CHANGE,
            base_sha=BASE,
            head_sha=HEAD,
        )
        self.assertEqual(port.observe(reference).candidate_tree, RESULT_TREE)
        with self.assertRaises(LandingError):
            port.observe(
                ChangeRef(
                    provider="github",
                    repository=REPO,
                    change_id="8",
                    base_sha=BASE,
                    head_sha=HEAD,
                )
            )
        self.assertTrue(port.capabilities().reservation_supported)
        self.assertFalse(port.capabilities().batch)


class ReconcileLandingTests(unittest.TestCase):
    def landing_object(self, **overrides: object) -> LandingObject:
        return LandingObject.from_permit(make_permit(**overrides))

    def test_landed_tree_matches_the_candidate(self) -> None:
        report = reconcile_landing(
            self.landing_object(),
            landed=make_landed(),
            observed_at=NOW,
            now=NOW,
        )
        self.assertEqual(report.state, "LANDED")
        self.assertTrue(report.as_dict()["ok"])
        self.assertFalse(report.as_dict()["authorizes_merge"])
        self.assertFalse(report.as_dict()["executes_merge"])

    def test_landed_tree_mismatch_is_an_incident(self) -> None:
        report = reconcile_landing(
            self.landing_object(),
            landed=make_landed(landed_tree=OTHER_TREE),
            observed_at=NOW,
            now=NOW,
        )
        self.assertEqual(report.state, "MISMATCH")
        self.assertFalse(report.as_dict()["ok"])

    def test_expired_permit_without_a_landing(self) -> None:
        report = reconcile_landing(
            self.landing_object(),
            now=EXPIRES + timedelta(seconds=1),
        )
        self.assertEqual(report.state, "EXPIRED")

    def test_landing_observed_after_expiry_is_expired(self) -> None:
        report = reconcile_landing(
            self.landing_object(),
            landed=make_landed(),
            observed_at=EXPIRES + timedelta(seconds=1),
            now=EXPIRES + timedelta(seconds=2),
        )
        self.assertEqual(report.state, "EXPIRED")

    def test_slot_replay_by_another_landing_object_is_refused(self) -> None:
        report = reconcile_landing(
            self.landing_object(),
            landed=make_landed(),
            observed_at=NOW,
            now=NOW,
            consumed_slots=[
                {
                    "consumption_slot": "slot-7",
                    "landing_object_id": "sha256:" + "9" * 64,
                }
            ],
        )
        self.assertEqual(report.state, "SLOT_REPLAY")

    def test_same_landing_object_slot_retry_is_not_replay(self) -> None:
        landing_object = self.landing_object()
        report = reconcile_landing(
            landing_object,
            landed=make_landed(),
            observed_at=NOW,
            now=NOW,
            consumed_slots=[
                {
                    "consumption_slot": "slot-7",
                    "landing_object_id": landing_object.landing_object_id,
                }
            ],
        )
        self.assertEqual(report.state, "LANDED")

    def test_not_landed_is_reported_without_authority(self) -> None:
        report = reconcile_landing(self.landing_object(), now=NOW)
        self.assertEqual(report.state, "NOT_LANDED")
        self.assertFalse(report.as_dict()["authorizes_landing"])


class LandingCheckDocumentTests(unittest.TestCase):
    def test_landed_check_is_shadow_only(self) -> None:
        document = landing_check_document(
            make_permit(),
            make_observation(),
            landed_commit=LANDED_COMMIT,
            landed_tree=RESULT_TREE,
            now=NOW,
        )
        self.assertEqual(document["state"], "LANDED")
        self.assertEqual(document["mode"], "shadow")
        self.assertFalse(document["authorizes_merge"])
        self.assertFalse(document["authorizes_landing"])
        self.assertTrue(document["non_authoritative"])

    def test_observation_candidate_mismatch_is_a_mismatch(self) -> None:
        document = landing_check_document(
            make_permit(),
            make_observation(candidate_tree=OTHER_TREE),
            landed_commit=LANDED_COMMIT,
            landed_tree=OTHER_TREE,
            now=NOW,
        )
        self.assertEqual(document["state"], "MISMATCH")
        self.assertFalse(document["authorizes_merge"])

    def test_observation_identity_mismatch_is_invalid(self) -> None:
        document = landing_check_document(
            make_permit(),
            make_observation(head_sha="9" * 40),
            now=NOW,
        )
        self.assertEqual(document["state"], "INVALID")
        self.assertFalse(document["authorizes_merge"])

    def test_landed_commit_requires_a_landed_tree(self) -> None:
        document = landing_check_document(
            make_permit(),
            make_observation(),
            landed_commit=LANDED_COMMIT,
            now=NOW,
        )
        self.assertEqual(document["state"], "INVALID")

    def test_expired_and_replayed_checks_stay_non_authoritative(self) -> None:
        expired = landing_check_document(
            make_permit(expires_at="2026-12-11T00:10:00Z"),
            make_observation(observed_at="2026-12-11T00:00:00Z"),
            now="2026-12-11T00:20:00Z",
        )
        self.assertEqual(expired["state"], "EXPIRED")
        self.assertFalse(expired["authorizes_merge"])
        replayed = landing_check_document(
            make_permit(),
            make_observation(),
            landed_commit=LANDED_COMMIT,
            landed_tree=RESULT_TREE,
            consumed_slots=[
                {
                    "consumption_slot": "slot-7",
                    "landing_object_id": "sha256:" + "9" * 64,
                }
            ],
            now=NOW,
        )
        self.assertEqual(replayed["state"], "SLOT_REPLAY")
        self.assertFalse(replayed["authorizes_merge"])


if __name__ == "__main__":
    unittest.main()
