#!/usr/bin/env python3
"""Main-controlled attestation signer for gh-aw reviewer claims.

This module is a reference helper for the main-controlled ``gh-aw-attest``
workflow. It validates an untrusted reviewer artifact, compares its subject
claim with trusted run/subject/lock inputs, derives the authoritative subject
and findings digest, and signs a deterministic DSSE attestation.

Safety properties
-----------------
* The reviewer artifact is treated as an untrusted claim. Extra fields,
  duplicate JSON keys, wrong schema values, and merge-authority fields are
  rejected.
* The subject is supplied by the trusted caller (workflow_run/API/git), and the
  claim's ``subject_claim`` is used only for mismatch detection.
* Signing uses an explicitly named *test* key path or environment variable.
  Production key names, PEM/cosign key material, and keys under ``root/`` are
  rejected. The helper never uses the network.
* The helper has no merge, pull-request write, or approval capability.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SRC = _REPO_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from change_harness.evidence.dsse import (  # noqa: E402
    create_envelope,
    envelope_digest,
    envelope_statement,
)

SCHEMA = "change-harness/gh-aw-reviewer-output/v1"
ATTESTATION_SCHEMA = "change-harness/gh-aw-attestation/v1"
TEST_KEY_ENV = "CHANGE_HARNESS_TEST_SIGNING_KEY"
TEST_ENV_PREFIX = "CHANGE_HARNESS_TEST_"
PRODUCTION_KEY_ENVS = (
    "CHANGE_HARNESS_ATTEST_KEY",
    "CHANGE_HARNESS_APP_KEY",
    "CHANGE_HARNESS_APP_PRIVATE_KEY",
    "CHANGE_HARNESS_EVIDENCE_KEY",
    "CHANGE_HARNESS_EVIDENCE_PASSWORD",
    "CHANGE_HARNESS_PERMIT_KEY",
    "CHANGE_HARNESS_PERMIT_PASSWORD",
    "REVIEWER_KEY",
)
RECOMMENDATIONS = frozenset({"NO_FINDINGS", "REQUEST_CHANGES", "NOOP"})
SEVERITIES = frozenset({"error", "warning", "info"})
MODEL_PROVENANCE = frozenset(
    {
        "provider_signed",
        "gateway_signed",
        "framework_signed",
        "self_reported",
        "unknown",
    }
)
DETECTION_DISPOSITIONS = frozenset({"clean", "warned", "blocked", "unknown"})
MAX_FINDINGS = 500
MAX_MESSAGE = 4000

_SHA = re.compile(r"[0-9a-f]{40}")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")

CLAIM_FIELDS = frozenset(
    {"schema", "recommendation", "findings", "subject_claim", "authorizes_merge"}
)
CLAIM_REQUIRED = frozenset(
    {"schema", "recommendation", "findings", "authorizes_merge"}
)
SUBJECT_FIELDS = frozenset(
    {"repo", "pr_number", "base_sha", "head_sha", "tree_sha"}
)
FINDING_FIELDS = frozenset(
    {"severity", "file", "line", "rule_id", "message", "fingerprint"}
)
FINDING_REQUIRED = frozenset({"severity", "file", "line", "message"})


class AttestationError(ValueError):
    """The claim, trusted inputs, signer, or output path is invalid or unsafe."""


@dataclass(frozen=True)
class Signature:
    """One base64-encoded signature and the key identifier verifiers must trust."""

    signature: str
    key_id: str

    def __post_init__(self) -> None:
        for name in ("signature", "key_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise AttestationError(f"{name} must be a non-empty string")


Signer = Callable[[bytes], Signature]


def _no_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise AttestationError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def canonical_json(value: Any) -> bytes:
    """Return the canonical bytes used for digests, payloads, and signatures."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AttestationError(f"{name} must be a non-empty string")
    return value


def _string(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise AttestationError(f"{name} must be a string")
    return value


def _sha(value: object, name: str) -> str:
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise AttestationError(f"{name} must be a 40-character lowercase hexadecimal SHA")
    return value


def _digest(value: object, name: str) -> str:
    if not isinstance(value, str) or not _DIGEST.fullmatch(value):
        raise AttestationError(
            f"{name} must be 'sha256:' followed by 64 lowercase hex characters"
        )
    return value


def _int(value: object, name: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise AttestationError(f"{name} must be an integer >= {minimum}")
    return value


def _parse_utc(value: str, name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise AttestationError(f"{name} must be a non-empty ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AttestationError(f"{name} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise AttestationError(f"{name} must include a timezone offset")
    return parsed.astimezone(UTC)


def _validate_times(issued_at: str, expires_at: str) -> None:
    issued = _parse_utc(issued_at, "issued_at")
    expires = _parse_utc(expires_at, "expires_at")
    if expires <= issued:
        raise AttestationError("expires_at must be later than issued_at")


def _decode_signature(value: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except ValueError as exc:
        raise AttestationError("signature must be base64") from exc
    if not raw:
        raise AttestationError("signature must not be empty")
    return raw


def _validate_finding(finding: object, index: int) -> None:
    if not isinstance(finding, dict):
        raise AttestationError(f"findings[{index}] must be an object")
    extra = sorted(set(finding) - FINDING_FIELDS)
    if extra:
        raise AttestationError(
            f"findings[{index}] has forbidden fields: " + ", ".join(extra)
        )
    missing = sorted(FINDING_REQUIRED - set(finding))
    if missing:
        raise AttestationError(
            f"findings[{index}] is missing fields: " + ", ".join(missing)
        )
    severity = finding["severity"]
    if not isinstance(severity, str) or severity not in SEVERITIES:
        raise AttestationError(f"findings[{index}].severity is not supported")
    _text(finding["file"], f"findings[{index}].file")
    _int(finding["line"], f"findings[{index}].line", 0)
    message = _text(finding["message"], f"findings[{index}].message")
    if len(message) > MAX_MESSAGE:
        raise AttestationError(
            f"findings[{index}].message must be at most {MAX_MESSAGE} characters"
        )
    for name in ("rule_id", "fingerprint"):
        if name in finding:
            _string(finding[name], f"findings[{index}].{name}")


def _validate_subject_claim(subject: object) -> None:
    if not isinstance(subject, dict):
        raise AttestationError("subject_claim must be an object")
    extra = sorted(set(subject) - SUBJECT_FIELDS)
    if extra:
        raise AttestationError(
            "subject_claim has forbidden fields: " + ", ".join(extra)
        )
    if "repo" in subject:
        _string(subject["repo"], "subject_claim.repo")
    if "pr_number" in subject:
        _int(subject["pr_number"], "subject_claim.pr_number", 1)
    for name in ("base_sha", "head_sha", "tree_sha"):
        if name in subject:
            _sha(subject[name], f"subject_claim.{name}")


def validate_claim(claim: object) -> dict[str, Any]:
    """Validate the untrusted reviewer claim and return a normalized copy."""

    if not isinstance(claim, dict):
        raise AttestationError("claim must be a JSON object")
    extra = sorted(set(claim) - CLAIM_FIELDS)
    if extra:
        raise AttestationError("claim has forbidden fields: " + ", ".join(extra))
    missing = sorted(CLAIM_REQUIRED - set(claim))
    if missing:
        raise AttestationError("claim is missing fields: " + ", ".join(missing))
    if claim["schema"] != SCHEMA:
        raise AttestationError(f"claim.schema must be {SCHEMA}")
    recommendation = claim["recommendation"]
    if not isinstance(recommendation, str) or recommendation not in RECOMMENDATIONS:
        raise AttestationError("claim.recommendation is not supported")
    if claim["authorizes_merge"] is not False:
        raise AttestationError("claim.authorizes_merge must be false")
    findings = claim["findings"]
    if not isinstance(findings, list):
        raise AttestationError("claim.findings must be a list")
    if len(findings) > MAX_FINDINGS:
        raise AttestationError(
            f"claim.findings must contain at most {MAX_FINDINGS} items"
        )
    for index, finding in enumerate(findings):
        _validate_finding(finding, index)
    normalized: dict[str, Any] = {
        "schema": SCHEMA,
        "recommendation": recommendation,
        "findings": [dict(item) for item in findings],
        "authorizes_merge": False,
    }
    if "subject_claim" in claim:
        _validate_subject_claim(claim["subject_claim"])
        normalized["subject_claim"] = dict(claim["subject_claim"])
    return normalized


def load_claim(path: Path | str) -> dict[str, Any]:
    """Load a UTF-8 JSON claim, rejecting duplicate keys, then validate it."""

    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise AttestationError(f"cannot read claim: {path}") from exc
    except UnicodeDecodeError as exc:
        raise AttestationError("claim must be UTF-8") from exc
    try:
        raw = json.loads(text, object_pairs_hook=_no_duplicate_pairs)
    except json.JSONDecodeError as exc:
        raise AttestationError(f"claim is not valid JSON: {exc.msg}") from exc
    return validate_claim(raw)


def findings_digest(findings: Sequence[Mapping[str, Any]]) -> str:
    """Return the canonical sha256 digest of the validated findings array."""

    digest = hashlib.sha256(canonical_json(list(findings))).hexdigest()
    return "sha256:" + digest


@dataclass(frozen=True)
class TrustedContext:
    """Values derived by the main-controlled signer, never by the reviewer."""

    repo: str
    change_id: str
    pr_number: int
    base_sha: str
    head_sha: str
    tree_sha: str
    run_id: int
    run_attempt: int
    workflow_ref: str
    event_name: str
    workflow_digest: str
    lock_digest: str
    policy_digest: str
    seat_registry_digest: str
    seat: str
    principal: str
    vendor: str
    model_family: str
    framework: str
    context: str
    model_claim: str
    model_provenance: str
    detection_disposition: str
    authority_set_hash: str | None = None

    def __post_init__(self) -> None:
        for name in (
            "repo",
            "change_id",
            "workflow_ref",
            "event_name",
            "seat",
            "principal",
            "vendor",
            "model_family",
            "framework",
            "context",
            "model_claim",
        ):
            _text(getattr(self, name), name)
        _int(self.pr_number, "pr_number", 1)
        _sha(self.base_sha, "base_sha")
        _sha(self.head_sha, "head_sha")
        _sha(self.tree_sha, "tree_sha")
        _int(self.run_id, "run_id", 1)
        _int(self.run_attempt, "run_attempt", 1)
        for name in (
            "workflow_digest",
            "lock_digest",
            "policy_digest",
            "seat_registry_digest",
        ):
            _digest(getattr(self, name), name)
        if self.event_name != "pull_request":
            raise AttestationError(
                "event_name must be pull_request for a main-controlled attestation"
            )
        if self.model_provenance not in MODEL_PROVENANCE:
            raise AttestationError("model_provenance is not supported")
        if self.detection_disposition not in DETECTION_DISPOSITIONS:
            raise AttestationError("detection_disposition is not supported")
        if self.authority_set_hash is not None:
            _digest(self.authority_set_hash, "authority_set_hash")


def verify_subject(claim: Mapping[str, Any], context: TrustedContext) -> None:
    """Use the claim's subject only to detect mismatches against trusted values."""

    subject = claim.get("subject_claim")
    if subject is None:
        return
    expected = {
        "repo": context.repo,
        "pr_number": context.pr_number,
        "base_sha": context.base_sha,
        "head_sha": context.head_sha,
        "tree_sha": context.tree_sha,
    }
    mismatch = sorted(
        name
        for name, value in expected.items()
        if name in subject and subject[name] != value
    )
    if mismatch:
        raise AttestationError(
            "claim subject_claim does not match the trusted subject: "
            + ", ".join(mismatch)
        )


def build_attestation(
    *,
    claim: Mapping[str, Any],
    context: TrustedContext,
    signer: Signer,
    issued_at: str,
    expires_at: str,
    nonce: str,
) -> dict[str, Any]:
    """Validate, bind, sign, and return the deterministic attestation document."""

    if not callable(signer):
        raise AttestationError("signer must be callable")
    if not isinstance(context, TrustedContext):
        raise AttestationError("context must be a TrustedContext")
    validated = validate_claim(claim)
    verify_subject(validated, context)
    _text(nonce, "nonce")
    _validate_times(issued_at, expires_at)

    findings = validated["findings"]
    statement = {
        "schema": ATTESTATION_SCHEMA,
        "repo": context.repo,
        "pr_number": context.pr_number,
        "change_id": context.change_id,
        "base_sha": context.base_sha,
        "head_sha": context.head_sha,
        "tree_sha": context.tree_sha,
        "policy_digest": context.policy_digest,
        "workflow_digest": context.workflow_digest,
        "lock_digest": context.lock_digest,
        "seat_registry_digest": context.seat_registry_digest,
        "run_id": context.run_id,
        "run_attempt": context.run_attempt,
        "workflow_ref": context.workflow_ref,
        "event_name": context.event_name,
        "seat": context.seat,
        "principal": context.principal,
        "vendor": context.vendor,
        "model_family": context.model_family,
        "framework": context.framework,
        "context": context.context,
        "model_claim": context.model_claim,
        "model_provenance": context.model_provenance,
        "recommendation": validated["recommendation"],
        "findings_digest": findings_digest(findings),
        "claim_digest": "sha256:" + hashlib.sha256(canonical_json(validated)).hexdigest(),
        "detection_disposition": context.detection_disposition,
        "issued_at": issued_at,
        "expires_at": expires_at,
        "nonce": nonce,
        "authority_set_hash": context.authority_set_hash,
        "authorizes_merge": False,
    }
    payload = canonical_json(statement)

    def dsse_signer(authentication: bytes) -> tuple[str, bytes]:
        try:
            result = signer(authentication)
        except AttestationError:
            raise
        except Exception as exc:
            raise AttestationError("signing failed") from exc
        if not isinstance(result, Signature):
            raise AttestationError("signer must return a Signature")
        return result.key_id, _decode_signature(result.signature)

    try:
        envelope = create_envelope(statement, dsse_signer)
    except AttestationError:
        raise
    except (TypeError, ValueError) as exc:
        raise AttestationError(f"could not build DSSE envelope: {exc}") from exc

    try:
        round_trip = envelope_statement(envelope)
    except ValueError as exc:
        raise AttestationError("envelope payload did not round-trip") from exc
    if round_trip != statement:
        raise AttestationError("envelope payload did not round-trip")

    signature = envelope["signatures"][0]
    return {
        "envelope": envelope,
        "compatibility": {
            "key_id": signature["keyid"],
            "signature": signature["sig"],
            "payload_digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
        },
    }


class Ed25519TestSigner:
    """Sign PAE bytes with an ephemeral Ed25519 test key.

    The constructor accepts only a raw 32-byte seed or 64-byte secret key. PEM,
    cosign key material, missing files, and keys under the repository ``root/``
    directory are rejected. Production signing belongs to the protected
    environment/KMS/HSM signer, not this helper.
    """

    def __init__(self, key: Path | str, *, key_id: str | None = None) -> None:
        self.key = Path(key)
        if key_id is not None:
            _text(key_id, "key_id")
        self._key_id = key_id
        self._signing_key: Any = None
        self._public_key_bytes: bytes | None = None

    def __repr__(self) -> str:
        return f"Ed25519TestSigner(key=<redacted>, key_id={self._key_id!r})"

    def _load(self) -> None:
        if self._signing_key is not None:
            return
        if not self.key.is_file():
            raise AttestationError("test key file not found")
        try:
            resolved = self.key.resolve()
            root_dir = (_REPO_ROOT / "root").resolve()
            if resolved == root_dir or root_dir in resolved.parents:
                raise AttestationError(
                    "refusing to read a key under root/; use an ephemeral test key"
                )
        except OSError:
            pass
        try:
            raw = self.key.read_bytes()
        except OSError as exc:
            raise AttestationError("cannot read test key file") from exc
        if b"PRIVATE KEY" in raw or raw.lstrip().startswith(b"-----BEGIN"):
            raise AttestationError(
                "refusing PEM/production key material; use a raw 32-byte test seed"
            )
        if len(raw) == 64:
            seed = raw[:32]
        elif len(raw) == 32:
            seed = raw
        else:
            raise AttestationError(
                "test key must be exactly 32 bytes (seed) or 64 bytes (secret key)"
            )
        try:
            from nacl.signing import SigningKey
        except ImportError as exc:
            raise AttestationError(
                "PyNaCl is required for the Ed25519 test signer"
            ) from exc
        signing_key = SigningKey(seed)
        self._signing_key = signing_key
        self._public_key_bytes = bytes(signing_key.verify_key)

    @property
    def key_id(self) -> str:
        self._load()
        if self._key_id is not None:
            return self._key_id
        assert self._public_key_bytes is not None
        return hashlib.sha256(self._public_key_bytes).hexdigest()

    def __call__(self, payload: bytes) -> Signature:
        if not isinstance(payload, (bytes, bytearray, memoryview)):
            raise AttestationError("payload must be bytes")
        self._load()
        try:
            signed = self._signing_key.sign(bytes(payload))
        except Exception as exc:
            raise AttestationError("Ed25519 signing failed") from exc
        return Signature(
            signature=base64.b64encode(signed.signature).decode("ascii"),
            key_id=self.key_id,
        )


def load_test_signer(
    *,
    key: Path | str | None = None,
    env_name: str = TEST_KEY_ENV,
    environ: Mapping[str, str] | None = None,
    key_id: str | None = None,
) -> Ed25519TestSigner:
    """Resolve a test-only signing key from an explicit path or a test env var."""

    if key is not None:
        return Ed25519TestSigner(key, key_id=key_id)
    if not isinstance(env_name, str) or not env_name.startswith(TEST_ENV_PREFIX):
        raise AttestationError(f"test key env must start with {TEST_ENV_PREFIX}")
    if env_name.upper() in {name.upper() for name in PRODUCTION_KEY_ENVS}:
        raise AttestationError(
            "refusing a production signing key environment variable"
        )
    env = os.environ if environ is None else environ
    value = env.get(env_name)
    if not isinstance(value, str) or not value.strip():
        raise AttestationError(
            f"{env_name} is not set; provide --test-key or a test key path"
        )
    return Ed25519TestSigner(Path(value), key_id=key_id)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gh-aw-attest",
        description=(
            "Validate an untrusted gh-aw reviewer claim and sign a deterministic "
            "main-controlled attestation with a test key. This helper never uses "
            "the network and never merges, writes a pull request, or approves."
        ),
    )
    parser.add_argument("--claim", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--test-key", type=Path)
    parser.add_argument("--test-key-env", default=TEST_KEY_ENV)
    parser.add_argument("--key-id")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--change-id", required=True)
    parser.add_argument("--pr-number", required=True, type=int)
    parser.add_argument("--base-sha", required=True, dest="base_sha")
    parser.add_argument("--head-sha", required=True, dest="head_sha")
    parser.add_argument("--tree-sha", required=True, dest="tree_sha")
    parser.add_argument("--run-id", required=True, type=int)
    parser.add_argument("--run-attempt", type=int, default=1)
    parser.add_argument("--workflow-ref", required=True)
    parser.add_argument("--event-name", default="pull_request")
    parser.add_argument("--workflow-digest", required=True)
    parser.add_argument("--lock-digest", required=True)
    parser.add_argument("--policy-digest", required=True)
    parser.add_argument("--seat-registry-digest", required=True)
    parser.add_argument("--seat", required=True)
    parser.add_argument("--principal", required=True)
    parser.add_argument("--vendor", required=True)
    parser.add_argument("--model-family", required=True)
    parser.add_argument("--framework", required=True)
    parser.add_argument("--context", required=True)
    parser.add_argument("--model-claim", required=True)
    parser.add_argument(
        "--model-provenance",
        default="unknown",
        choices=sorted(MODEL_PROVENANCE),
    )
    parser.add_argument(
        "--detection-disposition",
        default="unknown",
        choices=sorted(DETECTION_DISPOSITIONS),
    )
    parser.add_argument("--authority-set-hash")
    parser.add_argument("--issued-at", required=True)
    parser.add_argument("--expires-at", required=True)
    parser.add_argument("--nonce", required=True)
    return parser


def _context_from_args(args: argparse.Namespace) -> TrustedContext:
    return TrustedContext(
        repo=args.repo,
        change_id=args.change_id,
        pr_number=args.pr_number,
        base_sha=args.base_sha,
        head_sha=args.head_sha,
        tree_sha=args.tree_sha,
        run_id=args.run_id,
        run_attempt=args.run_attempt,
        workflow_ref=args.workflow_ref,
        event_name=args.event_name,
        workflow_digest=args.workflow_digest,
        lock_digest=args.lock_digest,
        policy_digest=args.policy_digest,
        seat_registry_digest=args.seat_registry_digest,
        seat=args.seat,
        principal=args.principal,
        vendor=args.vendor,
        model_family=args.model_family,
        framework=args.framework,
        context=args.context,
        model_claim=args.model_claim,
        model_provenance=args.model_provenance,
        detection_disposition=args.detection_disposition,
        authority_set_hash=args.authority_set_hash,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    signer: Signer | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    args = _parser().parse_args(argv)
    try:
        active_signer = signer or load_test_signer(
            key=args.test_key,
            env_name=args.test_key_env,
            environ=environ,
            key_id=args.key_id,
        )
        if (
            isinstance(active_signer, Ed25519TestSigner)
            and args.out.resolve() == active_signer.key.resolve()
        ):
            raise AttestationError("--out must not be the test key path")
        document = build_attestation(
            claim=load_claim(args.claim),
            context=_context_from_args(args),
            signer=active_signer,
            issued_at=args.issued_at,
            expires_at=args.expires_at,
            nonce=args.nonce,
        )
        text = json.dumps(document, indent=2, sort_keys=True) + "\n"
        args.out.write_text(text, encoding="utf-8")
    except AttestationError as exc:
        print(
            json.dumps({"ok": False, "error": str(exc)}, sort_keys=True),
            file=sys.stderr,
        )
        return 1
    except OSError:
        print(
            json.dumps({"ok": False, "error": "could not write --out"}),
            file=sys.stderr,
        )
        return 1

    envelope = document["envelope"]
    compatibility = document["compatibility"]
    statement = envelope_statement(envelope)
    print(
        json.dumps(
            {
                "ok": True,
                "out": str(args.out),
                "schema": statement["schema"],
                "recommendation": statement["recommendation"],
                "key_id": compatibility["key_id"],
                "signature": compatibility["signature"],
                "findings_digest": statement["findings_digest"],
                "payload_digest": compatibility["payload_digest"],
                "envelope_digest": envelope_digest(envelope),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


__all__ = [
    "ATTESTATION_SCHEMA",
    "DETECTION_DISPOSITIONS",
    "MODEL_PROVENANCE",
    "PRODUCTION_KEY_ENVS",
    "RECOMMENDATIONS",
    "SCHEMA",
    "TEST_ENV_PREFIX",
    "TEST_KEY_ENV",
    "AttestationError",
    "Ed25519TestSigner",
    "Signature",
    "TrustedContext",
    "build_attestation",
    "canonical_json",
    "findings_digest",
    "load_claim",
    "load_test_signer",
    "main",
    "validate_claim",
    "verify_subject",
]


if __name__ == "__main__":
    raise SystemExit(main())
