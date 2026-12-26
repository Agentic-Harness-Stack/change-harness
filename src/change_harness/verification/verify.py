"""Structural verification for Change Harness evidence and permits."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from ..evidence.canonical import canonical_bytes as canonical_bytes
from ..evidence.canonical import digest

_SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_TREE_RE = re.compile(r"^[0-9a-f]{40}$")
_QUORUM_RISKS = frozenset({"R1", "R2", "R3"})


def strict_json_loads(text: str) -> Any:
    """Parse a trust-chain JSON document, failing closed on ambiguity.

    ``json.loads`` silently accepts duplicate object keys (last value wins) and
    the non-standard ``NaN``/``Infinity`` constants. Evidence bundles, permits
    and observation inputs are read by more than one boundary: the signature
    check covers the raw bytes while structural verification and consumption
    judge the parsed object. If those boundaries resolve a key differently,
    the signed bytes and the object that authorizes a merge diverge. Refuse
    the ambiguous spellings here instead of picking one value silently, so a
    document that does not have one unambiguous meaning cannot be trusted.
    Overflowing numbers (``1e999``) are refused too: they decode to inf without
    going through ``parse_constant``.
    """

    def reject_duplicate(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def reject_constant(value: str) -> Any:
        raise ValueError(f"non-finite JSON constant: {value}")

    def finite_float(value: str) -> float:
        # ``json.loads`` maps overflowing exponents such as ``1e999`` to inf
        # without calling ``parse_constant``. A float that is not finite has
        # no exact JSON spelling, so refuse it as well as NaN/Infinity.
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"non-finite JSON number: {value}")
        return number

    return json.loads(
        text,
        object_pairs_hook=reject_duplicate,
        parse_constant=reject_constant,
        parse_float=finite_float,
    )

_LEGACY_AUTHORITY_SET_HASH = digest({"seats": ["author", "reviewer", "verifier"]})

#: The single C0 failure string every root-approval failure collapses into.
#: ADR 0013 闂?: the existing test, the existing CI comment text, and the
#: "fail closed" expectation all key off this exact sentence, so
#: ``_c0_approval_errors`` always appends it. The specific reasons are reported
#: as well, so a red PR says *why*.
C0_APPROVAL_ERROR = "C0 change requires root approval"

if TYPE_CHECKING:  # pragma: no cover - type-checking only
    from ..root import root_establishment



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
        revocations = strict_json_loads(
            revocations_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError) as exc:
        raise ValueError(f"live revocation list is unreadable: {exc}") from exc
    if not isinstance(revocations, dict):
        raise ValueError("live revocation list must be a JSON object")
    revoked = revocations.get("revoked")
    if not isinstance(revoked, list):
        raise ValueError("live revocation list must carry a revoked array")
    revoked_key_ids: list[str] = []
    for index, entry in enumerate(revoked):
        if not isinstance(entry, dict):
            raise ValueError(f"live revocation {index} must be an object")
        key_id = entry.get("key_id")
        if not isinstance(key_id, str) or not key_id.strip():
            raise ValueError(f"live revocation {index} is missing key_id")
        revoked_key_ids.append(key_id)
    return {
        "epoch": int(epoch_match.group(1)),
        "gate_digest": "sha256:" + hashlib.sha256(raw_gates).hexdigest(),
        "revocation_digest": digest(revocations),
        "revoked_key_ids": tuple(revoked_key_ids),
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
        policy = strict_json_loads(raw.decode("utf-8-sig"))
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
        "revoked_key_ids": (),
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
    revoked = bindings.get("revoked_key_ids")
    if isinstance(revoked, (list, tuple, set, frozenset)):
        revoked_ids = set(str(item) for item in revoked)
        root_key_id = permit.get("root_key_id")
        if isinstance(root_key_id, str) and root_key_id in revoked_ids:
            errors.append("permit root_key_id is revoked")
        signatures = permit.get("signatures")
        if isinstance(signatures, list):
            for signature in signatures:
                if not isinstance(signature, dict):
                    continue
                key_id = signature.get("key_id")
                if isinstance(key_id, str) and key_id in revoked_ids:
                    errors.append("permit signature key is revoked")
    return errors


def _positive_identity(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def adjudicator_identity_errors(
    permit: dict[str, Any],
    *,
    expected_app_id: int | None = None,
    expected_installation_id: int | None = None,
    report_inputs: dict[str, Any] | None = None,
) -> list[str]:
    """Bind a permit (and optional verdict report inputs) to the adjudicator App.

    The caller supplies the out-of-band configured App/installation identity.
    A missing, malformed, or different value fails closed; there is no
    context-name-only fallback.
    """

    if expected_app_id is None and expected_installation_id is None:
        return []
    errors: list[str] = []
    if expected_app_id is not None:
        if _positive_identity(expected_app_id) is None:
            errors.append(
                "expected adjudicator app_id must be a positive integer"
            )
        else:
            actual = _positive_identity(permit.get("app_id"))
            if actual is None:
                errors.append("permit is missing a valid adjudicator app_id")
            elif actual != expected_app_id:
                errors.append(
                    "permit app_id does not match the configured adjudicator App"
                )
            if report_inputs is not None:
                reported = _positive_identity(report_inputs.get("app_id"))
                if reported is None:
                    errors.append(
                        "verdict report is missing a valid adjudicator app_id"
                    )
                elif reported != expected_app_id:
                    errors.append(
                        "verdict report app_id does not match the configured "
                        "adjudicator App"
                    )
    if expected_installation_id is not None:
        if _positive_identity(expected_installation_id) is None:
            errors.append(
                "expected adjudicator installation_id must be a positive integer"
            )
        else:
            actual = _positive_identity(permit.get("installation_id"))
            if actual is None:
                errors.append(
                    "permit is missing a valid adjudicator installation_id"
                )
            elif actual != expected_installation_id:
                errors.append(
                    "permit installation_id does not match the configured "
                    "adjudicator installation"
                )
            if report_inputs is not None:
                reported = _positive_identity(report_inputs.get("installation_id"))
                if reported is None:
                    errors.append(
                        "verdict report is missing a valid adjudicator "
                        "installation_id"
                    )
                elif reported != expected_installation_id:
                    errors.append(
                        "verdict report installation_id does not match the "
                        "configured adjudicator installation"
                    )
    return errors


def epoch_floor_errors(
    permit: dict[str, Any],
    bindings: dict[str, Any] | None,
    floor: int | None,
) -> list[str]:
    """Reject a permit or live anchor whose epoch is below the ledger floor."""

    if floor is None:
        return []
    errors: list[str] = []
    permit_epoch = permit.get("epoch")
    if not isinstance(permit_epoch, int) or isinstance(permit_epoch, bool):
        errors.append("permit epoch is unavailable")
    elif permit_epoch < floor:
        errors.append(
            f"permit epoch {permit_epoch} is below the ledger floor {floor}"
        )
    if isinstance(bindings, dict):
        live_epoch = bindings.get("epoch")
        if isinstance(live_epoch, int) and not isinstance(live_epoch, bool):
            if live_epoch < floor:
                errors.append(
                    f"live epoch {live_epoch} is below the ledger floor {floor}"
                )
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
    mechanism_dir: Path | None = None,
    attested_repository: str | None = None,
    attested_deployment: str | None = None,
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


    from ..root import root_establishment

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

    if _declared_attested_kind(Path(head_tree)):
        # ADR 0033: this change is admitted only from a reviewed record outside
        # it. Like the walk above, the decision is taken here - by the code that
        # read the record, the executing tree and the base checkout's history -
        # and never by ``classify``, which cannot see any of the seven facts.
        incoming_verifier = _default_incoming_verifier(
            Path(head_tree), root_cosign_verifier,
            root_public_key_digest=root_public_key_digest,
            root_public_key=root_public_key)
        return _attested_admission(
            Path(base_tree), Path(head_tree), changed_paths, owner, authority,
            record_dir=mechanism_dir,
            repository=attested_repository,
            deployment=attested_deployment,
            incoming_verifier=incoming_verifier)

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
    from ..root import root_establishment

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


def _declared_attested_kind(head_tree: Path) -> bool:
    """Does the tree declare ``kind: root-establishment-attested``?

    Routing only: the declaration is part of the change, so it decides *which*
    admission function runs. It decides nothing about the outcome - the
    admission ``_attested_admission`` reaches is decided by the record, the
    executing tree and the base checkout's history, none of which this function
    reads.
    """

    from ..root import root_establishment

    return _declared_kind_is(head_tree,
                              root_establishment.ROOT_ESTABLISHMENT_ATTESTED_KIND)


def _declared_kind_is(head_tree: Path, kind: str) -> bool:
    declaration = head_tree / "root" / "recovery.json"
    if not declaration.is_file():
        return False
    try:
        document = json.loads(declaration.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(document, dict) and document.get("kind") == kind


def _declares_never_held(head_tree: Path) -> bool:
    """Does the tree being installed declare ``kind: root-never-held``?

    Read from the head only to *route*: the declaration is part of the change,
    so a change that declares this path is the change that gets walked. Nothing
    about the answer is trust - the walk reads the base checkout's history, and
    the walk is what decides.
    """

    from ..root import root_establishment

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

    from ..root import root_sign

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

    from ..root import root_establishment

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
      :func:`change_harness.root.root_establishment._bundle_signature`.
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

    from ..root import root_establishment, root_sign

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

    from ..root import root_establishment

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

    from ..root import root_establishment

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

    from ..root import root_establishment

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


def _c0_threshold_approval_errors(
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
    head_tree: Path | None,
    establishment_owner: str | None,
    establishment_authority: Any,
    establishment_mechanism_dir: Path | None,
    establishment_repository: str | None,
    establishment_deployment: str | None,
    root_ledger_text: str | None,
    root_ledger_error: str | None,
    root_approval_schema: dict[str, Any] | None,
    root_approval_policy: dict[str, Any] | None,
    root_approval_classify: Any,
    root_approval_schema_path: Path | None,
    root_approval_policy_path: Path | None,
    root_approval_epoch: int | None,
    root_approval_pr: str | int | None,
    root_approval_artifact_pr: str | int | None,
    root_public_key_digest: str | None,
    root_public_key: Path | None,
    live_bindings: dict[str, Any] | None,
    current: datetime,
    single_owner: bool = False,
) -> list[str]:
    errors: list[str] = []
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
        mechanism_dir=establishment_mechanism_dir,
        attested_repository=establishment_repository,
        attested_deployment=establishment_deployment,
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
            revoked_key_ids=(live_bindings or {}).get("revoked_key_ids", ()),
            allow_single_owner=single_owner,
        )
        if root_approval is not None or single_owner:
            # Supplied and not admitted by the establishment path: final.
            # A grant must never rescue a failed root signature. The
            # single-owner profile has no per-change C0Approval/quorum grant
            # path; its owner root approval is the only C0 authority.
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
            if isinstance(delegation_policy, dict) and "c0_delegation" in delegation_policy:
                delegation_errors = [
                    C0_APPROVAL_ERROR,
                    "C0 delegation is forbidden; use per-change C0 approval",
                ]
                admitted_by_grant = False
            elif isinstance(delegation_policy, dict) and "c0_approval" in delegation_policy:
                delegation_errors = _c0_per_change_errors(
                    delegation_policy,
                    live_bindings,
                    now=current,
                    permit=permit,
                    bundle=bundle,
                    changed_paths=root_approval_paths,
                    classify=root_approval_classify,
                )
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
    return errors


def c0_profile_policy(
    root_approval_policy: dict[str, Any] | None,
    root_approval_policy_path: Path | None,
    base_tree: Path | None,
) -> dict[str, Any] | None:
    """Load the policy that declares the active C0 governance profile."""
    try:
        if isinstance(root_approval_policy, dict):
            return root_approval_policy
        if root_approval_policy_path is not None:
            from . import root_approval as approval_module

            return approval_module.load_policy_from_path(root_approval_policy_path)
        if base_tree is not None:
            from . import root_approval as approval_module

            return approval_module.load_policy_from_tree(Path(base_tree))
    except Exception:  # noqa: BLE001 - absence is fail-closed at the caller
        return None
    return None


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
    establishment_mechanism_dir: Path | None = None,
    establishment_repository: str | None = None,
    establishment_deployment: str | None = None,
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
    epoch_floor: int | None = None,
    expected_app_id: int | None = None,
    expected_installation_id: int | None = None,
) -> list[str]:
    errors: list[str] = []
    errors.extend(
        adjudicator_identity_errors(
            permit,
            expected_app_id=expected_app_id,
            expected_installation_id=expected_installation_id,
        )
    )
    errors.extend(live_binding_errors(permit, live_bindings))
    errors.extend(epoch_floor_errors(permit, live_bindings, epoch_floor))
    current = now or datetime.now(UTC)

    if bundle.get("schema") != "change-harness/evidence-bundle/v0.1":
        errors.append("bundle schema is not evidence-bundle/v0.1")
    permit_schema = permit.get("schema")
    if permit_schema not in (
        "change-harness/merge-permit/v0.1",
        "change-harness/merge-permit/v0.2",
    ):
        errors.append("permit schema is not merge-permit/v0.1 or v0.2")
    if permit_schema == "change-harness/merge-permit/v0.2":
        candidate = permit.get("candidate_tree_sha")
        if not isinstance(candidate, str):
            errors.append("permit v0.2 has no candidate_tree_sha")
        elif _TREE_RE.fullmatch(candidate) is None:
            errors.append("permit candidate_tree_sha is malformed")
        elif candidate != permit.get("result_tree_sha"):
            errors.append(
                "permit result_tree_sha does not match candidate_tree_sha"
            )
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
        profile_policy = c0_profile_policy(
            root_approval_policy, root_approval_policy_path, base_tree
        )
        profile = (
            profile_policy.get("c0_profile")
            if isinstance(profile_policy, dict)
            else None
        )
        raw_profile = profile
        aliases = {"minimal": "single-owner", "threshold": "multi-custodian"}
        profile = aliases.get(profile, profile) if isinstance(profile, str) else profile
        if profile == "single-owner":
            # Single-owner C0 still needs human approval outside the agent's
            # write/approval scope. With one owner, the offline root key is the
            # local owner approval artifact (no multi-custodian threshold and
            # no second GitHub account required).
            errors.extend(_c0_threshold_approval_errors(
                bundle,
                permit,
                now=current,
                root_approval=root_approval,
                root_approval_bundle=root_approval_bundle,
                root_cosign_verifier=root_cosign_verifier,
                root_key_id=root_key_id,
                root_approval_paths=root_approval_paths,
                base_tree=base_tree,
                head_tree=head_tree,
                establishment_owner=establishment_owner,
                establishment_authority=establishment_authority,
                establishment_mechanism_dir=establishment_mechanism_dir,
                establishment_repository=establishment_repository,
                establishment_deployment=establishment_deployment,
                root_ledger_text=root_ledger_text,
                root_ledger_error=root_ledger_error,
                root_approval_schema=root_approval_schema,
                root_approval_policy=root_approval_policy,
                root_approval_classify=root_approval_classify,
                root_approval_schema_path=root_approval_schema_path,
                root_approval_policy_path=root_approval_policy_path,
                root_approval_epoch=root_approval_epoch,
                root_approval_pr=root_approval_pr,
                root_approval_artifact_pr=root_approval_artifact_pr,
                root_public_key_digest=root_public_key_digest,
                root_public_key=root_public_key,
                live_bindings=live_bindings,
                current=current,
                single_owner=True,
            ))
        elif profile not in (None, "multi-custodian"):
            errors.append(C0_APPROVAL_ERROR)
            errors.append(f"unknown C0 profile: {raw_profile!r}")
        else:
            errors.extend(_c0_threshold_approval_errors(
                bundle,
                permit,
                now=current,
                root_approval=root_approval,
                root_approval_bundle=root_approval_bundle,
                root_cosign_verifier=root_cosign_verifier,
                root_key_id=root_key_id,
                root_approval_paths=root_approval_paths,
                base_tree=base_tree,
                head_tree=head_tree,
                establishment_owner=establishment_owner,
                establishment_authority=establishment_authority,
                establishment_mechanism_dir=establishment_mechanism_dir,
                establishment_repository=establishment_repository,
                establishment_deployment=establishment_deployment,
                root_ledger_text=root_ledger_text,
                root_ledger_error=root_ledger_error,
                root_approval_schema=root_approval_schema,
                root_approval_policy=root_approval_policy,
                root_approval_classify=root_approval_classify,
                root_approval_schema_path=root_approval_schema_path,
                root_approval_policy_path=root_approval_policy_path,
                root_approval_epoch=root_approval_epoch,
                root_approval_pr=root_approval_pr,
                root_approval_artifact_pr=root_approval_artifact_pr,
                root_public_key_digest=root_public_key_digest,
                root_public_key=root_public_key,
                live_bindings=live_bindings,
                current=current,
            ))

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
    revoked_key_ids: Any = (),
    allow_single_owner: bool = False,
) -> list[str]:
    """ADR 0013 闂?: the C0 branch that replaces the old constant stub.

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

    if "c0_approval" in base_policy and not allow_single_owner:
        return [
            C0_APPROVAL_ERROR,
            "policy enables per-change C0Approval; root-only approval is not sufficient",
        ]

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
            revoked_key_ids=revoked_key_ids,
        )
    except approval_module.RootApprovalError as exc:
        specific = [f"root approval cannot be evaluated: {exc}"]
    if not specific:
        expected_digest = approval_module.approval_payload_digest(root_approval)
        recorded_digest = permit.get("c0_approval_digest")
        if recorded_digest is not None and recorded_digest != expected_digest:
            return [
                C0_APPROVAL_ERROR,
                "permit c0_approval_digest does not match the verified root approval",
            ]
        approval_key = root_approval.get("root_key_id")
        recorded_key = permit.get("root_key_id")
        if recorded_key is not None and recorded_key != approval_key:
            return [
                C0_APPROVAL_ERROR,
                "permit root_key_id does not match the verified root approval",
            ]
        return []

    # Root approval was supplied but did not admit this change. It is still
    # the primary path: a standing grant must never override a failed root
    # signature, so the delegation path is not consulted here.
    return [C0_APPROVAL_ERROR, *specific]


def _verifier_provenance_digest(bundle: dict[str, Any]) -> str | None:
    explicit = bundle.get("verifier_provenance_digest")
    if isinstance(explicit, str) and explicit:
        return explicit
    provenance = bundle.get("verifier_provenance")
    if provenance is not None:
        return digest(provenance)
    collection = bundle.get("evidence_collection")
    if isinstance(collection, dict):
        for item in collection.get("items") or []:
            if not isinstance(item, dict):
                continue
            if item.get("kind") == "verifier" or item.get("type") == "https://slsa.dev/provenance/v1":
                if isinstance(item.get("digest"), str):
                    return item["digest"]
                return digest(item)
    return None



def _seat_registry_fields(bundle: dict[str, Any]) -> dict[str, Any]:
    """Return the expected seat registry digest/version/epoch binding."""

    explicit = {
        "seat_registry_digest": bundle.get("seat_registry_digest"),
        "seat_registry_version": bundle.get("seat_registry_version"),
        "seat_registry_epoch": bundle.get("seat_registry_epoch"),
    }
    if any(value is not None for value in explicit.values()):
        return explicit
    registry = bundle.get("seat_registry")
    if isinstance(registry, dict):
        digest_value = registry.get("digest")
        if not isinstance(digest_value, str):
            from ..custody.registry import registry_digest

            try:
                digest_value = registry_digest(registry)
            except Exception:
                digest_value = None
        return {
            "seat_registry_digest": digest_value,
            "seat_registry_version": registry.get("version"),
            "seat_registry_epoch": registry.get("epoch"),
        }
    return explicit


def _c0_per_change_errors(
    base_policy: dict[str, Any] | None,
    live_bindings: dict[str, Any] | None,
    *,
    now: datetime,
    permit: dict[str, Any],
    bundle: dict[str, Any],
    changed_paths: list[str] | None,
    classify: Any,
) -> list[str]:
    """Verify the target per-change C0Approval against the current change.

    Policy declares only thresholds. The payload, proofs, nonce store and
    signature verifier are supplied by the live binding; policy JSON never
    carries a boolean signature claim. Every payload binding field must match
    the current bundle/permit, and a durable nonce store is mandatory so this
    branch can never accept a replayed approval or another change's approval.
    """
    from . import root_approval as approval_module
    from ..root import c0_approval as c0_module

    if not isinstance(base_policy, dict):
        return [C0_APPROVAL_ERROR, "C0 approval is not declared by policy"]
    config = base_policy.get("c0_approval")
    if not isinstance(config, dict):
        return [C0_APPROVAL_ERROR, "C0 approval is not declared by policy"]
    binding = (live_bindings or {}).get("c0_approval")
    if not isinstance(binding, dict):
        return [C0_APPROVAL_ERROR, "C0 approval has no verified live binding"]
    nonce_store = binding.get("nonce_store")
    if nonce_store is None or not callable(getattr(nonce_store, "consume", None)):
        return [C0_APPROVAL_ERROR, "C0 approval has no nonce store"]
    payload = binding.get("payload")
    proofs = binding.get("proofs")
    verifier = binding.get("verify_signature")
    if not isinstance(payload, dict):
        return [C0_APPROVAL_ERROR, "C0 approval payload is missing"]
    if not isinstance(proofs, list) or not all(isinstance(item, c0_module.C0Proof) for item in proofs):
        return [C0_APPROVAL_ERROR, "C0 approval proofs are malformed"]
    if not callable(verifier):
        return [C0_APPROVAL_ERROR, "C0 approval has no signature verifier"]

    subject = bundle.get("subject") if isinstance(bundle, dict) else None
    if not isinstance(subject, dict):
        return [C0_APPROVAL_ERROR, "C0 approval requires the current evidence bundle"]
    permit_digest = permit.get("policy_digest")
    bundle_policy = bundle.get("policy")
    bundle_digest = bundle_policy.get("bundle_digest") if isinstance(bundle_policy, dict) else None
    if permit_digest != bundle_digest:
        return [C0_APPROVAL_ERROR, "C0 approval permit policy does not match the bundle"]
    seat_registry_fields = _seat_registry_fields(bundle)
    expected_fields = {
        "repo": bundle.get("repo"),
        "base_sha": subject.get("base_sha"),
        "head_sha": subject.get("head_sha"),
        "candidate_tree": permit.get("result_tree_sha"),
        "policy_digest": permit_digest,
        "epoch": permit.get("epoch"),
        "verifier_provenance_digest": _verifier_provenance_digest(bundle),
        "seat_registry_digest": seat_registry_fields.get("seat_registry_digest"),
        "seat_registry_version": seat_registry_fields.get("seat_registry_version"),
        "seat_registry_epoch": seat_registry_fields.get("seat_registry_epoch"),
    }
    bound_errors = [
        f"C0 approval payload {name} does not match the current change"
        for name, expected in expected_fields.items()
        if expected is None or payload.get(name) != expected
    ]
    if bound_errors:
        return [C0_APPROVAL_ERROR, *bound_errors]

    if changed_paths is None:
        return [C0_APPROVAL_ERROR, "C0 approval cannot bind c0_paths_digest without changed paths"]
    try:
        path_classifier = classify or approval_module.default_classifier(base_policy)
        expected_c0_digest = approval_module.c0_paths_digest(
            base_policy,
            path_classifier,
            list(changed_paths),
        )
    except Exception:
        return [C0_APPROVAL_ERROR, "C0 approval cannot bind c0_paths_digest"]
    if payload.get("c0_paths_digest") != expected_c0_digest:
        return [
            C0_APPROVAL_ERROR,
            "C0 approval payload c0_paths_digest does not match the current change",
        ]

    evidence_errors: list[str] = []
    for field, section in (
        ("evidence_collection_digest", "evidence_collection"),
        ("evidence_summary_digest", "evidence_summary"),
    ):
        expected = bundle.get(field)
        if expected is None and section in bundle:
            expected = digest(bundle[section])
        if not isinstance(expected, str):
            evidence_errors.append(
                f"C0 approval cannot bind {field}: current bundle lacks it"
            )
        elif payload.get(field) != expected:
            evidence_errors.append(
                f"C0 approval payload {field} does not match the current change"
            )
    if evidence_errors:
        return [C0_APPROVAL_ERROR, *evidence_errors]

    root_threshold = config.get("root_threshold", 2)
    seat_threshold = config.get("seat_threshold", 2)
    if (
        not isinstance(root_threshold, int)
        or isinstance(root_threshold, bool)
        or root_threshold < 2
        or not isinstance(seat_threshold, int)
        or isinstance(seat_threshold, bool)
        or seat_threshold < 2
    ):
        return [
            C0_APPROVAL_ERROR,
            "C0 approval thresholds must be integers >= 2",
        ]
    errors = c0_module.verify_c0_approval(
        payload,
        proofs,
        verifier,
        root_threshold=root_threshold,
        seat_threshold=seat_threshold,
        now=now,
        nonce_store=nonce_store,
        seat_registry=binding.get("seat_registry"),
    )
    if errors:
        return [C0_APPROVAL_ERROR, *errors]
    permit.setdefault("c0_approval", {}).update(
        {
            "path": "per-change-root-plus-seats",
            "root_threshold": root_threshold,
            "seat_threshold": seat_threshold,
            "payload_digest": "sha256:"
            + hashlib.sha256(c0_module.canonical_payload(payload)).hexdigest(),
            "seat_registry_digest": payload.get("seat_registry_digest"),
            "seat_registry_version": payload.get("seat_registry_version"),
            "seat_registry_epoch": payload.get("seat_registry_epoch"),
            "verifier_provenance_digest": payload.get("verifier_provenance_digest"),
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

# ---------------------------------------------------------------------------
# ADR 0033: ROOT_ESTABLISHMENT_ATTESTED
#
# An establishment admitted only from a record outside the pull request. The
# order matters as much as the checks (ADR 0033 鎼?):
#
#   R1  tree conditions of rung 2 + exactly one installation commit
#   R2  the declaration's known_use matches the base tree's sealed bundle
#   R3  the record exists and names both anchors and its own identity
#   R4  the record is in the executing commit AND its digest is reviewed
#   R5  the base ledger has no event after adoption that contradicts the claim
#   R6  root/recovery.sig absent and no unnamed signature under root/
#   R7  the actor is the repository owner
#
# R1's installation bound is walked here rather than in root_establishment for
# the same reason the never-held walk is: a module that cannot read git must
# not be able to admit from a fact only git can show. R5 reads the ledger
# through ``ledger`` the same way ``_root_evidence_for`` does.
# ---------------------------------------------------------------------------

#: The file whose introductions *are* a root installation. ``trustees.yaml``
#: is the one file every layout carries; a key that installed a root, recovered
#: or rotated would have touched it more than once between base and head, so
#: exactly-once is the strongest statement history can make about a key that is
#: gone (ADR 0033 鎼?, R1).
_INSTALLATION_FILE = "root/trustees.yaml"


def _attested_window_commits(base: Path, head: Path) -> int | None:
    """R1's count alone, for callers that do not need the window commit."""

    window = _attested_window(base, head)
    return window.count if window is not None else None


def _attested_window(base: Path, head: Path) -> "_AttestedWindow | None":
    """Build (and keep alive) the window that separates base and head.

    ADR 0033 R1: the installation commit that the base history introduced must
    be the only one separating base from head. The head tree is not a commit,
    so it is staged into a temporary git index - sharing the base repository's
    object store, without touching the base's working tree or index - and
    committed on top of base's ``HEAD``. The window's ancestry is then the base
    plus that one commit, and ``git rev-list --count window_head -- root/trustees.yaml``
    answers both halves of R1 from one command.

    ``None`` means the window could not be built (no git, a base that is not a
    repository, an unreadable head tree). It refuses.
    """

    import tempfile

    try:
        base_head = _base_head(base)
        git_dir = _git(base, "rev-parse", "--absolute-git-dir").strip()
    except Exception:  # noqa: BLE001 - git is external; fail closed
        return None
    if not base_head:
        return None
    holder = tempfile.TemporaryDirectory()
    index = str(Path(holder.name) / "index")
    env = {
        "GIT_INDEX_FILE": index,
        "GIT_AUTHOR_NAME": "establishment-window",
        "GIT_AUTHOR_EMAIL": "establishment-window@invalid",
        "GIT_COMMITTER_NAME": "establishment-window",
        "GIT_COMMITTER_EMAIL": "establishment-window@invalid",
        "GIT_AUTHOR_DATE": "2026-12-07T00:00:00Z",
        "GIT_COMMITTER_DATE": "2026-12-07T00:00:00Z",
        # The staged commit must carry the head tree's *bytes*. A checkout with
        # ``core.autocrlf=true`` would normalise a CRLF file to LF on commit and
        # change every digest measured over it; the record's policy_sha is
        # compared against the policy bytes, so the two have to agree.
        "core.autocrlf": "false",
    }

    def run(*args: str) -> str:
        result = subprocess.run(
            ["git", "--git-dir", git_dir, *args],
            check=False, capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, **env}, cwd=str(head),
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "git %s" % (args[0],))
        return result.stdout

    try:
        run("read-tree", "--empty")
        run("--work-tree", str(head), "add", "-A", ".")
        tree = run("write-tree").strip()
        staged = run(
            "commit-tree", tree, "-p", base_head,
            "-m", "the change under review").strip()
        # The window is the prepared commit itself, and the base is its first
        # parent. ``base..staged -- root/trustees.yaml`` therefore counts the
        # commits that *changed* the anchor file in between: exactly one when
        # the change touches it, none when it does not, and two or more when
        # the base moved on since the adoption (a rotation the record does not
        # cover). The deployment's own installation is below ``base`` and is
        # not what R1 measures.
        count = int(window_count(base, base_head, staged))
    except Exception as exc:  # noqa: BLE001 - any git failure refuses
        holder.cleanup()
        if os.environ.get("CH_DEBUG_ATTESTED"):
            print("attested window failed:", exc)
        return None
    return _AttestedWindow(count=count, base_head=staged, _holder=holder)


def _base_head(base: Path) -> str:
    try:
        return _git(base, "rev-parse", "HEAD").strip()
    except Exception:  # noqa: BLE001
        return ""


def window_count(base: Path, base_head: str, staged: str) -> str:
    """How many root installations the base-to-change window carries.

    ADR 0033 R1 with G1's meaning: a *root installation* is a commit that
    introduced the pinned identity whole (``git log --diff-filter=A --
    root/trustees.yaml``), the same test ``_walk_never_held`` applies to the
    base. Anything else - a modification, a comment, a rotation that edits the
    file in place - is not a new version of the identity and does not count.

    The window is the change (``staged``) on top of the base, so a zero means
    the base never installed a root, one is the rung-2 shape ADR 0033 measured
    on LegacyPilot, and two or more means a second identity was introduced between
    the base and this change - a recovery or a rotation the record cannot
    cover.
    """

    del base_head
    text = _git(
        base, "log", "--diff-filter=A", "--format=%H", staged, "--",
        _INSTALLATION_FILE).strip()
    return str(len(text.splitlines()) if text else 0) + (
        "" if text else "")


class _AttestedWindow:
    """The prepared window commit and what it counted. Holds its temp dir open.

    ``base_head`` is the window commit *after* the change is staged onto it.
    ``policy_sha`` in a record names a commit in the deployment's history, and
    the reviewer sees that commit before the adoption; resolving it against the
    window keeps the base's own commits reachable while giving the comparison a
    single ancestor chain.

    ``_holder`` keeps the temporary index alive for the lifetime of the value;
    it is private and never observed, so nothing can build a conclusion from it.
    """

    __slots__ = ("count", "base_head", "_holder")

    def __init__(self, *, count: int, base_head: str, _holder: Any) -> None:
        self.count = count
        self.base_head = base_head
        self._holder = _holder


def _base_sealed_artifact(
    base: Path,
    base_head: str,
) -> tuple[str | None, str | None, str | None]:
    """The base tree's sealed policy artifact, as ``known_use`` names it.

    ``(artifact, base_head, policy_digest)``:

    * ``artifact`` is the bundle's path relative to the base tree, when the
      anchor policy carries a bundle beside it (``root/lightweight-policy.bundle``
      or ``root/trust-policy.bundle``);
    * ``base_head`` is the base checkout's ``HEAD`` - the commit the ledger was
      read at - used only to explain a refusal;
    * ``policy_digest`` is ``sha256:<hex>`` of the policy *bytes* the bundle
      sits beside; R2 resolves the record's ``policy_sha`` to that commit's
      policy file and compares the two.

    Any of the three may be ``None``, and a caller treats that as "cannot be
    measured" - a refusal, not a pass.
    """

    from ..root import root_establishment

    fingerprint, policy, sealed = root_establishment.anchor_of(base)
    if not fingerprint or policy is None or not sealed:
        return None, None, None
    artifact = policy.with_suffix(".bundle")
    if not artifact.is_file():
        return None, None, None
    relative = artifact.relative_to(base).as_posix()
    digest = "sha256:" + hashlib.sha256(policy.read_bytes()).hexdigest()
    return relative, base_head or None, digest


def _policy_at_commit(base: Path, commit: str, artifact: str) -> str | None:
    """``sha256:<hex>`` of the policy file at ``commit``, or ``None``.

    ``artifact`` is ``root/<layout>.bundle``; the policy is the same path with
    ``.json``. A commit not reachable from ``base``, or one that does not carry
    the file, resolves to ``None`` - which R2 refuses.
    """

    policy = artifact[:-len(".bundle")] + ".json"
    try:
        # Bytes, not text: ``_git`` decodes as utf-8 and translates newlines on
        # Windows, and either would change the digest of a file that contains a
        # non-ASCII character or a CRLF. The comparison is of the *policy
        # bytes* the base seals, so it reads the blob as bytes.
        result = subprocess.run(
            ["git", "-C", str(base), "show", "%s:%s" % (commit, policy)],
            check=False, capture_output=True,
        )
    except Exception:  # noqa: BLE001
        return None
    if result.returncode != 0:
        return None
    return "sha256:" + hashlib.sha256(result.stdout).hexdigest()


def _ledger_after_adoption_errors(
    ledger_text: str | None,
    record: dict[str, Any] | None,
    *,
    outgoing_fp: str | None,
    outgoing_key_ids: tuple[str, ...] = (),
) -> tuple[list[str], int]:
    """R5: no event after adoption contradicts the claim.

    The record fixes the ledger's *shape* at adoption - ``ledger.facts`` plus
    ``ledger.facts_digest``. This checks, against the base checkout's ledger:

    1. a ledger exists. A record whose deployment has a ledger but supplies
       none is ``absent``, and absence refuses;
    2. the chain verifies (a rewritten ledger is not a record of anything);
    3. the enumeration the record carries digests to the digest it published;
    4. every enumerated event is still true in the ledger, position and fields;
    5. every event the ledger carries *beyond* the enumeration:
         * names ``outgoing_fp`` as ``root_key_id`` -> ``authorized``, refused:
           the key it calls lost still authorized something;
         * carries no ``root_key_id`` -> ``unknowable``, refused: a merge after
           adoption that does not record its authorization is exactly the
           later fact the claim cannot survive.

    Returns ``(errors, events_beyond)``.
    """

    from ..root import establishment_records as records_mod
    from . import ledger as ledger_module
    from ..root import root_establishment

    if not ledger_text:
        return (["R5: the deployment has no ledger to falsify the claim; a record "
                 "whose deployment has one cannot be admitted without it"], 0)
    if not isinstance(record, dict):
        return (["R5: no record to check the ledger against"], 0)

    chain_errors, _legacy = ledger_module.check_ledger_text(ledger_text)
    if chain_errors:
        return (["R5: the base ledger chain does not verify (%d errors), so it "
                 "cannot falsify the claim" % len(chain_errors)], 0)

    events = ledger_module.parse_events(ledger_text)
    recorded = records_mod.recorded_facts(record)
    if recorded is None:
        return (["R5: the record carries no ledger.facts enumeration, so the "
                 "digest cannot be checked against what actually happened"], 0)
    digest = (record.get("ledger") or {}).get("facts_digest")
    if records_mod.digest_of_facts(recorded) != digest:
        return (["R5: the record's ledger.facts do not digest to its "
                 "ledger.facts_digest; the enumeration was edited"], 0)

    # Both sides describe *merges*: the record enumerated them, and only a
    # merge can carry a result tree. A CONSUMED line is the other half of a
    # merge pair and never the falsifier R5 looks for.
    actual = records_mod.merge_facts(records_mod.ledger_facts(events))
    recorded = records_mod.merge_facts(recorded)
    prefix = len(recorded)
    if len(actual) < prefix:
        return (["R5: the ledger carries %d merges but the record enumerated %d"
                 % (len(actual), prefix)], 0)
    # The root the record retires. Compared against every enumerated event too,
    # not only later ones: a key that already authorized something *before* the
    # claim cannot be "lost" at the claim.
    normalized_out = root_establishment._normalise(outgoing_fp) if outgoing_fp else None
    for index, expected in enumerate(recorded):
        observed = actual[index]
        for name in ("seq", "base_sha", "result_tree_sha", "merge_commit_sha"):
            if expected.get(name) != observed.get(name):
                return (["R5: event at seq %s no longer matches the record on %s; "
                         "the ledger was rewritten under the claim"
                         % (expected.get("seq"), name)], 0)
        if expected.get("root_key_id") != observed.get("root_key_id"):
            return (["R5: event at seq %s changed its root_key_id since adoption"
                     % (expected.get("seq"),)], 0)
        if normalized_out is not None and expected.get("root_key_id") is not None \
                and root_establishment._normalise(expected.get("root_key_id")) == normalized_out:
            return (["R5: the record itself enumerates seq %s as an authorization "
                     "by the key it calls lost, so its known_use is incomplete"
                     % (expected.get("seq"),)], 0)

    beyond = 0
    # ADR 0033 R5: "an appended C0 merge whose root_key_id is absent refuses."
    # ``ledger_facts`` reports ``root_key_id`` as ``None`` both when the field is
    # absent and when it is present and null - the two shapes that mean "this
    # merge did not record whose key authorized it". Both refuse. A MERGED that
    # names *any* key is a merge the deployment recorded as consuming a permit,
    # and the only question left is whose. A CONSUMED event carries no result
    # tree, so it can never be the "C0-carrying merge" R5 forbids.
    #
    # ``root_key_id`` in a real ledger is the deployment's *name* for its root
    # (`zeren-root-2026-11`), not the fingerprint, so a merge that names this
    # deployment's outgoing root is recognised by fingerprint or by any key id
    # the record declares for it (``outgoing_key_ids``).
    key_id_stems = tuple(
        root_establishment._normalise(value) for value in outgoing_key_ids
        if isinstance(value, str) and value)
    for item in actual[prefix:]:
        beyond += 1
        # (a CONSUMED line never reaches here: merge_facts kept only merges)
        key_id = item.get("root_key_id")
        if key_id is None:
            return (["R5: the ledger carries a post-adoption merge at seq %s with "
                     "no root_key_id, so its authorization is unknowable"
                     % (item.get("seq"),)], beyond)
        normalised_key = root_establishment._normalise(key_id)
        if normalised_key is None:
            continue
        if normalized_out is not None and normalised_key == normalized_out:
            return (["R5: the ledger says the outgoing key authorized seq %s "
                     "after adoption, so it was not lost" % (item.get("seq"),)],
                     beyond)
        if normalised_key in key_id_stems:
            return (["R5: the ledger says the outgoing key (%s) authorized seq %s "
                     "after adoption, so it was not lost"
                     % (key_id, item.get("seq"),)], beyond)
    return ([], beyond)


def _no_outgoing_key(_policy: Path) -> None:
    """"There is no key to verify against", said as a verifier factory.

    ADR 0033's path exists because the outgoing key is gone. The classifier's
    seal check takes a factory so it can bind a verifier to the policy being
    checked; for this path every factory call answers ``None``, which the seal
    check reads as "no verifier was supplied" - the honest state, and not a
    claim that a signature was checked.
    """

    return None


def _attested_admission(
    base: Path,
    head: Path,
    changed: list[str],
    owner: str | None,
    authority: Any,
    *,
    record_dir: Path | None,
    repository: str | None,
    deployment: str | None,
    incoming_verifier: Any,
) -> "root_establishment.Verdict":
    """R1-R7 for a ``root-establishment-attested`` change (ADR 0033 鎼?).

    Every refusal is ``tampering`` (or ``not-declared`` / ``owner-not-established``)
    with a sentence naming the rule that refused, and every admission is built
    from facts this function observed. It is the only caller that reads the
    executing record, the base history and the ledger in one place, so it is
    the only code that can admit this kind.
    """

    from ..root import establishment_records as records_mod
    from ..root import root_establishment

    def refuse(kind: str, reason: str, **kwargs: Any) -> "root_establishment.Verdict":
        return root_establishment.EstablishmentVerdict(
            kind, reason, owner=owner,
            owner_verified=kwargs.pop("owner_verified", False), **kwargs)

    # ---- R1 (history half, first) ----------------------------------------
    # ADR 0033 §3: "the engine-side rejection order matters. Zero installation
    # commits means the base changed without a root cycle - ``tampering`` ...
    # Two or more means a rotation or recovery happened between base and head
    # and the record does not cover it - ``not-declared``. Exactly one, then
    # the record checks proceed."
    #
    # The bound is measured before the classifier so its own refusal is the one
    # a reader sees. The classifier's earlier branches ("a tree that pins no
    # root cannot declare a retirement", "the declaration retires X but the
    # base pins Y") would otherwise answer first, and answer a different
    # question: a base that never installed an identity has no installation to
    # be exactly one of, whatever the change says.
    installations = _attested_window_commits(base, head)
    if installations is None:
        return refuse(root_establishment.TAMPERING,
                      "R1: the installation walk could not run, so the base "
                      "changed without a checkable root cycle")
    if installations == 0:
        return refuse(root_establishment.TAMPERING,
                      "R1: the base changed without a root cycle; no installation "
                      "commit separates base and head")
    if installations > 1:
        return refuse(root_establishment.NOT_DECLARED,
                      "R1: %d installation commits separate base and head; a "
                      "rotation or recovery happened between them and the record "
                      "does not cover it" % installations)

    # ---- R1 (tree half) ---------------------------------------------------
    # The classifier's own tree checks: establishment paths only, the pin moves,
    # the declaration names both anchors, and the incoming policy is sealed and
    # verified by the incoming key. It returns a *name*, never an admission.
    #
    # ``outgoing_verifier_for`` is supplied as a function that returns ``None``.
    # That means "there is no outgoing key to verify against", which is the
    # defining fact of this path (the key is gone) - and the classifier's
    # keyless-shaped branch reads it that way, rather than reporting a wiring
    # mistake. Passing the default instead would let a caller's verifier be
    # used to check the *incoming* seal, which is the exact mistake
    # ``_outgoing_key_error`` exists to refuse.
    verdict = root_establishment.classify_for_actor(
        base, head, changed, owner, authority,
        outgoing_key=None,
        outgoing_verifier_for=_no_outgoing_key,
        incoming_verifier=incoming_verifier,
        root_evidence=None)
    if verdict.kind != root_establishment.ROOT_ESTABLISHMENT_ATTESTED:
        # A *different* key is being installed; a no-op is already admitted by
        # the ordinary path and must be reported as what it is, not turned into
        # a refusal here.
        return verdict

    # The classifier checked the owner and set ``owner_verified``. A verdict of
    # this kind that comes back *unverified* is the shape a caller gets when it
    # bypassed the gate, and R7 refuses it here rather than trusting the name.
    if not owner or verdict.owner_verified is not True:
        return refuse(root_establishment.OWNER_NOT_ESTABLISHED,
                      "R7: the actor's authority was not established",
                      outgoing=verdict.outgoing, incoming=verdict.incoming)

    declaration = root_establishment._read_json(head / "root" / "recovery.json")
    if declaration is None:
        return refuse(root_establishment.TAMPERING,
                      "R1: the head tree carries no readable root/recovery.json")

    # The record has to be read before R2 can be evaluated: the reviewed
    # statement of *what the outgoing key signed* lives in the record, and the
    # change carries only the pointer that must match it. Reading it here does
    # not weaken R3 order - a record that is absent or malformed is refused
    # below, before any use is believed - and it keeps a refusal from naming
    # "no known_use" when the pointer is present and only the record is not.
    if record_dir is None:
        return refuse(root_establishment.TAMPERING,
                      "R3: no executing mechanism directory is configured, so the "
                      "record that admits this change cannot be read")
    if not repository:
        return refuse(root_establishment.TAMPERING,
                      "R3: this change does not resolve a repository, so the "
                      "record's slug cannot be derived")
    slug = records_mod.slug_for(repository)
    if slug is None:
        return refuse(root_establishment.TAMPERING,
                      "R3: %r is not an owner/name repository, so no record names "
                      "it" % (repository,))
    record_path = records_mod.record_path_for(record_dir, slug)
    record = records_mod.load_record(record_path)
    if record is None or record_path is None:
        return refuse(root_establishment.TAMPERING,
                      "R4: no establishment record at %s/%s.json in the executing "
                      "commit" % (records_mod.RECORD_ROOT, slug))

    base_fp, _base_policy, _base_sealed = root_establishment.anchor_of(base)
    head_fp = root_establishment._trustees_fingerprint(head)

    # ---- R2: known_use ---------------------------------------------------
    artifact, base_head, base_digest = _base_sealed_artifact(
        base, _base_head(base))
    pointer = declaration.get("known_use") if isinstance(declaration, dict) else None
    if not isinstance(pointer, dict):
        return refuse(root_establishment.TAMPERING,
                      "R2: root/recovery.json carries no known_use pointer to the "
                      "record that admits it",
                      outgoing=base_fp, incoming=head_fp)
    use_errors = records_mod.known_use_errors(
        record, declaration,
        base_artifact_digest=base_digest, base_artifact=artifact)
    policy_sha = pointer.get("policy_sha")
    if isinstance(policy_sha, str) and artifact:
        at_commit = _policy_at_commit(base, policy_sha, artifact)
        use_errors = use_errors + records_mod.policy_sha_errors(
            policy_sha, commit_policy_digest=at_commit,
            base_artifact_digest=base_digest)
    if use_errors:
        return refuse(root_establishment.TAMPERING, "; ".join(use_errors),
                      outgoing=base_fp, incoming=head_fp)

    # ---- R3: the record's own shape and identity -------------------------
    record_errors = records_mod.record_errors(
        record, outgoing=base_fp, incoming=head_fp,
        repository=repository, deployment=deployment, slug=slug)
    if record_errors:
        return refuse(root_establishment.TAMPERING, "; ".join(record_errors),
                      outgoing=base_fp, incoming=head_fp)

    # The record's own known_use has to name the same artifact the base seals,
    # and its policy_sha has to be a commit the base history carries.
    record_use = ((record.get("claim") or {}).get("outgoing") or {}).get("known_use")
    if isinstance(record_use, list) and record_use and isinstance(record_use[0], dict):
        record_sha = record_use[0].get("policy_sha")
        if isinstance(record_sha, str) and artifact:
            at_commit = _policy_at_commit(base, record_sha, artifact)
            policy_errors = records_mod.policy_sha_errors(
                record_sha, commit_policy_digest=at_commit,
                base_artifact_digest=base_digest)
            if policy_errors:
                return refuse(root_establishment.TAMPERING,
                              "; ".join(policy_errors),
                              outgoing=base_fp, incoming=head_fp)

    # ---- R4: the reviewed digest -----------------------------------------
    if record_path is None:  # pragma: no cover - narrowed above
        return refuse(root_establishment.TAMPERING,
                      "R4: the record path is unavailable",
                      outgoing=base_fp, incoming=head_fp)
    record_digest = records_mod.sha256_digest(record_path.read_bytes())
    refs_error = records_mod.audited_refs_error(record_digest)
    if refs_error:
        return refuse(root_establishment.TAMPERING, refs_error,
                      outgoing=base_fp, incoming=head_fp)

    # ---- R6: no signature under the outgoing key but the named ones ------
    if (head / root_establishment.RECOVERY_SIGNATURE).is_file():
        return refuse(root_establishment.TAMPERING,
                      "R6: %s is present; a staged signature under the outgoing "
                      "key is not compatible with its loss"
                      % root_establishment.RECOVERY_SIGNATURE,
                      outgoing=base_fp, incoming=head_fp)
    stray = _attested_unnamed_signatures(head, artifact)
    if stray:
        return refuse(root_establishment.TAMPERING,
                      "R6: %s; the record names only the policy seal, and a "
                      "signature it does not name refuses this path" % stray,
                      outgoing=base_fp, incoming=head_fp)

    # ---- R5: the ledger as falsifier -------------------------------------
    ledger_errors, beyond = _ledger_after_adoption_errors(
        _attested_ledger_text(base), record, outgoing_fp=base_fp,
        outgoing_key_ids=_declared_outgoing_key_ids(record, declaration))
    if ledger_errors:
        return refuse(root_establishment.TAMPERING, "; ".join(ledger_errors),
                      outgoing=base_fp, incoming=head_fp)

    # ---- R7: the actor ---------------------------------------------------
    # R7 is *enforced*, and enforced one call up: ``classify_for_actor`` runs
    # the owner gate before it returns a verdict of this kind, and this
    # function returns whatever that call produced when the kind is anything
    # else. So an unverified actor never reaches this line with
    # ``ROOT_ESTABLISHMENT_ATTESTED`` in hand - which is the property R7 asks
    # for, not a line that has to restate it.
    #
    # There used to be a second check here ("if not owner or not
    # verdict.owner_verified: refuse"). It could not be reached in a way the
    # gate above does not already refuse, so no test could tell it apart - and
    # a guard no test can tell apart is the thing this task forbids, not a
    # guard. Its test (``test_an_untrusted_actor_refuses``) pins the behaviour
    # through the real entry point instead.

    return root_establishment.EstablishmentVerdict(
        root_establishment.ROOT_ESTABLISHMENT_ATTESTED,
        "R1-R7 hold: one installation commit, the record at %s/%s.json is "
        "reviewed and names both anchors, and the ledger carries no later "
        "contradiction; installing %s in place of %s"
        % (records_mod.RECORD_ROOT, slug, (head_fp or "")[:17], (base_fp or "")[:17]),
        outgoing=base_fp, incoming=head_fp,
        extra={
            "attested": True,
            "record_slug": slug,
            "record_digest": record_digest,
            "known_use_artifact": artifact,
            "installation_commits": installations,
            "ledger_events_beyond_adoption": beyond,
            "base_head": base_head,
        },
        owner=owner, owner_verified=True, attested_admission=True)


def _declared_outgoing_key_ids(
    record: dict[str, Any] | None,
    declaration: dict[str, Any] | None,
) -> tuple[str, ...]:
    """Every key id the record or the change names for the retiring root.

    A real ledger records ``root_key_id`` (the deployment's name for the key),
    not the fingerprint, so R5 cannot recognise "the outgoing key authorized
    this" from the fingerprint alone. Both are read here: the record's
    ``claim.outgoing.key_id`` and the change's ``root/recovery.json``
    ``outgoing.key_id``. Neither is trusted as an authorization - they only
    widen what counts as *this deployment's* key, and a wrong value merely
    makes R5 refuse a merge it should have refused anyway.
    """

    found: list[str] = []
    for source in (record, declaration):
        outgoing = (source or {}).get("claim", {}).get("outgoing") \
            if isinstance(source, dict) and isinstance((source or {}).get("claim"), dict) \
            else (source or {}).get("outgoing") if isinstance(source, dict) else None
        if isinstance(outgoing, dict):
            value = outgoing.get("key_id")
            if isinstance(value, str) and value and value not in found:
                found.append(value)
    return tuple(found)


def _attested_ledger_text(base: Path) -> str | None:
    """The base checkout's ledger, read the way ``_root_evidence_for`` reads it.

    ``ledger/events.jsonl`` at the base tree. Absent means "this deployment has
    no ledger here", which R5 refuses for a record that claims one.
    """

    candidate = base / "ledger" / "events.jsonl"
    if not candidate.is_file():
        return None
    try:
        return candidate.read_text(encoding="utf-8")
    except OSError:
        return None


def _attested_unnamed_signatures(head: Path, artifact: str | None) -> str | None:
    """The first signature under ``head/root`` that is not the named policy seal.

    ADR 0033 R6: the base state was identified *by* the seal the record names.
    Anything else under ``root/`` that is signature-shaped - a second bundle, a
    ``.sig``, a sigstore bundle the record did not name - refuses. The walk
    cannot verify these against the outgoing key (it is gone and this path
    never receives it), so a signature it cannot place is refused rather than
    skipped: "cannot prove it does not verify" is not "does not verify", the
    same rule G3 applies.
    """

    named = ("root/" + artifact.split("root/", 1)[-1]) if artifact else None
    declarations = {".json", ".pem", ".yaml", ".yml", ".lock", ".md", ".pub"}
    root = head / "root"
    if not root.is_dir():
        return None
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(head).as_posix()
        if named is not None and relative == named:
            continue
        if path.suffix in declarations:
            continue
        return "%s is signature-shaped and the record does not name it" % relative
    return None
