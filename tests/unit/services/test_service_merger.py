"""Tests for the separate consumed-permit merger service."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import importlib
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = repo_root()
MERGER_SRC = ROOT / "services" / "merger" / "src"
if str(MERGER_SRC) not in sys.path:
    sys.path.insert(0, str(MERGER_SRC))

merger = importlib.import_module("merger")

BASE = "a" * 40
HEAD = "b" * 40
TREE = "c" * 40
POLICY = "sha256:" + "d" * 64
PERMIT = "sha256:" + "f" * 64
CHECK = "change-harness/verdict"
REPO = "owner/repo"
CHANGE = "pr-7"
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
APP_ID = 4242
INSTALLATION_ID = 99


def target() -> object:
    return merger.MergeTarget(
        provider="github",
        repo=REPO,
        change_id=CHANGE,
        base_sha=BASE,
        head_sha=HEAD,
        tree_sha=TREE,
        policy_digest=POLICY,
        check_name=CHECK,
    )


def state(**overrides: object) -> object:
    values = {
        "consumed": True,
        "verdict": "PASS",
        "repo": REPO,
        "change_id": CHANGE,
        "base_sha": BASE,
        "head_sha": HEAD,
        "result_tree_sha": TREE,
        "policy_digest": POLICY,
        "expires_at": NOW + timedelta(hours=1),
        "permit_digest": PERMIT,
        "permit_id": "permit-1",
        "app_id": APP_ID,
        "installation_id": INSTALLATION_ID,
        "verdict_check_run_id": 123,
        "signature_verified": True,
    }
    values.update(overrides)
    return merger.PermitState(**values)


class FakeVerifier:
    def __init__(self, value=None, fail: bool = False) -> None:
        self.value = state() if value is None else value
        self.fail = fail
        self.calls: list[object] = []

    def verify(self, permit, target, now):
        if self.fail:
            raise RuntimeError("bad permit")
        self.calls.append((permit, target, now))
        return self.value


class FakeHost:
    def __init__(self, current=None, fail: bool = False) -> None:
        self.current = current or merger.HostChange(
            base_sha=BASE, head_sha=HEAD, tree_sha=TREE
        )
        self.fail = fail
        self.current_calls = 0
        self.merges: list[dict[str, object]] = []

    def current_change(self, target):
        self.current_calls += 1
        return self.current

    def merge(self, target, *, expected_head):
        if self.fail:
            raise RuntimeError("merge failed")
        self.merges.append(
            {"target": target, "expected_head": expected_head}
        )
        return {"sha": "d" * 40}


class FakeAudit:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.events: list[dict[str, object]] = []

    def record(self, event):
        if self.fail:
            raise RuntimeError("audit down")
        self.events.append(dict(event))


def request(now: object = NOW) -> object:
    return merger.MergeRequest(target=target(), permit={"id": "permit-1"}, now=now)


def merger_for(host, verifier, **kwargs):
    return merger.Merger(
        host,
        verifier,
        expected_app_id=APP_ID,
        expected_installation_id=INSTALLATION_ID,
        **kwargs,
    )


class MergerTests(unittest.TestCase):
    def test_merges_a_consumed_permit_for_the_exact_change(self) -> None:
        host = FakeHost()
        audit = FakeAudit()
        subject = merger_for(host, FakeVerifier(), audit=audit)
        outcome = subject.merge(request())
        self.assertTrue(outcome.merged)
        self.assertEqual(outcome.merge_commit_sha, "d" * 40)
        self.assertEqual(host.merges[0]["expected_head"], HEAD)
        self.assertEqual(audit.events[0]["action"], "merge")

    def test_unconsumed_permit_never_reaches_the_host(self) -> None:
        host = FakeHost()
        subject = merger_for(host, FakeVerifier(state(consumed=False)))
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_not_consumed")
        self.assertEqual(host.current_calls, 0)
        self.assertEqual(host.merges, [])

    def test_non_pass_verdict_refuses(self) -> None:
        host = FakeHost()
        subject = merger_for(host, FakeVerifier(state(verdict="FAIL")))
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_not_pass")
        self.assertEqual(host.merges, [])

    def test_expired_permit_refuses(self) -> None:
        host = FakeHost()
        expired = state(expires_at=NOW - timedelta(seconds=1))
        subject = merger_for(host, FakeVerifier(expired))
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_expired")

    def test_binding_mismatch_refuses(self) -> None:
        host = FakeHost()
        subject = merger_for(
            host, FakeVerifier(state(result_tree_sha="9" * 40))
        )
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_binding_mismatch")
        self.assertEqual(host.merges, [])

    def test_host_head_change_refuses_before_merge(self) -> None:
        host = FakeHost(
            current=merger.HostChange(
                base_sha=BASE, head_sha="9" * 40, tree_sha=TREE
            )
        )
        subject = merger_for(host, FakeVerifier())
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "host_state_changed")
        self.assertEqual(host.merges, [])

    def test_audit_failure_refuses_before_merge(self) -> None:
        host = FakeHost()
        subject = merger_for(
            host, FakeVerifier(), audit=FakeAudit(fail=True)
        )
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "audit_unavailable")
        self.assertEqual(host.merges, [])

    def test_verifier_failure_refuses(self) -> None:
        host = FakeHost()
        subject = merger_for(host, FakeVerifier(fail=True))
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_verification_failed")
        self.assertEqual(host.merges, [])

    def test_unsigned_permit_refuses_before_merge(self) -> None:
        host = FakeHost()
        audit = FakeAudit()
        subject = merger_for(
            host, FakeVerifier(state(signature_verified=False)), audit=audit
        )
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_signature_not_verified")
        self.assertEqual(host.merges, [])
        self.assertEqual(audit.events[0]["action"], "merge_refused")
        self.assertEqual(
            audit.events[0]["error"], "permit_signature_not_verified"
        )

    def test_refusal_reason_does_not_leak_secret_material(self) -> None:
        secret = "ghs_super_secret_token_value"
        host = FakeHost()
        audit = FakeAudit()
        request_ = merger.MergeRequest(
            target=target(),
            permit={"id": "permit-1", "secret": secret},
            now=NOW,
        )
        outcome = merger_for(
            host, FakeVerifier(state(signature_verified=False)), audit=audit
        ).merge(request_)
        self.assertFalse(outcome.merged)
        self.assertNotIn(secret, outcome.error or "")
        self.assertNotIn(secret, " ".join(outcome.reasons))
        self.assertNotIn(secret, json.dumps(audit.events))

    def test_missing_permit_app_id_refuses(self) -> None:
        host = FakeHost()
        outcome = merger_for(host, FakeVerifier(state(app_id=0))).merge(
            request()
        )
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_app_id_missing")
        self.assertEqual(host.merges, [])

    def test_wrong_permit_app_id_refuses(self) -> None:
        host = FakeHost()
        outcome = merger_for(host, FakeVerifier(state(app_id=1))).merge(
            request()
        )
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_app_id_mismatch")
        self.assertEqual(host.merges, [])

    def test_wrong_permit_installation_refuses(self) -> None:
        host = FakeHost()
        outcome = merger_for(
            host, FakeVerifier(state(installation_id=1))
        ).merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "permit_installation_id_mismatch")
        self.assertEqual(host.merges, [])

    def test_missing_configured_adjudicator_app_id_refuses(self) -> None:
        host = FakeHost()
        subject = merger.Merger(host, FakeVerifier())
        outcome = subject.merge(request())
        self.assertFalse(outcome.merged)
        self.assertEqual(outcome.error, "adjudicator_app_id_missing")
        self.assertEqual(host.merges, [])

    def test_non_github_target_has_no_app_binding(self) -> None:
        host = FakeHost()
        target_doc = target().to_dict()
        target_doc["provider"] = "gitlab"
        request_ = merger.MergeRequest(
            target=merger.MergeTarget(**target_doc),
            permit={"id": "permit-1"},
            now=NOW,
        )
        outcome = merger_for(host, FakeVerifier()).merge(request_)
        self.assertFalse(outcome.merged)
        self.assertEqual(
            outcome.error, "adjudicator_app_binding_unsupported"
        )
        self.assertEqual(host.merges, [])

    def test_merger_has_no_check_creation_surface(self) -> None:
        self.assertFalse(hasattr(merger.Merger, "create_check_run"))
        self.assertFalse(hasattr(merger.Merger, "publish_status"))

    def test_verify_state_entrypoint(self) -> None:
        document = {
            "target": target().to_dict(),
            "state": {
                "consumed": True,
                "verdict": "PASS",
                "repo": REPO,
                "change_id": CHANGE,
                "base_sha": BASE,
                "head_sha": HEAD,
                "result_tree_sha": TREE,
                "policy_digest": POLICY,
                "expires_at": (NOW + timedelta(hours=1)).isoformat(),
                "permit_digest": PERMIT,
                "permit_id": "permit-1",
                "app_id": APP_ID,
                "installation_id": INSTALLATION_ID,
                "signature_verified": True,
            },
            "now": NOW.isoformat(),
        }
        main = importlib.import_module("merger.__main__").main
        expected = [
            "--expected-app-id",
            str(APP_ID),
            "--expected-installation-id",
            str(INSTALLATION_ID),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(
                main(["--verify-state", str(path), *expected]), 0
            )
            document["state"]["consumed"] = False
            path.write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(
                main(["--verify-state", str(path), *expected]), 1
            )
            document["state"]["consumed"] = True
            document["state"]["signature_verified"] = False
            path.write_text(json.dumps(document), encoding="utf-8")
            self.assertEqual(
                main(["--verify-state", str(path), *expected]), 1
            )


if __name__ == "__main__":
    unittest.main()
