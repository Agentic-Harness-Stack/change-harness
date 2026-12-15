"""Tests for the separate verified status publisher service."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib
import sys
import unittest
from pathlib import Path

ROOT = repo_root()
PUBLISHER_SRC = ROOT / "services" / "publisher" / "src"
CORE_SRC = ROOT / "src"
for entry in (str(PUBLISHER_SRC), str(CORE_SRC)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

publisher = importlib.import_module("publisher")
core_publisher = importlib.import_module("change_harness.publisher")

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "d" * 64
EVIDENCE = "sha256:" + "e" * 64
PERMIT = "sha256:" + "f" * 64
CHECK = "change-harness/verdict"
REPO = "owner/repo"
CHANGE = "pr-7"


def target() -> object:
    return publisher.PublicationTarget(
        provider="github",
        repo=REPO,
        change_id=CHANGE,
        base_sha=BASE,
        head_sha=HEAD,
        tree_sha=TREE,
        policy_digest=POLICY,
        check_name=CHECK,
    )


def result(
    *,
    status: str = "success",
    verified: bool = True,
    repo: str = REPO,
    head: str = HEAD,
    tree: str = TREE,
) -> object:
    return core_publisher.PublisherResult(
        ok=status == "success",
        status=status,
        reasons=("verified",),
        check_name=CHECK,
        repo=repo,
        base_sha=BASE,
        head_sha=head,
        tree_sha=tree,
        policy_digest=POLICY,
        permit_id="permit-1",
        permit_digest=PERMIT,
        evidence_bundle_digest=EVIDENCE,
        gate_signature_digest="sha256:" + "1" * 64,
        idempotency_key="delivery-1",
        signature_verification="verified" if verified else "unavailable",
        signature_format="dsse" if verified else "none",
    )


class FakeHost:
    def __init__(self, current=None, fail: bool = False) -> None:
        self.current = current or publisher.HostChange(
            base_sha=BASE, head_sha=HEAD, tree_sha=TREE
        )
        self.fail = fail
        self.current_calls = 0
        self.published: list[dict[str, object]] = []

    def current_change(self, target):
        self.current_calls += 1
        return self.current

    def publish_status(self, target, decision):
        if self.fail:
            raise RuntimeError("host down")
        self.published.append(dict(decision))
        return {"id": 1}


class FakeAudit:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.events: list[dict[str, object]] = []

    def record(self, event):
        if self.fail:
            raise RuntimeError("audit down")
        self.events.append(dict(event))


def make_request(
    *,
    verified: bool = True,
    verify_result: object | None = None,
    expected_app_id: int | None = None,
    expected_installation_id: int | None = None,
) -> tuple[object, list[tuple[object, object]]]:
    calls: list[tuple[object, object]] = []

    def verify(*args, **kwargs):
        calls.append((args, kwargs))
        return result(verified=verified) if verify_result is None else verify_result

    request = publisher.PublicationRequest(
        target=target(),
        bundle={},
        permit={},
        evidence={},
        delivery_id="delivery-1",
        expected_app_id=expected_app_id,
        expected_installation_id=expected_installation_id,
    )
    return request, calls


class PublisherTests(unittest.TestCase):
    def test_success_is_published_only_with_cryptographic_trust(self) -> None:
        request, calls = make_request()
        host = FakeHost()
        audit = FakeAudit()
        subject = publisher.Publisher(
            host,
            audit=audit,
            verify=lambda *args, **kwargs: result(),
        )
        outcome = subject.publish(request)
        self.assertTrue(outcome.published)
        self.assertEqual(outcome.status, "success")
        self.assertEqual(host.published[0]["status"], "success")
        self.assertFalse(host.published[0]["authorizes_merge"])
        self.assertEqual(audit.events[0]["action"], "publish_status")
        self.assertEqual(len(calls), 0)

    def test_expected_app_identity_is_forwarded_to_verification(self) -> None:
        request, _ = make_request(
            expected_app_id=7, expected_installation_id=8
        )
        host = FakeHost()
        seen: list[dict[str, object]] = []

        def verify(*args, **kwargs):
            seen.append(kwargs)
            return result()

        subject = publisher.Publisher(host, audit=FakeAudit(), verify=verify)
        outcome = subject.publish(request)
        self.assertTrue(outcome.published)
        self.assertEqual(seen[0]["expected_app_id"], 7)
        self.assertEqual(seen[0]["expected_installation_id"], 8)

    def test_success_without_verified_signature_becomes_action_required(self) -> None:
        request, _ = make_request()
        host = FakeHost()
        subject = publisher.Publisher(
            host,
            audit=FakeAudit(),
            verify=lambda *args, **kwargs: result(verified=False),
        )
        outcome = subject.publish(request)
        self.assertTrue(outcome.published)
        self.assertEqual(outcome.status, "action_required")
        self.assertEqual(host.published[0]["status"], "action_required")

    def test_success_requires_an_audit_sink(self) -> None:
        request, _ = make_request()
        host = FakeHost()
        subject = publisher.Publisher(
            host, verify=lambda *args, **kwargs: result()
        )
        outcome = subject.publish(request)
        self.assertFalse(outcome.published)
        self.assertEqual(outcome.status, "action_required")
        self.assertEqual(outcome.error, "audit_unavailable")
        self.assertEqual(host.published, [])

    def test_audit_failure_fails_closed(self) -> None:
        request, _ = make_request()
        host = FakeHost()
        subject = publisher.Publisher(
            host,
            audit=FakeAudit(fail=True),
            verify=lambda *args, **kwargs: result(),
        )
        outcome = subject.publish(request)
        self.assertFalse(outcome.published)
        self.assertEqual(outcome.status, "blocking")
        self.assertEqual(outcome.error, "audit_unavailable")
        self.assertEqual(host.published, [])

    def test_host_head_change_blocks_publication(self) -> None:
        request, _ = make_request()
        host = FakeHost(
            current=publisher.HostChange(
                base_sha=BASE, head_sha="9" * 40, tree_sha=TREE
            )
        )
        subject = publisher.Publisher(
            host,
            audit=FakeAudit(),
            verify=lambda *args, **kwargs: result(),
        )
        outcome = subject.publish(request)
        self.assertFalse(outcome.published)
        self.assertEqual(outcome.status, "action_required")
        self.assertEqual(outcome.error, "host_state_changed")
        self.assertEqual(host.published, [])

    def test_verifier_binding_mismatch_blocks_success(self) -> None:
        request, _ = make_request()
        host = FakeHost()
        subject = publisher.Publisher(
            host,
            audit=FakeAudit(),
            verify=lambda *args, **kwargs: result(head="8" * 40),
        )
        outcome = subject.publish(request)
        self.assertTrue(outcome.published)
        self.assertEqual(outcome.status, "blocking")
        self.assertEqual(host.published[0]["status"], "blocking")

    def test_verification_exception_is_blocking(self) -> None:
        request, _ = make_request()

        def explode(*args, **kwargs):
            raise RuntimeError("bad evidence")

        subject = publisher.Publisher(FakeHost(), verify=explode)
        outcome = subject.publish(request)
        self.assertFalse(outcome.published)
        self.assertEqual(outcome.status, "blocking")
        self.assertEqual(outcome.error, "verification_failed")

    def test_idempotent_replay_does_not_write_twice(self) -> None:
        request, _ = make_request()
        host = FakeHost()
        subject = publisher.Publisher(
            host,
            audit=FakeAudit(),
            verify=lambda *args, **kwargs: result(),
        )
        first = subject.publish(request)
        second = subject.publish(request)
        self.assertTrue(first.published)
        self.assertTrue(second.published)
        self.assertTrue(second.idempotent_replay)
        self.assertEqual(len(host.published), 1)
        self.assertEqual(len(host.published), 1)

    def test_publisher_has_no_merge_surface(self) -> None:
        self.assertFalse(hasattr(publisher.Publisher, "merge"))
        self.assertFalse(
            hasattr(publisher.Publisher, "create_check_run")
        )
        outcome = publisher.PublicationOutcome(
            published=False,
            status="blocking",
            reasons=("no",),
        )
        self.assertFalse(outcome.to_dict()["authorizes_merge"])


if __name__ == "__main__":
    unittest.main()
