"""GitHub webhook parsing and check-run payloads.

The adapter is offline and deterministic.  It verifies the raw-body HMAC before
parsing, normalizes ``pull_request`` and ``merge_group`` webhooks into
:class:`~change_harness.hosts.host_contract.HostEvent`, and builds the
``change-harness/verdict`` check-run request.  It never calls GitHub.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .host_contract import (
    CHECK_NAME,
    Decision,
    HostEvent,
    body_digest,
    decision_external_id,
)

from .webhook import (
    GITHUB_SIGNATURE_HEADER,
    WebhookVerificationError,
    header_value,
    secret_bytes,
    verify_github_signature,
)

GITHUB_EVENT_HEADER = "X-GitHub-Event"
PULL_REQUEST_EVENT = "pull_request"
MERGE_GROUP_EVENT = "merge_group"
CHECK_RUN_NAME = CHECK_NAME

_REPOSITORY = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*"
)
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_MERGE_GROUP_REF = re.compile(
    r"^(?:refs/heads/)?gh-readonly-queue/(?P<base>.+)/"
    r"pr-(?P<number>[1-9][0-9]*)(?:-(?P<head>[0-9a-f]{40}))?$"
)
_CONCLUSIONS = {
    "pass": "success",
    "fail": "failure",
    "unknown": "action_required",
}


class GitHubWebhookError(ValueError):
    """A GitHub webhook or payload is not usable by the control plane."""


class GitHubHostAdapter:
    """Normalize GitHub webhooks and build check-run requests."""

    provider = "github"

    def __init__(
        self,
        webhook_secret: str | bytes,
        *,
        expected_repo: str,
    ) -> None:
        self._secret = secret_bytes(webhook_secret, "GitHub webhook secret")
        self._expected_repo = _repository_name(
            expected_repo, "expected_repo"
        )

    def verify(self, body: bytes, signature: str) -> None:
        verify_github_signature(self._secret, body, signature)

    def parse_event(
        self, headers: Mapping[str, str], body: bytes
    ) -> HostEvent:
        signature = header_value(headers, GITHUB_SIGNATURE_HEADER)
        if signature is None:
            raise WebhookVerificationError(
                "missing X-Hub-Signature-256 header"
            )
        self.verify(body, signature)
        raw_event = header_value(headers, GITHUB_EVENT_HEADER)
        if raw_event is None:
            raise GitHubWebhookError("missing X-GitHub-Event header")
        event_name = _text(raw_event, "X-GitHub-Event", max_length=100).casefold()
        payload = _json_object(body)
        if event_name == PULL_REQUEST_EVENT:
            return self._pull_request(payload, body)
        if event_name == MERGE_GROUP_EVENT:
            return self._merge_group(payload, body)
        raise GitHubWebhookError(f"unsupported GitHub event: {event_name}")

    def build_check_run(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        return _check_run_payload(event, decision)

    def build_status(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        return self.build_check_run(event, decision)

    def _pull_request(
        self, payload: Mapping[str, Any], body: bytes
    ) -> HostEvent:
        _text(payload.get("action"), "action")
        pull_request = _object(payload.get("pull_request"), "pull_request")
        number = _positive_int(
            pull_request.get("number", payload.get("number")),
            "pull_request.number",
        )
        repository = self._repository(payload)
        base = _object(pull_request.get("base"), "pull_request.base")
        head = _object(pull_request.get("head"), "pull_request.head")
        self._check_base_repository(base, repository)
        return HostEvent(
            provider=self.provider,
            repo=repository,
            change_id=str(number),
            base_sha=_sha(base.get("sha"), "pull_request.base.sha"),
            head_sha=_sha(head.get("sha"), "pull_request.head.sha"),
            actor=_actor(payload, pull_request),
            raw_digest=body_digest(body),
            labels=_labels(pull_request.get("labels")),
        )

    def _merge_group(
        self, payload: Mapping[str, Any], body: bytes
    ) -> HostEvent:
        _text(payload.get("action"), "action")
        group = _object(payload.get("merge_group"), "merge_group")
        repository = self._repository(payload)
        head_ref = _text(
            group.get("head_ref"), "merge_group.head_ref", max_length=512
        )
        base_branch, change_id = _merge_group_ref(head_ref)
        base_ref = group.get("base_ref")
        if base_ref is not None:
            rendered = _text(
                base_ref, "merge_group.base_ref", max_length=512
            )
            if rendered not in (
                f"refs/heads/{base_branch}",
                base_branch,
            ):
                raise GitHubWebhookError(
                    "merge_group.base_ref does not match the queue base ref"
                )
        return HostEvent(
            provider=self.provider,
            repo=repository,
            change_id=change_id,
            base_sha=_sha(group.get("base_sha"), "merge_group.base_sha"),
            head_sha=_sha(group.get("head_sha"), "merge_group.head_sha"),
            actor=_actor(payload, None),
            raw_digest=body_digest(body),
            labels=(),
        )

    def _repository(self, payload: Mapping[str, Any]) -> str:
        repository = _object(payload.get("repository"), "repository")
        full_name = _repository_name(
            repository.get("full_name"), "repository.full_name"
        )
        if full_name.casefold() != self._expected_repo.casefold():
            raise GitHubWebhookError(
                "repository does not match the configured expected repository"
            )
        return full_name

    def _check_base_repository(
        self, base: Mapping[str, Any], repository: str
    ) -> None:
        base_repository = base.get("repo")
        if base_repository is None:
            return
        mapping = _object(base_repository, "pull_request.base.repo")
        full_name = mapping.get("full_name")
        if full_name is None:
            return
        base_name = _repository_name(
            full_name, "pull_request.base.repo.full_name"
        )
        if base_name.casefold() != repository.casefold():
            raise GitHubWebhookError(
                "pull_request.base.repo does not match repository.full_name"
            )


def _json_object(body: bytes) -> Mapping[str, Any]:
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise GitHubWebhookError("webhook body must be raw bytes")
    try:
        payload = json.loads(bytes(body).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GitHubWebhookError("webhook body is not valid UTF-8 JSON") from None
    if not isinstance(payload, Mapping):
        raise GitHubWebhookError("webhook body must be a JSON object")
    return payload


def _object(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise GitHubWebhookError(f"{name} must be a JSON object")
    return value


def _text(value: object, name: str, *, max_length: int = 256) -> str:
    if not isinstance(value, str):
        raise GitHubWebhookError(f"{name} must be a string")
    text = value.strip()
    if not text:
        raise GitHubWebhookError(f"{name} must be a non-empty string")
    if len(text) > max_length:
        raise GitHubWebhookError(
            f"{name} must be at most {max_length} characters"
        )
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise GitHubWebhookError(f"{name} must not contain control characters")
    return text


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GitHubWebhookError(f"{name} must be a positive integer")
    return value


def _sha(value: object, name: str) -> str:
    text = _text(value, name, max_length=40)
    if _SHA.fullmatch(text) is None:
        raise GitHubWebhookError(
            f"{name} must be a 40-character hexadecimal SHA"
        )
    return text.lower()


def _repository_name(value: object, name: str) -> str:
    text = _text(value, name)
    if _REPOSITORY.fullmatch(text) is None:
        raise GitHubWebhookError(
            f"{name} must be a URL-safe repository path"
        )
    return text


def _actor(
    payload: Mapping[str, Any], pull_request: Mapping[str, Any] | None
) -> str:
    sender = payload.get("sender")
    if sender is not None:
        if not isinstance(sender, Mapping):
            raise GitHubWebhookError("sender must be a JSON object")
        login = sender.get("login")
        if login is not None:
            return _text(login, "sender.login", max_length=320)
    if pull_request is not None:
        user = pull_request.get("user")
        if user is not None:
            if not isinstance(user, Mapping):
                raise GitHubWebhookError(
                    "pull_request.user must be a JSON object"
                )
            login = user.get("login")
            if login is not None:
                return _text(login, "pull_request.user.login", max_length=320)
    raise GitHubWebhookError("webhook payload is missing an actor login")


def _labels(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise GitHubWebhookError(
            "pull_request.labels must be a sequence of objects"
        )
    labels: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, Mapping):
            raise GitHubWebhookError(
                f"pull_request.labels[{index}] must be a JSON object"
            )
        name = _text(
            item.get("name"),
            f"pull_request.labels[{index}].name",
            max_length=128,
        )
        if name not in labels:
            labels.append(name)
    return tuple(labels)


def _merge_group_ref(head_ref: str) -> tuple[str, str]:
    match = _MERGE_GROUP_REF.fullmatch(head_ref)
    if match is None:
        raise GitHubWebhookError(
            "merge_group.head_ref is not a "
            "gh-readonly-queue/<base>/pr-<n>[-<sha>] ref"
        )
    base_branch = match.group("base")
    if any(
        part in {"", ".", ".."} for part in base_branch.split("/")
    ):
        raise GitHubWebhookError(
            "merge_group.head_ref has an invalid queue base ref"
        )
    return base_branch, match.group("number")


def parse_event(
    headers: Mapping[str, str],
    body: bytes,
    secret: str | bytes,
    *,
    expected_repo: str,
) -> HostEvent:
    """Parse one GitHub webhook with a fresh adapter."""

    return GitHubHostAdapter(
        secret, expected_repo=expected_repo
    ).parse_event(headers, body)


def build_check_run(event: HostEvent, decision: Decision) -> dict[str, Any]:
    """Build a check-run request without needing the webhook secret."""

    return _check_run_payload(event, decision)


def _check_run_payload(
    event: HostEvent, decision: Decision
) -> dict[str, Any]:
    _require_types(event, decision, GitHubHostAdapter.provider)
    return {
        "name": decision.check_name,
        "head_sha": event.head_sha,
        "status": "completed",
        "conclusion": _CONCLUSIONS.get(
            decision.verdict, "action_required"
        ),
        "external_id": decision_external_id(event, decision),
        "output": {
            "title": f"{decision.check_name}: {decision.verdict}",
            "summary": _summary(event, decision),
        },
    }


def _summary(event: HostEvent, decision: Decision) -> str:
    lines = [
        f"verdict: {decision.verdict}",
        f"risk: {decision.risk}",
        f"repo: {event.repo}",
        f"base: {event.base_sha}",
        f"head: {event.head_sha}",
    ]
    if decision.tree_sha:
        lines.append(f"tree: {decision.tree_sha}")
    if decision.reasons:
        lines.append("reasons: " + " | ".join(decision.reasons))
    if decision.evidence_digests:
        lines.append("evidence: " + ", ".join(decision.evidence_digests))
    return "\n".join(lines)


def _require_types(
    event: HostEvent, decision: Decision, provider: str
) -> None:
    if not isinstance(event, HostEvent):
        raise GitHubWebhookError("event must be a HostEvent")
    if not isinstance(decision, Decision):
        raise GitHubWebhookError("decision must be a Decision")
    if event.provider != provider:
        raise GitHubWebhookError(
            f"event provider {event.provider!r} is not {provider!r}"
        )


__all__ = [
    "CHECK_RUN_NAME",
    "GITHUB_EVENT_HEADER",
    "MERGE_GROUP_EVENT",
    "PULL_REQUEST_EVENT",
    "GitHubHostAdapter",
    "GitHubWebhookError",
    "build_check_run",
    "parse_event",
]
