"""The C0 root-approval check behind ``verify_documents`` (ADR 0013).

A C0 change needs one artifact: a ``root-approval/v0.1`` document, signed
offline by the root key, plus the ``ch root sign`` sidecar bundle that binds the
document's exact bytes. This module reads that pair, recomputes every digest the
document claims, and verifies the signature against the key that
``root/gates.lock`` pins. It is a pure function over its inputs: no network, no
environment, no key material.

Three properties are load-bearing and must not be relaxed:

* **Fail closed.** Every failure path returns a reason. A missing document, a
  missing bundle, a missing cosign, a missing PEM, or an unreadable schema is an
  error, never a pass. ``unavailable`` is not "ok".
* **The approval never carries its own trust anchor.** The verifying key path
  and its digest come from the caller (which reads ``gates.lock``), never from
  the document. ``root_key_id`` is compared to the trustee record, not trusted.
* **Recomputation, not trust.** ``policy_digest`` and ``c0_paths_digest`` are
  recomputed from the base tree passed in. The values in the document are
  compared, never used.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ..root import root_sign
from ..policy import PolicyError, load_policy
from ..evidence.canonical import digest

SCHEMA_NAME = "root-approval"
SCHEMA_RELATIVE_PATH = Path("spec/admission/schemas/root-approval.schema.json")
#: The file name the owner must give the document. ``ch root sign`` writes
#: ``<document>.bundle`` and the sidecar names the document; verification
#: compares that name, so the two ends must agree on it.
DOCUMENT_NAME = "root-approval.json"
#: The PR number the approved head belongs to, as a file beside the pair. The
#: document schema cannot grow a ``pr`` field (every C0 path is classified from
#: the base tree), so the binding lives where the artifact is: written by the
#: upload run, compared by the verdict run against the PR it is verifying. A
#: pair signed for PR A and offered to PR B is refused, not silently accepted.
PR_BINDING_NAME = "pr.json"
APPROVAL_SCHEMA = "change-harness/root-approval/v0.1"
MAX_TTL = timedelta(hours=72)

#: The base-tree policy, as loaded by :func:`load_policy`. Classification and
#: digests must both use it, so the verifier and the gate cannot disagree about
#: what "the C0 list" is.
PolicyRecord = Mapping[str, Any]
#: ``(path) -> One of the five risk labels``. The gate injects
#: ``change_harness.policy.classify`` bound to the base-tree policy.
ClassifyFn = Callable[[str], str]
#: ``(payload_bytes, signature_b64) -> bool``. In practice
#: ``root_sign.cosign_verifier(...)``.
CosignVerifier = Callable[[bytes, str], bool]

#: Identity of the verification target: the four immutable facts a permit also
#: carries. The approval must match all four exactly.
TARGET_FIELDS = ("repo", "base_sha", "head_sha", "result_tree_sha")


class RootApprovalError(ValueError):
    """The approval cannot be evaluated at all (bad input, not a bad approval)."""


def load_schema(path: Path) -> dict[str, Any]:
    """Load the pinned approval schema. Fails closed when it is unusable."""

    try:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise RootApprovalError(f"root-approval schema is unreadable: {exc}") from exc
    if not isinstance(document, dict) or document.get("type") != "object":
        raise RootApprovalError("root-approval schema is not a JSON object schema")
    return document


def load_policy_from_tree(
    base_tree: Path, *, builtin_dir: Path | None = None
) -> dict[str, Any]:
    """Load ``policies/change-harness.policy.json`` from the base tree."""

    policy_path = Path(base_tree) / "policies" / "change-harness.policy.json"
    if not policy_path.is_file():
        raise RootApprovalError(f"base-tree policy is missing: {policy_path}")
    try:
        return load_policy(policy_path, builtin_dir=builtin_dir)
    except (PolicyError, OSError, ValueError) as exc:
        raise RootApprovalError(f"base-tree policy is unreadable: {exc}") from exc


def load_policy_from_path(
    policy_path: Path, *, builtin_dir: Path | None = None
) -> dict[str, Any]:
    """Load an arbitrary effective policy file (including a consumer overlay).

    The lightweight layout keeps its real classifier in an overlay that extends
    the base policy; this lets the verifier use that exact policy instead of a
    base-tree file the consumer tree does not carry.
    """

    if not Path(policy_path).is_file():
        raise RootApprovalError(f"root-approval policy is missing: {policy_path}")
    try:
        return load_policy(policy_path, builtin_dir=builtin_dir)
    except (PolicyError, OSError, ValueError) as exc:
        raise RootApprovalError(f"root-approval policy is unreadable: {exc}") from exc


def default_classifier(policy: PolicyRecord) -> ClassifyFn:
    """Bind ``policy.classify`` to one policy, for the C0 digest."""

    from .. import policy as policy_module

    def classify(path: str) -> str:
        return policy_module.classify([path], dict(policy))["risk"]

    return classify


def c0_paths_digest(
    policy: PolicyRecord,
    classify: ClassifyFn,
    paths: list[str] | None = None,
) -> str:
    """``digest`` of the base tree's C0 path set.

    A rename in git only reports the new path. A change that moves a C0 file out
    of a C0 pattern would then leave the old path out of the set while the new
    path is not C0, and the digest would shrink without any C0 path being
    touched. ``paths`` therefore carries the ``--no-renames`` name set (both
    sides of every rename), so the C0 set is always evaluated over the same
    universe the gate saw. Classification is still the base-tree policy's, so a
    change cannot add C0 entries by naming them.
    """

    universe = [] if paths is None else list(paths)
    c0 = sorted({path for path in universe if classify(path) == "C0"})
    return digest({"c0": c0})


def approval_payload_digest(document: Mapping[str, Any]) -> str:
    """Canonical digest of the signed root-approval payload."""

    return "sha256:" + hashlib.sha256(approval_signing_bytes(document)).hexdigest()


def policy_digest(policy: PolicyRecord) -> str:
    # The gate already trust-shares this digest through the permit's
    # ``policy_digest``; recomputing it here means the approval binds the same
    # value rather than a second opinion.
    return digest(dict(policy))


def approval_signing_bytes(document: Mapping[str, Any]) -> bytes:
    """The exact bytes the root signature covers and the verifier re-checks.

    The signature cannot cover the ``signature`` field itself: doing so asks
    for a fixed point in which the signed bytes contain the signature they are
    supposed to produce, and no such fixed point exists for a real signature.
    The signed payload is therefore the document with ``signature`` removed,
    re-serialised in the canonical compact form. Build and verify must call
    this one function so the two ends can never drift.
    """

    body = {key: value for key, value in document.items() if key != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def bind_approval_payload(data: bytes) -> bytes:
    """Map a root-approval file's raw bytes to the payload that gets signed."""

    try:
        document = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RootApprovalError(f"root approval is not valid JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise RootApprovalError("root approval must be a JSON object")
    return approval_signing_bytes(document)


def parse_time(value: object, name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise RootApprovalError(f"{name} is not a timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RootApprovalError(f"{name} is not a timestamp: {value!r}") from exc
    if parsed.tzinfo is None:
        raise RootApprovalError(f"{name} has no timezone: {value!r}")
    return parsed.astimezone(UTC)


def _schema_errors(document: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    """Validate ``document`` against the pinned schema without ``jsonschema``.

    ``jsonschema`` is deliberately not a dependency (the gate must install with
    no third-party packages), and it is not installed on the shared box either.
    The schema file is pinned by digest in ``gates.lock`` and enforced by
    ``check_trust_policy.py``, so this function reads that file -- but the
    reader is a strict subset validator, not a general JSON-Schema engine, and
    it refuses any construct it does not implement instead of skipping it. A
    schema that grows a keyword this reader does not know fails closed.
    """

    supported = {"$schema", "$id", "title", "type", "additionalProperties", "required", "properties"}
    unknown = set(schema) - supported
    if unknown:
        raise RootApprovalError(
            "root-approval schema uses unsupported keywords: "
            + ", ".join(sorted(unknown))
        )
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        raise RootApprovalError("root-approval schema has no properties object")
    required = schema.get("required")
    if not isinstance(required, list) or not all(isinstance(name, str) for name in required):
        raise RootApprovalError("root-approval schema has no required list")

    errors: list[str] = []
    for name in required:
        if name not in document:
            errors.append(f"root-approval field {name} is missing")
    if schema.get("additionalProperties") is False:
        extra = sorted(set(document) - set(properties))
        for name in extra:
            errors.append(f"root-approval field {name} is not allowed")
    for name, value in document.items():
        rule = properties.get(name)
        if not isinstance(rule, dict):
            continue
        errors.extend(
            f"root-approval field {name} {reason}"
            for reason in _value_errors(value, rule, name)
        )
    return errors


def _value_errors(value: object, rule: dict[str, Any], name: str) -> list[str]:
    supported = {"type", "const", "pattern", "minimum", "minLength", "format", "additionalProperties", "required", "properties"}
    unknown = set(rule) - supported
    if unknown:
        raise RootApprovalError(
            f"root-approval schema field {name} uses unsupported keywords: "
            + ", ".join(sorted(unknown))
        )

    reasons: list[str] = []
    expected_type = rule.get("type")
    if expected_type == "string":
        if not isinstance(value, str):
            return ["is not a string"]
        minimum = rule.get("minLength")
        if isinstance(minimum, int) and len(value) < minimum:
            reasons.append(f"is shorter than {minimum} characters")
        pattern = rule.get("pattern")
        if isinstance(pattern, str):
            if re.fullmatch(pattern, value) is None:
                reasons.append(f"does not match {pattern}")
        fmt = rule.get("format")
        if fmt == "date-time":
            try:
                parse_time(value, name)
            except RootApprovalError as exc:
                reasons.append(f"is not a date-time ({exc})")
        elif fmt is not None:
            raise RootApprovalError(
                f"root-approval schema field {name} uses unsupported format {fmt!r}"
            )
    elif expected_type == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return ["is not an integer"]
        minimum = rule.get("minimum")
        if isinstance(minimum, int) and value < minimum:
            reasons.append(f"is below {minimum}")
    elif expected_type == "object":
        if not isinstance(value, dict):
            return ["is not an object"]
        properties = rule.get("properties") or {}
        if not isinstance(properties, dict):
            raise RootApprovalError(
                f"root-approval schema field {name} has an invalid properties object"
            )
        required = rule.get("required") or []
        if not isinstance(required, list):
            raise RootApprovalError(
                f"root-approval schema field {name} has an invalid required list"
            )
        for key in required:
            if key not in value:
                reasons.append(f"is missing {key}")
        if rule.get("additionalProperties") is False:
            for key in sorted(set(value) - set(properties)):
                reasons.append(f"has unknown sub-field {key}")
        for key, sub_value in value.items():
            sub_rule = properties.get(key)
            if isinstance(sub_rule, dict):
                reasons.extend(
                    f"sub-field {key} {reason}"
                    for reason in _value_errors(sub_value, sub_rule, f"{name}.{key}")
                )
    elif expected_type is None:
        pass
    else:
        raise RootApprovalError(
            f"root-approval schema field {name} uses unsupported type {expected_type!r}"
        )

    const = rule.get("const")
    if "const" in rule and value != const:
        reasons.append(f"is not {const!r}")
    return reasons


def read_document(path: Path) -> dict[str, Any]:
    """Parse the approval document; refuse anything that is not a JSON object."""

    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise RootApprovalError(f"root approval is unreadable: {exc}") from exc
    try:
        document = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RootApprovalError(f"root approval is not valid JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise RootApprovalError("root approval is not a JSON object")
    return document


def document_bytes_from_object(document: dict[str, Any]) -> bytes:
    """Best-effort bytes for an in-memory document.

    A real approval is always read from a file, so the caller supplies the exact
    bytes and this function is never on the verification path: a re-serialised
    document would not match the signature unless the signer used the same
    serialisation. It exists so ``verify_documents`` can be called directly in
    tests and by embedders that sign canonical JSON.
    """

    return json.dumps(document, indent=2, sort_keys=True).encode("utf-8")


def document_bytes(path: Path) -> bytes:
    """The exact bytes the sidecar bundle's fingerprint must match."""

    try:
        return path.read_bytes()
    except OSError as exc:
        raise RootApprovalError(f"root approval is unreadable: {exc}") from exc


def envelope_errors(
    document: dict[str, Any],
    envelope: object,
) -> list[str]:
    """Check the sidecar binds the exact payload the root signature covers.

    Reuses :func:`change_harness.root.root_sign.parse_bundle`, which rejects unknown
    fields and private-key material, so a bundle is only ever the frozen
    ``change-harness/root-signature/v0.1`` shape. The fingerprint is compared
    against :func:`approval_signing_bytes`, not the whole file: the sidecar
    binds the same bytes the signature covers.
    """

    try:
        parsed = root_sign.parse_bundle(envelope)
    except root_sign.RootSignError as exc:
        return [f"root-approval signature bundle is unusable: {exc}"]
    errors: list[str] = []
    fingerprint = root_sign.document_fingerprint(approval_signing_bytes(document))
    if parsed["document"] != DOCUMENT_NAME:
        errors.append(
            f"root-approval signature bundle names {parsed['document']!r}, not "
            f"{DOCUMENT_NAME!r}"
        )
    if parsed["fingerprint"] != fingerprint:
        errors.append(
            "root-approval signature bundle does not bind the signed payload"
        )
    if parsed["key_id"] != document.get("root_key_id"):
        errors.append(
            "root-approval signature bundle key_id does not match root_key_id"
        )
    return errors


def _target_errors(document: dict[str, Any], target: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    for field in TARGET_FIELDS:
        expected = target.get(field)
        if not isinstance(expected, str) or not expected:
            raise RootApprovalError(f"target {field} is missing")
        if document.get(field) != expected:
            errors.append(f"root-approval {field} does not match the change")
    return errors


def pr_binding_errors(binding: str | int | None, expected_pr: str | int | None) -> list[str]:
    """The artifact's PR number must name the PR being verified.

    The binding is written by the upload run from ``inputs.pr`` and travels with
    the pair, so it is the one thing that records *which* pull request the
    approval was offered for. Two rules, both fail-closed:

    * either side missing is a refusal -- a pair with no binding cannot be
      attributed to a PR, and a verdict with no PR cannot be bound;
    * a mismatch is a refusal -- that is exactly "the approval for PR A was
      handed to PR B".

    ``None`` on the caller side means the caller is not a PR-scoped consumer
    (``ch verify`` run by hand against a permit); then nothing is compared, and
    :func:`approval_errors` still binds ``repo``/``base_sha``/``head_sha``/
    ``result_tree_sha``. Those three commit ids are what the artifact's PR
    actually contains, so a pair signed for another PR still fails on them.
    """

    if expected_pr is None:
        return []
    if binding is None or binding == "":
        return ["root-approval artifact carries no PR number"]
    try:
        bound = int(str(binding).strip())
        wanted = int(str(expected_pr).strip())
    except (TypeError, ValueError):
        return [
            f"root-approval artifact PR binding is not a number: {binding!r}"
        ]
    if bound != wanted:
        return [
            f"root-approval artifact is bound to PR #{bound}, "
            f"not the PR being verified (#{wanted})"
        ]
    return []


def _timestamp_errors(
    document: dict[str, Any], now: datetime
) -> list[str]:
    try:
        approved = parse_time(document.get("approved_at"), "approved_at")
        expires = parse_time(document.get("expires_at"), "expires_at")
    except RootApprovalError as exc:
        return [f"root-approval {exc}"]
    errors: list[str] = []
    if approved > expires:
        errors.append("root-approval expires_at is not after approved_at")
        return errors
    if expires - approved > MAX_TTL:
        errors.append("root-approval TTL exceeds 72 hours")
    if now < approved:
        errors.append("root-approval is not valid yet")
    if now >= expires:
        errors.append("root-approval is expired")
    return errors


def approval_errors(
    document: dict[str, Any],
    *,
    target: Mapping[str, Any],
    base_policy: PolicyRecord,
    classify: ClassifyFn,
    schema: dict[str, Any],
    epoch: int,
    root_key_id: str,
    envelope: object,
    verifier: CosignVerifier | None,
    now: datetime,
    changed_paths: list[str] | None = None,
    artifact_pr: str | int | None = None,
    expected_pr: str | int | None = None,
    revoked_key_ids: Any = (),
) -> list[str]:
    """Every reason this approval does not authorize ``target``.

    An empty list is the only "approved" answer. Ordering is fixed so a red PR
    reads top-down: shape, then bindings, then digests, then trust, then time.
    """

    errors = _schema_errors(document, schema)
    # A shape failure can leave a field missing, so the remaining checks would
    # only repeat themselves. Report the shape and stop.
    if errors:
        return errors

    errors.extend(_target_errors(document, target))
    errors.extend(pr_binding_errors(artifact_pr, expected_pr))

    expected_policy = policy_digest(base_policy)
    if document.get("policy_digest") != expected_policy:
        errors.append("root-approval policy_digest does not match the base policy")
    expected_c0 = c0_paths_digest(base_policy, classify, changed_paths)
    if document.get("c0_paths_digest") != expected_c0:
        errors.append(
            "root-approval c0_paths_digest does not match the base-tree C0 set"
        )

    if document.get("root_key_id") != root_key_id:
        errors.append("root-approval root_key_id is not the trusted root key")
    if document.get("root_key_id") in set(revoked_key_ids):
        errors.append("root-approval root_key_id is revoked")
    if document.get("epoch") != epoch:
        errors.append("root-approval epoch does not match the live revocation epoch")

    envelope_problems = envelope_errors(document, envelope)
    errors.extend(envelope_problems)

    signature = document.get("signature")
    if isinstance(signature, dict):
        # ``alg`` is an assertion by the signer, not a dispatch key (ADR 0013).
        # It is only rejected when it claims private material.
        alg = signature.get("alg")
        if not isinstance(alg, str) or not alg.strip():
            errors.append("root-approval signature alg is empty")
        elif "PRIVATE" in alg.upper() or "BEGIN " in alg.upper():
            errors.append("root-approval signature alg names private key material")

    # The cryptographic signature lives only in the sidecar; the document's
    # ``signature.sig`` is never a verification input (it cannot sign itself).
    # Parse it once here; an unparseable bundle is already reported above.
    sidecar_signature = None
    try:
        sidecar_signature = root_sign.parse_bundle(envelope)["signature"]
    except root_sign.RootSignError:
        pass
    signed_payload = approval_signing_bytes(document)
    if verifier is None:
        errors.append(
            "root-approval signature cannot be checked: no trusted root key available"
        )
    elif not envelope_problems and isinstance(sidecar_signature, str):
        try:
            accepted = verifier(signed_payload, sidecar_signature) is True
        except Exception as exc:  # noqa: BLE001 - injected port; never mask as ok
            errors.append(f"root-approval signature check failed: {exc}")
        else:
            if not accepted:
                errors.append("root-approval signature did not verify")

    errors.extend(_timestamp_errors(document, now))
    return errors


def inspect(
    *,
    document_path: Path | None,
    bundle_path: Path | None,
    target: Mapping[str, Any],
    base_tree: Path,
    epoch: int,
    root_key_id: str,
    public_key: Path | None,
    public_key_digest: str | None,
    now: datetime | None = None,
    cosign: str = "cosign",
    changed_paths: list[str] | None = None,
    policy_path: Path | None = None,
    schema_path: Path | None = None,
    classify: ClassifyFn | None = None,
    expected_pr: str | int | None = None,
) -> list[str]:
    """Filesystem-level entry point used by ``ch verify`` / ``ch consume``.

    Every "cannot evaluate" condition is returned as an error string, never
    raised, because the caller has only one way to express "C0 not approved".
    """

    errors: list[str] = []
    if document_path is None:
        return ["root-approval document was not supplied"]
    if bundle_path is None:
        return ["root-approval signature bundle was not supplied"]

    try:
        document = read_document(document_path)
    except RootApprovalError as exc:
        return [str(exc)]
    try:
        envelope = json.loads(bundle_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [f"root-approval signature bundle is unreadable: {exc}"]
    # The PR number the pair travelled with, written beside it by the upload run.
    # Missing is passed through as "no binding" and only matters when the caller
    # knows which PR it is verifying (``expected_pr``); see
    # :func:`pr_binding_errors`.
    artifact_pr = read_pr_binding(document_path.parent / PR_BINDING_NAME)

    policy_path = policy_path or (Path(base_tree) / "policies" / "change-harness.policy.json")
    schema_file = schema_path or (Path(base_tree) / SCHEMA_RELATIVE_PATH)
    try:
        base_policy = load_policy(policy_path)
        schema = load_schema(schema_file)
    except RootApprovalError as exc:
        return [str(exc)]

    verifier: CosignVerifier | None = None
    if public_key is None:
        errors.append(
            "root-approval signature cannot be checked: no trusted root key path"
        )
    elif not public_key.is_file():
        errors.append(
            f"root-approval signature cannot be checked: {public_key} is missing"
        )
    elif not public_key_digest:
        errors.append(
            "root-approval signature cannot be checked: no trusted key digest"
        )
    else:
        actual = "sha256:" + hashlib.sha256(public_key.read_bytes()).hexdigest()
        if actual != public_key_digest:
            errors.append(
                "root-approval public key does not match the pinned gates.lock digest"
            )
        elif not (shutil.which(cosign) is not None or Path(cosign).exists()):
            # Two different reasons collapse into "unavailable", and a reader must
            # be able to tell them apart: trust cannot be built (a trust-anchor
            # problem) versus this machine has no cosign (a tool problem). Name
            # the tool and the remedy; the verdict stays fail-closed.
            errors.append(
                f"root-approval signature cannot be checked: cosign is not on "
                f"PATH (`{cosign}` was not found); install cosign or pass "
                f"--cosign <path> and re-run"
            )
        else:
            verifier = root_sign.cosign_verifier(cosign, public_key)

    errors.extend(
        approval_errors(
            document,
            target=target,
            base_policy=base_policy,
            classify=classify or default_classifier(base_policy),
            schema=schema,
            epoch=epoch,
            root_key_id=root_key_id,
            envelope=envelope,
            verifier=verifier,
            now=now or datetime.now(UTC),
            changed_paths=changed_paths,
            artifact_pr=artifact_pr,
            expected_pr=expected_pr,
        )
    )
    return errors


def read_pr_binding(path: Path) -> str | int | None:
    """The ``pr`` value in a binding file, or ``None`` when there is none.

    A JSON integer comes back as an ``int`` and a bare number as text comes
    back as ``str``; :func:`pr_binding_errors` accepts both and normalises.

    A malformed file returns its raw text so :func:`pr_binding_errors` reports
    "not a number" instead of "no PR number": the two are different and a reader
    should be able to tell them apart.
    """

    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    try:
        parsed = json.loads(text)
    except ValueError:
        return text.strip() or None
    if isinstance(parsed, dict):
        value = parsed.get("pr")
        if isinstance(value, (int, str)):
            return value
        return text.strip() or None
    if isinstance(parsed, (int, str)):
        return parsed
    return text.strip() or None
