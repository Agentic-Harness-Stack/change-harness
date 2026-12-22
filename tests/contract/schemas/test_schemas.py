from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = repo_root()
SCHEMA_DIR = REPO_ROOT / "spec" / "admission" / "schemas"
for _path in (REPO_ROOT / "src", REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

DATE_TIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$"
)


class ValidationError(AssertionError):
    """A minimal, dependency-free JSON Schema validation failure."""


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def _fail(path: str, message: str) -> None:
    raise ValidationError(f"{path}: {message}")


def _is_type(value: object, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    raise ValidationError(f"unsupported schema type: {expected}")


def _resolve_ref(root: dict[str, Any], ref: str) -> dict[str, Any]:
    if not ref.startswith("#/"):
        raise ValidationError(f"unsupported $ref: {ref}")
    node: Any = root
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or part not in node:
            raise ValidationError(f"cannot resolve $ref: {ref}")
        node = node[part]
    if not isinstance(node, dict):
        raise ValidationError(f"$ref does not point at an object: {ref}")
    return node


def _matches(instance: object, schema: dict[str, Any], root: dict[str, Any], path: str) -> bool:
    try:
        _validate(instance, schema, root, path)
    except ValidationError:
        return False
    return True


def _validate(instance: object, schema: dict[str, Any], root: dict[str, Any], path: str) -> None:
    if "$ref" in schema:
        _validate(instance, _resolve_ref(root, schema["$ref"]), root, path)

    if "const" in schema and instance != schema["const"]:
        _fail(path, f"expected constant {schema['const']!r}, got {instance!r}")
    if "enum" in schema and instance not in schema["enum"]:
        _fail(path, f"{instance!r} is not one of {schema['enum']!r}")

    expected_type = schema.get("type")
    if expected_type is not None:
        allowed = expected_type if isinstance(expected_type, list) else [expected_type]
        if not any(_is_type(instance, item) for item in allowed):
            _fail(path, f"expected type {allowed!r}, got {type(instance).__name__}")

    for key in ("allOf",):
        for sub_schema in schema.get(key, []):
            _validate(instance, sub_schema, root, path)

    if "anyOf" in schema and not any(
        _matches(instance, sub, root, path) for sub in schema["anyOf"]
    ):
        _fail(path, "value does not match any of the anyOf schemas")

    if "oneOf" in schema:
        matches = sum(
            1 for sub in schema["oneOf"] if _matches(instance, sub, root, path)
        )
        if matches != 1:
            _fail(path, f"value matches {matches} oneOf schemas, expected exactly 1")

    if "not" in schema and _matches(instance, schema["not"], root, path):
        _fail(path, "value matches a forbidden 'not' schema")

    if "if" in schema:
        if _matches(instance, schema["if"], root, path):
            if "then" in schema:
                _validate(instance, schema["then"], root, path)
        elif "else" in schema:
            _validate(instance, schema["else"], root, path)

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                _fail(path, f"missing required field {key!r}")
        properties = schema.get("properties", {})
        for key, sub_schema in properties.items():
            if key in instance:
                _validate(instance[key], sub_schema, root, f"{path}.{key}")
        additional = schema.get("additionalProperties", True)
        for key in instance:
            if key in properties:
                continue
            if additional is False:
                _fail(path, f"unexpected field {key!r}")
            elif isinstance(additional, dict):
                _validate(instance[key], additional, root, f"{path}.{key}")
        if "minProperties" in schema and len(instance) < schema["minProperties"]:
            _fail(path, "object has too few properties")

    elif isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            _fail(path, "array has too few items")
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            _fail(path, "array has too many items")
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(instance):
                _validate(item, items, root, f"{path}[{index}]")

    elif isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            _fail(path, "string is shorter than minLength")
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            _fail(path, "string is longer than maxLength")
        if "pattern" in schema and re.search(schema["pattern"], instance) is None:
            _fail(path, f"string does not match {schema['pattern']!r}")
        if schema.get("format") == "date-time" and DATE_TIME.fullmatch(instance) is None:
            _fail(path, "string is not an RFC 3339 date-time with an offset")

    elif isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            _fail(path, "number is below minimum")
        if "maximum" in schema and instance > schema["maximum"]:
            _fail(path, "number is above maximum")


def validate(instance: object, schema: dict[str, Any]) -> None:
    _validate(instance, schema, schema, "$")


def assert_valid(name: str, document: object) -> None:
    validate(document, load_schema(name))


def assert_invalid(name: str, document: object) -> None:
    try:
        validate(document, load_schema(name))
    except ValidationError:
        return
    raise AssertionError(f"expected {name} validation to fail")


class SchemaTests(unittest.TestCase):
    def test_schema_files_parse(self) -> None:
        files = sorted(SCHEMA_DIR.glob("*.schema.json"))
        self.assertTrue(files)
        for path in files:
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(document["$schema"], "https://json-schema.org/draft/2020-12/schema")
            self.assertEqual(document["type"], "object")
            self.assertIn("title", document)

    def test_ledger_event_signature_slot_rejects_forgeries(self) -> None:
        """The optional ledger signature slot must not accept alg=none.

        The slot is optional (legacy events are unsigned), but a document
        that does claim a signature has to name a real algorithm/key. An
        unconstrained alg string would recreate the in-band signature hole
        the permit/evidence schemas had.
        """
        subschema = load_schema("ledger-event.schema.json")["properties"]["signature"]
        self.assertNotIn("signature", load_schema("ledger-event.schema.json")["required"])
        validate(
            {"key_id": "ledger-key-1", "alg": "ed25519", "sig": "AAAA"},
            subschema,
        )
        for forged in (
            {"key_id": "k", "alg": "none", "sig": "AAAA"},
            {"key_id": "k", "alg": "ed25519"},
            {"key_id": "k", "alg": "ed25519", "sig": "AAAA", "extra": 1},
        ):
            with self.subTest(forged=forged):
                with self.assertRaises(ValidationError):
                    validate(forged, subschema)

    def test_in_band_signatures_are_not_a_trust_input(self) -> None:
        """A forged in-band signature must never satisfy the schema.

        The permit/evidence schemas used to allow ``minItems: 0`` with an
        arbitrary ``alg`` string, so a document carrying ``alg=none`` was
        schema-valid even though verify.py never reads this array and all
        trust comes from the external cosign bundle.
        """
        fake = [{"key_id": "attacker-key", "alg": "none", "sig": "AAAA"}]
        for name in ("merge-permit.schema.json", "evidence-bundle.schema.json"):
            with self.subTest(schema=name):
                subschema = load_schema(name)["properties"]["signatures"]
                self.assertEqual(subschema.get("const"), [])
                validate([], subschema)
                with self.assertRaises(ValidationError):
                    validate(fake, subschema)


def _attestation_document(*, omit: tuple[str, ...] = ()) -> dict[str, Any]:
    from agent_attest import Signature, build_attestation

    class Signer:
        def __call__(self, payload: bytes) -> object:
            return Signature(signature="c2lnbmF0dXJl", key_id="key-test")

    values: dict[str, Any] = {
        "attestation_id": "att-1",
        "change_id": "42",
        "repo": "github:example/change-harness",
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "seat": "reviewer-1",
        "principal": "agent-alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "verdict": "APPROVE",
        "issued_at": "2026-11-24T00:00:00Z",
        "expires_at": "2026-11-24T12:00:00Z",
        "tree_sha": "c" * 40,
        "policy_digest": "sha256:" + "1" * 64,
        "evidence_bundle_digest": "sha256:" + "2" * 64,
        "grant_id": "grant-1",
    }
    for name in omit:
        values.pop(name)
    return _flatten_attestation(build_attestation(signer=Signer(), **values))


def _flatten_attestation(document: dict[str, Any]) -> dict[str, Any]:
    envelope = document["envelope"]
    payload = json.loads(base64.b64decode(envelope["payload"]))
    compatibility = document["compatibility"]
    payload["signature"] = compatibility["signature"]
    payload["key_id"] = compatibility["key_id"]
    return payload


class AttestationSchemaTests(unittest.TestCase):
    def test_agent_attest_producer_output_validates(self) -> None:
        document = _attestation_document()
        assert_valid("attestation.schema.json", document)

    def test_nullable_optional_bindings_validate(self) -> None:
        document = _attestation_document(
            omit=("tree_sha", "policy_digest", "evidence_bundle_digest", "grant_id")
        )
        assert_valid("attestation.schema.json", document)
        self.assertIsNone(document["tree_sha"])

    def test_missing_key_id_is_rejected(self) -> None:
        document = _attestation_document()
        document.pop("key_id")
        assert_invalid("attestation.schema.json", document)

    def test_unknown_verdict_is_rejected(self) -> None:
        document = _attestation_document()
        document["verdict"] = "MAYBE"
        assert_invalid("attestation.schema.json", document)

    def test_wrong_sha_shape_is_rejected(self) -> None:
        document = _attestation_document()
        document["head_sha"] = "not-a-sha"
        assert_invalid("attestation.schema.json", document)


class StandingGrantSchemaTests(unittest.TestCase):
    def test_root_example_grant_validates_and_loads(self) -> None:
        from change_harness.root.grants import load_grants

        path = REPO_ROOT / "root" / "standing-grants.example.json"
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        assert_valid("standing-grant.schema.json", document)
        assert_valid("standing-grant.schema.json", load_grants(path))

    def test_signed_grant_with_top_level_quorum_validates(self) -> None:
        document = {
            "schema": "change-harness/standing-grant/v0.1",
            "grant_id": "test",
            "valid_from": "2026-11-23T00:00:00Z",
            "valid_until": "2027-02-28T00:00:00Z",
            "scopes": [{"paths": ["docs/design/**", "templates/hosts/**"]}],
            "forbidden_paths": ["root/**", ".github/**", "scripts/**"],
            "signature": "detached",
            "required_seats": ["qianwen", "workbuddy"],
        }
        assert_valid("standing-grant.schema.json", document)

    def test_missing_grant_id_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "root" / "standing-grants.example.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document.pop("grant_id")
        assert_invalid("standing-grant.schema.json", document)

    def test_empty_scope_list_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "root" / "standing-grants.example.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["scopes"] = []
        assert_invalid("standing-grant.schema.json", document)

    def test_scope_without_paths_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "root" / "standing-grants.example.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["scopes"][0].pop("paths")
        assert_invalid("standing-grant.schema.json", document)


class RuntimeEvidenceSchemaTests(unittest.TestCase):
    @staticmethod
    def _command(root: Path) -> str:
        script = root / "ok.py"
        script.write_text("print('ok')\n", encoding="utf-8")
        return f'"{sys.executable}" "{script}"'

    def test_runtime_producer_output_validates(self) -> None:
        from change_harness.verification.runtime import run_runtime

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "runtime.json"
            result = run_runtime(
                self._command(root), out=out, cwd=root, timeout=60
            )
            self.assertTrue(result["passed"])
            assert_valid("runtime-evidence.schema.json", result)
            assert_valid(
                "runtime-evidence.schema.json",
                json.loads(out.read_text(encoding="utf-8")),
            )

    def test_junit_detail_object_validates(self) -> None:
        from change_harness.verification.runtime import run_runtime

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            junit = root / "junit.xml"
            junit.write_text(
                '<?xml version="1.0"?><testsuite tests="1" failures="0" '
                'errors="0" skipped="0"></testsuite>',
                encoding="utf-8",
            )
            result = run_runtime(
                self._command(root),
                out=root / "runtime.json",
                cwd=root,
                timeout=60,
                junit=junit,
            )
            self.assertEqual(result["junit"]["tests"], 1)
            assert_valid("runtime-evidence.schema.json", result)

    def test_merge_authorization_flag_is_rejected(self) -> None:
        from change_harness.verification.runtime import run_runtime

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = run_runtime(
                self._command(root), out=root / "runtime.json", cwd=root, timeout=60
            )
        result["authorizes_merge"] = True
        assert_invalid("runtime-evidence.schema.json", result)

    def test_missing_duration_is_rejected(self) -> None:
        from change_harness.verification.runtime import run_runtime

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = run_runtime(
                self._command(root), out=root / "runtime.json", cwd=root, timeout=60
            )
        result.pop("duration_ms")
        assert_invalid("runtime-evidence.schema.json", result)

    def test_empty_junit_error_is_rejected(self) -> None:
        from change_harness.verification.runtime import run_runtime

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = run_runtime(
                self._command(root), out=root / "runtime.json", cwd=root, timeout=60
            )
        result["junit"] = {"error": ""}
        assert_invalid("runtime-evidence.schema.json", result)


class VerificationProfileSchemaTests(unittest.TestCase):
    PROFILES = (
        "profiles/change-harness.json",
        "profiles/doc-harness.json",
        "profiles/doc-harness.r1.example.json",
        "tests/fixtures/profiles/doc-harness.example.json",
        "tests/fixtures/profiles/zeren.example.json",
    )

    def test_repository_profiles_validate_and_load(self) -> None:
        from change_harness.verification import load_profile

        for relative in self.PROFILES:
            with self.subTest(profile=relative):
                path = REPO_ROOT / relative
                document = json.loads(path.read_text(encoding="utf-8-sig"))
                assert_valid("verification-profile.schema.json", document)
                load_profile(path)

    def test_missing_ceiling_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "profiles" / "change-harness.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document.pop("autonomy_ceiling")
        assert_invalid("verification-profile.schema.json", document)

    def test_unknown_cadence_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "profiles" / "change-harness.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["cadences"]["hourly"] = ["tests"]
        assert_invalid("verification-profile.schema.json", document)

    def test_phase_without_command_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "profiles" / "change-harness.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["phases"]["tests"].pop("command")
        assert_invalid("verification-profile.schema.json", document)

    def test_external_tests_accepts_modules_and_case_ids(self) -> None:
        document = json.loads(
            (REPO_ROOT / "profiles" / "change-harness.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["external_tests"] = [
            "test_postgres_integration",
            "test_nats_broker",
            "test_auth_tenant.ProductionMTLSTests",
            "tests.test_optional_adapter",
        ]
        assert_valid("verification-profile.schema.json", document)

    def test_external_tests_rejects_a_bare_string(self) -> None:
        document = json.loads(
            (REPO_ROOT / "profiles" / "change-harness.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["external_tests"] = "test_postgres_integration"
        assert_invalid("verification-profile.schema.json", document)

    def test_external_tests_rejects_a_non_identifier(self) -> None:
        document = json.loads(
            (REPO_ROOT / "profiles" / "change-harness.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["external_tests"] = ["tests/test_postgres.py"]
        assert_invalid("verification-profile.schema.json", document)


class PolicyProfileSchemaTests(unittest.TestCase):
    def test_repository_policies_validate_and_load(self) -> None:
        from change_harness.policy import load_policy

        paths = sorted((REPO_ROOT / "policies").glob("*.policy.json"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(policy=path.name):
                document = json.loads(path.read_text(encoding="utf-8-sig"))
                assert_valid("policy-profile.schema.json", document)
                load_policy(path)

    def test_missing_c0_list_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "policies" / "change-harness.policy.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document.pop("c0")
        assert_invalid("policy-profile.schema.json", document)

    def test_unknown_default_risk_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "policies" / "change-harness.policy.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["default_risk"] = "R9"
        assert_invalid("policy-profile.schema.json", document)

    def test_c0_approval_policy_shape_is_schema_validated(self) -> None:
        document = json.loads(
            (REPO_ROOT / "policies" / "change-harness.policy.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["c0_approval"] = {"root_threshold": 1, "seat_threshold": 2}
        assert_invalid("policy-profile.schema.json", document)
        document["c0_approval"] = {"root_threshold": 2, "seat_threshold": 2}
        assert_valid("policy-profile.schema.json", document)
        document["c0_approval"] = {"root_threshold": 2}
        assert_invalid("policy-profile.schema.json", document)

    def test_c0_profile_is_schema_validated(self) -> None:
        document = json.loads(
            (REPO_ROOT / "policies" / "change-harness.policy.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["c0_profile"] = "single-owner"
        assert_valid("policy-profile.schema.json", document)
        document["c0_profile"] = "multi-custodian"
        assert_valid("policy-profile.schema.json", document)
        document["c0_profile"] = "minimal"
        assert_valid("policy-profile.schema.json", document)
        document["c0_profile"] = "threshold"
        assert_valid("policy-profile.schema.json", document)
        document["c0_profile"] = "unknown"
        assert_invalid("policy-profile.schema.json", document)

    def test_unknown_field_is_rejected(self) -> None:
        document = json.loads(
            (REPO_ROOT / "policies" / "change-harness.policy.json").read_text(
                encoding="utf-8-sig"
            )
        )
        document["unexpected"] = True
        assert_invalid("policy-profile.schema.json", document)


class LedgerEventSchemaTests(unittest.TestCase):
    @staticmethod
    def event(event_type: str, **extra: Any) -> dict[str, Any]:
        document: dict[str, Any] = {
            "schema": "change-harness/ledger-event/v0.1",
            "seq": 1,
            "prev": "sha256:" + "0" * 64,
            "type": event_type,
            "repo": "Agentic-Harness-Stack/change-harness",
            "pr": 42,
            "permit_id": "permit-1",
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "result_tree_sha": "c" * 40,
            "report_digest": "sha256:" + "d" * 64,
            "evidence_bundle_digest": "sha256:" + "e" * 64,
            "at": "2026-11-24T00:00:00.000Z",
            "state": event_type,
        }
        document.update(extra)
        return document

    def test_consumed_event_validates(self) -> None:
        assert_valid("ledger-event.schema.json", self.event("CONSUMED"))

    def test_merged_event_validates(self) -> None:
        assert_valid(
            "ledger-event.schema.json",
            self.event(
                "MERGED",
                seq=2,
                consumed_seq=1,
                merge_commit_sha="f" * 40,
            ),
        )

    def test_failed_event_validates(self) -> None:
        assert_valid(
            "ledger-event.schema.json",
            self.event(
                "FAILED",
                seq=2,
                consumed_seq=1,
                reason="landed tree mismatch",
                merge_commit_sha="f" * 40,
            ),
        )

    def test_merged_event_without_consumed_seq_is_rejected(self) -> None:
        document = self.event("MERGED", merge_commit_sha="f" * 40)
        assert_invalid("ledger-event.schema.json", document)

    def test_failed_event_without_reason_is_rejected(self) -> None:
        document = self.event("FAILED", consumed_seq=1)
        assert_invalid("ledger-event.schema.json", document)

    def test_unknown_event_type_is_rejected(self) -> None:
        document = self.event("CONSUMED")
        document["type"] = "REPLAY"
        assert_invalid("ledger-event.schema.json", document)

    def test_broken_chain_digest_is_rejected(self) -> None:
        document = self.event("CONSUMED")
        document["prev"] = "deadbeef"
        assert_invalid("ledger-event.schema.json", document)

    def test_missing_seq_is_rejected(self) -> None:
        document = copy.deepcopy(self.event("CONSUMED"))
        document.pop("seq")
        assert_invalid("ledger-event.schema.json", document)

    def test_permit_linkage_fields_validate(self) -> None:
        assert_valid(
            "ledger-event.schema.json",
            self.event(
                "MERGED",
                seq=2,
                consumed_seq=1,
                merge_commit_sha="f" * 40,
                permit_digest="sha256:" + "1" * 64,
                consumption_slot="slot-1",
                check_run_id=99,
            ),
        )

    def test_a_malformed_permit_digest_is_rejected(self) -> None:
        document = self.event(
            "CONSUMED", permit_digest="sha256:not-a-digest"
        )
        assert_invalid("ledger-event.schema.json", document)

    def test_lease_acquired_and_lease_linked_events_validate(self) -> None:
        assert_valid(
            "ledger-event.schema.json",
            self.event(
                "LEASE_ACQUIRED",
                seq=1,
                lease_owner="merger-a",
                lease_attempt=1,
                lease_fence=1,
                lease_deadline="2026-11-24T00:05:00Z",
            ),
        )
        assert_valid(
            "ledger-event.schema.json",
            self.event(
                "CONSUMED",
                seq=2,
                lease_seq=1,
                decision_receipt_digest="sha256:" + "1" * 64,
                c0_approval_digest="sha256:" + "2" * 64,
            ),
        )
        assert_invalid(
            "ledger-event.schema.json",
            self.event("LEASE_ACQUIRED", lease_attempt=1, lease_fence=1),
        )

    def test_failed_event_may_link_a_lease_without_consumed_seq(self) -> None:
        assert_valid(
            "ledger-event.schema.json",
            self.event("FAILED", seq=2, lease_seq=1, reason="merge failed"),
        )
        assert_invalid(
            "ledger-event.schema.json",
            self.event("FAILED", reason="merge failed"),
        )


class ReceiptSchemaTests(unittest.TestCase):
    @staticmethod
    def fixture() -> dict[str, Any]:
        return json.loads(
            (REPO_ROOT / "tests" / "fixtures" / "ledger-receipt-binding.json")
            .read_text(encoding="utf-8")
        )

    def test_fixture_receipt_validates(self) -> None:
        assert_valid("receipt.schema.json", self.fixture()["receipt"])

    def test_ledger_binding_fields_are_typed(self) -> None:
        receipt = self.fixture()["receipt"]
        receipt["consumed_seq"] = 0
        assert_invalid("receipt.schema.json", receipt)
        receipt = self.fixture()["receipt"]
        receipt["ledger_records_digest"] = "sha256:abc"
        assert_invalid("receipt.schema.json", receipt)
        receipt = self.fixture()["receipt"]
        receipt["merge_style"] = "octopus"
        assert_invalid("receipt.schema.json", receipt)

    def test_a_receipt_without_the_optional_binding_fields_still_validates(self) -> None:
        receipt = self.fixture()["receipt"]
        for field in (
            "permit_digest",
            "head_tree_sha",
            "result_tree_sha",
            "consumption_slot",
            "pr",
            "consumed_seq",
            "ledger_records_digest",
            "merge_style",
        ):
            receipt.pop(field)
        assert_valid("receipt.schema.json", receipt)


if __name__ == "__main__":
    unittest.main()
