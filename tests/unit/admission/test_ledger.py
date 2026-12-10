from __future__ import annotations

import json
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.verification.ledger import LocalLedger

NOW = datetime(2026, 11, 22, tzinfo=UTC)


def make_permit(expires_at: datetime | None = None) -> dict:
    expiry = expires_at or (NOW + timedelta(minutes=10))
    return {
        "schema": "change-harness/merge-permit/v0.1",
        "permit_id": "permit-1",
        "phase": "consumption",
        "nonce": "n" * 16,
        "repo": "Agentic-Harness-Stack/change-harness",
        "change_id": "1",
        "contract_digest": "sha256:" + "1" * 64,
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "head_tree_sha": "c" * 40,
        "result_tree_sha": "d" * 40,
        "merge_group_ref": "refs/heads/gh-readonly-queue/main/pr-1",
        "policy_digest": "sha256:" + "2" * 64,
        "gate_digest": "sha256:" + "3" * 64,
        "evidence_bundle_digest": "sha256:" + "4" * 64,
        "authority_set_hash": "sha256:" + "5" * 64,
        "risk_class": "R1",
        "epoch": 1,
        "revocation_digest": "sha256:" + "6" * 64,
        "ledger_seq": 1,
        "issued_at": "2026-11-22T00:00:00Z",
        "expires_at": expiry.isoformat().replace("+00:00", "Z"),
        "consumption_slot": "slot-1",
        "app_id": 5871655,
        "installation_id": 184585264,
        "check_run_id": 1,
        "ci_oidc": {
            "issuer": "https://token.actions.githubusercontent.com",
            "subject": "repo:test",
            "repo_id": "1",
            "run_id": "1",
            "attempt": 1,
            "workflow_ref": "test.yml",
            "ref": "refs/heads/main",
            "sha": "b" * 40,
        },
        "signatures": [{"key_id": "test", "alg": "test", "sig": "test"}],
    }


def make_v02_permit(candidate: str | None = None) -> dict:
    permit = make_permit()
    permit["schema"] = "change-harness/merge-permit/v0.2"
    permit["candidate_tree_sha"] = candidate or ("e" * 40)
    permit["result_tree_sha"] = permit["candidate_tree_sha"]
    return permit


class LocalLedgerTests(unittest.TestCase):
    def test_consume_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_permit()
            first = ledger.consume(permit, "request-1", now=NOW)
            self.assertTrue(first.ok)
            self.assertEqual(first.state, "CONSUMED")
            second = ledger.consume(permit, "request-1", now=NOW)
            self.assertTrue(second.ok)
            self.assertEqual(second.state, "ALREADY_CONSUMED")
            third = ledger.consume(permit, "request-2", now=NOW)
            self.assertFalse(third.ok)
            self.assertEqual(third.state, "REPLAY")

    def test_v02_candidate_tree_is_recorded_and_checked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_v02_permit()
            result = ledger.consume(permit, "request-1", now=NOW)
            self.assertTrue(result.ok)
            self.assertEqual(result.record["candidate_tree_sha"], "e" * 40)
            self.assertEqual(
                ledger.lookup(permit, "request-1").state, "CONSUMED"
            )

    def test_v02_missing_candidate_tree_is_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_v02_permit()
            permit.pop("candidate_tree_sha")
            result = ledger.consume(permit, "request-1", now=NOW)
            self.assertFalse(result.ok)
            self.assertEqual(result.state, "INVALID")

    def test_v02_candidate_mismatch_is_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_v02_permit()
            permit["candidate_tree_sha"] = "f" * 40
            result = ledger.consume(permit, "request-1", now=NOW)
            self.assertFalse(result.ok)
            self.assertEqual(result.state, "INVALID")

    def test_lookup_after_consume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_permit()
            ledger.consume(permit, "request-1", now=NOW)
            result = ledger.lookup(permit, "request-1")
            self.assertTrue(result.ok)
            self.assertEqual(result.state, "CONSUMED")
            self.assertEqual(ledger.lookup(permit, "request-2").state, "REQUEST_MISMATCH")

    def test_lookup_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            result = ledger.lookup(make_permit(), "request-1")
            self.assertFalse(result.ok)
            self.assertEqual(result.state, "NOT_FOUND")

    def test_lookup_binding_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_permit()
            ledger.consume(permit, "request-1", now=NOW)
            other = make_permit()
            other["repo"] = "Agentic-Harness-Stack/other"
            result = ledger.lookup(other, "request-1")
            self.assertFalse(result.ok)
            self.assertEqual(result.state, "BINDING_MISMATCH")

    def test_expired_permit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            result = ledger.consume(
                make_permit(expires_at=NOW - timedelta(seconds=1)),
                "request-1",
                now=NOW,
            )
            self.assertFalse(result.ok)
            self.assertEqual(result.state, "EXPIRED")

    def test_replay_with_modified_permit_is_binding_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_permit()
            self.assertTrue(ledger.consume(permit, "request-1", now=NOW).ok)
            changed = make_permit()
            changed["repo"] = "Agentic-Harness-Stack/other"
            result = ledger.consume(changed, "request-1", now=NOW)
            self.assertFalse(result.ok)
            self.assertEqual(result.state, "BINDING_MISMATCH")

    def test_max_epoch_and_recorded_epoch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_permit()
            permit["epoch"] = 5
            result = ledger.consume(permit, "request-1", now=NOW)
            self.assertTrue(result.ok)
            self.assertEqual(result.record["epoch"], 5)
            self.assertEqual(ledger.max_epoch(), 5)

    def test_corrupt_epoch_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_permit()
            ledger.consume(permit, "request-1", now=NOW)
            path = next((Path(tmp) / "permits").glob("*.json"))
            record = json.loads(path.read_text(encoding="utf-8"))
            record["epoch"] = "not-an-int"
            path.write_text(json.dumps(record), encoding="utf-8")
            with self.assertRaises(ValueError):
                ledger.max_epoch()

    def test_concurrent_consume_has_one_winner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = LocalLedger(Path(tmp))
            permit = make_permit()
            barrier = threading.Barrier(8)
            results = []

            def worker(index: int) -> None:
                barrier.wait()
                results.append(ledger.consume(permit, f"request-{index}", now=NOW))

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            self.assertEqual(sum(1 for result in results if result.state == "CONSUMED"), 1)
            self.assertEqual(sum(1 for result in results if result.state == "REPLAY"), 7)


if __name__ == "__main__":
    unittest.main()
