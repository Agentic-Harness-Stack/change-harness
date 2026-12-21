from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from change_harness.local_ui.ci_binding import _parse_apps, _positive_int


class LocalUiCiBindingDigitTests(unittest.TestCase):
    def test_positive_int_rejects_non_ascii_digit_strings(self) -> None:
        for value in ("١٢٣", "１５３６８", "१२३", "²", "③", "Ⅷ", "9" * 5000):
            with self.subTest(value=value[:8]):
                self.assertIsNone(_positive_int(value))
        self.assertEqual(_positive_int("15368"), 15368)
        self.assertEqual(_positive_int(" 42 "), 42)
        self.assertIsNone(_positive_int(0))
        self.assertIsNone(_positive_int(-1))

    def test_parse_apps_never_crashes_or_coerces_non_ascii_ids(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "apps.yaml"
            path.write_text(
                "apps:\n"
                "  - slug: adjudicator\n"
                "    app_id: ١٢٣\n"
                "    installation_id: １５３６８\n"
                "    role: adjudicator\n",
                encoding="utf-8",
            )
            apps = _parse_apps(path)
            self.assertEqual(len(apps), 1)
            self.assertEqual(apps[0]["app_id"], "١٢٣")
            self.assertEqual(apps[0]["installation_id"], "１５３６８")
            self.assertIsNone(_positive_int(apps[0]["app_id"]))

            path.write_text(
                "apps:\n"
                "  - slug: adjudicator\n"
                "    app_id: ²\n"
                "    installation_id: 9" + "9" * 4999 + "\n"
                "    role: adjudicator\n",
                encoding="utf-8",
            )
            apps = _parse_apps(path)
            self.assertEqual(apps[0]["app_id"], "²")
            self.assertEqual(apps[0]["installation_id"], "9" * 5000)

            path.write_text(
                "apps:\n"
                "  - slug: adjudicator\n"
                "    app_id: 111\n"
                "    installation_id: 222\n"
                "    role: adjudicator\n",
                encoding="utf-8",
            )
            apps = _parse_apps(path)
            self.assertEqual(apps[0]["app_id"], 111)
            self.assertEqual(apps[0]["installation_id"], 222)


if __name__ == "__main__":
    unittest.main()
