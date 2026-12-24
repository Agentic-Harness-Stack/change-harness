from __future__ import annotations

import unittest
from typing import Any

from change_harness.hosts.gerrit_events import GerritEventStore
from change_harness.hosts.gerrit_forge import GerritForge
from change_harness.hosts.gerrit_poller import GerritReconciler

BASE = "a" * 40
HEAD = "b" * 40
NEW = "c" * 40
OTHER = "d" * 40
PROJECT = "team/project"
ORIGIN = "https://gerrit.example.test"
API = f"{ORIGIN}/a"
CHANGE = 42
QUERY = (
    f"{API}/changes/?q=project%3Ateam%2Fproject+status%3Aopen&n=100"
    "&o=CURRENT_REVISION&o=CURRENT_COMMIT&o=LABELS"
    "&o=SUBMIT_REQUIREMENTS&o=DETAILED_ACCOUNTS"
)
CHANGE_URL = (
    f"{API}/changes/{CHANGE}?o=CURRENT_REVISION&o=CURRENT_COMMIT&o=LABELS"
    "&o=SUBMIT_REQUIREMENTS&o=DETAILED_ACCOUNTS"
)
BRANCH_URL = f"{API}/projects/team%2Fproject/branches/main"


def payload(head: str = HEAD, base: str = BASE) -> dict[str, Any]:
    return {
        "number": CHANGE,
        "project": PROJECT,
        "branch": "main",
        "status": "NEW",
        "subject": "fixture",
        "change_id": "I" + "1" * 40,
        "current_revision": head,
        "revisions": {
            head: {
                "_number": 2,
                "ref": "refs/changes/42/42/2",
                "commit": {"parents": [{"commit": base}]},
            }
        },
        "labels": {"Verified": {"value": 0}},
        "submit_requirements": [{"name": "Verified"}],
    }


class FakeTransport:
    def __init__(self, state: dict[str, Any]) -> None:
        self.state = state
        self.calls: list[str] = []

    def get_json(self, url: str, username: str | None, http_password: str | None) -> Any:
        self.calls.append(url)
        if url == QUERY:
            return [payload(**self.state["listed"])]
        if url == CHANGE_URL:
            return payload(**self.state["fresh"])
        if url == BRANCH_URL:
            return {"revision": self.state["branch_head"]}
        raise AssertionError(f"unexpected URL {url}")


class ReconcilerTests(unittest.TestCase):
    def test_poll_rejects_stale_query_and_dedupes(self) -> None:
        state: dict[str, Any] = {
            "listed": {"head": HEAD},
            "fresh": {"head": HEAD},
            "branch_head": HEAD,
        }
        transport = FakeTransport(state)
        forge = GerritForge(transport, PROJECT, ORIGIN)
        with GerritEventStore() as store:
            reconciler = GerritReconciler(forge, store)
            first = reconciler.poll_open_changes()
            second = reconciler.poll_open_changes()
            state["listed"] = {"head": HEAD}
            state["fresh"] = {"head": NEW}
            advanced = reconciler.poll_open_changes()

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].change_number, CHANGE)
        self.assertEqual(first[0].revision, HEAD)
        self.assertEqual(second, ())
        self.assertEqual(len(advanced), 1)
        self.assertEqual(advanced[0].revision, NEW)
        self.assertNotEqual(first[0].event_key, advanced[0].event_key)

    def test_branch_head_movement_emits_ref_updated_once(self) -> None:
        state: dict[str, Any] = {
            "listed": {"head": HEAD},
            "fresh": {"head": HEAD},
            "branch_head": HEAD,
        }
        transport = FakeTransport(state)
        forge = GerritForge(transport, PROJECT, ORIGIN)
        with GerritEventStore() as store:
            reconciler = GerritReconciler(forge, store)
            first = reconciler.poll_target_branches(("main",))
            second = reconciler.poll_target_branches(("main",))
            state["branch_head"] = NEW
            advanced = reconciler.poll_target_branches(("main",))

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].revision, HEAD)
        self.assertIsNone(first[0].base_sha)
        self.assertEqual(second, ())
        self.assertEqual(len(advanced), 1)
        self.assertEqual(advanced[0].base_sha, HEAD)
        self.assertEqual(advanced[0].revision, NEW)
        self.assertEqual(advanced[0].branch, "main")

    def test_rejects_invalid_arguments(self) -> None:
        state: dict[str, Any] = {
            "listed": {"head": HEAD},
            "fresh": {"head": HEAD},
            "branch_head": HEAD,
        }
        forge = GerritForge(FakeTransport(state), PROJECT, ORIGIN)
        with GerritEventStore() as store:
            reconciler = GerritReconciler(forge, store)
            with self.assertRaises(ValueError):
                reconciler.poll_target_branches("main")  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                reconciler.poll_target_branches(("",))
            with self.assertRaises(ValueError):
                reconciler.poll_open_changes(limit=0)
        with self.assertRaises(TypeError):
            GerritReconciler(forge, object())  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
