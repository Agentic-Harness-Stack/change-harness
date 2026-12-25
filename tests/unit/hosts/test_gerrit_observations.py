from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from change_harness.hosts.gerrit import (
    CHANGE_ABANDONED,
    CHANGE_MERGED,
    GerritHostAdapter,
    GerritObservation,
    GerritWebhookError,
    REF_UPDATED,
)
from change_harness.hosts.gerrit_events import GerritEventStore

BASE = "a" * 40
HEAD = "b" * 40
NEW = "c" * 40
CHANGE_ID = "I" + "3" * 40
PROJECT = "team/project"


def payload(event_type: str | None = "patchset-created") -> dict[str, object]:
    body: dict[str, object] = {
        "change": {
            "id": f"{PROJECT}~main~{CHANGE_ID}",
            "number": 42,
            "project": PROJECT,
            "branch": "main",
            "owner": {"email": "author@example.test"},
        },
        "patchSet": {
            "number": 3,
            "revision": HEAD,
            "ref": "refs/changes/42/42/3",
            "parents": [BASE],
            "uploader": {"username": "author"},
        },
    }
    if event_type is not None:
        body["type"] = event_type
    return body


class ObservationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = GerritHostAdapter(expected_project=PROJECT)

    def test_patchset_observation_keeps_numeric_identity_and_ref(self) -> None:
        observation = self.adapter.observe({}, json.dumps(payload()))

        self.assertEqual(observation.kind, "patchset-created")
        self.assertEqual(observation.project, PROJECT)
        self.assertEqual(observation.change_number, 42)
        self.assertEqual(observation.change_id, CHANGE_ID)
        self.assertEqual(observation.branch, "main")
        self.assertEqual(observation.patchset, 3)
        self.assertEqual(observation.revision, HEAD)
        self.assertEqual(observation.base_sha, BASE)
        self.assertEqual(observation.ref, "refs/changes/42/42/3")
        self.assertEqual(observation.actor, "author")
        self.assertEqual(
            observation.event_key,
            f"patchset-created|{PROJECT}|42|3|{HEAD}",
        )

    def test_abandoned_and_merged_events_are_observations_not_host_events(self) -> None:
        for kind in (CHANGE_ABANDONED, CHANGE_MERGED):
            body = payload(kind)
            body["abandoner"] = {"username": "maintainer"}
            body["patchSet"] = {"number": 3, "revision": HEAD}
            observation = self.adapter.observe({}, json.dumps(body))
            self.assertEqual(observation.kind, kind)
            self.assertEqual(observation.actor, "maintainer")
            self.assertEqual(observation.change_number, 42)
            with self.assertRaises(GerritWebhookError):
                self.adapter.parse_event({}, json.dumps(body))

    def test_ref_updated_tracks_target_branch_old_and_new_revisions(self) -> None:
        body = {
            "type": REF_UPDATED,
            "project": PROJECT,
            "refUpdate": {
                "project": PROJECT,
                "refName": "refs/heads/main",
                "oldRev": BASE,
                "newRev": NEW,
            },
            "submitter": {"username": "integrator"},
        }
        observation = self.adapter.observe({}, json.dumps(body))

        self.assertEqual(observation.kind, REF_UPDATED)
        self.assertEqual(observation.branch, "main")
        self.assertEqual(observation.base_sha, BASE)
        self.assertEqual(observation.revision, NEW)
        self.assertEqual(observation.actor, "integrator")
        self.assertIn("|main|", observation.event_key)

    def test_unsupported_event_and_wrong_project_are_rejected(self) -> None:
        with self.assertRaises(GerritWebhookError):
            self.adapter.observe({}, json.dumps(payload("comment-added")))
        body = payload()
        body["change"]["project"] = "other/project"  # type: ignore[index]
        with self.assertRaises(GerritWebhookError):
            self.adapter.observe({}, json.dumps(body))


class EventStoreTests(unittest.TestCase):
    def test_duplicate_observations_are_recorded_once_and_persist(self) -> None:
        observation = GerritObservation(
            kind="patchset-created",
            project=PROJECT,
            change_number=42,
            change_id=CHANGE_ID,
            branch="main",
            patchset=3,
            revision=HEAD,
            base_sha=BASE,
            actor="author",
            raw_digest="sha256:" + "1" * 64,
            ref="refs/changes/42/42/3",
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events.sqlite"
            with GerritEventStore(path) as store:
                self.assertTrue(store.record(observation, observed_at="2026-01-01T00:00:00Z"))
                self.assertFalse(store.record(observation, observed_at="2026-01-01T00:00:01Z"))
                self.assertTrue(store.seen(observation.event_key))
            with GerritEventStore(path) as reopened:
                self.assertTrue(reopened.seen(observation.event_key))


if __name__ == "__main__":
    unittest.main()
