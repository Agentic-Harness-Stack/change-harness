"""Characterization tests for the environment branch-policy loading helper.

Part of #321 (one hotspot per PR, fifth extraction): ``_plan_environment``
delegated its 21-line list fetch + fail-closed validation to
``_load_environment_branch_policies``. These tests pin the helper CURRENT
behaviour independently of the planner: the exact HTTP request shape, the
permission hint on non-200, and the three payload-shape refusals. The planner's
own branch/dedup/blockers semantics are already covered by the pre-existing
``test_github_settings.py`` and ``test_github_settings_characterization.py``.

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
REPO_URL = f"{DEFAULT_API_BASE}/repos/{REPO}"
POL_URL = f"{REPO_URL}/environments/admission/deployment-branch-policies"


class PolicyTransport:
    """Minimal transport that only answers the deployment-branch-policies endpoint."""

    def __init__(self, status: int = 200, payload: object = None) -> None:
        self.status = status
        self.payload = payload
        self.calls: list[tuple[str, str, str | None, object]] = []

    def request(
        self, method: str, url: str, token: str | None, payload: object = None
    ) -> HttpResponse:
        self.calls.append((method, url, token, payload))
        return HttpResponse(self.status, self.payload)


def client(fake: PolicyTransport) -> GitHubSettingsClient:
    return GitHubSettingsClient(fake, SettingsConfig(repository=REPO), TOKEN)


class LoadEnvironmentBranchPoliciesCharacterizationTests(unittest.TestCase):
    def call(self, fake: PolicyTransport):
        return client(fake)._load_environment_branch_policies(POL_URL)

    def test_request_shape_is_a_single_authenticated_get(self) -> None:
        fake = PolicyTransport(200, {"branch_policies": []})
        self.call(fake)
        self.assertEqual(fake.calls, [("GET", POL_URL, TOKEN, None)])

    def test_empty_list_returns_no_entries(self) -> None:
        entries = self.call(PolicyTransport(200, {"branch_policies": []}))
        self.assertEqual(entries, [])

    def test_entries_are_returned_as_name_type_pairs_in_order(self) -> None:
        payload = {"branch_policies": [
            {"name": "main", "type": "branch"},
            {"name": "release", "type": "tag"},
        ]}
        entries = self.call(PolicyTransport(200, payload))
        self.assertEqual(entries, [("main", "branch"), ("release", "tag")])

    def test_extra_item_keys_are_ignored(self) -> None:
        payload = {"branch_policies": [
            {"name": "main", "type": "branch", "extra": 42},
        ]}
        entries = self.call(PolicyTransport(200, payload))
        self.assertEqual(entries, [("main", "branch")])

    def test_non_200_raises_with_permission_hint(self) -> None:
        for status in (401, 403, 500):
            with self.subTest(status=status):
                fake = PolicyTransport(status, {"message": "boom"})
                with self.assertRaises(GitHubSettingsError) as ctx:
                    self.call(fake)
                message = str(ctx.exception)
                self.assertIn(f"HTTP {status}", message)
                self.assertIn(POL_URL, message)
                if status != 401:
                    self.assertIn("Environments: read", message)

    def test_non_object_payload_is_refused(self) -> None:
        for payload in (["x"], "nope", 7, None):
            with self.subTest(payload=payload):
                fake = PolicyTransport(200, payload)
                with self.assertRaisesRegex(
                    GitHubSettingsError,
                    "deployment branch policy response is not a JSON object",
                ):
                    self.call(fake)

    def test_missing_branch_policies_is_refused(self) -> None:
        for payload in ({"other": 1}, {}):
            with self.subTest(payload=payload):
                fake = PolicyTransport(200, payload)
                with self.assertRaisesRegex(
                    GitHubSettingsError,
                    "deployment branch policy response is missing branch_policies",
                ):
                    self.call(fake)

    def test_branch_policies_not_list_is_refused(self) -> None:
        for value in ("x", 7, {"name": "main"}):
            with self.subTest(value=value):
                fake = PolicyTransport(200, {"branch_policies": value})
                with self.assertRaisesRegex(
                    GitHubSettingsError,
                    "deployment branch policy response is missing branch_policies",
                ):
                    self.call(fake)

    def test_malformed_entry_is_refused(self) -> None:
        for bad in (7, "x", None, []):
            with self.subTest(bad=bad):
                fake = PolicyTransport(200, {"branch_policies": [bad]})
                with self.assertRaisesRegex(
                    GitHubSettingsError, "deployment branch policy entry is malformed"
                ):
                    self.call(fake)

    def test_entry_name_not_str_is_refused(self) -> None:
        for name in (7, None, True):
            with self.subTest(name=name):
                fake = PolicyTransport(
                    200, {"branch_policies": [{"name": name, "type": "branch"}]}
                )
                with self.assertRaisesRegex(
                    GitHubSettingsError, "deployment branch policy entry is malformed"
                ):
                    self.call(fake)

    def test_entry_type_missing_or_not_str_is_refused(self) -> None:
        for entry in ({"name": "main"}, {"name": "main", "type": 7},
                      {"name": "main", "type": None}):
            with self.subTest(entry=entry):
                fake = PolicyTransport(200, {"branch_policies": [entry]})
                with self.assertRaisesRegex(
                    GitHubSettingsError,
                    "deployment branch policy entry is missing a type",
                ):
                    self.call(fake)


if __name__ == "__main__":
    unittest.main()
