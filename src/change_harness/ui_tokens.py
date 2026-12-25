"""Single source of truth for Local and Remote Console design tokens.

Both the Local Console (served at ``/assets/tokens.css``) and the Remote UI
(embedded at the start of its stylesheet) render from this module so light and
dark semantic values cannot drift between surfaces.
"""

from __future__ import annotations

LIGHT_TOKENS: tuple[tuple[str, str], ...] = (
    ("bg", "#f7f8f5"),
    ("surface", "#ffffff"),
    ("surface-2", "#f8faf8"),
    ("surface-3", "#eef2ee"),
    ("border", "#e1e7e1"),
    ("border-strong", "#c9d4cc"),
    ("text", "#15201a"),
    ("muted", "#626d67"),
    ("faint", "#6b746e"),
    ("faint-ink", "#636d66"),
    ("accent", "#0b7a52"),
    ("accent-strong", "#075f40"),
    ("accent-soft", "#e6f3ec"),
    ("accent-ink", "#ffffff"),
    ("ok", "#176b4d"),
    ("ok-soft", "#e8f4ee"),
    ("warn", "#8a5a00"),
    ("warn-soft", "#fbf1dc"),
    ("danger", "#a92d26"),
    ("danger-soft", "#fbeceb"),
    ("info", "#1e4f9c"),
    ("info-soft", "#eaf1fb"),
    ("radius-sm", "10px"),
    ("radius", "14px"),
    ("shadow", "0 8px 22px rgba(20, 36, 27, 0.06)"),
    ("shadow-soft", "0 8px 22px rgba(20, 36, 27, 0.06)"),
    ("shadow-raised", "0 18px 44px rgba(20, 36, 27, 0.1)"),
    ("sidebar-width", "240px"),
    ("rail-width", "292px"),
    ("sidebar", "240px"),
    ("rail", "292px"),
)

DARK_TOKENS: tuple[tuple[str, str], ...] = (
    ("bg", "#101612"),
    ("surface", "#161d18"),
    ("surface-2", "#1b231e"),
    ("surface-3", "#222c26"),
    ("border", "#2a352e"),
    ("border-strong", "#3b4a41"),
    ("text", "#e6ece8"),
    ("muted", "#a6b2ab"),
    ("faint", "#8b9891"),
    ("faint-ink", "#93a099"),
    ("accent", "#46c793"),
    ("accent-strong", "#63d7a7"),
    ("accent-soft", "rgba(70, 199, 147, 0.14)"),
    ("accent-ink", "#07150f"),
    ("ok", "#5ecf9e"),
    ("ok-soft", "rgba(94, 207, 158, 0.14)"),
    ("warn", "#e0ad57"),
    ("warn-soft", "rgba(224, 173, 87, 0.14)"),
    ("danger", "#f08a7f"),
    ("danger-soft", "rgba(240, 138, 127, 0.14)"),
    ("info", "#9abff0"),
    ("info-soft", "rgba(154, 191, 240, 0.14)"),
    ("shadow", "0 8px 22px rgba(0, 0, 0, 0.28)"),
    ("shadow-soft", "0 8px 22px rgba(0, 0, 0, 0.28)"),
    ("shadow-raised", "0 18px 44px rgba(0, 0, 0, 0.4)"),
)

FONT_FAMILY = (
    '"Inter", "PingFang SC", "HarmonyOS Sans SC", "MiSans", '
    '"Microsoft YaHei", "Noto Sans CJK SC", ui-sans-serif, system-ui, sans-serif'
)


def _declarations(tokens: tuple[tuple[str, str], ...], *, indent: str = "  ") -> str:
    return "\n".join(f"{indent}--{name}: {value};" for name, value in tokens)


def render_tokens_css() -> str:
    """Return the canonical Light/Dark token stylesheet."""

    light = _declarations(LIGHT_TOKENS)
    dark = _declarations(DARK_TOKENS)
    dark_media = _declarations(DARK_TOKENS, indent="    ")
    return (
        ":root {\n"
        "  color-scheme: light;\n"
        f"{light}\n"
        f"  font-family: {FONT_FAMILY};\n"
        "  font-size: 14px;\n"
        "  line-height: 1.55;\n"
        "  -webkit-font-smoothing: antialiased;\n"
        "  text-rendering: optimizeLegibility;\n"
        "}\n\n"
        '[data-theme="light"] {\n'
        "  color-scheme: light;\n"
        f"{light}\n"
        "}\n\n"
        '[data-theme="dark"] {\n'
        "  color-scheme: dark;\n"
        f"{dark}\n"
        "}\n\n"
        "@media (prefers-color-scheme: dark) {\n"
        '  :root:not([data-theme="light"]) {\n'
        "    color-scheme: dark;\n"
        f"{dark_media}\n"
        "  }\n"
        "}\n"
    )
