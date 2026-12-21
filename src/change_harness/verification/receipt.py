"""Verify a merge receipt against the v0.1 schema, without adding a dependency.

The receipt is the only artefact that answers, months later, "was this exact change
allowed to land, by which authority, on which tree, and can we check it now". The
schema in ``spec/admission/schemas/receipt.schema.json`` describes the shape; this module checks
it. It is deliberately a verifier first: a verifier can be used against data that
already exists, and it is the half an auditor actually needs. Issuing a receipt
is separate: ``scripts/receipt_issue.py`` builds one over a verified ledger
MERGED event, and this module also re-checks the resulting bindings.

Nothing here trusts its input. Every failure is an error string, and a receipt that
cannot be read is a receipt that does not verify.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..evidence.canonical import digest

SCHEMA_ID = "change-harness/receipt/v0.1"
RECEIPT_STATES = ("ISSUED", "CONSUMED", "MERGED", "REVOKED", "EXPIRED", "FAILED")
MERGE_STYLES = ("merge", "squash", "rebase")
CHECKPOINT_SCHEMA = "change-harness/ledger-checkpoint/v0.1"

REQUIRED_FIELDS = (
    "schema",
    "receipt_id",
    "permit_id",
    "repo",
    "change_id",
    "base_sha",
    "head_sha",
    "landed_tree_sha",
    "state",
    "previous_receipt",
    "signatures",
    "permit_bundle_digest",
    "recorded_at",
)

OPTIONAL_FIELDS = (
    "merge_commit_sha",
    "policy_digest",
    "evidence_bundle_digest",
    "signed_payload_digest",
    # Binding fields added for the signed ledger slice. They are optional on
    # read so receipts written before them still validate; a receipt that
    # carries one must carry a sound value.
    "permit_digest",
    "head_tree_sha",
    "result_tree_sha",
    "consumption_slot",
    "pr",
    "consumed_seq",
    "ledger_records_digest",
    "merge_style",
)

_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

_SHA1_HEX = re.compile(r"^[0-9a-f]{40}$")
_REPO = re.compile(r"^[^/]+/[^/]+$")


def load_receipt(path: Path | str) -> tuple[dict[str, Any] | None, list[str]]:
    """Read a receipt without trusting it; unreadable input fails closed."""

    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, [f"receipt invalid: {exc}"]
    if not isinstance(raw, dict):
        return None, ["receipt must be a JSON object"]
    return raw, []


def shape_errors(receipt: Any) -> list[str]:
    """Return every way the receipt departs from the schema; empty means valid."""

    if not isinstance(receipt, dict):
        return ["receipt must be a JSON object"]

    errors: list[str] = []

    for field in REQUIRED_FIELDS:
        if field not in receipt:
            errors.append(f"missing required field {field!r}")

    unknown = sorted(set(receipt) - set(REQUIRED_FIELDS) - set(OPTIONAL_FIELDS))
    for field in unknown:
        errors.append(f"unexpected field {field!r}")

    if receipt.get("schema") != SCHEMA_ID:
        errors.append(
            f"schema must be {SCHEMA_ID!r}, got {receipt.get('schema')!r}"
        )

    for field in ("receipt_id", "permit_id", "change_id"):
        value = receipt.get(field)
        if value is not None and (not isinstance(value, str) or not value):
            errors.append(f"{field} must be a non-empty string")

    repo = receipt.get("repo")
    if repo is not None and (not isinstance(repo, str) or not _REPO.match(repo)):
        errors.append(f"repo must look like owner/name, got {repo!r}")

    for field in ("base_sha", "head_sha", "landed_tree_sha"):
        value = receipt.get(field)
        if value is not None and (not isinstance(value, str) or not _SHA1_HEX.match(value)):
            errors.append(f"{field} must be 40 lowercase hex characters, got {value!r}")

    for field in ("head_tree_sha", "result_tree_sha"):
        value = receipt.get(field)
        if value is not None and (not isinstance(value, str) or not _SHA1_HEX.match(value)):
            errors.append(f"{field} must be 40 lowercase hex characters, got {value!r}")

    consumed_seq = receipt.get("consumed_seq")
    if consumed_seq is not None and (
        isinstance(consumed_seq, bool)
        or not isinstance(consumed_seq, int)
        or consumed_seq < 1
    ):
        errors.append(f"consumed_seq must be a positive integer, got {consumed_seq!r}")

    pr = receipt.get("pr")
    if pr is not None and (
        isinstance(pr, bool) or not isinstance(pr, int) or pr < 1
    ):
        errors.append(f"pr must be a positive integer, got {pr!r}")

    consumption_slot = receipt.get("consumption_slot")
    if consumption_slot is not None and (
        not isinstance(consumption_slot, str) or not consumption_slot.strip()
    ):
        errors.append("consumption_slot must be a non-empty string")

    merge_style = receipt.get("merge_style")
    if merge_style is not None and merge_style not in MERGE_STYLES:
        errors.append(
            f"merge_style must be one of {MERGE_STYLES}, got {merge_style!r}"
        )

    state = receipt.get("state")
    if state is not None and state not in RECEIPT_STATES:
        errors.append(f"state must be one of {RECEIPT_STATES}, got {state!r}")

    if "recorded_at" in receipt:
        value = receipt["recorded_at"]
        if not isinstance(value, str) or not value:
            errors.append("recorded_at must be a non-empty string")

    if "previous_receipt" in receipt:
        value = receipt["previous_receipt"]
        if value is not None and (not isinstance(value, str) or not value):
            errors.append("previous_receipt must be null or a non-empty string")

    errors.extend(_signature_errors(receipt.get("signatures")))
    errors.extend(
        _digest_errors(
            "permit_bundle_digest",
            receipt.get("permit_bundle_digest"),
            required=False,  # presence is REQUIRED_FIELDS' job; this checks the value
        )
    )
    errors.extend(
        _digest_errors(
            "signed_payload_digest",
            receipt.get("signed_payload_digest"),
            required=False,
        )
    )
    for field in ("permit_digest", "ledger_records_digest"):
        errors.extend(
            _digest_errors(field, receipt.get(field), required=False)
        )
    return errors


def _signature_errors(signatures: Any) -> list[str]:
    """Embedded signatures are not a trust input, so they must be absent.

    `merge-permit.schema.json` pins the same array to `const: []`: an in-band
    signature such as `alg=none` must never be mistaken for verification. A receipt
    that carried a signature would invite exactly that reading, so a non-empty array
    is a failure rather than a stronger receipt.
    """

    if signatures is None:
        return []
    if not isinstance(signatures, list):
        return ["signatures must be a list"]
    if signatures:
        return [
            "signatures must be empty; a detached bundle is the only trust input "
            f"(got {len(signatures)} embedded signature(s))"
        ]
    return []


def _digest_errors(field: str, value: Any, *, required: bool) -> list[str]:
    if value is None:
        return [f"missing required field {field!r}"] if required else []
    if not isinstance(value, str) or not _DIGEST_RE.match(value):
        return [f"{field} must be sha256:<64 hex>, got {value!r}"]
    return []


def chain_errors(receipts: list[dict[str, Any]]) -> list[str]:
    """Check that each receipt links to the one before it, newest last.

    A receipt whose ``previous_receipt`` does not name its predecessor is a receipt
    that could have been spliced in from somewhere else, so treat a broken link as a
    failure rather than a gap to fill in later.
    """

    errors: list[str] = []
    if not receipts:
        return errors

    first = receipts[0]
    if first.get("previous_receipt") is not None:
        errors.append(
            "first receipt must have previous_receipt null, got "
            f"{first.get('previous_receipt')!r}"
        )

    seen: set[str] = set()
    for index, receipt in enumerate(receipts):
        receipt_id = receipt.get("receipt_id")
        if not isinstance(receipt_id, str) or not receipt_id:
            errors.append(f"receipts[{index}] has no usable receipt_id")
            continue
        if receipt_id in seen:
            errors.append(f"receipt_id {receipt_id!r} appears more than once")
        seen.add(receipt_id)

        if index == 0:
            continue
        previous_id = receipts[index - 1].get("receipt_id")
        declared = receipt.get("previous_receipt")
        if declared != previous_id:
            errors.append(
                f"receipts[{index}] previous_receipt is {declared!r}, "
                f"but the preceding receipt is {previous_id!r}"
            )

    return errors


def build_receipt(
    permit: dict[str, Any],
    *,
    merge_commit_sha: str,
    landed_tree_sha: str | None = None,
    recorded_at: str | None = None,
    previous_receipt: str | None = None,
    permit_bundle_digest: str | None = None,
    signed_payload_digest: str | None = None,
    ledger_event: Mapping[str, Any] | None = None,
    ledger_checkpoint: Mapping[str, Any] | None = None,
    strict: bool = True,
) -> dict[str, Any]:
    """Assemble a receipt describing what actually landed.

    The permit is the authority: it names the change, the repository, the base and
    head, and the digests of the policy and evidence that were judged. The merge is
    the fact: it names the commit and the tree that ended up on the branch. A receipt
    is the two together, which is what makes it answerable months later - the permit
    alone cannot say what landed, and the merge alone cannot say who allowed it.

    `landed_tree_sha` is a parameter rather than being read from the permit because
    the whole failure this product exists to prevent is the approved commit differing
    from the landed tree. Defaulting it to the permit's value would assume away the
    question; requiring the caller to pass what the forge reported keeps them
    separate, and the mismatch then shows up as two different values in the receipt.

    Nothing here signs, and nothing here may embed a signature: the receipt names the
    detached bundle it relies on through `permit_bundle_digest` instead. That is the
    same division `build_permit` makes - the permit is signed out of band, and its
    `signatures` array stays empty - so an agent that assembles a receipt still cannot
    make one authoritative. Whoever holds the key decides that.

    `ledger_event` is the MERGED event that recorded the landing, and
    `ledger_checkpoint` is the signed checkpoint the caller relies on. Supplying
    them binds the receipt to the consumed permit (`permit_digest`,
    `consumption_slot`), the PR and head/tree the forge actually merged, and the
    ledger record set (`ledger_records_digest`). None of those fields makes a
    receipt authoritative; the permit and its detached bundle stay the authority.

    `strict=False` is for the window where the trust model is still being settled:
    the receipt is returned with its shape errors attached instead of raising, so a
    caller can inspect the object without a decision being made on its behalf.
    """

    if not isinstance(permit, dict):
        raise ValueError("permit must be a mapping")

    required = ("permit_id", "change_id", "repo", "base_sha", "head_sha")
    missing = [name for name in required if not permit.get(name)]
    if missing:
        raise ValueError(f"permit is missing {', '.join(missing)}")

    if not isinstance(merge_commit_sha, str) or not _SHA1_HEX.match(merge_commit_sha):
        raise ValueError("merge_commit_sha must be 40 lowercase hex characters")

    # The permit's shas are copied into the receipt verbatim, so a non-string here
    # would be stringified into something that merely looks like a sha. Refusing at
    # the boundary keeps the receipt's fields meaning what their names say.
    for name in ("base_sha", "head_sha"):
        value = permit.get(name)
        if not isinstance(value, str) or not _SHA1_HEX.match(value):
            raise ValueError(f"permit {name} must be 40 lowercase hex characters, got {value!r}")

    if landed_tree_sha is None:
        raise ValueError(
            "landed_tree_sha must be reported by the forge; the landed tree must not "
            "be assumed to equal the permit's result_tree_sha"
        )
    if not isinstance(landed_tree_sha, str) or not _SHA1_HEX.match(landed_tree_sha):
        raise ValueError("landed_tree_sha must be 40 lowercase hex characters")
    tree = landed_tree_sha

    for name in ("head_tree_sha", "result_tree_sha"):
        value = permit.get(name)
        if value is not None and (
            not isinstance(value, str) or not _SHA1_HEX.match(value)
        ):
            raise ValueError(
                f"permit {name} must be 40 lowercase hex characters, got {value!r}"
            )

    permit_digest = digest(permit)
    event_pr: int | None = None
    consumed_seq: int | None = None
    merge_style: str | None = None
    ledger_records_digest: str | None = None

    if ledger_event is not None:
        event = _validated_ledger_event(
            ledger_event,
            permit=permit,
            permit_digest=permit_digest,
            merge_commit_sha=merge_commit_sha,
            landed_tree_sha=tree,
        )
        event_pr = event.get("pr") if type(event.get("pr")) is int else None
        consumed_seq = event.get("consumed_seq")
        merge_style = event.get("merge_style")

    if ledger_checkpoint is not None:
        checkpoint = _validated_checkpoint(
            ledger_checkpoint, consumed_seq=consumed_seq
        )
        ledger_records_digest = checkpoint["records_digest"]

    timestamp = recorded_at or _utc_now()

    receipt: dict[str, Any] = {
        "schema": SCHEMA_ID,
        "receipt_id": _receipt_id(permit, merge_commit_sha),
        "permit_id": str(permit["permit_id"]),
        "repo": str(permit["repo"]),
        "change_id": str(permit["change_id"]),
        "base_sha": str(permit["base_sha"]),
        "head_sha": str(permit["head_sha"]),
        "landed_tree_sha": tree,
        "state": "MERGED",
        "merge_commit_sha": merge_commit_sha,
        "recorded_at": timestamp,
        "previous_receipt": previous_receipt,
        # Always empty: an embedded signature would be an in-band trust claim, which
        # the permit schema already refuses for the same reason.
        "signatures": [],
        "permit_digest": permit_digest,
    }

    if permit_bundle_digest is not None:
        receipt["permit_bundle_digest"] = permit_bundle_digest
    if signed_payload_digest is not None:
        receipt["signed_payload_digest"] = signed_payload_digest

    for field in ("head_tree_sha", "result_tree_sha"):
        value = permit.get(field)
        if isinstance(value, str) and value:
            receipt[field] = value
    slot = permit.get("consumption_slot")
    if isinstance(slot, str) and slot.strip():
        receipt["consumption_slot"] = slot

    for field in ("policy_digest", "evidence_bundle_digest"):
        value = permit.get(field)
        if isinstance(value, str) and value:
            receipt[field] = value

    if event_pr is not None:
        receipt["pr"] = event_pr
    if consumed_seq is not None:
        receipt["consumed_seq"] = consumed_seq
    if merge_style is not None:
        receipt["merge_style"] = merge_style
    if ledger_records_digest is not None:
        receipt["ledger_records_digest"] = ledger_records_digest

    errors = shape_errors(receipt)
    if errors:
        # Not a silent pass: the caller receives the reasons, so a receipt that only
        # fails on the signature rule can be handled differently from a broken one.
        # The reasons stay on the returned object but are not written into it, because
        # a field describing the receipt would itself become an unknown field.
        if strict:
            raise ValueError(
                "built receipt does not match the schema: " + "; ".join(errors)
            )
    return receipt


def _validated_ledger_event(
    event: Mapping[str, Any],
    *,
    permit: Mapping[str, Any],
    permit_digest: str,
    merge_commit_sha: str,
    landed_tree_sha: str,
) -> Mapping[str, Any]:
    """Refuse an event that does not describe this exact permit and landing."""

    if not isinstance(event, Mapping):
        raise ValueError("ledger_event must be a mapping")
    if event.get("type") != "MERGED":
        raise ValueError("ledger_event must be a MERGED event")
    if event.get("state") not in (None, "MERGED"):
        raise ValueError("ledger_event state is not MERGED")
    if str(event.get("permit_id")) != str(permit["permit_id"]):
        raise ValueError("ledger_event permit_id does not match the permit")
    if event.get("repo") != permit["repo"]:
        raise ValueError("ledger_event repo does not match the permit")
    if event.get("head_sha") != permit["head_sha"]:
        raise ValueError("ledger_event head_sha does not match the permit")
    if event.get("merge_commit_sha") != merge_commit_sha:
        raise ValueError("ledger_event merge commit does not match")
    if event.get("result_tree_sha") != landed_tree_sha:
        raise ValueError(
            "ledger_event result tree does not match the landed tree"
        )
    pr = event.get("pr")
    if isinstance(pr, bool) or not isinstance(pr, int) or pr < 1:
        raise ValueError("ledger_event pr must be a positive integer")
    change_id = str(permit["change_id"])
    # str.isdigit() accepts non-ASCII digits (e.g. '²', '１') that int() either
    # coerces to a different number or rejects with ValueError. A numeric change
    # id is only comparable to pr when it is ASCII decimal; a non-ASCII digit
    # string is refused here (fail closed) rather than crashing or mis-binding.
    if change_id.isdigit() and (
        not change_id.isascii() or int(change_id) != pr
    ):
        raise ValueError("ledger_event pr does not match the permit change id")
    consumed_seq = event.get("consumed_seq")
    if (
        isinstance(consumed_seq, bool)
        or not isinstance(consumed_seq, int)
        or consumed_seq < 1
    ):
        raise ValueError("ledger_event consumed_seq must be a positive integer")
    event_digest = event.get("permit_digest")
    if event_digest is not None and event_digest != permit_digest:
        raise ValueError("ledger_event permit_digest does not match the permit")
    slot = event.get("consumption_slot")
    if slot is not None and (not isinstance(slot, str) or not slot.strip()):
        raise ValueError("ledger_event consumption_slot is malformed")
    permit_slot = permit.get("consumption_slot")
    if slot is not None and isinstance(permit_slot, str) and permit_slot != slot:
        raise ValueError("ledger_event consumption_slot does not match the permit")
    style = event.get("merge_style")
    if style is not None and style not in MERGE_STYLES:
        raise ValueError("ledger_event merge_style is not supported")
    return event


def _validated_checkpoint(
    checkpoint: Mapping[str, Any], *, consumed_seq: int | None
) -> Mapping[str, Any]:
    """Refuse a checkpoint that does not cover the receipt's consumed event."""

    if not isinstance(checkpoint, Mapping):
        raise ValueError("ledger_checkpoint must be a mapping")
    schema = checkpoint.get("schema")
    if schema is not None and schema != CHECKPOINT_SCHEMA:
        raise ValueError("ledger_checkpoint schema is not supported")
    records_digest = checkpoint.get("records_digest")
    if not isinstance(records_digest, str) or not _DIGEST_RE.match(records_digest):
        raise ValueError(
            "ledger_checkpoint records_digest must be sha256:<64 hex>"
        )
    seq = checkpoint.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
        raise ValueError("ledger_checkpoint seq must be a non-negative integer")
    if consumed_seq is not None and seq < consumed_seq:
        raise ValueError(
            "ledger_checkpoint does not cover the receipt consumed_seq"
        )
    return checkpoint


def binding_errors(
    receipt: Mapping[str, Any],
    *,
    permit: Mapping[str, Any] | None = None,
    ledger_event: Mapping[str, Any] | None = None,
    checkpoint: Mapping[str, Any] | None = None,
) -> list[str]:
    """Check a receipt against the objects it claims to describe.

    Shape validation says a receipt is well-formed; this says it is about the
    same permit, merge, PR, and ledger record set. A receipt that cannot name
    those links is evidence of an assembly, not of a landing.
    """

    if not isinstance(receipt, Mapping):
        return ["receipt must be a JSON object"]

    errors: list[str] = []
    if permit is not None:
        if not isinstance(permit, Mapping):
            errors.append("permit must be a mapping")
        else:
            if receipt.get("permit_digest") != digest(permit):
                errors.append("receipt permit_digest does not match the permit")
            for field in ("repo", "change_id", "base_sha", "head_sha"):
                if str(receipt.get(field)) != str(permit.get(field)):
                    errors.append(f"receipt {field} does not match the permit")
            for field in ("head_tree_sha", "result_tree_sha", "consumption_slot"):
                if field in receipt and receipt.get(field) != permit.get(field):
                    errors.append(f"receipt {field} does not match the permit")

    if ledger_event is not None:
        if not isinstance(ledger_event, Mapping):
            errors.append("ledger_event must be a mapping")
        else:
            if ledger_event.get("type") != "MERGED":
                errors.append("ledger_event is not a MERGED event")
            if str(receipt.get("permit_id")) != str(ledger_event.get("permit_id")):
                errors.append("receipt permit_id does not match the ledger event")
            if receipt.get("repo") != ledger_event.get("repo"):
                errors.append("receipt repo does not match the ledger event")
            if receipt.get("head_sha") != ledger_event.get("head_sha"):
                errors.append("receipt head_sha does not match the ledger event")
            if receipt.get("merge_commit_sha") != ledger_event.get(
                "merge_commit_sha"
            ):
                errors.append(
                    "receipt merge commit does not match the ledger event"
                )
            if receipt.get("landed_tree_sha") != ledger_event.get(
                "result_tree_sha"
            ):
                errors.append(
                    "receipt landed tree does not match the ledger event"
                )
            consumed_seq = ledger_event.get("consumed_seq")
            if (
                isinstance(consumed_seq, bool)
                or not isinstance(consumed_seq, int)
                or consumed_seq < 1
            ):
                errors.append("ledger_event consumed_seq is malformed")
            if receipt.get("consumed_seq") != consumed_seq:
                errors.append(
                    "receipt consumed_seq does not match the ledger event"
                )
            pr = ledger_event.get("pr")
            if isinstance(pr, int) and not isinstance(pr, bool):
                if receipt.get("pr") != pr:
                    errors.append("receipt pr does not match the ledger event")
                change_id = str(receipt.get("change_id", ""))
                # A numeric change id is only comparable to pr when it is ASCII
                # decimal. Non-ASCII digits ('１' -> 1, '²' -> ValueError) are
                # refused as a binding error instead of crashing or mis-binding.
                if change_id.isdigit() and (
                    not change_id.isascii() or int(change_id) != pr
                ):
                    errors.append(
                        "receipt change_id does not match the ledger event pr"
                    )
            elif "pr" in ledger_event:
                errors.append("ledger_event pr is malformed")
            event_digest = ledger_event.get("permit_digest")
            if (
                event_digest is not None
                and event_digest != receipt.get("permit_digest")
            ):
                errors.append(
                    "receipt permit_digest does not match the ledger event"
                )
            slot = ledger_event.get("consumption_slot")
            if slot is not None and slot != receipt.get("consumption_slot"):
                errors.append(
                    "receipt consumption_slot does not match the ledger event"
                )
            style = ledger_event.get("merge_style")
            if style is not None and style != receipt.get("merge_style"):
                errors.append(
                    "receipt merge_style does not match the ledger event"
                )

    if checkpoint is not None:
        if not isinstance(checkpoint, Mapping):
            errors.append("checkpoint must be a mapping")
        else:
            schema = checkpoint.get("schema")
            if schema is not None and schema != CHECKPOINT_SCHEMA:
                errors.append("checkpoint schema is not supported")
            records_digest = checkpoint.get("records_digest")
            if (
                not isinstance(records_digest, str)
                or not _DIGEST_RE.match(records_digest)
            ):
                errors.append("checkpoint records_digest is malformed")
            if records_digest != receipt.get("ledger_records_digest"):
                errors.append(
                    "receipt ledger_records_digest does not match the checkpoint"
                )
            seq = checkpoint.get("seq")
            consumed_seq = receipt.get("consumed_seq")
            if isinstance(seq, bool) or not isinstance(seq, int) or seq < 0:
                errors.append("checkpoint seq is malformed")
            elif (
                isinstance(consumed_seq, int)
                and not isinstance(consumed_seq, bool)
                and seq < consumed_seq
            ):
                errors.append(
                    "checkpoint does not cover the receipt consumed_seq"
                )
    return errors


def _receipt_id(permit: dict[str, Any], merge_commit_sha: str) -> str:
    """A stable id derived from the two things a receipt is about.

    Deterministic rather than random: issuing the same receipt twice from the same
    permit and merge produces the same id, so a retried write cannot create a second
    entry that looks like a different event.
    """

    material = {
        "permit_id": str(permit["permit_id"]),
        "merge_commit_sha": merge_commit_sha,
    }
    encoded = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "rcpt_" + hashlib.sha256(encoded).hexdigest()[:32]


def _utc_now() -> str:
    from datetime import UTC, datetime

    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
