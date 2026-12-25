"""Gerrit event parsing and Verified-label payloads.

The adapter is offline and deterministic.  It parses Gerrit stream-event or
hook data (``patchset-created``, lifecycle events, and branch ``ref-updated``)
into a Gerrit observation or
:class:`~change_harness.hosts.host_contract.HostEvent`, and builds a review
input that sets the ``Verified`` label.  It never calls Gerrit and never submits
a change.

Authenticity boundary: Gerrit provides no webhook HMAC or shared-token header
for this adapter.  It validates event shape, not origin.  The control plane
must feed it only data received through an authenticated, access-controlled
channel (an authenticated REST poller, a Gerrit SSH ``stream-events`` session,
or a trusted gateway that adds its own authenticated credential) and must not
expose this parser directly to untrusted HTTP input.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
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
CHANGE_ABANDONED = "change-abandoned"
CHANGE_MERGED = "change-merged"
CHANGE_RESTORED = "change-restored"
REF_UPDATED = "ref-updated"
SUPPORTED_EVENTS = (
    PATCHSET_CREATED,
    CHANGE_ABANDONED,
    CHANGE_MERGED,
    CHANGE_RESTORED,
    REF_UPDATED,
)
PATCHSET_EVENTS = frozenset(
    {PATCHSET_CREATED, CHANGE_ABANDONED, CHANGE_MERGED, CHANGE_RESTORED}
)
VERIFIED_LABEL = "Verified"
REVIEW_TAG = "change-harness"

_REPOSITORY = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*"
)
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_LABEL = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,63}")
_CHECKER_UUID = re.compile(
    r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}:[A-Za-z0-9._-]{1,150}"
)
CHECK_STATES = ("SUCCESSFUL", "FAILED")
_BRANCH = re.compile(r"[A-Za-z0-9._/-]{1,255}")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_LABEL_VALUES = {"pass": "+1", "fail": "-1", "unknown": "-1"}


class GerritWebhookError(ValueError):
    """A Gerrit event or payload is not usable by the control plane."""


@dataclass(frozen=True)
class GerritObservation:
    """One normalized Gerrit lifecycle observation.

    ``HostEvent`` stays the provider-neutral status contract.  This record
    keeps the Gerrit facts that matter before acting on a change: numeric change
    number, patchset number, target branch, ref-updated old/new revisions, and
    the event kind.  A caller must still re-read the change and target branch
    from Gerrit before publishing a verdict.
    """

    kind: str
    project: str
    raw_digest: str
    change_number: int | None = None
    change_id: str | None = None
    branch: str | None = None
    patchset: int | None = None
    revision: str | None = None
    base_sha: str | None = None
    actor: str | None = None
    labels: tuple[str, ...] = ()
    ref: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in SUPPORTED_EVENTS:
            raise GerritWebhookError(
                f"unsupported Gerrit event type: {self.kind}"
            )
        object.__setattr__(
            self, "project", _repository_name(self.project, "project")
        )
        if _DIGEST.fullmatch(self.raw_digest) is None:
            raise GerritWebhookError(
                "raw_digest must be a sha256:<64 lowercase hex> digest"
            )
        if self.change_number is not None:
            if (
                isinstance(self.change_number, bool)
                or not isinstance(self.change_number, int)
                or self.change_number <= 0
            ):
                raise GerritWebhookError(
                    "change.number must be a positive integer"
                )
        if self.change_id is not None:
            if not isinstance(self.change_id, str) or not self.change_id.strip():
                raise GerritWebhookError("change_id must be a non-empty string")
            if any(char.isspace() for char in self.change_id):
                raise GerritWebhookError(
                    "change_id must not contain whitespace"
                )
        if self.branch is not None:
            if (
                not isinstance(self.branch, str)
                or _BRANCH.fullmatch(self.branch) is None
            ):
                raise GerritWebhookError("branch is invalid")
        if self.patchset is not None:
            if (
                isinstance(self.patchset, bool)
                or not isinstance(self.patchset, int)
                or self.patchset <= 0
            ):
                raise GerritWebhookError(
                    "patchSet.number must be a positive integer"
                )
        for name in ("revision", "base_sha"):
            value = getattr(self, name)
            if value is not None:
                object.__setattr__(self, name, _sha(value, name))
        if self.actor is not None:
            object.__setattr__(
                self, "actor", _text(self.actor, "actor", max_length=320)
            )
        if self.ref is not None:
            object.__setattr__(
                self, "ref", _text(self.ref, "ref", max_length=300)
            )
        labels = tuple(
            _text(item, f"labels[{index}]", max_length=128)
            for index, item in enumerate(self.labels)
        )
        object.__setattr__(self, "labels", labels)

    @property
    def event_key(self) -> str:
        """Durable idempotency key for one Gerrit observation."""

        change = (
            str(self.change_number)
            if self.change_number is not None
            else (self.change_id or self.branch or "unknown")
        )
        revision = self.revision or self.ref or "none"
        return "|".join(
            (
                self.kind,
                self.project,
                change,
                str(self.patchset) if self.patchset is not None else "-",
                revision,
            )
        )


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

    def observe(
        self,
        headers: Mapping[str, str] | None,
        body: bytes | str | Mapping[str, Any],
    ) -> GerritObservation:
        """Parse a supported Gerrit event without trusting its origin."""

        if headers is not None and not isinstance(headers, Mapping):
            raise GerritWebhookError("headers must be a mapping or None")
        payload = _payload(body)
        raw_digest = _payload_digest(body)
        event_type = payload.get("type")
        kind = PATCHSET_CREATED
        if event_type is not None:
            kind = _text(event_type, "type", max_length=100)
        if kind not in SUPPORTED_EVENTS:
            raise GerritWebhookError(f"unsupported Gerrit event type: {kind}")
        if kind == REF_UPDATED:
            return self._observe_ref_updated(payload, raw_digest)
        return self._observe_change_event(kind, payload, raw_digest)

    def parse_event(
        self,
        headers: Mapping[str, str] | None,
        body: bytes | str | Mapping[str, Any],
    ) -> HostEvent:
        observation = self.observe(headers, body)
        if observation.kind != PATCHSET_CREATED:
            raise GerritWebhookError(
                f"unsupported Gerrit event type: {observation.kind}"
            )
        if (
            observation.change_id is None
            or observation.revision is None
            or observation.base_sha is None
        ):
            raise GerritWebhookError(
                "patchset-created data must identify change, revision, and base"
            )
        if observation.actor is None:
            raise GerritWebhookError("event data is missing an uploader identity")
        return HostEvent(
            provider=self.provider,
            repo=observation.project,
            change_id=observation.change_id,
            base_sha=observation.base_sha,
            head_sha=observation.revision,
            actor=observation.actor,
            raw_digest=observation.raw_digest,
            labels=observation.labels,
        )

    def build_verified_label(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        return _verified_label_payload(event, decision, self._label)

    def build_status(
        self, event: HostEvent, decision: Decision
    ) -> dict[str, Any]:
        return self.build_verified_label(event, decision)

    def _observe_change_event(
        self,
        kind: str,
        payload: Mapping[str, Any],
        raw_digest: str,
    ) -> GerritObservation:
        change = _object(payload.get("change"), "change")
        project = _repository_name(change.get("project"), "change.project")
        if project != self._expected_project:
            raise GerritWebhookError(
                "change.project does not match the configured expected project"
            )
        raw_patch_set = payload.get("patchSet")
        patch_set = (
            {}
            if raw_patch_set is None
            else _object(raw_patch_set, "patchSet")
        )
        if kind == PATCHSET_CREATED and not isinstance(raw_patch_set, Mapping):
            raise GerritWebhookError("patchSet must be a JSON object")
        change_id = (
            _gerrit_change_id(change.get("id"))
            if change.get("id") is not None
            else None
        )
        change_number = _optional_change_number(change.get("number"))
        if kind == PATCHSET_CREATED and change_id is None:
            raise GerritWebhookError("change.id must identify a Change-Id")
        branch = _optional_branch(change.get("branch"))
        patchset_number = _optional_patchset(
            patch_set.get("number"), "patchSet.number"
        )
        revision = _optional_sha(
            patch_set.get("revision", patch_set.get("commit")),
            "patchSet.revision",
        )
        if kind == PATCHSET_CREATED and revision is None:
            raise GerritWebhookError(
                "patchSet.revision must be a 40-character hexadecimal SHA"
            )
        base_sha = _optional_base_sha(payload, change, patch_set)
        if kind == PATCHSET_CREATED and base_sha is None:
            raise GerritWebhookError(
                "patchset-created data must identify base_sha via "
                "patchSet.parents[0] or an explicit base_sha"
            )
        event_actors: list[tuple[str, object]] = []
        if kind != PATCHSET_CREATED:
            event_actors = [
                ("payload.abandoner", payload.get("abandoner")),
                ("payload.restorer", payload.get("restorer")),
                ("payload.submitter", payload.get("submitter")),
                ("payload.uploader", payload.get("uploader")),
            ]
        actor = _actor(
            payload,
            change,
            patch_set,
            required=kind == PATCHSET_CREATED,
            candidates=event_actors,
        )
        ref = patch_set.get("ref")
        return GerritObservation(
            kind=kind,
            project=project,
            change_number=change_number,
            change_id=change_id,
            branch=branch,
            patchset=patchset_number,
            revision=revision,
            base_sha=base_sha,
            actor=actor,
            labels=_labels(payload, change),
            raw_digest=raw_digest,
            ref=_optional_text(ref, "patchSet.ref", max_length=300),
        )

    def _observe_ref_updated(
        self,
        payload: Mapping[str, Any],
        raw_digest: str,
    ) -> GerritObservation:
        ref_update = _object(payload.get("refUpdate"), "refUpdate")
        raw_project = ref_update.get("project", payload.get("project"))
        project = _repository_name(raw_project, "refUpdate.project")
        if project != self._expected_project:
            raise GerritWebhookError(
                "refUpdate.project does not match the configured expected project"
            )
        ref_name = _text(
            ref_update.get("refName"), "refUpdate.refName", max_length=300
        )
        branch = None
        if ref_name.startswith("refs/heads/"):
            branch = _optional_branch(ref_name[len("refs/heads/"):])
        old_rev = _optional_sha(ref_update.get("oldRev"), "refUpdate.oldRev")
        new_rev = _optional_sha(ref_update.get("newRev"), "refUpdate.newRev")
        actor = _actor(payload, {}, {}, required=False, candidates=(
            ("submitter", payload.get("submitter")),
        ))
        return GerritObservation(
            kind=REF_UPDATED,
            project=project,
            raw_digest=raw_digest,
            branch=branch,
            base_sha=old_rev,
            revision=new_rev,
            actor=actor,
            ref=ref_name,
        )


def parse_event(
    headers: Mapping[str, str] | None,
    body: bytes | str | Mapping[str, Any],
    *,
    expected_project: str,
    label: str = VERIFIED_LABEL,
) -> HostEvent:
    """Parse one Gerrit patchset event with a fresh adapter.

    The caller is responsible for delivering only authenticated Gerrit data;
    this adapter does not verify event origin.
    """

    return GerritHostAdapter(
        expected_project=expected_project, label=label
    ).parse_event(headers, body)


def parse_observation(
    headers: Mapping[str, str] | None,
    body: bytes | str | Mapping[str, Any],
    *,
    expected_project: str,
    label: str = VERIFIED_LABEL,
) -> GerritObservation:
    """Parse one Gerrit lifecycle or branch event with a fresh adapter."""

    return GerritHostAdapter(
        expected_project=expected_project, label=label
    ).observe(headers, body)


def build_verified_label(
    event: HostEvent,
    decision: Decision,
    *,
    label: str = VERIFIED_LABEL,
) -> dict[str, Any]:
    """Build a Verified-label review request without contacting Gerrit."""

    return _verified_label_payload(event, decision, _label_name(label))


def build_checks_input(
    event: HostEvent,
    decision: Decision,
    *,
    checker_uuid: str,
) -> dict[str, Any]:
    """Build a Gerrit Checks-plugin ``CheckInput`` without contacting Gerrit.

    The Checks plugin's ``CheckState`` enum uses ``SUCCESSFUL``/``FAILED``
    (not GitHub's ``success``/``failure``).  Fail and unknown both map to
    ``FAILED`` so an unproven decision never unblocks submission.
    """

    _require_types(event, decision, GerritHostAdapter.provider)
    checker = _checker_uuid(checker_uuid)
    state = "SUCCESSFUL" if decision.verdict == "pass" else "FAILED"
    return {
        "checker_uuid": checker,
        "state": state,
        "message": _message(event, decision),
    }


def _verified_label_payload(
    event: HostEvent, decision: Decision, label: str
) -> dict[str, Any]:
    _require_types(event, decision, GerritHostAdapter.provider)
    return {
        "labels": {label: _LABEL_VALUES.get(decision.verdict, "-1")},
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


def _optional_text(
    value: object, name: str, *, max_length: int = 256
) -> str | None:
    if value is None:
        return None
    return _text(value, name, max_length=max_length)


def _sha(value: object, name: str) -> str:
    text = _text(value, name, max_length=40)
    if _SHA.fullmatch(text) is None:
        raise GerritWebhookError(
            f"{name} must be a 40-character hexadecimal SHA"
        )
    return text.lower()


def _optional_sha(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _sha(value, name)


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


def _checker_uuid(value: object) -> str:
    text = _text(value, "checker_uuid", max_length=256)
    if _CHECKER_UUID.fullmatch(text) is None:
        raise GerritWebhookError(
            "checker_uuid must be a Gerrit SCHEME:ID checker UUID"
        )
    scheme = text.split(":", 1)[0]
    if scheme.startswith(".") or scheme.endswith("."):
        raise GerritWebhookError(
            "checker_uuid scheme must not start or end with a period"
        )
    return text


def _gerrit_change_id(value: object) -> str:
    text = _text(value, "change.id")
    change_id = text.rsplit("~", 1)[-1].strip()
    if not change_id:
        raise GerritWebhookError("change.id does not contain a Change-Id")
    return change_id


def _optional_change_number(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit():
        number = int(value.strip())
        if number > 0:
            return number
    raise GerritWebhookError("change.number must be a positive integer")


def _optional_patchset(value: object, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    if isinstance(value, str) and value.strip().isascii() and value.strip().isdigit():
        number = int(value.strip())
        if number > 0:
            return number
    raise GerritWebhookError(f"{name} must be a positive integer")


def _optional_branch(value: object) -> str | None:
    if value is None:
        return None
    text = _text(value, "change.branch", max_length=255)
    if _BRANCH.fullmatch(text) is None:
        raise GerritWebhookError("change.branch is invalid")
    return text


def _optional_base_sha(
    payload: Mapping[str, Any],
    change: Mapping[str, Any],
    patch_set: Mapping[str, Any],
) -> str | None:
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
    return None


def _actor(
    payload: Mapping[str, Any],
    change: Mapping[str, Any],
    patch_set: Mapping[str, Any],
    *,
    required: bool,
    candidates: Sequence[tuple[str, object]] = (),
) -> str | None:
    containers: list[tuple[str, object]] = list(candidates)
    containers.extend(
        (
            ("patchSet.uploader", patch_set.get("uploader")),
            ("change.owner", change.get("owner")),
            ("payload.uploader", payload.get("uploader")),
            ("payload.abandoner", payload.get("abandoner")),
            ("payload.restorer", payload.get("restorer")),
            ("payload.submitter", payload.get("submitter")),
            ("change.merger", change.get("merger")),
        )
    )
    for name, container in containers:
        if container is None:
            continue
        if not isinstance(container, Mapping):
            raise GerritWebhookError(f"{name} must be a JSON object")
        for key in ("username", "email", "name"):
            value = container.get(key)
            if value is not None:
                return _text(value, f"{name}.{key}", max_length=320)
    if required:
        raise GerritWebhookError("event data is missing an uploader identity")
    return None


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
    "CHANGE_ABANDONED",
    "CHANGE_MERGED",
    "CHANGE_RESTORED",
    "CHECK_NAME",
    "GerritHostAdapter",
    "GerritObservation",
    "GerritWebhookError",
    "PATCHSET_CREATED",
    "REF_UPDATED",
    "REVIEW_TAG",
    "CHECK_STATES",
    "SUPPORTED_EVENTS",
    "VERIFIED_LABEL",
    "build_checks_input",
    "build_verified_label",
    "parse_event",
    "parse_observation",
]
