"""Structural verification for Change Harness evidence and permits."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_QUORUM_RISKS = frozenset({"R1", "R2", "R3"})

#: Paths a standing grant may never delegate, restated in the verifier itself.
#: This is intentionally a separate copy of the rules in ``grants``: the two
#: barriers must be able to fail independently, so deleting one does not
#: silently remove the other.
_NON_DELEGABLE_PREFIXES = (
    "root/",
    ".github/",
    "spec/",
    "policies/",
    "gate/",
    "src/change_harness/verify.py",
    "src/change_harness/grants.py",
    "src/change_harness/r3_seats.py",
    "src/change_harness/hidden_tests.py",
    "src/change_harness/review_policy.py",
    "tools/build_action_bundle.py",
)


def _resolve_for_barriers(path: str) -> str:
    """The resolved form of ``path``, for prefix barriers only.

    A barrier that compares names must compare the destination: "a/../root/x"
    and "root/x" are the same file, and only one of the two spellings starts
    with "root/". This is a private copy of the grant module's helper on
    purpose - see the comment at its call site.
    """

    cleaned = path.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.lstrip("/")
    if not cleaned:
        return cleaned
    return posixpath.normpath(cleaned)


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def digest(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


_LEGACY_AUTHORITY_SET_HASH = digest({"seats": ["author", "reviewer", "verifier"]})

#: The single C0 failure string every root-approval failure collapses into.
#: ADR 0013 鎼?: the existing test, the existing CI comment text, and the
#: "fail closed" expectation all key off this exact sentence, so
#: ``_c0_approval_errors`` always appends it. The specific reasons are reported
#: as well, so a red PR says *why*.
C0_APPROVAL_ERROR = "C0 change requires root approval"

if TYPE_CHECKING:  # pragma: no cover - type-checking only
    from . import root_establishment



def git_changed_paths(repo: Path, base: str, head: str) -> list[str]:
    """Recompute the ``--no-renames`` changed path set from the base tree.

    The verifier must not depend on the caller handing it the changed paths:
    they are derivable from the two commits it is already binding. This mirrors
    the build script's exact git invocation so the two ends hash the same
    universe. A git failure is raised for the caller to turn into a refusal.
    """

    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", "-z",
         "--no-renames", base, head],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git diff failed")
    return [line for line in result.stdout.split("\0") if line]


def _risk_class(bundle: dict[str, Any], permit: dict[str, Any]) -> str:
    policy = bundle.get("policy")
    risk = policy.get("risk_class") if isinstance(policy, dict) else None
    if not risk:
        risk = permit.get("risk_class")
    return risk.strip().upper() if isinstance(risk, str) else ""


def _is_sha256(value: object) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _quorum_principal_errors(
    risk_class: str,
    accepted: object,
    required: object,
    *,
    source: str,
) -> list[str]:
    """Validate the durable quorum summary: distinct principals and seats."""

    errors: list[str] = []
    if (
        not isinstance(accepted, list)
        or not accepted
        or not all(isinstance(item, str) and item.strip() for item in accepted)
    ):
        errors.append(f"{risk_class} change {source} has no accepted principals")
        return errors
    unique = set(accepted)
    if len(unique) != len(accepted):
        errors.append(
            f"{risk_class} change {source} has duplicate accepted principals"
        )
    if (
        isinstance(required, bool)
        or not isinstance(required, int)
        or required < 1
    ):
        errors.append(f"{risk_class} change {source} has no positive required_seats")
    elif len(unique) < required:
        errors.append(
            f"{risk_class} change {source} accepted {len(unique)} principals "
            f"for {required} required seats"
        )
    return errors


def admission_quorum_errors(
    quorum: object,
    *,
    risk_class: str,
    admission: dict[str, Any] | None = None,
    permit: dict[str, Any] | None = None,
) -> list[str]:
    """Validate a bound ``admission_quorum`` summary.

    ``permit`` is optional so the permit issuer can validate the quorum record
    before it builds the permit that binds its digest.
    """

    if not isinstance(quorum, dict):
        return [f"{risk_class} change admission_quorum is not an object"]
    errors: list[str] = []
    for name in (
        "verdict_digest",
        "authority_set_hash",
        "attestation_set_digest",
        "registry_digest",
    ):
        if not _is_sha256(quorum.get(name)):
            errors.append(
                f"{risk_class} change admission_quorum {name} is not "
                "sha256:<64 lowercase hex>"
            )

    authority = quorum.get("authority_set_hash")
    if isinstance(authority, str):
        if not authority:
            errors.append(
                f"{risk_class} change admission_quorum authority_set_hash is empty"
            )
        elif authority == _LEGACY_AUTHORITY_SET_HASH:
            errors.append(
                f"{risk_class} change admission_quorum authority_set_hash is the "
                "legacy placeholder"
            )
        if isinstance(admission, dict):
            if admission.get("authority_set_hash") != authority:
                errors.append(
                    f"{risk_class} change admission_quorum authority_set_hash "
                    "does not match admission"
                )
        if isinstance(permit, dict):
            permit_authority = permit.get("authority_set_hash")
            if not permit_authority:
                errors.append("permit has no authority_set_hash")
            elif permit_authority != authority:
                errors.append(
                    f"{risk_class} change admission_quorum authority_set_hash "
                    "does not match permit"
                )

    errors.extend(
        _quorum_principal_errors(
            risk_class,
            quorum.get("accepted_principals"),
            quorum.get("required_seats"),
            source="admission_quorum",
        )
    )
    for name in ("registry_version", "registry_epoch"):
        value = quorum.get(name)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value < 0
        ):
            errors.append(
                f"{risk_class} change admission_quorum {name} is not a "
                "non-negative integer"
            )
    key_id = quorum.get("registry_signature_key_id")
    if key_id is not None and (not isinstance(key_id, str) or not key_id.strip()):
        errors.append(
            f"{risk_class} change admission_quorum registry_signature_key_id "
            "is invalid"
        )

    if isinstance(permit, dict):
        bound_digest = permit.get("admission_quorum_digest")
        if not bound_digest:
            errors.append("permit has no admission_quorum_digest")
        elif bound_digest != digest(quorum):
            errors.append("bundle admission_quorum digest does not match permit")
    return errors


def _verification_errors(
    verification: object,
    permit: dict[str, Any],
    *,
    risk_class: str,
    required: bool,
) -> list[str]:
    """Validate the verification block and its permit bindings."""

    if verification is None:
        if required:
            return [f"{risk_class} change requires a verification block"]
        return []
    if not isinstance(verification, dict):
        return ["bundle verification block is not an object"]

    errors: list[str] = []
    report_digest = verification.get("report_digest")
    artifact_digest = verification.get("artifact_digest")
    if required:
        if not _is_sha256(report_digest):
            errors.append(
                f"{risk_class} change verification report_digest is not "
                "sha256:<64 lowercase hex>"
            )
        if not _is_sha256(artifact_digest):
            errors.append(
                f"{risk_class} change verification artifact_digest is not "
                "sha256:<64 lowercase hex>"
            )
        if verification.get("passed") is not True:
            errors.append("bundle verification did not pass")
        risk = verification.get("risk")
        if not isinstance(risk, str) or risk.strip().upper() != risk_class:
            errors.append("bundle verification risk does not match risk_class")

    if not permit.get("verification_digest"):
        errors.append("permit has no verification_digest")
    if not permit.get("artifact_digest"):
        errors.append("permit has no artifact_digest")
    if report_digest != permit.get("verification_digest"):
        errors.append("bundle verification digest does not match permit")
    if artifact_digest != permit.get("artifact_digest"):
        errors.append("bundle artifact digest does not match permit")
    return errors


def _admission_gate_authority(admission: dict[str, Any]) -> bool:
    """Whether an admission record carries real gate authority.

    Shadow records have an empty (or legacy placeholder) authority hash and do
    not prove a passed verification, so they can never satisfy this predicate
    for a non-R0 change.
    """

    authority = admission.get("authority_set_hash", "")
    return (
        isinstance(authority, str)
        and bool(authority)
        and authority != _LEGACY_AUTHORITY_SET_HASH
        and admission.get("verification_passed") is True
    )


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def load_live_bindings(gates_path: Path, revocations_path: Path) -> dict[str, Any]:
    """Read the live trust anchors a permit must still match at consumption.

    Fails closed: without readable anchors a permit cannot be shown to be
    current, and the caller must treat that as a verification error. The
    digests here deliberately match ``scripts/permit_issue.py`` so the value
    signed into the permit and the value checked at the gate are identical.
    """

    if not gates_path.is_file():
        raise ValueError(f"live gates lock is missing: {gates_path}")
    raw_gates = gates_path.read_bytes()
    try:
        gates_text = raw_gates.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"live gates lock is not UTF-8: {gates_path}") from exc
    epoch_match = re.search(r"^epoch:\s*(\d+)\s*$", gates_text, re.MULTILINE)
    if epoch_match is None:
        raise ValueError(f"live gates lock has no epoch: {gates_path}")
    if not revocations_path.is_file():
        raise ValueError(f"live revocation list is missing: {revocations_path}")
    try:
        revocations = json.loads(revocations_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"live revocation list is unreadable: {exc}") from exc
    return {
        "epoch": int(epoch_match.group(1)),
        "gate_digest": "sha256:" + hashlib.sha256(raw_gates).hexdigest(),
        "revocation_digest": digest(revocations),
    }


def load_live_bindings_lightweight(policy_path: Path) -> dict[str, Any]:
    """Read the live anchors for a consumer's root-signed lightweight policy.

    The lightweight layout has no gates.lock and no standalone revocation list:
    the signed policy is the single trust anchor. Its file hash is the gate
    digest, its epoch is the policy epoch, and the absence of a revocation
    document means the empty revocation set whose digest ``permit_issue`` also
    writes. Fails closed if the policy is missing or unreadable, so a changed
    or re-signed policy still invalidates every permit issued against the old
    one.
    """

    if not policy_path.is_file():
        raise ValueError(f"live lightweight policy is missing: {policy_path}")
    raw = policy_path.read_bytes()
    try:
        policy = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"live lightweight policy is unreadable: {exc}") from exc
    epoch = policy.get("epoch")
    if not isinstance(epoch, int) or isinstance(epoch, bool):
        raise TypeError(
            f"live lightweight policy has no valid epoch: {policy_path}"
        )
    return {
        "epoch": int(epoch),
        "gate_digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
        "revocation_digest": digest({"revoked": []}),
    }


def live_binding_errors(
    permit: dict[str, Any], bindings: dict[str, Any] | None
) -> list[str]:
    """Reject a permit whose audit fields no longer match the live anchors.

    ``permit_issue.py`` copies epoch / revocation_digest / gate_digest from the
    trust anchors at signing time. Without this comparison, advancing an epoch
    or revoking a key cannot invalidate an already-signed permit.
    """

    if bindings is None:
        return []
    if not isinstance(bindings, dict):
        return ["live trust bindings are not an object"]
    errors: list[str] = []
    for field in ("epoch", "revocation_digest", "gate_digest"):
        expected = bindings.get(field)
        if expected is None:
            errors.append(f"live {field} is unavailable")
        elif permit.get(field) != expected:
            errors.append(f"permit {field} does not match the live trust anchor")
    return errors


_MISSING_ESTABLISHMENT_VERIFIER = object()


def _establishment_verdict(
    *,
    base_tree: Path | None,
    head_tree: Path | None,
    owner: str | None,
    changed: list[str] | None,
    authority: Any = None,
    root_evidence: Any,
    outgoing_verifier_for: Any = _MISSING_ESTABLISHMENT_VERIFIER,
    root_cosign_verifier: Any = None,
    root_public_key_digest: str | None = None,
    root_public_key: Path | None = None,
) -> "root_establishment.Verdict":
    """Ask the establishment classifier, declining to judge when it cannot.

    The classifier needs a base tree, a head tree, an owner and a changed-path
    set. When any of those is missing this returns a refused verdict with no
    reason, so the caller falls through to the ordinary C0 path and the change
    fails exactly as it does today. Absence of an input must never become an
    admission: that is the property `_c0_approval_errors` is built on, and it
    holds here too.

    `authority` answers "may this actor act on this repository" from something
    the pull request does not control. It is injected rather than looked up
    here so the admission path stays pure: a genesis is the one admission with
    no signature to check, and the answer must not come from the diff.

    A recovery is the other way round: its answer comes from a signature by the
    root being retired. `outgoing_verifier_for(path)` returns a
    ``(payload, signature) -> bool`` verifier against that root's public key
    found in the **base** tree - never the head tree, which the change
    controls. When it is not supplied, the caller falls back to the C0 approval
    verifier the permit already carries when its key is the *base* root's. When
    neither can be built, a recovery is refused; a seal nobody checked is not
    proof of anything.

    A ``root-never-held`` declaration cannot be admitted without a walk of the
    base checkout's history (ADR 0029 G1-G4), so when the change declares it,
    this function walks and decides the admission here, in
    :func:`_never_held_admission`, from what the walk itself observed. Every
    other change goes to ``classify_for_actor`` with no history input at all.
    """


    from . import root_establishment

    if base_tree is None or head_tree is None or not owner or not changed:
        return root_establishment.Verdict(root_establishment.NOT_ESTABLISHMENT, "")

    if not Path(base_tree).is_dir() or not Path(head_tree).is_dir():
        return root_establishment.Verdict(root_establishment.NOT_ESTABLISHMENT, "")

    if outgoing_verifier_for is _MISSING_ESTABLISHMENT_VERIFIER:
        outgoing_verifier_for = _default_outgoing_verifier(
            Path(base_tree), root_cosign_verifier,
            root_public_key_digest=root_public_key_digest,
            root_public_key=root_public_key)

    changed_paths = list(changed)
    for removal in getattr(base_tree, "deleted", None) or ():
        if str(removal) not in changed_paths:
            changed_paths.append(str(removal))

    # A root-never-held change is the only one whose admission rests on a walk
    # of history. Walk it here - the base checkout, whose history the pull
    # request cannot rewrite invisibly - and turn the walk's own conclusion into
    # the verdict. Any other change skips the walk entirely (the check below is
    # false for them) and goes straight to classify_for_actor.
    if _declares_never_held(Path(head_tree)):
        # The seal this path checks is the INCOMING root's over its own policy.
        # It must be verified with a verifier bound to the head tree's key - the
        # same key the seal check names - and the binding must be shown, not
        # asserted by the caller.
        incoming_verifier = _default_incoming_verifier(
            Path(head_tree), root_cosign_verifier,
            root_public_key_digest=root_public_key_digest,
            root_public_key=root_public_key)
        return _never_held_admission(
            Path(base_tree), Path(head_tree), changed_paths, owner, authority,
            incoming_verifier=incoming_verifier,
            root_evidence=root_evidence)

    return root_establishment.classify_for_actor(
        Path(base_tree), Path(head_tree), changed_paths, owner, authority,
        outgoing_key=root_establishment.outgoing_root_key(Path(base_tree)),
        outgoing_verifier_for=outgoing_verifier_for,
        root_evidence=root_evidence)


def _root_evidence_for(
    base_tree: Path,
    ledger_text: str | None,
    ledger_error: str | None,
) -> Any:
    """What the ledger says about the root the base tree pins.

    The key id asked about is derived from the base tree, never taken from the
    pull request: a change that could name which key the ledger is consulted
    for could point the question at a key nobody ever used and retire a live
    root on a true answer to the wrong question.

    Every way of not knowing maps onto ``RootEvidence.absent()`` (verdict
    ``absent``, which refuses). In particular an unreadable ledger must never
    become ``not-involved``: "the ledger says nothing was consumed" and "I could
    not reach the ledger" are the two states this whole path exists to keep
    apart, and the second one is not evidence of non-use.

    The parsing and the three-state answer are :mod:`ledger`'s, the same call
    ``scripts/root_activation_evidence.py`` makes, so the shipped tool and this
    path cannot drift into reading a ledger differently.
    """

    from . import ledger as ledger_module
    from . import root_establishment

    if ledger_text is None:
        return root_establishment.RootEvidence.absent(
            ledger_error or "the ledger was not supplied, so the ledger cannot "
            "say whether this root was ever used")
    key_id = _pinned_key_id(base_tree)
    if key_id is None:
        return root_establishment.RootEvidence.absent(
            "the base tree names no root key id, so the ledger cannot be asked "
            "about the key being retired")
    try:
        chain_errors, _legacy = ledger_module.check_ledger_text(ledger_text)
        events = ledger_module.parse_events(ledger_text)
        verdict, _seq = ledger_module.root_authorization(events, key_id)
    except (TypeError, ValueError, KeyError) as exc:
        return root_establishment.RootEvidence.absent(
            "the ledger could not be read: %s" % (exc,))
    if chain_errors:
        # A ledger whose chain does not verify is not a record of anything. Its
        # answer to "was this key ever used" is exactly as trustworthy as a torn
        # page: unknown, which never admits.
        return root_establishment.RootEvidence.absent(
            "the ledger chain does not verify (%d errors)" % len(chain_errors))
    return root_establishment.RootEvidence(
        verdict, "ledger: root_authorization(%r) = %s" % (key_id, verdict))


def _declares_never_held(head_tree: Path) -> bool:
    """Does the tree being installed declare ``kind: root-never-held``?

    Read from the head only to *route*: the declaration is part of the change,
    so a change that declares this path is the change that gets walked. Nothing
    about the answer is trust - the walk reads the base checkout's history, and
    the walk is what decides.
    """

    from . import root_establishment

    declaration = head_tree / "root" / "recovery.json"
    if not declaration.is_file():
        return False
    try:
        document = json.loads(declaration.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return (isinstance(document, dict)
            and document.get("kind") == root_establishment.ROOT_NEVER_HELD_KIND)


class _WalkOutcome:
    """What :func:`_walk_never_held` concluded, and why.

    Either a conclusion (the facts ADR 0029 asks for, every one of them read by
    this module) or a refusal with a reason. There is no third state and no
    half-filled one: a conclusion is built only after each fact was read off git
    and the verifier ran, and every other exit is a refusal.

    It is deliberately not exported and never accepted as an argument. It is the
    return value of the walk, so nothing but a walk can produce one; a caller
    who has not read a repository has nothing to hand in.
    """

    __slots__ = ("refusal", "introduction", "added", "checked")

    def __init__(
        self,
        *,
        refusal: str | None = None,
        introduction: str | None = None,
        added: tuple[str, ...] = (),
        checked: int = 0,
    ) -> None:
        self.refusal = refusal
        self.introduction = introduction
        self.added = added
        self.checked = checked

    @property
    def concluded(self) -> bool:
        return self.refusal is None and bool(self.introduction)

    def detail(self) -> str:
        if self.refusal is not None:
            return self.refusal
        return ("introduced by %s; %d artifact(s) checked under the pinned key"
                % ((self.introduction or "")[:12], self.checked))


def _refused(reason: str) -> _WalkOutcome:
    return _WalkOutcome(refusal=reason)


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False, capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git %s failed" % (args[0],))
    return result.stdout


def _walk_never_held(base: Path, base_fp: str) -> _WalkOutcome:
    """G1, G2 and G3, read out of the base checkout's own history.

    G1  exactly one commit on HEAD's ancestry introduced the pinned identity.
        The files are asked about one at a time: a tree that swaps layouts (a
        lightweight policy replaced by a full one) has no single introduction and
        must refuse, and ``--follow`` would hide the swap behind a rename.

        The declared identity files count only when the base tree still carries
        them, so this repository's own adoption - which added ``trust-policy.json``
        in one commit and the signed policy and the root in the next - can be
        added to later without the criterion silently moving to the wrong commit.

    G2  that commit's first parent carried none of the identity files and the
        commit added all of them: the git-readable shape of "copied in", as
        distinct from a ceremony that writes a policy and adds a bundle after a
        signing step. ADR 0029 open question 1 is answered with this test and
        `tests/test_root_never_held.py`, which pins the shape a ceremony produces
        and refuses it. Stricter than ADR 0028's six-file list: a parent
        carrying *any* file under ``root/`` refuses, because a rootless tree
        carries none - see the note at the parent check.

    G3  every root artifact under ``root/`` in the base tree is verified against
        the pinned public key; a verifying one refuses this path. ADR 0029 says
        "any product verifies", and the walk covers every signature-shaped file
        it can verify: the anchor policy bundles, ``root/recovery.sig``, and any
        other ``.sig``/``.bundle`` under ``root/``. It fails closed on anything
        it cannot read - a ``.sig``/``.bundle`` it cannot parse refuses rather
        than being skipped, because "cannot prove it does not verify" is not
        "does not verify". Declaration files (``.json``/``.yaml``/``.pem``/
        ``.lock``) are not artifacts and are not treated as signatures.
    """

    from . import root_sign

    identity = {
        "root/trustees.yaml",
        "root/trustees.public.pem",
        "root/lightweight-policy.json",
        "root/lightweight-policy.bundle",
        "root/trust-policy.json",
        "root/trust-policy.bundle",
        "root/gates.lock",
    }
    declared = sorted(name for name in identity if (base / name).is_file())
    introduced: dict[str, list[str]] = {}
    for name in declared:
        lines = [line for line in _git(
            base, "log", "--format=%H", "--diff-filter=A", "--", name
        ).splitlines() if line.strip()]
        introduced[name] = lines

    # G1: every declared identity file was added by one commit, and all of them
    # by the same one.
    #
    # The per-file check first, so the refusal names the file that has two
    # introductions ("trustees.yaml was introduced by 2 commits") instead of
    # only the identity ("2 different histories"). It is a refinement of the
    # verdict, not an extra condition: the set test below refuses the same
    # shapes, as its own duplicate-introduction test shows. The refinement is
    # worth keeping because the reason a reader is shown for a refusal is part
    # of the decision, and it is not worth pretending otherwise in comment form.
    for name, file_commits in sorted(introduced.items()):
        single = _single_introduction(file_commits)
        if isinstance(single, str):
            return _refused("G1: %s %s" % (name, single))

    stamps = {tuple(file_commits) for file_commits in introduced.values()}
    if len(stamps) != 1:
        return _refused(
            "G1: the pinned identity was introduced by %d different histories; "
            "it has no single introduction commit" % len(stamps))
    introduction = next(iter(stamps))[0]

    parents = [line for line in _git(
        base, "rev-list", "--parents", "-n", "1", introduction).split() if line]
    if len(parents) < 2:
        return _refused(
            "G2: %s has no parent, so it added this identity to a rootless tree "
            "and to nothing else" % introduction[:12])
    first_parent = parents[1]
    parent_files = set(_git(
        base, "ls-tree", "-r", "--name-only", first_parent, "--", "root"
    ).splitlines())
    # Anything at all under root/ in the parent means a root was being run
    # there. ADR 0028 states G2 over six named identity files; this is stricter
    # - any file at all refuses - because a rootless tree carries none, and a
    # README or unrelated C0 file in the parent is the same signal one step
    # quieter. (This is a known, intentional narrowing; the ADR records it.)
    preexisting = sorted(parent_files)
    if preexisting:
        return _refused(
            "G2: the parent of %s already carried %s; the identity was added to a "
            "tree that had a root"
            % (introduction[:12], ", ".join(preexisting[:2])))
    added = set(_git(
        base, "diff-tree", "--no-commit-id", "--name-only", "-r",
        "--diff-filter=A", introduction, "--", "root"
    ).splitlines())
    missing = [name for name in declared if name not in added]
    if missing:
        return _refused(
            "G2: %s did not add %s, so the identity did not arrive whole"
            % (introduction[:12], missing[0]))

    pinned_pem = base / "root" / "trustees.public.pem"

    # G3, "any product verifies": every signature-shaped file under root/ is
    # verified against the pinned key. "Cannot prove it does not verify" is not
    # "does not verify", so a `.sig`/`.bundle` the walk cannot read refuses
    # rather than being skipped. A file named like the identity's own declaration
    # (the sealed policy's bundle) is read through its policy, so it is verified
    # over the *policy* bytes - that is the whole point of G3.
    artifacts: list[tuple[bytes, bytes, str]] = []
    covered: set[str] = set()
    for label, payload, signature in _root_signature_artifacts(base):
        covered.add(label)
        artifacts.append((payload, signature.encode("utf-8"), label))
    # A signature is verified over the document it names, and a file that is
    # the document of some signature under root/ is that document, not a
    # signature: it carries no signature bytes of its own.
    signed_documents = {
        document.resolve() for document in _root_signature_documents(base)}
    for name in _root_signature_named_files(base):
        if name in covered:
            continue
        if (base / name).resolve() in signed_documents:
            continue
        return _refused(
            "G3: %s is signature-shaped but carries no parseable signature, "
            "so nothing about this identity can be shown not to verify" % name)

    # The pinned key is the key every artifact must fail to verify under; a key
    # that cannot be loaded is a walk that could not run, not a key that found
    # nothing. cosign is the same verifier the deployment's own gate uses.
    verifier = root_sign.cosign_verifier("cosign", pinned_pem)

    verified: list[str] = []
    for signed_bytes, signature_bytes, artifact in artifacts:
        try:
            accepted = verifier(signed_bytes, signature_bytes.decode("utf-8")) is True
        except Exception:  # noqa: BLE001 - failing closed
            accepted = False
        if accepted:
            verified.append(artifact)

    if verified:
        # The identity signed something; that is not "never held". Refuse and
        # name G3 - the fact is observed here, by the verifier that ran.
        return _refused(
            "G3: %s verifies under the pinned key, so that key existed"
            % ", ".join(sorted(verified)[:3]))
    return _WalkOutcome(
        introduction=introduction,
        added=tuple(sorted(added)),
        checked=len(artifacts))
def _never_held_admission(
    base: Path,
    head: Path,
    changed: list[str],
    owner: str | None,
    authority: Any,
    *,
    incoming_verifier: Any,
    root_evidence: Any,
) -> "root_establishment.Verdict":
    """Decide a ``root-never-held`` change here, where the history is read.

    The order is: the trees must satisfy everything ``root_establishment`` can
    see, the owner must be established, the walk must conclude (G1, G2, G3),
    and the ledger must not say ``authorized`` (G4). Only then is the verdict
    built - and it is built here, from facts this function observed, because
    this is the only code in the package that ran ``git`` and the verifier.

    Every refusal carries the walk's own reason. A walk that could not run, a
    walk that stopped at G1, and a walk that found a verifying artifact all come
    back as ``tampering`` with a sentence naming which - never as an admission
    with a caveat.
    """

    from . import root_establishment

    verdict = root_establishment.never_held_verdict(
        base, head, changed, owner, authority,
        incoming_verifier=incoming_verifier,
        root_evidence=root_evidence)
    if verdict.kind != root_establishment.ROOT_NEVER_HELD:
        # A tree-visible refusal, or a refusal of the owner. Both are final.
        return verdict

    base_fp, _policy, _sealed = root_establishment.anchor_of(base)
    if base_fp is None:
        return root_establishment.EstablishmentVerdict(
            root_establishment.TAMPERING,
            "the base tree pins no root, so there is nothing to have never held",
            outgoing=verdict.outgoing, incoming=verdict.incoming,
            owner=verdict.owner, owner_verified=verdict.owner_verified)

    try:
        outcome = _walk_never_held(base, base_fp)
    except Exception as exc:  # noqa: BLE001 - git is an external process; fail closed
        outcome = _refused("the history walk could not run: %s" % (exc,))

    if not outcome.concluded:
        return root_establishment.EstablishmentVerdict(
            root_establishment.TAMPERING,
            "the history walk did not complete, so G1-G3 are unproven: %s"
            % outcome.detail(),
            outgoing=verdict.outgoing, incoming=verdict.incoming,
            owner=verdict.owner, owner_verified=verdict.owner_verified)

    if root_evidence is not None and root_evidence.verdict == "authorized":
        return root_establishment.EstablishmentVerdict(
            root_establishment.TAMPERING,
            "G4: the ledger says the pinned key authorized something; %s"
            % (root_evidence.detail or "the history walk cannot overrule it"),
            outgoing=verdict.outgoing, incoming=verdict.incoming,
            owner=verdict.owner, owner_verified=verdict.owner_verified)

    seal = root_establishment._issue_never_held_seal(
        root_establishment.walk_authority_token(), outcome.introduction)
    return root_establishment._never_held_admission(
        seal,
        kind=root_establishment.ROOT_NEVER_HELD,
        reason=("%s was introduced whole by %s and nothing verifies under it; installing %s"
                % (base_fp[:17], (outcome.introduction or "")[:12],
                   (verdict.incoming or "")[:17])),
        outgoing=verdict.outgoing, incoming=verdict.incoming,
        extra={
            "never_held": True,
            "introduction_commit": outcome.introduction,
            "history_detail": outcome.detail(),
            "history_walked": True,
            "evidence_detail": (
                root_evidence.detail if root_evidence else "none supplied"),
        },
        owner=verdict.owner, owner_verified=verdict.owner_verified,
    )


def _root_signature_named_files(base: Path) -> list[str]:
    """Every file under ``root/`` the walk has to account for, repo-relative.

    The walk's first statement is G1: the pinned identity was introduced whole.
    An empty rootless tree carries no bytes at all, so **any** file under
    ``root/`` in the base is a product of that root - and G3 has to answer for
    it: either it is verified against the pinned key, or it is refused.

    The test files carry no signature bytes: they are the declarations from
    which a signature would be computed (``.json``/``.pem``/``.yaml``/
    ``.lock``/``.md``) and the policy's own ``.bundle``, which is read through
    its policy below.

    A public key (``.pub``) is declaration material too, never a signature: it
    is the *input* a signature is computed against (the pinned key whose
    fingerprint the walk checks), so by construction it cannot hold signature
    bytes. Listing a ``.pub`` here would hand it to G3 as something to verify -
    G3 cannot parse a key as a signature, so it would refuse a tree that carries
    nothing but a key. Only the ``.pub`` file itself is a declaration: a
    signature sat beside it (``foo.pub`` + ``foo.sig``) is still caught below.

    Every other suffix that can hold signature bytes is "signature
    shaped" - ``.sig``, ``.bundle``, ``.asc``, ``.p7s``, ``.signature``,
    ``.gpg`` and a real ceremony's ``foo.sig.p7s`` alike. A shape this walk does
    not know how to read refuses rather than being skipped: "cannot prove it
    does not verify" is not "does not verify" (task item F).
    """

    declarations = {".json", ".pem", ".yaml", ".yml", ".lock", ".md", ".pub"}

    root = base / "root"
    if not root.is_dir():
        return []
    found: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = "root/" + path.relative_to(root).as_posix()
        if path.suffix.lower() in declarations:
            # ``lightweight-policy.json.bundle`` is a declaration body with the
            # seal suffix: it is read through its policy, so it is listed.
            if path.name.lower().endswith(".bundle"):
                found.append(relative)
            continue
        found.append(relative)
    return sorted(found)


def _root_signature_artifacts(base: Path) -> list[tuple[str, bytes, str]]:
    """``(label, payload, signature)`` for every under-root signature the walk reads.

    Two layouts are handled:

    * A policy bundle (``root/<policy>.bundle`` beside ``root/<policy>.json``) is
      verified over the **policy** bytes - a bundle that verifies over the policy
      proves the pinned key signed that policy, which is exactly the "key was
      used" fact G3 refuses on. The bundle is read with
      :func:`change_harness.root_establishment._bundle_signature`.
    * A root-signature envelope (``root/recovery.sig`` and any other ``.sig``)
      is verified over its ``document`` (``root/root/recovery.json`` for
      ``recovery.sig``; the declaration a generic ``.sig`` names for others).

    A file whose signature cannot be extracted is simply not returned here; the
    caller compares this set against :func:`_root_signature_named_files` and
    refuses anything left over. That is the fail-closed half of G3.

    A policy bundle is matched by the *policy* it sits beside, not by ending
    in ``.bundle``: a ceremony that backups its key and its policy leaves
    ``lightweight-policy.json.bundle`` next to the policy, and reading that as
    the policy's own seal would verify the wrong file bytes. The suffix only
    decides which branch reads it.
    """

    from . import root_establishment, root_sign

    out: list[tuple[str, bytes, str]] = []
    for relative in _root_signature_named_files(base):
        path = base / relative
        # A signature is read over the document it names, never over the file
        # name it happens to sit under: a downloaded policy carries the
        # signature of the *policy*, and G3 asks whether the pinned key ever
        # produced such a signature. The digest is deliberately not compared
        # here: G3 asks whether anything verifies, and a signature that verifies
        # over different bytes is *more* evidence of use, not less.
        document = _document_a_sig_names(base, path)
        if document is None:
            continue
        if path.name.endswith(".bundle"):
            signature = root_establishment._bundle_signature(path)
        else:
            try:
                signature = root_sign.parse_bundle(
                    json.loads(path.read_text(encoding="utf-8-sig")))["signature"]
            except (OSError, ValueError, root_sign.RootSignError, KeyError):
                signature = None
        if signature is None:
            continue
        out.append((relative, document.read_bytes(), signature))
    return out


def _document_a_sig_names(base: Path, path: Path) -> Path | None:
    """The document a ``.sig``/``.bundle`` envelope names, if this walk can find it.

    Read from the envelope itself rather than guessed from the file name, and
    resolved by *name* under ``root/``: a document written as
    ``root/backup-policy`` may be named after the repository root, which names
    the same file as the sig's own directory does here.

    A policy bundle (``root/<policy>.bundle`` beside ``root/<policy>.json``) is
    a separate shape: it has no ``document`` field, and what it seals is named
    by its digest. Its own name is the only place the policy is named, so that
    fallback is used when nothing better is found.
    """

    from . import root_establishment

    named = root_establishment._read_json(path)
    is_bundle = path.name.endswith(".bundle")
    wanted = named.get("document") if isinstance(named, dict) else None
    if isinstance(wanted, str) and wanted:
        for candidate in (path.parent / wanted, base / Path(wanted).name):
            if candidate.is_file():
                return candidate
            bodied = candidate.with_suffix(".json")
            if not candidate.suffix and bodied.is_file():
                return bodied
    if path.name.endswith(".bundle"):
        direct = path.parent / path.name[: -len(".bundle")]
        for candidate in ([direct] if direct.suffix else [direct, direct.with_suffix(".json")]):
            if candidate.is_file():
                return candidate
    if is_bundle:
        # A bundle that names nothing this walk can find is still a signature to
        # be shown a verifier; what it covers is unknown, so the walk refuses it
        # rather than skipping it. It is reported against itself.
        return path
    if isinstance(wanted, str) and wanted:
        # Last resort, by base name in the sig's own directory: a document
        # written as ``root/backup-policy`` names one file, and the sig beside
        # it names it one way or another.
        inside = path.parent / Path(wanted).name
        if inside.is_file():
            return inside
    return None


def _root_signature_documents(base: Path) -> list[Path]:
    """Every document some under-root signature names. Read-only, no verdicts."""

    return [
        document for document in (
            _document_a_sig_names(base, base / relative)
            for relative in _root_signature_named_files(base))
        if document is not None]


def _single_introduction(shas: list[str]) -> str | None:
    """G1, for one file: its single introduction commit, or why it has none.

    A list of length one is the only shape that passes: ``None`` means the file
    has its one introduction, and a string is the refusal. A list of length
    two is two introductions - the file was dropped and re-added - and the
    string says so, rather than one of the two commits being adopted.
    """

    if len(shas) == 1:
        return None
    return "was introduced by %d commits; no single introduction" % len(shas)


def _pinned_key_id(base_tree: Path) -> str | None:
    """The ``key_id`` of the root the base tree pins, or ``None``.

    Read from ``root/trustees.yaml``. Absence is a refusal to ask, not a
    default key: an empty key id would ask the ledger about no key, and no
    genuine ledger event names no key, so every ledger would answer
    ``not-involved`` - the false admission this wiring is meant to stop.
    """

    path = Path(base_tree) / "root" / "trustees.yaml"
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("key_id:"):
            continue
        value = stripped[len("key_id:"):].strip().strip('"').strip("'")
        if value:
            return value
    return None


def _default_outgoing_verifier(
    base_tree: Path,
    root_cosign_verifier: Any,
    *,
    root_public_key_digest: str | None = None,
    root_public_key: Path | None = None,
) -> Any:
    """A cosign verifier that can be trusted to use the base root's key.

    A recovery's seal is a signature that must be produced by the *outgoing*
    root - the key pinned in the base tree. The permit's ``root_cosign_verifier``
    was built from the caller's ``--root-public-key``. That is acceptable ONLY
    if the caller also pinned it to the base root's key digest. Without that
    binding, a verifier built against *some other* key would happily verify a
    signature the attacker made with their own key and admit the swap; that is
    the exact hole this path exists to close.

    So this returns a verifier only when the shipped key digest matches the base
    tree's ``root/trustees.public.pem``. Otherwise it returns None, and the
    classifier refuses the recovery with "no verifier ... supplied", which is
    the safe answer when trust cannot be anchored.
    """

    from . import root_establishment

    if root_cosign_verifier is None:
        return None
    key = root_establishment.outgoing_root_key(base_tree)
    if key is None:
        return None
    expected = root_establishment._public_key_fingerprint(base_tree)
    if not expected:
        return None
    if root_public_key_digest:
        # The caller declared which key the verifier uses; require it to name
        # the base root's digest. Accept "sha256:<hex>" and the bare hex form.
        declared = root_public_key_digest.lower()
        if declared.startswith("sha256:"):
            declared = declared[len("sha256:"):]
        if declared != expected:
            return None
    elif root_public_key is not None:
        actual = "sha256:" + __import__("hashlib").sha256(root_public_key.read_bytes()).hexdigest()
        if actual != "sha256:" + expected:
            return None
    else:
        # No key identity is available for the verifier; do not pretend the
        # signature was checked against the retiring root.
        return None

    def verify_for(_policy: Path):
        return root_cosign_verifier

    return verify_for


def _default_incoming_verifier(
    head_tree: Path,
    root_cosign_verifier: Any,
    *,
    root_public_key_digest: str | None = None,
    root_public_key: Path | None = None,
) -> Any:
    """A cosign verifier that can be trusted to use the *incoming* root's key.

    The mirror of :func:`_default_outgoing_verifier`, and this one is not
    optional. A ``root-never-held`` change installs a new root, and the only
    cryptography in that change is the new root sealing its own policy. If the
    verifier were bound to any key other than the one the head tree pins, the
    seal would be checked against the wrong thing: a submitter could sign with
    a key they hold, ship a different public half, and the check would still
    pass. That is exactly the wiring fault this function exists to remove -
    the seal check already names ``trusted_key = head/root/trustees.public.pem``
    while the verifier was being taken from the base side.

    So it returns a verifier only when the shipped key digest matches the head
    tree's ``root/trustees.public.pem``, and ``None`` otherwise; the classifier
    then refuses with "no verifier ... supplied", which is the safe answer when
    the binding cannot be shown.
    """

    from . import root_establishment

    if root_cosign_verifier is None:
        return None
    expected = root_establishment._public_key_fingerprint(head_tree)
    if not expected:
        return None
    if root_public_key_digest:
        # A fingerprint may be written colon separated (what trustees.yaml and
        # root_keygen print), bare hex, or with a sha256: prefix. The module's
        # normaliser reads all three; comparing the raw string reads one, and
        # drops the documented form to None - which downstream is
        # indistinguishable from "the deployment supplied no verifier".
        declared = root_establishment._normalise(root_public_key_digest)
        if declared is None or declared != root_establishment._normalise(expected):
            return None
    elif root_public_key is not None:
        actual = __import__("hashlib").sha256(root_public_key.read_bytes()).hexdigest()
        if root_establishment._normalise(actual) != root_establishment._normalise(expected):
            return None
    else:
        return None

    def verify_for(_policy: Path):
        return root_cosign_verifier

    return verify_for


def verify_documents(
    bundle: dict[str, Any],
    permit: dict[str, Any],
    now: datetime | None = None,
    live_bindings: dict[str, Any] | None = None,
    expected_workflow_path: str = ".github/workflows/verdict.yml",
    *,
    root_approval: dict[str, Any] | None = None,
    root_approval_bundle: dict[str, Any] | None = None,
    root_cosign_verifier: Any = None,
    root_public_key_digest: str | None = None,
    root_public_key: Path | None = None,
    root_key_id: str | None = None,
    root_approval_paths: list[str] | None = None,
    base_tree: Path | None = None,
    head_tree: Path | None = None,
    establishment_owner: str | None = None,
    establishment_authority: Any = None,
    root_ledger_text: str | None = None,
    root_ledger_error: str | None = None,
    root_approval_schema: dict[str, Any] | None = None,
    root_approval_policy: dict[str, Any] | None = None,
    root_approval_classify: Any = None,
    root_approval_schema_path: Path | None = None,
    root_approval_policy_path: Path | None = None,
    root_approval_epoch: int | None = None,
    root_approval_pr: str | int | None = None,
    root_approval_artifact_pr: str | int | None = None,
) -> list[str]:
    errors: list[str] = []
    errors.extend(live_binding_errors(permit, live_bindings))
    current = now or datetime.now(UTC)

    if bundle.get("schema") != "change-harness/evidence-bundle/v0.1":
        errors.append("bundle schema is not evidence-bundle/v0.1")
    if permit.get("schema") != "change-harness/merge-permit/v0.1":
        errors.append("permit schema is not merge-permit/v0.1")
    if bundle.get("verdict") != "PASS":
        errors.append("bundle verdict is not PASS")
    if bundle.get("gate_verdict", {}).get("verdict") != "PASS":
        errors.append("gate verdict is not PASS")

    subject = bundle.get("subject", {})
    tests = bundle.get("tests", {})
    if bundle.get("repo") != permit.get("repo"):
        errors.append("bundle repo does not match permit")
    if bundle.get("change_id") != permit.get("change_id"):
        errors.append("bundle change_id does not match permit")
    if subject.get("base_sha") != permit.get("base_sha"):
        errors.append("bundle base_sha does not match permit")
    if subject.get("head_sha") != permit.get("head_sha"):
        errors.append("bundle head_sha does not match permit")
    if subject.get("tree_sha") != permit.get("head_tree_sha"):
        errors.append("bundle tree_sha does not match permit")
    if bundle.get("contract_digest") != permit.get("contract_digest"):
        errors.append("bundle contract_digest does not match permit")
    if bundle.get("policy", {}).get("bundle_digest") != permit.get("policy_digest"):
        errors.append("bundle policy digest does not match permit")
    if bundle.get("policy", {}).get("risk_class") != permit.get("risk_class"):
        errors.append("bundle risk_class does not match permit")
    if bundle.get("ci_oidc") != permit.get("ci_oidc"):
        errors.append("bundle CI OIDC does not match permit")
    if bundle.get("test_set_digest") and bundle.get("test_set_digest") != permit.get("test_set_digest"):
        errors.append("bundle test_set_digest does not match permit")
    risk_class = _risk_class(bundle, permit)
    verification = bundle.get("verification")
    errors.extend(
        _verification_errors(
            verification,
            permit,
            risk_class=risk_class,
            required=risk_class in _QUORUM_RISKS,
        )
    )
    bundle_admission = bundle.get("admission")
    if bundle_admission is not None:
        if not isinstance(bundle_admission, dict):
            errors.append("bundle admission is not an object")
        else:
            if bundle_admission.get("ok") is not True:
                errors.append("bundle admission did not pass")
            if not permit.get("admission_digest"):
                errors.append("permit has no admission_digest")
            elif permit.get("admission_digest") != digest(bundle_admission):
                errors.append("bundle admission digest does not match permit")
            if permit.get("admission_ok") is not True:
                errors.append("permit admission_ok is not true")
            admission_authority = bundle_admission.get("authority_set_hash", "")
            if not isinstance(admission_authority, str):
                errors.append("bundle admission authority_set_hash is not a string")
            elif admission_authority:
                if _SHA256_RE.fullmatch(admission_authority) is None:
                    errors.append(
                        "bundle admission authority_set_hash is not "
                        "sha256:<64 lowercase hex>"
                    )
                else:
                    permit_authority = permit.get("authority_set_hash")
                    if not permit_authority:
                        errors.append("permit has no authority_set_hash")
                    elif permit_authority != admission_authority:
                        errors.append(
                            "bundle admission authority_set_hash does not "
                            "match permit"
                        )
    if risk_class in _QUORUM_RISKS:
        if bundle_admission is None:
            errors.append(f"{risk_class} change requires an admission object")
        elif isinstance(bundle_admission, dict):
            if bundle_admission.get("verification_passed") is not True:
                errors.append("bundle admission verification did not pass")
            if bundle_admission.get("ok") is True and not _admission_gate_authority(
                bundle_admission
            ):
                errors.append(
                    f"{risk_class} change requires a gate admission, not a "
                    "shadow admission"
                )
            admission_authority = bundle_admission.get("authority_set_hash", "")
            if isinstance(admission_authority, str):
                if not admission_authority:
                    errors.append(
                        f"{risk_class} change requires a non-empty "
                        "admission authority_set_hash"
                    )
                elif admission_authority == _LEGACY_AUTHORITY_SET_HASH:
                    errors.append(
                        f"{risk_class} change admission authority_set_hash "
                        "is the legacy placeholder"
                    )

            quorum = bundle.get("admission_quorum")
            if quorum is not None:
                errors.extend(
                    admission_quorum_errors(
                        quorum,
                        risk_class=risk_class,
                        admission=bundle_admission,
                        permit=permit,
                    )
                )
            elif (
                isinstance(bundle_admission.get("accepted_principals"), list)
                and bundle_admission.get("accepted_principals")
            ):
                errors.extend(
                    _quorum_principal_errors(
                        risk_class,
                        bundle_admission.get("accepted_principals"),
                        bundle_admission.get("required_seats"),
                        source="admission",
                    )
                )
            else:
                errors.append(
                    f"{risk_class} change requires admission_quorum or an "
                    "equivalent gate admission"
                )
    if permit.get("phase") != "consumption":
        errors.append("permit phase is not consumption")
    if permit.get("risk_class") == "C0":
        # A root establishment is the one C0 class whose approval cannot be a
        # root signature: it is the change that installs the key. It is admitted
        # by the classifier instead, and only on that module's terms - an owner
        # actor, the establishment path allowlist, both trees present, and a
        # declaration when a root is being retired.
        #
        # The ledger is read here, from the trusted base tree, rather than by
        # the caller: the classifier needs to know whether the outgoing root
        # was ever used, and that answer must come from evidence outside the
        # pull request. An absent or unreadable ledger is ``absent`` evidence,
        # never ``not-involved`` (#599).
        establishment = _establishment_verdict(
            base_tree=base_tree,
            head_tree=head_tree,
            owner=establishment_owner,
            changed=root_approval_paths,
            authority=establishment_authority,
            # Explicit ``None`` here means "there is no base tree to ask about",
            # and the classifier declines to judge before reading evidence.
            # This is NOT the old forgotten-default: ``root_evidence`` has no
            # default, so a caller cannot omit it and get this behaviour.
            root_evidence=_root_evidence_for(base_tree, root_ledger_text,
                                             root_ledger_error)
            if base_tree is not None else None,
            root_cosign_verifier=root_cosign_verifier,
            root_public_key_digest=root_public_key_digest,
            root_public_key=root_public_key,
        )
        if establishment.admitted:
            # Admitted: record which path admitted it. Metadata, not an error -
            # any entry in `errors` fails the change, and the classifier has
            # already decided.
            permit.setdefault("establishment", {}).update(establishment.as_dict())
        else:
            # Two legitimate C0 paths, evaluated in order and never combined
            # into a pass: a root approval wins outright, and a standing grant
            # is consulted only when no root approval document was supplied.
            #
            # The root-approval reasons are computed either way. When the
            # document is absent they are the four "not supplied" lines the
            # gate has always reported, and dropping them would make "no
            # approval at all" read differently from "a broken approval".
            approval_errors = _c0_approval_errors(
                bundle,
                permit,
                now=current,
                root_approval=root_approval,
                root_approval_bundle=root_approval_bundle,
                root_cosign_verifier=root_cosign_verifier,
                root_key_id=root_key_id,
                root_approval_paths=root_approval_paths,
                base_tree=base_tree,
                root_approval_schema=root_approval_schema,
                root_approval_policy=root_approval_policy,
                root_approval_classify=root_approval_classify,
                root_approval_schema_path=root_approval_schema_path,
                root_approval_policy_path=root_approval_policy_path,
                root_approval_epoch=root_approval_epoch,
                root_approval_pr=root_approval_pr,
                root_approval_artifact_pr=root_approval_artifact_pr,
            )
            if root_approval is not None:
                # Supplied and not admitted by the establishment path: final.
                # A grant must never rescue a failed root signature.
                errors.extend(approval_errors)
            else:
                from . import root_approval as _approval_module

                try:
                    if isinstance(root_approval_policy, dict):
                        delegation_policy: dict[str, Any] | None = root_approval_policy
                    elif root_approval_policy_path is not None:
                        delegation_policy = _approval_module.load_policy_from_path(
                            root_approval_policy_path
                        )
                    elif base_tree is not None:
                        delegation_policy = _approval_module.load_policy_from_path(
                            Path(base_tree) / "policies" / "change-harness.policy.json"
                        )
                    else:
                        delegation_policy = None
                except Exception:
                    delegation_policy = None
                # Three states, never two. "No policy to read" is *not* "the
                # grant admitted it": an empty delegation list must only ever
                # mean "a grant was evaluated and passed". Without a policy no
                # grant was evaluated, so nothing admits this change, and the
                # root-approval reasons below are the whole verdict.
                if isinstance(delegation_policy, dict):
                    delegation_errors = _c0_delegation_errors(
                        bundle,
                        permit,
                        now=current,
                        base_policy=delegation_policy,
                        changed_paths=root_approval_paths,
                        base_tree=base_tree,
                        root_approval_paths=root_approval_paths,
                    )
                    # ``_c0_delegation_errors`` returns empty only on admission,
                    # and it is called only when a policy supplied a delegation.
                    # "No policy to evaluate" is the ``else`` arm below, which sets
                    # this False explicitly - so an empty list here is an
                    # admission, and reading the permit on top of it would add a
                    # condition that can never be false.
                    admitted_by_grant = not delegation_errors
                else:
                    # No policy, so no grant was evaluated. Nothing admits the
                    # change on this path; the root-approval reasons are the whole
                    # verdict.
                    delegation_errors = []
                    admitted_by_grant = False
                if not admitted_by_grant:
                    # Neither path admitted it. Report what was tried, but keep
                    # ``approval_errors`` intact whenever the grant path
                    # produced nothing: it carries the ``C0_APPROVAL_ERROR``
                    # sentinel, and slicing it off would remove the one string
                    # the gate keys on.
                    if delegation_errors:
                        errors.extend(delegation_errors)
                        errors.extend(approval_errors[1:])
                    else:
                        errors.extend(approval_errors)
            # Why the establishment path did not admit it, when it looked at all.
            # With no head tree it declines to judge and says nothing, so the
            # verdict reads exactly as it does today.
            if establishment.reason:
                errors.append(establishment.reason)
    if permit.get("evidence_bundle_digest") != digest(bundle):
        errors.append("permit evidence_bundle_digest does not match bundle")
    ci_oidc = bundle.get("ci_oidc", {})
    if ci_oidc.get("verified") is not True:
        errors.append("CI OIDC is not verified")
    else:
        if ci_oidc.get("issuer") != "https://token.actions.githubusercontent.com":
            errors.append("CI OIDC issuer is not GitHub Actions")
        if ci_oidc.get("repository") != bundle.get("repo"):
            errors.append("CI OIDC repository does not match bundle repo")
        if ci_oidc.get("event_name") != "workflow_run":
            errors.append("CI OIDC event is not workflow_run")
        if ci_oidc.get("ref") != "refs/heads/main":
            errors.append("CI OIDC ref is not the protected main ref")
        expected_workflow = (
            f"{bundle.get('repo')}/{expected_workflow_path}@refs/heads/main"
        )
        if ci_oidc.get("workflow_ref") != expected_workflow:
            errors.append("CI OIDC workflow is not the main verdict workflow")

    if tests.get("ran_on_head") is not True:
        errors.append("tests did not run on the exact head")
    if tests.get("trusted_test_set") is not True:
        errors.append("tests are not from a trusted test set")
    if tests.get("failed") != 0:
        errors.append("tests report failures")
    if tests.get("skipped", 0) != 0:
        errors.append("tests report skipped cases")
    if not tests.get("collected"):
        errors.append("tests collected zero cases")
    # A count of ``None`` means the runner never reported it (an aborted or
    # unparseable run), which is not zero and must not be read as one. Such a
    # bundle already fails the checks above; adding its counts would raise
    # TypeError and turn "this evidence is not admissible" into "the verifier
    # crashed".
    counted = [tests.get("passed"), tests.get("failed"), tests.get("skipped")]
    if all(count is not None for count in counted):
        if sum(counted) != tests.get("collected"):
            errors.append("test counts are inconsistent")
    else:
        errors.append("test counts were not reported by the runner")
    if tests.get("test_files_changed") is True:
        errors.append("test files changed in a behavior-bearing change")

    expires_at = permit.get("expires_at")
    if not expires_at:
        errors.append("permit has no expiry")
    else:
        try:
            if _parse_time(expires_at) <= current:
                errors.append("permit is expired")
        except ValueError:
            errors.append("permit expiry is not a valid timestamp")

    if not permit.get("result_tree_sha"):
        errors.append("permit has no result_tree_sha")
    if permit.get("phase") not in {"admission", "consumption"}:
        errors.append("permit phase is invalid")

    return errors


def _c0_approval_errors(
    bundle: dict[str, Any],
    permit: dict[str, Any],
    *,
    now: datetime,
    root_approval: dict[str, Any] | None,
    root_approval_bundle: dict[str, Any] | None,
    root_cosign_verifier: Any,
    root_key_id: str | None,
    root_approval_paths: list[str] | None,
    base_tree: Path | None,
    root_approval_schema: dict[str, Any] | None,
    root_approval_policy: dict[str, Any] | None,
    root_approval_classify: Any,
    root_approval_schema_path: Path | None,
    root_approval_policy_path: Path | None,
    root_approval_epoch: int | None,
    root_approval_pr: str | int | None = None,
    root_approval_artifact_pr: str | int | None = None,
) -> list[str]:
    """ADR 0013 鎼?: the C0 branch that replaces the old constant stub.

    Returns ``[]`` only when a complete, correctly bound, correctly signed
    approval is present. Every other path returns :data:`C0_APPROVAL_ERROR`
    plus specific reasons. Anything the caller did not supply -- the document,
    the sidecar, the trusted key id, the base tree, the schema, the live epoch
    -- is a failure, not an excuse to skip the check. That is the fail-closed
    property this function exists to preserve: absence of an input and absence
    of an approval produce the same verdict.
    """

    from . import root_approval as approval_module

    reasons: list[str] = []

    if not isinstance(root_approval, dict):
        reasons.append("a root-approval document is required and was not supplied")
    if not isinstance(root_approval_bundle, dict):
        reasons.append("a root-approval signature bundle is required and was not supplied")
    if not root_key_id:
        reasons.append("the trusted root key id is unavailable")
    if root_approval_epoch is None:
        reasons.append("the live revocation epoch is unavailable")

    if reasons:
        return [C0_APPROVAL_ERROR, *reasons]

    # Type narrowing only: the guards above already proved these four are
    # present, so these raises cannot fire at runtime (and `python -O` cannot
    # silently drop them, unlike an `assert`).
    if not (
        isinstance(root_approval, dict)
        and isinstance(root_approval_bundle, dict)
        and isinstance(root_key_id, str)
        and isinstance(root_approval_epoch, int)
    ):  # pragma: no cover - unreachable after the guards above
        return [C0_APPROVAL_ERROR, "root approval inputs are inconsistent"]

    try:
        # All three branches assign this; the missing-schema branch assigns
        # None, so declare the Optional explicitly instead of letting the first
        # branch narrow the variable to dict for mypy.
        schema: dict[str, Any] | None
        if isinstance(root_approval_schema, dict):
            schema = root_approval_schema
        elif root_approval_schema_path is not None:
            schema = approval_module.load_schema(root_approval_schema_path)
        elif base_tree is not None:
            schema = approval_module.load_schema(
                Path(base_tree) / approval_module.SCHEMA_RELATIVE_PATH
            )
        else:
            reasons.append("the pinned root-approval schema is unavailable")
            schema = None

        if isinstance(root_approval_policy, dict):
            base_policy = root_approval_policy
        elif root_approval_policy_path is not None:
            base_policy = approval_module.load_policy_from_path(
                root_approval_policy_path
            )
        elif base_tree is not None:
            base_policy = approval_module.load_policy_from_tree(Path(base_tree))
        else:
            reasons.append("the base-tree policy is unavailable")
            base_policy = None
    except approval_module.RootApprovalError as exc:
        return [C0_APPROVAL_ERROR, f"root approval cannot be evaluated: {exc}"]

    if reasons or schema is None or base_policy is None:
        return [C0_APPROVAL_ERROR, *reasons]

    classify = root_approval_classify or approval_module.default_classifier(base_policy)
    target = {
        "repo": permit.get("repo"),
        "base_sha": permit.get("base_sha"),
        "head_sha": permit.get("head_sha"),
        "result_tree_sha": permit.get("result_tree_sha"),
    }
    # When the caller did not supply the path set, recompute it from the two
    # commits rather than hashing an empty universe. Explicit paths still win,
    # so tests and embedders keep full control.
    changed_paths = list(root_approval_paths or [])
    if not changed_paths and base_tree is not None:
        try:
            # The target schema types both shas as strings; the dict is only
            # ``Any`` here, and an absent one must still fail in git, not be
            # silently coerced.
            changed_paths = git_changed_paths(
                Path(base_tree), cast(str, target["base_sha"]), cast(str, target["head_sha"])
            )
        except (RuntimeError, OSError) as exc:
            return [C0_APPROVAL_ERROR,
                    f"root approval changed paths could not be recomputed: {exc}"]
    try:
        specific = approval_module.approval_errors(
            root_approval,
            target=target,
            base_policy=base_policy,
            classify=classify,
            schema=schema,
            epoch=root_approval_epoch,
            root_key_id=root_key_id,
            envelope=root_approval_bundle,
            verifier=root_cosign_verifier,
            now=now,
            changed_paths=changed_paths,
            expected_pr=root_approval_pr,
            # The PR number the artifact travelled with. Tests and embedders pass
            # it directly; the CLI reads it from beside the pair.
            artifact_pr=root_approval_artifact_pr,
        )
    except approval_module.RootApprovalError as exc:
        specific = [f"root approval cannot be evaluated: {exc}"]
    if not specific:
        return []

    # Root approval was supplied but did not admit this change. It is still
    # the primary path: a standing grant must never override a failed root
    # signature, so the delegation path is not consulted here.
    return [C0_APPROVAL_ERROR, *specific]


def _c0_delegation_errors(
    bundle: dict[str, Any],
    permit: dict[str, Any],
    *,
    now: datetime,
    base_policy: dict[str, Any] | None,
    changed_paths: list[str] | None,
    base_tree: Path | None,
    root_approval_paths: list[str] | None,
) -> list[str]:
    """The second legitimate C0 path: a signed standing grant plus a quorum.

    Called only when no root approval was supplied. Every failure returns the
    exact ``C0_APPROVAL_ERROR`` string with the delegation reason appended, so
    "delegation was refused" reads the same to the caller as "no approval"
    while still naming why. Returns ``[]`` and records metadata on the permit
    when a grant legitimately admits the change.
    """

    from . import grants as grants_module

    delegation = base_policy.get("c0_delegation") if isinstance(base_policy, dict) else None
    if not isinstance(delegation, dict):
        return [C0_APPROVAL_ERROR, "C0 delegation is not declared by policy"]

    grant = delegation.get("grant")
    seats = delegation.get("seats")
    if not isinstance(grant, dict):
        return [C0_APPROVAL_ERROR, "C0 delegation has no standing grant"]
    if not isinstance(seats, list) or not all(isinstance(item, dict) for item in seats):
        return [C0_APPROVAL_ERROR, "C0 delegation has no attested seats"]

    paths = list(changed_paths or root_approval_paths or [])
    if not paths and base_tree is not None:
        try:
            paths = git_changed_paths(
                Path(base_tree),
                cast(str, permit.get("base_sha")),
                cast(str, permit.get("head_sha")),
            )
        except (RuntimeError, OSError) as exc:
            return [
                C0_APPROVAL_ERROR,
                f"C0 delegation changed paths could not be recomputed: {exc}",
            ]
    if not paths:
        return [C0_APPROVAL_ERROR, "C0 delegation has no changed paths to cover"]

    # Defence in depth, and deliberately *not* by calling the grant module's
    # helper: a one-line deletion inside ``grants.py`` would then silently
    # remove both checks at once. This table is the verifier's own copy, so
    # removing either barrier leaves the other in place.
    #
    # Both copies must resolve ``..`` first. The grant module normalises at its
    # own entry point, so a traversal that reaches the grant module is already
    # caught there - but this copy is exactly what runs when that module's
    # guard is the thing that broke, so it cannot rely on the other side.
    for path in paths:
        resolved = _resolve_for_barriers(path)
        for protected in _NON_DELEGABLE_PREFIXES:
            if resolved == protected or resolved.startswith(protected):
                return [
                    C0_APPROVAL_ERROR,
                    f"protected C0 path is not delegable: {path} ({protected})",
                ]
    for path in paths:
        if path.replace("\\", "/").endswith(".policy.json"):
            return [
                C0_APPROVAL_ERROR,
                f"protected C0 path is not delegable: {path} (*.policy.json)",
            ]

    def _verify_signature(candidate: Any) -> bool:
        # The policy is data that may be serialised into a report or hashed
        # into a digest, so a callable is the exception rather than the rule.
        # A verifier that does not want to carry code sets ``signature_valid``
        # to the answer it already obtained; the protocol is otherwise
        # unchanged.
        declared = delegation.get("signature_valid")
        if isinstance(declared, bool):
            return declared
        verifier = delegation.get("signature_verifier")
        if not callable(verifier):
            return False
        try:
            return verifier(candidate) is True
        except Exception:
            return False

    try:
        ok, reason = grants_module.verify_grant(
            grant,
            paths,
            _verify_signature,
            now=now,
            quorum_ok=delegation.get("quorum_ok"),
            seats=cast(list[dict[str, Any]], seats),
        )
    except grants_module.GrantError as exc:
        return [C0_APPROVAL_ERROR, f"C0 delegation grant cannot be evaluated: {exc}"]
    if not ok:
        return [C0_APPROVAL_ERROR, f"C0 delegation refused: {reason}"]

    permit.setdefault("delegation", {}).update(
        {
            "path": "standing-grant",
            "grant_id": grant.get("grant_id"),
            "reason": reason,
        }
    )
    return []


def verify_files(
    bundle_path: Path,
    permit_path: Path,
    now: datetime | None = None,
    live_bindings: dict[str, Any] | None = None,
) -> list[str]:
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    permit = json.loads(permit_path.read_text(encoding="utf-8"))
    return verify_documents(bundle, permit, now=now, live_bindings=live_bindings)
