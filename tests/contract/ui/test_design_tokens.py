from __future__ import annotations

import re
import unittest
from pathlib import Path

from tests.paths import repo_root

REPO = repo_root()
LOCAL = REPO / "src/change_harness/local_ui/assets/styles.css"
REMOTE = REPO / "services/control-plane/src/control_plane/remote_ui/assets.py"

SHARED = (
    "bg",
    "surface",
    "surface-2",
    "surface-3",
    "text",
    "muted",
    "accent",
    "accent-strong",
    "accent-soft",
    "accent-ink",
    "ok",
    "ok-soft",
    "warn",
    "warn-soft",
    "danger",
    "danger-soft",
    "border",
    "border-strong",
    "info",
    "info-soft",
    "radius",
    "radius-sm",
)


def _root_block(text: str) -> dict[str, str]:
    match = re.search(r":root\s*\{(.*?)\}", text, re.S)
    if match is None:
        raise AssertionError("stylesheet has no :root block")
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", match.group(1)))


def _local_dark(text: str) -> dict[str, str]:
    match = re.search(r'\[data-theme="dark"\]\s*\{(.*?)\}', text, re.S)
    if match is None:
        raise AssertionError("local stylesheet has no dark theme block")
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", match.group(1)))


def _remote_dark(text: str) -> dict[str, str]:
    matches = re.findall(r":root\s*\{(.*?)\}", text, re.S)
    if len(matches) < 2:
        raise AssertionError("remote stylesheet has no dark theme :root block")
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", matches[1]))


class DesignTokenContractTests(unittest.TestCase):
    def test_shared_semantic_tokens_match_across_console_surfaces(self) -> None:
        local_text = LOCAL.read_text(encoding="utf-8")
        remote_text = REMOTE.read_text(encoding="utf-8")
        cases = (
            ("light", _root_block(local_text), _root_block(remote_text)),
            ("dark", _local_dark(local_text), _remote_dark(remote_text)),
        )
        for mode, local, remote in cases:
            tokens = SHARED if mode == "light" else tuple(
                name for name in SHARED if name not in ("radius", "radius-sm")
            )
            for name in tokens:
                with self.subTest(mode=mode, token=name):
                    self.assertIn(name, local)
                    self.assertIn(name, remote)
                    self.assertEqual(local[name].strip(), remote[name].strip())

    def test_faint_text_uses_the_aa_token(self) -> None:
        local = _root_block(LOCAL.read_text(encoding="utf-8"))
        remote = _root_block(REMOTE.read_text(encoding="utf-8"))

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
