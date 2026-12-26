from __future__ import annotations

import re
import sys
import unittest

from tests.paths import repo_root

REPO = repo_root()
LOCAL = REPO / "src/change_harness/local_ui/assets/styles.css"
INDEX = REPO / "src/change_harness/local_ui/assets/index.html"
REMOTE_SOURCE = REPO / "services/control-plane/src/control_plane/remote_ui/assets.py"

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


def _remote_tokens() -> str:
    # Remote keeps the legacy decorative `--faint` alias equal to the AA
    # text token for compatibility with the base token contract.
    return render_tokens_css().replace("  --faint: #6b746e;\n", "  --faint: #636d66;\n", 1)


class DesignTokenSourceTests(unittest.TestCase):
    def test_local_and_remote_styles_render_from_the_same_token_source(self) -> None:
        local_css = LOCAL.read_text(encoding="utf-8")
        index_html = INDEX.read_text(encoding="utf-8")
        remote_source = REMOTE_SOURCE.read_text(encoding="utf-8")

        self.assertTrue(local_css.startswith(render_tokens_css()))
        self.assertTrue(remote_assets.STYLESHEET.startswith(_remote_tokens()))
        self.assertIn(f'STYLESHEET = """\\\n{_remote_tokens()}', remote_source)
        self.assertIn("/assets/styles.css", index_html)
        self.assertNotIn("/assets/tokens.css", index_html)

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
        self.assertIn("--faint: #636d66;", remote_css)

    def test_both_surfaces_define_dark_mode(self) -> None:
        tokens = render_tokens_css()
        self.assertIn('[data-theme="dark"]', tokens)
        self.assertIn("prefers-color-scheme: dark", tokens)
        remote_css = remote_assets.STYLESHEET
        self.assertIn("prefers-color-scheme: dark", remote_css)


if __name__ == "__main__":
    unittest.main()
