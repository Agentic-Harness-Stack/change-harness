"""Untrusted gh-aw reviewer-claim adapter.

A keyless gh-aw workflow emits a JSON *claim* about a pull request. The claim is
data, never authority: it has no signature, no permit, no workflow lock, and no
merge permission. The main-controlled signer consumes the typed claim produced
here, derives the real subject from the workflow run and forge API, and signs a
separate attestation.

This module deliberately does none of those trusted actions. It only parses and
validates the untrusted artifact so the signer never consumes prose, malformed
JSON, oversized input, duplicate findings, or a claim that asserts merge
authority. No network, no cryptography, no subprocess, no async work.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

SCHEMA = "change-harness/gh-aw-reviewer-output/v1"
RECOMMENDATIONS = ("NO_FINDINGS", "REQUEST_CHANGES", "NOOP")
SEVERITIES = ("error", "warning", "info")

MAX_FINDINGS = 500
MAX_MESSAGE_LENGTH = 4000
# A reviewer artifact is a small structured report. The cap bounds memory and
# parser work before JSON decoding; field limits below match the public schema.
MAX_CLAIM_BYTES = 1024 * 1024

_SUBJECT_FIELDS = ("repo", "pr_number", "base_sha", "head_sha", "tree_sha")
_REQUIRED_CLAIM_FIELDS = ("schema", "recommendation", "findings", "authorizes_merge")
_CLAIM_FIELDS = frozenset((*_REQUIRED_CLAIM_FIELDS, "subject_claim"))
_FINDING_FIELDS = frozenset(
    ("severity", "file", "line", "rule_id", "message", "fingerprint")
)
_FINDING_REQUIRED_FIELDS = ("severity", "file", "line", "message")
_SHA_PATTERN = re.compile(r"[0-9a-f]{40}")


class ReviewerClaimError(ValueError):
    """The artifact is not a valid untrusted gh-aw reviewer claim."""


def _fail(path: str, message: str) -> ReviewerClaimError:
    return ReviewerClaimError(f"{path}: {message}")


def _require_mapping(value: object, path: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise _fail(path, "must be an object")
    # Every caller validates keys via _check_keys; do it once here so the
    # returned mapping is honestly typed as string-keyed.
    for key in value:
        if not isinstance(key, str):
            raise _fail(path, "object keys must be strings")
    return value


def _check_keys(
    mapping: Mapping[str, object], allowed: frozenset[str], path: str
) -> None:
    unknown = sorted(set(mapping) - allowed)
    if unknown:
        raise _fail(path, "unexpected field(s): " + ", ".join(unknown))


def _require_fields(
    mapping: Mapping[str, object], required: tuple[str, ...], path: str
) -> None:
    missing = [name for name in required if name not in mapping]
    if missing:
        raise _fail(path, "missing required field(s): " + ", ".join(missing))


def _require_text(value: object, path: str) -> str:
    if not isinstance(value, str):
        raise _fail(path, "must be a string")
    return value


def _require_non_empty_text(value: object, path: str) -> str:
    if not isinstance(value, str) or not value:
        raise _fail(path, "must be a non-empty string")
    return value


def _optional_text(value: object, path: str) -> str | None:
    if value is None:
        return None
    return _require_text(value, path)


def _require_sha(value: object, path: str) -> str:
    if not isinstance(value, str) or _SHA_PATTERN.fullmatch(value) is None:
        raise _fail(path, "must be a 40-character lowercase hexadecimal SHA")
    return value


def _optional_sha(value: object, path: str) -> str | None:
    if value is None:
        return None
    return _require_sha(value, path)


def _require_line(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _fail(path, "must be a non-negative integer")
    return value


def _require_pr_number(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _fail(path, "must be a positive integer")
    return value


def _optional_pr_number(value: object, path: str) -> int | None:
    if value is None:
        return None
    return _require_pr_number(value, path)


@dataclass(frozen=True)
class Finding:
    """One advisory finding inside an untrusted reviewer claim."""

    severity: str
    file: str
    line: int
    message: str
    rule_id: str | None = None
    fingerprint: str | None = None

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise _fail("finding.severity", "is not a supported severity")
        _require_non_empty_text(self.file, "finding.file")
        _require_line(self.line, "finding.line")
        _require_non_empty_text(self.message, "finding.message")
        if len(self.message) > MAX_MESSAGE_LENGTH:
            raise _fail("finding.message", "exceeds the maximum length")
        _optional_text(self.rule_id, "finding.rule_id")
        _optional_text(self.fingerprint, "finding.fingerprint")

    def to_dict(self) -> dict[str, object]:
        document: dict[str, object] = {
            "severity": self.severity,
            "file": self.file,
            "line": self.line,
            "message": self.message,
        }
        if self.rule_id is not None:
            document["rule_id"] = self.rule_id
        if self.fingerprint is not None:
            document["fingerprint"] = self.fingerprint
        return document


@dataclass(frozen=True)
class SubjectClaim:
    """The untrusted subject assertion, used only for mismatch detection."""

    repo: str | None = None
    pr_number: int | None = None
    base_sha: str | None = None
    head_sha: str | None = None
    tree_sha: str | None = None

    def __post_init__(self) -> None:
        _optional_text(self.repo, "subject_claim.repo")
        _optional_pr_number(self.pr_number, "subject_claim.pr_number")
        _optional_sha(self.base_sha, "subject_claim.base_sha")
        _optional_sha(self.head_sha, "subject_claim.head_sha")
        _optional_sha(self.tree_sha, "subject_claim.tree_sha")

    def provided(self) -> dict[str, object]:
        return {
            name: getattr(self, name)
            for name in _SUBJECT_FIELDS
            if getattr(self, name) is not None
        }

    def to_dict(self) -> dict[str, object]:
        return self.provided()


@dataclass(frozen=True)
class ReviewerSubject:
    """The authoritative subject the trusted signer derived independently.

    This type is intentionally not derived from the claim. Callers pass the
    values they read from the workflow run / forge API / git, and the adapter
    only detects disagreement with an optional ``subject_claim``.
    """

    repo: str | None = None
    pr_number: int | None = None
    base_sha: str | None = None
    head_sha: str | None = None
    tree_sha: str | None = None

    def __post_init__(self) -> None:
        _optional_text(self.repo, "subject.repo")
        _optional_pr_number(self.pr_number, "subject.pr_number")
        _optional_sha(self.base_sha, "subject.base_sha")
        _optional_sha(self.head_sha, "subject.head_sha")
        _optional_sha(self.tree_sha, "subject.tree_sha")
        if not self.as_mapping():
            raise ReviewerClaimError(
                "authoritative subject must contain at least one value"
            )

    @classmethod
    def from_mapping(cls, data: object) -> "ReviewerSubject":
        mapping = _require_mapping(data, "subject")
        _check_keys(mapping, frozenset(_SUBJECT_FIELDS), "subject")
        values = {
            name: mapping[name] for name in _SUBJECT_FIELDS if name in mapping
        }
        if "repo" in values:
            _require_text(values["repo"], "subject.repo")
        if "pr_number" in values:
            _require_pr_number(values["pr_number"], "subject.pr_number")
        for name in ("base_sha", "head_sha", "tree_sha"):
            if name in values:
                _require_sha(values[name], f"subject.{name}")
        return cls(**values)  # type: ignore[arg-type]

    def as_mapping(self) -> dict[str, object]:
        return {
            name: getattr(self, name)
            for name in _SUBJECT_FIELDS
            if getattr(self, name) is not None
        }


@dataclass(frozen=True)
class ReviewerClaim:
    """A validated, still-untrusted reviewer claim.

    ``authorizes_merge`` exists so the field can be checked, but it is always
    ``False``. The trusted signer must never promote this object directly into
    evidence; it signs its own attestation after re-deriving the subject.
    """

    schema: str
    recommendation: str
    findings: tuple[Finding, ...]
    authorizes_merge: bool = False
    subject_claim: SubjectClaim | None = None

    def __post_init__(self) -> None:
        if self.schema != SCHEMA:
            raise _fail("schema", "is not the supported reviewer-output schema")
        if self.recommendation not in RECOMMENDATIONS:
            raise _fail("recommendation", "is not a supported recommendation")
        findings = tuple(self.findings)
        if not all(isinstance(item, Finding) for item in findings):
            raise _fail("findings", "must contain Finding objects")
        if len(findings) > MAX_FINDINGS:
            raise _fail("findings", "exceeds the maximum number of findings")
        _ensure_unique_findings(findings)
        object.__setattr__(self, "findings", findings)
        if self.authorizes_merge is not False:
            raise _fail("authorizes_merge", "must be false")
        if self.subject_claim is not None and not isinstance(
            self.subject_claim, SubjectClaim
        ):
            raise _fail("subject_claim", "must be a SubjectClaim")

    @classmethod
    def from_dict(cls, data: object) -> "ReviewerClaim":
        """Parse a mapping or JSON payload through the same strict rules."""

        return parse_reviewer_claim(data)

    @property
    def finding_count(self) -> int:
        return len(self.findings)

    def to_dict(self) -> dict[str, object]:
        document: dict[str, object] = {
            "schema": self.schema,
            "recommendation": self.recommendation,
            "findings": [item.to_dict() for item in self.findings],
            "authorizes_merge": False,
        }
        if self.subject_claim is not None:
            document["subject_claim"] = self.subject_claim.to_dict()
        return document


def _ensure_unique_findings(findings: tuple[Finding, ...]) -> None:
    seen_exact: set[tuple[object, ...]] = set()
    seen_location: set[tuple[object, ...]] = set()
    seen_fingerprints: set[str] = set()
    for item in findings:
        exact = (
            item.severity,
            item.file,
            item.line,
            item.rule_id,
            item.message,
            item.fingerprint,
        )
        location = (item.severity, item.file, item.line, item.rule_id, item.message)
        if exact in seen_exact or location in seen_location:
            raise _fail("findings", "contains duplicate findings")
        if item.fingerprint is not None:
            if item.fingerprint in seen_fingerprints:
                raise _fail("findings", "contains duplicate fingerprints")
            seen_fingerprints.add(item.fingerprint)
        seen_exact.add(exact)
        seen_location.add(location)


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ReviewerClaimError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> object:
    raise ReviewerClaimError(f"invalid JSON constant: {value}")


def _decode_payload(payload: object) -> object:
    if isinstance(payload, Mapping):
        return payload
    if isinstance(payload, str):
        try:
            size = len(payload.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise ReviewerClaimError("claim is not valid UTF-8 text") from exc
        text = payload
    elif isinstance(payload, (bytes, bytearray)):
        size = len(payload)
        try:
            text = bytes(payload).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ReviewerClaimError("claim is not valid UTF-8 text") from exc
    else:
        raise ReviewerClaimError("claim must be JSON text, bytes, or a mapping")

    if size > MAX_CLAIM_BYTES:
        raise ReviewerClaimError(
            f"claim exceeds the maximum size of {MAX_CLAIM_BYTES} bytes"
        )
    try:
        return json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except ReviewerClaimError:
        raise
    except (json.JSONDecodeError, ValueError) as exc:
        raise ReviewerClaimError("claim is not valid JSON") from exc


def _parse_findings(value: object) -> tuple[Finding, ...]:
    if not isinstance(value, list):
        raise _fail("findings", "must be an array")
    if len(value) > MAX_FINDINGS:
        raise _fail("findings", "exceeds the maximum number of findings")

    findings: list[Finding] = []
    for index, raw in enumerate(value):
        path = f"findings[{index}]"
        mapping = _require_mapping(raw, path)
        _check_keys(mapping, _FINDING_FIELDS, path)
        _require_fields(mapping, _FINDING_REQUIRED_FIELDS, path)
        values: dict[str, object] = {
            "severity": mapping["severity"],
            "file": mapping["file"],
            "line": mapping["line"],
            "message": mapping["message"],
        }
        # An explicit null is not the same as an absent optional field.
        if "rule_id" in mapping:
            values["rule_id"] = _require_text(mapping["rule_id"], f"{path}.rule_id")
        if "fingerprint" in mapping:
            values["fingerprint"] = _require_text(
                mapping["fingerprint"], f"{path}.fingerprint"
            )
        findings.append(Finding(**values))  # type: ignore[arg-type]

    result = tuple(findings)
    _ensure_unique_findings(result)
    return result


def _parse_subject_claim(value: object) -> SubjectClaim:
    mapping = _require_mapping(value, "subject_claim")
    _check_keys(mapping, frozenset(_SUBJECT_FIELDS), "subject_claim")
    values = {
        name: mapping[name] for name in _SUBJECT_FIELDS if name in mapping
    }
    # Validate fields that are present, including explicit nulls. Dataclass
    # defaults only represent absence, so null must be rejected before then.
    if "repo" in values:
        _require_text(values["repo"], "subject_claim.repo")
    if "pr_number" in values:
        _require_pr_number(values["pr_number"], "subject_claim.pr_number")
    for name in ("base_sha", "head_sha", "tree_sha"):
        if name in values:
            _require_sha(values[name], f"subject_claim.{name}")
    return SubjectClaim(**values)  # type: ignore[arg-type]


def _normalize_subject(subject: object) -> ReviewerSubject:
    if isinstance(subject, ReviewerSubject):
        return subject
    if isinstance(subject, Mapping):
        return ReviewerSubject.from_mapping(subject)
    raise TypeError("subject must be a ReviewerSubject or a mapping")


def validate_subject_claim(
    claim: "ReviewerClaim | SubjectClaim | Mapping[str, object] | None",
    subject: ReviewerSubject | Mapping[str, object],
) -> None:
    """Fail when a claim's optional subject assertion disagrees with truth.

    Every field the claim asserts must be present in the authoritative subject
    and equal to it. A claim field the signer did not derive is treated as a
    mismatch (fail closed), never silently ignored.
    """

    if claim is None:
        return
    if isinstance(claim, ReviewerClaim):
        claimed = claim.subject_claim
    elif isinstance(claim, SubjectClaim):
        claimed = claim
    elif isinstance(claim, Mapping):
        claimed = _parse_subject_claim(claim)
    else:
        raise TypeError("claim must carry a SubjectClaim")

    if claimed is None:
        return

    authoritative = _normalize_subject(subject).as_mapping()
    for name, value in claimed.provided().items():
        if name not in authoritative:
            raise _fail(
                f"subject_claim.{name}",
                "cannot be verified against the authoritative subject",
            )
        if authoritative[name] != value:
            raise _fail(f"subject_claim.{name}", "does not match the subject")


def parse_reviewer_claim(
    payload: object,
    subject: ReviewerSubject | Mapping[str, object] | None = None,
) -> ReviewerClaim:
    """Validate an untrusted artifact and return a typed, inert claim."""

    raw = _decode_payload(payload)
    mapping = _require_mapping(raw, "claim")
    _check_keys(mapping, _CLAIM_FIELDS, "claim")
    _require_fields(mapping, _REQUIRED_CLAIM_FIELDS, "claim")

    if mapping["schema"] != SCHEMA:
        raise _fail("schema", "is not the supported reviewer-output schema")

    recommendation = mapping["recommendation"]
    if recommendation not in RECOMMENDATIONS:
        raise _fail("recommendation", "is not a supported recommendation")

    findings = _parse_findings(mapping["findings"])

    subject_claim = None
    if "subject_claim" in mapping:
        subject_claim = _parse_subject_claim(mapping["subject_claim"])

    if mapping["authorizes_merge"] is not False:
        raise _fail("authorizes_merge", "must be false")

    claim = ReviewerClaim(
        schema=SCHEMA,
        recommendation=recommendation,  # type: ignore[arg-type]
        findings=findings,
        authorizes_merge=False,
        subject_claim=subject_claim,
    )
    if subject is not None:
        validate_subject_claim(claim, _normalize_subject(subject))
    return claim


def validate_reviewer_claim(
    document: object,
    subject: ReviewerSubject | Mapping[str, object] | None = None,
) -> ReviewerClaim:
    """Validate a payload or revalidate an already parsed claim."""

    if isinstance(document, ReviewerClaim):
        if subject is not None:
            validate_subject_claim(document, subject)
        return document
    return parse_reviewer_claim(document, subject)


def load_reviewer_claim(
    path: Path | str,
    subject: ReviewerSubject | Mapping[str, object] | None = None,
) -> ReviewerClaim:
    """Read a bounded UTF-8 artifact from disk and validate it."""

    artifact = Path(path)
    size = artifact.stat().st_size
    if size > MAX_CLAIM_BYTES:
        raise ReviewerClaimError(
            f"claim exceeds the maximum size of {MAX_CLAIM_BYTES} bytes"
        )
    return parse_reviewer_claim(artifact.read_bytes(), subject)


# Short aliases for callers that already live in the gh-aw namespace.
parse_claim = parse_reviewer_claim
load_claim = load_reviewer_claim
validate_claim = validate_reviewer_claim
GhAwClaimError = ReviewerClaimError
AuthoritativeSubject = ReviewerSubject

__all__ = [
    "SCHEMA",
    "RECOMMENDATIONS",
    "SEVERITIES",
    "MAX_FINDINGS",
    "MAX_MESSAGE_LENGTH",
    "MAX_CLAIM_BYTES",
    "Finding",
    "SubjectClaim",
    "ReviewerSubject",
    "ReviewerClaim",
    "ReviewerClaimError",
    "GhAwClaimError",
    "AuthoritativeSubject",
    "parse_reviewer_claim",
    "load_reviewer_claim",
    "validate_reviewer_claim",
    "validate_subject_claim",
    "parse_claim",
    "load_claim",
    "validate_claim",
]