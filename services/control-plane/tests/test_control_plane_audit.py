from __future__ import annotations

import importlib
import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from service_support import REPO_ROOT as ROOT

SERVICES = ROOT / "services" / "control-plane" / "src"
for entry in (str(SERVICES), str(ROOT / "src")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

audit = importlib.import_module("control_plane.audit")

NOW = 1_700_000_000
ACTOR = "operator-alice"
TENANT = "tenant-acme"
TARGET = "acme/widgets"
EVENT_FIELDS = {
    "schema",
    "seq",
    "timestamp",
    "actor",
    "tenant",
    "action",
    "target",
    "result",
    "prev",
    "digest",
}


class AuditTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "audit" / "events.jsonl"
        self.log = audit.AuditLog(self.path, clock=lambda: NOW)

    def append(self, action: str = "login", result: str = "success") -> audit.AuditEvent:
        return self.log.append(
            actor=ACTOR,
            tenant=TENANT,
            action=action,
            target=TARGET,
            result=result,
        )

    def line_text(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def write_lines(self, lines: list[str]) -> None:
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class AppendTests(AuditTestCase):
    def test_first_event_is_genesis_and_has_every_field(self) -> None:
        event = self.append()
        self.assertEqual(event.seq, 1)
        self.assertEqual(event.prev, audit.GENESIS_DIGEST)
        self.assertEqual(event.actor, ACTOR)
        self.assertEqual(event.tenant, TENANT)
        self.assertEqual(event.target, TARGET)
        self.assertEqual(event.result, "success")
        self.assertEqual(event.timestamp, "2023-11-14T22:13:20Z")
        self.assertEqual(event.digest, event.computed_digest())
        self.assertEqual(event.prev_digest, audit.GENESIS_DIGEST)
        self.assertEqual(
            set(json.loads(self.line_text())), EVENT_FIELDS
        )

    def test_second_event_chains_to_the_first(self) -> None:
        first = self.append("login")
        second = self.append("view")
        self.assertEqual(second.seq, 2)
        self.assertEqual(second.prev, first.digest)
        self.assertNotEqual(first.digest, second.digest)
        self.assertTrue(self.log.verify())
        self.assertEqual(self.log.verify(), [])
        self.assertEqual(self.log.verify().errors, [])

    def test_append_accepts_an_event_mapping(self) -> None:
        event = self.log.append_event(
            {
                "actor": ACTOR,
                "tenant": TENANT,
                "action": "login",
                "target": TARGET,
                "result": "success",
                "timestamp": "2023-11-14T22:13:20Z",
            }
        )
        self.assertEqual(event.seq, 1)
        self.assertTrue(self.log.verify())

    def test_timestamp_can_be_injected(self) -> None:
        event = self.append()
        later = self.log.append(
            actor=ACTOR,
            tenant=TENANT,
            action="view",
            target=TARGET,
            result="success",
            timestamp="2023-11-14T22:14:20Z",
        )
        self.assertNotEqual(event.timestamp, later.timestamp)
        self.assertEqual(later.timestamp, "2023-11-14T22:14:20Z")

    def test_append_creates_the_parent_directory(self) -> None:
        self.assertFalse(self.path.exists())
        self.append()
        self.assertTrue(self.path.exists())
        self.assertTrue(self.line_text().endswith("\n"))

    def test_bytes_on_disk_use_bare_line_feeds(self) -> None:
        # On Windows an os.open without O_BINARY puts the handle in text mode,
        # which rewrites "\n" as "\r\n". The stored digest is computed over
        # the canonical JSON without a carriage return, so a translated newline
        # makes check_audit_text report "line N is not in canonical form" for
        # every record. Pin the raw bytes to catch that at the write layer.
        self.append("login")
        self.append("view")

        raw = self.path.read_bytes()

        self.assertNotIn(b"\r", raw, "audit log must not contain carriage returns")
        self.assertEqual(raw.count(b"\n"), 2)
        self.assertTrue(raw.endswith(b"\n"))

    def test_written_log_verifies_as_a_chain(self) -> None:
        self.append("login")
        self.append("view")

        verification = self.log.verify()

        self.assertTrue(verification, verification.errors)
        self.assertEqual(verification.errors, [])

    def test_read_returns_typed_events(self) -> None:
        first = self.append("login")
        second = self.append("view")
        self.assertEqual(self.log.read(), [first, second])
        self.assertEqual(self.log.events(), [first, second])
        self.assertEqual(len(self.log), 2)

    def test_concurrent_appends_remain_one_chain(self) -> None:
        def append(index: int) -> None:
            audit.AuditLog(self.path, clock=lambda: NOW).append(
                actor=ACTOR,
                tenant=TENANT,
                action=f"action-{index}",
                target=TARGET,
                result="success",
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(append, range(12)))
        events = self.log.read()
        self.assertEqual(len(events), 12)
        self.assertEqual([event.seq for event in events], list(range(1, 13)))
        self.assertTrue(self.log.verify())

    def test_event_digest_helper_matches_the_stored_digest(self) -> None:
        event = self.append()
        self.assertEqual(audit.event_digest(event), event.digest)
        self.assertEqual(
            audit.event_digest(event.to_dict(include_digest=False)),
            event.digest,
        )


class VerificationTests(AuditTestCase):
    def test_missing_file_is_not_verified(self) -> None:
        self.assertFalse(self.log.verify())
        self.assertFalse(audit.verify_audit_log(self.path))

    def test_empty_file_is_a_valid_empty_chain(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text("", encoding="utf-8")
        self.assertTrue(self.log.verify())
        self.assertEqual(self.log.read(), [])

    def test_text_and_path_helpers_agree(self) -> None:
        self.append("login")
        text = self.line_text()
        self.assertTrue(audit.check_audit_text(text))
        self.assertTrue(audit.verify_audit_log(text))
        self.assertTrue(audit.verify_audit_log(self.path))
        self.assertTrue(audit.verify_audit_log(self.log))

    def test_module_level_append_event(self) -> None:
        audit.append_event(
            self.path,
            ACTOR,
            TENANT,
            "login",
            TARGET,
            "success",
            clock=lambda: NOW,
        )
        self.assertTrue(audit.verify_audit_log(self.path))

    def test_noncanonical_json_is_detected(self) -> None:
        self.append("login")
        line = json.loads(self.line_text())
        self.path.write_text(json.dumps(line) + "\n", encoding="utf-8")
        verification = self.log.verify()
        self.assertFalse(verification)
        self.assertTrue(
            any("canonical" in error for error in verification.errors)
        )

    def test_blank_line_is_detected(self) -> None:
        self.append("login")
        self.path.write_text(self.line_text() + "\n", encoding="utf-8")
        self.assertFalse(self.log.verify())


class TamperTests(AuditTestCase):
    def test_modified_result_is_detected(self) -> None:
        self.append("login", "success")
        self.path.write_text(
            self.line_text().replace('"success"', '"failure"'),
            encoding="utf-8",
        )
        verification = self.log.verify()
        self.assertFalse(verification)
        self.assertTrue(
            any("digest" in error for error in verification.errors)
        )

    def test_modified_digest_is_detected(self) -> None:
        event = self.append("login")
        tampered = event.digest[:-1] + (
            "0" if event.digest[-1] != "0" else "1"
        )
        self.path.write_text(
            self.line_text().replace(event.digest, tampered),
            encoding="utf-8",
        )
        self.assertFalse(self.log.verify())

    def test_reordered_events_are_detected(self) -> None:
        self.append("login")
        self.append("view")
        lines = self.line_text().splitlines()
        self.write_lines([lines[1], lines[0]])
        verification = self.log.verify()
        self.assertFalse(verification)
        self.assertTrue(
            any("prev" in error or "seq" in error for error in verification.errors)
        )

    def test_deleted_middle_event_is_detected(self) -> None:
        self.append("one")
        self.append("two")
        self.append("three")
        lines = self.line_text().splitlines()
        self.write_lines([lines[0], lines[2]])
        verification = self.log.verify()
        self.assertFalse(verification)
        self.assertTrue(
            any("prev" in error or "seq" in error for error in verification.errors)
        )

    def test_forged_appended_line_is_detected(self) -> None:
        event = self.append("login")
        forged = dict(event.to_dict())
        forged["seq"] = 2
        forged["action"] = "approve"
        self.path.write_text(
            self.line_text()
            + json.dumps(forged, sort_keys=True, separators=(",", ":"))
            + "\n",
            encoding="utf-8",
        )
        self.assertFalse(self.log.verify())

    def test_duplicate_keys_are_detected(self) -> None:
        self.append("login")
        line = self.line_text().rstrip("\n")
        duplicated = line[:-1] + ',"actor":"mallory"}'
        self.path.write_text(duplicated + "\n", encoding="utf-8")
        self.assertFalse(self.log.verify())

    def test_malformed_json_is_detected(self) -> None:
        self.append("login")
        self.path.write_text(self.line_text() + "{not-json}\n", encoding="utf-8")
        self.assertFalse(self.log.verify())

    def test_append_refuses_a_tampered_log(self) -> None:
        self.append("login", "success")
        self.path.write_text(
            self.line_text().replace('"success"', '"failure"'),
            encoding="utf-8",
        )
        with self.assertRaises(audit.AuditError):
            self.append("view")
        self.assertFalse(self.log.verify())

    def test_tail_deletion_is_detected_by_the_appending_instance(self) -> None:
        self.append("login")
        self.append("view")
        lines = self.line_text().splitlines()
        self.write_lines(lines[:1])
        verification = self.log.verify()
        self.assertFalse(verification)
        self.assertTrue(
            any("head" in error for error in verification.errors)
        )

    def test_truncated_tail_is_detected_with_an_expected_head(self) -> None:
        self.append("login")
        second = self.append("view")
        verification = audit.verify_audit_log(
            self.path, expected_head=second.digest
        )
        self.assertTrue(verification)
        lines = self.line_text().splitlines()
        self.write_lines(lines[:1])
        self.assertFalse(
            audit.verify_audit_log(self.path, expected_head=second.digest)
        )


class SecretFreeTests(AuditTestCase):
    def test_forbidden_body_and_credential_fields_are_refused(self) -> None:
        for field in ("raw_body", "headers", "secret", "token", "authorization"):
            with self.subTest(field=field):
                with self.assertRaises(audit.AuditError) as caught:
                    self.log.append_event(
                        {
                            "actor": ACTOR,
                            "tenant": TENANT,
                            "action": "login",
                            "target": TARGET,
                            "result": "success",
                            field: "canary-secret-value",
                        }
                    )
                self.assertNotIn("canary-secret-value", str(caught.exception))
                self.assertFalse(self.path.exists())

    def test_unknown_fields_are_refused_by_name_only(self) -> None:
        with self.assertRaises(audit.AuditError) as caught:
            self.log.append_event(
                {
                    "actor": ACTOR,
                    "tenant": TENANT,
                    "action": "login",
                    "target": TARGET,
                    "result": "success",
                    "canary": "canary-secret-value",
                }
            )
        self.assertIn("canary", str(caught.exception))
        self.assertNotIn("canary-secret-value", str(caught.exception))

    def test_control_characters_in_metadata_are_refused(self) -> None:
        with self.assertRaises(audit.AuditError):
            self.append("login\nforged")
        with self.assertRaises(audit.AuditError):
            self.append("login\x00forged")


if __name__ == "__main__":
    unittest.main()
