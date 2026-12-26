"""GitLab webhook parsing and commit-status payloads.

The adapter is offline and deterministic.  It verifies ``X-Gitlab-Token``,
normalizes merge-request webhooks into
:class:`~change_harness.hosts.host_contract.HostEvent`, and builds the
``change-harness/verdict`` commit-status request.  It never calls GitLab.
"""

from __future__ import annotations

import json
import re
import urllib.parse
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
    GITLAB_TOKEN_HEADER,
    WebhookVerificationError,
    header_value,
    secret_bytes,
    verify_gitlab_token,
)

GITLAB_EVENT_HEADER = "X-Gitlab-Event"
MERGE_REQUEST_KIND = "merge_request"
COMMIT_STATUS_NAME = CHECK_NAME

_REPOSITORY = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)+"
)
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_MERGE_REQUEST_EVENTS = frozenset(
    {"merge request hook", "merge_request_hook"}
)
_MERGE_REQUEST_ACTIONS = frozenset({"open", "update", "reopen"})
_IGNORED_MERGE_REQUEST_ACTIONS = frozenset(
    {"close", "merge", "approved", "unapproved"}
)
_STATES = {
    "pass": "success",
    "fail": "failed",
    "unknown": "failed",
}
_DEFAULT_UNKNOWN_STATE = "failed"
_MAX_TARGET_URL = 255


class GitLabWebhookError(ValueError):
    """A GitLab webhook or payload is not usable by the control plane."""


class GitLabIgnoredEvent(GitLabWebhookError):
    """A verified GitLab lifecycle event that must be acknowledged without status write."""

    def __init__(self, action: str) -> None:
        self.action = action
        super().__init__(f"ignored GitLab merge request action: {action}")


class GitLabHostAdapter:
    """Normalize GitLab merge-request webhooks and build commit statuses."""

    provider = "gitlab"

    def __init__(
        self,
        webhook_token: str | bytes,
        *,
        expected_project: str,
        target_url: str | None = None,
        target_url_prefix: str | None = None,
    ) -> None:
        self._token = secret_bytes(webhook_token, "GitLab webhook token")
        self._expected_project = _repository_name(
            expected_project, "expected_project"
        )
        self._target_url = (
            None if target_url is None else _target_url(target_url)
        )
        self._target_url_prefix = (
            None
            if target_url_prefix is None
            else _absolute_url_prefix(target_url_prefix)
        )

    def verify(self, token: str) -> None:
        verify_gitlab_token(self._token, token)

    def parse_event(
        self, headers: Mapping[str, str], body: bytes
    ) -> HostEvent:
        token = header_value(headers, GITLAB_TOKEN_HEADER)
        if token is None:
            raise WebhookVerificationError("missing X-Gitlab-Token header")
        self.verify(token)
        raw_event = header_value(headers, GITLAB_EVENT_HEADER)
        if raw_event is None:
            raise GitLabWebhookError("missing X-Gitlab-Event header")
        event_name = _text(raw_event, "X-Gitlab-Event", max_length=100).casefold()
        if event_name not in _MERGE_REQUEST_EVENTS:
            raise GitLabWebhookError(
                f"unsupported GitLab event: {event_name}"
            )
        payload = _json_object(body)
        kind = _text(payload.get("object_kind"), "object_kind", max_length=64)
        if kind.casefold() != MERGE_REQUEST_KIND:
            raise GitLabWebhookError("webhook is not a merge_request event")
        return self._merge_request(payload, body)

    def build_commit_status(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        target_url: str | None = None,
    ) -> dict[str, Any]:
        chosen = self._target_url if target_url is None else target_url
        return _commit_status_payload(
            event,
            decision,
            target_url=chosen,
            target_url_prefix=self._target_url_prefix,
        )

    def build_status(
        self,
        event: HostEvent,
        decision: Decision,
        *,
        target_url: str | None = None,
    ) -> dict[str, Any]:
        return self.build_commit_status(
            event, decision, target_url=target_url
        )

    def _merge_request(
        self, payload: Mapping[str, Any], body: bytes
    ) -> HostEvent:
        project = _object(payload.get("project"), "project")
        repository = _repository_name(
            project.get("path_with_namespace"), "project.path_with_namespace"
        )
        if repository.casefold() != self._expected_project.casefold():
            raise GitLabWebhookError(
                "project does not match the configured expected project"
            )
        attributes = _object(
            payload.get("object_attributes"), "object_attributes"
        )
        iid = _positive_int(attributes.get("iid"), "object_attributes.iid")
        _merge_request_action(attributes.get("action"))
        diff_refs = _object(
            attributes.get("diff_refs"), "object_attributes.diff_refs"
        )
        base_sha = _sha(diff_refs.get("base_sha"), "diff_refs.base_sha")
        head_sha = _sha(diff_refs.get("head_sha"), "diff_refs.head_sha")
        _check_last_commit(attributes.get("last_commit"), head_sha)
        labels = payload.get("labels")
        if labels is None:
            labels = attributes.get("labels")
        return HostEvent(
            provider=self.provider,
            repo=repository,
            change_id=str(iid),
            base_sha=base_sha,
            head_sha=head_sha,
            actor=_actor(payload),
            raw_digest=body_digest(body),
            labels=_labels(labels),
        )


def parse_event(
    headers: Mapping[str, str],
    body: bytes,
    token: str | bytes,
    *,
    expected_project: str,
) -> HostEvent:
    """Parse one GitLab webhook with a fresh adapter."""

    return GitLabHostAdapter(
        token, expected_project=expected_project
    ).parse_event(headers, body)


def build_commit_status(
    event: HostEvent,
    decision: Decision,
    *,
    target_url: str | None = None,
    target_url_prefix: str | None = None,
) -> dict[str, Any]:
    """Build a commit-status request without needing the webhook token."""

    return _commit_status_payload(
        event,
        decision,
        target_url=target_url,
        target_url_prefix=target_url_prefix,
    )


def _commit_status_payload(
    event: HostEvent,
    decision: Decision,
    *,
    target_url: str | None = None,
    target_url_prefix: str | None = None,
) -> dict[str, Any]:
    _require_types(event, decision, GitLabHostAdapter.provider)
    if target_url is not None:
        chosen_target = _target_url(target_url)
    elif target_url_prefix is not None:
        chosen_target = target_url_prefix.rstrip("/") + _default_target_url(event)
    else:
        chosen_target = _default_target_url(event)
    return {
        "name": decision.check_name,
        "state": _STATES.get(decision.verdict, _DEFAULT_UNKNOWN_STATE),
        "sha": event.head_sha,
        "target_url": chosen_target,
        "description": _description(event, decision),
    }


def _json_object(body: bytes) -> Mapping[str, Any]:
    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise GitLabWebhookError("webhook body must be raw bytes")
    try:
        payload = json.loads(bytes(body).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GitLabWebhookError("webhook body is not valid UTF-8 JSON") from None
    if not isinstance(payload, Mapping):
        raise GitLabWebhookError("webhook body must be a JSON object")
    return payload


def _object(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise GitLabWebhookError(f"{name} must be a JSON object")
    return value


def _text(value: object, name: str, *, max_length: int = 256) -> str:
    if not isinstance(value, str):
        raise GitLabWebhookError(f"{name} must be a string")
    text = value.strip()
    if not text:
        raise GitLabWebhookError(f"{name} must be a non-empty string")
    if len(text) > max_length:
        raise GitLabWebhookError(
            f"{name} must be at most {max_length} characters"
        )
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise GitLabWebhookError(f"{name} must not contain control characters")
    return text


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise GitLabWebhookError(f"{name} must be a positive integer")
    return value


def _sha(value: object, name: str) -> str:
    text = _text(value, name, max_length=40)
    if _SHA.fullmatch(text) is None:
        raise GitLabWebhookError(
            f"{name} must be a 40-character hexadecimal SHA"
        )
    return text.lower()


def _repository_name(value: object, name: str) -> str:
    text = _text(value, name)
    if _REPOSITORY.fullmatch(text) is None:
        raise GitLabWebhookError(
            f"{name} must be a URL-safe repository path"
        )
    return text


def _actor(payload: Mapping[str, Any]) -> str:
    user = payload.get("user")
    if not isinstance(user, Mapping):
        raise GitLabWebhookError("webhook payload is missing a user object")
    for key in ("username", "name"):
        value = user.get(key)
        if value is not None:
            return _text(value, f"user.{key}", max_length=320)
    raise GitLabWebhookError("webhook payload is missing a user identity")


def _labels(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise GitLabWebhookError("labels must be a sequence")
    labels: list[str] = []
    for index, item in enumerate(value):
        if isinstance(item, str):
            name = _text(item, f"labels[{index}]", max_length=128)
        elif isinstance(item, Mapping):
            name = _text(
                item.get("title", item.get("name")),
                f"labels[{index}]",
                max_length=128,
            )
        else:
            raise GitLabWebhookError(
                f"labels[{index}] must be a string or a JSON object"
            )
        if name not in labels:
            labels.append(name)
    return tuple(labels)


def _merge_request_action(value: object) -> str:
    action = _text(
        value, "object_attributes.action", max_length=32
    ).casefold()
    if action in _IGNORED_MERGE_REQUEST_ACTIONS:
        raise GitLabIgnoredEvent(action)
    if action not in _MERGE_REQUEST_ACTIONS:
        raise GitLabWebhookError(
            f"unsupported GitLab merge request action: {action}"
        )
    return action


def _target_url(value: object) -> str:
    text = _text(value, "target_url", max_length=_MAX_TARGET_URL)
    if any(char.isspace() for char in text):
        raise GitLabWebhookError("target_url must not contain whitespace")
    if text.startswith("//"):
        raise GitLabWebhookError(
            "target_url must be an absolute HTTP(S) URL or a local path"
        )
    parts = urllib.parse.urlsplit(text)
    if parts.scheme:
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise GitLabWebhookError(
                "target_url must be an absolute HTTP(S) URL or a local path"
            )
        if parts.username is not None or parts.password is not None:
            raise GitLabWebhookError(
                "target_url must not embed credentials"
            )
        return text
    if not text.startswith("/"):
        raise GitLabWebhookError(
            "target_url must be an absolute HTTP(S) URL or a local path"
        )
    return text


def _absolute_url_prefix(value: object) -> str:
    text = _text(value, "target_url_prefix", max_length=_MAX_TARGET_URL)
    parts = urllib.parse.urlsplit(text)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.netloc
        or parts.username is not None
        or parts.password is not None
        or parts.query
        or parts.fragment
        or parts.path not in {"", "/"}
    ):
        raise GitLabWebhookError(
            "target_url_prefix must be an absolute HTTP(S) origin"
        )
    return text.rstrip("/")


def _default_target_url(event: HostEvent) -> str:
    repository = "/".join(
        urllib.parse.quote(part, safe="") for part in event.repo.split("/")
    )
    change = urllib.parse.quote(event.change_id, safe="")
    return _target_url(
        f"/{repository}/-/merge_requests/{change}"
    )


def _check_last_commit(value: object, head_sha: str) -> None:
    if value is None:
        return
    if not isinstance(value, Mapping):
        raise GitLabWebhookError(
            "object_attributes.last_commit must be a JSON object"
        )
    last_id = value.get("id")
    if last_id is None:
        return
    last_sha = _sha(last_id, "object_attributes.last_commit.id")
    if last_sha != head_sha:
        raise GitLabWebhookError(
            "object_attributes.last_commit.id does not match diff_refs.head_sha"
        )


def _description(event: HostEvent, decision: Decision) -> str:
    text = (
        f"{decision.verdict} ({decision.risk}) "
        f"{decision_external_id(event, decision)}"
    )
    if decision.reasons:
        text += ": " + "; ".join(decision.reasons)
    return text[:255]


def _require_types(
    event: HostEvent, decision: Decision, provider: str
) -> None:
    if not isinstance(event, HostEvent):
        raise GitLabWebhookError("event must be a HostEvent")
    if not isinstance(decision, Decision):
        raise GitLabWebhookError("decision must be a Decision")
    if event.provider != provider:
        raise GitLabWebhookError(
            f"event provider {event.provider!r} is not {provider!r}"
        )


__all__ = [
    "COMMIT_STATUS_NAME",
    "GITLAB_EVENT_HEADER",
    "MERGE_REQUEST_KIND",
    "GitLabHostAdapter",
    "GitLabIgnoredEvent",
    "GitLabWebhookError",
    "build_commit_status",
    "parse_event",
]
