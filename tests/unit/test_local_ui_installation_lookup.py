from __future__ import annotations

import unittest

from change_harness.local_ui.installation_lookup import (
    InstallationLookupError,
    find_installation,
    inspect_installation,
)


class InstallationLookupTests(unittest.TestCase):
    def test_finds_installation_with_repository_access(self) -> None:
        calls: list[tuple[str, str]] = []

        def http(method, url, headers, body):
            calls.append((method, url))
            if url.endswith("/app/installations?per_page=100"):
                return 200, [{"id": 193910755, "app_id": 123}]
            if url.endswith("/access_tokens"):
                return 201, {"token": "installation-token"}
            if url.endswith("/installation/repositories?per_page=100"):
                return 200, {"repositories": [{"full_name": "ralf003/PPTForge"}]}
            return 404, {}

        result = find_installation("123", "unused", "ralf003/PPTForge", http=http, jwt="jwt")
        self.assertEqual(result, "193910755")
        self.assertEqual([call[0] for call in calls], ["GET", "POST", "GET"])

    def test_ignores_other_apps_and_missing_repository(self) -> None:
        def http(method, url, headers, body):
            if url.endswith("/app/installations?per_page=100"):
                return 200, [{"id": 5, "app_id": 999}]
            return 500, {}

        with self.assertRaises(InstallationLookupError) as caught:
            find_installation("123", "unused", "ralf003/PPTForge", http=http, jwt="jwt")
        self.assertEqual(caught.exception.code, "ui.identity.installation_not_found")


class InstallationInspectionTests(unittest.TestCase):
    def test_reads_permissions_repository_selection_and_repositories(self) -> None:
        def http(method, url, headers, body):
            if url.endswith("/app/installations/193910755"):
                return 200, {
                    "id": 193910755,
                    "app_id": 123,
                    "permissions": {"checks": "write", "contents": "read"},
                    "repository_selection": "selected",
                }
            if url.endswith("/access_tokens"):
                return 201, {"token": "installation-token", "expires_at": "2026-12-18T08:00:00Z"}
            if url.endswith("/installation/repositories?per_page=100"):
                return 200, {"repositories": [{"full_name": "ralf003/PPTForge"}]}
            return 404, {}

        access = inspect_installation("123", "unused", "193910755", http=http, jwt="jwt")
        self.assertEqual(dict(access.permissions), {"checks": "write", "contents": "read"})
        self.assertEqual(access.repository_selection, "selected")
        self.assertEqual(access.repositories, ("ralf003/PPTForge",))
        self.assertEqual(access.expires_at, "2026-12-18T08:00:00Z")

    def test_rejects_mismatched_app_or_missing_permissions(self) -> None:
        def other_app(method, url, headers, body):
            return 200, {"id": 1, "app_id": 999, "permissions": {}}

        with self.assertRaises(InstallationLookupError) as caught:
            inspect_installation("123", "unused", "1", http=other_app, jwt="jwt")
        self.assertEqual(caught.exception.code, "ui.identity.inspect_failed")

        def no_permissions(method, url, headers, body):
            return 200, {"id": 1, "app_id": 123}

        with self.assertRaises(InstallationLookupError):
            inspect_installation("123", "unused", "1", http=no_permissions, jwt="jwt")


if __name__ == "__main__":
    unittest.main()
