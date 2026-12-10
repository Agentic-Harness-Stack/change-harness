"""Dependency-free reader for the ``reviewers`` section of change-harness.yaml.

The document loader is shared with the rest of the project through
``change_harness.hosts.consumer_config``; this module keeps only the reviewer
execution semantics (seat, principal, command, claims). It reads only the
top-level ``reviewers`` block, so unrelated sections of ``change-harness.yaml``
cannot break reviewer loading.

Supported YAML subset (shared loader)
-------------------------------------
- block mappings and sequences with space indentation;
- flow sequences (``[a, b]``) and flow mappings (``{a: b}``);
- single/double quoted scalars, comments, ``null``, booleans, ints, floats.

Not supported (and rejected): anchors/aliases, tags, block scalars, multiple
documents, and tab indentation. A JSON document is also accepted because JSON
is a YAML subset; it is parsed with the standard library.

A reviewer entry is a mapping with ``seat``, ``principal`` and ``command``
(required) plus optional ``adapter``, ``vendor``, ``model_family``,
``framework`` and ``context`` claims. Claims are optional metadata; a reviewer
with an unknown claim never counts as independent.
"""

from __future__ import annotations

import json
import shlex
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ..hosts import consumer_config

INDEPENDENCE_DIMENSIONS = ("vendor", "model_family", "framework", "context")
_CLAIM_ALIASES = {"model": "model_family", "model_version": "model_family"}
_COMMAND_ALIASES = ("command", "run", "cmd")


class ReviewerConfigError(ValueError):
    """The reviewer configuration is missing, malformed, or ambiguous."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ReviewerConfigError(f"{name} must be a non-empty string")
    return value.strip()


def _optional_text(value: object, name: str) -> str | None:
    if value is None:
        return None
    return _text(value, name)


def _normalize_command(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        try:
            parts = shlex.split(value, posix=True)
        except ValueError as exc:
            raise ReviewerConfigError("command is not a valid shell-style string") from exc
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise ReviewerConfigError("command must be a string or a list of strings")
    if not parts:
        raise ReviewerConfigError("command must not be empty")
    return tuple(_text(part, "command arg") for part in parts)


@dataclass(frozen=True)
class ReviewerSpec:
    """One configured reviewer seat and the command that implements it."""

    seat: str
    principal: str
    command: tuple[str, ...]
    adapter: str | None = None
    vendor: str | None = None
    model_family: str | None = None
    framework: str | None = None
    context: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "seat", _text(self.seat, "seat"))
        object.__setattr__(self, "principal", _text(self.principal, "principal"))
        object.__setattr__(self, "command", _normalize_command(list(self.command)))
        object.__setattr__(self, "adapter", _optional_text(self.adapter, "adapter"))
        for dimension in INDEPENDENCE_DIMENSIONS:
            object.__setattr__(
                self,
                dimension,
                _optional_text(getattr(self, dimension), dimension),
            )

    def claim(self, dimension: str) -> str | None:
        if dimension not in INDEPENDENCE_DIMENSIONS:
            raise ReviewerConfigError(f"unknown independence dimension: {dimension}")
        return getattr(self, dimension)

    def claims(self) -> Mapping[str, str | None]:
        return MappingProxyType(
            {dimension: getattr(self, dimension) for dimension in INDEPENDENCE_DIMENSIONS}
        )

    def unknown_dimensions(self) -> tuple[str, ...]:
        return tuple(
            dimension
            for dimension in INDEPENDENCE_DIMENSIONS
            if getattr(self, dimension) is None
        )

    @property
    def independent_claims_known(self) -> bool:
        return not self.unknown_dimensions()


@dataclass(frozen=True)
class ReviewersConfig:
    """Validated reviewer seats from ``change-harness.yaml``."""

    reviewers: tuple[ReviewerSpec, ...]
    source: str | None = None
    _by_seat: Mapping[str, ReviewerSpec] = field(
        init=False, repr=False, compare=False
    )
    _by_principal: Mapping[str, ReviewerSpec] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        specs = tuple(self.reviewers)
        if not all(isinstance(spec, ReviewerSpec) for spec in specs):
            raise ReviewerConfigError("reviewers must contain ReviewerSpec entries")
        seats = [spec.seat for spec in specs]
        if len(set(seats)) != len(seats):
            raise ReviewerConfigError("duplicate reviewer seat")
        principals = [spec.principal for spec in specs]
        if len(set(principals)) != len(principals):
            raise ReviewerConfigError("duplicate reviewer principal")
        object.__setattr__(self, "reviewers", specs)
        object.__setattr__(self, "source", self.source)
        object.__setattr__(self, "_by_seat", MappingProxyType({spec.seat: spec for spec in specs}))
        object.__setattr__(
            self,
            "_by_principal",
            MappingProxyType({spec.principal: spec for spec in specs}),
        )

    def __len__(self) -> int:
        return len(self.reviewers)

    def __iter__(self):
        return iter(self.reviewers)

    def for_seat(self, seat: str) -> ReviewerSpec:
        key = _text(seat, "seat")
        try:
            return self._by_seat[key]
        except KeyError:
            raise ReviewerConfigError(f"unknown reviewer seat: {key}") from None

    def for_principal(self, principal: str) -> ReviewerSpec:
        key = _text(principal, "principal")
        try:
            return self._by_principal[key]
        except KeyError:
            raise ReviewerConfigError(f"unknown reviewer principal: {key}") from None

    @classmethod
    def from_mapping(
        cls, data: object, *, source: str | None = None
    ) -> "ReviewersConfig":
        raw_reviewers = _reviewers_value(data)
        specs: list[ReviewerSpec] = []
        if isinstance(raw_reviewers, list):
            for index, item in enumerate(raw_reviewers):
                specs.append(_spec_from_mapping(item, index=index, seat=None))
        elif isinstance(raw_reviewers, Mapping):
            for seat, item in raw_reviewers.items():
                specs.append(
                    _spec_from_mapping(item, index=None, seat=_text(seat, "seat"))
                )
        else:
            raise ReviewerConfigError(
                "reviewers must be a list or a mapping keyed by seat"
            )
        return cls(tuple(specs), source=source)


def _reviewers_value(data: object) -> object:
    if isinstance(data, Mapping):
        if "reviewers" not in data:
            raise ReviewerConfigError("configuration has no reviewers section")
        return data["reviewers"]
    if isinstance(data, list):
        return data
    raise ReviewerConfigError("reviewer configuration must be a mapping or a list")


def _spec_from_mapping(
    item: object, *, index: int | None, seat: str | None
) -> ReviewerSpec:
    label = f"reviewers[{index}]" if index is not None else f"reviewers[{seat}]"
    if not isinstance(item, Mapping):
        raise ReviewerConfigError(f"{label} must be a mapping")
    values: dict[str, Any] = {}
    command: object = None
    for key in _COMMAND_ALIASES:
        if key in item:
            command = item[key]
            break
    if command is None:
        raise ReviewerConfigError(f"{label} requires a command")
    entry_seat = item.get("seat", seat)
    if seat is not None and "seat" in item and item.get("seat") != seat:
        raise ReviewerConfigError(f"{label} seat does not match its mapping key")
    values["seat"] = _text(entry_seat, f"{label}.seat")
    values["principal"] = _text(item.get("principal"), f"{label}.principal")
    values["command"] = _normalize_command(command)
    values["adapter"] = _optional_text(item.get("adapter"), f"{label}.adapter")
    for dimension in INDEPENDENCE_DIMENSIONS:
        raw = item.get(dimension)
        if raw is None:
            for alias, target in _CLAIM_ALIASES.items():
                if target == dimension and alias in item:
                    raw = item[alias]
                    break
        values[dimension] = _optional_text(raw, f"{label}.{dimension}")
    return ReviewerSpec(**values)


def load_reviewers_config(path: str | Path) -> ReviewersConfig:
    """Load and validate the ``reviewers`` block from a YAML or JSON file."""

    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ReviewerConfigError(f"could not read reviewer config: {target}") from exc
    if not text.strip():
        raise ReviewerConfigError(f"reviewer config is empty: {target}")

    try:
        stripped = text.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                data = json.loads(text)
            except ValueError:
                data = consumer_config.parse_yaml(text)
        elif _find_reviewers_header(text) is not None:
            data = consumer_config.parse_yaml(_extract_reviewers_block(text))
        else:
            data = consumer_config.parse_yaml(text)
    except consumer_config.ConsumerConfigError as exc:
        raise ReviewerConfigError(str(exc)) from None
    return ReviewersConfig.from_mapping(data, source=str(target))


def _reviewers_header_indices(text: str) -> list[int]:
    indices: list[int] = []
    for index, raw in enumerate(text.splitlines()):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if len(raw) - len(raw.lstrip(" ")) != 0:
            continue
        stripped = raw.strip()
        if stripped == "reviewers:" or stripped.startswith("reviewers: "):
            indices.append(index)
    return indices


def _find_reviewers_header(text: str) -> int | None:
    indices = _reviewers_header_indices(text)
    if len(indices) > 1:
        raise ReviewerConfigError("duplicate reviewers section")
    return indices[0] if indices else None


def _extract_reviewers_block(text: str) -> str:
    lines = text.splitlines()
    start = _find_reviewers_header(text)
    if start is None:
        raise ReviewerConfigError("configuration has no reviewers section")
    header = lines[start].strip()
    rest = header[len("reviewers:"):].strip()
    if rest.startswith("#"):
        rest = ""
    block: list[str] = []
    for raw in lines[start + 1:]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            block.append(raw)
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0 and not raw.lstrip().startswith("-"):
            break
        block.append(raw)
    header_line = "reviewers: " + rest if rest else "reviewers:"
    return header_line + "\n" + "\n".join(block)


Reviewer = ReviewerSpec
ReviewerConfig = ReviewersConfig
load_reviewer_config = load_reviewers_config


__all__ = [
    "INDEPENDENCE_DIMENSIONS",
    "Reviewer",
    "ReviewerConfig",
    "ReviewerConfigError",
    "ReviewersConfig",
    "ReviewerSpec",
    "load_reviewer_config",
    "load_reviewers_config",
]
