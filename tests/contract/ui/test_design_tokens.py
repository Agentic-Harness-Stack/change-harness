from __future__ import annotations

import re
import sys
import unittest

from tests.paths import repo_root

REPO = repo_root()
LOCAL = REPO / "src/change_harness/local_ui/assets/styles.css"
INDEX = REPO / "src/change_harness/local_ui/assets/index.html"
SERVER = REPO / "src/change_harness/local_ui/server.py"

for _path in (REPO / "src", REPO / "services/control-plane/src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from change_harness.local_ui.ui_tokens import render_tokens_css  # noqa: E402
from control_plane.remote_ui import assets as remote_assets  # noqa: E402


def _block(text: str, selector: str) -> dict[str, str]:
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\}", text, re.S)
    if match is None:
        raise AssertionError(f"stylesheet has no {selector} block")
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", match.group(1)))


class DesignTokenSourceTests(unittest.TestCase):
    def test_local_and_remote_styles_render_from_the_same_token_source(self) -> None:
        tokens = render_tokens_css()
        local_css = LOCAL.read_text(encoding="utf-8")
        index_html = INDEX.read_text(encoding="utf-8")
        server_source = SERVER.read_text(encoding="utf-8")

        self.assertTrue(remote_assets.STYLESHEET.startswith(tokens))
        self.assertNotIn("--bg:", local_css)
        self.assertNotIn("--accent:", local_css)
        self.assertIn('href="/assets/tokens.css?v=1"', index_html)
        self.assertLess(index_html.index("/assets/tokens.css"), index_html.index("/assets/styles.css"))
        self.assertIn('path == "/assets/tokens.css"', server_source)
        self.assertIn("render_tokens_css()", server_source)

    def test_generated_tokens_cover_shared_light_and_dark_semantics(self) -> None:
        tokens = render_tokens_css()
        light = _block(tokens, ":root")
        dark = _block(tokens, '[data-theme="dark"]')
        for mode, values in (("light", light), ("dark", dark)):
            for name in (
                "bg",
                "surface",
                "surface-2",
                "surface-3",
                "border",
                "border-strong",
                "text",
                "muted",
                "faint-ink",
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
                "info",
                "info-soft",
            ):
                with self.subTest(mode=mode, token=name):
                    self.assertIn(name, values)
        for name in ("radius", "radius-sm", "sidebar-width", "rail-width"):
            self.assertIn(name, light)

    def test_faint_text_uses_the_aa_token(self) -> None:
        light = _block(render_tokens_css(), ":root")
        self.assertEqual(light["faint-ink"], "#636d66")
        self.assertNotEqual(light["faint"], light["faint-ink"])

    def test_remote_uses_the_aa_faint_token(self) -> None:
        remote_css = remote_assets.STYLESHEET
        self.assertIn("var(--faint-ink)", remote_css)
        self.assertNotIn("var(--faint)", remote_css)

    def test_both_surfaces_define_dark_mode(self) -> None:
        tokens = render_tokens_css()
        self.assertIn('[data-theme="dark"]', tokens)
        self.assertIn("prefers-color-scheme: dark", tokens)
        remote_css = remote_assets.STYLESHEET
        self.assertIn("prefers-color-scheme: dark", remote_css)


if __name__ == "__main__":
    unittest.main()
