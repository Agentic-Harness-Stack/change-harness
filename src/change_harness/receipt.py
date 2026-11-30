"""Verify a merge receipt against the v0.1 schema, without adding a dependency.

The receipt is the only artefact that answers, months later, "was this exact change
allowed to land, by which authority, on which tree, and can we check it now". The
schema in ``spec/v0.1/receipt.schema.json`` describes the shape; this module checks
it. It is deliberately a verifier first: a verifier can be used against data that
already exists, and it is the half an auditor actually needs. Issuing a receipt
requires a real merge, which is a separate step.

Nothing here trusts its input. Every failure is an error string, and a receipt that
cannot be read is a receipt that does not verify.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA_ID = "change-harness/receipt/v0.1"
RECEIPT_STATES = ("ISSUED", "CONSUMED", "MERGED", "REVOKED", "EXPIRED", "FAILED")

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
    "recorded_at",
)

OPTIONAL_FIELDS = (
    "merge_commit_sha",
    "policy_digest",
    "evidence_bundle_digest",
)

SIGNATURE_REQUIRED = ("key_id", "alg", "sig")
SIGNATURE_ALGORITHMS = ("ed25519", "ecdsa-sha256", "rsa-sha256")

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
    return errors


def _signature_errors(signatures: Any) -> list[str]:
    if signatures is None:
        return []
    if not isinstance(signatures, list):
        return ["signatures must be a list"]
    if not signatures:
        return ["signatures must contain at least one signature"]
    errors: list[str] = []
    for index, entry in enumerate(signatures):
        if not isinstance(entry, dict):
            errors.append(f"signatures[{index}] must be an object")
            continue
        for field in SIGNATURE_REQUIRED:
            if field not in entry:
                errors.append(f"signatures[{index}] missing {field!r}")
        unknown = sorted(set(entry) - set(SIGNATURE_REQUIRED))
        for field in unknown:
            errors.append(f"signatures[{index}] unexpected field {field!r}")
        alg = entry.get("alg")
        if alg is not None and alg not in SIGNATURE_ALGORITHMS:
            errors.append(
                f"signatures[{index}].alg must be one of {SIGNATURE_ALGORITHMS}, "
                f"got {alg!r}"
            )
        for field in ("key_id", "sig"):
            value = entry.get(field)
            if value is not None and (not isinstance(value, str) or not value):
                errors.append(f"signatures[{index}].{field} must be a non-empty string")
    return errors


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
