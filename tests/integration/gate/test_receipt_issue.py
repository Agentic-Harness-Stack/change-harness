from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "receipt_issue.py"
sys.path.insert(0, str(REPO / "src"))

from change_harness.evidence.canonical import digest  # noqa: E402
from change_harness.root.root_custody import (  # noqa: E402
    HAVE_NACL,
    generate_root_key,
)
from change_harness.verification import receipt as receipt_module  # noqa: E402
from change_harness.verification.ledger import sign_ledger_record  # noqa: E402

BASE = "a" * 40
HEAD = "b" * 40
HEAD_TREE = "c" * 40
RESULT_TREE = "d" * 40
PR = 7
AT = "2026-12-11T00:00:00Z"


def make_permit() -> dict:
    return {
        "schema": "change-harness/merge-permit/v0.2",
        "permit_id": "permit-7",
        "phase": "consumption",
        "nonce": "n" * 16,
        "repo": "owner/repo",
        "change_id": str(PR),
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


def event_line(text: str, payload: dict) -> str:
    event = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": len(text.splitlines()) + 1,
        "prev": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    event.update(payload)
    return json.dumps(event) + "\n"


def make_events(permit: dict, *, signing_key=None) -> str:
    text = ""
    consumed = {
        "type": "CONSUMED",
        "state": "CONSUMED",
        "repo": permit["repo"],
        "pr": PR,
        "permit_id": permit["permit_id"],
        "permit_digest": digest(permit),
        "consumption_slot": permit["consumption_slot"],
        "base_sha": permit["base_sha"],
        "head_sha": permit["head_sha"],
        "result_tree_sha": permit["result_tree_sha"],
        "check_run_id": permit["check_run_id"],
        "at": AT,
    }
    if signing_key is not None:
        consumed = sign_ledger_record(
            event_payload(text, consumed), signing_key
        )
        text += json.dumps(consumed) + "\n"
    else:
        text += event_line(text, consumed)
    merged = {
        "type": "MERGED",
        "state": "MERGED",
        "repo": permit["repo"],
        "pr": PR,
        "permit_id": permit["permit_id"],
        "permit_digest": digest(permit),
        "consumption_slot": permit["consumption_slot"],
        "base_sha": permit["base_sha"],
        "head_sha": permit["head_sha"],
        "result_tree_sha": permit["result_tree_sha"],
        "consumed_seq": 1,
        "merge_commit_sha": "e" * 40,
        "merge_style": "squash",
        "check_run_id": permit["check_run_id"],
        "at": AT,
    }
    if signing_key is not None:
        merged = sign_ledger_record(event_payload(text, merged), signing_key)
        text += json.dumps(merged) + "\n"
    else:
        text += event_line(text, merged)
    return text


def event_payload(text: str, payload: dict) -> dict:
    event = {
        "schema": "change-harness/ledger-event/v0.1",
        "seq": len(text.splitlines()) + 1,
        "prev": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    event.update(payload)
    return event


class ReceiptIssueTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.permit = make_permit()
        self.permit_path = self.root / "permit.json"
        self.permit_path.write_text(json.dumps(self.permit), encoding="utf-8")
        self.events = self.root / "events.jsonl"
        self.events.write_text(make_events(self.permit), encoding="utf-8")
        self.out = self.root / "receipt.json"
        self.bundle = "sha256:" + "f" * 64

    def issue(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--permit",
                str(self.permit_path),
                "--events",
                str(self.events),
                "--out",
                str(self.out),
                "--merge-commit",
                "e" * 40,
                "--landed-tree",
                RESULT_TREE,
                "--permit-bundle-digest",
                self.bundle,
                *extra,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_issue_binds_permit_pr_head_tree_and_consumed_seq(self) -> None:
        completed = self.issue()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        receipt = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(receipt["permit_digest"], digest(self.permit))
        self.assertEqual(receipt["consumption_slot"], "slot-7")
        self.assertEqual(receipt["pr"], PR)
        self.assertEqual(receipt["head_sha"], HEAD)
        self.assertEqual(receipt["head_tree_sha"], HEAD_TREE)
        self.assertEqual(receipt["result_tree_sha"], RESULT_TREE)
        self.assertEqual(receipt["landed_tree_sha"], RESULT_TREE)
        self.assertEqual(receipt["consumed_seq"], 1)
        self.assertEqual(receipt["merge_style"], "squash")
        self.assertEqual(receipt_module.shape_errors(receipt), [])

    def test_a_landed_tree_mismatch_writes_nothing(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--permit",
                str(self.permit_path),
                "--events",
                str(self.events),
                "--out",
                str(self.out),
                "--merge-commit",
                "e" * 40,
                "--landed-tree",
                "0" * 40,
                "--permit-bundle-digest",
                self.bundle,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 1)
        self.assertFalse(self.out.exists())

    def test_a_missing_bundle_digest_is_refused(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--permit",
                str(self.permit_path),
                "--events",
                str(self.events),
                "--out",
                str(self.out),
                "--merge-commit",
                "e" * 40,
                "--landed-tree",
                RESULT_TREE,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("permit_bundle_digest", completed.stdout)
        self.assertFalse(self.out.exists())

    def test_a_broken_ledger_is_refused(self) -> None:
        broken = self.events.read_text(encoding="utf-8").replace(
            '"consumed_seq": 1', '"consumed_seq": 2'
        )
        self.events.write_text(broken, encoding="utf-8")
        completed = self.issue()
        self.assertEqual(completed.returncode, 1)
        self.assertIn("does not validate", completed.stdout)

    def test_a_merged_event_for_another_permit_is_not_used(self) -> None:
        permit = make_permit()
        permit["permit_id"] = "permit-other"
        self.permit_path.write_text(json.dumps(permit), encoding="utf-8")
        completed = self.issue()
        self.assertEqual(completed.returncode, 1)
        self.assertIn("no MERGED event for permit", completed.stdout)


@unittest.skipUnless(HAVE_NACL, "PyNaCl is required for signed ledger events")
class SignedReceiptIssueTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.permit = make_permit()
        self.permit_path = self.root / "permit.json"
        self.permit_path.write_text(json.dumps(self.permit), encoding="utf-8")
        self.events = self.root / "events.jsonl"
        self.out = self.root / "receipt.json"
        self.bundle = "sha256:" + "f" * 64
        self.key = generate_root_key()
        self.trusted = f"{self.key.key_id}={self.key.public_key_b64}"
        self.events.write_text(
            make_events(self.permit, signing_key=self.key), encoding="utf-8"
        )

    def issue(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--permit",
                str(self.permit_path),
                "--events",
                str(self.events),
                "--out",
                str(self.out),
                "--merge-commit",
                "e" * 40,
                "--landed-tree",
                RESULT_TREE,
                "--permit-bundle-digest",
                self.bundle,
                *extra,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_signed_ledger_verifies_and_tampering_is_refused(self) -> None:
        completed = self.issue("--ledger-trusted-key", self.trusted)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        lines = self.events.read_text(encoding="utf-8").splitlines()
        merged = json.loads(lines[1])
        merged["head_sha"] = "0" * 40
        lines[1] = json.dumps(merged)
        self.events.write_text("\n".join(lines) + "\n", encoding="utf-8")
        completed = self.issue("--ledger-trusted-key", self.trusted)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("signature is invalid", completed.stdout)
