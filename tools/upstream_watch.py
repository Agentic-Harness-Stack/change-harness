#!/usr/bin/env python3
"""Read-only upstream watch for active pins.

For every entry in ``upstream/pins.yaml`` this tool reports expiry, stale
verification, a newer release, published security advisories since the last
verification, and archived upstreams. It does not bump a pin, open a PR, or
authorise a merge; the output is a task list for the next review.

Examples::

    python3 tools/upstream_watch.py --root .
    python3 tools/upstream_watch.py --root . --json
    python3 tools/upstream_watch.py --root . --fail-on-issues
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, UTC
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_PINS = Path(__file__).resolve().parents[1] / "upstream" / "pins.yaml"
REPORT_SCHEMA = "change-harness/upstream-watch-report/v0.1"

_FIELDS = {
    "id",
    "repo",
    "seam",
    "kind",
    "channel",
    "status",
    "version",
    "ref",
    "digest",
    "license",
    "owner",
    "last_verified",
    "expires",
    "compatibility_key",
    "trusted_path",
    "notes",
}


class WatchError(ValueError):
    """The pin file or GitHub response is not usable."""


@dataclass(frozen=True)
class Pin:
    id: str
    repo: str
    kind: str
    channel: str
    status: str
    version: str
    ref: str
    last_verified: date | None
    expires: date | None
    notes: str = ""


@dataclass(frozen=True)
class PinState:
    latest_tag: str = ""
    latest_published: str = ""
    latest_url: str = ""
    archived: bool = False
    pushed_at: str = ""
    advisories: tuple[Mapping[str, Any], ...] = ()
    error: str = ""


@dataclass(frozen=True)
class Finding:
    pin_id: str
    repo: str
    code: str
    severity: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "pin": self.pin_id,
            "repo": self.repo,
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }


def _strip(value: str) -> str:
    return value.strip().strip("\"'")


def _parse_date(value: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def parse_pins(text: str) -> list[Pin]:
    entries: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    in_upstreams = False
    for raw in text.splitlines():
        if raw.strip() == "upstreams:":
            in_upstreams = True
            continue
        if not in_upstreams:
            continue
        if raw.startswith("  - "):
            if current is not None:
                entries.append(current)
            rest = raw[4:].strip()
            current = {}
            if ":" in rest:
                key, value = rest.split(":", 1)
                current[key.strip()] = _strip(value)
            continue
        if current is None:
            continue
        if not raw.startswith("    ") or raw.startswith("      "):
            continue
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        if key in _FIELDS:
            value = _strip(value)
            if value in (">", "|"):
                continue
            current[key] = value
    if current is not None:
        entries.append(current)

    pins: list[Pin] = []
    for entry in entries:
        if not entry.get("id") or not entry.get("repo"):
            raise WatchError("each pin needs id and repo")
        pins.append(
            Pin(
                id=entry["id"],
                repo=entry["repo"],
                kind=entry.get("kind", ""),
                channel=entry.get("channel", ""),
                status=entry.get("status", ""),
                version=entry.get("version", ""),
                ref=entry.get("ref", ""),
                last_verified=_parse_date(entry.get("last_verified", "")),
                expires=_parse_date(entry.get("expires", "")),
                notes=entry.get("notes", ""),
            )
        )
    return pins


def _gh_json(gh: str, args: Sequence[str], timeout: int) -> tuple[Any, str]:
    completed = subprocess.run(
        [gh, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if completed.returncode != 0:
        return None, (completed.stderr or completed.stdout or "gh api failed").strip()
    try:
        return json.loads(completed.stdout), ""
    except json.JSONDecodeError as exc:
        return None, f"gh api returned non-JSON: {exc}"


def fetch_state(pin: Pin, gh: str = "gh", timeout: int = 30) -> PinState:
    if shutil.which(gh) is None:
        raise WatchError(f"{gh} is not available")
    repo, _ = _gh_json(gh, ["api", f"repos/{pin.repo}"], timeout)
    archived = bool(repo.get("archived")) if isinstance(repo, Mapping) else False
    pushed_at = str(repo.get("pushed_at") or "") if isinstance(repo, Mapping) else ""

    latest_tag = ""
    latest_published = ""
    latest_url = ""
    error = ""
    if pin.kind != "api":
        release, release_error = _gh_json(
            gh, ["api", f"repos/{pin.repo}/releases/latest"], timeout
        )
        if isinstance(release, Mapping) and release.get("tag_name"):
            latest_tag = str(release["tag_name"])
            latest_published = str(release.get("published_at") or "")
            latest_url = str(release.get("html_url") or "")
        else:
            tags, tag_error = _gh_json(
                gh, ["api", f"repos/{pin.repo}/tags?per_page=1"], timeout
            )
            if isinstance(tags, list) and tags and isinstance(tags[0], Mapping):
                latest_tag = str(tags[0].get("name") or "")
            elif release_error or tag_error:
                error = (release_error or tag_error).splitlines()[0][:300]

    advisories: tuple[Mapping[str, Any], ...] = ()
    if pin.kind != "api":
        raw_advisories, _ = _gh_json(
            gh,
            ["api", f"repos/{pin.repo}/security-advisories?state=published&per_page=10"],
            timeout,
        )
        if isinstance(raw_advisories, list):
            advisories = tuple(
                item for item in raw_advisories if isinstance(item, Mapping)
            )
    return PinState(
        latest_tag=latest_tag,
        latest_published=latest_published,
        latest_url=latest_url,
        archived=archived,
        pushed_at=pushed_at,
        advisories=advisories,
        error=error,
    )


def _normalise_tag(value: str) -> str:
    value = value.strip()
    return value[1:] if value.startswith("v") else value


def evaluate_pin(pin: Pin, state: PinState, today: date, stale_days: int = 90) -> list[Finding]:
    findings: list[Finding] = []

    def add(code: str, severity: str, message: str) -> None:
        findings.append(Finding(pin.id, pin.repo, code, severity, message))

    if pin.expires is not None:
        if pin.expires < today:
            add("pin-expired", "error", f"pin expired on {pin.expires.isoformat()}")
        elif (pin.expires - today).days <= 30:
            add("pin-expiring", "warning", f"pin expires on {pin.expires.isoformat()}")
    if pin.last_verified is not None and (today - pin.last_verified).days > stale_days:
        add(
            "verification-stale",
            "warning",
            f"last verified {pin.last_verified.isoformat()} (>{stale_days} days)",
        )
    if pin.kind != "api" and state.latest_tag:
        pinned = pin.ref or pin.version
        if pinned and _normalise_tag(state.latest_tag) != _normalise_tag(pinned):
            add(
                "update-available",
                "warning",
                f"pinned {pinned or '?'} but latest tag is {state.latest_tag}",
            )
    if state.archived:
        add("upstream-archived", "error", "upstream repository is archived")
    if state.error:
        add("release-unknown", "warning", state.error)
    verified = pin.last_verified
    if pin.kind != "api" and verified is not None:
        for advisory in state.advisories:
            published_text = str(advisory.get("published_at") or "")
            published = _parse_date(published_text[:10])
            if published is not None and published > verified:
                identifier = str(advisory.get("ghsa_id") or advisory.get("cve_id") or "advisory")
                summary = str(advisory.get("summary") or "").strip()
                add(
                    "security-advisory",
                    "error",
                    f"{identifier} published {published.isoformat()}: {summary[:160]}",
                )
    return findings


def _summary(findings: Sequence[Finding]) -> dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for finding in findings:
        counts[finding.severity] = counts.get(finding.severity, 0) + 1
    return counts


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_markdown(
    pins: Sequence[Pin],
    states: Mapping[str, PinState],
    findings: Sequence[Finding],
    today: date,
) -> str:
    lines = [
        "# Upstream watch",
        "",
        f"- Date: {today.isoformat()}",
        f"- Pins: {len(pins)}",
        f"- Findings: {len(findings)} ({_summary(findings).get('error', 0)} error, {_summary(findings).get('warning', 0)} warning)",
        "",
        "| Pin | Repo | Channel | Expires | Latest | Findings |",
        "|---|---|---|---|---|---|",
    ]
    for pin in pins:
        state = states.get(pin.id, PinState())
        pin_findings = [f for f in findings if f.pin_id == pin.id]
        lines.append(
            "| {id} | {repo} | {channel} | {expires} | {latest} | {findings} |".format(
                id=_cell(pin.id),
                repo=_cell(pin.repo),
                channel=_cell(pin.channel),
                expires=pin.expires.isoformat() if pin.expires else "-",
                latest=_cell(state.latest_tag or "-"),
                findings=_cell(
                    "; ".join(f"{f.severity}:{f.code}" for f in pin_findings) or "-"
                ),
            )
        )
    if findings:
        lines.extend(["", "## Details", ""])
        for finding in findings:
            lines.append(
                f"- **{finding.severity}** `{finding.pin_id}` `{finding.code}`: {finding.message}"
            )
    lines.append("")
    return "\n".join(lines)


def report_json(
    pins: Sequence[Pin],
    states: Mapping[str, PinState],
    findings: Sequence[Finding],
    today: date,
) -> dict[str, Any]:
    return {
        "schema": REPORT_SCHEMA,
        "date": today.isoformat(),
        "summary": {
            "pins": len(pins),
            "findings": len(findings),
            **{f"severity_{key}": value for key, value in _summary(findings).items()},
        },
        "pins": [
            {
                "id": pin.id,
                "repo": pin.repo,
                "kind": pin.kind,
                "channel": pin.channel,
                "status": pin.status,
                "version": pin.version,
                "ref": pin.ref,
                "last_verified": pin.last_verified.isoformat() if pin.last_verified else "",
                "expires": pin.expires.isoformat() if pin.expires else "",
                "latest_tag": states.get(pin.id, PinState()).latest_tag,
                "archived": states.get(pin.id, PinState()).archived,
            }
            for pin in pins
        ],
        "findings": [finding.as_dict() for finding in findings],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--pins", type=Path, default=None)
    parser.add_argument("--today", type=date.fromisoformat, default=None)
    parser.add_argument("--stale-days", type=int, default=90)
    parser.add_argument("--gh", default="gh", help="path to the GitHub CLI (default: gh)")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--fail-on-issues",
        action="store_true",
        help="exit 1 when an error-severity finding is present",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    pins_path = args.pins or (root / "upstream" / "pins.yaml")
    try:
        pins = parse_pins(pins_path.read_text(encoding="utf-8"))
        states: dict[str, PinState] = {}
        findings: list[Finding] = []
        today = args.today or date.today()
        for pin in pins:
            state = fetch_state(pin, gh=args.gh)
            states[pin.id] = state
            findings.extend(evaluate_pin(pin, state, today, args.stale_days))
        if args.json:
            output = json.dumps(report_json(pins, states, findings, today), indent=2, sort_keys=True) + "\n"
        else:
            output = render_markdown(pins, states, findings, today)
        if args.out is not None:
            args.out.write_text(output, encoding="utf-8")
        else:
            sys.stdout.write(output)
        if args.fail_on_issues and any(f.severity == "error" for f in findings):
            sys.stderr.write("upstream watch: error-severity findings present\n")
            return 1
        return 0
    except (OSError, WatchError) as exc:
        sys.stderr.write(f"upstream watch: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
