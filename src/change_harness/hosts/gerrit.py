"""Gerrit patchset parsing and Verified-label payloads.

The adapter is offline and deterministic.  It parses Gerrit stream-event or
hook ``patchset-created`` data into
:class:`~change_harness.hosts.host_contract.HostEvent` and builds a review input that
sets the ``Verified`` label.  It never calls Gerrit and never submits a change.

Authenticity boundary: Gerrit provides no webhook HMAC or shared-token header
for this adapter.  It validates event shape, not origin.  The control plane
must feed it only data received through an authenticated, access-controlled
channel (a Gerrit SSH ``stream-events`` session or a trusted hook runner) and
must not expose this parser directly to untrusted HTTP input.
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
    document_digest,
)

PATCHSET_CREATED = "patchset-created"
VERIFIED_LABEL = "Verified"
REVIEW_TAG = "change-harness"

_REPOSITORY = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*"
)
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,63}")
_LABEL_VALUES = {"pass": "+1", "fail": "-1", "unknown": "0"}


class GerritWebhookError(ValueError):
    """A Gerrit event or payload is not usable by the control plane."""


class GerritHostAdapter:
    """Normalize Gerrit patchsets and build Verified-label review payloads."""

    provider = "gerrit"

    def __init__(
        self,
        *,
        expected_project: str,
        label: str = VERIFIED_LABEL,
    ) -> None:
        self._expected_project = _repository_name(
            expected_project, "expected_project"
        )
        self._label = _label_name(label)

    def parse_event(
        self,
        headers: Mapping[str, str] | None,
        body: bytes | str | Mapping[str, Any],
    ) -> HostEvent:
        if headers is not None and not isinstance(headers, Mapping):
            raise GerritWebhookError("headers must be a mapping or None")
        payload = _payload(body)
        raw_digest = _payload_digest(body)
        event_type = payload.get("type")
        if event_type is not None:
            kind = _text(event_type, "type", max_length=100)
            if kind != PATCHSET_CREATED:
                raise GerritWebhookError(
                    f"unsupported Gerrit event type: {kind}"
                )
        change = _object(payload.get("change"), "change")
        patch_set = _object(payload.get("patchSet"), "patchSet")
        repository = _repository_name(change.get("project"), "change.project")
        if repository != self._expected_project:
            raise GerritWebhookError(
                "change.project does not match the configured expected project"
            )
        change_id = _gerrit_change_id(change.get("id"))
        head_sha = _sha(
            patch_set.get("revision", patch_set.get("commit")),
            "patchSet.revision",
        )
        return HostEvent(
            provider=self.provider,
            repo=repository,
            change_id=change_id,
            base_sha=_base_sha(payload, change, patch_set),
            head_sha=head_sha,
            actor=_actor(change, patch_set),
            raw_digest=raw_digest,
            labels=_labels(payload, change),
        )

    def build_verified_label(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        return _verified_label_payload(
            event, decision, self._label
        )

    def build_status(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        return self.build_verified_label(event, decision)


def parse_event(
    headers: Mapping[str, str] | None,
    body: bytes | str | Mapping[str, Any],
    *,
    expected_project: str,
    label: str = VERIFIED_LABEL,
) -> HostEvent:
    """Parse one Gerrit patchset event with a fresh adapter.

    The caller is responsible for delivering only authenticated Gerrit stream
    or hook data; this adapter does not verify event origin.
    """

    return GerritHostAdapter(
        expected_project=expected_project, label=label
    ).parse_event(headers, body)


def build_verified_label(
    event: HostEvent,
    decision: Decision,
    *,
    label: str = VERIFIED_LABEL,
) -> dict[str, Any]:
    """Build a Verified-label review request without contacting Gerrit."""

    return _verified_label_payload(event, decision, _label_name(label))


def _verified_label_payload(
    event: HostEvent, decision: Decision, label: str
) -> dict[str, Any]:
    _require_types(event, decision, GerritHostAdapter.provider)
    return {
        "labels": {label: _LABEL_VALUES.get(decision.verdict, "0")},
        "message": _message(event, decision),
        "tag": REVIEW_TAG,
    }


def _payload(body: bytes | str | Mapping[str, Any]) -> Mapping[str, Any]:
    if isinstance(body, Mapping):
        return body
    if isinstance(body, str):
        raw = body.encode("utf-8")
    elif isinstance(body, (bytes, bytearray, memoryview)):
        raw = bytes(body)
    else:
        raise GerritWebhookError(
            "event data must be bytes, a string, or a mapping"
        )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GerritWebhookError(
            "event data is not valid UTF-8 JSON"
        ) from None
    if not isinstance(payload, Mapping):
        raise GerritWebhookError("event data must be a JSON object")
    return payload


def _payload_digest(body: bytes | str | Mapping[str, Any]) -> str:
    if isinstance(body, Mapping):
        return document_digest(body)
    if isinstance(body, str):
        return body_digest(body.encode("utf-8"))
    if isinstance(body, (bytes, bytearray, memoryview)):
        return body_digest(bytes(body))
    raise GerritWebhookError(
        "event data must be bytes, a string, or a mapping"
    )


def _object(value: object, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise GerritWebhookError(f"{name} must be a JSON object")
    return value


def _text(value: object, name: str, *, max_length: int = 256) -> str:
    if not isinstance(value, str):
        raise GerritWebhookError(f"{name} must be a string")
    text = value.strip()
    if not text:
        raise GerritWebhookError(f"{name} must be a non-empty string")
    if len(text) > max_length:
        raise GerritWebhookError(
            f"{name} must be at most {max_length} characters"
        )
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise GerritWebhookError(f"{name} must not contain control characters")
    return text


def _sha(value: object, name: str) -> str:
    text = _text(value, name, max_length=40)
    if _SHA.fullmatch(text) is None:
        raise GerritWebhookError(
            f"{name} must be a 40-character hexadecimal SHA"
        )
    return text.lower()


def _repository_name(value: object, name: str) -> str:
    text = _text(value, name)
    if _REPOSITORY.fullmatch(text) is None:
        raise GerritWebhookError(
            f"{name} must be a URL-safe repository path"
        )
    return text


def _label_name(value: object) -> str:
    text = _text(value, "label", max_length=64)
    if _LABEL.fullmatch(text) is None:
        raise GerritWebhookError("label must be a URL-safe Gerrit label name")
    return text


def _gerrit_change_id(value: object) -> str:
    text = _text(value, "change.id")
    change_id = text.rsplit("~", 1)[-1].strip()
    if not change_id:
        raise GerritWebhookError("change.id does not contain a Change-Id")
    return change_id


def _base_sha(
    payload: Mapping[str, Any],
    change: Mapping[str, Any],
    patch_set: Mapping[str, Any],
) -> str:
    parents = patch_set.get("parents")
    if parents is not None:
        if isinstance(parents, (str, bytes)) or not isinstance(
            parents, Sequence
        ):
            raise GerritWebhookError(
                "patchSet.parents must be a sequence of commits"
            )
        if parents:
            first = parents[0]
            if isinstance(first, Mapping):
                first = first.get("commit", first.get("revision"))
            return _sha(first, "patchSet.parents[0]")
    for source, key, name in (
        (payload, "base_sha", "base_sha"),
        (patch_set, "base_sha", "patchSet.base_sha"),
        (change, "base_sha", "change.base_sha"),
    ):
        value = source.get(key)
        if value is not None:
            return _sha(value, name)
    raise GerritWebhookError(
        "patchset-created data must identify base_sha via "
        "patchSet.parents[0] or an explicit base_sha"
    )


def _actor(
    change: Mapping[str, Any], patch_set: Mapping[str, Any]
) -> str:
    for container, name in (
        (patch_set.get("uploader"), "patchSet.uploader"),
        (change.get("owner"), "change.owner"),
    ):
        if container is None:
            continue
        if not isinstance(container, Mapping):
            raise GerritWebhookError(f"{name} must be a JSON object")
        for key in ("username", "email", "name"):
            value = container.get(key)
            if value is not None:
                return _text(value, f"{name}.{key}", max_length=320)
    raise GerritWebhookError("event data is missing an uploader identity")


def _labels(
    payload: Mapping[str, Any], change: Mapping[str, Any]
) -> tuple[str, ...]:
    value = payload.get("labels")
    if value is None:
        value = change.get("labels")
    if value is None:
        return ()
    if isinstance(value, Mapping):
        items: Sequence[Any] = list(value)
    elif isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise GerritWebhookError("labels must be a mapping or a sequence")
    else:
        items = value
    labels: list[str] = []
    for index, item in enumerate(items):
        if isinstance(item, str):
            name = _text(item, f"labels[{index}]", max_length=128)
        elif isinstance(item, Mapping):
            name = _text(
                item.get("name", item.get("title")),
                f"labels[{index}]",
                max_length=128,
            )
        else:
            raise GerritWebhookError(
                f"labels[{index}] must be a string or a JSON object"
            )
        if name not in labels:
            labels.append(name)
    return tuple(labels)


def _message(event: HostEvent, decision: Decision) -> str:
    lines = [
        f"{decision.check_name}: {decision.verdict} ({decision.risk})",
        f"repo: {event.repo}",
        f"base: {event.base_sha}",
        f"head: {event.head_sha}",
    ]
    if decision.tree_sha:
        lines.append(f"tree: {decision.tree_sha}")
    lines.append(f"binding: {decision_external_id(event, decision)}")
    if decision.reasons:
        lines.append("reasons: " + " | ".join(decision.reasons))
    if decision.evidence_digests:
        lines.append("evidence: " + ", ".join(decision.evidence_digests))
    return "\n".join(lines)


def _require_types(
    event: HostEvent, decision: Decision, provider: str
) -> None:
    if not isinstance(event, HostEvent):
        raise GerritWebhookError("event must be a HostEvent")
    if not isinstance(decision, Decision):
        raise GerritWebhookError("decision must be a Decision")
    if event.provider != provider:
        raise GerritWebhookError(
            f"event provider {event.provider!r} is not {provider!r}"
        )


__all__ = [
    "CHECK_NAME",
    "GerritHostAdapter",
    "GerritWebhookError",
    "PATCHSET_CREATED",
    "REVIEW_TAG",
    "VERIFIED_LABEL",
    "build_verified_label",
    "parse_event",
]
