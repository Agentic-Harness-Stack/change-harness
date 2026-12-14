from __future__ import annotations

import re
import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
LOCAL = REPO / "src/change_harness/local_ui/assets/styles.css"
REMOTE = REPO / "services/control-plane/src/control_plane/remote_ui/assets.py"

SHARED = (
    "surface",
    "text",
    "accent",
    "accent-strong",
    "accent-soft",
    "accent-ink",
    "ok",
    "warn",
    "danger",
    "border",
    "border-strong",
    "info",
    "radius",
    "radius-sm",
)


def _first_root(text: str) -> dict[str, str]:
    match = re.search(r":root\s*\{(.*?)\}", text, re.S)
    if match is None:
        raise AssertionError("stylesheet has no :root block")
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", match.group(1)))


class DesignTokenContractTests(unittest.TestCase):
    def test_shared_semantic_tokens_match_across_console_surfaces(self) -> None:
        local = _first_root(LOCAL.read_text(encoding="utf-8"))
        remote = _first_root(REMOTE.read_text(encoding="utf-8"))

        for name in SHARED:
            with self.subTest(token=name):
                self.assertIn(name, local)
                self.assertIn(name, remote)
                self.assertEqual(local[name].strip(), remote[name].strip())

    def test_faint_text_uses_the_aa_token(self) -> None:
        local = _first_root(LOCAL.read_text(encoding="utf-8"))
        remote = _first_root(REMOTE.read_text(encoding="utf-8"))

        # The local `--faint` is a decorative/legacy alias; text uses faint-ink.
        self.assertEqual(local["faint-ink"].strip(), remote["faint"].strip())
        self.assertNotEqual(local["faint"].strip(), local["faint-ink"].strip())

    def test_both_surfaces_define_dark_mode(self) -> None:
        local = LOCAL.read_text(encoding="utf-8")
        remote = REMOTE.read_text(encoding="utf-8")

        self.assertIn('[data-theme="dark"]', local)
        self.assertIn("prefers-color-scheme: dark", remote)


if __name__ == "__main__":
    unittest.main()
