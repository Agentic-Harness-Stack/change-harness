"""Tests for loading and verifying root-owned seat registries."""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import MappingProxyType

from change_harness.verification.attestation import SeatBinding, SeatRegistry
from change_harness.custody.registry import (
    DEFAULT_EPOCH,
    DEFAULT_VERSION,
    SEAT_REGISTRY_SCHEMA,
    SIGNATURE_FIELD,
    LoadedSeatRegistry,
    SeatRegistryError,
    canonical_registry_bytes,
    load_seat_registry,
    registry_digest,
    verify_registry,
)

REPO_ROOT = repo_root()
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
    data: dict[str, object] = {
        "schema": SEAT_REGISTRY_SCHEMA,
        "version": DEFAULT_VERSION,
        "epoch": DEFAULT_EPOCH,
        "bindings": list(bindings),
    }
    data.update(extra)
    return data


def _test_signature(payload: bytes) -> str:
    return "test-signature:" + hashlib.sha256(payload).hexdigest()


def _test_verifier(payload: bytes, signature: str) -> bool:
    return signature == _test_signature(payload)


def signed_document(
    *bindings: dict[str, object],
    key_id: str = "root-key",
    **extra: object,
) -> dict[str, object]:
    data = document(*bindings, **extra)
    payload = canonical_registry_bytes(data)
    data[SIGNATURE_FIELD] = {
        "key_id": key_id,
        "payload": base64.b64encode(payload).decode("ascii"),
        "digest": registry_digest(data),
        "value": _test_signature(payload),
    }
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
        path = self.write_json(document(binding(key_id="key-a")))
        registry = load_seat_registry(str(path))
        self.assertIsNotNone(registry.binding_for("reviewer-1", "agent-alpha"))

    def test_identity_replaces_key_id(self) -> None:
        identity = (
            "https://github.com/org/repo/.github/workflows/review.yml@refs/heads/main"
        )
        path = self.write_json(document(binding(identity=identity)))
        registry = load_seat_registry(path)
        self.assertEqual(dict(registry.key_ids), {})
        loaded = registry.binding_for("reviewer-1", "agent-alpha")
        assert loaded is not None
        self.assertIsNone(loaded.key_id)
        self.assertEqual(loaded.identity, identity)
        self.assertEqual(
            dict(registry.identities),
            {("reviewer-1", "agent-alpha"): identity},
        )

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

    def test_identities_are_read_only(self) -> None:
        identity = (
            "https://github.com/org/repo/.github/workflows/review.yml@refs/heads/main"
        )
        path = self.write_json(document(binding(identity=identity)))
        registry = load_seat_registry(path)
        self.assertIsInstance(registry.identities, MappingProxyType)
        with self.assertRaises(TypeError):
            registry.identities[("reviewer-1", "agent-alpha")] = "other"  # type: ignore[index]

    def test_exposes_version_and_epoch(self) -> None:
        path = self.write_json(document(binding(key_id="key-a"), version=4, epoch=9))
        registry = load_seat_registry(path)
        self.assertEqual(registry.version, 4)
        self.assertEqual(registry.epoch, 9)
        self.assertFalse(registry.signature_verified)
        self.assertIsNone(registry.signature_key_id)

    def test_requires_version_and_epoch(self) -> None:
        for missing in ("version", "epoch"):
            with self.subTest(missing=missing):
                data = document(binding())
                del data[missing]
                with self.assertRaises(SeatRegistryError):
                    load_seat_registry(self.write_json(data, name=f"no-{missing}.json"))

    def test_rejects_invalid_version_and_epoch(self) -> None:
        cases = {
            "version-zero": {"version": 0},
            "version-negative": {"version": -1},
            "version-bool": {"version": True},
            "version-string": {"version": "1"},
            "epoch-negative": {"epoch": -1},
            "epoch-bool": {"epoch": False},
            "epoch-string": {"epoch": "0"},
        }
        for name, extra in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(SeatRegistryError):
                    load_seat_registry(
                        self.write_json(document(binding(), **extra), name=f"{name}.json")
                    )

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


class RegistrySignatureTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write(self, data: object, name: str = "signed.json") -> Path:
        path = self.tmp / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_verify_roundtrip_returns_verified_registry(self) -> None:
        data = signed_document(binding(key_id="seat-key-a"), key_id="root-key", version=3, epoch=7)

        registry = verify_registry(
            data,
            _test_verifier,
            known_key_ids={"root-key"},
            expected_version=3,
            expected_epoch=7,
        )

        self.assertTrue(registry.signature_verified)
        self.assertEqual(registry.signature_key_id, "root-key")
        self.assertEqual(registry.version, 3)
        self.assertEqual(registry.epoch, 7)
        self.assertIsNotNone(registry.binding_for("reviewer-1", "agent-alpha"))
        self.assertEqual(data[SIGNATURE_FIELD]["digest"], registry_digest(data))
        self.assertEqual(
            base64.b64decode(data[SIGNATURE_FIELD]["payload"]),
            canonical_registry_bytes(data),
        )

    def test_load_with_verifier_verifies_signature(self) -> None:
        path = self.write(signed_document(binding(key_id="seat-key"), key_id="root-key"))
        registry = load_seat_registry(path, _test_verifier, known_key_ids={"root-key"})
        self.assertTrue(registry.signature_verified)

    def test_load_without_verifier_is_metadata_only(self) -> None:
        path = self.write(signed_document(binding(key_id="seat-key"), key_id="root-key"))
        registry = load_seat_registry(path)
        self.assertFalse(registry.signature_verified)
        self.assertEqual(registry.signature_key_id, "root-key")

    def test_require_signature_without_verifier_fails(self) -> None:
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(self.write(document(binding())), require_signature=True)

    def test_signed_registry_requires_a_verifier(self) -> None:
        path = self.write(signed_document(binding(key_id="seat-key"), key_id="root-key"))
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(path, require_signature=True)

    def test_missing_signature_fails_verification(self) -> None:
        with self.assertRaises(SeatRegistryError):
            verify_registry(document(binding()), _test_verifier, known_key_ids={"root-key"})
        with self.assertRaises(SeatRegistryError):
            load_seat_registry(self.write(document(binding())), _test_verifier)

    def test_wrong_signature_fails_verification(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key")
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, lambda payload, signature: False)

    def test_tampered_binding_fails_verification(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key")
        data["bindings"][0]["vendor"] = "vendor-evil"  # type: ignore[index]
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier)

    def test_tampered_signature_payload_fails_verification(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key")
        data[SIGNATURE_FIELD]["payload"] = base64.b64encode(b"other").decode("ascii")  # type: ignore[index]
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier)

    def test_tampered_digest_fails_verification(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key")
        data[SIGNATURE_FIELD]["digest"] = "sha256:" + "0" * 64  # type: ignore[index]
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier)

    def test_unknown_signature_key_id_fails(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key")
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier, known_key_ids={"other-key"})
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, {"other-key": _test_verifier})

    def test_verifier_mapping_selects_by_key_id(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key")
        registry = verify_registry(data, {"root-key": _test_verifier})
        self.assertTrue(registry.signature_verified)

    def test_version_and_epoch_mismatch_fails(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key", version=2, epoch=5)
        verify_registry(data, _test_verifier, expected_version=2, expected_epoch=5)
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier, expected_version=3)
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier, expected_epoch=6)
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier, expected_version=0)

    def test_tampered_version_fails_even_with_matching_expectation(self) -> None:
        data = signed_document(binding(key_id="seat-key"), key_id="root-key", version=2)
        data["version"] = 3
        with self.assertRaises(SeatRegistryError):
            verify_registry(data, _test_verifier, expected_version=3)

    def test_rejects_malformed_signature_envelope(self) -> None:
        good = signed_document(binding(key_id="seat-key"), key_id="root-key")
        cases: dict[str, object] = {
            "not-object": "signature",
            "missing-value": {key: value for key, value in good[SIGNATURE_FIELD].items() if key != "value"},  # type: ignore[index]
            "unknown-field": {**good[SIGNATURE_FIELD], "algorithm": "x"},  # type: ignore[index]
            "empty-key-id": {**good[SIGNATURE_FIELD], "key_id": " "},  # type: ignore[index]
            "bad-digest": {**good[SIGNATURE_FIELD], "digest": "nope"},  # type: ignore[index]
            "bad-payload": {**good[SIGNATURE_FIELD], "payload": "!!!"},  # type: ignore[index]
        }
        for name, envelope in cases.items():
            with self.subTest(case=name):
                data = dict(good)
                data[SIGNATURE_FIELD] = envelope
                with self.assertRaises(SeatRegistryError):
                    verify_registry(data, _test_verifier)

    def test_canonical_bytes_and_digest_exclude_signature(self) -> None:
        unsigned = document(binding(key_id="seat-key"), version=2, epoch=4)
        signed = signed_document(binding(key_id="seat-key"), version=2, epoch=4)
        self.assertEqual(canonical_registry_bytes(unsigned), canonical_registry_bytes(signed))
        self.assertEqual(registry_digest(unsigned), registry_digest(signed))
        self.assertTrue(registry_digest(unsigned).startswith("sha256:"))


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
        self.assertEqual(self.raw["version"], DEFAULT_VERSION)
        self.assertEqual(self.raw["epoch"], DEFAULT_EPOCH)
        raw_bindings = self.raw["bindings"]
        self.assertIsInstance(raw_bindings, list)
        self.assertGreaterEqual(len(raw_bindings), 2)
        self.assertEqual(len(self.registry.bindings), len(raw_bindings))
        self.assertEqual(len(self.registry.key_ids), len(raw_bindings))

    def test_example_is_explicitly_synthetic(self) -> None:
        description = self.raw["description"].lower()
        for phrase in (
            "synthetic",
            "test-only",
            "not a live",
            "no key material",
            "not signed",
            "unsigned candidate",
        ):
            self.assertIn(phrase, description)

    def test_example_claims_no_real_keys(self) -> None:
        keys = nested_keys(self.raw)
        for forbidden in ("signature", "private_key", "public_key", "secret", "token"):
            self.assertNotIn(forbidden, keys)
        self.assertNotIn(SIGNATURE_FIELD, self.raw)
        self.assertNotIn("BEGIN ", self.text)
        self.assertNotIn("PRIVATE KEY", self.text)
        self.assertFalse(self.registry.signature_verified)
        self.assertIsNone(self.registry.signature_key_id)
        for key_id in self.registry.key_ids.values():
            self.assertTrue(key_id.startswith("example-"), key_id)


if __name__ == "__main__":
    unittest.main()
