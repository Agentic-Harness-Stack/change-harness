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
SCRIPT = REPO / "scripts" / "ledger_record.py"
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))

import ledger_record  # noqa: E402
from change_harness.verification.ledger import check_ledger_text  # noqa: E402

MERGE = "1" * 40
TREE = "2" * 40
AT = "2026-11-25T00:00:00Z"
HEAD = "3" * 40


def event(lines: list[str], payload: dict) -> str:
    prev = "sha256:" + hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()
    body = {"schema": "change-harness/ledger-event/v0.1", "seq": len(lines) + 1, "prev": prev}
    body.update(payload)
    return json.dumps(body) + "\n"


def base_ledger() -> str:
    lines: list[str] = []
    lines.append(
        event(
            lines,
            {
                "type": "CONSUMED",
                "repo": "owner/repo",
                "pr": 1,
                "permit_id": "permit-1",
                "at": AT,
            },
        )
    )
    lines.append(
        event(
            lines,
            {
                "type": "MERGED",
                "repo": "owner/repo",
                "pr": 1,
                "permit_id": "permit-1",
                "at": AT,
                "consumed_seq": 1,
                "merge_commit_sha": "a" * 40,
                "result_tree_sha": "b" * 40,
            },
        )
    )
    return "".join(lines)


class LedgerRecordTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "events.jsonl"
        self.path.write_bytes(base_ledger().encode("utf-8"))

    def run_record(self, **overrides: object):
        values = {
            "repo": "owner/repo",
            "pr": 42,
            "merge_commit": MERGE,
            "result_tree": TREE,
            "reason": "root bypass: operator unblocked a base-tree defect",
            "at": AT,
            "head_sha": HEAD,
            "merge_style": "squash",
        }
        values.update(overrides)
        return ledger_record.record(self.path.read_text(encoding="utf-8"), **values)

    def test_appended_bypass_validates_and_is_labelled(self) -> None:
        updated, sequences = self.run_record()
        errors, legacy = check_ledger_text(updated)
        self.assertEqual(errors, [])
        self.assertEqual(legacy, 0)
        self.assertEqual(sequences, [3, 4])
        merged = [json.loads(line) for line in updated.splitlines() if line.strip()][-1]
        self.assertEqual(merged["type"], "MERGED")
        self.assertTrue(merged["permit_id"].startswith("root-bypass-42-"))
        self.assertEqual(merged["merge_commit_sha"], MERGE)

    def test_merged_event_names_head_and_style(self) -> None:
        # check_ledger --repo ties a MERGED event to its commit through head_sha
        # and, for a single-parent commit, merge_style. Without them that check
        # refuses the event the documented command produced.
        updated, _ = self.run_record()
        merged = json.loads(updated.splitlines()[-1])
        self.assertEqual(merged["type"], "MERGED")
        self.assertEqual(merged["head_sha"], HEAD)
        self.assertEqual(merged["merge_style"], "squash")

    def test_bad_head_or_style_is_refused(self) -> None:
        with self.assertRaises(ledger_record.RecordError):
            self.run_record(head_sha="nope")
        with self.assertRaises(ledger_record.RecordError):
            self.run_record(merge_style="fast-forward")

    def test_missing_trailing_newline_is_repaired(self) -> None:
        text = base_ledger().rstrip("\n")
        updated, _ = ledger_record.record(
            text,
            repo="owner/repo",
            pr=42,
            merge_commit=MERGE,
            result_tree=TREE,
            reason="x",
            at=AT,
            head_sha=HEAD,
            merge_style="squash",
        )
        errors, _ = check_ledger_text(updated)
        self.assertEqual(errors, [])

    def test_empty_ledger_is_refused(self) -> None:
        with self.assertRaises(ledger_record.RecordError):
            ledger_record.record(
                "",
                repo="owner/repo",
                pr=42,
                merge_commit=MERGE,
                result_tree=TREE,
                reason="x",
                at=AT,
                head_sha=HEAD,
                merge_style="squash",
            )

    def test_duplicate_merge_is_refused(self) -> None:
        updated, _ = self.run_record()
        with self.assertRaises(ledger_record.RecordError):
            ledger_record.record(
                updated,
                repo="owner/repo",
                pr=42,
                merge_commit=MERGE,
                result_tree=TREE,
                reason="again",
                at=AT,
                head_sha=HEAD,
                merge_style="squash",
            )

    def test_broken_chain_is_refused(self) -> None:
        broken = base_ledger().replace('"pr": 1', '"pr": 9', 1)
        with self.assertRaises(ledger_record.RecordError):
            ledger_record.record(
                broken,
                repo="owner/repo",
                pr=42,
                merge_commit=MERGE,
                result_tree=TREE,
                reason="x",
                at=AT,
                head_sha=HEAD,
                merge_style="squash",
            )

    def test_bad_object_ids_are_refused(self) -> None:
        with self.assertRaises(ledger_record.RecordError):
            self.run_record(merge_commit="nope")

    def test_cli_appends_and_exits_zero(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--events",
                str(self.path),
                "--repo",
                "owner/repo",
                "--pr",
                "42",
                "--merge-commit",
                MERGE,
                "--result-tree",
                TREE,
                "--reason",
                "operator unblocked a base-tree defect",
                "--at",
                AT,
                "--head-sha",
                HEAD,
                "--merge-style",
                "squash",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        errors, _ = check_ledger_text(self.path.read_text(encoding="utf-8"))
        self.assertEqual(errors, [])

    def test_cli_refuses_duplicate_with_exit_one(self) -> None:
        self.test_cli_appends_and_exits_zero()
        completed = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--events",
                str(self.path),
                "--repo",
                "owner/repo",
                "--pr",
                "42",
                "--merge-commit",
                MERGE,
                "--result-tree",
                TREE,
                "--reason",
                "duplicate",
                "--at",
                AT,
                "--head-sha",
                HEAD,
                "--merge-style",
                "squash",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 1)
        self.assertIn("already recorded", completed.stderr)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(
    __import__("change_harness.root.root_custody", fromlist=["HAVE_NACL"]).HAVE_NACL,
    "PyNaCl is required for ledger signing",
)
class SignedLedgerRecordTests(unittest.TestCase):
    def setUp(self) -> None:
        from change_harness.root.root_custody import generate_root_key

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "events.jsonl"
        self.key = generate_root_key()
        self.trusted = {self.key.key_id: self.key.public_key_b64}
        lines: list[str] = []
        lines.append(
            ledger_record._event(
                lines,
                {
                    "type": "CONSUMED",
                    "repo": "owner/repo",
                    "pr": 1,
                    "permit_id": "permit-1",
                    "at": AT,
                },
                self.key,
            )
        )
        lines.append(
            ledger_record._event(
                lines,
                {
                    "type": "MERGED",
                    "repo": "owner/repo",
                    "pr": 1,
                    "permit_id": "permit-1",
                    "at": AT,
                    "consumed_seq": 1,
                    "merge_commit_sha": "a" * 40,
                    "result_tree_sha": "b" * 40,
                },
                self.key,
            )
        )
        self.path.write_text("".join(lines), encoding="utf-8")

    def record(self, text: str, **overrides: object):
        values = {
            "repo": "owner/repo",
            "pr": 42,
            "merge_commit": MERGE,
            "result_tree": TREE,
            "reason": "root bypass: operator unblocked a base-tree defect",
            "at": AT,
            "head_sha": HEAD,
            "merge_style": "squash",
            "signing_key": self.key,
            "trusted_keys": self.trusted,
        }
        values.update(overrides)
        return ledger_record.record(text, **values)

    def test_new_events_are_signed_and_verify(self) -> None:
        updated, sequences = self.record(self.path.read_text(encoding="utf-8"))
        errors, legacy = check_ledger_text(updated, trusted_keys=self.trusted)
        self.assertEqual(errors, [])
        self.assertEqual(legacy, 0)
        events = [json.loads(line) for line in updated.splitlines() if line.strip()]
        self.assertTrue(all("signature" in event for event in events[-2:]))
        self.assertEqual(sequences, [3, 4])

    def test_a_signed_ledger_refuses_an_unsigned_append(self) -> None:
        updated, _ = self.record(self.path.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(
            ledger_record.RecordError, "signing key is required"
        ):
            ledger_record.record(
                updated,
                repo="owner/repo",
                pr=43,
                merge_commit="4" * 40,
                result_tree=TREE,
                reason="x",
                at=AT,
                head_sha=HEAD,
                merge_style="squash",
            )

    def test_a_trusted_append_without_a_key_is_refused(self) -> None:
        with self.assertRaisesRegex(ledger_record.RecordError, "requires"):
            ledger_record.record(
                self.path.read_text(encoding="utf-8"),
                repo="owner/repo",
                pr=42,
                merge_commit=MERGE,
                result_tree=TREE,
                reason="x",
                at=AT,
                head_sha=HEAD,
                merge_style="squash",
                trusted_keys=self.trusted,
            )

    def test_a_key_outside_the_trusted_set_is_refused(self) -> None:
        from change_harness.root.root_custody import generate_root_key

        other = generate_root_key()
        with self.assertRaisesRegex(ledger_record.RecordError, "not in the trusted"):
            ledger_record.record(
                self.path.read_text(encoding="utf-8"),
                repo="owner/repo",
                pr=42,
                merge_commit=MERGE,
                result_tree=TREE,
                reason="x",
                at=AT,
                head_sha=HEAD,
                merge_style="squash",
                signing_key=other,
                trusted_keys=self.trusted,
            )
