from __future__ import annotations

import json
import sys
import unittest

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

_ROOT = repo_root()
for _entry in (
    str(_ROOT / "src"),
    str(_ROOT / "services" / "control-plane" / "src"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from change_harness.hosts.gitlab_events import GitLabEventStore  # noqa: E402
from change_harness.hosts.host_contract import HostEvent  # noqa: E402
from control_plane.clients import Response  # noqa: E402
from control_plane.gitlab_webhook_server import (  # noqa: E402
    _enrich_merge_request_body,
)
from control_plane.settings import Settings  # noqa: E402
from control_plane.webhooks import dispatch_webhook  # noqa: E402

DIGEST = "sha256:" + "1" * 64
BASE = "a" * 40
HEAD = "b" * 40


class FakeTransport:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def request(self, method, url, headers, body, timeout):
        self.calls.append((method, url, dict(headers)))
        return Response(
            status=200,
            body=json.dumps(self.payload).encode("utf-8"),
        )


class GitLabWebhookEnrichmentTests(unittest.TestCase):
    def test_real_mr_webhook_without_diff_refs_is_enriched_from_api(self) -> None:
        body = json.dumps(
            {
                "object_kind": "merge_request",
                "project": {"id": 2, "path_with_namespace": "demo/change-harness-gitlab"},
                "object_attributes": {"iid": 1, "action": "update"},
            }
        ).encode()
        payload = {
            "diff_refs": {
                "base_sha": BASE,
                "head_sha": HEAD,
                "start_sha": BASE,
            }
        }
        transport = FakeTransport(payload)
        settings = Settings(
            gitlab_api_token="token-marker",
            gitlab_api_base="http://127.0.0.1:18081/api/v4",
        )

        enriched = _enrich_merge_request_body(
            body,
            {"X-Gitlab-Event": "Merge Request Hook"},
            settings,
            transport,
        )
        document = json.loads(enriched.decode("utf-8"))
        self.assertEqual(
            document["object_attributes"]["diff_refs"]["head_sha"], HEAD
        )
        self.assertEqual(len(transport.calls), 1)
        method, url, headers = transport.calls[0]
        self.assertEqual(method, "GET")
        self.assertEqual(
            url, "http://127.0.0.1:18081/api/v4/projects/2/merge_requests/1"
        )
        self.assertEqual(headers["PRIVATE-TOKEN"], "token-marker")
        self.assertNotIn("token-marker", enriched.decode("utf-8"))

    def test_existing_diff_refs_and_non_mr_events_are_unchanged(self) -> None:
        body = b'{"object_attributes":{"iid":1,"action":"update"},"project":{"id":2}}'
        settings = Settings(gitlab_api_token="token")
        transport = FakeTransport({})
        self.assertEqual(
            _enrich_merge_request_body(
                body, {"X-Gitlab-Event": "Push Hook"}, settings, transport
            ),
            body,
        )
        self.assertEqual(transport.calls, [])

    def test_missing_token_leaves_body_for_parser_failure(self) -> None:
        body = b'{"object_attributes":{"iid":1},"project":{"id":2}}'
        self.assertEqual(
            _enrich_merge_request_body(
                body,
                {"X-Gitlab-Event": "Merge Request Hook"},
                Settings(),
                FakeTransport({}),
            ),
            body,
        )


class GitLabIgnoredEventTests(unittest.TestCase):
    def test_close_and_merge_events_are_acknowledged_without_status(self) -> None:
        for action in ("close", "merge", "approved"):
            with self.subTest(action=action):
                payload = {
                    "object_kind": "merge_request",
                    "user": {"username": "alice"},
                    "project": {"path_with_namespace": "team/project"},
                    "object_attributes": {
                        "iid": 42,
                        "action": action,
                        "diff_refs": {"base_sha": BASE, "head_sha": HEAD},
                        "last_commit": {"id": HEAD},
                    },
                }
                settings = Settings(
                    providers=("gitlab",),
                    expected_project="team/project",
                    gitlab_webhook_token="webhook-token",
                )
                result = dispatch_webhook(
                    "gitlab",
                    {
                        "X-Gitlab-Token": "webhook-token",
                        "X-Gitlab-Event": "Merge Request Hook",
                    },
                    json.dumps(payload).encode(),
                    settings,
                )
                self.assertTrue(result["ok"])
                self.assertTrue(result["ignored"])
                self.assertIn(action, result["reason"])
                self.assertNotIn("webhook-token", json.dumps(result))

    def test_reopen_is_processed_as_status_event(self) -> None:
        payload = {
            "object_kind": "merge_request",
            "user": {"username": "alice"},
            "project": {"path_with_namespace": "team/project"},
            "object_attributes": {
                "iid": 42,
                "action": "reopen",
                "diff_refs": {"base_sha": BASE, "head_sha": HEAD},
                "last_commit": {"id": HEAD},
            },
        }
        settings = Settings(
            providers=("gitlab",),
            expected_project="team/project",
            gitlab_webhook_token="webhook-token",
        )
        result = dispatch_webhook(
            "gitlab",
            {
                "X-Gitlab-Token": "webhook-token",
                "X-Gitlab-Event": "Merge Request Hook",
            },
            json.dumps(payload).encode(),
            settings,
        )
        self.assertTrue(result["ok"])
        self.assertNotIn("ignored", result)
        self.assertEqual(result["event"]["change_id"], "42")


class GitLabEventStoreTests(unittest.TestCase):
    def test_duplicate_delivery_is_recorded_once(self) -> None:
        event = HostEvent(
            provider="gitlab",
            repo="demo/change-harness-gitlab",
            change_id="1",
            base_sha=BASE,
            head_sha=HEAD,
            actor="root",
            raw_digest=DIGEST,
        )
        with GitLabEventStore() as store:
            self.assertTrue(store.record(event, observed_at="2026-12-24T00:00:00Z"))
            self.assertFalse(store.record(event, observed_at="2026-12-24T00:00:01Z"))


if __name__ == "__main__":
    unittest.main()
