"""Identity ids in the local UI must fail closed on non-ASCII digits.

Regression coverage for the #1191 onboarding surface where ``isdigit()``
accepted non-ASCII decimal digits that ``int()`` then rejected (crash) or
coerced (wrong id). Every site must refuse malformed input as a structured
error, never raise ``ValueError`` from ``int()`` and never bind a coerced id.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from change_harness.local_ui.api import (
    AppRegistrationError,
    _app_registration_values,
    _placeholder,
    record_provisioned_app_metadata,
)
from change_harness.local_ui.identity_provisioner import LocalIdentityService

NON_DECIMAL_DIGITS = ("²", "③", "Ⅷ", "１", "١٢", "1_000")


class PlaceholderIdTests(unittest.TestCase):
    def test_api_placeholder_refuses_non_ascii_digits(self) -> None:
        for field in ("app_id", "installation_id"):
            for value in NON_DECIMAL_DIGITS:
                with self.subTest(field=field, value=value):
                    self.assertTrue(_placeholder(value, field))

    def test_provisioner_placeholder_refuses_non_ascii_digits(self) -> None:
        for field in ("app_id", "installation_id"):
            for value in NON_DECIMAL_DIGITS:
                with self.subTest(field=field, value=value):
                    self.assertTrue(
                        LocalIdentityService._placeholder_app_field(value, field)
                    )

    def test_placeholders_keep_valid_behaviour(self) -> None:
        self.assertFalse(_placeholder("123", "app_id"))
        self.assertFalse(_placeholder(456, "installation_id"))
        self.assertTrue(_placeholder("0", "app_id"))
        self.assertTrue(
            LocalIdentityService._placeholder_app_field("123", "app_id") is False
        )


class AppRegistrationIdTests(unittest.TestCase):
    def test_registration_values_refuse_non_ascii_digits(self) -> None:
        for value in NON_DECIMAL_DIGITS:
            with self.subTest(value=value):
                with self.assertRaises(AppRegistrationError):
                    _app_registration_values(
                        {
                            "role": "adjudicator",
                            "slug": "s",
                            "app_id": value,
                            "installation_id": "1",
                        }
                    )

    def test_registration_values_accept_ascii_digits(self) -> None:
        values = _app_registration_values(
            {
                "role": "adjudicator",
                "slug": "s",
                "app_id": "123",
                "installation_id": "456",
            }
        )
        self.assertEqual(values["app_id"], 123)
        self.assertEqual(values["installation_id"], 456)

    def test_provisioned_metadata_refuses_non_ascii_digits(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "root").mkdir()
            (root / "root" / "apps.yaml").write_text(
                "schema: change-harness/apps/v0.1\napps: []\n", encoding="utf-8"
            )
            for value in NON_DECIMAL_DIGITS:
                with self.subTest(value=value):
                    with self.assertRaises(AppRegistrationError):
                        record_provisioned_app_metadata(
                            root,
                            role="adjudicator",
                            slug="s",
                            app_id=value,
                            installation_id="1",
                        )

    def test_provisioned_metadata_accepts_ascii_digits(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "root").mkdir()
            (root / "root" / "apps.yaml").write_text(
                "schema: change-harness/apps/v0.1\napps: []\n", encoding="utf-8"
            )
            self.assertTrue(
                record_provisioned_app_metadata(
                    root,
                    role="adjudicator",
                    slug="s",
                    app_id="123",
                    installation_id="456",
                )
            )


if __name__ == "__main__":
    unittest.main()
