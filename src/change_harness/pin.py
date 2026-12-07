"""The consumer-side half of ADR 0034: ``ch pin apply``.

ADR 0034 §2A. The pin-line record is reviewed in *this* repository; the move it
describes is performed by the deployment's owner, once, in the consumer's tree.
This module is the tool that performs it. It is explicitly **not the security
boundary** - the owner can edit YAML by hand - it is convenience and
typo-prevention: it never invents a ``to``, it refuses a move that does not
match the record, and it refuses an actor who is not the recorded one.

What it does, in order, each a refusal:

1. read the record; refuse if it is not a record (shape, via
   :func:`pin_lines.record_errors`);
2. refuse a ``reason`` outside :data:`pin_lines.PIN_LINE_REASONS`;
3. refuse when the consumer's current ``uses:`` line is not the record's
   ``from`` - a record is a single-use value, and re-applying it (or moving
   from a different pin) needs a new record;
4. refuse a ``to`` that is not in this repository's ``AUDITED_REUSE_REFS``
   (compiled in the record's own commit) - the "not a downgrade" clause;
5. refuse an ``actor`` that is not the record's ``applied_by``;
6. write exactly the ``to`` sha into each pinned ``uses:`` line, and write the
   record digest into ``root/lightweight-policy.json`` as ``pin_line`` so later
   readers (:func:`check_lightweight_trust._validate_pin_line`) can check it;
7. print the commit sha surface for write-back.

The caller passes every ambient fact (actor login, audited refs, paths) so this
module reads only the files it is given.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import pin_lines

#: The two caller workflows a pin move may touch. The record names ``from``/``to``
#: for the harness commit; these are the files whose ``uses:`` line carries it.
PINNED_WORKFLOWS = (
    ".github/workflows/change-harness-pr.yml",
    ".github/workflows/change-harness-verdict.yml",
)

#: Where a consumer carries the applied record's digest so later readers can
#: reconstruct ``record -> audit -> pin`` from git alone (ADR 0034 §3).
MARKER_POLICY = "root/lightweight-policy.json"

_USES_RE = re.compile(
    r"^(?P<prefix>\s*-?\s*uses:\s*)"
    r"(?P<repo>Agentic-Harness-Stack/change-harness)/"
    r"(?P<workflow>(?:\.github/workflows/)?[^\s@]+)"
    r"@(?P<ref>[0-9a-f]{40}|[^\s#]+)"
    r"(?P<rest>\s*(#.*)?)$"
)


@dataclass(frozen=True)
class ApplyResult:
    """What ``ch pin apply`` decided. ``ok`` is the only state that writes."""

    ok: bool
    errors: list[str] = field(default_factory=list)
    writes: dict[str, str] = field(default_factory=dict)
    record_digest: str | None = None
    pin: str | None = None


def _read_uses(text: str) -> list[re.Match[str]]:
    # One match per line, with the filter and the value taken from the same
    # call: two calls let the type checker see `Match | None` because it cannot
    # know the second returns what the first did.
    found: list[re.Match[str]] = []
    for line in text.splitlines():
        match = _USES_RE.match(line)
        if match is not None:
            found.append(match)
    return found


def _current_pin(root: Path) -> tuple[str | None, list[str]]:
    """The commit presently pinned across the two workflows, or a refusal.

    A tree whose two workflows disagree is not a state a single record can move,
    so it is refused rather than guessed.
    """

    seen: set[str] = set()
    for relative in PINNED_WORKFLOWS:
        path = root / relative
        if not path.is_file():
            return None, ["pin-line: %s is missing" % relative]
        matches = _read_uses(path.read_text(encoding="utf-8"))
        if not matches:
            return None, [
                "pin-line: %s carries no change-harness `uses:` line to move"
                % relative
            ]
        for match in matches:
            seen.add(match.group("ref"))
    if len(seen) != 1:
        return None, [
            "pin-line: the workflows pin more than one commit (%s); a record "
            "moves a single pin" % ", ".join(sorted(seen))
        ]
    return seen.pop(), []


def apply_record(
    root: Path,
    record: dict[str, Any] | None,
    *,
    actor: str,
    audited_refs: frozenset[str],
    audited_establishment: frozenset[str] | None = None,
    slug: str | None = None,
    dry_run: bool = False,
) -> ApplyResult:
    """Apply ``record`` to ``root``'s pinned workflows, or refuse.

    Never writes when any refusal fires. ``dry_run`` computes the same refusals
    and the same writes but touches nothing, for a reviewer to see.
    """

    root = Path(root)
    errors = pin_lines.record_errors(
        record,
        slug=slug,
        audited_refs=audited_refs,
        audited_establishment=audited_establishment,
    )
    if errors:
        return ApplyResult(ok=False, errors=errors)
    if record is None:  # record_errors returns non-empty for None; belt-and-braces.
        return ApplyResult(ok=False, errors=["pin-line: no record"])

    reason = record.get("reason")
    if reason not in pin_lines.PIN_LINE_REASONS:
        return ApplyResult(
            ok=False,
            errors=["pin-line: reason %r is not one of %s"
                    % (reason, ", ".join(sorted(pin_lines.PIN_LINE_REASONS)))],
        )

    from_sha = record["from"]
    to_sha = record["to"]

    current, current_errors = _current_pin(root)
    if current_errors:
        return ApplyResult(ok=False, errors=current_errors)
    if current != from_sha:
        return ApplyResult(
            ok=False,
            errors=[
                "pin-line: the record moves %s -> %s, but the tree currently "
                "pins %s; a record is a single-use value" % (from_sha[:12], to_sha[:12], str(current)[:12])
            ],
        )

    if to_sha not in audited_refs:
        return ApplyResult(
            ok=False,
            errors=["pin-line: `to` %s is not an audited harness commit" % to_sha[:12]],
        )

    applied_by = record.get("applied_by")
    if not isinstance(actor, str) or not actor.strip() or actor != applied_by:
        return ApplyResult(
            ok=False,
            errors=[
                "pin-line: the acting account %r is not the record's applied_by %r"
                % (actor, applied_by)
            ],
        )

    writes: dict[str, str] = {}
    for relative in PINNED_WORKFLOWS:
        path = root / relative
        original = path.read_text(encoding="utf-8")
        lines = original.splitlines(keepends=True)
        changed = False
        for index, line in enumerate(lines):
            match = _USES_RE.match(line.rstrip("\r\n"))
            if match is None:
                continue
            if match.group("ref") != from_sha:
                # _current_pin already refused a disagreement, so this cannot
                # happen for a passing tree; keep it as a guard.
                return ApplyResult(
                    ok=False,
                    errors=["pin-line: %s pins %s, not %s"
                            % (relative, match.group("ref"), from_sha[:12])],
                )
            rebuilt = (
                match.group("prefix")
                + match.group("repo") + "/" + match.group("workflow")
                + "@" + to_sha
                + match.group("rest")
            )
            ending = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
            lines[index] = rebuilt + ending
            changed = True
        if not changed:
            return ApplyResult(ok=False, errors=["pin-line: %s was not rewritten" % relative])
        writes[relative] = "".join(lines)

    record_digest = record.get("_digest")
    if not isinstance(record_digest, str):
        # No byte digest supplied (a direct caller). Hash the record without
        # any injected ``_digest`` key so the value is not self-referential.
        clean = {k: v for k, v in record.items() if k != "_digest"}
        record_digest = pin_lines.sha256_digest(
            json.dumps(clean, sort_keys=True).encode("utf-8")
        )

    marker_path = root / MARKER_POLICY
    if marker_path.is_file():
        document = json.loads(marker_path.read_text(encoding="utf-8-sig"))
        if isinstance(document, dict):
            document["pin_line"] = record_digest
            writes[MARKER_POLICY] = json.dumps(document, indent=2) + "\n"
        else:
            return ApplyResult(
                ok=False,
                errors=["pin-line: %s is not a JSON object" % MARKER_POLICY],
            )

    if not dry_run:
        for relative, content in writes.items():
            (root / relative).write_text(content, encoding="utf-8")

    return ApplyResult(
        ok=True,
        writes=dict(writes),
        record_digest=record_digest,
        pin=to_sha,
    )
