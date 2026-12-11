"""Read-only publication and publisher view models for the Remote UI.

The module is pure: it turns untrusted, injected provider data into bounded
view models that the HTML page and the JSON read API may render.  It performs
no I/O, never writes, and never exposes a raw mapping, request body, header,
token, key, or absolute path.

Only an explicit allowlist of fields is copied out of a provider value:
publication identities and digests, one publisher/check outcome, and recent
decision summaries.  Every value is normalized as text, a SHA/digest, a
boolean, or a bounded reason list.  A provider that claims another tenant or
repository fails closed with :class:`PublicationViewMismatch`; it is never
filtered into a cross-tenant view.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

UNKNOWN = "unknown"

_TENANT_KEYS = ("tenant_id", "tenant")
_TARGET_KEYS = ("repo", "repository", "project", "target")
_REQUEST_CONTAINER_KEYS = (
    "publications",
    "publication_requests",
    "requests",
    "recent_publications",
)
_REQUEST_KEYS = (
    "publication",
    "publication_request",
    "publication_request_status",
    "publication_status",
    "latest_publication",
    "request",
    "request_status",
)
_OUTCOME_CONTAINER_KEYS = (
    "publisher",
    "publisher_outcome",
    "publisher_result",
    "publisher_status",
    "publication_outcome",
    "check_outcome",
    "check",
)
_DECISION_CONTAINER_KEYS = (
    "decisions",
    "recent_decisions",
    "decision_history",
)
_DELIVERY_KEYS = ("delivery_id", "delivery", "idempotency_key")
_STATE_KEYS = ("state", "publication_state", "publication_status")
_STATUS_KEYS = (
    "status",
    "outcome",
    "result_status",
    "conclusion",
    "state",
)
_CHECK_NAME_KEYS = ("check_name", "check", "name")
_EVIDENCE_DIGEST_KEYS = (
    "evidence_digest",
    "evidence_bundle_digest",
    "evidence",
    "bundle_digest",
)
_PERMIT_DIGEST_KEYS = ("permit_digest", "permit", "permit_id")
_VERDICT_KEYS = ("verdict", "decision", "status", "outcome", "result")
_RISK_KEYS = ("risk", "risk_class")
_REASON_KEYS = ("reasons", "reason", "messages", "message")
_SEQ_KEYS = ("seq", "sequence")
_TIMESTAMP_KEYS = ("timestamp", "time", "created_at", "observed_at")
_ACTOR_KEYS = ("actor", "operator_id", "operator")
_ACTION_KEYS = ("action", "event")
_TARGET_TEXT_KEYS = ("target", "repo", "repository", "project")
_DIGEST_KEYS = ("digest", "chain_digest")

_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}\Z")
_REF_DIGEST_RE = re.compile(r"(?:sha256:)?[0-9a-f]{40,64}\Z")
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_TOKEN_VALUE_RE = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})"
)

_MAX_REQUESTS = 10
_MAX_DECISIONS = 20
_MAX_REASONS = 8


class PublicationViewMismatch(ValueError):
    """Injected publication data belongs to another tenant or repository."""


@dataclass(frozen=True)
class UIPublicationRequest:
    """One read-only publication request row."""

    delivery_id: str = ""
    state: str = UNKNOWN
    provider: str = ""
    repo: str = ""
    change_id: str = ""
    base_sha: str = ""
    head_sha: str = ""
    tree_sha: str = ""
    policy_digest: str = ""
    evidence_digest: str = ""
    permit_digest: str = ""
    created_at: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "delivery_id": self.delivery_id,
            "state": self.state,
            "provider": self.provider,
            "repo": self.repo,
            "change_id": self.change_id,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "tree_sha": self.tree_sha,
            "policy_digest": self.policy_digest,
            "evidence_digest": self.evidence_digest,
            "permit_digest": self.permit_digest,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class UIPublisherOutcome:
    """One read-only publisher/check outcome."""

    published: bool = False
    status: str = UNKNOWN
    check_name: str = ""
    reasons: tuple[str, ...] = ()
    evidence_digest: str = ""
    permit_digest: str = ""
    idempotent_replay: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "published": self.published,
            "status": self.status,
            "check_name": self.check_name,
            "reasons": list(self.reasons),
            "evidence_digest": self.evidence_digest,
            "permit_digest": self.permit_digest,
            "idempotent_replay": self.idempotent_replay,
        }


@dataclass(frozen=True)
class UIDecision:
    """One recent read-only gate/publisher decision summary."""

    seq: str = ""
    timestamp: str = ""
    actor: str = ""
    action: str = ""
    verdict: str = ""
    risk: str = ""
    check_name: str = ""
    target: str = ""
    evidence_digest: str = ""
    permit_digest: str = ""
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "seq": self.seq,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "action": self.action,
            "verdict": self.verdict,
            "risk": self.risk,
            "check_name": self.check_name,
            "target": self.target,
            "evidence_digest": self.evidence_digest,
            "permit_digest": self.permit_digest,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class UIPublicationView:
    """All read-only publication data rendered by one page or JSON response."""

    requests: tuple[UIPublicationRequest, ...] = ()
    outcome: UIPublisherOutcome | None = None
    decisions: tuple[UIDecision, ...] = ()

    @property
    def latest(self) -> UIPublicationRequest | None:
        return self.requests[0] if self.requests else None

    @property
    def evidence_digest(self) -> str:
        if self.outcome is not None and self.outcome.evidence_digest:
            return self.outcome.evidence_digest
        return self.latest.evidence_digest if self.latest is not None else ""

    @property
    def permit_digest(self) -> str:
        if self.outcome is not None and self.outcome.permit_digest:
            return self.outcome.permit_digest
        return self.latest.permit_digest if self.latest is not None else ""

    def to_dict(self) -> dict[str, object]:
        return {
            "publication": (
                None if self.latest is None else self.latest.to_dict()
            ),
            "publications": [item.to_dict() for item in self.requests],
            "publisher": (
                None if self.outcome is None else self.outcome.to_dict()
            ),
            "digests": {
                "evidence": self.evidence_digest,
                "permit": self.permit_digest,
            },
            "decisions": [item.to_dict() for item in self.decisions],
        }


def _value(source: object, keys: tuple[str, ...]) -> object | None:
    if isinstance(source, Mapping):
        for key in keys:
            if key in source and source[key] is not None:
                return source[key]
        return None
    for key in keys:
        try:
            value = getattr(source, key)
        except AttributeError:
            continue
        if value is not None:
            return value
    return None


def _mapping(source: object) -> Mapping[object, object] | None:
    if isinstance(source, Mapping):
        return source
    to_dict = getattr(source, "to_dict", None)
    if callable(to_dict):
        try:
            converted = to_dict()
        except Exception:
            return None
        if isinstance(converted, Mapping):
            return converted
    return None


def _candidate(source: object) -> Mapping[object, object] | None:
    converted = _mapping(source)
    if converted is not None:
        return converted
    if source is None or isinstance(source, (str, bytes, bytearray)):
        return None
    if isinstance(source, (list, tuple, set, frozenset)):
        return None
    if callable(source):
        return None
    try:
        return {
            name: value
            for name in dir(source)
            if not name.startswith("_")
            and (value := getattr(source, name, None)) is not None
            and not callable(value)
        }
    except Exception:
        return None


def _sequence(source: object) -> Sequence[object]:
    if source is None or isinstance(source, (str, bytes, bytearray, Mapping)):
        return ()
    if isinstance(source, (list, tuple)):
        return source
    if isinstance(source, (set, frozenset)):
        return tuple(source)
    return ()


def _status(value: object) -> str:
    if isinstance(value, Mapping):
        for key in ("status", "state", "result", "value", "outcome"):
            candidate = value.get(key)
            if candidate is not None:
                value = candidate
                break
        else:
            return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (str, int, float)):
        return str(value)
    return ""


def _boolean(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().casefold() in {
            "1",
            "true",
            "yes",
            "on",
            "published",
            "success",
        }
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 1
    return False


def _digest(value: object) -> str:
    if not isinstance(value, str):
        return ""
    candidate = value.strip()
    if _DIGEST_RE.fullmatch(candidate) or _REF_DIGEST_RE.fullmatch(candidate):
        return candidate
    return ""


def _has_secret_material(value: str) -> bool:
    return bool(
        _PRIVATE_KEY_RE.search(value) or _TOKEN_VALUE_RE.search(value)
    )


def _clean(
    value: object,
    text: Callable[..., str],
    *,
    max_length: int = 200,
) -> str:
    if value is None or not isinstance(value, (str, int, float, bool)):
        return ""
    rendered = text(value, max_length=max_length)
    if _has_secret_material(rendered):
        return "[redacted]"
    return rendered


def _reasons(value: object, text: Callable[..., str]) -> tuple[str, ...]:
    if isinstance(value, str):
        candidates: Sequence[object] = (value,)
    elif isinstance(value, Mapping):
        reason = _value(value, _REASON_KEYS)
        candidates = () if reason is None else (reason,)
    else:
        candidates = _sequence(value)
    reasons: list[str] = []
    for candidate in candidates[:_MAX_REASONS]:
        if isinstance(candidate, Mapping):
            candidate = _value(candidate, _REASON_KEYS)
        cleaned = _clean(candidate, text, max_length=300)
        if cleaned and cleaned not in reasons:
            reasons.append(cleaned)
    return tuple(reasons)


def _validate_scope(
    source: object,
    *,
    tenant_id: str,
    repo: str,
    target_keys: tuple[str, ...] = _TARGET_KEYS,
) -> None:
    if source is None:
        return
    tenant = _value(source, _TENANT_KEYS)
    if tenant is not None and tenant != tenant_id:
        raise PublicationViewMismatch(
            "publication data does not match the tenant binding"
        )
    target = _value(source, target_keys)
    if target is not None and target != repo:
        raise PublicationViewMismatch(
            "publication data does not match the tenant binding"
        )


def _request_like(source: object) -> bool:
    if not isinstance(source, Mapping):
        source = _candidate(source)
        if source is None:
            return False
    if any(
        _value(source, keys) is not None
        for keys in (
            _DELIVERY_KEYS,
            ("change_id", "base_sha", "head_sha", "tree_sha"),
            ("policy_digest",),
        )
    ):
        return True
    return (
        _value(source, _STATE_KEYS) is not None
        and _value(
            source, _EVIDENCE_DIGEST_KEYS + _PERMIT_DIGEST_KEYS
        )
        is not None
    )


def _outcome_like(source: object) -> bool:
    if not isinstance(source, Mapping):
        source = _candidate(source)
        if source is None:
            return False
    return (
        _value(source, ("published",)) is not None
        or _value(source, ("check_name", "reasons", "result")) is not None
        or _value(
            source, ("status", "outcome", "result_status", "conclusion")
        )
        is not None
    )


def _publication_request(
    source: object,
    text: Callable[..., str],
) -> UIPublicationRequest | None:
    data = _candidate(source)
    if data is None:
        return None
    result = UIPublicationRequest(
        delivery_id=_clean(_value(data, _DELIVERY_KEYS), text, max_length=200),
        state=(
            _clean(
                _status(_value(data, _STATE_KEYS)), text, max_length=40
            )
            or UNKNOWN
        ),
        provider=_clean(
            _value(data, ("provider", "host")), text, max_length=40
        ),
        repo=_clean(
            _value(data, ("repo", "repository", "project")),
            text,
            max_length=200,
        ),
        change_id=_clean(
            _value(data, ("change_id", "change", "pr", "pull_request")),
            text,
            max_length=200,
        ),
        base_sha=_digest(_value(data, ("base_sha", "base"))),
        head_sha=_digest(_value(data, ("head_sha", "head"))),
        tree_sha=_digest(_value(data, ("tree_sha", "tree", "result_tree_sha"))),
        policy_digest=_digest(_value(data, ("policy_digest", "policy"))),
        evidence_digest=_digest(_value(data, _EVIDENCE_DIGEST_KEYS)),
        permit_digest=_digest(_value(data, _PERMIT_DIGEST_KEYS)),
        created_at=_clean(
            _value(data, _TIMESTAMP_KEYS), text, max_length=80
        ),
    )
    if not any(result.to_dict().values()):
        return None
    return result


def _publication_requests(
    source: object,
    text: Callable[..., str],
    *,
    tenant_id: str,
    repo: str,
) -> tuple[UIPublicationRequest, ...]:
    if source is None:
        return ()
    _validate_scope(source, tenant_id=tenant_id, repo=repo)
    if isinstance(source, (list, tuple)):
        candidates: Sequence[object] = source
    else:
        containers = _value(source, _REQUEST_CONTAINER_KEYS)
        candidates = _sequence(containers)
        if not candidates:
            single = _value(source, _REQUEST_KEYS)
            if single is not None:
                candidates = (single,)
            elif _request_like(source):
                candidates = (source,)
    rows: list[UIPublicationRequest] = []
    for candidate in candidates[:_MAX_REQUESTS]:
        _validate_scope(candidate, tenant_id=tenant_id, repo=repo)
        row = _publication_request(candidate, text)
        if row is not None:
            rows.append(row)
    return tuple(rows)


def _publisher_outcome(
    source: object,
    text: Callable[..., str],
    *,
    tenant_id: str,
    repo: str,
) -> UIPublisherOutcome | None:
    if source is None:
        return None
    _validate_scope(source, tenant_id=tenant_id, repo=repo)
    candidate = _value(source, _OUTCOME_CONTAINER_KEYS)
    if candidate is None and _outcome_like(source):
        candidate = source
    if candidate is None:
        return None
    _validate_scope(candidate, tenant_id=tenant_id, repo=repo)
    data = _candidate(candidate)
    if data is None:
        return None
    nested = _value(data, ("result", "check", "status_payload"))
    nested_data = _candidate(nested) if nested is not None else None
    reason_value = _value(data, _REASON_KEYS)
    if reason_value is None:
        reason_value = _value(data, ("error",))
    if nested_data is not None:
        if _value(data, _EVIDENCE_DIGEST_KEYS) is None:
            evidence = _value(nested_data, _EVIDENCE_DIGEST_KEYS)
        else:
            evidence = _value(data, _EVIDENCE_DIGEST_KEYS)
        if _value(data, _PERMIT_DIGEST_KEYS) is None:
            permit = _value(nested_data, _PERMIT_DIGEST_KEYS)
        else:
            permit = _value(data, _PERMIT_DIGEST_KEYS)
        check = _value(data, _CHECK_NAME_KEYS)
        if check is None:
            check = _value(nested_data, _CHECK_NAME_KEYS)
        status = _value(data, _STATUS_KEYS)
        if status is None:
            status = _value(nested_data, _STATUS_KEYS)
    else:
        evidence = _value(data, _EVIDENCE_DIGEST_KEYS)
        permit = _value(data, _PERMIT_DIGEST_KEYS)
        check = _value(data, _CHECK_NAME_KEYS)
        status = _value(data, _STATUS_KEYS)
    result = UIPublisherOutcome(
        published=_boolean(_value(data, ("published", "ok"))),
        status=(
            _clean(_status(status), text, max_length=40) or UNKNOWN
        ),
        check_name=_clean(check, text, max_length=128),
        reasons=_reasons(reason_value, text),
        evidence_digest=_digest(evidence),
        permit_digest=_digest(permit),
        idempotent_replay=_boolean(
            _value(data, ("idempotent_replay", "replayed"))
        ),
    )
    if not any(
        (
            result.published,
            result.check_name,
            result.reasons,
            result.evidence_digest,
            result.permit_digest,
        )
    ) and result.status == UNKNOWN:
        return None
    return result


def _decision(
    source: object,
    text: Callable[..., str],
) -> UIDecision | None:
    data = _candidate(source)
    if data is None:
        return None
    result = UIDecision(
        seq=_clean(_value(data, _SEQ_KEYS), text, max_length=32),
        timestamp=_clean(
            _value(data, _TIMESTAMP_KEYS), text, max_length=80
        ),
        actor=_clean(_value(data, _ACTOR_KEYS), text, max_length=120),
        action=_clean(_value(data, _ACTION_KEYS), text, max_length=120),
        verdict=_clean(
            _status(_value(data, _VERDICT_KEYS)), text, max_length=120
        ),
        risk=_clean(_value(data, _RISK_KEYS), text, max_length=40),
        check_name=_clean(
            _value(data, _CHECK_NAME_KEYS), text, max_length=128
        ),
        target=_clean(
            _value(data, _TARGET_TEXT_KEYS), text, max_length=200
        ),
        evidence_digest=_digest(
            _value(data, _EVIDENCE_DIGEST_KEYS + _DIGEST_KEYS)
        ),
        permit_digest=_digest(_value(data, _PERMIT_DIGEST_KEYS)),
        reasons=_reasons(_value(data, _REASON_KEYS), text),
    )
    if not any(result.to_dict().values()):
        return None
    return result


def _decisions(
    source: object,
    text: Callable[..., str],
    *,
    tenant_id: str,
    repo: str,
) -> tuple[UIDecision, ...]:
    if source is None:
        return ()
    _validate_scope(
        source,
        tenant_id=tenant_id,
        repo=repo,
        target_keys=("repo", "repository", "project"),
    )
    if isinstance(source, (list, tuple)):
        values: Sequence[object] = source
    else:
        values = _sequence(_value(source, _DECISION_CONTAINER_KEYS))
    rows: list[UIDecision] = []
    for candidate in values[:_MAX_DECISIONS]:
        _validate_scope(
            candidate,
            tenant_id=tenant_id,
            repo=repo,
            target_keys=("repo", "repository", "project"),
        )
        row = _decision(candidate, text)
        if row is not None:
            rows.append(row)
    return tuple(rows)


def build_publication_view(
    publication_source: object,
    publisher_source: object,
    decision_source: object,
    *,
    tenant_id: str,
    repo: str,
    text: Callable[..., str],
) -> UIPublicationView:
    """Build a sanitized publication view from injected provider values."""

    return UIPublicationView(
        requests=_publication_requests(
            publication_source,
            text,
            tenant_id=tenant_id,
            repo=repo,
        ),
        outcome=_publisher_outcome(
            publisher_source,
            text,
            tenant_id=tenant_id,
            repo=repo,
        ),
        decisions=_decisions(
            decision_source,
            text,
            tenant_id=tenant_id,
            repo=repo,
        ),
    )


__all__ = [
    "PublicationViewMismatch",
    "UIDecision",
    "UIPublicationRequest",
    "UIPublicationView",
    "UIPublisherOutcome",
    "UNKNOWN",
    "build_publication_view",
]
