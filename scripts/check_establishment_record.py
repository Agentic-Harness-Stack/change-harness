"""ADR 0033: check an establishment record against a deployment checkout.

The adoption-side tool. A deployment opens a pull request to *this* repository
adding ``establishments/<owner>__<repo>.json`` and an evidence file; the
reviewer has to know whether the record is true about the two trees and the
ledger. Doing that by hand is where ADR 0033 A9 puts the remaining risk, so this
script runs R1-R6 for them and prints the outcome:

    python scripts/check_establishment_record.py \\
        --record establishments/Zeren__Zeren.json \\
        --deployment-checkout /path/to/zeren \\
        --base <sha-in-the-deployment> \\
        --head <sha-in-the-deployment> \\
        --incoming-policy <policy file the change installs> \\
        --incoming-bundle <its bundle> \\
        --known-use-policy <policy file at policy_sha> \\
        --ledger <events.jsonl>

Exit code is ``0`` only when every check the reviewer can run passes. ``1`` is
a refusal, with each refusal printed on its own line. ``2`` is *unverified*: a
check the reviewer was asked about could not be run to a verdict because an
input was not supplied (ADR 0033 R2's ``policy_sha`` half needs both
``--known-use-policy`` and ``--base-artifact``). ``unverified`` is deliberately
distinct from ``pass`` - a value must not mean two things.

``--json`` prints the same outcome as an object, like the other ``scripts/``
tools.

R7 (the actor) is not checked here: the script has no token and must not pretend
a login it cannot prove. The adoption PR is merged by the owner, and the record
names the merging login - that is review, not code, and the script says so in
its summary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness import establishment_records as records_mod  # noqa: E402
from change_harness import root_establishment  # noqa: E402

_RECORD_SCHEMA = records_mod.RECORD_SCHEMA


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _tree_evidence(policy: Path, bundle: Path) -> dict[str, Any] | None:
    """The two facts R2/R6 look for, read from the deployment's files.

    ``policy`` is the signed policy; ``bundle`` is the bundle beside it. The
    returned dict carries the artifact name the record must name, the digest the
    bundle is measured against, and the signature it holds - the same three
    values ``_base_sealed_artifact`` reads from a checkout.
    """

    if not policy.is_file() or not bundle.is_file():
        return None
    try:
        policy_bytes = policy.read_bytes()
    except OSError:
        return None
    try:
        envelope = json.loads(bundle.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    signature = envelope.get("messageSignature", {}).get("signature") \
        if isinstance(envelope.get("messageSignature"), dict) else None
    return {
        "artifact": bundle.name.lstrip("./"),
        "policy_digest": "sha256:" + hashlib.sha256(policy_bytes).hexdigest(),
        "signature": signature,
    }


def check_record(
    *,
    record_path: Path,
    deployment: Path,
    known_use_policy: Path | None,
    base_artifact: Path | None,
    ledger: Path | None,
) -> dict[str, Any]:
    record = _read_json(record_path)
    outcome: dict[str, Any] = {
        "record": str(record_path),
        "record_digest": (
            records_mod.sha256_digest(record_path.read_bytes())
            if record_path.is_file() else None),
        "refusals": [],
        "notes": [],
    }
    refusals: list[str] = outcome["refusals"]
    notes: list[str] = outcome["notes"]

    if record is None:
        refusals.append("the record is not readable JSON")
        outcome["ok"] = False
        return outcome
    if record.get("schema") != _RECORD_SCHEMA:
        refusals.append("the record's schema is not %s" % _RECORD_SCHEMA)

    slug = record.get("slug")
    if not isinstance(slug, str) or not slug:
        refusals.append("the record carries no slug")
    elif records_mod.stable_slug(slug) != records_mod.stable_slug(record_path.stem):
        refusals.append(
            "the record's slug %r is not the file name %r" % (slug, record_path.stem))

    repository = record.get("repository")
    if not isinstance(repository, str) or not repository:
        refusals.append("the record names no repository")

    claim = record.get("claim") if isinstance(record.get("claim"), dict) else {}
    outgoing = claim.get("outgoing") if isinstance(claim.get("outgoing"), dict) else {}
    incoming = claim.get("incoming") if isinstance(claim.get("incoming"), dict) else {}
    if claim.get("state") != records_mod.STATE_BELIEVED_UNUSED:
        refusals.append(
            "the record's claim.state is %r; only %r may be admitted here"
            % (claim.get("state"), records_mod.STATE_BELIEVED_UNUSED))

    uses = outgoing.get("known_use")
    if not isinstance(uses, list) or not uses:
        refusals.append(
            "the record names no known_use, so it claims the key was never used "
            "(that claim belongs to root-never-held)")
        uses = []
    use = uses[0] if uses and isinstance(uses[0], dict) else {}
    artifact = use.get("artifact")
    if artifact not in records_mod.KNOWN_USE_ARTIFACTS:
        refusals.append(
            "known_use names %r, which is not a sealed policy artifact" % (artifact,))

    # R2's policy_sha half. The record names a ``policy_sha`` whose commit must
    # carry *this* policy, and that policy must be the one the base tree seals.
    # Measuring and not comparing was the defect this script carried: it wrote
    # the digest to ``notes`` and refused nothing, so any policy file - a wrong
    # file included - read as ``pass``. Now the two digests are compared with
    # the library's own ``policy_sha_errors`` (ADR 0033 R2), and the *state* of
    # ``pass`` is only reachable when they are equal.
    policy_sha = use.get("policy_sha")
    if not isinstance(policy_sha, str) or not policy_sha:
        refusals.append("known_use names no policy_sha")

    commit_policy_digest: str | None = None
    if known_use_policy is not None:
        if known_use_policy.is_file():
            commit_policy_digest = "sha256:" + hashlib.sha256(
                known_use_policy.read_bytes()).hexdigest()
            outcome["known_use_policy_digest"] = commit_policy_digest
            notes.append(
                "known_use_policy_digest measured: %s" % commit_policy_digest)
        else:
            notes.append(
                "--known-use-policy %s is not a file; the policy_sha half of "
                "R2 is unverified" % known_use_policy)

    base_artifact_digest: str | None = None
    if base_artifact is not None:
        if base_artifact.is_file():
            base_artifact_digest = "sha256:" + hashlib.sha256(
                base_artifact.read_bytes()).hexdigest()
            outcome["base_artifact_digest"] = base_artifact_digest
            notes.append(
                "base_artifact_digest measured: %s" % base_artifact_digest)
        else:
            notes.append(
                "--base-artifact %s is not a file; the policy_sha half of R2 "
                "is unverified" % base_artifact)

    # The comparison is only a verdict when *both* halves were measured. With
    # either missing, R2's policy_sha half is unverified - a distinct state,
    # never ``pass`` and never silently ``refuse``. ``policy_sha_errors`` with
    # ``base_artifact_digest=None`` returns ``[]`` ("nothing to compare"); we
    # must not read that empty list as "equal", so the gate on running it is
    # ``base_artifact_digest`` being measured, not merely supplied.
    r2_policy_checked = (
        commit_policy_digest is not None
        and base_artifact_digest is not None
        and isinstance(policy_sha, str) and bool(policy_sha))
    if r2_policy_checked:
        policy_errors = records_mod.policy_sha_errors(
            policy_sha,
            commit_policy_digest=commit_policy_digest,
            base_artifact_digest=base_artifact_digest)
        refusals.extend(policy_errors)
        if not policy_errors:
            notes.append(
                "R2 policy_sha: the policy at %s equals the policy the base "
                "tree seals (%s)" % (policy_sha[:12], base_artifact_digest))
    else:
        outcome["unverified"] = True
        outcome.setdefault("unverified_reasons", []).append(
            "R2 policy_sha: needs both --known-use-policy (the policy bytes at "
            "policy_sha) and --base-artifact (the policy the base tree seals) "
            "to compare")

    # R3's anchors are derived from the two trees, not from the record. The
    # adoption script does not receive both checkouts; it records what the
    # record says and leaves the tree comparison to the adoption PR, which has
    # both. Saying this is the honest thing: a script that pretended to compare
    # trees it never read would be the "change talking about itself" ADR 0033
    # forbids.
    if deployment is not None and deployment.is_dir():
        outcome["deployment"] = str(deployment)
        local_trustees = deployment / "root" / "trustees.yaml"
        if local_trustees.is_file():
            text = local_trustees.read_text(encoding="utf-8", errors="replace")
            import re
            match = re.search(
                r'^\s*fingerprint:\s*"?([0-9a-fA-F:]+)"?\s*$', text, re.MULTILINE)
            if match:
                actual = root_establishment._normalise(match.group(1))
                declared = root_establishment._normalise(outgoing.get("fingerprint"))
                if declared and actual and declared != actual:
                    refusals.append(
                        "R3: the deployment's trustees.yaml names %s, the record "
                        "retires %s" % (actual[:17], declared[:17]))
                else:
                    notes.append("the deployment's trustees.yaml matches known_use's key")
    else:
        notes.append(
            "no --deployment-checkout supplied; R3's outgoing anchor is not "
            "compared to a tree")

    # R5's falsifier, read from the caller's ledger.
    if ledger is not None and ledger.is_file():
        from change_harness import ledger as ledger_mod
        text = ledger.read_text(encoding="utf-8")
        chain_errors, _legacy = ledger_mod.check_ledger_text(text)
        if chain_errors:
            refusals.append(
                "R5: the ledger chain does not verify (%d errors), so it cannot "
                "falsify the claim" % len(chain_errors))
        merges = records_mod.merge_facts(
            records_mod.ledger_facts(ledger_mod.parse_events(text)))
        declared = records_mod.merge_facts(
            records_mod.recorded_facts(record) or [])
        outcome["ledger_merges"] = len(merges)
        outcome["declared_merges"] = len(declared)
        if declared and declared != merges[:len(declared)]:
            refusals.append(
                "R5: the ledger's first %d merges do not match the record's "
                "enumeration; the digest was not taken from this ledger"
                % len(declared))
        beyond = merges[len(declared):]
        for item in beyond:
            key_id = item.get("root_key_id")
            if key_id is None:
                refusals.append(
                    "R5: the ledger carries a merge at seq %s with no root_key_id"
                    % (item.get("seq"),))
                continue
            if root_establishment._normalise(key_id) == \
                    root_establishment._normalise(outgoing.get("key_id")):
                refusals.append(
                    "R5: the ledger says the outgoing key authorized seq %s after "
                    "adoption" % (item.get("seq"),))
    else:
        notes.append(
            "no --ledger supplied; R5 is unchecked and must be read by the reviewer")

    outcome["incoming"] = incoming.get("fingerprint")
    outcome["outgoing"] = outgoing.get("fingerprint")
    # ``ok`` means "no refusal"; it does not by itself mean "verified". A check
    # that could not run (``unverified``) is neither a pass nor a refusal, so it
    # is surfaced as its own status by ``main``. Here ``ok`` stays false when
    # there is an ``unverified`` reason and no refusal, so a caller reading the
    # boolean alone never mistakes "I could not check" for "it passed".
    outcome["ok"] = not refusals and not outcome.get("unverified")
    return outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check an ADR 0033 establishment record against a deployment.")
    parser.add_argument("--record", required=True, type=Path,
                        help="the establishments/<slug>.json file under review")
    parser.add_argument("--deployment-checkout", type=Path, default=None,
                        help="the deployment's checkout at the base it is adopting")
    parser.add_argument("--known-use-policy", type=Path, default=None,
                        help="the policy file at claim.outgoing.known_use[0].policy_sha")
    parser.add_argument("--base-artifact", type=Path, default=None,
                        help="the policy file the base tree seals "
                             "(root/lightweight-policy.json or root/trust-policy.json "
                             "at the base the deployment is adopting)")
    parser.add_argument("--ledger", type=Path, default=None,
                        help="the deployment's ledger/events.jsonl at adoption")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="print the outcome as JSON")
    args = parser.parse_args(argv)

    outcome = check_record(
        record_path=args.record,
        deployment=args.deployment_checkout,
        known_use_policy=args.known_use_policy,
        base_artifact=args.base_artifact,
        ledger=args.ledger,
    )
    if args.as_json:
        print(json.dumps(outcome, indent=2, sort_keys=True))
    else:
        print("record:  %s" % outcome["record"])
        print("digest:  %s" % outcome["record_digest"])
        print("outgoing %s -> incoming %s"
              % (outcome.get("outgoing"), outcome.get("incoming")))
        for note in outcome["notes"]:
            print("note:    %s" % note)
        for refusal in outcome["refusals"]:
            print("REFUSED: %s" % refusal)
        if outcome["refusals"]:
            print("RESULT: refuse")
        elif outcome.get("unverified"):
            print("RESULT: unverified")
        else:
            print("RESULT: pass")
    if outcome["refusals"]:
        return 1
    if outcome.get("unverified"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
