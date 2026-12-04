"""Root establishment: installing a root without a root's signature.

A root approval is signed by the root key. That is right for every change after
a root exists. It has no answer for the two states where no such key is
available:

    genesis   the repository has never had a root
    recovery  the repository had one and its private half is gone

This module answers both through one classification, because they are the same
question - *who may install a root without a root's signature* - asked with
different anchors. The design is `docs/design/root-establishment.md`; the
decision is ADR 0028.

Three properties carry the whole thing, and each one was added only after a
draft without it admitted something it should have refused:

1. **Both sides of the diff are read.** Asking only the base tree "do you pin a
   root?" answers *yes* for a pull request that deletes that root, because the
   deleted file is still there on the side being read. A removal is visible only
   as the disagreement between base and head.

2. **The anchor is the signed policy, not `gates.lock`.** The lightweight layout
   has no `gates.lock` at all - `verify.load_live_bindings_lightweight` says the
   signed policy is its single trust anchor. A `gates.lock`-only rule would
   classify every lightweight consumer as tampering.

3. **The declaration is a condition, not documentation.** A genuine recovery
   and a silent root swap are the same two trees; the only thing separating them
   is `root/recovery.json`, so its presence and its contents are part of the
   decision rather than a note beside it.

What this module deliberately does not do: it does not verify that the incoming
key can actually sign. Nothing offline can, and claiming otherwise is the
mistake that let a deployment pass every gate while holding a key that cosign
refused. Internal consistency and seal shape are checked here; usability is
proved by the first approval the deployment produces.

The acting party is checked against the **base** tree's trustees: an owner may
install a root only if it is a trustee the outgoing root already names. The
incoming tree is never the authority for who may install it - that would be the
takeover this path is meant to refuse - so a recovery can replace the key but
cannot promote a name that the live root never listed. Genesis has no base
trustees to compare against, so there the name is recorded as declared rather
than verified; ``Verdict.owner_verified`` says which of the two happened.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

RECOVERY_SCHEMA = "change-harness/root-recovery/v0.1"

#: The only paths an establishment pull request may touch. Anything else is an
#: ordinary C0 change again and needs an ordinary approval.
ESTABLISHMENT_PATHS = frozenset({
    "root/trustees.yaml",
    "root/trustees.public.pem",
    "root/lightweight-policy.json",
    "root/lightweight-policy.bundle",
    "root/trust-policy.json",
    "root/trust-policy.bundle",
    "root/gates.lock",
    "root/recovery.json",
})

#: Both layouts name the root in their signed policy; only the file differs.
ANCHOR_FILES = ("root/lightweight-policy.json", "root/trust-policy.json")

GENESIS = "genesis"
RECOVERY = "recovery"
TAMPERING = "tampering"
NOT_ESTABLISHMENT = "not-establishment"
NOT_DECLARED = "not-declared"
NO_OP = "no-op"
NOT_OWNER = "not-owner"

#: Classifications that admit the change without a root approval.
ADMITTED = frozenset({GENESIS, RECOVERY, NO_OP})


@dataclass
class Verdict:
    """What the establishment path decided, and why."""

    kind: str
    reason: str
    outgoing: str | None = None
    incoming: str | None = None
    #: The actor the caller vouched for, and whether the tree corroborated it.
    #: ``owner_verified=False`` on a genesis admission means the name came from
    #: the caller alone: no base trustees existed to check it against.
    owner: str | None = None
    owner_verified: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def admitted(self) -> bool:
        return self.kind in ADMITTED

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "kind": self.kind,
            "admitted": self.admitted,
            "reason": self.reason,
        }
        if self.outgoing:
            payload["outgoing"] = self.outgoing
        if self.incoming:
            payload["incoming"] = self.incoming
        if self.owner:
            payload["owner"] = self.owner
            payload["owner_verified"] = self.owner_verified
        if self.extra:
            payload["extra"] = self.extra
        return payload


def _normalise(fingerprint: object) -> str | None:
    """The digest a fingerprint names, however it was written.

    A deployment may publish its root fingerprint colon separated (what
    ``scripts/root_keygen.mjs`` prints, and what ``check_lightweight_trust.py``
    compares byte for byte), bare hex, or in the ``sha256:`` form this
    repository uses for other digests. Stripping every non-hex character
    conflates the first three but corrupts the last one: the literal ``sha256``
    contributes its own hex characters and a correct key reads as a mismatch.
    """
    if not isinstance(fingerprint, str):
        return None
    text = fingerprint.strip()
    lowered = text.lower()
    for prefix in ("sha256:", "sha-256:"):
        if lowered.startswith(prefix):
            text = text[len(prefix):]
            break
    stripped = re.sub(r"[^0-9a-fA-F]", "", text).lower()
    return stripped or None


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def anchor_of(tree: Path) -> tuple[str | None, Path | None, bool]:
    """The pinned root fingerprint for whichever layout ``tree`` has.

    Returns ``(fingerprint, policy_path, sealed)``. ``fingerprint`` is ``None``
    when the policy is missing, unreadable, or names no root; ``sealed`` says
    whether a bundle sits beside it.
    """

    for name in ANCHOR_FILES:
        policy = tree / name
        if not policy.is_file():
            continue
        document = _read_json(policy)
        if document is None:
            return None, policy, False
        fingerprint = _normalise(document.get("root_fingerprint"))
        sealed = policy.with_suffix(".bundle").is_file()
        return fingerprint, policy, sealed
    return None, None, False


def _trustees_fingerprint(tree: Path) -> str | None:
    path = tree / "root" / "trustees.yaml"
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = re.search(r"^\s*fingerprint:\s*\"?([0-9a-fA-F:]+)\"?\s*$", text, re.MULTILINE)
    return _normalise(match.group(1)) if match else None


def _trustee_ids(tree: Path) -> list[str] | None:
    """The trustee entries named by ``root/trustees.yaml``.

    Parsed by the same shape the fingerprint is: a list of ``- id: <name>``
    entries. There is no YAML loader in the admission path, and adding one to
    read a single field would be a new failure mode on a file an attacker is
    trying to shape. ``None`` means the file is absent or unreadable, which
    callers must treat as "cannot check", never as "nobody is listed".
    """

    path = tree / "root" / "trustees.yaml"
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    ids = [
        match.group(1)
        for match in re.finditer(r"^\s*-\s+id:\s*[\"']?([A-Za-z0-9._-]+)[\"']?\s*$",
                                 text, re.MULTILINE)
    ]
    return ids


def _owner_error(tree: Path, owner: str) -> str | None:
    """Why ``owner`` may not install a root over ``tree``, or ``None`` if it may.

    ``tree`` is the **base**: the trustees of the root that already exists. The
    incoming tree is deliberately never consulted here - letting the pull
    request name its own installer is the takeover this check exists to stop.
    """

    ids = _trustee_ids(tree)
    if ids is None:
        return ("the base tree has no readable root/trustees.yaml, so %r cannot "
                "be checked as a trustee" % owner)
    if owner not in ids:
        return ("%r is not a trustee in the base tree's root/trustees.yaml "
                "(lists %s), so it cannot install a root"
                % (owner, ", ".join(ids) if ids else "no trustee ids"))
    return None


def _public_key_fingerprint(tree: Path) -> str | None:
    """SHA-256 of the DER body of ``root/trustees.public.pem``.

    The fingerprint a deployment publishes is the digest of its public key's
    DER, so this is how the pinned value is compared with the key that ships
    beside it. Internal consistency only: a copied key is consistent with
    itself, which is exactly how Zeren passed every check while holding nothing
    that could sign.
    """

    import base64
    import binascii
    import hashlib

    path = tree / "root" / "trustees.public.pem"
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    body = "".join(line for line in text.splitlines() if not line.startswith("-----")).strip()
    if not body:
        return None
    try:
        der = base64.b64decode(body, validate=True)
    except (binascii.Error, ValueError):
        return None
    return hashlib.sha256(der).hexdigest()


def _is_sealed(tree: Path, policy: Path) -> tuple[bool, str]:
    """Does the policy carry a real signature, rather than a placeholder?

    A Sigstore bundle records its signature under ``messageSignature``; a
    change-harness envelope uses a top-level ``signature``. The literal value
    ``UNSIGNED`` is what a botched or placeholder ceremony leaves behind, and it
    verifies against nothing.
    """

    bundle = policy.with_suffix(".bundle")
    if not bundle.is_file():
        return False, "no signature bundle beside %s" % policy.name
    envelope = _read_json(bundle)
    if envelope is None:
        return False, "%s is unreadable" % bundle.name

    signature = envelope.get("signature") or envelope.get("base64Signature")
    if not isinstance(signature, str):
        message = envelope.get("messageSignature")
        if isinstance(message, dict):
            for key in ("signature", "base64Signature"):
                value = message.get(key)
                if isinstance(value, str):
                    signature = value
                    break
    if not isinstance(signature, str) or not signature.strip():
        return False, "%s carries no signature" % bundle.name
    if signature.strip().upper() == "UNSIGNED":
        return False, "%s is sealed with the literal value UNSIGNED" % bundle.name
    return True, "sealed"


def classify(
    base: Path,
    head: Path,
    changed: Iterable[str],
    owner: str | None = None,
) -> Verdict:
    """Decide whether ``head`` is a permitted root establishment over ``base``.

    ``base`` and ``head`` are trees on disk; ``changed`` is the pull request's
    file list. Both trees are required: reading one side cannot detect a
    removal, and that blind spot is what the first draft of this design had.

    ``owner`` is the acting party, taken by the caller from the token the gate
    runs with. It is not optional in effect: without it this refuses to admit,
    because a verdict that says "somebody may install a root" is the bug this
    parameter exists to remove. A recovery additionally requires ``owner`` to be
    a trustee of the **base** tree, so an actor can rotate the root it inherited
    but cannot mint standing for itself.
    """

    changed_set = {str(path) for path in changed}

    outside = sorted(changed_set - ESTABLISHMENT_PATHS)
    if outside:
        return Verdict(NOT_ESTABLISHMENT,
                       "touches %s, which is outside the establishment path set"
                       % ", ".join(outside[:3]))

    if not owner:
        return Verdict(NOT_ESTABLISHMENT,
                       "no acting party was supplied, so no owner can be held to it")

    base_fp, base_policy, base_sealed = anchor_of(base)
    declaration = _read_json(head / "root" / "recovery.json")

    # ---- genesis: the base tree pins no root ------------------------------
    if not base_fp or not base_sealed:
        if declaration is not None:
            return Verdict(TAMPERING,
                           "declares a retirement on a tree that pins no root")
        incoming = _trustees_fingerprint(head)
        if incoming is None:
            return Verdict(TAMPERING,
                           "no root/trustees.yaml in the tree being installed")
        problem = _consistency_error(head, incoming)
        if problem:
            return Verdict(TAMPERING, problem)
        # No base trustees exist to check the actor against. The name is
        # recorded, and owner_verified says plainly that the tree did not
        # corroborate it - nothing here can, which is what a first ceremony is.
        return Verdict(GENESIS,
                       "the base tree pins no root; installing %s" % incoming[:17],
                       incoming=incoming, owner=owner, owner_verified=False)

    # ---- a root is pinned. Both sides have to agree about it. -------------

    # Who may act is decided by the root that already exists, before the pull
    # request's own claims are read. This is what owner passed in verify.py was
    # documented to do and did not: a non-empty string used to be enough.
    problem = _owner_error(base, owner)
    if problem:
        return Verdict(NOT_OWNER, problem, owner=owner, owner_verified=False)

    head_fp = _trustees_fingerprint(head)
    if head_fp is None:
        return Verdict(
            TAMPERING,
            "the base tree pins %s but the pull request has no root/trustees.yaml"
            % base_fp[:17],
            outgoing=base_fp, owner=owner, owner_verified=True)

    if head_fp == base_fp:
        # Same key. Only legitimate if the policy was not quietly re-pointed.
        new_fp, _, new_sealed = anchor_of(head)
        if not new_sealed:
            return Verdict(TAMPERING,
                           "the pull request leaves the policy unsealed",
                           outgoing=base_fp, incoming=new_fp,
                           owner=owner, owner_verified=True)
        if new_fp != base_fp:
            return Verdict(TAMPERING,
                           "the policy names %s while trustees.yaml names %s"
                           % (str(new_fp)[:17], head_fp[:17]),
                           outgoing=base_fp, incoming=head_fp,
                           owner=owner, owner_verified=True)
        problem = _consistency_error(head, head_fp)
        if problem:
            return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp,
                           owner=owner, owner_verified=True)
        return Verdict(NO_OP, "the root is unchanged",
                       outgoing=base_fp, incoming=head_fp,
                       owner=owner, owner_verified=True)

    # ---- a different key: this is a retirement, and must be declared ------
    if declaration is None:
        return Verdict(
            NOT_DECLARED,
            "the root changes from %s to %s with no root/recovery.json"
            % (base_fp[:17], head_fp[:17]),
            outgoing=base_fp, incoming=head_fp, owner=owner, owner_verified=True)

    problem = _declaration_error(declaration, base_fp, head_fp)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp,
                       owner=owner, owner_verified=True)

    new_fp, _, new_sealed = anchor_of(head)
    if not new_sealed:
        return Verdict(TAMPERING,
                       "the recovered policy is not sealed",
                       outgoing=base_fp, incoming=head_fp,
                       owner=owner, owner_verified=True)
    if new_fp != head_fp:
        return Verdict(TAMPERING,
                       "the policy names %s while trustees.yaml names %s"
                       % (str(new_fp)[:17], head_fp[:17]),
                       outgoing=base_fp, incoming=head_fp,
                       owner=owner, owner_verified=True)

    problem = _consistency_error(head, head_fp)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp,
                       owner=owner, owner_verified=True)

    return Verdict(RECOVERY,
                   "retiring %s, installing %s" % (base_fp[:17], head_fp[:17]),
                   outgoing=base_fp, incoming=head_fp,
                   owner=owner, owner_verified=True)


def _declaration_error(
    declaration: dict[str, Any],
    base_fp: str,
    head_fp: str,
) -> str | None:
    """Everything ``root/recovery.json`` has to satisfy to mean anything."""

    if declaration.get("schema") != RECOVERY_SCHEMA:
        return "root/recovery.json has the wrong schema: %r" % declaration.get("schema")
    if declaration.get("kind") not in ("lost-key", "compromised"):
        return "root/recovery.json kind must be lost-key or compromised"

    outgoing = declaration.get("outgoing")
    incoming = declaration.get("incoming")
    if not isinstance(outgoing, dict) or not isinstance(incoming, dict):
        return "root/recovery.json must carry outgoing and incoming objects"

    declared_out = _normalise(outgoing.get("fingerprint"))
    declared_in = _normalise(incoming.get("fingerprint"))
    if declared_out != base_fp:
        return ("root/recovery.json retires %s, but the base tree pins %s"
                % (str(declared_out)[:17], base_fp[:17]))
    if declared_in != head_fp:
        return ("root/recovery.json installs %s, but trustees.yaml names %s"
                % (str(declared_in)[:17], head_fp[:17]))
    if declared_out == declared_in:
        return "root/recovery.json installs the key it retires"
    if not outgoing.get("last_seen_ref"):
        return "root/recovery.json names no outgoing.last_seen_ref"
    if not declaration.get("reason"):
        return "root/recovery.json gives no reason"
    return None


def _consistency_error(tree: Path, fingerprint: str) -> str | None:
    """The incoming identity must agree with itself, and be sealed.

    These two checks are what no existing gate performs, and their absence is
    how a deployment shipped an identity that passed everything while holding a
    key that could not sign.
    """

    public_fp = _public_key_fingerprint(tree)
    if public_fp is None:
        return "root/trustees.public.pem is missing or is not a readable PEM key"
    if public_fp != fingerprint:
        return ("root/trustees.yaml pins %s but root/trustees.public.pem is the key %s"
                % (fingerprint[:17], public_fp[:17]))

    for name in ANCHOR_FILES:
        policy = tree / name
        if not policy.is_file():
            continue
        document = _read_json(policy)
        if document is None:
            return "%s is unreadable" % name
        named = _normalise(document.get("root_fingerprint"))
        if named != fingerprint:
            return ("%s names the root %s, but trustees.yaml names %s"
                    % (name, str(named)[:17], fingerprint[:17]))
        sealed, why = _is_sealed(tree, policy)
        if not sealed:
            return why
    return None
