"""``apps.yaml`` ids must not be coerced from non-ASCII digits.

``str.isdigit()`` accepts '²', '１', '١٢' but ``int()`` either raises ('²')
or coerces to a different number ('１' -> 1). ``_apps`` parses operator-provided
identity data, so a malformed id must survive as a non-int value for downstream
validation to refuse, rather than crashing the parser or binding to a wrong id.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from change_harness.cli import protection

NON_ASCII_DIGITS = ("²", "③", "１", "١٢")


class AppsIdParsingTests(unittest.TestCase):
    def read_apps(self, body: str) -> list[dict[str, object]]:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "root").mkdir()
            (root / "root" / "apps.yaml").write_text(body, encoding="utf-8")
            return protection._apps(root)

    def test_ascii_ids_are_still_parsed_as_ints(self) -> None:
        apps = self.read_apps(
            "- slug: good\n  app_id: 123\n  installation_id: 456\n"
        )
        self.assertEqual(apps, [{"slug": "good", "app_id": 123, "installation_id": 456}])

    def test_non_ascii_digit_ids_are_not_coerced_or_crashed(self) -> None:
        for bad in NON_ASCII_DIGITS:
            with self.subTest(bad=bad):
                apps = self.read_apps(
                    f"- slug: bad\n  app_id: {bad}\n  installation_id: {bad}\n"
                )
                self.assertEqual(
                    apps, [{"slug": "bad", "app_id": bad, "installation_id": bad}]
                )
                self.assertIsInstance(apps[0]["app_id"], str)
                self.assertIsInstance(apps[0]["installation_id"], str)


if __name__ == "__main__":
    unittest.main()
