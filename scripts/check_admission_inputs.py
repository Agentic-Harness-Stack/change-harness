"""Build the R1 admission-input verdict from a signed registry and attestations.

The inputs are produced outside CI: a root-signed seat registry, and one signed
attestation per reviewing seat. This tool verifies the registry signature and
every attestation signature, runs registry-bound quorum, and prints a
deterministic JSON verdict for ``trusted_evidence`` to consume.

It is not merge authority. A missing signature, an unregistered seat, a stale
attestation, or a shortfall is a failure, never a pass with a warning.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness import registry as _registry  # noqa: E402
from change_harness import review_policy as _review_policy  # noqa: E402
from change_harness.attestation import (  # noqa: E402
    Attestation,
    QuorumPolicy,
    verify_quorum,
)
from change_harness.dsse import PAYLOAD_TYPE as DSSE_PAYLOAD_TYPE  # noqa: E402
from change_harness.dsse import pae  # noqa: E402
from change_harness.keyless import KeylessVerifier  # noqa: E402

SCHEMA = "change-harness/admission-inputs/v0.1"
ATTESTATION_SCHEMA = "change-harness/attestation/v0.1"
DEFAULT_OIDC_ISSUER = "https://token.actions.githubusercontent.com"

PAYLOAD_FIELDS = (
    "attestation_id",
    "change_id",
    "repo",
    "base_sha",
    "head_sha",
    "seat",
    "principal",
    "vendor",
    "model_family",
    "framework",
    "context",
    "verdict",
    "issued_at",
    "expires_at",
    "tree_sha",
    "policy_digest",
    "evidence_bundle_digest",
    "grant_id",
)

SignatureVerifier = Callable[[bytes, str], bool]


class InputError(RuntimeError):
    """Raised when the admission inputs cannot be read or verified."""


def canonical_attestation_bytes(attestation: Attestation) -> bytes:
    record = {name: getattr(attestation, name) for name in PAYLOAD_FIELDS}
    return json.dumps(
        record,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def attestation_set_digest(attestations: Iterable[Attestation]) -> str:
    hasher = hashlib.sha256()
    for item in sorted(attestations, key=lambda attestation: attestation.attestation_id):
        hasher.update(canonical_attestation_bytes(item))
        hasher.update(b"\0")
    return "sha256:" + hasher.hexdigest()


def signed_attestation_bytes(attestation: Attestation) -> bytes:
    """The exact bytes an agent signs: DSSE PAE over the canonical payload."""

    return pae(DSSE_PAYLOAD_TYPE, canonical_attestation_bytes(attestation))


def _envelope_signature(raw: dict, index: int) -> dict[str, str]:
    signatures = raw.get("signatures")
    if not isinstance(signatures, list) or len(signatures) != 1:
        raise InputError(f"attestation {index} envelope must carry exactly one signature")
    signature = signatures[0]
    if not isinstance(signature, dict):
        raise InputError(f"attestation {index} envelope signature must be an object")
    sig = signature.get("sig")
    if not isinstance(sig, str) or not sig:
        raise InputError(f"attestation {index} envelope signature is empty")
    keyid = signature.get("keyid")
    return {"sig": sig, "keyid": keyid if isinstance(keyid, str) else ""}


def _attestation_document(raw: dict, index: int) -> dict:
    if "payloadType" in raw or "payload" in raw:
        if raw.get("payloadType") != DSSE_PAYLOAD_TYPE:
            raise InputError(f"attestation {index} envelope payloadType is not supported")
        payload = raw.get("payload")
        if not isinstance(payload, str):
            raise InputError(f"attestation {index} envelope payload is missing")
        try:
            decoded = base64.b64decode(payload, validate=True)
            document = json.loads(decoded)
        except ValueError as exc:
            raise InputError(f"attestation {index} envelope payload is invalid: {exc}") from exc
        if not isinstance(document, dict):
            raise InputError(f"attestation {index} envelope payload must be an object")
        signature = _envelope_signature(raw, index)
        document = dict(document)
        document["signature"] = signature["sig"]
        if signature["keyid"]:
            document["key_id"] = signature["keyid"]
        return document
    return raw


def load_attestations(path: Path | str) -> tuple[Attestation, ...]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise InputError(f"cannot read attestations: {path}") from exc
    except json.JSONDecodeError as exc:
        raise InputError(f"attestations are not valid JSON: {path}") from exc
    if isinstance(data, dict) and "payloadType" in data:
        data = [data]
    elif isinstance(data, dict):
        data = data.get("attestations")
    if not isinstance(data, list) or not data:
        raise InputError("attestations must be a non-empty JSON array")
    items = []
    for index, raw in enumerate(data):
        if not isinstance(raw, dict):
            raise InputError(f"attestation {index} must be a JSON object")
        try:
            document = _attestation_document(raw, index)
        except (TypeError, ValueError) as exc:
            raise InputError(f"attestation {index} is invalid: {exc}") from exc
        schema = document.get("schema")
        if schema is not None and schema != ATTESTATION_SCHEMA:
            raise InputError(
                f"attestation {index} schema must be {ATTESTATION_SCHEMA}"
            )
        if "schema" in document:
            document = {key: value for key, value in document.items() if key != "schema"}
        try:
            items.append(Attestation(**document))
        except TypeError as exc:
            raise InputError(f"attestation {index} has unexpected fields: {exc}") from exc
        except ValueError as exc:
            raise InputError(f"attestation {index} is invalid: {exc}") from exc
    return tuple(items)


def quorum_policy(required_seats: int) -> QuorumPolicy:
    return QuorumPolicy(
        required_seats=required_seats,
        require_distinct_vendor=True,
        require_distinct_model_family=True,
        require_distinct_framework=True,
        require_distinct_context=True,
    )


def cosign_verifier(cosign: str, public_key: Path | str) -> SignatureVerifier:
    """Return a base64-signature verifier that shells out to cosign."""

    def verify(payload: bytes, signature: str) -> bool:
        try:
            raw = base64.b64decode(signature, validate=True)
        except ValueError:
            return False
        if not raw:
            return False
        with tempfile.TemporaryDirectory() as tmp:
            payload_path = Path(tmp) / "payload"
            signature_path = Path(tmp) / "signature"
            payload_path.write_bytes(payload)
            signature_path.write_bytes(raw)
            result = subprocess.run(
                [
                    cosign,
                    "verify-blob",
                    "--key",
                    str(public_key),
                    "--signature",
                    str(signature_path),
                    "--insecure-ignore-tlog=true",
                    str(payload_path),
                ],
                capture_output=True,
                check=False,
            )
        return result.returncode == 0

    return verify


def attestation_verifier(verify_raw: SignatureVerifier) -> Callable[[Attestation], bool]:
    def verify(attestation: Attestation) -> bool:
        return verify_raw(signed_attestation_bytes(attestation), attestation.signature)

    return verify


def load_keyring(directory: Path | str) -> dict[str, Path]:
    """Map each ``.pub`` file's key id (sha256 of its bytes) to its path."""

    root = Path(directory)
    if not root.is_dir():
        raise InputError(f"agent keys directory does not exist: {root}")
    keyring: dict[str, Path] = {}
    for path in sorted(root.glob("*.pub")):
        data = path.read_bytes()
        if b"PRIVATE KEY" in data:
            raise InputError(f"private key material found in {path.name}")
        keyring[hashlib.sha256(data).hexdigest()] = path
    if not keyring:
        raise InputError(f"no .pub keys found in {root}")
    return keyring


def per_seat_attestation_verifier(
    registry: object,
    keyring: dict[str, Path],
    verifier_for_key: Callable[[Path], SignatureVerifier],
    *,
    cosign: str = "cosign",
    oidc_issuer: str = DEFAULT_OIDC_ISSUER,
    trusted_root: Path | str | None = None,
) -> Callable[[Attestation], bool]:
    """Verify each attestation with the trust material bound to its seat.

    A seat whose binding carries an ``identity`` is verified with
    :class:`change_harness.keyless.KeylessVerifier` against the certificate
    SAN; a seat bound to a ``key_id`` is verified with that seat's local public
    key. A seat that has neither, or a key id without a matching public key, is
    rejected. There is no fallback to a shared key.
    """

    key_ids = getattr(registry, "key_ids", {})
    identities = getattr(registry, "identities", {})

    def verify(attestation: Attestation) -> bool:
        identity = identities.get((attestation.seat, attestation.principal))
        if identity is not None:
            return KeylessVerifier(
                identity,
                oidc_issuer=oidc_issuer,
                cosign=cosign,
                trusted_root=trusted_root,
            ).verify(attestation)
        key_id = key_ids.get((attestation.seat, attestation.principal))
        path = keyring.get(key_id) if key_id else None
        if path is None:
            return False
        return verifier_for_key(path)(
            signed_attestation_bytes(attestation),
            attestation.signature,
        )

    return verify


def registry_metadata(path: Path | str, registry: object) -> dict[str, object]:
    document = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return {
        "digest": _registry.registry_digest(document),
        "version": getattr(registry, "version", None),
        "epoch": getattr(registry, "epoch", None),
        "signature_key_id": getattr(registry, "signature_key_id", None),
        "signature_verified": bool(getattr(registry, "signature_verified", False)),
    }


def evaluate(
    *,
    registry_path: Path | str,
    attestations_path: Path | str,
    repo: str,
    change_id: str,
    base_sha: str,
    head_sha: str,
    required_seats: int | None,
    registry_verifier: SignatureVerifier,
    attestation_signature_verifier: Callable[[Attestation], bool] | None = None,
    keyring: dict[str, Path] | None = None,
    verifier_for_key: Callable[[Path], SignatureVerifier] | None = None,
    cosign: str = "cosign",
    oidc_issuer: str = DEFAULT_OIDC_ISSUER,
    trusted_root: Path | str | None = None,
    now: datetime | None = None,
    review_policy: _review_policy.ReviewPolicy | Mapping[str, object] | None = None,
    risk: str | None = None,
) -> dict[str, object]:
    if review_policy is None and required_seats is None:
        raise InputError(
            "--required-seats is required unless --review-policy supplies the quorum"
        )
    registry = _registry.load_seat_registry(
        registry_path,
        registry_verifier,
        require_signature=True,
    )
    if keyring is not None:
        if verifier_for_key is None:
            raise InputError("per-seat key verification needs a key verifier factory")
        signature_verifier = per_seat_attestation_verifier(
            registry,
            keyring,
            verifier_for_key,
            cosign=cosign,
            oidc_issuer=oidc_issuer,
            trusted_root=trusted_root,
        )
        keys_mode = "per-agent"
    else:
        if attestation_signature_verifier is None:
            raise InputError("an attestation signature verifier or keyring is required")
        signature_verifier = attestation_signature_verifier
        keys_mode = "single"
    attestations = load_attestations(attestations_path)
    policy_object = None
    rule_metadata = None
    if review_policy is not None:
        if isinstance(review_policy, Mapping):
            policy_object = _review_policy.parse_policy(review_policy)
        elif isinstance(review_policy, _review_policy.ReviewPolicy):
            policy_object = review_policy
        else:
            raise InputError("review_policy must be a ReviewPolicy or mapping")
        if not risk:
            raise InputError("risk is required with a review policy")
        rule = policy_object.rule_for(risk)
        attestations = policy_object.filter_attestations(attestations)
        required_seats = rule.required
        quorum = rule.quorum_policy()
        rule_metadata = {
            "risk": rule.risk,
            "required": rule.required,
            "of": rule.of,
            "waivers": list(rule.waivers),
            "root_required": rule.root_required,
        }
    else:
        if required_seats is None:
            raise InputError("required_seats is required")
        quorum = quorum_policy(required_seats)
    result = verify_quorum(
        attestations,
        quorum,
        change_id=change_id,
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        signature_verifier=signature_verifier,
        now=now or datetime.now(UTC),
        registry=registry,
        require_registry=True,
    )
    return {
        "schema": SCHEMA,
        "subject": {
            "repo": repo,
            "change_id": change_id,
            "base_sha": base_sha,
            "head_sha": head_sha,
        },
        "ok": result.ok,
        "required_seats": result.required_seats,
        "missing_seats": result.missing_seats,
        "authority_set_hash": result.authority_set_hash,
        "attestation_keys": keys_mode,
        "review_rule": rule_metadata,
        "accepted_principals": list(result.accepted_principals),
        "registry": registry_metadata(registry_path, registry),
        "attestation_set_digest": attestation_set_digest(attestations),
        "rejections": [
            {"attestation_id": item.attestation_id, "code": item.code, "detail": item.detail}
            for item in result.rejections
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check-admission-inputs")
    parser.add_argument("--seat-registry", required=True, type=Path)
    parser.add_argument("--attestations", required=True, type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=True, dest="change_id")
    parser.add_argument("--base", required=True, dest="base_sha")
    parser.add_argument("--head", required=True, dest="head_sha")
    parser.add_argument(
        "--required-seats",
        type=int,
        default=None,
        help="required quorum size; required unless --review-policy supplies it",
    )
    parser.add_argument("--review-policy", type=Path, default=None)
    parser.add_argument("--risk", default=None, choices=("R0", "R1", "R2", "R3", "C0"))
    parser.add_argument("--public-key", required=True, type=Path)
    parser.add_argument(
        "--agent-keys-dir",
        type=Path,
        help="directory of <agent>.pub keys; verifies each attestation with its seat's bound key",
    )
    parser.add_argument("--cosign", default="cosign")
    parser.add_argument(
        "--oidc-issuer",
        default=DEFAULT_OIDC_ISSUER,
        help="expected OIDC issuer for keyless identity bindings",
    )
    parser.add_argument(
        "--trusted-root",
        type=Path,
        help="offline Sigstore trusted_root.json for keyless verification",
    )
    parser.add_argument("--now")
    parser.add_argument(
        "--out",
        type=Path,
        help=(
            "write the verdict JSON here as well as stdout; CI consumes the "
            "file as trusted_evidence.py --admission-inputs. The exit code is "
            "unchanged (0 pass, 1 shortfall, 2 unusable input) so a failing "
            "verdict is still a rejection the author can read."
        ),
    )
    args = parser.parse_args(argv)

    verify_raw = cosign_verifier(args.cosign, args.public_key)
    try:
        keyring = load_keyring(args.agent_keys_dir) if args.agent_keys_dir else None
    except InputError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    now = (
        datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(UTC)
    )
    try:
        result = evaluate(
            registry_path=args.seat_registry,
            attestations_path=args.attestations,
            repo=args.repo,
            change_id=args.change_id,
            base_sha=args.base_sha,
            head_sha=args.head_sha,
            required_seats=args.required_seats,
            review_policy=(
                _review_policy.load_policy(args.review_policy)
                if args.review_policy is not None
                else None
            ),
            risk=args.risk,
            registry_verifier=verify_raw,
            attestation_signature_verifier=attestation_verifier(verify_raw),
            keyring=keyring,
            verifier_for_key=lambda path: cosign_verifier(args.cosign, path),
            cosign=args.cosign,
            oidc_issuer=args.oidc_issuer,
            trusted_root=args.trusted_root,
            now=now,
        )
    except (InputError, _registry.SeatRegistryError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
