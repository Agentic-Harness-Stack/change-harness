"""Root establishment: installing a root without a root's signature.

A root approval is signed by the root key. That is right for every change after
a root exists. It has no answer for the two states where no such key is
available:

    genesis   the repository has never had a root
    recovery  the repository had one and its private half is gone

This module answers both through one classification, because they are the same
question - *who may install a root without a root's signature* - asked with
different anchors. The design is `docs/design/history/root-establishment.md`; the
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

4. **A recovery is signed by the key it retires.** The seal on the incoming
   policy proves only that the deployment can sign with the key it is
   installing; it proves nothing about who held the old one. `root/recovery.sig`
   is a signature by the *outgoing* root over the recovery's commitment, checked
   against the base tree's public key. Without it, a fresh key plus a
   well-formed `recovery.json` would retire any root - which is exactly what a
   string-only seal allowed until this check was added.

Genesis has no outgoing root, so it has no signature to check: it is admitted
on the actor's authority instead (:func:`classify_for_actor`). The two
credentials are different and neither derives the other.

What this module deliberately does not do: it does not verify that the incoming
key can actually be *used* to sign a real approval. Nothing offline can, and
claiming otherwise is the mistake that let a deployment pass every gate while
holding a key that cosign refused.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, ClassVar, Iterable

from . import root_sign

RECOVERY_SCHEMA = "change-harness/root-recovery/v0.1"

#: Where a recovery's outgoing-root signature lives. Inside ``root/`` because
#: it is part of the root identity this change installs, and inside the
#: establishment path set for the same reason. Its **presence** is what puts a
#: recovery on the signed path; staging it to dodge that is itself a refusal
#: (see :func:`_stray_recovery_signature`).
RECOVERY_SIGNATURE = "root/recovery.sig"

#: Envelope schema for that sidecar (a change-harness root-signature bundle).
RECOVERY_SIGNATURE_SCHEMA = root_sign.ROOT_SIGNATURE_SCHEMA

#: ADR 0029: the permanent record of a `root-never-held` admission. It lives in
#: `root/` so that every write is C0, and it is append-only: an entry may be
#: added, never removed or edited.
SURRENDERS = "root/root-surrenders.json"
SURRENDERS_SCHEMA = "change-harness/root-surrenders/v0.1"

#: The only paths an establishment pull request may touch. Anything else is an
#: ordinary C0 change again and needs an ordinary approval.
#:
#: ``.github/**`` is deliberately **not** here and must never be added
#: (ADR 0034). A pull request that can edit the pinned ``uses:`` line chooses
#: which code judges it, so widening this set to the workflows is circular: the
#: bound would be enforced by the old commit, which does not carry the entry.
#: The pin move is therefore a principal action against a reviewed pin-line
#: record (:mod:`change_harness.root.pin_lines`), not an establishment path.
ESTABLISHMENT_PATHS = frozenset({
    "root/trustees.yaml",
    "root/trustees.public.pem",
    "root/lightweight-policy.json",
    "root/lightweight-policy.bundle",
    "root/trust-policy.json",
    "root/trust-policy.bundle",
    "root/gates.lock",
    "root/recovery.json",
    RECOVERY_SIGNATURE,
    SURRENDERS,
})

#: Both layouts name the root in their signed policy; only the file differs.
ANCHOR_FILES = ("root/lightweight-policy.json", "root/trust-policy.json")

@dataclass(frozen=True)
class RootEvidence:
    """What a ledger says about whether a root ever authorized anything.

    Carries the ledger module's three-state verdict, not a boolean. The distinction is
    the whole point: ``unknowable`` means the ledger cannot speak for this key - every
    event predates ``root_key_id``, or the branch is gone - and it is symmetric, so it
    cannot be read as either used or unused.

    An earlier version of this class had ``readable`` and ``authorized`` booleans, and
    the caller mapped ``unknowable`` onto ``authorized=False``. That silently turned
    "nobody can tell" into "proof it was never used", which is precisely the collapse
    the three-state reader was built to stop. A field that cannot express the third
    state will eventually lose it.
    """

    verdict: str
    detail: str = ""

    #: The fact that no evidence exists at all, as distinct from evidence that
    #: says something. "Nobody supplied evidence" and "the ledger says this key
    #: was never used" are different statements, and only the second may admit
    #: a keyless retirement. The absence is therefore a value here, not None,
    #: so a caller who forgot to look cannot be mistaken for a caller who looked
    #: and found nothing. ``proves_unused`` refuses it, which is the safe reading
    #: of silence.
    ABSENT: ClassVar[str] = "absent"

    @classmethod
    def absent(cls, detail: str = "no root evidence was supplied") -> "RootEvidence":
        """Evidence that says nothing: a caller forgot to look, or a ledger
        could not be read. Refuses; it never reads as ``not-involved``."""

        return cls(cls.ABSENT, detail)

    @property
    def proves_unused(self) -> bool:
        # One value admits. Anything else, including an unrecognised string, refuses.
        return self.verdict == "not-involved"


GENESIS = "genesis"
RECOVERY = "recovery"
TAMPERING = "tampering"
NOT_ESTABLISHMENT = "not-establishment"
NOT_DECLARED = "not-declared"
NO_OP = "no-op"

#: Classifications that admit the change without a root approval.
#: A root is being retired and the deployment does not hold its key.
#:
#: ADR 0028 decides this is recoverable: "A deployment may perform a root recovery
#: without the outgoing root key ... the root principal's authority comes from
#: repository ownership rather than from the outgoing key."
#:
#: The ADR leaves implicit what the code must not: ownership alone cannot separate an
#: owner recovering from their own dead key from someone with write access and a fresh
#: key. The two trees are identical. What separates them is evidence that the outgoing
#: root never authorized anything, because a root that never signed protects nothing
#: and replacing it costs nobody their protection.
#:
#: Absent from ADMITTED on purpose. classify() holds no actor and no evidence, so it
#: can only name this case. EstablishmentVerdict admits it when, and only when, both
#: gates in classify_for_actor have passed.
RETIREMENT_WITHOUT_KEY = "retirement-without-key"

#: ADR 0029: the deployment pins a root it never held a key for - the public
#: half was copied in, the private half never existed. It is narrower than
#: genesis (nothing is pinned there) and narrower than a keyless retirement
#: (whose outgoing key may have existed and signed).
#:
#: Its justification is that the outgoing identity is a declaration with no
#: operation behind it, and that this is checkable from anchored history:
#:
#:   G1  the pinned identity has exactly one introduction commit
#:   G2  that commit added the whole sealed identity to a tree with no root
#:   G3  nothing from that commit to the base verifies under the pinned key
#:   G4  the ledger does not say the pinned key authorized anything
#:
#: G1-G3 are a git history walk, which ``classify`` does not perform. No
#: structure in this package carries them, and this module never receives a
#: claim about them: :func:`never_held_verdict` settles everything the trees
#: show and returns a name, and the walk in :mod:`verify` - the code that ran
#: the verifier, so the code entitled to say "nothing verified" - turns that
#: name into an admission. Absent from ADMITTED because ``classify`` has no
#: actor: naming a case without one is never admitting it.
ROOT_NEVER_HELD = "root-never-held"

#: The value `root/recovery.json` carries as ``kind`` for this path. Deliberately
#: different from the classification name nowhere - one string, so the ledger,
#: the permit and `git log root/recovery.json` cannot disagree about which of
#: the three admissions happened.
ROOT_NEVER_HELD_KIND = ROOT_NEVER_HELD

#: ADR 0033: the deployment pinned a root that existed and signed once, and the
#: private half is gone. The record that admits it lives outside this tree - in
#: this repository's reviewed `establishments/` and in the executing commit's
#: checkout - so this module can only name the shape.
#:
#: Its admission rests on seven facts (R1-R7), and **not one of them is in the
#: trees**: one installation commit between base and head is a history fact, the
#: record is a file this module cannot locate, its digest is a reviewed literal,
#: and the post-adoption ledger is a walk. `classify` has none of those, and
#: `classify_for_actor` has only the owner gate. So this kind is absent from
#: ADMITTED, and the only code that can admit it is
#: `change_harness.verification.verify._attested_admission`, which reads all seven.
ROOT_ESTABLISHMENT_ATTESTED = "root-establishment-attested"

#: The value `root/recovery.json` carries as ``kind`` for this path.
ROOT_ESTABLISHMENT_ATTESTED_KIND = ROOT_ESTABLISHMENT_ATTESTED

ADMITTED = frozenset({GENESIS, RECOVERY, NO_OP})


@dataclass
class Verdict:
    """What the establishment path decided, and why."""

    kind: str
    reason: str
    outgoing: str | None = None
    incoming: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def admitted(self) -> bool:
        return self.kind in ADMITTED

    def as_kwargs(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "reason": self.reason,
            "outgoing": self.outgoing,
            "incoming": self.incoming,
            "extra": self.extra,
        }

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
        if self.extra:
            payload["extra"] = self.extra
        return payload


def _normalise(fingerprint: object) -> str | None:
    """The digest a fingerprint names, however it was written.

    A deployment may publish its root fingerprint colon separated (what
    ``scripts/ceremony/root_keygen.mjs`` prints, and what ``check_lightweight_trust.py``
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


def _changed_set(changed: Iterable[str]) -> set[str]:
    """Normalise the pull request's file list to POSIX paths without ``./``.

    ``git diff --name-only`` prints ``./root/...`` when it is run with a path
    argument and ``root/...`` when it is run at the repository root; both name
    the same place. The allowlist is written the second way, so a leading
    ``./`` compared literally would turn a legitimate establishment into a
    NOT_ESTABLISHMENT on an argument-format accident.
    """

    paths: set[str] = set()
    for path in changed:
        text = str(path).replace("\\", "/")
        while text.startswith("./"):
            text = text[2:]
        if text:
            paths.add(text)
    return paths


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _epoch_of(tree: Path) -> int | None:
    """The deployment's revocation epoch, or None when it cannot be read.

    Full layout: ``root/gates.lock`` (YAML), ``epoch:`` at top level.
    Lightweight layout: the signed ``root/lightweight-policy.json`` carries it.

    Deliberately hand-parsed. The gate depends on no third-party packages, so a
    YAML library is not available here, and the field is a single integer at a
    fixed indent. Anything unexpected returns None rather than a guess: a caller
    comparing two epochs must not be handed a default of 0.
    """

    lock = tree / "root" / "gates.lock"
    if lock.is_file():
        try:
            text = lock.read_text(encoding="utf-8-sig")
        except OSError:
            return None
        for line in text.splitlines():
            if line.startswith("epoch:"):
                raw_value = line.partition(":")[2].strip()
                try:
                    return int(raw_value)
                except ValueError:
                    return None
        return None

    policy = _read_json(tree / "root" / "lightweight-policy.json")
    if policy is not None:
        value = policy.get("epoch")
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value

    return None


#: Why an admission may be refused because of who is asking, rather than
#: because of what the trees say.
OWNER_NOT_ESTABLISHED = "not-owner"


class _NeverHeldSeal:
    """Proof that the git walk in :mod:`change_harness.verification.verify` concluded.

    There is exactly one way to obtain one: :func:`_issue_never_held_seal`, and
    it takes ``_WALKED_HISTORY`` - a token only :mod:`change_harness.verification.verify`
    holds (it fetches it through :func:`walk_authority_token`). The class has no
    importable name and no constructor field, so code outside this module and
    ``verify`` can neither make one nor pass one.

    Why not a private method instead: the previous design had
    ``admitted_never_held()`` on a public class, which is callable by anyone who
    can name a verdict - it only checked the *kind*, not whether any history had
    been read. The construction path itself had to be severed, not the call
    convention documented, so the seal substitutes the walk's own authority for
    the caller's claim.
    """

    __slots__ = ("introduction", "_issued")

    def __init__(self, introduction: str, *, _issued: bool = False) -> None:
        if not _issued:
            raise ValueError(
                "a never-held seal is issued by the history walk, not constructed")
        self.introduction = introduction
        self._issued = True


class _WalkedHistory:
    """The only object :func:`_issue_never_held_seal` accepts.

    ``verify`` runs the walk; it alone may create this object, and it gets the
    class through :func:`walk_authority_token`, so no other caller can name the
    type. This token grants nothing by itself - :func:`_issue_never_held_seal`
    still refuses a seal whose ``introduction`` is not a full 40-hex commit sha,
    because a walk that concluded always has one.
    """

    __slots__ = ()


_WALKED_HISTORY = _WalkedHistory()


def walk_authority_token() -> object:
    """The token :func:`_issue_never_held_seal` requires; public for ``verify``.

    A guard against the ordinary call, not a wall. Holding the token is the
    whole of the check: what makes a seal meaningful is that ``verify`` only
    issues one after ``_walk_never_held`` concluded against the base checkout.

    This is a boundary inside one process. ``_WALKED_HISTORY`` is a module
    attribute, so code that deliberately reaches for underscore-prefixed
    internals can still mint a seal, and saying otherwise would be false.
    What the split removes is the old path that cost one ordinary public
    call. What carries the weight is the seal, and the seal is honest: it is
    minted only after ``verify``'s walk concluded against the base checkout,
    so an admitting verdict has to hold one. Note what that does and does not
    buy. ``_seal`` is a dataclass field, and ``init=False`` stops a constructor
    argument, not an attribute assignment - code that means to can write
    ``verdict._seal = seal`` on an ordinary verdict and admit it. So the
    claim here is not "the ordinary API cannot produce an admission without a
    walk". It is narrower and it is true: no admission exists without a
    seal, and no seal exists without a walk.
    """

    return _WALKED_HISTORY


def _issue_never_held_seal(token: object, introduction: object) -> _NeverHeldSeal:
    """The one way to mint a :class:`_NeverHeldSeal`.

    ``token`` must be :data:`_WALKED_HISTORY`, and ``introduction`` must be a
    full commit sha (the value :func:`change_harness.verification.verify._walk_never_held`
    produces when it concludes). Everything else raises ``ValueError`` - the
    refusal is part of the construction, so a caller who guesses wrong has a
    type that cannot be created rather than a method they must be trusted not
    to call.
    """

    if token is not _WALKED_HISTORY:
        raise ValueError(
            "a never-held seal may only be issued to the history walk")
    if not isinstance(introduction, str) or not re.fullmatch(r"[0-9a-f]{40}", introduction):
        raise ValueError(
            "a never-held seal needs the introduction commit the walk read")
    # Reaching here means the token was right, but the class still refuses an
    # object built past its constructor: ``object.__new__`` skips ``__init__``,
    # so a caller who guessed the private name still cannot mint a sealed one.
    seal = object.__new__(_NeverHeldSeal)
    seal.introduction = introduction
    seal._issued = True
    return seal


def _never_held_admission(seal: object, **kwargs: Any) -> "EstablishmentVerdict":
    """Build the admitting ``ROOT_NEVER_HELD`` verdict from an issued seal.

    ``seal`` must be a :class:`_NeverHeldSeal`
    :func:`_issue_never_held_seal` produced; anything else is a ``ValueError``,
    including a caller that kept a raw ``object()``. ``extra`` is rebuilt here
    (so no caller-supplied field reaches the verdict's decision) and the
    admission flag is set by this function alone - it is never a constructor
    argument.

    Called only by :func:`change_harness.verification.verify._never_held_admission`, which is
    the code that ran the walk and holds the needed token. The function is
    public-shaped because a module-private name is not a boundary in Python; the
    boundary is the seal's type, which is not importable.
    """

    if not isinstance(seal, _NeverHeldSeal) or getattr(seal, "_issued", False) is not True:
        raise ValueError(
            "a ROOT_NEVER_HELD verdict admits only from a seal the history walk issued")
    extra = kwargs.pop("extra", {})
    if not isinstance(extra, dict):
        raise ValueError("extra must be a mapping")
    kwargs["extra"] = dict(extra)
    verdict = EstablishmentVerdict(**kwargs)
    if verdict.kind != ROOT_NEVER_HELD:
        raise ValueError(
            "only a ROOT_NEVER_HELD verdict has a never-held admission")
    verdict._seal = seal
    return verdict


@dataclass
class EstablishmentVerdict(Verdict):
    """A :class:`Verdict` that also says whether the actor was corroborated.

    ``owner`` is the login the caller derived from a token. ``owner_verified``
    is ``True`` only when an authority function independent of the pull request
    said this actor may act on this repository. A genesis is admitted on that
    authority alone; every other verdict is decided by the trees.
    """

    owner: str | None = None
    owner_verified: bool = False

    #: Set only by classify_for_actor after BOTH gates pass: the owner's authority was
    #: confirmed, and the evidence proves the outgoing key never authorized anything.
    #: Kept out of ``ADMITTED`` so that classify() - which has neither - cannot admit.
    keyless_admission: bool = False

    #: The walk's seal, and nothing else. ``ROOT_NEVER_HELD`` carries no
    #: constructor field for an admission, no public method that sets one, and
    #: no boolean a caller can pass: the only way to fill this is
    #: :func:`_never_held_admission`, and the only way to earn that is to hand in
    #: a :class:`_NeverHeldSeal` :func:`_issue_never_held_seal` produced for a
    #: concluded walk. An earlier version had ``admitted_never_held()`` here -
    #: a public convenience that only checked ``kind`` - and it let
    #: ``EstablishmentVerdict(ROOT_NEVER_HELD, ...).admitted_never_held()`` admit
    #: without reading git at all (review, #622). The capability had to be
    #: removed from the type, not discouraged in a docstring.
    _seal: object = field(default=None, init=False, repr=False, compare=False)

    #: Set only by :func:`verify._attested_admission`, after R1-R7 passed. Like
    #: ``keyless_admission``, it is kept out of ``ADMITTED`` so a classifier
    #: that can see neither the record nor the history cannot admit by naming
    #: the kind, and it is set only from a conclusion built at the call site
    #: that read both.
    attested_admission: bool = False

    @property
    def admitted(self) -> bool:
        if self.keyless_admission or self.attested_admission:
            return True
        if isinstance(self._seal, _NeverHeldSeal):
            return True
        return super().admitted

def classify_for_actor(
    base: Path,
    head: Path,
    changed: Iterable[str],
    owner: str | None,
    authority: Callable[[str | None], bool | None] | None,
    *,
    outgoing_key: Path | None = None,
    outgoing_verifier_for: Callable[[Path], Callable[[bytes, str], bool] | None] | None = None,
    incoming_verifier: Callable[[Path], Callable[[bytes, str], bool] | None] | None = None,
    root_evidence: "RootEvidence | None",
) -> EstablishmentVerdict:
    """`classify`, with the actor's authority consulted for a genesis.

    ``authority(owner)`` must answer a question that is true for *this*
    repository and false for a repository the actor controls. ``True`` admits,
    ``False`` refuses, and ``None`` means the authority could not be
    established - which refuses, because absence of an input must never become
    an admission.

    Only :data:`GENESIS` consults it. A recovery, a no-op and a tampering
    verdict are properties of the trees - with one qualification that the first
    draft of this docstring did not state: "properties of the trees" is only
    enough for a recovery because the trees carry a signature by the outgoing
    root, and this function refuses a recovery whose signature it could not
    check (``outgoing_key`` and ``outgoing_verifier_for``). A recovery is
    admitted on the old root's signature, never on a login; a genesis has no
    signature at all, so it is admitted on the actor's authority. The two
    credentials are different and neither implies the other.

    ``ROOT_NEVER_HELD`` is the one kind whose history facts (G1-G3) **cannot be
    checked here**. Those facts are a walk of git history, and neither this
    function nor :func:`classify` reads git - keeping git out of the classifier
    is the design (ADR 0029 open question 2). A history summary passed in as a
    keyword argument would be an untrusted string its own self-report vouches
    for, so this entry point does not take one: a change that declares
    ``root-never-held`` is named here and never admitted, and the admission is
    decided by :func:`change_harness.verification.verify._never_held_admission`, the only
    caller that both walks the history and does the check.
    """

    verdict = classify(base, head, changed,
                       outgoing_key=outgoing_key,
                       outgoing_verifier_for=outgoing_verifier_for,
                       incoming_verifier=incoming_verifier,
                       root_evidence=root_evidence)
    if verdict.kind not in (GENESIS, RETIREMENT_WITHOUT_KEY, ROOT_NEVER_HELD,
                            ROOT_ESTABLISHMENT_ATTESTED):
        return EstablishmentVerdict(**verdict.as_kwargs())

    if not owner or authority is None:
        return EstablishmentVerdict(
            OWNER_NOT_ESTABLISHED,
            "changing a root without a root signature needs an actor whose "
            "authority is established",
            incoming=verdict.incoming)

    allowed = authority(owner)
    if allowed is None:
        return EstablishmentVerdict(
            OWNER_NOT_ESTABLISHED,
            "could not establish whether %r may act on this repository" % owner,
            incoming=verdict.incoming, owner=owner)
    if not allowed:
        return EstablishmentVerdict(
            OWNER_NOT_ESTABLISHED,
            "%r may not act on this repository without a root signature" % owner,
            incoming=verdict.incoming, owner=owner)

    if verdict.kind == RETIREMENT_WITHOUT_KEY:
        # ADR 0029 Q5 mechanism 3: the surrender is the price, and a record with
        # no effect is not a price. A deployment that has declared its previous
        # root was never held may not later take the keyless route on a ledger
        # that happens to cover a *later* root.
        if _has_surrendered_for(base, _base_fingerprint(base)):
            return EstablishmentVerdict(
                TAMPERING,
                "this deployment surrendered the keyless path when it declared its "
                "previous root was never held (%s); that surrender is permanent"
                % SURRENDERS,
                outgoing=verdict.outgoing, incoming=verdict.incoming, owner=owner)
        # Ownership is necessary and not sufficient. Without evidence that the
        # outgoing root never authorized anything, this shape is what an attacker
        # with write access produces.
        if not (verdict.extra or {}).get("evidence_proves_unused"):
            return EstablishmentVerdict(
                TAMPERING,
                "retiring a root without its signature needs evidence that it never "
                "authorized anything; %s"
                % (verdict.extra or {}).get("evidence_detail", "none supplied"),
                outgoing=verdict.outgoing, incoming=verdict.incoming, owner=owner)
        return EstablishmentVerdict(
            verdict.kind, verdict.reason, outgoing=verdict.outgoing,
            incoming=verdict.incoming, extra=verdict.extra, owner=owner,
            owner_verified=True, keyless_admission=True)

    if verdict.kind == ROOT_NEVER_HELD:
        # The trees are shaped like a never-held establishment and the owner is
        # established. That is the whole of what a classifier may say: the
        # history facts (G1-G3) are a walk of git, and this module never walks
        # git, so this verdict is a name and not an admission. ``extra`` is
        # rebuilt rather than forwarded, so nothing a lower layer put there can
        # travel to a caller looking for a decision.
        return EstablishmentVerdict(
            ROOT_NEVER_HELD,
            "%s; the history criteria (G1-G3) are decided by the walk in "
            "verify, not here" % verdict.reason,
            outgoing=verdict.outgoing, incoming=verdict.incoming,
            extra={"never_held": True}, owner=owner, owner_verified=True)

    if verdict.kind == ROOT_ESTABLISHMENT_ATTESTED:
        # ADR 0033: the same shape of statement one rung further out. The owner
        # is established (that is the only gate this module can run); the seven
        # facts that decide the admission - the installation bound, the record,
        # its reviewed digest, the known_use measurement, the ledger walk and
        # the stray signatures - are all outside this module. So this is a
        # name, and ``owner_verified`` says the one fact that *was* checked.
        return EstablishmentVerdict(
            ROOT_ESTABLISHMENT_ATTESTED,
            "%s; R1-R7 are decided in verify, which reads the record and the "
            "history, not here" % verdict.reason,
            outgoing=verdict.outgoing, incoming=verdict.incoming,
            extra={"attested": True}, owner=owner, owner_verified=True)

    return EstablishmentVerdict(
        verdict.kind, verdict.reason, outgoing=verdict.outgoing,
        incoming=verdict.incoming, extra=verdict.extra, owner=owner,
        owner_verified=True)


def _base_fingerprint(tree: Path) -> str | None:
    """The root a tree pins, read through the anchor the classifier uses."""

    fingerprint, _policy, _sealed = anchor_of(tree)
    return fingerprint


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


def _public_key_fingerprint(tree: Path) -> str | None:
    """SHA-256 of the DER body of ``root/trustees.public.pem``.

    The fingerprint a deployment publishes is the digest of its public key's
    DER, so this is how the pinned value is compared with the key that ships
    beside it. Internal consistency only: a copied key is consistent with
    itself, which is exactly how LegacyPilot passed every check while holding nothing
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


#: Bundle layouts this module can read a signature out of. A :class:`SealProof`
#: only records that a parseable signature string exists; it is *not* a claim
#: that any key verified it. Cryptographic verification belongs to
#: :func:`_seal_check`, which calls the caller-supplied verifier over the
#: policy's own bytes. The sigstore digest that names what was signed is
#: checked here, before any key is consulted.
_SIGSTORE_MEDIA_PREFIX = "application/vnd.dev.sigstore.bundle"


@dataclass(frozen=True)
class SealProof:
    """A parseable signature string found in a bundle, and its source label.

    This proves only that a signature exists to be checked. Recovery must not
    infer trust from it: :func:`_seal_check` decides whether the signature is
    actually over the policy bytes and was made by the expected key.
    """

    signature: str
    label: str = "signature"


def _unguessable_placeholder(envelope: dict[str, Any]) -> bool:
    """True when the bundle's signature field literally says ``UNSIGNED``.

    Said apart from "no signature" because a reader who sees it should know a
    ceremony ran and left a marker, not that the file is the wrong shape.
    """

    message = envelope.get("messageSignature")
    if not isinstance(message, dict):
        return False
    signature = message.get("signature")
    return isinstance(signature, str) and signature.strip().upper() == "UNSIGNED"


def _sigstore_parts(envelope: dict[str, Any]) -> tuple[str, bytes, bytes] | tuple[None, None, None]:
    """``(signature, digest, payload_from_bundle)`` for a Sigstore bundle.

    ``digest`` is the optional ``messageDigest``; ``payload_from_bundle`` is the
    optional inline ``payload`` body. Either may be empty; the caller decides
    which it can use. A signature that is not valid base64 is not a signature.
    """

    message = envelope.get("messageSignature")
    if not isinstance(message, dict):
        return None, None, None
    signature = message.get("signature") or message.get("base64Signature")
    if not isinstance(signature, str) or not signature.strip():
        return None, None, None
    if signature.strip().upper() == "UNSIGNED":
        return None, None, None
    digest: bytes = b""
    declared = message.get("messageDigest")
    if isinstance(declared, dict):
        value = declared.get("digest")
        if isinstance(value, str) and value.strip():
            try:
                digest = base64.b64decode(value, validate=True)
            except (binascii.Error, ValueError):
                return None, None, None
    envelope_payload: bytes = b""
    body = envelope.get("payload")
    if isinstance(body, dict):
        inline = body.get("content") or body.get("payload")
        if isinstance(inline, str) and inline.strip():
            try:
                envelope_payload = base64.b64decode(inline, validate=True)
            except (binascii.Error, ValueError):
                return None, None, None
    return signature.strip(), digest, envelope_payload


def _bundle_signature(bundle: Path, *, payload: bytes | None = None) -> str | None:
    """The signature string a policy bundle carries, or ``None``.

    The digest the bundle claims to have signed is not consulted here: G3 asks
    whether *any* signature verifies under the pinned key, and a bundle that
    names different content is a separate refusal the classifier already makes
    (:func:`_seal_status`). What this returns is only a string to show a
    verifier.

    ``payload`` lets the caller say what was signed when the bundle does not
    name a document of its own: a bundle sitting beside another file (a
    ceremony's ``lightweight-policy.json.bundle``) has no ``document`` field,
    and the bytes it covers are the file it sits beside.
    """

    envelope = _read_json(bundle)
    if envelope is None:
        return None
    if isinstance(envelope.get("schema"), str) or isinstance(
            envelope.get("signature"), str):
        if not isinstance(envelope.get("document"), str) and payload is not None:
            document = None
            for candidate in (bundle.parent / bundle.stem,
                              bundle.parent / (bundle.stem + ".json")):
                if candidate.is_file() and candidate.read_bytes() == payload:
                    document = candidate
                    break
            if document is not None:
                envelope = dict(envelope)
                envelope["document"] = document.relative_to(bundle.parent).as_posix()
        try:
            return root_sign.parse_bundle(envelope)["signature"]
        except root_sign.RootSignError:
            return None
    signature, _digest, _inline = _sigstore_parts(envelope)
    return signature


def _seal_status(tree: Path, policy: Path) -> tuple[bool, str, SealProof | None]:
    """Does this policy carry a parseable signature, and what does it bind?

    ``(present, reason, proof)``. ``present`` says the bundle carries a
    parseable signature at all, and ``proof`` carries that signature string.
    Neither means a key was checked: :func:`_seal_check` does that using the
    verifier over the outgoing root's key that the caller supplies. A bundle
    whose declared digest differs from the policy bytes is refused here,
    before any key is consulted.

    Both layouts in the repository are read here:

    * Sigstore (``messageSignature``): the signature covers the policy's exact
      bytes, and the bundle states the digest it signed. That digest is checked
      here, so a bundle naming a different document is refused before any key
      is consulted; the signature itself is verified by :func:`_seal_check`.
    * change-harness envelope (``schema``/``document``/``fingerprint``): the
      envelope binds ``sha256:`` of the payload that was signed. That binding is
      checked here; the signature itself needs a verifier over the payload.

    Anything else is a placeholder, including the literal ``UNSIGNED``.
    """

    bundle = policy.with_suffix(".bundle")
    if not bundle.is_file():
        return False, "no signature bundle beside %s" % policy.name, None
    envelope = _read_json(bundle)
    if envelope is None:
        return False, "%s is unreadable" % bundle.name, None

    media = envelope.get("mediaType")
    if not isinstance(media, str):
        # A bare ``messageSignature`` is still a sigstore bundle; only a bundle
        # that names *another* format is refused, so a tamper cannot switch
        # layout to something this module silently accepts.
        if isinstance(envelope.get("messageSignature"), dict) and not envelope.get("schema"):
            media = _SIGSTORE_MEDIA_PREFIX
    if isinstance(media, str) and media.startswith(_SIGSTORE_MEDIA_PREFIX):
        if _unguessable_placeholder(envelope):
            return (False,
                    "%s is sealed with the literal value UNSIGNED" % bundle.name, None)
        signature, digest, _inline = _sigstore_parts(envelope)
        if signature is None:
            return False, "%s carries no signature" % bundle.name, None
        if digest:
            # A bundle that says it signed something else is not this policy's
            # seal, whatever its signature string claims (issue #587).
            try:
                actual = hashlib.sha256(policy.read_bytes()).digest()
            except OSError as exc:
                return False, "%s could not be read for a digest check: %s" % (
                    policy.name, exc), None
            if digest != actual:
                return False, ("%s names a digest of different content than %s"
                               % (bundle.name, policy.name)), None
        return True, "sealed by a sigstore bundle", SealProof(signature, bundle.name)

    if isinstance(envelope.get("signature"), str) or envelope.get("schema") is not None:
        try:
            parsed = root_sign.parse_bundle(envelope)
        except root_sign.RootSignError as exc:
            return False, "%s is not a change-harness signature: %s" % (bundle.name, exc), None
        if parsed["document"] != policy.name:
            return False, ("%s names %s, not %s"
                           % (bundle.name, parsed["document"], policy.name)), None
        return True, "sealed by a change-harness envelope", SealProof(
            parsed["signature"], bundle.name)

    return False, ("%s is neither a sigstore bundle nor a change-harness "
                   "envelope" % bundle.name), None


def _seal_check(
    tree: Path,
    policy: Path,
    *,
    trusted_key: Path | None,
    verifier: Callable[[bytes, str], bool] | None,
    payload: bytes | None = None,
) -> str | None:
    """Return why a sealed policy's signature did not verify, or ``None``.

    ``verifier`` is ``Verifier`` (``(payload, signature) -> bool``) from
    :mod:`change_harness.root.root_sign`, checked against ``trusted_key`` by the
    caller. Absence of either is a refusal: an unverifiable seal is not a seal.
    """

    present, why, proof = _seal_status(tree, policy)
    if not present:
        return why
    if verifier is None:
        return ("%s could not be verified: no verifier over the outgoing root's "
                "public key was supplied" % policy.name)
    if proof is None:
        return "%s has no parseable signature to verify" % policy.name

    if payload is None:
        payload = policy.read_bytes()
    sample = payload if isinstance(payload, (bytes, bytearray)) else None
    try:
        accepted = verifier(bytes(sample), proof.signature) is True
    except Exception as exc:  # noqa: BLE001 - an injected port; failing closed
        return "%s signature check could not run: %s" % (policy.name, exc)
    if not accepted:
        return ("%s is not signed by the key expected here (%s), so its seal is "
                "unproved"
                % (policy.name,
                   trusted_key.name if trusted_key is not None and trusted_key.name else "the outgoing root key"))
    return None


def _read_json_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _recovery_signing_body(declaration: dict[str, Any]) -> bytes:
    """The bytes the *incoming* root signs as its commitment.

    The whole declaration, canonical compact JSON - so the commitment covers
    ``outgoing`` (which root is retired), ``incoming`` (which key replaces it),
    ``last_seen_ref`` and the base policy digest. Canonical rather than the
    file's own bytes because an author may reformat JSON without changing what
    they meant; ``signature_digest`` is computed over this same form.
    """

    return json.dumps({k: v for k, v in declaration.items() if k != "signature_digest"},
                      sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _policy_digest(policy: Path) -> str | None:
    data = _read_json_bytes(policy)
    if data is None:
        return None
    try:
        document = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(document, dict):
        return None
    return root_sign.document_fingerprint(_recovery_signing_body(document))


def _declaration_signature_error(
    head: Path,
    declaration: dict[str, Any],
    base_tree: Path,
    trusted_key: Path | None,
    verifier: Callable[[bytes, str], bool] | None,
) -> str | None:
    """Is the recovery declaration signed by the root being retired?

    Two credentials, each checked against the key that can actually produce it:

    * the outgoing root signs ``root/trust-policy.json`` **as the base tree has
      it** - the exact document it is retiring from, not a summary the new key
      authored. Verified with the base tree's key through ``verifier``.
    * the incoming root signs its commitment (the declaration, canonical) and
      the old root's signature names that commitment's digest, so the two keys
      agree on one document: retiring the base root *in favour of* the new key.

    Neither signature is enough alone. The outgoing signature proves the
    deployment still holds the key; the commitment proves what it was used
    for. An attacker with a fresh key can produce the second and never the
    first; a copied signature over pending bytes can produce the first and not
    the second.
    """

    path = head / RECOVERY_SIGNATURE
    if not path.is_file():
        return ("root/recovery.json is not signed through the retiring root: "
                "%s is missing" % RECOVERY_SIGNATURE)
    declared = _normalise(declaration.get("policy_digest"))
    if declared is None:
        return ("root/recovery.json names no policy_digest, so it is not bound to "
                "the policy it retires")
    actual = _policy_digest(_anchor_policy(base_tree))
    if actual is None or _normalise(actual) != declared:
        return ("root/recovery.json names the policy digest %s, but the base "
                "tree's policy is %s"
                % (str(declared)[:17], str(actual)[:17]))
    commitment = _normalise(declaration.get("signature_digest"))
    if commitment is None:
        return ("root/recovery.json names no signature_digest, so nothing says "
                "the retiring root signed this retirement")
    if commitment != hashlib.sha256(_recovery_signing_body(declaration)).hexdigest():
        return ("root/recovery.json signature_digest %s is not the digest of its "
                "own commitment" % commitment[:17])

    try:
        envelope_raw = path.read_bytes()
        envelope = root_sign.parse_bundle(json.loads(envelope_raw.decode("utf-8-sig")))
    except (OSError, UnicodeDecodeError, ValueError, root_sign.RootSignError) as exc:
        return "%s is not a usable signature: %s" % (RECOVERY_SIGNATURE, exc)
    if envelope["document"] != "recovery.json":
        return "%s names %r, not recovery.json" % (RECOVERY_SIGNATURE, envelope["document"])
    if verifier is None:
        # A verifier over the outgoing root's key is the only way to know the
        # string in recovery.sig was made by the key being retired. Absent it,
        # refuse - a signature nobody could check is not a signature.
        return ("%s is present, but no verifier over the outgoing root's key was "
                "supplied, so the signature was not checked" % RECOVERY_SIGNATURE)
    try:
        accepted = verifier(_recovery_signing_body(declaration),
                            envelope["signature"]) is True
    except Exception as exc:  # noqa: BLE001 - an injected port; failing closed
        return "%s signature check could not run: %s" % (RECOVERY_SIGNATURE, exc)
    if not accepted:
        return ("%s does not verify with the root key being retired"
                % RECOVERY_SIGNATURE)
    if envelope["fingerprint"] != root_sign.document_fingerprint(
            _recovery_signing_body(declaration)):
        return ("%s does not bind this recovery.json: it names %s, the commitment "
                "is %s"
                % (RECOVERY_SIGNATURE, envelope["fingerprint"],
                   root_sign.document_fingerprint(_recovery_signing_body(declaration))))
    return None


def _stray_recovery_signature(base: Path, head: Path, changed: set[str]) -> str | None:
    """Did the pull request put a recovery signature outside the verified path?

    A recovery is signed-proof or no-op, so the only honest place for
    ``recovery.sig`` to appear is beside a declaration the classifier reads. If
    one shows up on a change that retires no root - or on one that does, by a
    path other than ``root/recovery.sig`` - it is evidence someone tried to
    produce a recovery without the old key and stage it elsewhere.
    """

    if not (head / RECOVERY_SIGNATURE).is_file() and not (base / RECOVERY_SIGNATURE).is_file():
        return None
    if RECOVERY_SIGNATURE in changed and _declares_retirement(base, head):
        # ADR 0029: the exemption is for a *retirement*, which is checked against
        # the outgoing root's signature. A `root-never-held` change also changes
        # the pin, so this test alone returns None for it - and a recovery.sig on
        # that path is exactly evidence someone produced a signature with the key
        # it claims was never held. Refuse it here rather than relying on the
        # never-held branch: a change staged this way should not reach there.
        #
        # Only the head-side declaration can narrow the exemption. Reading the
        # base's recovery.json would let an attacker put recovery.sig in a change
        # that declares no retirement at all, and hide behind the previous
        # declaration.
        if _declared_kind(head) != ROOT_NEVER_HELD_KIND:
            return None
        return ("%s is present on a change that declares the pinned key was "
                "never held, so there was never a key to sign it" % RECOVERY_SIGNATURE)
    if RECOVERY_SIGNATURE in changed and _declared_kind(head) == ROOT_ESTABLISHMENT_ATTESTED_KIND:
        # ADR 0033: a staged signature under the outgoing key is not compatible
        # with "the outgoing key is lost". The record names what the key signed;
        # a new signature is not one of those names, and the walk cannot see it.
        return ("%s is present on a change that declares the outgoing key is "
                "lost, so a fresh signature by it is not evidence of retirement"
                % RECOVERY_SIGNATURE)
    if RECOVERY_SIGNATURE in changed and _read_json(head / "root" / "recovery.json") is None:
        # Nothing is retiring, and nothing is declared. A signature with no
        # commitment is a pre-staged credential; refusing now keeps it from
        # sitting in the tree waiting for the next change to use it.
        return ("%s is offered with no root retirement and no recovery.json, so "
                "there is nothing for it to prove" % RECOVERY_SIGNATURE)
    return ("%s is present but no root retirement is being declared, so there is "
            "nothing for it to prove" % RECOVERY_SIGNATURE)


def _declared_kind(tree: Path) -> str | None:
    """The ``kind`` a tree's recovery.json declares, or ``None``."""

    declaration = _read_json(tree / "root" / "recovery.json")
    if declaration is None:
        return None
    kind = declaration.get("kind")
    return kind if isinstance(kind, str) else None


def _declares_retirement(base: Path, head: Path) -> bool:
    """Is head a change that retires the root base pins?

    Mirrors the classifier's own test: a root is being retired when the head
    names a different key from the one base pins. ``recovery.json`` alone is
    not a retirement - a same-key pull request carrying one is a no-op, and
    should not be able to make a stray ``recovery.sig`` look legitimate.
    """

    base_fp, _policy, base_sealed = anchor_of(base)
    if not base_fp or not base_sealed:
        return False
    head_fp = _trustees_fingerprint(head)
    return head_fp is not None and head_fp != base_fp


def _declared_kind_is_attested(tree: Path) -> bool:
    """Does this tree declare ``kind: root-establishment-attested``?"""

    return _declared_kind(tree) == ROOT_ESTABLISHMENT_ATTESTED_KIND


def _anchor_policy(tree: Path) -> Path:
    """The policy file that pins the root, whichever layout the tree uses."""

    _fp, policy, _sealed = anchor_of(tree)
    return policy if policy is not None else tree / ANCHOR_FILES[-1]


def outgoing_root_key(base: Path) -> Path | None:
    """The public key of the root ``base`` pins, for verifying a recovery.

    Read from the **base** tree, never the head: the head is the change, and a
    change that repoints the root must not also choose the key that checks its
    own credential. ``None`` when the base tree ships no readable key.
    """

    key = base / "root" / "trustees.public.pem"
    return key if key.is_file() else None


def _outgoing_key_error(
    base: Path,
    base_fp: str,
    outgoing_key: Path | None,
    *,
    verifier_supplied: bool,
    declares_never_held: bool = False,
    declares_no_outgoing_key: bool = False,
) -> str | None:
    """Why ``outgoing_key`` is not the key ``base`` pins, or ``None``.

    A recovery rests on a signature by the root being retired, so the key that
    checks that signature has to be *the key the base tree pins*. ``classify``
    is a module-level function anyone can call, which means "the caller passed
    the outgoing key" is a claim, not a fact. The head's key passed here would
    let a fresh key vouch for the very swap it is proposing: the deposit is
    self-signed and every check downstream passes.

    So the source is derived here, from ``base``, and the parameter is only
    cross-checked against it. Three cases:

    * no key argument -> allowed only when no verifier was supplied either, so
      the existing "no verifier over the outgoing root's public key was
      supplied" refusal is the one the caller sees. A verifier *with* no key is
      ambiguous - which key is it bound to? - and is refused here;
    * no key shipped by ``base`` -> refused: there is nothing to check against;
    * a key that does not hash to ``base_fp`` -> refused: it is some other key
      (typically the head's), and accepting it adopts its authority;
    * the right key -> allowed, and ``base``'s own copy is what gets used.

    The comparison is the SHA-256 of the PEM's DER body, the same digest
    ``_public_key_fingerprint`` computes, so it works for any key a real tree
    would ship. ``base_fp`` and the digest are both ``_normalise``d so a
    colon-separated, bare-hex, or ``sha256:`` fingerprint compares equal.
    """

    if outgoing_key is None:
        # ADR 0029: a change that declares the pinned key was never held has no
        # outgoing key to supply, by construction. ADR 0033's attested path is
        # the same absence for a different reason: the key existed and is gone.
        # Both are only harmless when the change says so; anything else that
        # supplies a verifier still has to name the key it is bound to.
        if declares_never_held or declares_no_outgoing_key:
            return None
        if not verifier_supplied:
            return None
        return ("a recovery is admitted on the outgoing root's signature, but no "
                "key was supplied to check it")

    expected_pem = base / "root" / "trustees.public.pem"
    if not expected_pem.is_file():
        return ("the base tree pins %s but ships no root/trustees.public.pem to "
                "check its signature against" % base_fp[:17])

    import base64
    import binascii
    import hashlib

    def digest_of(path: Path) -> str | None:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        body = "".join(
            line for line in text.splitlines() if not line.startswith("-----")).strip()
        if not body:
            return None
        try:
            der = base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError):
            return None
        return hashlib.sha256(der).hexdigest()

    supplied = digest_of(outgoing_key)
    if supplied is None:
        return ("the outgoing key %s is not a readable PEM public key, so a "
                "recovery cannot be checked against it" % outgoing_key.name)

    expected = digest_of(expected_pem)
    if _normalise(expected) != _normalise(base_fp):
        return ("the base tree pins %s but ships root/trustees.public.pem as the "
                "key %s" % (base_fp[:17], str(expected)[:17]))

    if supplied != expected:
        return ("the outgoing key supplied is %s, not the root the base tree pins "
                "(%s); a recovery is admitted only on the retiring root's "
                "signature" % (supplied[:17], base_fp[:17]))
    return None


def classify(
    base: Path,
    head: Path,
    changed: Iterable[str],
    *,
    outgoing_key: Path | None = None,
    outgoing_verifier_for: Callable[[Path], Callable[[bytes, str], bool] | None] | None = None,
    incoming_verifier: Callable[[Path], Callable[[bytes, str], bool] | None] | None = None,
    root_evidence: "RootEvidence | None",
) -> Verdict:
    """Decide whether ``head`` is a permitted root establishment over ``base``.

    ``base`` and ``head`` are trees on disk; ``changed`` is the pull request's
    file list. Both trees are required: reading one side cannot detect a
    removal, and that blind spot is what the first draft of this design had.

    This function does **not** see the actor and therefore cannot admit a
    genesis: installing a root where none is pinned has no signature to check,
    so the only thing that separates it from "anyone may install a root" is
    who is asking. :func:`classify_for_actor` is the entry point for callers
    that have an actor; this one is the tree comparison underneath it.

    A recovery does have a signature to check, and it is the *outgoing* root's:
    ``outgoing_key`` is that key and ``outgoing_verifier_for(path)`` builds a
    verifier against it. ``outgoing_key`` is **not** trusted as named: this
    function derives the retiring root from ``base`` and refuses a key that is
    not that root's (see :func:`_outgoing_key_error`). A caller that passes the
    head's key, hoping to let a fresh key sign its own swap, gets ``tampering``.
    Either input may be absent, and then a recovery is refused rather than
    admitted on a string in a JSON file. Genesis never reads them, so an
    unverifiable first ceremony is still a first ceremony.

    ADR 0029's ``root-never-held`` shape is checked here for everything that is
    visible in the two trees: the declaration moves the pin, the surrender
    record names the base anchor, the incoming seal is verified by the incoming
    key. What this function does **not** do is read git, so it cannot settle
    G1-G3. It names the shape (``ROOT_NEVER_HELD``) and stops; the walk that
    decides the admission lives in :func:`change_harness.verification.verify.
    _establishment_verdict`, which calls this classifier and then judges the
    history it walked. A caller that cannot walk history gets a name, never an
    admission.
    """

    changed_set = _changed_set(changed)

    outside = sorted(changed_set - ESTABLISHMENT_PATHS)
    if outside:
        return Verdict(NOT_ESTABLISHMENT,
                       "touches %s, which is outside the establishment path set"
                       % ", ".join(outside[:3]))

    base_fp, base_policy_path, base_sealed = anchor_of(base)
    declaration = _read_json(head / "root" / "recovery.json")

    # ADR 0029: a permanent surrender is not a fact any later change may erase.
    # Read both sides: a removal is visible only as the disagreement between
    # them, the same rule the whole module is built on.
    surrender_error = _surrender_appendix_error(base, head)
    if surrender_error:
        return Verdict(TAMPERING, surrender_error,
                       outgoing=base_fp, incoming=_trustees_fingerprint(head))

    stray = _stray_recovery_signature(base, head, changed_set)
    if stray:
        return Verdict(TAMPERING, stray,
                       outgoing=base_fp, incoming=_trustees_fingerprint(head))

    # ---- genesis: the base tree pins no root ------------------------------
    if not base_fp or not base_sealed:
        if declaration is not None:
            return Verdict(TAMPERING,
                           "declares a retirement on a tree that pins no root")
        incoming = _trustees_fingerprint(head)
        if incoming is None:
            return Verdict(TAMPERING,
                           "no root/trustees.yaml in the tree being installed")
        problem = _consistency_error(head, incoming, require_seal=False)
        if problem:
            return Verdict(TAMPERING, problem)
        return Verdict(GENESIS,
                       "the base tree pins no root; installing %s" % incoming[:17],
                       incoming=incoming)

    # A sealed base must have an anchor policy to build the outgoing-root
    # verifier from. Refuse rather than pass None into a verifier factory.
    if base_policy_path is None:
        return Verdict(TAMPERING, "the base tree has no anchor policy",
                       outgoing=base_fp)

    # ---- a root is pinned. Both sides have to agree about it. -------------
    head_fp = _trustees_fingerprint(head)
    if head_fp is None:
        return Verdict(
            TAMPERING,
            "the base tree pins %s but the pull request has no root/trustees.yaml"
            % base_fp[:17],
            outgoing=base_fp)

    if head_fp == base_fp:
        # Same key. Only legitimate if the policy was not quietly re-pointed.
        new_fp, _, new_sealed = anchor_of(head)
        if not new_sealed:
            return Verdict(TAMPERING,
                           "the pull request leaves the policy unsealed",
                           outgoing=base_fp, incoming=new_fp)
        if new_fp != base_fp:
            return Verdict(TAMPERING,
                           "the policy names %s while trustees.yaml names %s"
                           % (str(new_fp)[:17], head_fp[:17]),
                           outgoing=base_fp, incoming=head_fp)
        problem = _consistency_error(head, head_fp, require_seal=False)
        if problem:
            return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp)
        return Verdict(NO_OP, "the root is unchanged",
                       outgoing=base_fp, incoming=head_fp)

    # ---- a different key: this is a retirement, and must be declared ------
    if declaration is None:
        return Verdict(
            NOT_DECLARED,
            "the root changes from %s to %s with no root/recovery.json"
            % (base_fp[:17], head_fp[:17]),
            outgoing=base_fp, incoming=head_fp)

    problem = _declaration_error(declaration, base_fp, head_fp)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp)

    # ADR 0033, before the compromised branch: a record outside the tree admits
    # this change. The trees are checked exactly as for the keyless path - the
    # incoming policy sealed and verified by the incoming key, the pin moved,
    # the declaration naming both anchors - and the result is a *name*. The
    # record, its digest, the installation bound and the ledger are decided in
    # verify, which is the only place that can read them.
    if declaration.get("kind") == ROOT_ESTABLISHMENT_ATTESTED_KIND:
        return _attested_verdict(
            head, declaration,
            base_fp=base_fp, head_fp=head_fp,
            incoming_verifier=incoming_verifier,
        )

    # ADR 0029: the deployment declares the root it pins was never held. This is
    # evaluated before the recovery checks because the shape is the opposite of
    # a recovery's: there is no outgoing signature to find, and the incoming key
    # is the only cryptography in the change, so its seal must be verified for
    # real.
    if declaration.get("kind") == ROOT_NEVER_HELD_KIND:
        return _never_held_verdict(
            base, head, changed_set, declaration,
            base_fp=base_fp, head_fp=head_fp,
            incoming_verifier=incoming_verifier,
        )

    # A compromised root is not just a root that changed: it is a root whose old
    # authority must stop working. ADR 0028:107-110 says such a recovery revokes
    # outstanding permits by bumping the epoch, and verify.live_binding_errors
    # enforces that by refusing any permit whose epoch is stale. But nothing
    # required the bump, so kind=compromised used to be accepted as a plain
    # rotation - the promise held only as long as nobody noticed.
    #
    # The check is on the effect, not the label: accept a compromised recovery
    # only when the head tree advances the epoch. A kind that says 'revoked' while
    # the number stays put is refused, because a label is not evidence (the same
    # rule that decides S4).
    if declaration.get("kind") == "compromised":
        base_epoch = _epoch_of(base)
        head_epoch = _epoch_of(head)
        if base_epoch is None or head_epoch is None:
            return Verdict(
                TAMPERING,
                "a compromised recovery needs an epoch to advance, but "
                "%s carries none" % ("both trees" if base_epoch is None else "the head"),
                outgoing=base_fp, incoming=head_fp)
        if head_epoch <= base_epoch:
            return Verdict(
                TAMPERING,
                "a compromised recovery revokes permits by advancing the epoch, "
                "but it goes from %d to %d; outstanding permits would survive"
                % (base_epoch, head_epoch),
                outgoing=base_fp, incoming=head_fp)

    new_fp, _, new_sealed = anchor_of(head)
    if not new_sealed:
        return Verdict(TAMPERING,
                       "the recovered policy is not sealed",
                       outgoing=base_fp, incoming=head_fp)
    if new_fp != head_fp:
        return Verdict(TAMPERING,
                       "the policy names %s while trustees.yaml names %s"
                       % (str(new_fp)[:17], head_fp[:17]),
                       outgoing=base_fp, incoming=head_fp)

    # The key a recovery is checked against is the one *base* pins, and this
    # function derives it rather than believing the caller. ``outgoing_key`` is
    # only cross-checked against that derivation: a caller that supplies the
    # head's key (or any other) is refused here, before any signature is
    # consulted, so a fresh key cannot vouch for the swap it proposes.
    pinned_key = _outgoing_key_error(
        base, base_fp, outgoing_key,
        verifier_supplied=outgoing_verifier_for is not None,
        declares_never_held=(
            (declaration or {}).get("kind") == ROOT_NEVER_HELD_KIND),
        # ADR 0033: this path also has no outgoing key by construction, and the
        # function it is handed for the seal check answers ``None`` on every
        # call. That is a statement about the missing key, not a wiring fault.
        declares_no_outgoing_key=(
            (declaration or {}).get("kind") == ROOT_ESTABLISHMENT_ATTESTED_KIND))
    if pinned_key:
        return Verdict(TAMPERING, pinned_key, outgoing=base_fp, incoming=head_fp)
    base_key_path = base / "root" / "trustees.public.pem"

    # A lost-key recovery cannot be signed: the deployment does not hold the key it
    # is retiring. ADR 0028 makes that recoverable on repository ownership; the trees
    # are identical to an attacker swapping a root they never held, so the decision
    # moves to classify_for_actor, which has the actor and can take evidence.
    #
    # require_seal=False is what lets this reach a verdict at all. It governs only
    # ABSENCE ("a policy with no bundle is refused"), and a keyless recovery still
    # carries a bundle signed by the incoming root. What cannot run is the
    # verification - verify_seal=False - because _seal_check refuses an absent
    # verifier, and for this shape there is no key to verify with. The shape checks
    # still run: the bundle parses, names this policy, and the policy agrees with
    # trustees.yaml.
    keyless = (
        not (head / RECOVERY_SIGNATURE).is_file()
        and declaration.get("kind") == "lost-key"
    )

    problem = _consistency_error(
        head, head_fp,
        require_seal=not keyless,
        verify_seal=False if keyless else None,
        trusted_key=base_key_path, verifier_for=outgoing_verifier_for)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp)

    if keyless:
        # ``root_evidence`` is required, so ``None`` can only be reached by a
        # caller that bypassed the signature. It is read the same way as
        # RootEvidence.absent(): as silence, which never admits.
        unused = root_evidence is not None and root_evidence.proves_unused
        return Verdict(
            RETIREMENT_WITHOUT_KEY,
            "retiring %s without a signature: the deployment does not hold that key"
            % base_fp[:17],
            outgoing=base_fp, incoming=head_fp,
            extra={
                "keyless": True,
                "evidence_proves_unused": unused,
                "evidence_detail": (
                    root_evidence.detail if root_evidence else "none supplied"),
            })

    problem = _declaration_signature_error(
        head, declaration, base, base_key_path,
        outgoing_verifier_for(base_policy_path) if outgoing_verifier_for is not None else None)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp)

    return Verdict(RECOVERY,
                   "retiring %s, installing %s" % (base_fp[:17], head_fp[:17]),
                   outgoing=base_fp, incoming=head_fp)


def _surrender_appendix_error(base: Path, head: Path) -> str | None:
    """Is the surrender record being shrunk instead of appended to?

    ADR 0029 Q5: ``root/root-surrenders.json`` is additive only. An entry may
    be appended, never removed or edited, because the surrender *is* the cost
    that makes this path once-only. A change that removes or rewrites an entry
    is tampering - and the only way to see the removal is to read both sides.

    An unparseable file is refused rather than treated as empty: "nobody
    surrendered" and "the record cannot be read" must not be the same answer.
    """

    base_path = base / "root" / "root-surrenders.json"
    head_path = head / "root" / "root-surrenders.json"
    if not base_path.is_file():
        return None
    declared = _read_json(base_path)
    if declared is None:
        return ("the base tree's %s is unreadable, so the record of what was "
                "surrendered cannot be checked" % SURRENDERS)
    if not head_path.is_file():
        return ("%s is removed; a surrender is permanent and the record of it "
                "may not be deleted" % SURRENDERS)
    current = _read_json(head_path)
    if current is None:
        return "%s is unreadable in the change" % SURRENDERS
    kept = _surrender_entries(declared)
    now = _surrender_entries(current)
    # ``_surrender_entries`` returns reverse document order, so a plain multiset
    # removal can only remove an entry the head still carries - a head that
    # reorders entries still holds each one, which is exactly the append-only
    # contract: an entry may move, it may not disappear. Each kept entry is
    # matched at most once (a head that duplicates an entry still holds it once
    # for each base copy), so a duplicated entry cannot stand in for a dropped
    # one of the same fingerprint by virtue of the walk ordering.
    remaining = list(now)
    for entry in kept:
        try:
            remaining.remove(entry)
        except ValueError:
            return ("%s loses the entry for %s; a surrender may be added to, "
                    "never removed or rewritten"
                    % (SURRENDERS, str(entry.get("fingerprint"))[:17]))
    return None


def _surrender_entries(document: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Every surrender entry a record carries, in reverse document order.

    An entry is reachable from the top level through the chain ``surrender``,
    then ``previous``. That chain is the documented shape: a second admission
    cannot overwrite the first entry, so an append nests the previous chain
    under ``previous`` rather than editing it.

    An earlier reader followed the same chain. The reviewer's bypass (#622) was
    not the reader but what the caller compared: it compared the *first* entry
    only, so a head that replaced ``surrender`` and dropped ``previous`` read as
    a legitimate record. Reading every entry the chain reaches, and requiring
    each base entry to be present in the head's set
    (:func:`_surrender_appendix_error`), closes that: the dropped parent entry
    is simply not among the entries any longer.

    Returns the entries in reverse document order, so
    :func:`_surrender_appendix_error` removes at most one head entry per base
    entry.
    """

    return list(reversed(_surrender_spine_entries(document)))


def _surrender_spine_entries(document: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The entries on the one chain a surrender record is allowed to have."""

    entries: list[dict[str, Any]] = []
    node: Any = document
    while isinstance(node, dict):
        entry = node.get("surrender")
        if isinstance(entry, dict):
            entries.append(entry)
            node = entry.get("previous")
        else:
            break
    return entries


def _has_surrendered_for(tree: Path, fingerprint: str | None) -> bool:
    """Does ``tree``'s surrender record name ``fingerprint`` anywhere?"""

    document = _read_json(tree / "root" / "root-surrenders.json")
    if document is None:
        return False
    wanted = _normalise(fingerprint)
    if wanted is None:
        return False
    return any(_normalise(entry.get("fingerprint")) == wanted
               for entry in _surrender_entries(document))


def _never_held_surrender_error(head: Path, base_fp: str) -> str | None:
    """Is the change's surrender record the one ADR 0029 Q5 describes?

    It must declare the base anchor as surrendered, and it must be a record
    this module can read back later - otherwise a later change inherits nothing
    and the path becomes repeatable.

    Every entry is checked, not just the top one. The documented shape is a
    single entry, but :func:`_surrender_entries` accepts nesting (a second
    admission appends under ``previous``), and a nested entry that names a
    different kind or fingerprint, or says nothing was surrendered, is a record
    that cannot be read back honestly. Checking ``entries[0]`` and ignoring the
    rest let such an entry through as long as the first one was well-formed.
    """

    document = _read_json(head / "root" / "root-surrenders.json")
    if document is None:
        return ("a deployment that pins a root it never held must surrender the "
                "keyless path in %s, and none is supplied" % SURRENDERS)
    if document.get("schema") != SURRENDERS_SCHEMA:
        return ("%s has the wrong schema: %r"
                % (SURRENDERS, document.get("schema")))
    entries = _surrender_entries(document)
    if not entries:
        return "%s carries no surrender entry" % SURRENDERS
    for entry in entries:
        if entry.get("kind") != ROOT_NEVER_HELD_KIND:
            return ("%s surrenders kind %r, not %r"
                    % (SURRENDERS, entry.get("kind"), ROOT_NEVER_HELD_KIND))
        if _normalise(entry.get("fingerprint")) != _normalise(base_fp):
            return ("%s surrenders %s, but the base tree pins %s"
                    % (SURRENDERS, str(_normalise(entry.get("fingerprint")) or "")[:17],
                       str(_normalise(base_fp) or "")[:17]))
        if not entry.get("surrender"):
            return "%s says nothing was surrendered" % SURRENDERS
    return None


def _attested_verdict(
    head: Path,
    declaration: dict[str, Any],
    *,
    base_fp: str,
    head_fp: str,
    incoming_verifier: Callable[[Path], Callable[[bytes, str], bool] | None] | None,
) -> Verdict:
    """ADR 0033's *tree-visible* conditions for a ``root-establishment-attested``
    change.

    Only what the two trees show: the incoming policy names the incoming
    trustees and is sealed by the *incoming* key, and the declaration's
    ``known_use`` pointer is present in the shape R2 compares. R1's
    one-installation bound, R2's digest measurement, R3's record, R4's reviewed
    digest, R5's ledger walk, R6's stray signatures and R7's authority are all
    decided in :func:`change_harness.verification.verify._attested_admission`.

    Nothing here admits. The returned verdict is named
    ``ROOT_ESTABLISHMENT_ATTESTED`` and is absent from ``ADMITTED`` by
    construction, so a caller that stops here has a name and no admission -
    which is the property ADR 0033 requires of ``classify``.
    """

    if not isinstance(declaration.get("known_use"), dict):
        return Verdict(
            TAMPERING,
            "root/recovery.json declares %s but carries no known_use pointer to "
            "the record that admits it" % ROOT_ESTABLISHMENT_ATTESTED_KIND,
            outgoing=base_fp, incoming=head_fp)

    new_fp, _, new_sealed = anchor_of(head)
    if not new_sealed:
        return Verdict(TAMPERING, "the installed policy is not sealed",
                       outgoing=base_fp, incoming=head_fp)
    if new_fp != head_fp:
        return Verdict(TAMPERING,
                       "the policy names %s while trustees.yaml names %s"
                       % (str(new_fp)[:17], head_fp[:17]),
                       outgoing=base_fp, incoming=head_fp)

    problem = _consistency_error(
        head, head_fp,
        require_seal=True,
        verify_seal=True,
        trusted_key=head / "root" / "trustees.public.pem",
        verifier_for=incoming_verifier)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp)

    return Verdict(
        ROOT_ESTABLISHMENT_ATTESTED,
        "the trees are shaped like an establishment from an external record; "
        "R1-R7 are decided in verify, which reads the record and the history",
        outgoing=base_fp, incoming=head_fp,
        extra={"attested": True})


def _never_held_verdict(
    base: Path,
    head: Path,
    changed_set: set[str],
    declaration: dict[str, Any],
    *,
    base_fp: str,
    head_fp: str,
    incoming_verifier: Callable[[Path], Callable[[bytes, str], bool] | None] | None,
) -> Verdict:
    """ADR 0029's *tree-visible* conditions for a ``root-never-held`` change.

    This checks only what the two trees show: no prior surrender in the base,
    no staged recovery signature, a surrender record naming the base anchor, an
    incoming policy that names the trustees and is sealed by the incoming key.
    It does **not** read history and does not decide G1-G3 - that is
    :func:`change_harness.verification.verify._establishment_verdict`'s job, and nothing
    here may be mistaken for it. A change that passes here is *named*
    ``ROOT_NEVER_HELD`` but never admitted; the caller sees the name and the
    fact that it proves nothing on its own.

    A root/root-surrenders.json already in the base tree refuses this path
    outright. G1/G2 fail for the same change on the next attempt anyway (the new
    identity's introduction commit's parent does contain a root), but saying so
    here means the refusal names the reason instead of arriving as a shape
    mismatch.
    """

    if _read_json(base / "root" / "root-surrenders.json") is not None:
        return Verdict(
            TAMPERING,
            "this deployment has already surrendered the keyless path; %s is "
            "present in the base tree and the path is not repeatable" % SURRENDERS,
            outgoing=base_fp, incoming=head_fp)

    # A signature by a key that was never held is a contradiction, and a staged
    # one is evidence someone produced a root signature. G3 should already have
    # found it; this refuses it even when the walk was pointed elsewhere.
    if RECOVERY_SIGNATURE in changed_set or (head / RECOVERY_SIGNATURE).is_file():
        return Verdict(
            TAMPERING,
            "%s is present on a change that declares the pinned key was never "
            "held; a signature by that key would contradict the declaration"
            % RECOVERY_SIGNATURE,
            outgoing=base_fp, incoming=head_fp)

    problem = _never_held_surrender_error(head, base_fp)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp)

    new_fp, _, new_sealed = anchor_of(head)
    if not new_sealed:
        return Verdict(TAMPERING, "the installed policy is not sealed",
                       outgoing=base_fp, incoming=head_fp)
    if new_fp != head_fp:
        return Verdict(TAMPERING,
                       "the policy names %s while trustees.yaml names %s"
                       % (str(new_fp)[:17], head_fp[:17]),
                       outgoing=base_fp, incoming=head_fp)

    # The only cryptography in the change, and it must be a real verification
    # against the key being installed. Unlike a recovery, no outgoing key exists
    # to check, and unlike the keyless path there is no shape-only reading that
    # would leave the installed root proved by nobody - which is how a
    # deployment ends up pinning a key it cannot use.
    #
    # There is deliberately no separate "no verifier was supplied" branch here:
    # an absent verifier reaches ``_consistency_error`` and is refused by
    # ``_seal_check`` with the reason that names the policy, which is the same
    # decision stated once instead of twice. A branch above it would be a line
    # no behavioural test can distinguish - and two places to keep in step.
    problem = _consistency_error(
        head, head_fp,
        require_seal=True,
        verify_seal=True,
        trusted_key=head / "root" / "trustees.public.pem",
        verifier_for=incoming_verifier)
    if problem:
        return Verdict(TAMPERING, problem, outgoing=base_fp, incoming=head_fp)

    # Every tree-visible condition holds. The history facts (G1-G4) do not, and
    # this function does not read git: it *names* the shape and leaves the walk
    # - and the admission - to verify._establishment_verdict. Naming is not
    # admitting: the Verdict returned here is never in ADMITTED, and the one
    # field it carries is a boolean that says "this is that name".
    return Verdict(
        ROOT_NEVER_HELD,
        "the trees are shaped like a never-held establishment; the history "
        "criteria (G1-G4) are decided by the walk in verify",
        outgoing=base_fp, incoming=head_fp,
        extra={"never_held": True})


def never_held_verdict(
    base: Path,
    head: Path,
    changed: Iterable[str],
    owner: str | None,
    authority: Callable[[str | None], bool | None] | None,
    *,
    outgoing_key: Path | None = None,
    incoming_verifier: Callable[[Path], Callable[[bytes, str], bool] | None] | None = None,
    root_evidence: "RootEvidence | None",
) -> EstablishmentVerdict:
    """Every condition the *trees* can settle for a ``root-never-held`` change.

    One statement of the rule, in one place. ``classify_for_actor`` branches on
    this kind for the same reason it branches on ``RETIREMENT_WITHOUT_KEY`` -
    the owner must be established before the change is considered - so this
    function does the owner gate itself and then calls
    :func:`classify_for_actor`, which returns the (never admitting) name. The
    walk in :mod:`verify` is the caller that decides the admission.

    There is deliberately **no** parameter for the history, and no structure in
    this package that carries one. An earlier design handed a summary in and
    had the classifier compare its self-reported fields against the base tree;
    those fields all describe the summary itself (``walked``,
    ``introduced_whole``, an empty verified tuple), so any writer could produce
    an admitting one without ever reading git. A guarding ``__post_init__`` does
    not fix that: the constructor has no repository. The only sound arrangement
    is that the code which decides "nothing verifies under this key" is the
    code that ran the verifier, and that code lives in ``verify``.
    """

    return classify_for_actor(
        base, head, changed, owner, authority,
        outgoing_key=outgoing_key,
        incoming_verifier=incoming_verifier,
        root_evidence=root_evidence)


def _declaration_error(
    declaration: dict[str, Any],
    base_fp: str,
    head_fp: str,
) -> str | None:
    """Everything ``root/recovery.json`` has to satisfy to mean anything."""

    if declaration.get("schema") != RECOVERY_SCHEMA:
        return "root/recovery.json has the wrong schema: %r" % declaration.get("schema")
    if declaration.get("kind") not in (
            "lost-key", "compromised", ROOT_NEVER_HELD_KIND,
            ROOT_ESTABLISHMENT_ATTESTED_KIND):
        return ("root/recovery.json kind must be lost-key, compromised, %s or %s"
                % (ROOT_NEVER_HELD_KIND, ROOT_ESTABLISHMENT_ATTESTED_KIND))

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
    # ADR 0033: an attested establishment names its use in `known_use` and has
    # no `reason` or `last_seen_ref` of its own - those live in the record that
    # admits it, outside this tree. Requiring them here would either be
    # satisfied by text the pull request made up (a reason is not evidence), or
    # refuse the path for the shape it is supposed to have.
    if declaration.get("kind") == ROOT_ESTABLISHMENT_ATTESTED_KIND:
        use = declaration.get("known_use")
        if not isinstance(use, dict):
            return "root/recovery.json must carry a known_use pointer for %s" % (
                ROOT_ESTABLISHMENT_ATTESTED_KIND,)
        if not isinstance(use.get("artifact"), str) or not use.get("artifact"):
            return "root/recovery.json known_use names no artifact"
        if not isinstance(use.get("policy_sha"), str) or not use.get("policy_sha"):
            return "root/recovery.json known_use names no policy_sha"
        # The record that admits this change carries the operator's full
        # statement (`claim.outgoing.known_use`). What the change carries is a
        # pointer to it; a `reason` here would be text the pull request wrote
        # about itself, which ADR 0033 §"why not in the pull request" refuses.
        return None
    if not outgoing.get("last_seen_ref"):
        return "root/recovery.json names no outgoing.last_seen_ref"
    if not declaration.get("reason"):
        return "root/recovery.json gives no reason"
    policy_digest = _normalise(declaration.get("policy_digest"))
    if policy_digest is not None and len(policy_digest) != 64:
        return "root/recovery.json policy_digest is not a sha256 digest"
    signature_digest = _normalise(declaration.get("signature_digest"))
    if signature_digest is not None and len(signature_digest) != 64:
        return "root/recovery.json signature_digest is not a sha256 digest"
    return None


def _consistency_error(
    tree: Path,
    fingerprint: str,
    *,
    require_seal: bool = True,
    verify_seal: bool | None = None,
    trusted_key: Path | None = None,
    verifier: Callable[[bytes, str], bool] | None = None,
    verifier_for: Callable[[Path], Callable[[bytes, str], bool] | None] | None = None,
) -> str | None:
    """The incoming identity must agree with itself, and be sealed.

    ``verify_seal`` has three states, because the two callers ask two different
    questions and one value cannot carry both (#579 review):

    * ``True`` - a recovery. The seal must be cryptographically verified by the
      outgoing root's key. ``False`` is the only safe alternative, and it is
      refused: a signature nobody checked is not proof.
    * ``False`` - *shape only*. The bundle must be a signature this module can
      parse, but its cryptography is not checked here. This is for callers that
      hold no key at all - a no-op, where nothing is being retired - and for
      the unit that tests fingerprint normalisation.

    ``require_seal`` is only about absence: when ``False`` (genesis), a policy
    with no bundle is fine; when ``True``, a missing bundle is refused.
    """

    if verify_seal is None:
        verify_seal = require_seal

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
    for name in ANCHOR_FILES:
        policy = tree / name
        if not policy.is_file():
            continue
        sealed, why, _proof = _seal_status(tree, policy)
        if not sealed and require_seal:
            return why
        if not sealed and policy.with_suffix(".bundle").is_file():
            # Genesis: absence is fine, a bundle that is there and is not
            # a signature is not. A placeholder proves nothing and invites
            # readers to believe a key exists.
            return why
        if sealed and verify_seal:
            # Recovery: the seal has to be by the key being retired. A signature
            # that verifies against the incoming key proves the deployment can
            # sign with the key it is installing - not that it ever held the one
            # it is retiring - so it is not the credential a recovery rests on.
            check = verifier_for(policy) if verifier_for is not None else verifier
            problem = _seal_check(
                tree, policy, trusted_key=trusted_key, verifier=check,
                payload=policy.read_bytes())
            if problem:
                return problem
    return None
