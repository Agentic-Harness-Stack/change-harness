from __future__ import annotations

import unittest

from change_harness.local_ui.installation_lookup import (
    InstallationLookupError,
    ascii_id_int,
    find_installation,
    inspect_installation,
)


class AsciiIdIntTests(unittest.TestCase):
    def test_accepts_ascii_decimal_and_nonnegative_int(self) -> None:
        self.assertEqual(ascii_id_int("123"), 123)
        self.assertEqual(ascii_id_int("0"), 0)
        self.assertEqual(ascii_id_int(456), 456)
        self.assertEqual(ascii_id_int(" 789 "), 789)

    def test_refuses_non_ascii_digits_without_raising(self) -> None:
        for value in ("²", "③", "Ⅷ", "１", "١٢", "1_000"):
            with self.subTest(value=value):
                self.assertIsNone(ascii_id_int(value))

    def test_refuses_invalid_shapes_and_oversized_strings(self) -> None:
        for value in (None, True, False, -5, "", "-5", 1.5, "9" * 5000):
            with self.subTest(value=repr(value)[:20]):
                self.assertIsNone(ascii_id_int(value))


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

    def test_refuses_non_ascii_app_id_without_network_or_crash(self) -> None:
        def http(*args, **kwargs):
            self.fail("non-ASCII app id must be refused before any HTTP call")

        with self.assertRaises(InstallationLookupError) as caught:
            find_installation("²", "unused", "o/r", http=http, jwt="jwt")
        self.assertEqual(caught.exception.code, "ui.identity.invalid_app_id")

    def test_oversized_app_id_is_refused_without_crash(self) -> None:
        def http(*args, **kwargs):
            self.fail("oversized app id must be refused before any HTTP call")

        with self.assertRaises(InstallationLookupError) as caught:
            find_installation("9" * 5000, "unused", "o/r", http=http, jwt="jwt")
        self.assertEqual(caught.exception.code, "ui.identity.invalid_app_id")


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

    def test_refuses_non_ascii_installation_id_without_crash(self) -> None:
        def http(*args, **kwargs):
            self.fail("non-ASCII installation id must be refused before any HTTP call")

        with self.assertRaises(InstallationLookupError) as caught:
            inspect_installation("123", "unused", "²", http=http, jwt="jwt")
        self.assertEqual(caught.exception.code, "ui.identity.invalid_installation")


if __name__ == "__main__":
    unittest.main()
