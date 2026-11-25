"""Independent agent code-review orchestration.

This module runs configured reviewer commands against a change's head/worktree,
accepts only structured JSON/SARIF findings, checks role and independence
constraints, and asks an injected callback to produce a signed attestation.
Prose PR comments are retained for UX only and never decide a verdict.

The module deliberately stops short of admission: it does not consume permits,
verify trusted evidence, or merge. It exposes ``ReviewSession`` with the signed
attestation documents and finding digests so a later gate can bind them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from . import dsse
from .reviewer_config import (
    INDEPENDENCE_DIMENSIONS,
    ReviewerConfigError,
    ReviewerSpec,
    ReviewersConfig,
)

APPROVE = "APPROVE"
REJECT = "REJECT"
VERDICTS = frozenset({APPROVE, REJECT})

REASON_AUTHOR = "REVIEWER_IS_AUTHOR"
REASON_FIXER = "REVIEWER_IS_FIXER"
REASON_AUTHOR_SEAT = "REVIEWER_SEAT_IS_AUTHOR"
REASON_FIXER_SEAT = "REVIEWER_SEAT_IS_FIXER"
REASON_DUPLICATE_SEAT = "DUPLICATE_SEAT"
REASON_DUPLICATE_PRINCIPAL = "DUPLICATE_PRINCIPAL"
REASON_UNKNOWN_CLAIMS = "UNKNOWN_INDEPENDENCE_CLAIMS"
REASON_SHARED_DIMENSION = "SHARED_INDEPENDENCE_DIMENSION"
REASON_UNSIGNED_ATTESTATION = "UNSIGNED_ATTESTATION"
REASON_CALLBACK_FAILED = "ATTESTATION_CALLBACK_FAILED"
REASON_EXECUTION_FAILED = "REVIEWER_EXECUTION_FAILED"
REASON_NO_REVIEWERS = "NO_REVIEWERS_SELECTED"

_SHA40 = re.compile(r"[0-9a-fA-F]{40}\Z")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}\Z")
_SEVERITIES = frozenset({"error", "warning", "note"})
_SEVERITY_ALIASES = {
    "critical": "error",
    "high": "error",
    "error": "error",
    "major": "error",
    "medium": "warning",
    "warning": "warning",
    "low": "note",
    "info": "note",
    "note": "note",
    "none": "note",
}
_VERDICT_ALIASES = {
    APPROVE: APPROVE,
    REJECT: REJECT,
    "PASS": APPROVE,
    "FAIL": REJECT,
    "APPROVED": APPROVE,
    "REJECTED": REJECT,
}


class ReviewerError(ValueError):
    """A reviewer run, output, or attestation is invalid and fails closed."""


class ReviewerExecutionError(ReviewerError):
    """A reviewer command could not be executed or did not complete."""


class ReviewerOutputError(ReviewerError):
    """Reviewer output was not structured findings that can carry authority."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReviewerError(f"{name} must be a non-empty string")
    return value.strip()


def _sha(value: object, name: str) -> str:
    text = _text(value, name)
    if not _SHA40.fullmatch(text):
        raise ReviewerError(f"{name} must be a 40-character hexadecimal SHA")
    return text


def _optional_digest(value: object, name: str) -> str | None:
    if value is None:
        return None
    text = _text(value, name)
    if not _DIGEST.fullmatch(text):
        raise ReviewerError(f"{name} must be 'sha256:' followed by 64 lowercase hex characters")
    return text


def _coerce_now(value: datetime | str | None) -> datetime:
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ReviewerError("now must be an ISO-8601 timestamp") from exc
    elif isinstance(value, datetime):
        parsed = value
    else:
        raise ReviewerError("now must be a datetime or an ISO-8601 string")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ReviewerError("now must be timezone-aware")
    return parsed.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class ReviewRequest:
    """The immutable change subject a reviewer command runs against."""

    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    worktree: Path
    tree_sha: str | None = None
    policy_digest: str | None = None
    evidence_bundle_digest: str | None = None
    grant_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "repo", _text(self.repo, "repo"))
        object.__setattr__(self, "change_id", _text(self.change_id, "change_id"))
        object.__setattr__(self, "base_sha", _sha(self.base_sha, "base_sha"))
        object.__setattr__(self, "head_sha", _sha(self.head_sha, "head_sha"))
        worktree = self.worktree
        if isinstance(worktree, str):
            worktree = Path(worktree)
        if not isinstance(worktree, Path):
            raise ReviewerError("worktree must be a path")
        object.__setattr__(self, "worktree", worktree)
        if self.tree_sha is not None:
            object.__setattr__(self, "tree_sha", _sha(self.tree_sha, "tree_sha"))
        for name in ("policy_digest", "evidence_bundle_digest"):
            object.__setattr__(
                self, name, _optional_digest(getattr(self, name), name)
            )
        if self.grant_id is not None:
            object.__setattr__(self, "grant_id", _text(self.grant_id, "grant_id"))


@dataclass(frozen=True)
class Finding:
    """One structured reviewer finding."""

    rule_id: str
    severity: str
    message: str
    path: str | None = None
    line: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "rule_id", _text(self.rule_id, "rule_id"))
        severity = _text(self.severity, "severity").lower()
        try:
            severity = _SEVERITY_ALIASES[severity]
        except KeyError:
            raise ReviewerOutputError(f"unknown finding severity: {self.severity!r}") from None
        object.__setattr__(self, "severity", severity)
        object.__setattr__(self, "message", _text(self.message, "message"))
        if self.path is not None:
            object.__setattr__(self, "path", _text(self.path, "path"))
        if self.line is not None:
            if isinstance(self.line, bool) or not isinstance(self.line, int) or self.line < 1:
                raise ReviewerOutputError("line must be a positive integer")

    def to_dict(self) -> dict[str, Any]:
        record: dict[str, Any] = {
            "rule_id": self.rule_id,
            "severity": self.severity,
            "message": self.message,
        }
        if self.path is not None:
            record["path"] = self.path
        if self.line is not None:
            record["line"] = self.line
        return record


@dataclass(frozen=True)
class ReviewerOutput:
    """Validated structured output from one reviewer command."""

    verdict: str
    findings: tuple[Finding, ...]
    comments: tuple[str, ...] = ()
    format: str = "json"

    def __post_init__(self) -> None:
        verdict = _text(self.verdict, "verdict").upper()
        if verdict not in VERDICTS:
            raise ReviewerOutputError("verdict must be APPROVE or REJECT")
        object.__setattr__(self, "verdict", verdict)
        findings = tuple(self.findings)
        if not all(isinstance(item, Finding) for item in findings):
            raise ReviewerOutputError("findings must contain Finding entries")
        object.__setattr__(self, "findings", findings)
        object.__setattr__(self, "comments", tuple(_text(c, "comment") for c in self.comments))
        object.__setattr__(self, "format", _text(self.format, "format").lower())

    @property
    def findings_digest(self) -> str:
        payload = json.dumps(
            {
                "verdict": self.verdict,
                "findings": [finding.to_dict() for finding in self.findings],
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return "sha256:" + hashlib.sha256(payload).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "findings": [finding.to_dict() for finding in self.findings],
            "comments": list(self.comments),
            "format": self.format,
            "findings_digest": self.findings_digest,
        }


def _normalize_verdict(value: object) -> str:
    text = _text(value, "verdict").upper()
    try:
        return _VERDICT_ALIASES[text]
    except KeyError:
        raise ReviewerOutputError(f"unknown verdict: {value!r}") from None


def _verdict_from_findings(findings: Iterable[Finding]) -> str:
    return REJECT if any(item.severity == "error" for item in findings) else APPROVE
def _comments(document: Mapping[str, Any]) -> tuple[str, ...]:
    comments: list[str] = []
    single = document.get("comment")
    if isinstance(single, str) and single.strip():
        comments.append(single.strip())
    many = document.get("comments")
    if isinstance(many, list):
        comments.extend(
            item.strip() for item in many if isinstance(item, str) and item.strip()
        )
    return tuple(comments)


def _json_text(value: object, name: str, default: str | None) -> Any:
    if value is None:
        return default
    if not isinstance(value, str) or not value.strip():
        raise ReviewerOutputError(f"{name} must be a non-empty string")
    return value.strip()


def _json_finding(item: object) -> Finding:
    if not isinstance(item, Mapping):
        raise ReviewerOutputError("each JSON finding must be an object")
    rule_id = item.get("rule_id", item.get("ruleId", item.get("id")))
    rule = item.get("rule")
    if isinstance(rule, Mapping):
        rule_id = rule.get("id", rule_id)
    message = item.get("message", item.get("description", item.get("text")))
    if isinstance(message, Mapping):
        message = message.get("text")
    severity = item.get("severity", item.get("level", "error"))
    path = item.get("path", item.get("uri", item.get("file")))
    line = item.get("line", item.get("startLine", item.get("start_line")))
    return Finding(
        rule_id=_json_text(rule_id, "rule_id", "unknown"),
        severity=_json_text(severity, "severity", "error"),
        message=_json_text(message, "message", "unspecified finding"),
        path=_json_text(path, "path", None),
        line=line if line is not None else None,
    )


def _sarif_finding(result: object) -> Finding | None:
    if not isinstance(result, Mapping):
        raise ReviewerOutputError("each SARIF result must be an object")
    suppressions = result.get("suppressions")
    if isinstance(suppressions, list) and suppressions:
        return None
    rule_id = result.get("ruleId")
    rule = result.get("rule")
    if rule_id is None and isinstance(rule, Mapping):
        rule_id = rule.get("id")
    message = result.get("message")
    if isinstance(message, Mapping):
        message = message.get("text")
    severity = result.get("level", "warning")
    path = None
    line = None
    locations = result.get("locations")
    if isinstance(locations, list) and locations:
        physical = locations[0].get("physicalLocation") if isinstance(locations[0], Mapping) else None
        if isinstance(physical, Mapping):
            artifact = physical.get("artifactLocation")
            if isinstance(artifact, Mapping):
                path = artifact.get("uri", artifact.get("path"))
            region = physical.get("region")
            if isinstance(region, Mapping):
                line = region.get("startLine", region.get("start_line"))
    return Finding(
        rule_id=_json_text(rule_id, "rule_id", "unknown"),
        severity=_json_text(severity, "severity", "warning"),
        message=_json_text(message, "message", "unspecified SARIF finding"),
        path=_json_text(path, "path", None),
        line=line if line is not None else None,
    )


def parse_reviewer_output(document: str | Mapping[str, Any] | list[Any]) -> ReviewerOutput:
    """Parse JSON findings or SARIF into a verdict plus findings.

    Prose-only output is rejected: comments are UX, not authority. When a JSON
    document omits ``verdict``, an ``error`` finding rejects and anything else
    approves.
    """

    if isinstance(document, str):
        text = document.strip()
        if not text:
            raise ReviewerOutputError("reviewer output is empty")
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise ReviewerOutputError(
                "reviewer output must be structured JSON or SARIF; prose comments are not authority"
            ) from exc
        return parse_reviewer_output(parsed)
    if isinstance(document, list):
        findings = tuple(_json_finding(item) for item in document)
        return ReviewerOutput(
            verdict=_verdict_from_findings(findings),
            findings=findings,
            format="json",
        )
    if not isinstance(document, Mapping):
        raise ReviewerOutputError("reviewer output must be a JSON object, list, or SARIF document")

    if "runs" in document:
        runs = document.get("runs")
        if not isinstance(runs, list):
            raise ReviewerOutputError("SARIF runs must be a list")
        findings: list[Finding] = []
        for run in runs:
            if not isinstance(run, Mapping):
                raise ReviewerOutputError("each SARIF run must be an object")
            results = run.get("results", [])
            if not isinstance(results, list):
                raise ReviewerOutputError("SARIF results must be a list")
            for result in results:
                finding = _sarif_finding(result)
                if finding is not None:
                    findings.append(finding)
        ordered = tuple(findings)
        return ReviewerOutput(
            verdict=_verdict_from_findings(ordered),
            findings=ordered,
            comments=_comments(document),
            format="sarif",
        )

    if "findings" in document or "verdict" in document:
        raw_findings = document.get("findings", [])
        if not isinstance(raw_findings, list):
            raise ReviewerOutputError("findings must be a list")
        findings = tuple(_json_finding(item) for item in raw_findings)
        if "verdict" in document and document["verdict"] is not None:
            verdict = _normalize_verdict(document["verdict"])
        else:
            verdict = _verdict_from_findings(findings)
        return ReviewerOutput(
            verdict=verdict,
            findings=findings,
            comments=_comments(document),
            format="json",
        )

    raise ReviewerOutputError(
        "reviewer output must contain findings, a verdict, or SARIF runs"
    )


@dataclass(frozen=True)
class AttestationDraft(Mapping[str, Any]):
    """The exact subject and digest a signer must bind into an attestation.

    ``statement`` contains only Attestation-compatible fields. The signer is
    responsible for binding ``findings_digest`` into the signed artifact (for
    example as the evidence bundle digest) and returning a signed document.
    """

    statement: Mapping[str, Any]
    findings_digest: str
    reviewer: ReviewerSpec
    request: ReviewRequest
    output: ReviewerOutput

    def __post_init__(self) -> None:
        if not isinstance(self.statement, Mapping):
            raise ReviewerError("statement must be a mapping")
        if not self.statement:
            raise ReviewerError("statement must not be empty")
        object.__setattr__(self, "statement", dict(self.statement))
        digest = _optional_digest(self.findings_digest, "findings_digest")
        if digest is None:
            raise ReviewerError("findings_digest must be a digest")
        object.__setattr__(self, "findings_digest", digest)

    def __getitem__(self, key: str) -> Any:
        return self.statement[key]

    def __iter__(self):
        return iter(self.statement)

    def __len__(self) -> int:
        return len(self.statement)


AttestationCallback = Callable[[AttestationDraft], Mapping[str, Any]]
AttestationVerifier = Callable[[Mapping[str, Any]], bool]


def _validate_signed_attestation(
    document: object, verifier: AttestationVerifier | None
) -> dict[str, Any]:
    if not isinstance(document, Mapping) or not document:
        raise ReviewerError(REASON_UNSIGNED_ATTESTATION)
    envelope = document.get("envelope")
    if envelope is None and {"payloadType", "payload", "signatures"} <= set(document):
        envelope = document
    if envelope is not None:
        if not isinstance(envelope, Mapping):
            raise ReviewerError(REASON_UNSIGNED_ATTESTATION)
        try:
            dsse.envelope_statement(dict(envelope))
        except (TypeError, ValueError) as exc:
            raise ReviewerError(f"attestation envelope is invalid: {exc}") from exc
    elif not ("signature" in document and ("key_id" in document or "keyid" in document)):
        raise ReviewerError(REASON_UNSIGNED_ATTESTATION)
    if verifier is not None:
        if not callable(verifier):
            raise TypeError("attestation_verifier must be callable")
        if verifier(document) is not True:
            raise ReviewerError("attestation signature verification failed")
    return dict(document)

@runtime_checkable
class ReviewerAdapter(Protocol):
    """Boundary for one reviewer implementation."""

    def run(self, *, reviewer: ReviewerSpec, request: ReviewRequest) -> ReviewerOutput:
        ...


CommandRunner = Callable[..., Any]


class CommandReviewerAdapter:
    """Run a reviewer command and parse its structured output.

    Command placeholders: ``{worktree}``, ``{repo}``, ``{change_id}``,
    ``{base}``, ``{head}``, ``{tree}``, ``{seat}``, ``{principal}``,
    ``{findings}`` and ``{sarif}``. The same values are exported as
    ``CH_REVIEW_*`` environment variables. The command must write JSON findings
    or SARIF to the findings/sarif path, or print one to stdout.
    """

    def __init__(
        self,
        *,
        runner: CommandRunner | None = None,
        timeout: float = 600.0,
        env: Mapping[str, str] | None = None,
    ) -> None:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ReviewerError("timeout must be a positive number")
        self.runner = runner or subprocess.run
        self.timeout = float(timeout)
        self.env = dict(env or {})

    def _command(self, reviewer: ReviewerSpec, request: ReviewRequest, findings: Path, sarif: Path) -> list[str]:
        values = {
            "worktree": str(request.worktree),
            "repo": request.repo,
            "change_id": request.change_id,
            "base": request.base_sha,
            "head": request.head_sha,
            "tree": request.tree_sha or "",
            "seat": reviewer.seat,
            "principal": reviewer.principal,
            "findings": str(findings),
            "sarif": str(sarif),
        }
        command: list[str] = []
        for token in reviewer.command:
            try:
                command.append(token.format_map(values))
            except (KeyError, ValueError) as exc:
                raise ReviewerExecutionError(
                    f"reviewer command has an unknown placeholder: {token!r}"
                ) from exc
        return command

    def _environment(self, reviewer: ReviewerSpec, request: ReviewRequest, findings: Path, sarif: Path) -> dict[str, str]:
        env = dict(os.environ)
        env.update(self.env)
        env.update(
            {
                "CH_REVIEW_SEAT": reviewer.seat,
                "CH_REVIEW_PRINCIPAL": reviewer.principal,
                "CH_REVIEW_REPO": request.repo,
                "CH_REVIEW_CHANGE_ID": request.change_id,
                "CH_REVIEW_BASE_SHA": request.base_sha,
                "CH_REVIEW_HEAD_SHA": request.head_sha,
                "CH_REVIEW_TREE_SHA": request.tree_sha or "",
                "CH_REVIEW_WORKTREE": str(request.worktree),
                "CH_REVIEW_FINDINGS_PATH": str(findings),
                "CH_REVIEW_SARIF_PATH": str(sarif),
            }
        )
        return env

    def run(self, *, reviewer: ReviewerSpec, request: ReviewRequest) -> ReviewerOutput:
        if not isinstance(reviewer, ReviewerSpec):
            raise ReviewerError("reviewer must be a ReviewerSpec")
        if not isinstance(request, ReviewRequest):
            raise ReviewerError("request must be a ReviewRequest")
        worktree = request.worktree
        if not worktree.is_dir():
            raise ReviewerExecutionError(f"reviewer worktree is not a directory: {worktree}")
        with tempfile.TemporaryDirectory(prefix="ch-reviewer-") as tmp:
            findings = Path(tmp) / "findings.json"
            sarif = Path(tmp) / "report.sarif"
            command = self._command(reviewer, request, findings, sarif)
            env = self._environment(reviewer, request, findings, sarif)
            try:
                result = self.runner(
                    command,
                    cwd=str(worktree),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=self.timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise ReviewerExecutionError("reviewer command timed out") from exc
            except OSError as exc:
                raise ReviewerExecutionError("reviewer command could not be executed") from exc
            if result.returncode != 0:
                detail = (getattr(result, "stderr", "") or "").strip()
                suffix = f": {detail[:500]}" if detail else ""
                raise ReviewerExecutionError(
                    f"reviewer command failed (exit {result.returncode}){suffix}"
                )
            findings_text = findings.read_text(encoding="utf-8") if findings.is_file() else ""
            if findings_text.strip():
                return parse_reviewer_output(findings_text)
            sarif_text = sarif.read_text(encoding="utf-8") if sarif.is_file() else ""
            if sarif_text.strip():
                return parse_reviewer_output(sarif_text)
            stdout = (getattr(result, "stdout", "") or "").strip()
            if stdout:
                return parse_reviewer_output(stdout)
        raise ReviewerExecutionError("reviewer command produced no structured output")


class FakeReviewerAdapter:
    """Deterministic fixture adapter for tests and demos; no network or keys."""

    def __init__(
        self,
        outputs: Mapping[str, ReviewerOutput | Mapping[str, Any] | str | list[Any]],
    ) -> None:
        self.outputs = dict(outputs)
        self.calls: list[tuple[str, str]] = []

    def run(self, *, reviewer: ReviewerSpec, request: ReviewRequest) -> ReviewerOutput:
        self.calls.append((reviewer.seat, request.head_sha))
        value = self.outputs.get(reviewer.seat, self.outputs.get(reviewer.principal))
        if value is None:
            raise ReviewerExecutionError(f"no fake output for {reviewer.seat}")
        if isinstance(value, ReviewerOutput):
            return value
        return parse_reviewer_output(value)


@dataclass(frozen=True)
class IndependenceResult:
    independent: bool
    reasons: tuple[str, ...]
    unknown_dimensions: tuple[str, ...] = ()


def evaluate_independence(
    reviewer: ReviewerSpec, *, accepted: Iterable[ReviewerSpec] = ()
) -> IndependenceResult:
    """Check whether a reviewer can count as an independent seat.

    Unknown vendor/model/framework/context claims never count as independent.
    Accepted seats must also differ in every declared dimension.
    """

    if isinstance(accepted, ReviewerSpec):
        accepted = (accepted,)
    reasons: list[str] = []
    unknown = reviewer.unknown_dimensions()
    if unknown:
        reasons.append(REASON_UNKNOWN_CLAIMS + ": " + ", ".join(unknown))
    for other in accepted:
        if reviewer.seat == other.seat:
            reasons.append(f"{REASON_DUPLICATE_SEAT}: {reviewer.seat}")
        if reviewer.principal == other.principal:
            reasons.append(f"{REASON_DUPLICATE_PRINCIPAL}: {reviewer.principal}")
        for dimension in INDEPENDENCE_DIMENSIONS:
            mine = reviewer.claim(dimension)
            theirs = other.claim(dimension)
            if mine is not None and mine == theirs:
                reasons.append(
                    f"{REASON_SHARED_DIMENSION}: {dimension} matches {other.seat}"
                )
    return IndependenceResult(not reasons, tuple(reasons), unknown)


def role_conflicts(
    reviewer: ReviewerSpec,
    *,
    author: str,
    fixers: Iterable[str] = (),
    author_seat: str | None = None,
    fixer_seats: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return reasons a reviewer violates author/fixer separation."""

    if isinstance(fixers, str):
        fixers = (fixers,)
    if isinstance(fixer_seats, str):
        fixer_seats = (fixer_seats,)
    fixer_principals = frozenset(fixers)
    fixer_seat_set = frozenset(fixer_seats)
    reasons: list[str] = []
    if reviewer.principal == author:
        reasons.append(REASON_AUTHOR)
    if reviewer.principal in fixer_principals:
        reasons.append(REASON_FIXER)
    if author_seat is not None and reviewer.seat == author_seat:
        reasons.append(REASON_AUTHOR_SEAT)
    if reviewer.seat in fixer_seat_set:
        reasons.append(REASON_FIXER_SEAT)
    return tuple(reasons)


def reviewer_may_approve(
    reviewer: ReviewerSpec,
    *,
    author: str,
    fixers: Iterable[str] = (),
    author_seat: str | None = None,
    fixer_seats: Iterable[str] = (),
) -> bool:
    """True only when the reviewer is not the author or a fixer."""

    return not role_conflicts(
        reviewer,
        author=author,
        fixers=fixers,
        author_seat=author_seat,
        fixer_seats=fixer_seats,
    )

@dataclass(frozen=True)
class ReviewerOutcome:
    seat: str
    principal: str
    status: str
    verdict: str | None
    findings: tuple[Finding, ...]
    comments: tuple[str, ...]
    independence: IndependenceResult | None
    attestation: Mapping[str, Any] | None
    findings_digest: str | None
    reasons: tuple[str, ...]

    @property
    def counted(self) -> bool:
        return self.attestation is not None and bool(
            self.independence and self.independence.independent
        )


@dataclass(frozen=True)
class ReviewSession:
    """Result of orchestrating every selected reviewer for one change."""

    ok: bool
    complete: bool
    outcomes: tuple[ReviewerOutcome, ...]
    attestations: tuple[Mapping[str, Any], ...]
    counted_principals: tuple[str, ...]
    counted_seats: tuple[str, ...]
    reasons: tuple[str, ...]


def _attestation_statement(
    *,
    reviewer: ReviewerSpec,
    request: ReviewRequest,
    output: ReviewerOutput,
    now: datetime,
    ttl: timedelta,
) -> dict[str, Any]:
    expires = now + ttl
    material = "|".join(
        (
            request.change_id,
            request.repo,
            reviewer.seat,
            reviewer.principal,
            request.head_sha,
            output.findings_digest,
        )
    )
    attestation_id = "att-" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
    return {
        "attestation_id": attestation_id,
        "change_id": request.change_id,
        "repo": request.repo,
        "base_sha": request.base_sha,
        "head_sha": request.head_sha,
        "seat": reviewer.seat,
        "principal": reviewer.principal,
        "vendor": reviewer.vendor,
        "model_family": reviewer.model_family,
        "framework": reviewer.framework,
        "context": reviewer.context,
        "verdict": output.verdict,
        "issued_at": _iso(now),
        "expires_at": _iso(expires),
        "tree_sha": request.tree_sha,
        "policy_digest": request.policy_digest,
        "evidence_bundle_digest": request.evidence_bundle_digest,
        "grant_id": request.grant_id,
    }


def _select_reviewers(
    config: ReviewersConfig, seats: Iterable[str] | None
) -> tuple[ReviewerSpec, ...]:
    if not isinstance(config, ReviewersConfig):
        raise ReviewerError("config must be a ReviewersConfig")
    if seats is None:
        selected = tuple(sorted(config.reviewers, key=lambda spec: spec.seat))
    else:
        if isinstance(seats, str):
            seats = (seats,)
        names = tuple(_text(seat, "seat") for seat in seats)
        if len(set(names)) != len(names):
            raise ReviewerConfigError("duplicate selected reviewer seat")
        selected = tuple(
            sorted((config.for_seat(name) for name in names), key=lambda spec: spec.seat)
        )
    if not selected:
        raise ReviewerError(REASON_NO_REVIEWERS)
    return selected


def _outcome(
    reviewer: ReviewerSpec,
    *,
    status: str,
    verdict: str | None = None,
    output: ReviewerOutput | None = None,
    independence: IndependenceResult | None = None,
    attestation: Mapping[str, Any] | None = None,
    reasons: tuple[str, ...] = (),
) -> ReviewerOutcome:
    return ReviewerOutcome(
        seat=reviewer.seat,
        principal=reviewer.principal,
        status=status,
        verdict=verdict,
        findings=output.findings if output is not None else (),
        comments=output.comments if output is not None else (),
        independence=independence,
        attestation=attestation,
        findings_digest=output.findings_digest if output is not None else None,
        reasons=reasons,
    )


def orchestrate_review(
    *,
    config: ReviewersConfig,
    request: ReviewRequest,
    author: str,
    fixers: Iterable[str] = (),
    author_seat: str | None = None,
    fixer_seats: Iterable[str] = (),
    seats: Iterable[str] | None = None,
    adapter: ReviewerAdapter | None = None,
    attestation_callback: AttestationCallback,
    attestation_verifier: AttestationVerifier | None = None,
    runner: CommandRunner | None = None,
    now: datetime | str | None = None,
    attestation_ttl: timedelta = timedelta(hours=1),
) -> ReviewSession:
    """Run selected reviewers, enforce independence, and mint attestations.

    A reviewer that is the author/fixer or shares a seat/principal is not run.
    A reviewer with unknown claims or a duplicate independence dimension still
    runs so its findings are available, but never receives an attestation.
    """

    selected = _select_reviewers(config, seats)
    if not isinstance(request, ReviewRequest):
        raise ReviewerError("request must be a ReviewRequest")
    author_principal = _text(author, "author")
    if isinstance(fixers, str):
        fixers = (fixers,)
    fixer_principals = frozenset(_text(item, "fixer") for item in fixers)
    if author_seat is not None:
        author_seat = _text(author_seat, "author_seat")
    if isinstance(fixer_seats, str):
        fixer_seats = (fixer_seats,)
    fixer_seat_set = frozenset(_text(item, "fixer_seat") for item in fixer_seats)
    if not callable(attestation_callback):
        raise ReviewerError("attestation_callback must be callable")
    if attestation_verifier is not None and not callable(attestation_verifier):
        raise ReviewerError("attestation_verifier must be callable")
    if not isinstance(attestation_ttl, timedelta) or attestation_ttl <= timedelta(0):
        raise ReviewerError("attestation_ttl must be a positive timedelta")
    current = _coerce_now(now)
    active_adapter = adapter or CommandReviewerAdapter(runner=runner)

    outcomes: list[ReviewerOutcome] = []
    attestations: list[Mapping[str, Any]] = []
    accepted: list[ReviewerSpec] = []
    seen_seats: set[str] = set()
    seen_principals: set[str] = set()
    reasons: list[str] = []
    complete = True

    for reviewer in selected:
        conflicts = role_conflicts(
            reviewer,
            author=author_principal,
            fixers=fixer_principals,
            author_seat=author_seat,
            fixer_seats=fixer_seat_set,
        )
        if conflicts:
            reasons.extend(conflicts)
            outcomes.append(_outcome(reviewer, status="abstained", reasons=conflicts))
            complete = False
            continue
        if reviewer.seat in seen_seats:
            reasons.append(f"{REASON_DUPLICATE_SEAT}: {reviewer.seat}")
            complete = False
            continue
        if reviewer.principal in seen_principals:
            reasons.append(f"{REASON_DUPLICATE_PRINCIPAL}: {reviewer.principal}")
            complete = False
            continue
        seen_seats.add(reviewer.seat)
        seen_principals.add(reviewer.principal)

        try:
            output = active_adapter.run(reviewer=reviewer, request=request)
            if not isinstance(output, ReviewerOutput):
                raise ReviewerOutputError("adapter must return ReviewerOutput")
        except Exception as exc:  # noqa: BLE001 - adapters are untrusted ports
            if isinstance(exc, ReviewerError):
                detail = str(exc)
                reasons.append(f"{REASON_EXECUTION_FAILED}: {reviewer.seat}: {detail}")
                outcome_reasons = (detail,)
            else:
                reasons.append(f"{REASON_EXECUTION_FAILED}: {reviewer.seat}")
                outcome_reasons = (type(exc).__name__,)
            outcomes.append(
                _outcome(reviewer, status="error", reasons=outcome_reasons)
            )
            complete = False
            continue

        independence = evaluate_independence(reviewer, accepted=accepted)
        if not independence.independent:
            reasons.extend(independence.reasons)
            outcomes.append(
                _outcome(
                    reviewer,
                    status="abstained",
                    verdict=output.verdict,
                    output=output,
                    independence=independence,
                    reasons=independence.reasons,
                )
            )
            complete = False
            continue

        draft = AttestationDraft(
            statement=_attestation_statement(
                reviewer=reviewer,
                request=request,
                output=output,
                now=current,
                ttl=attestation_ttl,
            ),
            findings_digest=output.findings_digest,
            reviewer=reviewer,
            request=request,
            output=output,
        )
        try:
            attestation = _validate_signed_attestation(
                attestation_callback(draft), attestation_verifier
            )
        except Exception as exc:  # noqa: BLE001 - signers are untrusted ports
            if isinstance(exc, ReviewerError):
                detail = str(exc)
                reasons.append(f"{REASON_CALLBACK_FAILED}: {reviewer.seat}: {detail}")
                outcome_reasons = (detail,)
            else:
                reasons.append(f"{REASON_CALLBACK_FAILED}: {reviewer.seat}")
                outcome_reasons = (type(exc).__name__,)
            outcomes.append(
                _outcome(
                    reviewer,
                    status="error",
                    verdict=output.verdict,
                    output=output,
                    independence=independence,
                    reasons=outcome_reasons,
                )
            )
            complete = False
            continue

        accepted.append(reviewer)
        attestations.append(attestation)
        outcomes.append(
            _outcome(
                reviewer,
                status="approved" if output.verdict == APPROVE else "rejected",
                verdict=output.verdict,
                output=output,
                independence=independence,
                attestation=attestation,
            )
        )

    ordered = tuple(outcomes)
    counted = tuple(outcome for outcome in ordered if outcome.counted)
    return ReviewSession(
        ok=complete and bool(ordered) and len(counted) == len(ordered),
        complete=complete,
        outcomes=ordered,
        attestations=tuple(attestations),
        counted_principals=tuple(outcome.principal for outcome in counted),
        counted_seats=tuple(outcome.seat for outcome in counted),
        reasons=tuple(reasons),
    )


Reviewer = ReviewerSpec
ReviewerConfig = ReviewersConfig


__all__ = [
    "APPROVE",
    "REJECT",
    "AttestationCallback",
    "AttestationDraft",
    "AttestationVerifier",
    "CommandReviewerAdapter",
    "FakeReviewerAdapter",
    "Finding",
    "IndependenceResult",
    "REASON_AUTHOR",
    "REASON_AUTHOR_SEAT",
    "REASON_CALLBACK_FAILED",
    "REASON_DUPLICATE_PRINCIPAL",
    "REASON_DUPLICATE_SEAT",
    "REASON_EXECUTION_FAILED",
    "REASON_FIXER",
    "REASON_FIXER_SEAT",
    "REASON_NO_REVIEWERS",
    "REASON_SHARED_DIMENSION",
    "REASON_UNKNOWN_CLAIMS",
    "REASON_UNSIGNED_ATTESTATION",
    "ReviewRequest",
    "ReviewSession",
    "Reviewer",
    "ReviewerAdapter",
    "ReviewerConfig",
    "ReviewerError",
    "ReviewerExecutionError",
    "ReviewerOutcome",
    "ReviewerOutput",
    "ReviewerOutputError",
    "evaluate_independence",
    "orchestrate_review",
    "parse_reviewer_output",
    "reviewer_may_approve",
    "role_conflicts",
]