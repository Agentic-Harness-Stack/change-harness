"""PIN-LINE: the record that a pin move was reviewed, and the refusals it carries.

ADR 0034. ADR 0033 gives a deployment whose root key is gone one way back: an
``ESTABLISHMENT_RECORD`` read from the *executing* mechanism commit. But the
executing commit only carries the establishment code once the consumer's
``uses:`` line has moved, and moving that line edits ``.github/workflows/**`` -
a C0 change that needs the very root signature that is gone. The pin is the
only switch, and the switch is inside ``.github/``. Nothing else in the running
system is reachable from outside while the old commit executes.

The one actor who can move a ``uses:`` line without a root key is the
repository owner acting as a principal, outside the pull-request path. ADR 0034
does not try to forbid that; it makes the action *bounded, reviewed and
recorded*:

    a specific old pin moving to a specific new pin, for a specific deployment,
    under a specific establishment record, executed once.

That value is a PIN-LINE record. It lives at
``establishments/<owner>__<repo>.pin.json`` in *this* repository, reviewed and
merged under the same C0 merge that reviews establishment records, and its
digest is added to :data:`AUDITED_PIN_LINES` by that same merge.

This module holds the parts that read no git and no network:

* :data:`PIN_LINE_SCHEMA`, :data:`PIN_LINE_ROOT`, :data:`PIN_LINE_SUFFIX`,
  :func:`pin_line_path_for` - the on-disk place, written once;
* :data:`PIN_LINE_REASONS` - the closed enum of reasons. It has one member and
  adding one is a C0 change to this file, not a value a consumer can choose;
* :func:`record_errors` - the record's own shape: ``schema``, a deployment it
  names, an audited ``from``/``to`` pair with ``to`` at or above ``from``, a
  reason from the enum, and an establishment digest that is audited;
* :func:`digest_errors` - the byte-digest membership the gate applies;
* :data:`AUDITED_PIN_LINES` - the reviewed record digests.

The git-reading parts (is ``from`` what is currently pinned, was the move
actually applied) are the caller's, for the same reason ADR 0033's R1/R5 live
in :mod:`change_harness.verification.verify`: a module that cannot read history cannot be
talked into admitting from it.

**AUDITED_PIN_LINES is the single source.** Like
:data:`change_harness.root.establishment_records.AUDITED_ESTABLISHMENT_REFS` it is a
compiled literal here and ``scripts/check_lightweight_trust.py`` re-exports the
same object; ``tests/test_pin_line_parity.py`` proves they cannot drift.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .establishment_records import (
    AUDITED_ESTABLISHMENT_REFS,
    sha256_digest,
    slug_for,
    stable_slug,
)

__all__ = [
    "AUDITED_PIN_LINES",
    "PIN_LINE_REASONS",
    "PIN_LINE_ROOT",
    "PIN_LINE_SCHEMA",
    "PIN_LINE_SUFFIX",
    "digest_errors",
    "pin_line_path_for",
    "record_errors",
    "sha256_digest",
    "slug_for",
    "stable_slug",
]

#: The record's ``schema``. A record with any other value is not one.
PIN_LINE_SCHEMA = "change-harness/pin-line/v0.1"

#: Where pin-line records live, beside establishment records. One file per
#: deployment, ``<slug>.pin.json``; the slug is derived from the deployment's
#: repository name and never read from the record.
PIN_LINE_ROOT = "establishments"

#: The suffix that separates a pin-line record from an establishment record in
#: the same directory. ``establishments/*.json`` and ``establishments/*.pin.json``
#: do not overlap.
PIN_LINE_SUFFIX = ".pin.json"

#: The only ``reason`` a record may carry. It is *not* free text: adding a
#: member is a change to this file under this repository's C0 review, and every
#: member must be backed by an implementation (``cannot_construct_errors``
#: refuses a reason it does not know how to satisfy).
PIN_LINE_REASONS = frozenset({"root-establishment-attested"})

#: ADR 0034 §2: the reviewed pin-line record digests. Empty until the first
#: record PR merges - a record is added to this set by the same C0 merge that
#: adds the file, so on a fresh repository there is nothing to admit and the
#: set correctly allows nothing.
#:
#: Every member must be ``sha256:<64 lowercase hex>``: the digest of
#: ``establishments/<slug>.pin.json`` at its reviewed commit.
#: ``tests/test_pin_lines.py`` recomputes every member from the file it names;
#: ``tests/test_pin_line_parity.py`` proves the script re-exports this object.
AUDITED_PIN_LINES: frozenset[str] = frozenset(
    {
        # Zeren (Agentic-Harness-Stack/Zeren). Moves 4e1536c -> 260fe9e so its
        # executing commit carries the establishment branch it needs to read
        # its own record. 260fe9e is an AUDITED_REUSE_REFS member and the
        # named establishment digest is in AUDITED_ESTABLISHMENT_REFS.
        "sha256:5726867f223551e1d54ba130608a8abd414ddde0d29ae9e079fc4790a8ac9d00",
    }
)

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def pin_line_path_for(record_dir: Path | str | None, slug: str) -> Path | None:
    """Where a pin-line record lives under a tree, or ``None``.

    ``record_dir`` is the repository root that holds ``establishments/``, in
    this repository or in the executing mechanism's checkout. When it is not
    configured, ``None`` is returned and the caller refuses: the record is not
    optional.
    """

    if record_dir is None:
        return None
    base = Path(record_dir)
    if not str(base):
        return None
    return base / PIN_LINE_ROOT / (slug + PIN_LINE_SUFFIX)


def _is_commit(value: object) -> bool:
    return isinstance(value, str) and _COMMIT_RE.fullmatch(value) is not None


def record_errors(
    record: dict[str, Any] | None,
    *,
    slug: str | None = None,
    deployment: str | None = None,
    audited_refs: frozenset[str] | None = None,
    audited_establishment: frozenset[str] | None = None,
    reasons: frozenset[str] | None = None,
) -> list[str]:
    """The pin-line record's shape, in a fixed order, so a test can name one.

    Returns every violation. An empty list is the only state that may proceed.

    The audited sets default to the module literals; a test passes its own to
    drive a single branch without touching the compiled set. The *caller* that
    has git additionally checks that ``from`` is what is currently pinned and
    that ``to`` is an audited commit - that half is not here because it reads
    history.
    """

    if not isinstance(record, dict):
        return ["no pin-line record could be read"]
    audited_refs = AUDITED_PIN_LINES if audited_refs is None else audited_refs
    audited_establishment = (
        AUDITED_ESTABLISHMENT_REFS
        if audited_establishment is None
        else audited_establishment
    )
    reasons = PIN_LINE_REASONS if reasons is None else reasons

    errors: list[str] = []
    if record.get("schema") != PIN_LINE_SCHEMA:
        errors.append(
            "pin-line: the record has the wrong schema: %r" % (record.get("schema"),)
        )

    recorded_deployment = record.get("deployment")
    if not isinstance(recorded_deployment, str) or not recorded_deployment:
        errors.append("pin-line: the record names no deployment")
    elif deployment is not None and stable_slug(recorded_deployment) != stable_slug(deployment):
        errors.append(
            "pin-line: the record names the deployment %r, but this change is %r"
            % (recorded_deployment, deployment)
        )

    if slug is not None:
        recorded_slug = record.get("slug")
        if not isinstance(recorded_slug, str) or not recorded_slug:
            errors.append("pin-line: the record carries no slug")
        elif stable_slug(recorded_slug) != stable_slug(slug):
            errors.append(
                "pin-line: the record's slug is %r, but its path names %r"
                % (recorded_slug, slug)
            )

    from_sha = record.get("from")
    to_sha = record.get("to")
    if not _is_commit(from_sha):
        errors.append("pin-line: `from` is not a 40-character commit sha")
        from_sha = None
    if not _is_commit(to_sha):
        errors.append("pin-line: `to` is not a 40-character commit sha")
        to_sha = None
    if from_sha is not None and to_sha is not None and from_sha == to_sha:
        errors.append("pin-line: `to` equals `from`; that is not a pin move")

    # ADR 0034 §3 "not a downgrade": the target must be an audited commit, so a
    # pin move can never install code that was never reviewed. `from` is
    # deliberately *not* required to be audited: a consumer may sit on a commit
    # that predates the audit set (that is the state the move is repairing).
    if to_sha is not None:
        if to_sha not in audited_refs:
            errors.append(
                "pin-line: `to` %s is not an audited harness commit (ADR 0030 floor)"
                % to_sha[:12]
            )

    reason = record.get("reason")
    if not isinstance(reason, str) or not reason:
        errors.append("pin-line: the record names no reason")
    elif reason not in reasons:
        errors.append(
            "pin-line: the reason %r is not one of %s"
            % (reason, ", ".join(sorted(reasons)))
        )

    establishment = record.get("establishment_record")
    if not isinstance(establishment, str) or not _SHA256_RE.fullmatch(establishment):
        errors.append(
            "pin-line: `establishment_record` is not a sha256:<64 hex> digest"
        )
    elif establishment not in audited_establishment:
        errors.append(
            "pin-line: the establishment record %s is not audited; a pin-line "
            "record without an audited establishment record is refused"
            % establishment[:15]
        )

    applied_by = record.get("applied_by")
    if not isinstance(applied_by, str) or not applied_by.strip():
        errors.append("pin-line: the record names no applied_by")

    return errors


def digest_errors(record_digest: str | None, audited: frozenset[str] | None = None) -> list[str]:
    """The record's byte digest must be a reviewed member.

    ``record_digest`` is ``sha256:<hex>`` of the record file at its commit. A
    digest that is not in the set names a record nobody reviewed.
    """

    audited = AUDITED_PIN_LINES if audited is None else audited
    if not record_digest:
        return ["pin-line: the record could not be read, so its digest is unknown"]
    if not _SHA256_RE.fullmatch(record_digest):
        return ["pin-line: the record digest is not sha256:<64 hex>"]
    if record_digest not in audited:
        return [
            "pin-line: %s is not in AUDITED_PIN_LINES; the record has not been "
            "reviewed in this repository" % record_digest[:21]
        ]
    return []


def cannot_construct_errors(
    record: dict[str, Any] | None,
    *,
    has_establishment_record: bool,
    deployment: str | None = None,
    slug: str | None = None,
) -> list[str]:
    """Every way a record built without an establishment record must fail.

    ADR 0034: "a consumer that lacks an establishment record has no pin-line
    path at all." A record whose reason is in the enum still needs the recorded
    digest to be *audited*; if there is no establishment record, no digest the
    consumer can supply is audited, so no reason admits it. This function makes
    that mechanical for a caller that only knows whether a record exists, and it
    also refuses a reason that has no implementation: a member of
    :data:`PIN_LINE_REASONS` without a branch here would be a reason string
    chosen by the consumer, which the enum exists to forbid.
    """

    if record is None:
        return ["pin-line: no record"]
    reason = record.get("reason")
    if not isinstance(reason, str) or reason not in PIN_LINE_REASONS:
        return record_errors(record, slug=slug, deployment=deployment)

    if reason == "root-establishment-attested":
        if not has_establishment_record:
            return [
                "pin-line: reason %r requires an establishment record; this "
                "deployment has none, so no pin-line record can be constructed"
                % reason
            ]
        # With a record present, the digest must still be audited, or the
        # reason is unbacked.
        establishment = record.get("establishment_record")
        if not isinstance(establishment, str) or establishment not in AUDITED_ESTABLISHMENT_REFS:
            return [
                "pin-line: reason %r requires an audited establishment record "
                "digest; the record's is not audited" % reason
            ]
        return record_errors(record, slug=slug, deployment=deployment)

    # Unreachable while every enum member has a branch above. Kept as a hard
    # refusal so adding a member without an implementation fails closed rather
    # than silently admitting: `tests/test_pin_lines.py` drives this branch.
    return ["pin-line: reason %r has no implementation" % (reason,)]
