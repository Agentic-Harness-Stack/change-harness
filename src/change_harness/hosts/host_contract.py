"""Provider-neutral host event and decision contract.

This module is pure and offline: it validates the values every forge adapter
normalizes to and never imports a forge SDK, reads configuration, or opens a
network connection.  The control-plane adapters depend only on the standard
library plus this contract.

``HostEvent`` is the normalized change observation a host adapter parses from a
webhook.  ``Decision`` is the gate outcome the control plane wants a host to
publish.  ``raw_digest`` binds an event to the exact webhook bytes that produced
it; ``evidence_digests`` bind a decision to its evidence.  Digests use the
repository's ``sha256:<64 lowercase hex>`` form.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

CHECK_NAME = "change-harness/verdict"
SCHEMA = "change-harness/host-contract/v0.1"
PROVIDERS = ("github", "gitlab", "gerrit")
VERDICTS = ("pass", "fail", "unknown")
RISKS = ("R0", "R1", "R2", "R3", "C0")

_REPOSITORY = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*"
)
_SHA = re.compile(r"[0-9a-fA-F]{40}")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_CHECK_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")


def _text(value: object, name: str, *, max_length: int = 256) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    text = value.strip()
    if not text:
        raise ValueError(f"{name} must be a non-empty string")
    if len(text) > max_length:
        raise ValueError(f"{name} must be at most {max_length} characters")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in text):
        raise ValueError(f"{name} must not contain control characters")
    return text


def _provider(value: object) -> str:
    text = _text(value, "provider", max_length=64)
    if text not in PROVIDERS:
        raise ValueError(
            f"provider must be one of {', '.join(PROVIDERS)}"
        )
    return text


def _repository(value: object, name: str = "repo") -> str:
    text = _text(value, name)
    if _REPOSITORY.fullmatch(text) is None:
        raise ValueError(f"{name} must be a URL-safe repository path")
    return text


def _change_id(value: object) -> str:
    text = _text(value, "change_id")
    if any(char.isspace() for char in text):
        raise ValueError("change_id must not contain whitespace")
    return text


def _sha(value: object, name: str) -> str:
    text = _text(value, name, max_length=40)
    if _SHA.fullmatch(text) is None:
        raise ValueError(f"{name} must be a 40-character hexadecimal SHA")
    return text.lower()


def _digest(value: object, name: str) -> str:
    text = _text(value, name, max_length=71)
    if _DIGEST.fullmatch(text) is None:
        raise ValueError(f"{name} must be a sha256:<64 lowercase hex> digest")
    return text


def _labels(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError("labels must be a sequence of strings")
    labels: list[str] = []
    for index, item in enumerate(value):
        label = _text(item, f"labels[{index}]", max_length=128)
        if label not in labels:
            labels.append(label)
    return tuple(labels)


def _verdict(value: object) -> str:
    text = _text(value, "verdict", max_length=16).lower()
    if text not in VERDICTS:
        raise ValueError(f"verdict must be one of {', '.join(VERDICTS)}")
    return text


def _risk(value: object) -> str:
    text = _text(value, "risk", max_length=8).upper()
    if text not in RISKS:
        raise ValueError(f"risk must be one of {', '.join(RISKS)}")
    return text


def _check_name(value: object) -> str:
    text = _text(value, "check_name", max_length=200)
    if _CHECK_NAME.fullmatch(text) is None:
        raise ValueError("check_name must be a URL-safe check identifier")
    return text


def canonical_bytes(value: Any) -> bytes:
    """Serialize a JSON value deterministically for digesting."""

    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def body_digest(body: bytes) -> str:
    """Return the ``sha256:`` digest of the exact webhook body bytes."""

    if not isinstance(body, (bytes, bytearray, memoryview)):
        raise ValueError("body must be raw bytes")
    return "sha256:" + hashlib.sha256(bytes(body)).hexdigest()


def document_digest(document: Mapping[str, Any]) -> str:
    """Return the digest of a canonical JSON view of a webhook document."""

    if not isinstance(document, Mapping):
        raise ValueError("document must be a mapping")
    return body_digest(canonical_bytes(dict(document)))


def decision_external_id(event: "HostEvent", decision: "Decision") -> str:
    """Bind a published status to the exact change and decision.

    The id is not authority by itself; it is the stable string a consumer can
    compare against the signed report/permit after the host has authenticated
    the writer. GitHub carries it as ``external_id``; GitLab/Gerrit include it
    in the status/label text because those APIs have no equivalent field.
    """

    material = "|".join(
        (
            event.repo,
            event.base_sha,
            event.head_sha,
            decision.tree_sha,
            decision.check_name,
            decision.verdict,
            decision.risk,
            ",".join(decision.evidence_digests),
        )
    )
    return "chd1:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class HostEvent:
    """One normalized change observation from a host webhook."""

    provider: str
    repo: str
    change_id: str
    base_sha: str
    head_sha: str
    actor: str
    labels: tuple[str, ...] = ()
    raw_digest: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "provider", _provider(self.provider))
        object.__setattr__(self, "repo", _repository(self.repo))
        object.__setattr__(self, "change_id", _change_id(self.change_id))
        object.__setattr__(self, "base_sha", _sha(self.base_sha, "base_sha"))
        object.__setattr__(self, "head_sha", _sha(self.head_sha, "head_sha"))
        object.__setattr__(
            self, "actor", _text(self.actor, "actor", max_length=320)
        )
        object.__setattr__(
            self, "raw_digest", _digest(self.raw_digest, "raw_digest")
        )
        object.__setattr__(self, "labels", _labels(self.labels))


@dataclass(frozen=True)
class Decision:
    """One host-neutral gate outcome ready for an adapter to publish."""

    verdict: str
    risk: str
    reasons: tuple[str, ...] = ()
    evidence_digests: tuple[str, ...] = ()
    check_name: str = CHECK_NAME
    tree_sha: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "verdict", _verdict(self.verdict))
        object.__setattr__(self, "risk", _risk(self.risk))
        if self.tree_sha:
            object.__setattr__(self, "tree_sha", _sha(self.tree_sha, "tree_sha"))
        reasons: list[str] = []
        for index, item in enumerate(self.reasons):
            reason = _text(item, f"reasons[{index}]", max_length=1000)
            if reason not in reasons:
                reasons.append(reason)
        object.__setattr__(self, "reasons", tuple(reasons))
        digests: list[str] = []
        for index, item in enumerate(self.evidence_digests):
            digest = _digest(item, f"evidence_digests[{index}]")
            if digest not in digests:
                digests.append(digest)
        object.__setattr__(self, "evidence_digests", tuple(digests))
        object.__setattr__(self, "check_name", _check_name(self.check_name))


__all__ = [
    "CHECK_NAME",
    "Decision",
    "HostEvent",
    "PROVIDERS",
    "RISKS",
    "SCHEMA",
    "VERDICTS",
    "body_digest",
    "canonical_bytes",
    "decision_external_id",
    "document_digest",
]
