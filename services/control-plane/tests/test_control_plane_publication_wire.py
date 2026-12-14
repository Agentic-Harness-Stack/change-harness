"""Control-plane wiring tests for the separate publisher and merger roles.

The tests use the real role packages with fake hosts, fake verifiers, and fake
audit sinks.  No socket is opened and no real delivery, App id, or key exists.
"""

from __future__ import annotations

import importlib
import sys
import unittest
from datetime import UTC, datetime, timedelta

from service_support import REPO_ROOT

for entry in (
    REPO_ROOT / "services" / "publisher" / "src",
    REPO_ROOT / "services" / "merger" / "src",
):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

publisher = importlib.import_module("publisher")
merger = importlib.import_module("merger")
core_publisher = importlib.import_module(
    "change_harness.verification.publisher"
)
wire = importlib.import_module("control_plane.publication_requests")

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "d" * 64
CHECK = "change-harness/verdict"
REPO = "owner/repo"
CHANGE = "pr-7"
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
APP_ID = 4242
INSTALLATION_ID = 99

BUNDLE = {
    "schema": "change-harness/evidence-bundle/v0.1",
    "repo": REPO,
    "change_id": CHANGE,
    "subject": {"base_sha": BASE, "head_sha": HEAD, "tree_sha": TREE},
    "policy": {"bundle_digest": POLICY},
}
PERMIT = {
    "schema": "change-harness/merge-permit/v0.2",
    "permit_id": "permit-1",
    "repo": REPO,
    "change_id": CHANGE,
    "base_sha": BASE,
    "head_sha": HEAD,
    "result_tree_sha": TREE,
    "policy_digest": POLICY,
}
EVIDENCE = {
    "signature": "c2ln",
    "key_id": "gate-key",
    "evidence_bundle_digest": "sha256:" + "e" * 64,
}
BUNDLE_DIGEST = core_publisher.digest(BUNDLE)
PERMIT_DIGEST = core_publisher.digest(PERMIT)
MERGE_COMMIT = "f" * 40


def row(*, state: str = "pending", **overrides: object) -> object:
    values: dict[str, object] = {
        "tenant_id": "tenant-one",
        "provider": "github",
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "delivery_id": "delivery-1",
        "evidence_digest": BUNDLE_DIGEST,
        "permit_digest": PERMIT_DIGEST,
        "check_name": CHECK,
        "state": state,
    }
    values.update(overrides)
    return wire.PublicationRequest(**values)


def artifacts(**overrides: object) -> object:
    values: dict[str, object] = {
        "bundle": BUNDLE,
        "permit": PERMIT,
        "evidence": EVIDENCE,
        "now": NOW,
    }
    values.update(overrides)
    return wire.PublicationArtifacts(**values)


def publisher_result(*, status: str = "success", **overrides: object) -> object:
    values: dict[str, object] = {
        "ok": status == "success",
        "status": status,
        "reasons": ("verified",),
        "check_name": CHECK,
        "repo": REPO,
        "base_sha": BASE,
        "head_sha": HEAD,
        "tree_sha": TREE,
        "policy_digest": POLICY,
        "permit_id": "permit-1",
        "permit_digest": PERMIT_DIGEST,
        "evidence_bundle_digest": BUNDLE_DIGEST,
        "gate_signature_digest": "sha256:" + "1" * 64,
        "idempotency_key": "delivery-1",
        "signature_verification": "verified",
        "signature_format": "dsse",
    }
    values.update(overrides)
    return core_publisher.PublisherResult(**values)


class FakePublisherHost:
    def __init__(
        self,
        current: object | None = None,
        *,
        fail: bool = False,
    ) -> None:
        self.current = current or publisher.HostChange(
            base_sha=BASE, head_sha=HEAD, tree_sha=TREE
        )
        self.fail = fail
        self.published: list[dict[str, object]] = []
        self.current_calls = 0

    def current_change(self, target: object) -> object:
        self.current_calls += 1
        return self.current

    def publish_status(
        self, target: object, decision: dict[str, object]
    ) -> object:
        if self.fail:
            raise RuntimeError("host down")
        self.published.append(dict(decision))
        return {"id": 1}


class FakeAudit:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.events: list[dict[str, object]] = []

    def record(self, event: dict[str, object]) -> None:
        if self.fail:
            raise RuntimeError("audit down")
        self.events.append(dict(event))


class FakeVerifierCall:
    def __init__(self, value: object) -> None:
        self.value = value
        self.calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def __call__(self, *args: object, **kwargs: object) -> object:
        self.calls.append((args, kwargs))
        return self.value


class ExplodingPublisher:
    def publish(self, request: object) -> object:
        raise RuntimeError("publisher exploded")


class MarkFailingStore(wire.InMemoryPublicationRequestStore):
    def mark(self, tenant_id: str, delivery_id: str, state: str) -> object:
        raise RuntimeError("store down")


def publisher_wire(
    host: FakePublisherHost | None = None,
    *,
    value: object | None = None,
    verify: object | None = None,
    audit: FakeAudit | None = None,
) -> tuple[object, FakePublisherHost, object, FakeAudit]:
    chosen_host = host or FakePublisherHost()
    chosen_audit = audit or FakeAudit()
    verifier = (
        verify
        if verify is not None
        else FakeVerifierCall(
            publisher_result() if value is None else value
        )
    )
    role = publisher.Publisher(
        chosen_host,
        audit=chosen_audit,
        verify=verifier,
    )
    return wire.PublisherWire(role), chosen_host, verifier, chosen_audit


class FakeMergeVerifier:
    def __init__(self, value: object | None = None, *, fail: bool = False) -> None:
        self.value = permit_state() if value is None else value
        self.fail = fail
        self.calls: list[object] = []

    def verify(
        self, permit: object, target: object, now: datetime
    ) -> object:
        if self.fail:
            raise RuntimeError("bad permit")
        self.calls.append((permit, target, now))
        return self.value


class FakeMergeHost:
    def __init__(
        self,
        current: object | None = None,
        *,
        fail: bool = False,
    ) -> None:
        self.current = current or merger.HostChange(
            base_sha=BASE, head_sha=HEAD, tree_sha=TREE
        )
        self.fail = fail
        self.merges: list[dict[str, object]] = []
        self.current_calls = 0

    def current_change(self, target: object) -> object:
        self.current_calls += 1
        return self.current

    def merge(self, target: object, *, expected_head: str) -> object:
        if self.fail:
            raise RuntimeError("merge failed")
        self.merges.append(
            {"target": target, "expected_head": expected_head}
        )
        return {"sha": MERGE_COMMIT}


def permit_state(**overrides: object) -> object:
    values: dict[str, object] = {
        "consumed": True,
        "verdict": "PASS",
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE,
        "head_sha": HEAD,
        "result_tree_sha": TREE,
        "policy_digest": POLICY,
        "expires_at": NOW + timedelta(hours=1),
        "permit_digest": PERMIT_DIGEST,
        "permit_id": "permit-1",
        "app_id": APP_ID,
        "installation_id": INSTALLATION_ID,
        "signature_verified": True,
    }
    values.update(overrides)
    return merger.PermitState(**values)


def merger_wire(
    state: object | None = None,
    *,
    host: FakeMergeHost | None = None,
    verifier: FakeMergeVerifier | None = None,
) -> tuple[object, FakeMergeHost, FakeMergeVerifier]:
    chosen_host = host or FakeMergeHost()
    chosen_verifier = verifier or FakeMergeVerifier(state)
    role = merger.Merger(
        chosen_host,
        chosen_verifier,
        expected_app_id=APP_ID,
        expected_installation_id=INSTALLATION_ID,
    )
    return wire.MergerWire(role), chosen_host, chosen_verifier


class PublicationCoordinatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = wire.InMemoryPublicationRequestStore()
        self.row = self.store.submit(row())

    def coordinator(self, publisher_port: object) -> object:
        return wire.PublicationCoordinator(self.store, publisher_port)

    def test_success_marks_the_row_published_and_never_authorizes_merge(
        self,
    ) -> None:
        port, host, verifier, audit = publisher_wire()
        run = self.coordinator(port).publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertTrue(run.published)
        self.assertEqual(run.status, "success")
        self.assertEqual(run.row_state, "published")
        self.assertEqual(
            self.store.get("tenant-one", "delivery-1").state, "published"
        )
        self.assertEqual(host.published[0]["status"], "success")
        self.assertFalse(host.published[0]["authorizes_merge"])
        self.assertEqual(audit.events[0]["action"], "publish_status")
        self.assertFalse(run.to_dict()["authorizes_merge"])
        self.assertEqual(run.to_dict()["merge"], "not_performed")
        self.assertFalse(run.publisher_result["authorizes_merge"])
        self.assertEqual(len(verifier.calls), 1)

    def test_unsigned_artifact_never_marks_a_verified_publication(self) -> None:
        port, host, _, _ = publisher_wire(
            value=publisher_result(
                signature_verification="unavailable",
                signature_format="none",
            )
        )
        run = self.coordinator(port).publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertFalse(run.published)
        self.assertEqual(run.status, "action_required")
        self.assertEqual(run.row_state, "failed")
        self.assertEqual(
            self.store.get("tenant-one", "delivery-1").state, "failed"
        )
        self.assertEqual(host.published[0]["status"], "action_required")

    def test_wrong_tree_result_never_marks_published(self) -> None:
        port, host, _, _ = publisher_wire(
            value=publisher_result(tree_sha="9" * 40)
        )
        run = self.coordinator(port).publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertFalse(run.published)
        self.assertEqual(run.status, "blocking")
        self.assertEqual(run.row_state, "failed")
        self.assertEqual(host.published[0]["status"], "blocking")

    def test_stale_artifact_never_marks_published(self) -> None:
        port, host, _, _ = publisher_wire(
            value=publisher_result(
                status="action_required",
                reasons=("permit is expired",),
            )
        )
        run = self.coordinator(port).publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertFalse(run.published)
        self.assertEqual(run.status, "action_required")
        self.assertEqual(run.row_state, "failed")
        self.assertEqual(host.published[0]["status"], "action_required")
        self.assertIn("permit is expired", run.reasons)

    def test_stale_host_head_blocks_before_the_status_write(self) -> None:
        host = FakePublisherHost(
            current=publisher.HostChange(
                base_sha=BASE, head_sha="9" * 40, tree_sha=TREE
            )
        )
        port, host, _, _ = publisher_wire(host=host)
        run = self.coordinator(port).publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertFalse(run.published)
        self.assertEqual(run.status, "action_required")
        self.assertEqual(run.error, "host_state_changed")
        self.assertEqual(host.published, [])
        self.assertEqual(
            self.store.get("tenant-one", "delivery-1").state, "failed"
        )

    def test_permit_digest_mismatch_fails_before_the_publisher(self) -> None:
        port, host, verifier, _ = publisher_wire()
        run = self.coordinator(port).publish(
            "tenant-one",
            "delivery-1",
            artifacts(permit={"permit_id": "different"}),
        )

        self.assertFalse(run.published)
        self.assertEqual(run.error, "artifact_binding_mismatch")
        self.assertEqual(run.row_state, "failed")
        self.assertEqual(verifier.calls, [])
        self.assertEqual(host.published, [])

    def test_evidence_digest_mismatch_fails_before_the_publisher(self) -> None:
        port, host, verifier, _ = publisher_wire()
        run = self.coordinator(port).publish(
            "tenant-one",
            "delivery-1",
            artifacts(bundle={"different": True}),
        )

        self.assertFalse(run.published)
        self.assertEqual(run.error, "artifact_binding_mismatch")
        self.assertEqual(verifier.calls, [])
        self.assertEqual(host.published, [])

    def test_publisher_exception_marks_failed(self) -> None:
        run = self.coordinator(ExplodingPublisher()).publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertFalse(run.published)
        self.assertEqual(run.error, "publisher_failed")
        self.assertEqual(run.row_state, "failed")

    def test_malformed_success_outcome_is_refused(self) -> None:
        class IncompletePublisher:
            def publish(self, request: object) -> object:
                return {"published": True, "status": "success", "result": {}}

        run = self.coordinator(
            wire.PublisherWire(IncompletePublisher())
        ).publish("tenant-one", "delivery-1", artifacts())

        self.assertFalse(run.published)
        self.assertEqual(run.error, "result_binding_mismatch")
        self.assertEqual(run.row_state, "failed")

    def test_unknown_row_and_cross_tenant_row_do_not_call_the_publisher(
        self,
    ) -> None:
        port, host, verifier, _ = publisher_wire()
        coordinator = self.coordinator(port)
        missing = coordinator.publish(
            "tenant-one", "missing", artifacts()
        )
        cross_tenant = coordinator.publish(
            "tenant-two", "delivery-1", artifacts()
        )

        self.assertEqual(missing.error, "request_not_found")
        self.assertEqual(cross_tenant.error, "request_not_found")
        self.assertEqual(verifier.calls, [])
        self.assertEqual(host.published, [])

    def test_non_pending_row_is_not_reprocessed(self) -> None:
        self.store.mark("tenant-one", "delivery-1", "failed")
        port, host, verifier, _ = publisher_wire()
        run = self.coordinator(port).publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertFalse(run.published)
        self.assertEqual(run.error, "request_not_pending")
        self.assertEqual(verifier.calls, [])
        self.assertEqual(host.published, [])

    def test_row_update_failure_is_not_reported_as_success(self) -> None:
        store = MarkFailingStore()
        store.submit(row())
        port, host, _, _ = publisher_wire()
        coordinator = wire.PublicationCoordinator(store, port)
        run = coordinator.publish(
            "tenant-one", "delivery-1", artifacts()
        )

        self.assertFalse(run.published)
        self.assertEqual(run.error, "row_update_failed")
        self.assertEqual(len(host.published), 1)

    def test_publication_outcome_has_no_merge_surface(self) -> None:
        self.assertFalse(hasattr(wire.PublisherWire, "merge"))
        self.assertFalse(hasattr(wire.PublicationCoordinator, "merge"))
        self.assertFalse(hasattr(publisher.Publisher, "merge"))


class MergeCoordinatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = wire.InMemoryPublicationRequestStore()
        self.row = self.store.submit(row())

    def coordinator(self, merger_port: object) -> object:
        return wire.MergeCoordinator(self.store, merger_port)

    def test_consumed_pass_permit_merges_the_exact_change(self) -> None:
        port, host, verifier = merger_wire()
        run = self.coordinator(port).merge(
            "tenant-one", "delivery-1", PERMIT, now=NOW
        )

        self.assertTrue(run.merged)
        self.assertEqual(run.merge_commit_sha, MERGE_COMMIT)
        self.assertEqual(host.merges[0]["expected_head"], HEAD)
        self.assertEqual(len(verifier.calls), 1)
        document = run.to_dict()
        self.assertFalse(document["creates_check_run"])
        self.assertFalse(document["control_plane_authorizes_merge"])
        self.assertEqual(
            document["merge_authority"], "merger_verified_consumed_permit"
        )

    def test_unconsumed_permit_never_reaches_the_host(self) -> None:
        port, host, _ = merger_wire(permit_state(consumed=False))
        run = self.coordinator(port).merge(
            "tenant-one", "delivery-1", PERMIT, now=NOW
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "permit_not_consumed")
        self.assertEqual(host.current_calls, 0)
        self.assertEqual(host.merges, [])

    def test_wrong_result_tree_never_merges(self) -> None:
        port, host, _ = merger_wire(permit_state(result_tree_sha="9" * 40))
        run = self.coordinator(port).merge(
            "tenant-one", "delivery-1", PERMIT, now=NOW
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "permit_binding_mismatch")
        self.assertEqual(host.merges, [])

    def test_expired_permit_never_merges(self) -> None:
        port, host, _ = merger_wire(
            permit_state(expires_at=NOW - timedelta(seconds=1))
        )
        run = self.coordinator(port).merge(
            "tenant-one", "delivery-1", PERMIT, now=NOW
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "permit_expired")
        self.assertEqual(host.merges, [])

    def test_stale_host_head_never_merges(self) -> None:
        host = FakeMergeHost(
            current=merger.HostChange(
                base_sha=BASE, head_sha="9" * 40, tree_sha=TREE
            )
        )
        port, host, _ = merger_wire(host=host)
        run = self.coordinator(port).merge(
            "tenant-one", "delivery-1", PERMIT, now=NOW
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "host_state_changed")
        self.assertEqual(host.merges, [])

    def test_permit_digest_mismatch_never_calls_the_merger(self) -> None:
        port, host, verifier = merger_wire()
        run = self.coordinator(port).merge(
            "tenant-one",
            "delivery-1",
            {"permit_id": "different"},
            now=NOW,
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "permit_digest_mismatch")
        self.assertEqual(verifier.calls, [])
        self.assertEqual(host.current_calls, 0)
        self.assertEqual(host.merges, [])

    def test_missing_permit_never_calls_the_merger(self) -> None:
        port, host, verifier = merger_wire()
        run = self.coordinator(port).merge(
            "tenant-one", "delivery-1", None, now=NOW
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "permit_missing")
        self.assertEqual(verifier.calls, [])
        self.assertEqual(host.merges, [])

    def test_unknown_row_never_calls_the_merger(self) -> None:
        port, host, verifier = merger_wire()
        coordinator = self.coordinator(port)
        run = coordinator.merge(
            "tenant-two", "delivery-1", PERMIT, now=NOW
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "request_not_found")
        self.assertEqual(verifier.calls, [])
        self.assertEqual(host.merges, [])

    def test_publication_success_is_not_merge_authority(self) -> None:
        publication_port, _, _, _ = publisher_wire()
        published = wire.PublicationCoordinator(
            self.store, publication_port
        ).publish("tenant-one", "delivery-1", artifacts())
        self.assertTrue(published.published)

        merge_port, host, _ = merger_wire(
            permit_state(consumed=False)
        )
        run = self.coordinator(merge_port).merge(
            "tenant-one", "delivery-1", PERMIT, now=NOW
        )

        self.assertFalse(run.merged)
        self.assertEqual(run.error, "permit_not_consumed")
        self.assertEqual(host.merges, [])

    def test_merger_has_no_check_creation_surface(self) -> None:
        self.assertFalse(hasattr(merger.Merger, "create_check_run"))
        self.assertFalse(hasattr(merger.Merger, "publish_status"))
        self.assertFalse(hasattr(wire.MergerWire, "publish"))
        self.assertFalse(hasattr(wire.MergeCoordinator, "publish"))


if __name__ == "__main__":
    unittest.main()
