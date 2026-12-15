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
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

_REPO_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_REPO_SRC) not in sys.path:
    sys.path.insert(0, str(_REPO_SRC))

from change_harness.custody import registry as _registry  # noqa: E402
from change_harness import review_policy as _review_policy  # noqa: E402
from change_harness.verification.attestation import (  # noqa: E402
    Attestation,
    QuorumPolicy,
    Rejection,
    attestation_lifetime_seconds,
    verify_quorum,
)
from change_harness.evidence.dsse import PAYLOAD_TYPE as DSSE_PAYLOAD_TYPE  # noqa: E402
from change_harness.evidence.dsse import pae  # noqa: E402
from change_harness.verification.keyless import KeylessVerifier  # noqa: E402

SCHEMA = "change-harness/admission-inputs/v0.1"
ATTESTATION_SCHEMA = "change-harness/attestation/v0.1"
DEFAULT_OIDC_ISSUER = "https://token.actions.githubusercontent.com"

REASON_AUTHOR_EXCLUDED = "AUTHOR_EXCLUDED"
REASON_TTL_EXCEEDED = "TTL_EXCEEDED"

_GITHUB_PRINCIPAL_PREFIX = "github:"

_DIGEST_PATTERN = re.compile(r"sha256:[0-9a-f]{64}")
_TREE_PATTERN = re.compile(r"[0-9a-fA-F]{40}")
_SECRET_PATTERN = re.compile(
    r"(?i)(-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"glpat-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
    r"AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}|sk-[A-Za-z0-9_-]{20,})"
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]{20,}"
    r"|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
)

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


def _require_public_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{name} must be a non-empty string")
    if value != value.strip():
        raise InputError(f"{name} must not have leading or trailing whitespace")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise InputError(f"{name} must be printable text")
    if len(value) > 256:
        raise InputError(f"{name} is too long")
    if _SECRET_PATTERN.search(value):
        raise InputError(f"{name} must not contain secret material")
    return value


def _normalize_author_principal(value: str) -> str:
    """Lowercase only the login of a ``github:`` principal; leave others exact."""

    if value.startswith(_GITHUB_PRINCIPAL_PREFIX):
        login = value[len(_GITHUB_PRINCIPAL_PREFIX) :]
        return _GITHUB_PRINCIPAL_PREFIX + login.lower()
    return value


def _author_principals(authors: Sequence[str] | None) -> tuple[str, ...]:
    if authors is None:
        return ()
    if isinstance(authors, str):
        authors = (authors,)
    normalized: set[str] = set()
    for value in authors:
        if not isinstance(value, str):
            raise InputError("--author must be a string principal")
        text = _require_public_text(value, "--author")
        if text == _GITHUB_PRINCIPAL_PREFIX:
            raise InputError("--author must name a login after 'github:'")
        normalized.add(_normalize_author_principal(text))
    return tuple(sorted(normalized))


def _matched_author(principal: str, authors: Sequence[str]) -> str | None:
    candidate = _normalize_author_principal(principal)
    for author in authors:
        if candidate == author:
            return author
    return None


def _require_digest(value: object, name: str) -> str:
    if not isinstance(value, str) or not _DIGEST_PATTERN.fullmatch(value):
        raise InputError(
            f"{name} must be 'sha256:' followed by 64 lowercase hex characters"
        )
    return value


def _require_tree(value: object) -> str:
    if not isinstance(value, str) or not _TREE_PATTERN.fullmatch(value):
        raise InputError("--tree must be a 40-character hexadecimal SHA")
    return value


def _require_positive_ttl(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InputError(f"{name} must be a positive integer")
    return value


def _positive_ttl_argument(text: str) -> int:
    try:
        value = int(text, 10)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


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
    authors: Sequence[str] | None = None,
    tree_sha: str | None = None,
    policy_digest: str | None = None,
    evidence_bundle_digest: str | None = None,
    grant_id: str | None = None,
    max_attestation_ttl_seconds: int | None = None,
) -> dict[str, object]:
    author_principals = _author_principals(authors)
    if tree_sha is not None:
        tree_sha = _require_tree(tree_sha)
    if policy_digest is not None:
        policy_digest = _require_digest(policy_digest, "--policy-digest")
    if evidence_bundle_digest is not None:
        evidence_bundle_digest = _require_digest(
            evidence_bundle_digest, "--evidence-digest"
        )
    if grant_id is not None:
        grant_id = _require_public_text(grant_id, "--grant-id")
    if max_attestation_ttl_seconds is not None:
        max_attestation_ttl_seconds = _require_positive_ttl(
            max_attestation_ttl_seconds, "--max-attestation-ttl-seconds"
        )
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
    input_attestations = attestations
    candidates: list[Attestation] = []
    author_excluded: list[str] = []
    ttl_rejected: list[str] = []
    exclusion_rejections: list[Rejection] = []
    for item in input_attestations:
        excluded = False
        matched_author = _matched_author(item.principal, author_principals)
        if matched_author is not None:
            author_excluded.append(item.attestation_id)
            exclusion_rejections.append(
                Rejection(
                    item.attestation_id,
                    REASON_AUTHOR_EXCLUDED,
                    f"principal matches author principal {matched_author}",
                )
            )
            excluded = True
        if max_attestation_ttl_seconds is not None:
            lifetime = attestation_lifetime_seconds(item)
            if lifetime > max_attestation_ttl_seconds:
                ttl_rejected.append(item.attestation_id)
                exclusion_rejections.append(
                    Rejection(
                        item.attestation_id,
                        REASON_TTL_EXCEEDED,
                        f"attestation lifetime {lifetime:g}s exceeds "
                        f"{max_attestation_ttl_seconds}s",
                    )
                )
                excluded = True
        if not excluded:
            candidates.append(item)
    author_excluded.sort()
    ttl_rejected.sort()
    exclusion_rejections.sort(key=lambda item: (item.attestation_id, item.code))
    result = verify_quorum(
        candidates,
        quorum,
        change_id=change_id,
        repo=repo,
        base_sha=base_sha,
        head_sha=head_sha,
        signature_verifier=signature_verifier,
        now=now or datetime.now(UTC),
        registry=registry,
        require_registry=True,
        tree_sha=tree_sha,
        policy_digest=policy_digest,
        evidence_bundle_digest=evidence_bundle_digest,
        grant_id=grant_id,
    )
    return {
        "schema": SCHEMA,
        "subject": {
            "repo": repo,
            "change_id": change_id,
            "base_sha": base_sha,
            "head_sha": head_sha,
            "tree_sha": tree_sha,
            "policy_digest": policy_digest,
            "evidence_bundle_digest": evidence_bundle_digest,
            "grant_id": grant_id,
        },
        "ok": result.ok,
        "decision": "PASS" if result.ok else "REJECT",
        "required_seats": result.required_seats,
        "missing_seats": result.missing_seats,
        "authority_set_hash": result.authority_set_hash,
        "attestation_keys": keys_mode,
        "review_rule": rule_metadata,
        "accepted_principals": list(result.accepted_principals),
        "author_excluded": author_excluded,
        "ttl_rejected": ttl_rejected,
        "registry": registry_metadata(registry_path, registry),
        "attestation_set_digest": attestation_set_digest(input_attestations),
        "rejections": [
            {"attestation_id": item.attestation_id, "code": item.code, "detail": item.detail}
            for item in (*exclusion_rejections, *result.rejections)
        ],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check-admission-inputs",
        description=(
            "Verify a root-signed seat registry and signed attestations, run "
            "registry-bound quorum, and print a deterministic admission-inputs "
            "verdict. Optional hardening flags fail closed."
        ),
    )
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
    parser.add_argument(
        "--author",
        dest="authors",
        action="append",
        default=None,
        metavar="PRINCIPAL",
        help=(
            "change author principal (repeatable); attestations whose principal "
            "matches any supplied principal never count toward quorum and are "
            "reported in author_excluded. The login of a github:<login> "
            "principal matches case-insensitively; every other principal "
            "matches exactly"
        ),
    )
    parser.add_argument(
        "--tree",
        dest="tree_sha",
        default=None,
        help="require every counted attestation to bind this 40-hex tree SHA",
    )
    parser.add_argument(
        "--policy-digest",
        dest="policy_digest",
        default=None,
        help="require every counted attestation to bind this sha256: policy digest",
    )
    parser.add_argument(
        "--evidence-digest",
        dest="evidence_bundle_digest",
        default=None,
        help="require every counted attestation to bind this sha256: evidence digest",
    )
    parser.add_argument(
        "--grant-id",
        dest="grant_id",
        default=None,
        help="require every counted attestation to bind this grant id",
    )
    parser.add_argument(
        "--max-attestation-ttl-seconds",
        dest="max_attestation_ttl_seconds",
        type=_positive_ttl_argument,
        default=None,
        help=(
            "reject attestations whose issued_at to expires_at lifetime exceeds "
            "this many seconds; rejected ids are reported in ttl_rejected"
        ),
    )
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
            authors=args.authors,
            tree_sha=args.tree_sha,
            policy_digest=args.policy_digest,
            evidence_bundle_digest=args.evidence_bundle_digest,
            grant_id=args.grant_id,
            max_attestation_ttl_seconds=args.max_attestation_ttl_seconds,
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
