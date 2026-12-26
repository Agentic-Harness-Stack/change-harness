from __future__ import annotations

import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server
from change_harness.local_ui.ui_tokens import render_tokens_css

ASSETS = Path(ui_server.ASSETS)


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def luminance(color: str) -> float:
    value = color.lstrip("#")
    channels = [int(value[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [
        channel / 12.92
        if channel <= 0.04045
        else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(first: str, second: str) -> float:
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class LocalUiAccessibilityStaticTests(unittest.TestCase):
    def test_light_faint_text_meets_aa(self) -> None:
        tokens_css = render_tokens_css()
        self.assertGreaterEqual(tokens_css.count("--faint: #6b746e;"), 2)
        self.assertGreaterEqual(contrast("#6b746e", "#fafaf8"), 4.5)
        self.assertTrue(read("styles.css").startswith(tokens_css))

    def test_phase_accordion_exposes_expanded_state(self) -> None:
        script = read("app.js")
        self.assertIn('"aria-expanded": String(isOpen)', script)
        self.assertIn('"aria-controls": bodyId', script)
        self.assertIn('id: bodyId', script)

    def test_area_navigation_exposes_current_page(self) -> None:
        script = read("app.js")
        self.assertIn('button.setAttribute("aria-current", "page")', script)

    def test_theme_toggle_exposes_pressed_state(self) -> None:
        script = read("app.js")
        self.assertIn('themeButton.setAttribute("aria-pressed", String(dark))', script)

    def test_modal_focus_is_trapped_and_restored(self) -> None:
        script = read("app.js")
        for needle in (
            "function trapFocus(",
            'container.querySelectorAll(',
            "setShellInert(true)",
            "setShellInert(false)",
            "state.lastFocus.focus()",
        ):
            self.assertIn(needle, script)

    def test_setup_does_not_append_null_children(self) -> None:
        script = read("app.js")
        self.assertIn("append(view, [", script)
        self.assertNotIn("}, { text:", script)


if __name__ == "__main__":
    unittest.main()
