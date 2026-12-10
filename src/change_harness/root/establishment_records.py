"""ESTABLISHMENT_RECORD: an establishment admitted from a record outside the PR.

ADR 0033. Zeren's state - the key existed, signed a policy seal once, the
private half is gone, and the ledger predates ``root_key_id`` - is admitted by
none of the four existing paths. This module is the fifth credential:

    an establishment record reviewed in *this* repository, read from the
    executing commit, matched against anchors derived from both trees, with
    the ledger as a falsifier rather than a proof.

What the pull request declares is only a pointer. It names the two
fingerprints and the ``known_use`` it relies on; the record itself, the
reviewed digest set, and the attester live outside the tree being admitted. The
pull request must not be able to make the record true.

This module holds the plumbing that has no business reading git:

* :data:`RECORD_SCHEMA`, :data:`RECORD_ROOT`, and :func:`record_path_for` - the
  one place the on-disk location and slug are written down;
* :func:`facts_digest` / :func:`ledger_facts` - the ledger *shape* fingerprint a
  record fixes at adoption time, and the comparison a later ledger is held to;
* :func:`record_errors` - R3, the record's own shape and both fingerprints;
* :func:`known_use_errors` - R2's ``known_use`` half, against the base tree's
  sealed bundle;
* :data:`AUDITED_ESTABLISHMENT_REFS` - the reviewed record digests.

The rules that need the *history* of the base checkout - R1's
one-installation commit bound and R5's post-adoption ledger walk - live in
:mod:`change_harness.verification.verify`, because that is the only module that runs git.
That split is deliberate and is the same one ADR 0029 uses: a module that
cannot read history cannot be talked into admitting from it.

**AUDITED_ESTABLISHMENT_REFS is the single source.** It is a compiled literal
in this module (src/), and ``scripts/check_lightweight_trust.py`` imports it
back rather than keeping a second copy. ADR 0033 §1 asks for exactly that: one
literal, one source, with a parity test
(``tests/test_establishment_record_parity.py``) proving the script and this
module cannot drift.

Each member is the SHA-256 of a file under :data:`RECORD_ROOT`, named by the
record's slug, at the commit that carries it. The value is deliberately the
*digest of an observed byte string* rather than anything the record says about
itself: a record cannot add itself to the set (that is a C0 change to this
repository, under this repository's root, a different secret from the
deployment's), and it cannot substitute another file without the digest
drifting (ADR 0033 A1, A4).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

#: The record's ``schema``. A record with any other value is not one.
RECORD_SCHEMA = "change-harness/root-establishment/v0.1"

#: Where records live in this repository, and in the executing commit's tree.
#: One file per deployment, ``<slug>.json``; the slug is derived from the
#: deployment's repository name and never read from the record.
RECORD_ROOT = "establishments"

#: The only ``state`` a record may claim. It is *not* ``unused`` (that is
#: ``RETIREMENT_WITHOUT_KEY``, proven) and *not* ``never-held`` (that is G3,
#: proven). It says what it does not prove: the key is believed unused since
#: its last signature, and a human asserted it.
STATE_BELIEVED_UNUSED = "believed-unused-since-last-signature"

#: The two artifact names a ``known_use`` entry may name. Anything else is not
#: the policy seal the base tree can be measured against, so it cannot be
#: checked - and an unchecked ``known_use`` is the loophole the field exists to
#: close (ADR 0033 §2).
KNOWN_USE_ARTIFACTS = ("root/lightweight-policy.bundle", "root/trust-policy.bundle")

#: ADR 0033 §1 / §"relationship to ADR 0030": the reviewed record digests.
#: Empty until the first adoption PR merges - a record is added to this set by
#: the same C0 merge that adds the file, so on an empty repository there is
#: nothing to admit and the set correctly allows nothing.
#
#: Every member must be ``sha256:<64 lowercase hex>``: the digest of the file
#: ``establishments/<slug>.json`` at its reviewed commit.
#: ``tests/test_check_lightweight_trust.py`` recomputes every member from the
#: file it names; ``tests/test_establishment_record_parity.py`` proves the
#: script re-exports this exact object.
AUDITED_ESTABLISHMENT_REFS: frozenset[str] = frozenset(
    {
        # Zeren (Agentic-Harness-Stack/Zeren). Its declared root
        # ``zeren-root-2026-11`` sealed one policy at ``daabecbc`` and its
        # private half is gone; the ledger cannot speak (36 events, none with
        # ``root_key_id``). ADR 0033 adoption record, reviewed with the same
        # C0 merge that adds the file.
        "sha256:7b7bb8baa214f7ec6b359e715cb80fa4403fe6e5aaf208847f83e79a4643888d",
    }
)

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def sha256_digest(data: bytes) -> str:
    """``sha256:<hex>`` of ``data``, the form the set stores."""

    return "sha256:" + hashlib.sha256(data).hexdigest()


def slug_for(repository: str) -> str | None:
    """``<owner>__<repo>`` for a resolved ``owner/name``, or ``None``.

    The slug *is* the path (ADR 0033 A6): a record that names a different
    deployment lives under a different name, and R4's digest therefore names a
    different file. A repository string that is not exactly ``owner/name`` with
    no path traversal resolves to ``None`` and is refused by the caller.
    """

    if not isinstance(repository, str):
        return None
    owner, sep, name = repository.partition("/")
    if not sep or not owner or not name:
        return None
    if "/" in name or "\\" in owner or "\\" in name:
        return None
    if owner in (".", "..") or name in (".", ".."):
        return None
    if any(character in owner + name for character in ("\x00",)):
        return None
    return "%s__%s" % (owner, name)


def stable_slug(value: str) -> str:
    """The comparison form of a slug: lowercase, separators normalised.

    A deployment resolves its own name from ``change-harness.yaml`` and R3
    compares it to the record's slug. GitHub repository names are
    case-insensitive, so ``Agentic-Harness-Stack/change-harness`` and the
    matching slug must compare equal to the recorded one regardless of the
    casing each side happens to carry. This only normalises case and repeated
    separators; it never substitutes one deployment's name for another's.
    """

    lowered = str(value).strip().lower()
    lowered = re.sub(r"[^a-z0-9_.-]+", "_", lowered)
    return re.sub(r"_{2,}", "__", lowered)


def record_path_for(record_dir: Path | str | None, slug: str) -> Path | None:
    """Where a record lives under the executing tree, or ``None``.

    ``record_dir`` is ``$GITHUB_ACTION_PATH`` - the executing mechanism's
    checkout - never the base tree and never the head tree (ADR 0033 §1). When
    the mechanism directory is not configured, ``None`` is returned and the
    caller refuses: the record is not optional.
    """

    if record_dir is None:
        return None
    base = Path(record_dir)
    if not str(base):
        return None
    return base / RECORD_ROOT / (slug + ".json")


def load_record(path: Path | None) -> dict[str, Any] | None:
    """Parse a record file, or ``None``. Shape is checked by the caller."""

    if path is None or not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _normalise_fingerprint(fingerprint: object) -> str | None:
    """The hex digest a fingerprint names, however it was written.

    Mirrors ``root_establishment._normalise`` so the two modules cannot compare
    a colon-separated fingerprint differently from a bare one. Imported rather
    than copied below; the helper here exists to keep this module importable
    without a cycle.
    """

    from . import root_establishment

    return root_establishment._normalise(fingerprint)


def record_errors(
    record: dict[str, Any] | None,
    *,
    outgoing: str | None,
    incoming: str | None,
    repository: str | None,
    deployment: str | None,
    slug: str,
) -> list[str]:
    """R3: the record's shape, both anchors, and its own identity.

    ``outgoing`` and ``incoming`` are the anchors *derived from the two trees*
    by the caller; nothing here reads what the record says about itself as
    evidence. A record for another deployment's key matches ``outgoing``
    nowhere (ADR 0033 A2).

    Returns every violation, in a fixed order, so a test can name the specific
    one it mutated. An empty list is the only state that may proceed.
    """

    if not isinstance(record, dict):
        return ["no establishment record could be read"]
    errors: list[str] = []
    if record.get("schema") != RECORD_SCHEMA:
        errors.append(
            "the establishment record has the wrong schema: %r"
            % (record.get("schema"),))

    claim = record.get("claim")
    if not isinstance(claim, dict):
        errors.append("the establishment record carries no claim object")
        claim = {}

    recorded_out = _normalise_fingerprint(
        (claim.get("outgoing") or {}).get("fingerprint")
        if isinstance(claim.get("outgoing"), dict) else None)
    recorded_in = _normalise_fingerprint(
        (claim.get("incoming") or {}).get("fingerprint")
        if isinstance(claim.get("incoming"), dict) else None)
    expected_out = _normalise_fingerprint(outgoing)
    expected_in = _normalise_fingerprint(incoming)

    if not expected_out:
        errors.append("R3: the base tree pins no root, so there is no outgoing anchor")
    elif recorded_out != expected_out:
        errors.append(
            "R3: the record retires %s, but the base tree pins %s"
            % (str(recorded_out)[:17], expected_out[:17]))
    if not expected_in:
        errors.append("R3: the head tree pins no root, so there is no incoming anchor")
    elif recorded_in != expected_in:
        errors.append(
            "R3: the record installs %s, but the pull request installs %s"
            % (str(recorded_in)[:17], expected_in[:17]))
    if recorded_out is not None and recorded_out == recorded_in:
        errors.append("R3: the record installs the key it retires")

    if claim.get("state") != STATE_BELIEVED_UNUSED:
        errors.append(
            "R3: the record's state is %r; only %r may be admitted here"
            % (claim.get("state"), STATE_BELIEVED_UNUSED))

    if not isinstance(record.get("deployment"), str) or not record.get("deployment"):
        errors.append("R3: the record names no deployment")
    elif deployment is not None and record.get("deployment") != deployment:
        errors.append(
            "R3: the record names the deployment %r, but this pull request is "
            "%r" % (record.get("deployment"), deployment))
    recorded_repository = record.get("repository")
    if not isinstance(recorded_repository, str) or not recorded_repository:
        errors.append("R3: the record names no repository")
    elif repository is not None and stable_slug(recorded_repository) != stable_slug(repository):
        errors.append(
            "R3: the record names the repository %r, but this change is in %r"
            % (recorded_repository, repository))

    recorded_slug = record.get("slug")
    if not isinstance(recorded_slug, str) or not recorded_slug:
        errors.append("R3: the record carries no slug")
    elif stable_slug(recorded_slug) != stable_slug(slug):
        errors.append(
            "R3: the record's slug is %r, but its path names %r"
            % (recorded_slug, slug))
    return errors


def ledger_facts(events: list[tuple[int, dict[str, Any], str]]) -> list[dict[str, Any]]:
    """The ledger *shape* a record's ``facts_digest`` fixes.

    ADR 0033 §2: the ordered ``(seq, base_sha, result_tree_sha, merge_commit_sha)``
    triples, and for each, whether ``root_key_id`` was present and what it said.
    It is not the whole ledger, it is not signed, and it is not a proof - it is a
    fingerprint of what was true when the claim was made, so a later "nothing
    happened since" can be *falsified* by any event the deployment appends.

    Every event the reader can see is listed, silently-empty lines included in
    neither (``parse_events`` already drops them). A record that enumerated a
    prefix and a ledger that now carries more reads as the prefix still true
    plus new events - which is exactly what :func:`ledger_after_adoption_errors`
    needs to tell apart.
    """

    facts: list[dict[str, Any]] = []
    for seq, event, _line in events:
        if "root_key_id" in event:
            root_key_id: Any = event.get("root_key_id")
        else:
            root_key_id = None
        facts.append({
            "seq": int(seq),
            "base_sha": event.get("base_sha"),
            "result_tree_sha": event.get("result_tree_sha"),
            "merge_commit_sha": event.get("merge_commit_sha"),
            "root_key_id": root_key_id,
        })
    return facts


def facts_digest(events: list[tuple[int, dict[str, Any], str]]) -> str:
    """``sha256:`` of the canonical form of :func:`ledger_facts`."""

    facts = ledger_facts(events)
    canonical = json.dumps(facts, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False).encode("utf-8")
    return sha256_digest(canonical)


def recorded_facts(record: dict[str, Any] | None) -> list[dict[str, Any]] | None:
    """The fact triples a record's ``ledger.facts`` carries, or ``None``.

    The record may carry the enumeration itself under ``ledger.facts`` in
    addition to its digest, so a verifier does not have to reconstruct the
    enumeration from a hash. When it does, this validates each entry has the
    four fields the comparison needs. ``None`` means "the record did not carry
    them", which the caller refuses rather than guessing: R5 cannot check a
    digest against a ledger it cannot enumerate.
    """

    if not isinstance(record, dict):
        return None
    ledger = record.get("ledger")
    if not isinstance(ledger, dict):
        return None
    facts = ledger.get("facts")
    if not isinstance(facts, list) or not facts:
        return None
    checked: list[dict[str, Any]] = []
    for item in facts:
        if not isinstance(item, dict):
            return None
        if not isinstance(item.get("seq"), int) or isinstance(item.get("seq"), bool):
            return None
        if "root_key_id" not in item:
            return None
        checked.append({
            "seq": item["seq"],
            "base_sha": item.get("base_sha"),
            "result_tree_sha": item.get("result_tree_sha"),
            "merge_commit_sha": item.get("merge_commit_sha"),
            "root_key_id": item.get("root_key_id"),
        })
    return checked


def merge_facts(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The merge events among ``facts``, in order.

    R5 is a statement about *merges*: an adoption is falsified by a later merge
    that carried C0 under the outgoing key, or by one that carries no
    ``root_key_id`` at all. A CONSUMED event is the other half of a merge pair
    and never carries a result tree, so it cannot be the falsifier - and a
    record that enumerated merges is compared to merges, not to every line.

    Filtering on ``result_tree_sha`` rather than on a ``type`` field keeps this
    the same test :func:`ledger_facts` already reports: the tree a merge
    produced is the fact a C0 approval would have been consumed for.
    """

    return [item for item in facts if item.get("result_tree_sha") is not None]


def digest_of_facts(facts: list[dict[str, Any]]) -> str:
    """``sha256:`` of a fact list, the same canonical form as :func:`facts_digest`."""

    canonical = json.dumps(list(facts), sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False).encode("utf-8")
    return sha256_digest(canonical)


def known_use_errors(
    record: dict[str, Any] | None,
    declaration: dict[str, Any] | None,
    *,
    base_artifact_digest: str | None,
    base_artifact: str | None,
) -> list[str]:
    """R2's ``known_use`` half, measured against the base tree.

    ``known_use`` is not decoration (ADR 0033 §2): the record must *state* that
    the outgoing key was used and name what it signed, or it is the
    ``never-held`` claim under a new name and belongs in ``ROOT_NEVER_HELD``.
    A deployment with no known use is refused here, before any admission.

    Two sources have to agree with the base tree:

    * the record's ``claim.outgoing.known_use[0]`` (the reviewed statement);
    * the pull request's ``root/recovery.json`` ``known_use`` pointer: the
      artifact path and the ``policy_sha``, so the change cannot point at a
      different use than the record that admits it.

    ``base_artifact`` / ``base_artifact_digest`` are what the base tree
    actually seals, read by the caller: the bundle's name and the digest of the
    policy bytes that bundle is beside. ``policy_sha`` names a commit and the
    caller resolves it to that commit's policy bytes; the comparison here is
    the digest equality, the resolution belongs to the caller because it reads
    git.
    """

    errors: list[str] = []
    claim = (record or {}).get("claim") if isinstance(record, dict) else None
    outgoing = claim.get("outgoing") if isinstance(claim, dict) else None
    uses = outgoing.get("known_use") if isinstance(outgoing, dict) else None
    if not isinstance(uses, list) or not uses:
        return ["R2: the record names no known_use, so it claims the key was "
                "never used; that claim belongs to root-never-held"]

    entry = uses[0]
    if not isinstance(entry, dict):
        return ["R2: the record's known_use entry is not an object"]
    artifact = entry.get("artifact")
    policy_sha = entry.get("policy_sha")

    if artifact not in KNOWN_USE_ARTIFACTS:
        errors.append(
            "R2: known_use names %r, which is not a sealed policy artifact "
            "(%s)" % (artifact, ", ".join(KNOWN_USE_ARTIFACTS)))
    if base_artifact is not None and artifact != base_artifact:
        errors.append(
            "R2: known_use names %r, but the base tree seals %r"
            % (artifact, base_artifact))
    if not isinstance(policy_sha, str) or not policy_sha.strip():
        errors.append("R2: known_use names no policy_sha")
    if not base_artifact_digest:
        errors.append(
            "R2: the base tree's sealed policy could not be read, so known_use "
            "cannot be measured")

    # The pointer in the change must be the same use as the record's.
    if isinstance(declaration, dict):
        pointer = declaration.get("known_use")
        if not isinstance(pointer, dict):
            errors.append(
                "R2: root/recovery.json carries no known_use pointer to the record")
        else:
            if isinstance(pointer.get("artifact"), str) and artifact is not None \
                    and pointer.get("artifact") != artifact:
                errors.append(
                    "R2: root/recovery.json names known_use %r, the record names %r"
                    % (pointer.get("artifact"), artifact))
            if isinstance(policy_sha, str) and isinstance(pointer.get("policy_sha"), str) \
                    and pointer.get("policy_sha") != policy_sha:
                errors.append(
                    "R2: root/recovery.json names policy_sha %r, the record names %r"
                    % (pointer.get("policy_sha"), policy_sha))
    return errors


def policy_sha_errors(policy_sha: str, *, commit_policy_digest: str | None,
                      base_artifact_digest: str | None) -> list[str]:
    """R2's remaining half: ``policy_sha``'s commit carries this policy.

    ``commit_policy_digest`` is the digest of the policy file as of the commit
    ``policy_sha`` names, read by the caller from the base checkout's history.
    ``None`` means the commit was not in ``git log base`` or the file did not
    exist there - both refuse.
    """

    if commit_policy_digest is None:
        return ["R2: policy_sha %s is not a commit reachable from the base tree "
                "that carries the sealed policy" % str(policy_sha)[:12]]
    if not base_artifact_digest:
        # Fail closed. An absent baseline is *not* "nothing to compare": it is
        # the caller having nothing to compare against, which is the same state
        # as an unreadable commit. Returning [] here made every record pass,
        # because the adoption script does not supply this argument and its
        # absence was read as agreement.
        return ["R2: the base tree's sealed policy digest was not supplied, so "
                "the policy at %s cannot be shown to be the one it seals"
                % str(policy_sha)[:12]]
    if commit_policy_digest != base_artifact_digest:
        return ["R2: the policy at %s is not the policy the base tree seals"
                % str(policy_sha)[:12]]
    return []


def audited_refs_error(record_digest: str | None) -> str | None:
    """R4's second half: the record's digest is a reviewed member.

    The first half - present in the executing commit's tree - is the caller's,
    because it is the same ``record_path_for`` read, and it must be shown, not
    asserted here.
    """

    if not record_digest:
        return "R4: the record could not be read, so its digest is unknown"
    if not _SHA256_RE.fullmatch(record_digest):
        return "R4: the record digest is not sha256:<64 hex>"
    if record_digest not in AUDITED_ESTABLISHMENT_REFS:
        return ("R4: %s is not in AUDITED_ESTABLISHMENT_REFS; the record has not "
                "been reviewed in this repository" % record_digest[:23])
    return None
