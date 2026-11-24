"""Load a root-owned seat registry document.

The document schema is ``change-harness/seat-registry/v0.1``. It binds a
``(seat, principal)`` pair to the vendor, model family, framework, and context
the seat is allowed to occupy. An optional ``key_id`` names the key that root
associates with the binding; key material and signatures are deliberately out
of scope here and must never appear in the document.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType

from .attestation import SeatBinding, SeatRegistry

SEAT_REGISTRY_SCHEMA = "change-harness/seat-registry/v0.1"

_BINDING_FIELDS = ("seat", "principal", "vendor", "model_family", "framework", "context")
_OPTIONAL_BINDING_FIELDS = ("key_id",)
_TOP_LEVEL_FIELDS = frozenset({"schema", "bindings", "description"})


class SeatRegistryError(ValueError):
    """A seat registry document is empty, malformed, or inconsistent."""


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SeatRegistryError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True)
class LoadedSeatRegistry(SeatRegistry):
    """A :class:`SeatRegistry` plus read-only ``key_id`` metadata.

    ``key_ids`` maps ``(seat, principal)`` to the key identifier from the
    document. Bindings without ``key_id`` are absent from the map. The map is a
    read-only ``MappingProxyType`` so callers cannot mutate loaded metadata.
    """

    key_ids: Mapping[tuple[str, str], str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__post_init__()
        derived = {
            key: binding.key_id
            for key, binding in self.bindings.items()
            if binding.key_id is not None
        }
        supplied = dict(self.key_ids)
        if supplied and supplied != derived:
            raise ValueError("key_ids do not match bindings")
        object.__setattr__(self, "key_ids", MappingProxyType(derived))


def _binding(raw: object, index: int) -> tuple[SeatBinding, str | None]:
    if not isinstance(raw, dict):
        raise SeatRegistryError(f"binding {index} must be an object")
    unknown = set(raw) - set(_BINDING_FIELDS) - set(_OPTIONAL_BINDING_FIELDS)
    if unknown:
        raise SeatRegistryError(
            f"binding {index} has unknown fields: {', '.join(sorted(unknown))}"
        )
    values = {
        name: _text(raw.get(name), f"binding {index} {name}")
        for name in _BINDING_FIELDS
    }
    key_id = None
    if "key_id" in raw:
        key_id = _text(raw["key_id"], f"binding {index} key_id")
    values["key_id"] = key_id
    return SeatBinding(**values), key_id


def _parse(data: object) -> tuple[list[SeatBinding], dict[tuple[str, str], str]]:
    if not isinstance(data, dict):
        raise SeatRegistryError("seat registry must be a JSON object")
    unknown = set(data) - _TOP_LEVEL_FIELDS
    if unknown:
        raise SeatRegistryError(
            f"seat registry has unknown fields: {', '.join(sorted(unknown))}"
        )
    if data.get("schema") != SEAT_REGISTRY_SCHEMA:
        raise SeatRegistryError("unexpected seat registry schema")
    if "description" in data:
        _text(data["description"], "description")

    raw_bindings = data.get("bindings")
    if not isinstance(raw_bindings, list):
        raise SeatRegistryError("seat registry requires a bindings list")
    if not raw_bindings:
        raise SeatRegistryError("seat registry requires at least one binding")

    bindings: list[SeatBinding] = []
    key_ids: dict[tuple[str, str], str] = {}
    seen: set[tuple[str, str]] = set()
    seen_key_ids: set[str] = set()
    for index, raw in enumerate(raw_bindings):
        binding, key_id = _binding(raw, index)
        key = (binding.seat, binding.principal)
        if key in seen:
            raise SeatRegistryError("duplicate seat/principal binding")
        seen.add(key)
        bindings.append(binding)
        if key_id is not None:
            if key_id in seen_key_ids:
                raise SeatRegistryError(f"duplicate key_id: {key_id}")
            seen_key_ids.add(key_id)
            key_ids[key] = key_id
    return bindings, key_ids


def load_seat_registry(path: Path | str) -> LoadedSeatRegistry:
    """Load and validate a seat registry document from ``path``.

    Returns a :class:`LoadedSeatRegistry`, which is a :class:`SeatRegistry`
    whose ``key_ids`` attribute preserves the read-only key metadata.
    """

    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SeatRegistryError(f"cannot read seat registry: {path}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SeatRegistryError(f"seat registry is not valid JSON: {path}") from exc

    bindings, key_ids = _parse(data)
    return LoadedSeatRegistry(
        {(binding.seat, binding.principal): binding for binding in bindings},
        key_ids,
    )
