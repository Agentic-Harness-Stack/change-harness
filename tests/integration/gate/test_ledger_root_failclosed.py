"""Fail-closed boundaries for the append-only ledger and the C0 root approval.

Two boundaries share this file because both are refusal surfaces:

* the ledger's append path and local single-use store must never accept a torn
  tail, a duplicate sequence, a re-consumed permit, a stale epoch, or a partial
  record as if it were valid history;
* the C0 root-approval verifier must refuse a missing, expired, malformed, or
  wrongly bound approval instead of reporting "unavailable" as a pass.

The ledger tests use the real scripts/modules on files confined to a
``TemporaryDirectory``. The approval tests use the shared C0 fixture and the
production signing-bytes function, with an injected cosign port, so every
negative vector changes exactly one field of an otherwise valid pair.
"""

from __future__ import annotations

try:
    from tests.paths import TESTS_ROOT, repo_root
except ImportError:  # `python -m unittest discover -s tests`
    from paths import TESTS_ROOT, repo_root

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

REPO = repo_root()
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(TESTS_ROOT))

import ledger_record  # noqa: E402
from change_harness.policy import load_policy  # noqa: E402
from change_harness.verification import ledger, root_approval  # noqa: E402
from change_harness.verification.verify import (  # noqa: E402
    C0_APPROVAL_ERROR,
    digest,
    verify_documents,
)
from helpers import make_c0_case  # noqa: E402

NOW = datetime(2026, 11, 22, 0, 5, tzinfo=UTC)
AT = "2026-11-25T00:00:00Z"
KEY_ID = "root-2026-01"
MERGE = "1" * 40
RESULT_TREE = "2" * 40
HEAD = "3" * 40

RECORD_KWARGS = {
    "repo": "owner/repo",
    "pr": 42,
    "merge_commit": MERGE,
    "result_tree": RESULT_TREE,
    "reason": "root bypass: operator unblocked a base-tree defect",
    "at": AT,
    "head_sha": HEAD,
    "merge_style": "squash",
}


def _sha256_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _event(text: str, *, seq: int, **payload: object) -> str:
    event: dict[str, object] = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": seq,
        "prev": _sha256_text(text),
        "type": "CONSUMED",
        "repo": "owner/repo",
        "pr": 1,
        "permit_id": f"permit-{seq}",
        "at": AT,
    }
    event.update(payload)
    return json.dumps(event) + "\n"


def _base_ledger() -> str:
    text = _event("", seq=1)
    text += _event(
        text,
        seq=2,
        type="MERGED",
        permit_id="permit-1",
        consumed_seq=1,
        merge_commit_sha="a" * 40,
        result_tree_sha="b" * 40,
        head_sha="c" * 40,
    )
    return text


class LedgerAppendBoundaryTests(unittest.TestCase):
    """The append script refuses duplicates and torn tails before it writes."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "events.jsonl"
        self.path.write_text(_base_ledger(), encoding="utf-8")

    def test_duplicate_merge_append_is_refused(self) -> None:
        updated, sequences = ledger_record.record(self.path.read_text(), **RECORD_KWARGS)
        self.assertEqual(sequences, [3, 4])
        self.path.write_text(updated, encoding="utf-8")
        before = self.path.read_bytes()

        with self.assertRaises(ledger_record.RecordError) as caught:
            ledger_record.record(updated, **RECORD_KWARGS)

        self.assertEqual(str(caught.exception), "this merge commit is already recorded")
        self.assertEqual(self.path.read_bytes(), before)

    def test_torn_tail_is_refused_with_the_line_that_broke(self) -> None:
        torn = self.path.read_text() + "garbage"
        self.path.write_text(torn, encoding="utf-8")
        before = self.path.read_bytes()
        errors, _legacy = ledger.check_ledger_text(torn)
        self.assertEqual(
            errors,
            ["line 3 is not valid JSON: Expecting value: line 1 column 1 (char 0)"],
        )

        with self.assertRaises(ledger_record.RecordError) as caught:
            ledger_record.record(torn, **RECORD_KWARGS)

        self.assertEqual(
            str(caught.exception),
            "refusing to append to a ledger that does not validate: " + errors[0],
        )
        self.assertEqual(self.path.read_bytes(), before)

    def test_failed_atomic_replace_keeps_original_and_cleans_up(self) -> None:
        original = self.path.read_text()
        updated, _ = ledger_record.record(original, **RECORD_KWARGS)

        with mock.patch.object(
            ledger_record.os, "replace", side_effect=OSError("disk full")
        ):
            with self.assertRaises(OSError) as caught:
                ledger_record._atomic_write(self.path, updated)

        self.assertEqual(str(caught.exception), "disk full")
        self.assertEqual(self.path.read_text(), original)
        self.assertEqual(list(self.path.parent.glob(".ledger-*")), [])

        ledger_record._atomic_write(self.path, updated)
        self.assertEqual(self.path.read_text(), updated)
        errors, _legacy = ledger.check_ledger_text(updated)
        self.assertEqual(errors, [])

    def test_duplicate_sequence_is_reported(self) -> None:
        first = _event("", seq=1)
        second = _event(
            first,
            seq=1,
            type="MERGED",
            consumed_seq=1,
            merge_commit_sha="a" * 40,
            result_tree_sha="b" * 40,
        )
        self.assertEqual(
            ledger.check_ledger_text(first + second),
            (["line 2 has seq 1, expected 2"], 0),
        )

    def test_duplicate_consume_is_reported(self) -> None:
        first = _event("", seq=1, permit_id="permit-dup")
        second = _event(first, seq=2, permit_id="permit-dup")
        self.assertEqual(
            ledger.check_ledger_text(first + second),
            (["line 2 consumes an already consumed permit"], 0),
        )


class LocalLedgerBoundaryTests(unittest.TestCase):
    """The local single-use store names every duplicate and partial record."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def permit(self, permit_id: str = "permit-dup", **overrides: object) -> dict:
        permit = {
            "schema": "change-harness/merge-permit/v0.1",
            "permit_id": permit_id,
            "expires_at": "2026-11-22T00:10:00Z",
            "epoch": 1,
        }
        permit.update(overrides)
        return permit

    def test_duplicate_consume_is_idempotent_then_replay(self) -> None:
        ledger_store = ledger.LocalLedger(self.root)
        permit = self.permit()

        first = ledger_store.consume(permit, "request-1", now=NOW)
        self.assertEqual(
            (first.ok, first.state, first.reason),
            (True, "CONSUMED", "permit consumed"),
        )

        same_request = ledger_store.consume(permit, "request-1", now=NOW)
        self.assertEqual(
            (same_request.ok, same_request.state, same_request.reason),
            (True, "ALREADY_CONSUMED", "idempotent retry"),
        )
        self.assertEqual(same_request.record, first.record)

        other_request = ledger_store.consume(permit, "request-2", now=NOW)
        self.assertEqual(
            (other_request.ok, other_request.state, other_request.reason),
            (False, "REPLAY", "permit was already consumed"),
        )
        self.assertEqual(other_request.record, first.record)

        self.assertEqual(len(list((self.root / "permits").glob("*.json"))), 1)
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def test_candidate_tree_mismatch_is_invalid_and_writes_nothing(self) -> None:
        permit = self.permit(
            schema="change-harness/merge-permit/v0.2",
            candidate_tree_sha="e" * 40,
            result_tree_sha="f" * 40,
        )
        result = ledger.LocalLedger(self.root).consume(permit, "request-1", now=NOW)
        self.assertEqual(
            (result.ok, result.state, result.reason),
            (False, "INVALID", "permit result_tree_sha does not match candidate_tree_sha"),
        )
        self.assertEqual(list((self.root / "permits").iterdir()), [])

    def test_partial_record_is_corrupt_and_is_not_overwritten(self) -> None:
        ledger_store = ledger.LocalLedger(self.root)
        permit = self.permit()
        self.assertTrue(ledger_store.consume(permit, "request-1", now=NOW).ok)
        record_path = ledger_store._path_for(permit["permit_id"])
        record_path.write_bytes(record_path.read_bytes()[:12])
        torn = record_path.read_bytes()

        lookup = ledger_store.lookup(permit, "request-1")
        self.assertEqual(
            (lookup.ok, lookup.state, lookup.reason),
            (False, "CORRUPT", "ledger record is unreadable"),
        )

        retry = ledger_store.consume(permit, "request-1", now=NOW)
        self.assertEqual(
            (retry.ok, retry.state, retry.reason),
            (False, "CORRUPT", "existing record is unreadable"),
        )
        self.assertEqual(record_path.read_bytes(), torn)

    def test_max_epoch_is_the_high_water_mark(self) -> None:
        ledger_store = ledger.LocalLedger(self.root)
        ledger_store.consume(self.permit("permit-2", epoch=2), "request-2", now=NOW)
        ledger_store.consume(self.permit("permit-5", epoch=5), "request-5", now=NOW)
        self.assertEqual(ledger_store.max_epoch(), 5)

    def test_max_epoch_refuses_missing_or_malformed_epoch(self) -> None:
        marker = object()
        for bad_epoch in (marker, "5", -1, True, None):
            with self.subTest(epoch=bad_epoch), tempfile.TemporaryDirectory() as tmp:
                ledger_store = ledger.LocalLedger(Path(tmp))
                self.assertTrue(
                    ledger_store.consume(self.permit(), "request-1", now=NOW).ok
                )
                record_path = next((Path(tmp) / "permits").glob("*.json"))
                record = json.loads(record_path.read_text(encoding="utf-8"))
                if bad_epoch is marker:
                    record.pop("epoch")
                else:
                    record["epoch"] = bad_epoch
                record_path.write_text(json.dumps(record), encoding="utf-8")

                with self.assertRaises(ValueError) as caught:
                    ledger_store.max_epoch()

                self.assertEqual(
                    str(caught.exception),
                    f"ledger record has no valid epoch: {record_path}",
                )

    def test_max_epoch_refuses_unsigned_record_when_keys_are_trusted(self) -> None:
        self.assertTrue(
            ledger.LocalLedger(self.root)
            .consume(self.permit(), "request-1", now=NOW)
            .ok
        )
        record_path = next((self.root / "permits").glob("*.json"))
        trusted = ledger.LocalLedger(
            self.root, trusted_keys={"ledger-key": "ed25519:AAAA"}
        )
        with self.assertRaises(ValueError) as caught:
            trusted.max_epoch()
        self.assertEqual(
            str(caught.exception),
            f"ledger record is not authoritative: {record_path}: "
            "ledger record is unsigned",
        )

    def test_max_epoch_reports_an_unreadable_record(self) -> None:
        self.assertTrue(
            ledger.LocalLedger(self.root)
            .consume(self.permit(), "request-1", now=NOW)
            .ok
        )
        record_path = next((self.root / "permits").glob("*.json"))
        record_path.write_text("{", encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            ledger.LocalLedger(self.root).max_epoch()
        self.assertTrue(
            str(caught.exception).startswith(
                f"ledger record is unreadable: {record_path}: "
            ),
            str(caught.exception),
        )


def _good_signer(payload: bytes, signature: str) -> bool:
    return signature == "test-signature"


class RootApprovalFailClosedTests(unittest.TestCase):
    """Every negative vector changes one binding of an otherwise valid pair."""

    @classmethod
    def setUpClass(cls) -> None:
        policy = load_policy(REPO / "policies/change-harness.policy.json")
        policy.pop("c0_approval", None)
        policy["c0_profile"] = "threshold"
        cls.policy = policy
        cls.schema = json.loads(
            (REPO / "spec/admission/schemas/root-approval.schema.json").read_text(
                encoding="utf-8-sig"
            )
        )

    def setUp(self) -> None:
        self.bundle, self.permit, self.document, self.envelope = make_c0_case(policy=self.policy)
        self.paths = list(self.bundle.pop("_c0_paths"))
        self.permit["evidence_bundle_digest"] = digest(self.bundle)

    def envelope_for(self, document: dict) -> dict:
        """Rebind the sidecar to a mutated document, keeping one variable."""

        return dict(
            self.envelope,
            key_id=document["root_key_id"],
            fingerprint="sha256:"
            + hashlib.sha256(
                root_approval.approval_signing_bytes(document)
            ).hexdigest(),
        )

    def errors(
        self,
        document: dict | None = None,
        envelope: dict | None = None,
        *,
        now: datetime = NOW,
        epoch: int = 1,
        root_key_id: str = KEY_ID,
        verifier=_good_signer,
        live_bindings: dict | None = None,
    ) -> list[str]:
        return verify_documents(
            self.bundle,
            self.permit,
            now=now,
            live_bindings=live_bindings,
            root_approval=document,
            root_approval_bundle=envelope,
            root_cosign_verifier=verifier,
            root_key_id=root_key_id,
            root_approval_paths=self.paths,
            root_approval_schema=self.schema,
            root_approval_policy=self.policy,
            root_approval_epoch=epoch,
        )

    def test_complete_approval_passes(self) -> None:
        self.assertEqual(self.errors(self.document, self.envelope), [])

    def test_missing_document_and_bundle_are_named(self) -> None:
        target = {
            "repo": self.permit["repo"],
            "base_sha": self.permit["base_sha"],
            "head_sha": self.permit["head_sha"],
            "result_tree_sha": self.permit["result_tree_sha"],
        }
        common = dict(
            target=target,
            base_tree=REPO,
            epoch=1,
            root_key_id=KEY_ID,
            public_key=None,
            public_key_digest=None,
        )
        self.assertEqual(
            root_approval.inspect(
                document_path=None, bundle_path=None, **common
            ),
            ["root-approval document was not supplied"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            document_path = Path(tmp) / "root-approval.json"
            document_path.write_text(json.dumps(self.document), encoding="utf-8")
            self.assertEqual(
                root_approval.inspect(
                    document_path=document_path, bundle_path=None, **common
                ),
                ["root-approval signature bundle was not supplied"],
            )

    def test_missing_nonce_is_a_shape_refusal(self) -> None:
        missing = {key: value for key, value in self.document.items() if key != "nonce"}
        self.assertEqual(
            self.errors(missing, self.envelope_for(missing)),
            [C0_APPROVAL_ERROR, "root-approval field nonce is missing"],
        )

    def test_wrong_nonce_shapes_are_shape_refusals(self) -> None:
        for bad_nonce, reason in (
            ("short", "root-approval field nonce is shorter than 16 characters"),
            (None, "root-approval field nonce is not a string"),
        ):
            with self.subTest(nonce=bad_nonce):
                changed = dict(self.document, nonce=bad_nonce)
                self.assertEqual(
                    self.errors(changed, self.envelope_for(changed)),
                    [C0_APPROVAL_ERROR, reason],
                )

    def test_expired_approval_is_refused(self) -> None:
        expired = dict(self.document, expires_at="2026-11-22T00:06:00Z")
        self.assertEqual(
            self.errors(
                expired,
                self.envelope_for(expired),
                now=datetime(2026, 11, 22, 0, 7, tzinfo=UTC),
            ),
            [C0_APPROVAL_ERROR, "root-approval is expired"],
        )

    def test_wrong_result_tree_is_refused(self) -> None:
        moved = dict(self.document, result_tree_sha="e" * 40)
        self.assertEqual(
            self.errors(moved, self.envelope_for(moved)),
            [C0_APPROVAL_ERROR, "root-approval result_tree_sha does not match the change"],
        )

    def test_wrong_document_root_key_is_refused(self) -> None:
        swapped = dict(self.document, root_key_id="attacker-root")
        self.assertEqual(
            self.errors(swapped, self.envelope_for(swapped)),
            [C0_APPROVAL_ERROR, "root-approval root_key_id is not the trusted root key"],
        )

    def test_sidecar_key_id_mismatch_is_refused(self) -> None:
        mismatched = dict(self.envelope, key_id="attacker-root")
        self.assertEqual(
            self.errors(self.document, mismatched),
            [
                C0_APPROVAL_ERROR,
                "root-approval signature bundle key_id does not match root_key_id",
            ],
        )

    def test_epoch_mismatch_is_refused(self) -> None:
        self.assertEqual(
            self.errors(self.document, self.envelope, epoch=2),
            [
                C0_APPROVAL_ERROR,
                "root-approval epoch does not match the live revocation epoch",
            ],
        )

    def test_revoked_root_key_is_refused(self) -> None:
        bindings = {
            "epoch": self.permit["epoch"],
            "revocation_digest": self.permit["revocation_digest"],
            "gate_digest": self.permit["gate_digest"],
            "revoked_key_ids": (KEY_ID,),
        }
        self.assertEqual(
            self.errors(self.document, self.envelope, live_bindings=bindings),
            [C0_APPROVAL_ERROR, "root-approval root_key_id is revoked"],
        )

    def test_signature_failure_is_refused(self) -> None:
        self.assertEqual(
            self.errors(
                self.document,
                self.envelope,
                verifier=lambda _payload, _signature: False,
            ),
            [C0_APPROVAL_ERROR, "root-approval signature did not verify"],
        )


if __name__ == "__main__":
    unittest.main()
