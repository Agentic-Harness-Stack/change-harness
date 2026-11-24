"""Tests for loading root-owned seat registries."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType

from change_harness.attestation import SeatBinding, SeatRegistry
from change_harness.registry import (
    SEAT_REGISTRY_SCHEMA,
    LoadedSeatRegistry,
    SeatRegistryError,
    load_seat_registry,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_PATH = REPO_ROOT / "root" / "seat-registry.example.json"

REQUIRED_FIELDS = ("seat", "principal", "vendor", "model_family", "framework", "context")


def binding(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "seat": "reviewer-1",
        "principal": "agent-alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
    }
    values.update(overrides)
    return values


def document(*bindings: dict[str, object], **extra: object) -> dict[str, object]:
    data: dict[str, object] = {"schema": SEAT_REGISTRY_SCHEMA, "bindings": list(bindings)}
    data.update(extra)
    return data


def nested_keys(value: object) -> set[str]:
    if isinstance(value, dict):
        keys = set(value)
        for item in value.values():
            keys |= nested_keys(item)
        return keys
    if isinstance(value, list):
        keys: set[str] = set()
        for item in value:
            keys |= nested_keys(item)
        return keys
    return set()


class RegistryLoadingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write_json(self, data: object, name: str = "registry.json") -> Path:
        path = self.tmp / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_loads_valid_registry_and_preserves_key_ids(self) -> None:
        path = self.write_json(
            document(
                binding(key_id="key-a"),
                binding(
                    seat="reviewer-2",
                    principal="agent-beta",
                    vendor="vendor-b",
                    model_family="model-b",
                    framework="framework-b",
                    context="ctx-b",
                    key_id="key-b",
                ),
            )
        )

        registry = load_seat_registry(path)

        self.assertIsInstance(registry, SeatRegistry)
        self.assertIsInstance(registry, LoadedSeatRegistry)
        self.assertEqual(
            dict(registry.bindings),
            {
                ("reviewer-1", "agent-alpha"): SeatBinding(
                    "reviewer-1",
                    "agent-alpha",
                    "vendor-a",
                    "model-a",
                    "framework-a",
                    "ctx-a",
                    key_id="key-a",
                ),
                ("reviewer-2", "agent-beta"): SeatBinding(
                    "reviewer-2",
                    "agent-beta",
                    "vendor-b",
                    "model-b",
                    "framework-b",
                    "ctx-b",
                    key_id="key-b",
                ),
            },
        )
        self.assertEqual(
            dict(registry.key_ids),
            {
                ("reviewer-1", "agent-alpha"): "key-a",
                ("reviewer-2", "agent-beta"): "key-b",
            },
        )

    def test_accepts_string_path(self) -> None:
        path = self.write_json(document(binding()))
        registry = load_seat_registry(str(path))
        self.assertIsNotNone(registry.binding_for("reviewer-1", "agent-alpha"))

    def test_key_id_is_optional(self) -> None:
        path = self.write_json(document(binding()))
        registry = load_seat_registry(path)
        self.assertEqual(dict(registry.key_ids), {})

    def test_key_ids_are_read_only(self) -> None:
        path = self.write_json(document(binding(key_id="key-a")))
        registry = load_seat_registry(path)
        self.assertIsInstance(registry.key_ids, MappingProxyType)
        with self.assertRaises(TypeError):
            registry.key_ids[("reviewer-1", "agent-alpha")] = "other"  # type: ignore[index]

    def test_bindings_carry_key_id(self) -> None:
        path = self.write_json(document(binding(key_id="key-a")))
        registry = load_seat_registry(path)
        loaded = registry.binding_for("reviewer-1", "agent-alpha")
        assert loaded is not None
        self.assertEqual(loaded.key_id, "key-a")

    def test_missing_key_id_is_allowed(self) -> None:
        path = self.write_json(document(binding()))
        registry = load_seat_registry(path)
        loaded = registry.binding_for("reviewer-1", "agent-alpha")
        assert loaded is not None
        self.assertIsNone(loaded.key_id)
        self.assertEqual(dict(registry.key_ids), {})

    def test_rejects_duplicate_key_id_across_bindings(self) -> None:
        data = document(
            binding(key_id="shared-key"),
            binding(seat="reviewer-2", principal="agent-beta", key_id="shared-key"),
        )
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(self.write_json(data, name="duplicate-key.json"))

    def test_allows_distinct_key_ids(self) -> None:
        path = self.write_json(
            document(
                binding(key_id="key-a"),
                binding(seat="reviewer-2", principal="agent-beta", key_id="key-b"),
            )
        )
        registry = load_seat_registry(path)
        self.assertEqual(
            {item.key_id for item in registry.bindings.values()},
            {"key-a", "key-b"},
        )

    def test_allows_same_principal_in_different_seats(self) -> None:
        path = self.write_json(
            document(binding(key_id="key-a"), binding(seat="reviewer-2", key_id="key-b"))
        )
        registry = load_seat_registry(path)
        self.assertEqual(len(registry.bindings), 2)

    def test_rejects_duplicate_seat_principal(self) -> None:
        path = self.write_json(document(binding(), binding(vendor="vendor-b")))
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(path)

    def test_rejects_empty_bindings(self) -> None:
        path = self.write_json(document())
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(path)

    def test_rejects_unknown_or_missing_schema(self) -> None:
        for schema in ("change-harness/seat-registry/v9", "", None):
            with self.subTest(schema=schema):
                data = document(binding())
                data["schema"] = schema
                with self.assertRaises(SeatRegistryError):
                    load_seat_registry(self.write_json(data, name="unknown-schema.json"))
        data = document(binding())
        del data["schema"]
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(self.write_json(data, name="missing-schema.json"))

    def test_rejects_missing_required_fields(self) -> None:
        for field in REQUIRED_FIELDS:
            with self.subTest(field=field, case="missing"):
                entry = binding()
                del entry[field]
                with self.assertRaises(SeatRegistryError):
                    load_seat_registry(self.write_json(document(entry), name="missing.json"))
            for value in (None, "", "   "):
                with self.subTest(field=field, value=value):
                    entry = binding()
                    entry[field] = value
                    with self.assertRaises(SeatRegistryError):
                        load_seat_registry(self.write_json(document(entry), name="empty.json"))

    def test_rejects_malformed_documents(self) -> None:
        cases: dict[str, object] = {
            "top-level-list": [binding()],
            "bindings-not-list": {"schema": SEAT_REGISTRY_SCHEMA, "bindings": {}},
            "binding-not-object": {"schema": SEAT_REGISTRY_SCHEMA, "bindings": ["nope"]},
            "unknown-top-level": document(binding(), extra_field=True),
            "unknown-binding-field": document({**binding(), "nickname": "x"}),
            "null-key-id": document(binding(key_id=None)),
            "empty-key-id": document(binding(key_id="")),
            "whitespace-key-id": document(binding(key_id="   ")),
            "non-string-key-id": document(binding(key_id=5)),
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(SeatRegistryError):
                    load_seat_registry(self.write_json(data, name=f"{name}.json"))

    def test_rejects_invalid_json(self) -> None:
        path = self.tmp / "broken.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(path)

    def test_rejects_unreadable_path(self) -> None:
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(self.tmp / "missing.json")

    def test_error_is_a_value_error(self) -> None:
        self.assertTrue(issubclass(SeatRegistryError, ValueError))


class SeatRegistryFromDictTests(unittest.TestCase):
    def test_preserves_key_id(self) -> None:
        registry = SeatRegistry.from_dict(
            {"bindings": [binding(key_id="key-a")]}
        )
        loaded = registry.binding_for("reviewer-1", "agent-alpha")
        assert loaded is not None
        self.assertEqual(loaded.key_id, "key-a")

    def test_missing_key_id_is_allowed(self) -> None:
        registry = SeatRegistry.from_dict({"bindings": [binding()]})
        loaded = registry.binding_for("reviewer-1", "agent-alpha")
        assert loaded is not None
        self.assertIsNone(loaded.key_id)

    def test_rejects_malformed_key_id(self) -> None:
        for value in (None, "", "   ", 5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    SeatRegistry.from_dict({"bindings": [binding(key_id=value)]})

    def test_rejects_duplicate_key_id_across_bindings(self) -> None:
        with self.assertRaises(ValueError):
            SeatRegistry.from_dict(
                {
                    "bindings": [
                        binding(key_id="shared-key"),
                        binding(
                            seat="reviewer-2",
                            principal="agent-beta",
                            key_id="shared-key",
                        ),
                    ]
                }
            )


class ExampleRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = EXAMPLE_PATH.read_text(encoding="utf-8")
        self.raw = json.loads(self.text)
        self.registry = load_seat_registry(EXAMPLE_PATH)

    def test_example_parses(self) -> None:
        self.assertTrue(EXAMPLE_PATH.name.endswith(".example.json"))
        self.assertEqual(self.raw["schema"], SEAT_REGISTRY_SCHEMA)
        raw_bindings = self.raw["bindings"]
        self.assertIsInstance(raw_bindings, list)
        self.assertGreaterEqual(len(raw_bindings), 2)
        self.assertEqual(len(self.registry.bindings), len(raw_bindings))
        self.assertEqual(len(self.registry.key_ids), len(raw_bindings))

    def test_example_is_explicitly_synthetic(self) -> None:
        description = self.raw["description"].lower()
        for phrase in ("synthetic", "test-only", "not a live", "no key material", "not signed"):
            self.assertIn(phrase, description)

    def test_example_claims_no_real_keys(self) -> None:
        keys = nested_keys(self.raw)
        for forbidden in ("signature", "private_key", "public_key", "secret", "token"):
            self.assertNotIn(forbidden, keys)
        self.assertNotIn("BEGIN ", self.text)
        self.assertNotIn("PRIVATE KEY", self.text)
        for key_id in self.registry.key_ids.values():
            self.assertTrue(key_id.startswith("example-"), key_id)


if __name__ == "__main__":
    unittest.main()
