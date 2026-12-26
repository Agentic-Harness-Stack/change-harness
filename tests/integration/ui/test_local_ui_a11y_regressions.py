"""Regression guards for Local Console issues found by independent review.

The browser-level axe suite lives in ``tests/ui`` and is not modified here.
These static assertions keep the production assets honest for the same
findings: unobserved evidence never renders as green, network failures are
localized and recoverable, dark-mode controls use design tokens, and the
collapsed sidebar keeps accessible names and non-color status.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import change_harness.local_ui.server as ui_server
from change_harness.local_ui.ui_tokens import render_tokens_css

ASSETS = Path(ui_server.ASSETS)


def read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def rule_body(css: str, selector_pattern: str) -> str:
    match = re.search(selector_pattern + r"\s*\{(?P<body>[^}]*)\}", css, re.MULTILINE)
    if not match:
        raise AssertionError(f"missing CSS rule: {selector_pattern}")
    return match.group("body")


def dark_tokens(css: str) -> dict[str, str]:
    block = re.search(r'\[data-theme="dark"\]\s*\{(?P<body>[^}]*)\}', css)
    if not block:
        raise AssertionError("missing dark theme token block")
    return {
        name: value.strip()
        for name, value in re.findall(r"--([\w-]+):\s*([^;]+);", block.group("body"))
    }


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


class EvidenceFreshnessRegressionTests(unittest.TestCase):
    def test_green_requires_a_fresh_observation(self) -> None:
        script = read("app.js")
        self.assertIn("const EVIDENCE_FRESH_MS = 24 * 60 * 60 * 1000;", script)
        self.assertIn("function evidenceResult(", script)
        self.assertIn('label: "未检查"', script)
        self.assertIn('label: "已过期"', script)
        self.assertIn("if (time === null)", script)
        self.assertIn("if (Date.now() - time > EVIDENCE_FRESH_MS)", script)
        self.assertIn("status: result.status", script)
        self.assertIn("statusLabel: result.label", script)
        self.assertGreaterEqual(script.count("evidenceResult("), 5)

    def test_evidence_drawer_and_grid_use_the_normalized_result(self) -> None:
        script = read("app.js")
        css = read("styles.css")
        self.assertIn("function openReadinessDetail(check, readiness, result)", script)
        self.assertIn(
            '["结果", evidenceBadge({ status: result.status, statusLabel: result.label })]',
            script,
        )
        self.assertIn(
            "let detail = result.label ? result.note : item.detail",
            script,
        )
        self.assertIn(
            "grid-template-columns: minmax(0, 2fr) 0.7fr 0.7fr 0.8fr auto auto;",
            css,
        )

    def test_rows_and_summaries_use_the_freshness_gate(self) -> None:
        script = read("app.js")
        self.assertIn(
            "summaryItems = overviewEvidenceItems(document, evidenceDoc).map(normalizeEvidenceItem)",
            script,
        )
        self.assertIn("array(document.summary).map(normalizeEvidenceItem)", script)
        self.assertIn("evidenceBadge(item)", script)
        self.assertIn("evidenceBadge(row)", script)
        self.assertNotIn('status: admissions.verified ? "pass"', script)
        self.assertNotIn('status: check.status === "PASS" ? "pass"', script)


class FatalNetworkRegressionTests(unittest.TestCase):
    def test_fetch_failures_are_localized_and_clear_stale_content(self) -> None:
        script = read("app.js")
        for needle in (
            "function friendlyError(",
            "Failed to fetch|NetworkError|Load failed|Network request failed",
            "无法连接本地服务。请确认终端中的 ch ui 仍在运行，然后重试。",
            "本地服务没有及时响应。请确认终端中的 ch ui 仍在运行，然后重试。",
            "setFatal(fallbackTitle, friendlyError(error));",
            'const view = $("view");\n    if (view) clear(view);\n    clearContextRail();',
            'status: "不可用"',
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, script)
        self.assertNotIn("setFatal(fallbackTitle, error instanceof Error ? error.message", script)

    def test_fatal_exposes_a_retry_control_but_auth_failure_does_not(self) -> None:
        script = read("app.js")
        self.assertIn("function retryCurrent(", script)
        self.assertIn('id: "fatal-retry"', script)
        self.assertIn('text: "重试"', script)
        self.assertIn("onclick: retryCurrent", script)
        self.assertIn("setFatal(title, body, { retry: false });", script)
        self.assertIn("button.disabled = true;", script)


class DarkThemeRegressionTests(unittest.TestCase):
    def test_select_and_input_use_design_tokens(self) -> None:
        css = read("styles.css")
        body = rule_body(css, r"\.input,\s*\n\.select")
        for declaration in (
            "border: 1px solid var(--border-strong);",
            "background: var(--surface-2);",
            "color: var(--text);",
        ):
            self.assertIn(declaration, body)
        select_body = rule_body(css, r"\n\n\.select")
        self.assertIn("appearance: none;", select_body)
        self.assertIn("var(--muted)", select_body)
        self.assertIn(".input::placeholder", css)

    def test_dark_theme_text_tokens_meet_aa_on_control_surfaces(self) -> None:
        tokens = dark_tokens(render_tokens_css())
        pairs = (
            ("text", "surface-2"),
            ("muted", "surface-2"),
            ("faint-ink", "surface-2"),
            ("text", "surface-3"),
            ("accent", "surface"),
            ("ok", "surface-3"),
            ("warn", "surface-3"),
            ("danger", "surface-3"),
            ("info", "surface-3"),
        )
        for foreground, background in pairs:
            with self.subTest(foreground=foreground, background=background):
                self.assertGreaterEqual(
                    contrast(tokens[foreground], tokens[background]), 4.5
                )


class CollapsedSidebarRegressionTests(unittest.TestCase):
    def test_collapsed_controls_keep_accessible_names(self) -> None:
        html = read("index.html")
        script = read("app.js")
        for label in ("添加仓库", "全部仓库", "帮助与术语"):
            self.assertIn(f'aria-label="{label}"', html)
        self.assertIn('title: `${repo.full_name} · ${locationText} · ${statusText}`', script)
        self.assertIn('el("strong", { text: repo.full_name })', script)
        self.assertIn('el("small", { text: `${locationText} · ${statusText}` })', script)
        self.assertIn('"aria-label": `${repo.full_name} ${locationText} · ${statusText}`', script)
        self.assertIn('"aria-current": isActive ? "page" : null', script)

    def test_collapsed_state_visually_hides_without_removing_names(self) -> None:
        css = read("styles.css")
        collapsed = rule_body(
            css,
            r"#sidebar-toggle:checked ~ \.shell \.side-text,\s*\n"
            r"#sidebar-toggle:checked ~ \.shell \.repo-row > \*",
        )
        self.assertIn("clip: rect(0 0 0 0);", collapsed)
        self.assertNotIn("display: none;", collapsed)
        self.assertIsNone(
            re.search(
                r"#sidebar-toggle:checked ~ \.shell \.repo-row > \*\s*\{[^}]*display:\s*none",
                css,
            )
        )

    def test_collapsed_repo_rows_expose_state_in_text_not_only_color(self) -> None:
        script = read("app.js")
        self.assertIn('const statusText = `${stateLabel(value)} · ${lastChecked}`;', script)
        self.assertIn('const lastChecked = summary.last_checked ? formatTime(summary.last_checked) : "尚未检查";', script)


class EvidenceSemanticsRegressionTests(unittest.TestCase):
    def test_evidence_rows_are_rows_with_an_action_cell(self) -> None:
        script = read("app.js")
        self.assertNotIn('class: "evidence-row",\n            type: "button"', script)
        self.assertIn('el("span", { attrs: { role: "columnheader" }, text: "操作" })', script)
        self.assertNotIn('el("span", { attrs: { role: "columnheader" }, text: "" })', script)
        self.assertIn('attrs: { role: "row" }', script)
        self.assertIn('attrs: { "aria-label": `查看 ${row.title}` }', script)
        self.assertIn('class: "evidence-row evidence-empty", attrs: { role: "row" }', script)
        self.assertIn('class: "repo-table-row repo-empty", attrs: { role: "row" }', script)

    def test_drawer_title_is_a_heading(self) -> None:
        html = read("index.html")
        css = read("styles.css")
        self.assertIn('<h2 id="drawer-title">详情</h2>', html)
        self.assertNotIn('<strong id="drawer-title"', html)
        self.assertIn(".drawer-head h2", css)


if __name__ == "__main__":
    unittest.main()
