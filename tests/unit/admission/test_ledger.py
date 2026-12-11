from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from change_harness.root.root_custody import (
    HAVE_NACL,
    EncryptedFileStore,
    generate_root_key,
)
from change_harness.evidence.canonical import canonical_bytes
from change_harness.root.root_custody import sign_payload
from change_harness.verification.ledger import (
    LocalLedger,
    check_ledger_text,
    load_signing_key,
    parse_trusted_keys,
    verify_ledger_record,
)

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


@unittest.skipUnless(HAVE_NACL, "PyNaCl is required for ledger signatures")
class SignedLocalLedgerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.key = generate_root_key()
        self.trusted = {self.key.key_id: self.key.public_key_b64}

    def ledger(self, **kwargs: object) -> LocalLedger:
        return LocalLedger(
            self.root,
            signing_key=self.key,
            trusted_keys=self.trusted,
            **kwargs,
        )

    def test_signed_record_is_verified(self) -> None:
        ledger = self.ledger()
        permit = make_permit()
        result = ledger.consume(permit, "request-1", now=NOW)
        self.assertTrue(result.ok)
        self.assertIsNotNone(result.record)
        self.assertEqual(verify_ledger_record(result.record, self.trusted), [])
        self.assertEqual(ledger.lookup(permit, "request-1").state, "CONSUMED")

    def test_unsigned_legacy_record_is_not_authoritative(self) -> None:
        LocalLedger(self.root).consume(make_permit(), "request-1", now=NOW)
        ledger = LocalLedger(self.root, trusted_keys=self.trusted)
        result = ledger.lookup(make_permit(), "request-1")
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "UNSIGNED_LEGACY")

    def test_tampered_record_is_rejected(self) -> None:
        ledger = self.ledger()
        permit = make_permit()
        self.assertTrue(ledger.consume(permit, "request-1", now=NOW).ok)
        path = next((self.root / "permits").glob("*.json"))
        record = json.loads(path.read_text(encoding="utf-8"))
        record["head_sha"] = "e" * 40
        path.write_text(json.dumps(record), encoding="utf-8")
        result = ledger.lookup(permit, "request-1")
        self.assertFalse(result.ok)
        self.assertEqual(result.state, "SIGNATURE_INVALID")

    def test_untrusted_key_is_rejected(self) -> None:
        ledger = self.ledger()
        permit = make_permit()
        self.assertTrue(ledger.consume(permit, "request-1", now=NOW).ok)
        other = generate_root_key()
        other_ledger = LocalLedger(
            self.root, trusted_keys={other.key_id: other.public_key_b64}
        )
        result = other_ledger.lookup(permit, "request-1")
        self.assertEqual(result.state, "SIGNATURE_INVALID")

    def test_checkpoint_binds_signed_records(self) -> None:
        ledger = self.ledger()
        self.assertTrue(ledger.consume(make_permit(), "request-1", now=NOW).ok)
        checkpoint = self.root / "checkpoint.json"
        ledger.write_checkpoint(checkpoint, now=NOW)
        self.assertEqual(ledger.verify_checkpoint(checkpoint, now=NOW), [])

    def test_checkpoint_detects_truncation(self) -> None:
        ledger = self.ledger()
        self.assertTrue(ledger.consume(make_permit(), "request-1", now=NOW).ok)
        other = make_permit()
        other["permit_id"] = "permit-2"
        self.assertTrue(ledger.consume(other, "request-2", now=NOW).ok)
        checkpoint = self.root / "checkpoint.json"
        ledger.write_checkpoint(checkpoint, now=NOW)
        next((self.root / "permits").glob("*.json")).unlink()
        errors = ledger.verify_checkpoint(checkpoint, now=NOW)
        self.assertTrue(errors)
        self.assertIn("sequence", errors[0])

    def test_expired_checkpoint_is_rejected(self) -> None:
        ledger = self.ledger()
        self.assertTrue(ledger.consume(make_permit(), "request-1", now=NOW).ok)
        checkpoint = self.root / "checkpoint.json"
        ledger.write_checkpoint(
            checkpoint, now=NOW - timedelta(hours=2), ttl_seconds=60
        )
        self.assertEqual(
            ledger.verify_checkpoint(checkpoint, now=NOW), ["checkpoint is expired"]
        )

    def test_tampered_checkpoint_is_rejected(self) -> None:
        ledger = self.ledger()
        self.assertTrue(ledger.consume(make_permit(), "request-1", now=NOW).ok)
        checkpoint = self.root / "checkpoint.json"
        signed = ledger.write_checkpoint(checkpoint, now=NOW)
        signed["records_digest"] = "sha256:" + "a" * 64
        checkpoint.write_text(json.dumps(signed), encoding="utf-8")
        self.assertEqual(
            ledger.verify_checkpoint(checkpoint, now=NOW),
            ["ledger record signature is invalid"],
        )

    def test_trusted_key_parser_round_trips(self) -> None:
        parsed = parse_trusted_keys(
            [f"{self.key.key_id}={self.key.public_key_b64}"]
        )
        self.assertEqual(parsed, {self.key.key_id: self.key.public_key_b64})

    def test_trusted_key_parser_rejects_a_mismatched_id(self) -> None:
        with self.assertRaises(ValueError):
            parse_trusted_keys(["0" * 64 + "=" + self.key.public_key_b64])

    def test_encrypted_signing_key_round_trips(self) -> None:
        path = self.root / "ledger-key.json"
        EncryptedFileStore(path, "correct horse").save(self.key)
        loaded = load_signing_key(path, "correct horse")
        self.assertEqual(loaded.key_id, self.key.key_id)
        self.assertEqual(loaded.public_key_b64, self.key.public_key_b64)

    def test_cross_language_conformance_vector_verifies(self) -> None:
        fixture = json.loads(
            (Path(__file__).resolve().parents[2] / "fixtures" / "ledger-event-signature.json").read_text(
                encoding="utf-8"
            )
        )
        signed = dict(fixture["event"])
        signed["signature"] = fixture["signature"]
        text = json.dumps(signed, separators=(",", ":")) + "\n"
        trusted = {fixture["key_id"]: fixture["public_key_b64"]}
        self.assertEqual(check_ledger_text(text, trusted), ([], 0))
        signed["event"] = "tampered"
        errors, _ = check_ledger_text(json.dumps(signed), trusted)
        self.assertTrue(any("signature is invalid" in error for error in errors), errors)

    def test_signed_merge_event_verifies(self) -> None:
        event = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": 1,
            "prev": "sha256:" + hashlib.sha256(b"").hexdigest(),
            "type": "CONSUMED",
            "permit_id": "permit-1",
            "at": "2026-12-11T00:00:00Z",
        }
        signature = sign_payload(self.key, canonical_bytes(event))
        signed = dict(event)
        signed["signature"] = {
            "key_id": self.key.key_id,
            "alg": "ed25519",
            "sig": signature,
        }
        text = json.dumps(signed, separators=(",", ":")) + "\n"
        self.assertEqual(check_ledger_text(text, self.trusted), ([], 0))
        self.assertTrue(check_ledger_text(json.dumps(event), self.trusted)[0])

    def test_tampered_merge_event_signature_is_rejected(self) -> None:
        event = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": 1,
            "prev": "sha256:" + hashlib.sha256(b"").hexdigest(),
            "type": "CONSUMED",
            "permit_id": "permit-1",
            "at": "2026-12-11T00:00:00Z",
        }
        signature = sign_payload(self.key, canonical_bytes(event))
        signed = dict(event)
        signed["signature"] = {
            "key_id": self.key.key_id,
            "alg": "ed25519",
            "sig": signature,
        }
        signed["permit_id"] = "permit-2"
        errors, _ = check_ledger_text(json.dumps(signed), self.trusted)
        self.assertTrue(any("signature is invalid" in error for error in errors), errors)

    def test_checkpoint_from_another_key_is_rejected(self) -> None:
        ledger = self.ledger()
        self.assertTrue(ledger.consume(make_permit(), "request-1", now=NOW).ok)
        checkpoint = self.root / "checkpoint.json"
        ledger.write_checkpoint(checkpoint, now=NOW)
        other = generate_root_key()
        other_ledger = LocalLedger(
            self.root, trusted_keys={other.key_id: other.public_key_b64}
        )
        self.assertEqual(
            other_ledger.verify_checkpoint(checkpoint, now=NOW),
            ["ledger record signing key is not trusted"],
        )


if __name__ == "__main__":
    unittest.main()


def _event_line(text: str, seq: int, payload: dict) -> str:
    event = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": seq,
        "prev": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    event.update(payload)
    return json.dumps(event) + "\n"


class EventLinkageTests(unittest.TestCase):
    def test_permit_digest_and_slot_must_agree_between_consumed_and_merged(self) -> None:
        digest_value = "sha256:" + "a" * 64
        text = _event_line(
            "",
            1,
            {
                "type": "CONSUMED",
                "permit_id": "permit-1",
                "permit_digest": digest_value,
                "consumption_slot": "slot-1",
            },
        )
        text += _event_line(
            text,
            2,
            {
                "type": "MERGED",
                "permit_id": "permit-1",
                "consumed_seq": 1,
                "permit_digest": "sha256:" + "b" * 64,
                "consumption_slot": "slot-2",
            },
        )
        errors, _legacy = check_ledger_text(text)
        self.assertTrue(any("permit_digest" in error for error in errors), errors)
        self.assertTrue(any("consumption_slot" in error for error in errors), errors)

    def test_malformed_slot_and_digest_are_reported(self) -> None:
        text = _event_line(
            "",
            1,
            {
                "type": "CONSUMED",
                "permit_id": "permit-1",
                "permit_digest": "sha256:not-a-digest",
                "consumption_slot": " ",
            },
        )
        errors, _legacy = check_ledger_text(text)
        self.assertTrue(any("permit_digest" in error for error in errors), errors)
        self.assertTrue(any("consumption_slot" in error for error in errors), errors)

    def test_check_run_id_must_be_a_non_negative_int(self) -> None:
        text = _event_line(
            "",
            1,
            {
                "type": "CONSUMED",
                "permit_id": "permit-1",
                "check_run_id": True,
            },
        )
        errors, _legacy = check_ledger_text(text)
        self.assertTrue(any("check_run_id" in error for error in errors), errors)


@unittest.skipUnless(HAVE_NACL, "PyNaCl is required for ledger signatures")
class CheckpointFloorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.key = generate_root_key()
        self.trusted = {self.key.key_id: self.key.public_key_b64}
        self.ledger = LocalLedger(
            self.root, signing_key=self.key, trusted_keys=self.trusted
        )
        self.assertTrue(
            self.ledger.consume(make_permit(), "request-1", now=NOW).ok
        )

    def test_checkpoint_records_the_readable_floor(self) -> None:
        checkpoint = self.ledger.write_checkpoint(
            self.root / "checkpoint.json", now=NOW
        )
        self.assertEqual(checkpoint["permit_ids"], ["permit-1"])
        self.assertEqual(checkpoint["max_epoch"], 1)
        self.assertEqual(
            self.ledger.verify_checkpoint(
                self.root / "checkpoint.json", now=NOW
            ),
            [],
        )

    def test_changed_permit_ids_are_rejected(self) -> None:
        path = self.root / "checkpoint.json"
        checkpoint = self.ledger.write_checkpoint(path, now=NOW)
        checkpoint["permit_ids"] = ["permit-other"]
        signed = sign_payload(self.key, canonical_bytes(
            {key: value for key, value in checkpoint.items() if key != "signature"}
        ))
        checkpoint["signature"] = {
            "key_id": self.key.key_id,
            "alg": "ed25519",
            "sig": signed,
        }
        path.write_text(json.dumps(checkpoint), encoding="utf-8")
        self.assertEqual(
            self.ledger.verify_checkpoint(path, now=NOW),
            ["checkpoint permit ids do not match the ledger"],
        )

    def test_changed_max_epoch_is_rejected(self) -> None:
        path = self.root / "checkpoint.json"
        checkpoint = self.ledger.write_checkpoint(path, now=NOW)
        checkpoint["max_epoch"] = 9
        signed = sign_payload(self.key, canonical_bytes(
            {key: value for key, value in checkpoint.items() if key != "signature"}
        ))
        checkpoint["signature"] = {
            "key_id": self.key.key_id,
            "alg": "ed25519",
            "sig": signed,
        }
        path.write_text(json.dumps(checkpoint), encoding="utf-8")
        self.assertEqual(
            self.ledger.verify_checkpoint(path, now=NOW),
            ["checkpoint max epoch does not match the ledger"],
        )
