from __future__ import annotations

import json
import unittest

from change_harness.gerrit_stream import GerritStreamParser
from change_harness.hosts.gerrit import GerritHostAdapter
from change_harness.hosts.gerrit_events import GerritEventStore

PROJECT = "team/project"
BASE = "a" * 40
HEAD = "b" * 40
CHANGE_ID = "I" + "1" * 40


def patchset_line(event_type: str = "patchset-created") -> str:
    return json.dumps(
        {
            "type": event_type,
            "change": {
                "id": f"{PROJECT}~main~{CHANGE_ID}",
                "number": 42,
                "project": PROJECT,
                "branch": "main",
                "owner": {"username": "author"},
            },
            "patchSet": {
                "number": 2,
                "revision": HEAD,
                "ref": "refs/changes/42/42/2",
                "parents": [BASE],
                "uploader": {"username": "author"},
            },
        }
    )


class GerritStreamTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = GerritEventStore(":memory:")
        self.parser = GerritStreamParser(
            GerritHostAdapter(expected_project=PROJECT), self.store
        )

    def tearDown(self) -> None:
        self.store.close()

    def test_valid_line_records_observation_and_duplicate_is_detected(self) -> None:
        line = patchset_line()
        first = self.parser.feed_line(line)
        second = self.parser.feed_line(line.encode("utf-8"))
        blank = self.parser.feed_line(b"\n")

        self.assertEqual(first.status, "observation")
        self.assertIsNotNone(first.observation)
        self.assertEqual(first.observation.patchset, 2)
        self.assertEqual(second.status, "duplicate")
        self.assertEqual(blank.status, "ignored")

    def test_unsupported_event_is_ignored_without_aborting(self) -> None:
        result = self.parser.feed_line(patchset_line("comment-added"))
        self.assertEqual(result.status, "ignored")
        self.assertIn("comment-added", result.detail)
        self.assertIsNone(result.observation)

    def test_malformed_or_oversized_line_is_error_without_payload_echo(self) -> None:
        secret = "super-secret-marker"
        malformed = self.parser.feed_line('{"type":"patchset-created","secret":"x"}')
        broken = self.parser.feed_line(
            json.dumps({"type": "patchset-created", "change": {"project": secret}})
        )
        tiny = GerritStreamParser(
            GerritHostAdapter(expected_project=PROJECT),
            self.store,
            max_line_bytes=10,
        )
        oversized = tiny.feed_line("x" * 11)

        self.assertEqual(malformed.status, "error")
        self.assertEqual(broken.status, "error")
        self.assertNotIn(secret, broken.detail)
        self.assertNotIn(secret, json.dumps(malformed.to_dict()))
        self.assertEqual(oversized.status, "error")

    def test_ref_updated_and_feed_lines(self) -> None:
        ref_line = json.dumps(
            {
                "type": "ref-updated",
                "project": PROJECT,
                "refUpdate": {
                    "project": PROJECT,
                    "refName": "refs/heads/main",
                    "oldRev": BASE,
                    "newRev": HEAD,
                },
            }
        )
        results = self.parser.feed_lines([patchset_line(), ref_line])
        self.assertEqual([result.status for result in results], ["observation", "observation"])
        self.assertEqual(results[1].observation.branch, "main")

    def test_rejects_bad_constructor_arguments(self) -> None:
        with self.assertRaises(TypeError):
            GerritStreamParser(object(), self.store)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            GerritStreamParser(
                GerritHostAdapter(expected_project=PROJECT),
                self.store,
                max_line_bytes=0,
            )


if __name__ == "__main__":
    unittest.main()
