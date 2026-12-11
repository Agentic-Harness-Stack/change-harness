"""Static stylesheet and HTML fragments for the optional Remote UI.

The module is pure: it renders escaped HTML from values that the caller has
already validated or redacted, and it holds one inline stylesheet served by the
``GET /ui/assets/app.css`` route.  It performs no I/O and knows nothing about
OAuth, sessions, tenants, or persistence.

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
  color-scheme: light dark;
  --bg: #f6f7f9;
  --surface: #ffffff;
  --text: #1c2430;
  --muted: #5b6675;
  --line: #d8dee7;
  --accent: #0b62d6;
  --good-bg: #e4f4ea;
  --good-text: #11643a;
  --bad-bg: #fbe8e8;
  --bad-text: #8a1c1c;
  --neutral-bg: #eceff3;
  --neutral-text: #3d4754;
}

@media (prefers-color-scheme: dark) {
  :root {
    --bg: #12171e;
    --surface: #1a222c;
    --text: #e7ecf3;
    --muted: #a4afbd;
    --line: #303b49;
    --accent: #7db4ff;
    --good-bg: #143524;
    --good-text: #9be3b8;
    --bad-bg: #3a1a1a;
    --bad-text: #ffb0b0;
    --neutral-bg: #26303c;
    --neutral-text: #c8d2df;
  }
}

* {
  box-sizing: border-box;
}

:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.skip-link {
  position: absolute;
  left: -9999px;
  top: 0;
  z-index: 1000;
  padding: 0.75rem 1rem;
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--line);
  border-radius: 0.4rem;
}

.skip-link:focus {
  left: 1rem;
  top: 1rem;
}

body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  line-height: 1.5;
}

header.site {
  border-bottom: 1px solid var(--line);
  background: var(--surface);
  padding: 1rem 1.5rem;
}

header.site .bar {
  max-width: 60rem;
  margin: 0 auto;
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: center;
  justify-content: space-between;
}

header.site strong {
  font-size: 1.05rem;
}

nav.links {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: center;
}

nav.links a {
  color: var(--accent);
  text-decoration: none;
}

nav.links a:hover,
nav.links a:focus {
  text-decoration: underline;
}

main {
  max-width: 60rem;
  margin: 0 auto;
  padding: 2rem 1.5rem 4rem;
}

h1 {
  margin: 0 0 0.25rem;
  font-size: 1.7rem;
}

h2 {
  margin: 2rem 0 0.75rem;
  font-size: 1.15rem;
}

h3 {
  margin: 1.25rem 0 0.5rem;
  font-size: 1rem;
}

.subtitle,
.muted {
  color: var(--muted);
}

.panel {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 0.6rem;
  padding: 1.25rem;
  margin-top: 1.5rem;
}

.facts,
.badges {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
  gap: 1rem;
  margin: 0;
}

.fact,
.badge-row {
  margin: 0;
}

.fact dt,
.badge-row dt {
  color: var(--muted);
  font-size: 0.85rem;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.fact dd,
.badge-row dd {
  margin: 0.15rem 0 0;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.badge {
  display: inline-block;
  border-radius: 999px;
  padding: 0.15rem 0.6rem;
  font-size: 0.85rem;
  font-weight: 600;
  background: var(--neutral-bg);
  color: var(--neutral-text);
}

.badge.good {
  background: var(--good-bg);
  color: var(--good-text);
}

.badge.bad {
  background: var(--bad-bg);
  color: var(--bad-text);
}

.evidence {
  list-style: none;
  margin: 0;
  padding: 0;
}

.evidence li {
  border-top: 1px solid var(--line);
  padding: 0.85rem 0;
}

.evidence li:first-child {
  border-top: 0;
}

.evidence .title {
  font-weight: 600;
  overflow-wrap: anywhere;
}

.evidence .meta {
  color: var(--muted);
  font-size: 0.9rem;
  overflow-wrap: anywhere;
}

.reasons {
  margin: 0.5rem 0 0;
  padding-left: 1.25rem;
}

.reasons li {
  margin: 0.25rem 0;
  overflow-wrap: anywhere;
}

.empty {
  color: var(--muted);
  font-style: italic;
}

table.config {
  width: 100%;
  border-collapse: collapse;
}

table.config th,
table.config td {
  text-align: left;
  vertical-align: top;
  padding: 0.55rem 0.65rem;
  border-top: 1px solid var(--line);
  overflow-wrap: anywhere;
}

table.config th {
  color: var(--muted);
  font-weight: 600;
  width: 40%;
}

table.config tr:first-child th,
table.config tr:first-child td {
  border-top: 0;
}

a.button {
  display: inline-block;
  background: var(--accent);
  color: #ffffff;
  border-radius: 0.45rem;
  padding: 0.65rem 1rem;
  font-weight: 600;
  text-decoration: none;
}

@media (prefers-color-scheme: dark) {
  a.button {
    color: #0c1219;
  }
}

form.logout {
  margin: 0;
}

form.logout button {
  background: transparent;
  color: var(--accent);
  border: 0;
  padding: 0;
  font: inherit;
  cursor: pointer;
}

form.logout button:hover,
form.logout button:focus {
  text-decoration: underline;
}

code.digest {
  font-size: 0.85rem;
  overflow-wrap: anywhere;
}

.error-code {
  color: var(--muted);
  font-size: 0.85rem;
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


def _logout_form(csrf_token: str | None) -> str:
    if not csrf_token:
        return ""
    return (
        '<form class="logout" method="post" action="/ui/logout">'
        '<input type="hidden" name="csrf_token" value="'
        + esc(csrf_token)
        + '">'
        '<button type="submit">Sign out</button>'
        "</form>"
    )


def page_shell(
    *,
    title: str,
    body: str,
    subtitle: str = "",
    nav: bool = False,
    csrf_token: str | None = None,
    active: str = "",
) -> str:
    """Wrap rendered body HTML in the shared page shell."""

    links = ""
    if nav:
        def link(href: str, label: str, key: str) -> str:
            current = ' aria-current="page"' if active == key else ""
            return f'<a href="{href}"{current}>{label}</a>'

        links = (
            '<nav class="links" aria-label="Remote UI">'
            + link("/ui/", "Dashboard", "dashboard")
            + link("/ui/config", "Configuration", "config")
            + link("/ui/evidence", "Evidence", "evidence")
            + link("/ui/publication", "Publication", "publication")
            + _logout_form(csrf_token)
            + "</nav>"
        )
    subtitle_html = (
        f'<p class="subtitle">{esc(subtitle)}</p>' if subtitle else ""
    )
    return (
        "<!doctype html>"
        '<html lang="en">'
        "<head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{esc(title)} - Change Harness</title>"
        f'<link rel="stylesheet" href="{STYLESHEET_PATH}">'
        "</head>"
        "<body>"
        '<a class="skip-link" href="#main">Skip to content</a>'
        '<header class="site"><div class="bar">'
        "<strong>Change Harness Remote UI</strong>"
        f"{links}"
        "</div></header>"
        f'<main id="main" tabindex="-1"><h1>{esc(title)}</h1>{subtitle_html}{body}</main>'
        "</body>"
        "</html>"
    )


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
    """Render status values as labelled badges."""

    if not rows:
        return ""
    items = "".join(
        f'<div class="badge-row"><dt>{esc(label)}</dt>'
        f'<dd><span class="badge {_tone(value)}">{esc(value)}</span></dd>'
        "</div>"
        for label, value in rows
    )
    return f'<dl class="badges">{items}</dl>'


def evidence_list(
    items: Sequence[tuple[str, str | None, str, str]],
    *,
    empty_text: str = "No evidence is recorded yet.",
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
            meta.append(
                f'<span class="badge {_tone(status)}">{esc(status)}</span>'
            )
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
    empty_text: str = "No configuration values are available.",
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
        '<p class="muted">Read-only view. This page does not change '
        "configuration, approvals, or evidence.</p>"
    )


def publication_note() -> str:
    return (
        '<p class="muted">Read-only publication and evidence view. Status '
        "comes from injected control-plane data. This page cannot sign, mint "
        "a permit, authorize a merge, or change host state.</p>"
    )


def reasons_list(
    reasons: Sequence[str],
    *,
    empty_text: str = "No reasons are recorded.",
) -> str:
    """Render a bounded list of read-only decision reasons."""

    if not reasons:
        return f'<p class="empty">{esc(empty_text)}</p>'
    items = "".join(f"<li>{esc(reason)}</li>" for reason in reasons)
    return f'<ul class="reasons">{items}</ul>'


def login_body() -> str:
    return (
        '<div class="panel">'
        "<p>Sign in with GitHub to view this deployment's control-plane "
        "status, configuration, and evidence.</p>"
        '<p><a class="button" href="/ui/login/start">'
        "Continue with GitHub</a></p>"
        "</div>"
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
        '<p><a href="/ui/login">Return to sign in</a></p>'
        if login_link
        else ""
    )
    return (
        f'<div class="panel"><p>{esc(message)}</p>{code_html}'
        f"{link_html}</div>"
    )


__all__ = [
    "STYLESHEET",
    "STYLESHEET_PATH",
    "badges",
    "config_table",
    "error_body",
    "esc",
    "evidence_list",
    "facts",
    "login_body",
    "page_shell",
    "publication_note",
    "readonly_note",
    "reasons_list",
]
