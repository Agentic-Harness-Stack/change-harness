from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "check_ledger.py"
sys.path.insert(0, str(REPO / "src"))

from change_harness.ledger import check_ledger_text  # noqa: E402


def _sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


class LedgerBuilder:
    def __init__(self) -> None:
        self.text = ""
        self.seq = 0

    def add(self, event_type: str, *, permit_id: str = "permit-1", **extra: object) -> None:
        self.seq += 1
        event = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": self.seq,
            "prev": _sha(self.text),
            "type": event_type,
            "repo": "owner/repo",
            "pr": 1,
            "permit_id": permit_id,
            "at": "2026-11-25T00:00:00Z",
        }
        event.update(extra)
        self.text += json.dumps(event) + "\n"


class LedgerIntegrityTests(unittest.TestCase):
    def test_valid_chain_passes(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        errors, legacy = check_ledger_text(builder.text)
        self.assertEqual(errors, [])
        self.assertEqual(legacy, 0)

    def test_edited_line_breaks_the_chain(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        tampered = builder.text.replace('"pr": 1', '"pr": 2', 1)
        self.assertTrue(any("prev does not match" in error for error in check_ledger_text(tampered)[0]))

    def test_sequence_gap_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        gap = builder.text + json.dumps(
            {
                "schema": "change-harness/ledger-event/v0.1",
                "seq": 3,
                "prev": _sha(builder.text),
                "type": "MERGED",
                "permit_id": "permit-1",
                "consumed_seq": 1,
            }
        ) + "\n"
        self.assertTrue(any("expected 2" in error for error in check_ledger_text(gap)[0]))

    def test_merge_without_consume_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("MERGED", consumed_seq=1)
        self.assertTrue(any("missing CONSUMED" in error for error in check_ledger_text(builder.text)[0]))

    def test_merge_for_another_permit_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED", permit_id="permit-1")
        builder.add("MERGED", permit_id="permit-2", consumed_seq=1)
        self.assertTrue(any("another permit" in error for error in check_ledger_text(builder.text)[0]))

    def test_double_merge_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        builder.add("MERGED", consumed_seq=1)
        self.assertTrue(any("second terminal" in error for error in check_ledger_text(builder.text)[0]))

    def test_unknown_type_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("APPROVED")
        self.assertTrue(any("unknown type" in error for error in check_ledger_text(builder.text)[0]))

    def test_empty_ledger_is_reported(self) -> None:
        self.assertEqual(check_ledger_text("")[0], ["ledger is empty"])

    def test_legacy_merges_before_the_first_consumed_are_counted(self) -> None:
        builder = LedgerBuilder()
        builder.add("MERGED", permit_id="legacy-1")
        builder.add("MERGED", permit_id="legacy-2")
        builder.add("CONSUMED", permit_id="permit-1")
        builder.add("MERGED", permit_id="permit-1", consumed_seq=3)
        errors, legacy = check_ledger_text(builder.text)
        self.assertEqual(errors, [])
        self.assertEqual(legacy, 2)

    def test_merge_without_consumed_seq_after_the_protocol_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED", permit_id="permit-1")
        builder.add("MERGED", permit_id="permit-2")
        errors, _ = check_ledger_text(builder.text)
        self.assertTrue(any("without a consumed_seq" in error for error in errors), errors)

    def test_boolean_seq_is_rejected(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        line = json.loads(builder.text)
        line["seq"] = True
        text = json.dumps(line) + "\n"
        errors, _ = check_ledger_text(text)
        self.assertTrue(any("seq" in error for error in errors), errors)

    def test_blank_line_breaks_the_chain(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        tampered = builder.text.replace("\n", "\n\n", 1)
        errors, _ = check_ledger_text(tampered)
        self.assertTrue(errors)

    def test_crlf_rewrite_is_detected(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        errors, _ = check_ledger_text(builder.text.replace("\n", "\r\n"))
        self.assertTrue(any("prev does not match" in error for error in errors), errors)

    def test_duplicate_json_key_is_rejected(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        line = json.loads(builder.text)
        text = json.dumps(line)[:-1] + ', "type": "CONSUMED"}' + "\n"
        errors, _ = check_ledger_text(text)
        self.assertTrue(any("duplicate key" in error for error in errors), errors)

    def test_merge_disagreeing_with_consumed_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED", pr=1)
        builder.add("MERGED", consumed_seq=1, pr=2)
        errors, _ = check_ledger_text(builder.text)
        self.assertTrue(any("disagrees" in error for error in errors), errors)

    def test_second_terminal_event_is_reported(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("FAILED", consumed_seq=1)
        builder.add("MERGED", consumed_seq=1)
        errors, _ = check_ledger_text(builder.text)
        self.assertTrue(any("second terminal" in error for error in errors), errors)

    def test_cli_exit_codes(self) -> None:
        builder = LedgerBuilder()
        builder.add("CONSUMED")
        builder.add("MERGED", consumed_seq=1)
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "events.jsonl"
            good.write_bytes(builder.text.encode("utf-8"))
            ok = subprocess.run(
                [sys.executable, str(SCRIPT), "--events", str(good)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            bad = Path(tmp) / "bad.jsonl"
            bad.write_bytes(builder.text.replace("MERGED", "BROKEN", 1).encode("utf-8"))
            failed = subprocess.run(
                [sys.executable, str(SCRIPT), "--events", str(bad)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(failed.returncode, 1)
            missing = subprocess.run(
                [sys.executable, str(SCRIPT), "--events", str(Path(tmp) / "absent.jsonl")],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(missing.returncode, 2)


if __name__ == "__main__":
    unittest.main()
