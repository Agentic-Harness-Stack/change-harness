"""Static stylesheet and HTML fragments for the optional Remote UI.

The module is pure: it renders escaped HTML from values that the caller has
already validated or redacted, and it holds one inline stylesheet served by the
``GET /ui/assets/app.css`` route.  It performs no I/O and knows nothing about
OAuth, sessions, tenants, or persistence.

The visual language follows the merged UI v2 product system: a light-first
"enterprise calm" shell with a persistent context bar (tenant, repository,
operator), a clear read-only posture, formal Chinese product copy, a skip link,
visible keyboard focus, and accessible navigation.

All dynamic text passed to these helpers is escaped.  The helpers never render
an exception, a token, or a filesystem path themselves; the caller is
responsible for passing only sanitized values.
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

STYLESHEET_PATH = "/ui/assets/app.css"

STYLESHEET = """\
:root {
  color-scheme: light;
  --bg: #f5f7f4;
  --surface: #ffffff;
  --surface-2: #f8faf8;
  --surface-3: #eef2ee;
  --border: #e1e7e1;
  --border-strong: #c9d4cc;
  --text: #15201a;
  --faint: #667069;
  --muted: #65716a;
  --accent: #0b7a52;
  --accent-strong: #075f40;
  --accent-soft: #e6f3ec;
  --ok: #176b4d;
  --ok-soft: #e4f3ea;
  --warn: #8a5a00;
  --warn-soft: #fff4dc;
  --danger: #a92d26;
  --danger-soft: #fdecea;
  --info: #1e4f9c;
  --info-soft: #e8f0fd;
  --shadow-soft: 0 8px 22px rgba(20, 36, 27, 0.06);
  --shadow: 0 18px 44px rgba(20, 36, 27, 0.10);
  --radius: 14px;
  --radius-sm: 10px;
  --sidebar: 244px;
  --rail: 292px;
  font-family: "Inter", "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei",
    ui-sans-serif, system-ui, sans-serif;
}

@media (prefers-color-scheme: dark) {
  :root {
    color-scheme: dark;
    --bg: #101713;
    --surface: #17201b;
    --surface-2: #1c2721;
    --surface-3: #223029;
    --border: #2c3a32;
    --border-strong: #3b4d43;
    --text: #e7efe9;
    --faint: #93a29a;
    --muted: #a9b6ae;
    --accent: #5fcf9f;
    --accent-strong: #86e0ba;
    --accent-soft: #17362a;
    --ok: #7fd8ae;
    --ok-soft: #14352a;
    --warn: #e7bd6a;
    --warn-soft: #3a2d12;
    --danger: #f2a09a;
    --danger-soft: #3b1a18;
    --info: #9dbdf0;
    --info-soft: #17273f;
    --shadow-soft: 0 8px 22px rgba(0, 0, 0, 0.28);
    --shadow: 0 18px 44px rgba(0, 0, 0, 0.42);
  }
}

* {
  box-sizing: border-box;
}

[hidden] {
  display: none !important;
}

html,
body {
  min-height: 100%;
}

body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-size: 14px;
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}

a {
  color: var(--accent);
  text-underline-offset: 3px;
}

a:hover {
  color: var(--accent-strong);
}

h1,
h2,
h3,
p {
  margin-top: 0;
}

h1 {
  margin-bottom: 8px;
  font-size: 30px;
  line-height: 1.12;
  letter-spacing: -0.035em;
}

h2 {
  margin-bottom: 6px;
  font-size: 18px;
  line-height: 1.3;
  letter-spacing: -0.02em;
}

h3 {
  margin-bottom: 6px;
  font-size: 15px;
}

p {
  color: var(--muted);
}

code,
pre,
.digest,
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.skip-link {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

.skip-link:focus {
  position: fixed;
  left: 16px;
  top: 16px;
  z-index: 100;
  width: auto;
  height: auto;
  margin: 0;
  padding: 10px 14px;
  overflow: visible;
  clip: auto;
  white-space: normal;
  border: 1px solid var(--border-strong);
  border-radius: 8px;
  background: var(--surface);
  color: var(--text);
}

.app-shell {
  display: grid;
  grid-template-columns: var(--sidebar) minmax(0, 1fr);
  min-height: 100vh;
}

.sidebar {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  gap: 16px;
  height: 100vh;
  overflow-y: auto;
  padding: 20px 14px;
  background: var(--surface);
  border-right: 1px solid var(--border);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 8px 10px;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 17px;
  font-weight: 800;
}

.brand strong {
  display: block;
  font-size: 14px;
  letter-spacing: -0.01em;
}

.brand-sub {
  display: block;
  color: var(--faint);
  font-size: 10.5px;
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.side-section {
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-2);
}

.side-label {
  display: block;
  margin-bottom: 8px;
  color: var(--faint);
  font-size: 10px;
  font-weight: 750;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}

.side-context {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 0;
}

.side-context div {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.side-context dt {
  color: var(--faint);
  font-size: 10.5px;
}

.side-context dd {
  margin: 0;
  color: var(--text);
  font-size: 12.5px;
  font-weight: 650;
  overflow-wrap: anywhere;
}

.readonly-note {
  padding: 11px 12px;
  border: 1px solid #bcd9ea;
  border-radius: var(--radius-sm);
  background: var(--info-soft);
  color: var(--info);
  font-size: 11.5px;
}

.readonly-note strong {
  display: block;
  margin-bottom: 3px;
  color: inherit;
  font-size: 12px;
}

.side-foot {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: auto;
}

.side-foot p {
  margin: 0;
  font-size: 10.5px;
}

.workspace {
  min-width: 0;
}

.contextbar {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  min-height: 66px;
  padding: 12px 28px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}

.context-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 9px;
  min-width: 0;
}

.context-kicker {
  color: var(--faint);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.context-title {
  font-size: 15px;
  font-weight: 700;
  overflow-wrap: anywhere;
}

.context-meta {
  color: var(--faint);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.readonly-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border: 1px solid #bcd9ea;
  border-radius: 999px;
  background: var(--info-soft);
  color: var(--info);
  font-size: 10.5px;
  font-weight: 750;
  white-space: nowrap;
}

.readonly-badge::before {
  content: "";
  width: 5px;
  height: 5px;
  border-radius: 999px;
  background: currentColor;
}

.tabs {
  position: sticky;
  top: 66px;
  z-index: 25;
  display: flex;
  gap: 4px;
  overflow-x: auto;
  padding: 9px 28px 0;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}

.tab {
  padding: 9px 12px 11px;
  border-bottom: 2px solid transparent;
  color: var(--muted);
  font-size: 12.5px;
  font-weight: 650;
  text-decoration: none;
  white-space: nowrap;
}

.tab:hover {
  color: var(--text);
  text-decoration: none;
}

.tab[aria-current="page"] {
  color: var(--accent);
  border-bottom-color: var(--accent);
}

.main {
  max-width: 1180px;
  padding: 30px 28px 100px;
}

.page-head {
  max-width: 780px;
  margin-bottom: 24px;
}

.eyebrow {
  display: block;
  margin-bottom: 7px;
  color: var(--accent);
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.13em;
  text-transform: uppercase;
}

.page-head p {
  max-width: 66ch;
  margin-bottom: 0;
  font-size: 13.5px;
}

.content-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) var(--rail);
  gap: 22px;
  align-items: start;
}

.content-main {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.rail {
  position: sticky;
  top: 126px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.panel,
.rail-card {
  padding: 20px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow-soft);
}

.rail-card {
  padding: 16px;
}

.rail-card.quiet {
  background: var(--surface-2);
  box-shadow: none;
}

.rail-card h2 {
  font-size: 13.5px;
}

.rail-card p {
  margin-bottom: 0;
  font-size: 12px;
}

.section-title {
  margin: 22px 0 10px;
  font-size: 15px;
  letter-spacing: -0.01em;
}

.content-main > .section-title:first-child {
  margin-top: 0;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.panel-head h2 {
  margin-bottom: 3px;
}

.panel-head p {
  margin-bottom: 0;
  font-size: 12px;
}

.panel-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.status-hero {
  padding: 26px 28px;
  background: linear-gradient(140deg, var(--surface-2), var(--surface) 62%);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow-soft);
}

.status-hero h2 {
  max-width: 26ch;
  margin: 10px 0 8px;
  font-size: 26px;
  letter-spacing: -0.035em;
}

.status-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.muted {
  color: var(--muted);
}

.status-hero p {
  max-width: 68ch;
  margin-bottom: 18px;
  font-size: 13.5px;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 9px;
}

.button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 34px;
  padding: 0 13px;
  border: 1px solid var(--accent);
  border-radius: 9px;
  background: var(--accent);
  color: #ffffff;
  font-size: 12px;
  font-weight: 650;
  text-decoration: none;
}

.button:hover {
  background: var(--accent-strong);
  border-color: var(--accent-strong);
  color: #ffffff;
  text-decoration: none;
}

.button.secondary {
  background: var(--surface);
  border-color: var(--border-strong);
  color: var(--text);
}

.button.secondary:hover {
  background: var(--surface-2);
  color: var(--text);
}

.badges {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr));
  gap: 14px;
  margin: 0;
}

.badge-row {
  margin: 0;
}

.badge-row dt {
  color: var(--muted);
  font-size: 11px;
  font-weight: 650;
  letter-spacing: 0.04em;
}

.badge-row dd {
  margin: 6px 0 0;
  overflow-wrap: anywhere;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  width: fit-content;
  min-height: 23px;
  padding: 3px 9px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: var(--surface-3);
  color: var(--muted);
  font-size: 10.5px;
  font-weight: 750;
  white-space: nowrap;
}

.status-pill::before {
  content: "";
  width: 5px;
  height: 5px;
  border-radius: 999px;
  background: currentColor;
}

.status-pill.ok {
  border-color: #c8e5d5;
  background: var(--ok-soft);
  color: var(--ok);
}

.status-pill.warn {
  border-color: #f0dfb7;
  background: var(--warn-soft);
  color: var(--warn);
}

.status-pill.danger {
  border-color: #f2c9c5;
  background: var(--danger-soft);
  color: var(--danger);
}

.status-pill.info {
  border-color: #c6d8f2;
  background: var(--info-soft);
  color: var(--info);
}

.status-pill.muted {
  border-color: var(--border);
  background: var(--surface-3);
  color: var(--muted);
}

.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 1rem;
  margin: 0;
}

.fact {
  margin: 0;
}

.fact dt {
  color: var(--muted);
  font-size: 0.85rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.fact dd {
  margin: 0.15rem 0 0;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.summary-card {
  padding: 15px;
  border: 1px solid var(--border);
  border-radius: 11px;
  background: var(--surface-2);
}

.summary-card h2 {
  margin: 10px 0 4px;
  font-size: 13px;
}

.summary-card p {
  margin: 0;
  font-size: 11.5px;
}

.evidence {
  margin: 0;
  padding: 0;
  list-style: none;
}

.evidence li {
  padding: 12px 0;
  border-top: 1px solid var(--border);
}

.evidence li:first-child {
  border-top: 0;
  padding-top: 0;
}

.evidence .title {
  font-weight: 650;
  overflow-wrap: anywhere;
}

.evidence .title a {
  text-decoration: none;
}

.evidence .title a:hover {
  text-decoration: underline;
}

.evidence .meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-top: 5px;
  color: var(--muted);
  font-size: 11.5px;
  overflow-wrap: anywhere;
}

.reasons {
  margin: 0.5rem 0 0;
  padding-left: 1.25rem;
  color: var(--muted);
}

.reasons li {
  margin: 0.25rem 0;
  overflow-wrap: anywhere;
}

.empty {
  margin: 0;
  color: var(--muted);
  font-size: 12.5px;
}

table.config {
  width: 100%;
  border-collapse: collapse;
}

table.config th,
table.config td {
  padding: 10px 8px;
  border-top: 1px solid var(--border);
  text-align: left;
  vertical-align: top;
  font-size: 12px;
  overflow-wrap: anywhere;
}

table.config th {
  width: 38%;
  color: var(--muted);
  font-weight: 650;
}

table.config tr:first-child th,
table.config tr:first-child td {
  border-top: 0;
}

.digest {
  font-size: 0.85rem;
  overflow-wrap: anywhere;
}

.legend {
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.legend-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 11.5px;
}

.legend-row span:last-child {
  color: var(--muted);
  text-align: right;
}

.note-list {
  margin: 0;
  padding-left: 1.1rem;
  color: var(--muted);
  font-size: 11.5px;
}

.note-list li {
  margin: 5px 0;
}

form.logout {
  margin: 0;
}

form.logout button {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--accent);
  font: inherit;
  font-size: 12px;
  cursor: pointer;
}

form.logout button:hover,
form.logout button:focus {
  color: var(--accent-strong);
  text-decoration: underline;
}

.error-code {
  color: var(--faint);
  font-size: 11.5px;
}

.minimal-shell {
  display: grid;
  place-items: center;
  min-height: 100vh;
  padding: 32px 20px;
}

.minimal-card {
  width: min(440px, 100%);
  padding: 30px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
}

.minimal-card h1 {
  font-size: 24px;
}

.minimal-card .brand {
  padding-left: 0;
}

.minimal-card p {
  font-size: 13px;
}

.minimal-card .button {
  margin-top: 6px;
}

@media (max-width: 1320px) {
  .content-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .rail {
    position: static;
  }
}

@media (max-width: 1120px) {
  :root {
    --sidebar: 210px;
  }

  .main {
    padding: 24px 20px 80px;
  }

  .contextbar,
  .tabs {
    padding-left: 20px;
    padding-right: 20px;
  }
}

@media (max-width: 900px) {
  .app-shell {
    grid-template-columns: minmax(0, 1fr);
  }

  .sidebar {
    position: static;
    height: auto;
    flex-direction: row;
    flex-wrap: wrap;
    align-items: center;
    border-right: 0;
    border-bottom: 1px solid var(--border);
  }

  .side-section {
    flex: 1 1 240px;
  }

  .side-foot {
    margin-top: 0;
  }

  .summary-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
"""


def esc(value: object) -> str:
    """Escape a value for HTML text and quoted attributes."""

    return escape(str(value), quote=True)


def _tone(status: str) -> str:
    normalized = status.strip().casefold()
    if normalized in {
        "approved",
        "granted",
        "ok",
        "pass",
        "passed",
        "ready",
        "success",
        "true",
        "valid",
        "verified",
        "yes",
    }:
        return "good"
    if normalized in {
        "blocked",
        "denied",
        "error",
        "expired",
        "fail",
        "failed",
        "false",
        "invalid",
        "missing",
        "no",
        "revoked",
    }:
        return "bad"
    return "neutral"


def tone(status: object) -> str:
    """Return the UI tonality for one status value.

    The result is one of ``good``, ``bad``, or ``neutral``.  The public alias is
    used by page builders that need to summarize several statuses.
    """

    if isinstance(status, str):
        return _tone(status)
    if isinstance(status, bool):
        return "good" if status else "bad"
    if status is None:
        return "neutral"
    return _tone(str(status))


_CSS_TONES = {
    "good": "ok",
    "bad": "danger",
    "neutral": "muted",
    "ok": "ok",
    "warn": "warn",
    "danger": "danger",
    "info": "info",
    "muted": "muted",
}


def _css_tone(value: str) -> str:
    return _CSS_TONES.get(value, "muted")


def status_pill(label: str, value: str = "") -> str:
    """Render one icon-and-text status pill (never color alone)."""

    css = _css_tone(value) if value else _css_tone(_tone(label))
    return f'<span class="status-pill {css}">{esc(label)}</span>'


def _nav_link(href: str, label: str, key: str, active: str) -> str:
    current = ' aria-current="page"' if active == key else ""
    return f'<a class="tab" href="{href}"{current}>{label}</a>'


def _tabs(active: str) -> str:
    links = "".join(
        _nav_link(href, label, key, active)
        for href, label, key in (
            ("/ui/", "概览", "dashboard"),
            ("/ui/config", "配置", "config"),
            ("/ui/setup", "接入", "setup"),
            ("/ui/evidence", "证据", "evidence"),
            ("/ui/trust", "信任", "trust"),
            ("/ui/audit", "审计", "audit"),
            ("/ui/publication", "发布", "publication"),
            ("/ui/help", "帮助", "help"),
        )
    )
    return f'<nav class="tabs" aria-label="页面导航">{links}</nav>'


def _logout_form(csrf_token: str | None) -> str:
    if not csrf_token:
        return ""
    return (
        '<form class="logout" method="post" action="/ui/logout">'
        '<input type="hidden" name="csrf_token" value="'
        + esc(csrf_token)
        + '">'
        '<button type="submit">退出登录</button>'
        "</form>"
    )


def _sidebar_context(
    *,
    tenant: str,
    repository: str,
    operator: str,
    csrf_token: str | None,
) -> str:
    return (
        '<div class="side-section">'
        '<span class="side-label">当前上下文</span>'
        '<dl class="side-context">'
        f"<div><dt>租户</dt><dd>{esc(tenant)}</dd></div>"
        f"<div><dt>仓库</dt><dd>{esc(repository)}</dd></div>"
        f"<div><dt>操作员</dt><dd>{esc(operator)}</dd></div>"
        "</dl>"
        "</div>"
        '<div class="readonly-note"><strong>只读模式</strong>'
        "远程控制台只展示状态、配置与证据，不提供写入、审批或合并操作。"
        "</div>"
        '<div class="side-foot">'
        "<p>远程界面仍为实验能力，请在受控环境使用。</p>"
        f"{_logout_form(csrf_token)}"
        "</div>"
    )


def _page_head(*, eyebrow: str, title: str, subtitle: str) -> str:
    subtitle_html = (
        f'<p class="subtitle">{esc(subtitle)}</p>' if subtitle else ""
    )
    eyebrow_html = (
        f'<span class="eyebrow">{esc(eyebrow)}</span>' if eyebrow else ""
    )
    return (
        f'<div class="page-head">{eyebrow_html}'
        f"<h1>{esc(title)}</h1>{subtitle_html}</div>"
    )


def _document(
    *,
    title: str,
    inner: str,
    body_class: str = "",
) -> str:
    class_attr = f' class="{body_class}"' if body_class else ""
    return (
        "<!doctype html>"
        '<html lang="zh-CN">'
        "<head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)} - Change Harness</title>"
        f'<link rel="stylesheet" href="{STYLESHEET_PATH}">'
        "</head>"
        f"<body{class_attr}>"
        '<a class="skip-link" href="#main">跳到主要内容</a>'
        f"{inner}"
        "</body>"
        "</html>"
    )


def page_shell(
    *,
    title: str,
    body: str,
    subtitle: str = "",
    nav: bool = False,
    csrf_token: str | None = None,
    active: str = "",
    eyebrow: str = "",
    tenant: str = "",
    repository: str = "",
    operator: str = "",
    read_only: bool = True,
) -> str:
    """Wrap rendered body HTML in the shared page shell.

    ``nav`` selects the full remote workbench shell, including the persistent
    tenant/repository/operator context bar and the accessible page navigation.
    Without ``nav`` the document is the minimal standalone shell used by login
    and error pages.
    """

    heading = _page_head(eyebrow=eyebrow, title=title, subtitle=subtitle)
    if not nav:
        inner = (
            '<main id="main" tabindex="-1" class="minimal-shell">'
            '<div class="minimal-card">'
            '<div class="brand">'
            '<span class="brand-mark" aria-hidden="true">◒</span>'
            "<div><strong>Change Harness</strong>"
            '<span class="brand-sub">远程保护控制台</span></div>'
            "</div>"
            f"{heading}{body}"
            "</div>"
            "</main>"
        )
        return _document(title=title, inner=inner, body_class="minimal")

    sidebar = _sidebar_context(
        tenant=tenant,
        repository=repository,
        operator=operator,
        csrf_token=csrf_token,
    )
    readonly_badge = (
        '<span class="readonly-badge">只读</span>' if read_only else ""
    )
    context = (
        '<header class="contextbar">'
        '<div class="context-main">'
        '<span class="context-kicker">远程控制台</span>'
        f'<strong class="context-title">{esc(repository)}</strong>'
        f"{readonly_badge}"
        f'<span class="context-meta">租户 {esc(tenant)} · 操作员 '
        f"{esc(operator)}</span>"
        "</div>"
        "</header>"
    )
    inner = (
        '<div class="app-shell">'
        f'<aside class="sidebar" aria-label="远程控制台导航">'
        '<div class="brand">'
        '<span class="brand-mark" aria-hidden="true">◒</span>'
        "<div><strong>Change Harness</strong>"
        '<span class="brand-sub">远程保护控制台</span></div>'
        "</div>"
        f"{sidebar}"
        "</aside>"
        '<div class="workspace">'
        f"{context}{_tabs(active)}"
        f'<main id="main" tabindex="-1" class="main">{heading}{body}</main>'
        "</div>"
        "</div>"
    )
    return _document(title=title, inner=inner)


def facts(rows: Sequence[tuple[str, str]]) -> str:
    """Render a definition list of scalar facts."""

    if not rows:
        return ""
    items = "".join(
        f'<div class="fact"><dt>{esc(label)}</dt>'
        f"<dd>{esc(value)}</dd></div>"
        for label, value in rows
    )
    return f'<dl class="facts">{items}</dl>'


def badges(rows: Sequence[tuple[str, str]]) -> str:
    """Render status values as labelled, icon-and-text pills."""

    if not rows:
        return ""
    items = "".join(
        f'<div class="badge-row"><dt>{esc(label)}</dt>'
        f'<dd><span class="status-pill {_css_tone(_tone(value))}">'
        f"{esc(value)}</span></dd></div>"
        for label, value in rows
    )
    return f'<dl class="badges">{items}</dl>'


def panel(
    *,
    title: str,
    body: str,
    description: str = "",
    actions: str = "",
    quiet: bool = False,
) -> str:
    """Render one panel with an optional description and pre-rendered actions."""

    description_html = f"<p>{esc(description)}</p>" if description else ""
    actions_html = (
        f'<div class="panel-actions">{actions}</div>' if actions else ""
    )
    class_attr = "panel quiet" if quiet else "panel"
    return (
        f'<section class="{class_attr}">'
        f'<div class="panel-head"><div><h2>{esc(title)}</h2>'
        f"{description_html}</div>{actions_html}</div>"
        f"{body}"
        "</section>"
    )


def rail_card(
    *,
    title: str,
    body: str,
    quiet: bool = False,
) -> str:
    """Render one right-rail card."""

    class_attr = "rail-card quiet" if quiet else "rail-card"
    return (
        f'<section class="{class_attr}">'
        f"<h2>{esc(title)}</h2>{body}</section>"
    )


def hero(
    *,
    label: str,
    value: str,
    reason: str,
    actions: str,
    meta: str = "",
) -> str:
    """Render the protective-state hero (status, reason, actions)."""

    meta_html = f'<span class="context-meta">{esc(meta)}</span>' if meta else ""
    return (
        '<section class="status-hero">'
        f'<div class="status-line">{status_pill(label, value)}'
        f"{meta_html}</div>"
        f"<h2>{esc(label)}</h2>"
        f"<p>{esc(reason)}</p>"
        f'<div class="actions">{actions}</div>'
        "</section>"
    )


def summary_card(
    *,
    title: str,
    label: str,
    value: str,
    description: str,
) -> str:
    """Render one evidence summary card."""

    return (
        '<article class="summary-card">'
        f"{status_pill(label, value)}"
        f"<h2>{esc(title)}</h2>"
        f"<p>{esc(description)}</p>"
        "</article>"
    )


def summary_grid(cards: Sequence[str]) -> str:
    if not cards:
        return ""
    return f'<div class="summary-grid">{"".join(cards)}</div>'


def content_grid(main: str, rail: str = "") -> str:
    if not rail:
        return f'<div class="content-main">{main}</div>'
    return (
        '<div class="content-grid">'
        f'<div class="content-main">{main}</div>'
        f'<aside class="rail">{rail}</aside>'
        "</div>"
    )


def legend(rows: Sequence[tuple[str, str, str]]) -> str:
    """Render a status legend as (label, tone, description) rows."""

    if not rows:
        return ""
    rendered = "".join(
        '<div class="legend-row">'
        f"{status_pill(label, tone)}"
        f"<span>{esc(description)}</span>"
        "</div>"
        for label, tone, description in rows
    )
    return f'<div class="legend">{rendered}</div>'


def evidence_list(
    items: Sequence[tuple[str, str | None, str, str]],
    *,
    empty_text: str = "暂无证据记录。",
) -> str:
    """Render evidence items as links, statuses, and digests."""

    if not items:
        return f'<p class="empty">{esc(empty_text)}</p>'
    rendered: list[str] = []
    for title, href, status, digest in items:
        title_html = esc(title)
        if href:
            title_html = (
                f'<a class="evidence-link" href="{esc(href)}" '
                f'rel="noreferrer noopener">{title_html}</a>'
            )
        meta: list[str] = []
        if status:
            meta.append(status_pill(status))
        if digest:
            meta.append(f'<code class="digest">{esc(digest)}</code>')
        meta_html = (
            f'<div class="meta">{" ".join(meta)}</div>' if meta else ""
        )
        rendered.append(
            f'<li><div class="title">{title_html}</div>{meta_html}</li>'
        )
    return f'<ul class="evidence">{"".join(rendered)}</ul>'


def config_table(
    rows: Sequence[tuple[str, str]],
    *,
    empty_text: str = "暂无配置值。",
) -> str:
    """Render a read-only configuration table."""

    if not rows:
        return f'<p class="empty">{esc(empty_text)}</p>'
    body = "".join(
        f'<tr><th scope="row">{esc(key)}</th>'
        f"<td>{esc(value)}</td></tr>"
        for key, value in rows
    )
    return f'<table class="config">{body}</table>'


def readonly_note() -> str:
    return (
        '<div class="readonly-note"><strong>只读视图</strong>'
        "本页面不会更改配置、审批或证据。</div>"
    )


def publication_note() -> str:
    return (
        '<div class="readonly-note"><strong>只读发布与证据视图</strong>'
        "状态来自控制面注入的数据。本页面无法签名、签发许可、授权合并或"
        "更改主机状态。</div>"
    )


def reasons_list(
    reasons: Sequence[str],
    *,
    empty_text: str = "暂无原因记录。",
) -> str:
    """Render a bounded list of read-only decision reasons."""

    if not reasons:
        return f'<p class="empty">{esc(empty_text)}</p>'
    items = "".join(f"<li>{esc(reason)}</li>" for reason in reasons)
    return f'<ul class="reasons">{items}</ul>'


def login_body() -> str:
    return (
        "<p>使用 GitHub 登录以查看此部署的控制面状态、配置与证据。</p>"
        '<p><a class="button" href="/ui/login/start">使用 GitHub 登录</a></p>'
        '<p class="muted">远程界面仍处于实验阶段，仅在受控环境使用。</p>'
    )


def error_body(
    *,
    message: str,
    code: str = "",
    login_link: bool = True,
) -> str:
    code_html = (
        f'<p class="error-code">Reference: {esc(code)}</p>' if code else ""
    )
    link_html = (
        '<p><a href="/ui/login">返回登录</a></p>'
        if login_link
        else ""
    )
    return f"<p>{esc(message)}</p>{code_html}{link_html}"


__all__ = [
    "STYLESHEET",
    "STYLESHEET_PATH",
    "badges",
    "config_table",
    "content_grid",
    "error_body",
    "esc",
    "evidence_list",
    "facts",
    "hero",
    "legend",
    "login_body",
    "page_shell",
    "panel",
    "publication_note",
    "rail_card",
    "readonly_note",
    "reasons_list",
    "status_pill",
    "summary_card",
    "summary_grid",
    "tone",
]
