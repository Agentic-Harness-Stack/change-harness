"""Characterization tests for the ruleset-list loading helper.

Part of #321 (one hotspot per PR, fourth extraction): ``_plan_rulesets``
delegated its 26-line list fetch + fail-closed validation to
``_load_ruleset_entries``. These tests pin the helper CURRENT behaviour
independently of the planner: the exact HTTP request shape, the 404
fallback warning, the non-200 error, and the two payload-shape refusals.

All fixtures are local to this file (in-memory transport, no network, no
writes). The suite is discovered by ``unittest discover -s tests``.
"""

from __future__ import annotations

import unittest

from change_harness.github_settings import (
    DEFAULT_API_BASE,
    GitHubSettingsClient,
    GitHubSettingsError,
    HttpResponse,
    SettingsConfig,
)

TOKEN = "test-token-value"
REPO = "owner/repo"
_UNSET = object()
REPO_URL = f"{DEFAULT_API_BASE}/repos/{REPO}"
RULESETS_URL = f"{REPO_URL}/rulesets?per_page=100"


class ListTransport:
    """Minimal transport that only answers the rulesets-list endpoint."""

    def __init__(self, status: int = 200, payload: object = _UNSET) -> None:
        self.status = status
        self.payload = [] if payload is _UNSET else payload
        self.calls: list[tuple[str, str, str | None, object]] = []

    def request(
        self, method: str, url: str, token: str | None, payload: object = None
    ) -> HttpResponse:
        self.calls.append((method, url, token, payload))
        return HttpResponse(self.status, self.payload)


def client(fake: ListTransport) -> GitHubSettingsClient:
    return GitHubSettingsClient(fake, SettingsConfig(repository=REPO), TOKEN)


class LoadRulesetEntriesCharacterizationTests(unittest.TestCase):
    def call(self, fake: ListTransport, warnings: list[str] | None = None):
        warnings = [] if warnings is None else warnings
        result = client(fake)._load_ruleset_entries(warnings)
        return result, warnings

    def test_request_shape_is_a_single_authenticated_get(self) -> None:
        fake = ListTransport(200, [])
        self.call(fake)
        self.assertEqual(
            fake.calls, [("GET", RULESETS_URL, TOKEN, None)]
        )

    def test_empty_list_returns_no_entries_and_available(self) -> None:
        (entries, available), warnings = self.call(ListTransport(200, []))
        self.assertEqual(entries, [])
        self.assertTrue(available)
        self.assertEqual(warnings, [])

    def test_entries_are_returned_in_order_and_verbatim(self) -> None:
        payload = [
            {"id": 3, "name": "third", "target": "branch"},
            {"id": 1, "name": "first", "target": "tag"},
        ]
        (entries, available), warnings = self.call(ListTransport(200, payload))
        self.assertEqual(entries, payload)
        self.assertTrue(available)
        self.assertEqual(warnings, [])

    def test_404_appends_exact_warning_and_reports_unavailable(self) -> None:
        (entries, available), warnings = self.call(ListTransport(404, {"message": "Not Found"}))
        self.assertEqual(entries, [])
        self.assertFalse(available)
        self.assertEqual(
            warnings,
            [
                "repository rulesets are not available (HTTP 404); checking classic branch "
                "protection only"
            ],
        )

    def test_404_warning_is_appended_in_place(self) -> None:
        existing = ["earlier"]
        self.call(ListTransport(404, {}), existing)
        self.assertEqual(len(existing), 2)
        self.assertEqual(existing[0], "earlier")

    def test_non_200_raises_with_permission_hint(self) -> None:
        for status in (401, 403, 500):
            with self.subTest(status=status):
                fake = ListTransport(status, {"message": "boom"})
                with self.assertRaises(GitHubSettingsError) as ctx:
                    self.call(fake)
                message = str(ctx.exception)
                self.assertIn(f"HTTP {status}", message)
                self.assertIn(RULESETS_URL, message)
                if status != 401:
                    self.assertIn("Administration: read", message)

    def test_non_array_payload_is_refused(self) -> None:
        for payload in ({"total_count": 0}, "nope", 7, None):
            with self.subTest(payload=payload):
                fake = ListTransport(200, payload)
                with self.assertRaisesRegex(
                    GitHubSettingsError, "ruleset list response is not a JSON array"
                ):
                    self.call(fake)

    def test_non_mapping_entry_is_refused(self) -> None:
        for bad in (7, "x", None, []):
            with self.subTest(bad=bad):
                fake = ListTransport(200, [{"id": 1}, bad])
                with self.assertRaisesRegex(
                    GitHubSettingsError, "ruleset list entry is malformed"
                ):
                    self.call(fake)

    def test_mapping_entry_is_accepted(self) -> None:
        entry = {"id": 1, "name": "x"}
        (entries, available), _ = self.call(ListTransport(200, [entry]))
        self.assertEqual(entries, [entry])
        self.assertTrue(available)


if __name__ == "__main__":
    unittest.main()
