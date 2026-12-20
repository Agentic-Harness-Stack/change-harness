"""Read-only characterization of ``scripts/permit_issue.py``.

Part of #321 (one complexity hotspot per PR).  ``permit_issue.py`` is the
permit issuer: it validates an evidence bundle against the gate authority
requirements, reads the live trust anchors (TTL ceiling, gates.lock epoch,
revocation list), and calls ``build_permit``.  It was pinned by
``GATE_SCRIPT_FILES`` but only exercised end-to-end through a subprocess by
``test_permit_issue_audit.py`` (10 cases), leaving most fail-closed branches
uncharacterized.

This file adds **zero production changes**.  The script is loaded in memory
under a private module name via ``importlib.util.spec_from_file_location`` so
its ``__main__`` guard never fires, ``sys.modules['permit_issue']`` and
``sys.path`` stay untouched, and no pinned gate script is modified.  Every
external port is injected in-file (``sys.argv`` via ``mock.patch.object``,
``build_permit`` left real because it is a pure function, all filesystem I/O
confined to ``tempfile.TemporaryDirectory``).  No test-to-test imports, no
``helpers.py`` dependency, no reserved fixture names, no bare ``assert``,
no network.
"""

from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO = repo_root()
_SCRIPT = _REPO / "scripts" / "permit_issue.py"
_SPEC = importlib.util.spec_from_file_location(
    "_ch_permit_issue_characterization", _SCRIPT
)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError(f"cannot load {_SCRIPT}")
pi = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pi)

_HASH_A = "sha256:" + "a" * 64
_HASH_B = "sha256:" + "b" * 64
_HASH_C = "sha256:" + "c" * 64
_HASH_D = "sha256:" + "d" * 64
_HASH_E = "sha256:" + "e" * 64
_HASH_F = "sha256:" + "f" * 64
_LEGACY = pi.digest({"seats": ["author", "reviewer", "verifier"]})

_GATES_TEXT = """schema: change-harness/gates-lock/v0.1
epoch: 5
created_at: "2026-11-24T00:00:00Z"
pins:
  gate_scripts_digest: sha256:REPLACE
"""
_REVOCATIONS_DOC = {
    "schema": "change-harness/revocations/v0.1",
    "epoch": 0,
    "revoked": [],
}
_TRUST_POLICY = {"constraints": {"max_permit_ttl_seconds": 600}}


def _bundle(risk: str = "R0", **overrides: object) -> dict:
    """Minimal evidence bundle containing every field build_permit reads."""
    doc: dict = {
        "schema": "change-harness/evidence-bundle/v0.1",
        "repo": "Agentic-Harness-Stack/change-harness",
        "change_id": "1",
        "contract_digest": "sha256:" + "1" * 64,
        "subject": {
            "base_sha": "a" * 40,
            "head_sha": "b" * 40,
            "tree_sha": "c" * 40,
            "patch_digest": "sha256:" + "2" * 64,
        },
        "policy": {
            "bundle_digest": "sha256:" + "3" * 64,
            "engine_version": "test",
            "risk_class": risk,
        },
        "ci_oidc": {"verified": True},
    }
    doc.update(overrides)
    return doc


def _admission(authority: str = _HASH_A, **overrides: object) -> dict:
    doc: dict = {
        "ok": True,
        "verification_passed": True,
        "authority_set_hash": authority,
    }
    doc.update(overrides)
    return doc


def _verification(report: str = _HASH_B, artifact: str = _HASH_C) -> dict:
    return {
        "passed": True,
        "risk": "R1",
        "report_digest": report,
        "artifact_digest": artifact,
    }


def _quorum(authority: str = _HASH_A, **overrides: object) -> dict:
    doc: dict = {
        "verdict_digest": _HASH_D,
        "authority_set_hash": authority,
        "attestation_set_digest": _HASH_E,
        "registry_digest": _HASH_F,
        "accepted_principals": ["reviewer-a"],
        "required_seats": 1,
    }
    doc.update(overrides)
    return doc


def _r1_bundle() -> dict:
    return _bundle(
        "R1",
        admission=_admission(),
        verification=_verification(),
        admission_quorum=_quorum(),
    )


class RiskClassTests(unittest.TestCase):
    def test_reads_uppercased_stripped_risk(self) -> None:
        self.assertEqual(pi._risk_class(_bundle("  r1  ")), "R1")

    def test_r0_is_preserved(self) -> None:
        self.assertEqual(pi._risk_class(_bundle("R0")), "R0")

    def test_missing_policy_returns_empty(self) -> None:
        doc = _bundle()
        doc.pop("policy")
        self.assertEqual(pi._risk_class(doc), "")

    def test_non_object_policy_returns_empty(self) -> None:
        self.assertEqual(pi._risk_class({"policy": ["R1"]}), "")

    def test_non_string_risk_returns_empty(self) -> None:
        self.assertEqual(pi._risk_class({"policy": {"risk_class": 7}}), "")

    def test_missing_risk_key_returns_empty(self) -> None:
        self.assertEqual(pi._risk_class({"policy": {}}), "")


class ValidateGateBundleTests(unittest.TestCase):
    def test_r0_skips_all_gate_authority_checks(self) -> None:
        self.assertEqual(pi.validate_gate_bundle(_bundle("R0")), [])

    def test_r0_with_malformed_bodies_still_passes(self) -> None:
        doc = _bundle("R0", admission="not-a-dict", verification="not-a-dict")
        self.assertEqual(pi.validate_gate_bundle(doc), [])

    def test_blank_risk_requires_a_risk_class(self) -> None:
        self.assertEqual(
            pi.validate_gate_bundle(_bundle("   ")),
            ["bundle policy risk_class is required for a non-R0 permit"],
        )

    def test_non_r0_requires_an_admission_object(self) -> None:
        self.assertEqual(
            pi.validate_gate_bundle(_bundle("R1")),
            ["R1 change requires an admission object"],
        )

    def test_non_dict_admission_is_refused(self) -> None:
        doc = _bundle("R1", admission="nope", verification=_verification())
        self.assertEqual(
            pi.validate_gate_bundle(doc),
            ["R1 change requires an admission object"],
        )

    def test_false_admission_ok_is_reported(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(ok=False),
            verification=_verification(),
            admission_quorum=_quorum(),
        )
        self.assertIn("R1 change admission did not pass", pi.validate_gate_bundle(doc))

    def test_missing_verification_passed_is_reported(self) -> None:
        adm = _admission()
        adm.pop("verification_passed")
        doc = _bundle("R1", admission=adm, verification=_verification(), admission_quorum=_quorum())
        self.assertIn(
            "R1 change admission verification did not pass",
            pi.validate_gate_bundle(doc),
        )

    def test_non_string_authority_is_reported(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(authority=123),
            verification=_verification(),
            admission_quorum=_quorum(authority=123),
        )
        self.assertIn(
            "R1 change requires a non-empty admission authority_set_hash",
            pi.validate_gate_bundle(doc),
        )

    def test_malformed_authority_is_reported(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(authority="sha256:XYZ"),
            verification=_verification(),
            admission_quorum=_quorum(authority="sha256:XYZ"),
        )
        errors = pi.validate_gate_bundle(doc)
        self.assertIn(
            "R1 change requires a non-empty admission authority_set_hash", errors
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash is not "
            "sha256:<64 lowercase hex>",
            errors,
        )

    def test_legacy_placeholder_authority_is_reported(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(authority=_LEGACY),
            verification=_verification(),
            admission_quorum=_quorum(authority=_LEGACY),
        )
        errors = pi.validate_gate_bundle(doc)
        self.assertIn(
            "R1 change admission authority_set_hash is the legacy placeholder", errors
        )
        self.assertIn(
            "R1 change admission_quorum authority_set_hash is the legacy placeholder",
            errors,
        )

    def test_missing_verification_report_is_reported(self) -> None:
        doc = _bundle("R1", admission=_admission(), admission_quorum=_quorum())
        self.assertIn(
            "R1 change requires a verification report",
            pi.validate_gate_bundle(doc),
        )

    def test_verification_missing_report_digest_is_reported(self) -> None:
        ver = _verification(report="")
        doc = _bundle("R1", admission=_admission(), verification=ver, admission_quorum=_quorum())
        self.assertIn(
            "R1 change verification report is missing report_digest",
            pi.validate_gate_bundle(doc),
        )

    def test_verification_missing_artifact_digest_is_reported(self) -> None:
        ver = _verification()
        ver["artifact_digest"] = None
        doc = _bundle("R1", admission=_admission(), verification=ver, admission_quorum=_quorum())
        self.assertIn(
            "R1 change verification report is missing artifact_digest",
            pi.validate_gate_bundle(doc),
        )

    def test_both_verification_digests_missing_are_reported(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(),
            verification={},
            admission_quorum=_quorum(),
        )
        errors = pi.validate_gate_bundle(doc)
        self.assertIn("R1 change verification report is missing report_digest", errors)
        self.assertIn("R1 change verification report is missing artifact_digest", errors)

    def test_valid_bound_quorum_passes(self) -> None:
        self.assertEqual(pi.validate_gate_bundle(_r1_bundle()), [])

    def test_quorum_non_object_is_reported(self) -> None:
        doc = _r1_bundle()
        doc["admission_quorum"] = "not-a-dict"
        self.assertIn(
            "R1 change admission_quorum is not an object",
            pi.validate_gate_bundle(doc),
        )

    def test_quorum_missing_digest_is_reported(self) -> None:
        doc = _r1_bundle()
        doc["admission_quorum"].pop("verdict_digest")
        self.assertIn(
            "R1 change admission_quorum verdict_digest is not "
            "sha256:<64 lowercase hex>",
            pi.validate_gate_bundle(doc),
        )

    def test_quorum_authority_mismatch_with_admission_is_reported(self) -> None:
        doc = _r1_bundle()
        doc["admission_quorum"]["authority_set_hash"] = _HASH_D
        self.assertIn(
            "R1 change admission_quorum authority_set_hash does not match admission",
            pi.validate_gate_bundle(doc),
        )

    def test_quorum_bad_registry_version_is_reported(self) -> None:
        doc = _r1_bundle()
        doc["admission_quorum"]["registry_version"] = True
        self.assertIn(
            "R1 change admission_quorum registry_version is not a non-negative integer",
            pi.validate_gate_bundle(doc),
        )

    def test_quorum_blank_signature_key_id_is_reported(self) -> None:
        doc = _r1_bundle()
        doc["admission_quorum"]["registry_signature_key_id"] = "  "
        self.assertIn(
            "R1 change admission_quorum registry_signature_key_id is invalid",
            pi.validate_gate_bundle(doc),
        )

    def test_legacy_gate_admission_without_quorum_requires_accepted_principals(self) -> None:
        doc = _bundle(
            "R1", admission=_admission(), verification=_verification()
        )
        self.assertIn(
            "R1 change requires admission_quorum or an equivalent gate admission",
            pi.validate_gate_bundle(doc),
        )

    def test_legacy_gate_admission_empty_accepted_principals_is_refused(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(accepted_principals=[], required_seats=1),
            verification=_verification(),
        )
        self.assertIn(
            "R1 change requires admission_quorum or an equivalent gate admission",
            pi.validate_gate_bundle(doc),
        )

    def test_legacy_gate_admission_bool_required_seats_is_refused(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(accepted_principals=["reviewer-a"], required_seats=True),
            verification=_verification(),
        )
        self.assertIn(
            "R1 change admission has no positive required_seats",
            pi.validate_gate_bundle(doc),
        )

    def test_legacy_gate_admission_zero_required_seats_is_refused(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(accepted_principals=["reviewer-a"], required_seats=0),
            verification=_verification(),
        )
        self.assertIn(
            "R1 change admission has no positive required_seats",
            pi.validate_gate_bundle(doc),
        )

    def test_legacy_gate_admission_insufficient_principals_is_refused(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(accepted_principals=["reviewer-a", "reviewer-a"], required_seats=2),
            verification=_verification(),
        )
        self.assertIn(
            "R1 change admission accepted principals do not meet required seats",
            pi.validate_gate_bundle(doc),
        )

    def test_legacy_gate_admission_with_enough_principals_passes(self) -> None:
        doc = _bundle(
            "R1",
            admission=_admission(
                accepted_principals=["reviewer-a", "reviewer-b"], required_seats=2
            ),
            verification=_verification(),
        )
        self.assertEqual(pi.validate_gate_bundle(doc), [])

    def test_all_errors_accumulate_in_order(self) -> None:
        adm = _admission(authority="bad", ok=False, verification_passed=False)
        doc = _bundle("R2", admission=adm, verification={}, admission_quorum="bad")
        errors = pi.validate_gate_bundle(doc)
        self.assertEqual(errors[0], "R2 change admission did not pass")
        self.assertEqual(errors[1], "R2 change admission verification did not pass")
        self.assertEqual(
            errors[2],
            "R2 change requires a non-empty admission authority_set_hash",
        )
        self.assertEqual(errors[3], "R2 change verification report is missing report_digest")
        self.assertEqual(errors[4], "R2 change verification report is missing artifact_digest")
        self.assertEqual(errors[5], "R2 change admission_quorum is not an object")


class MaxPermitTtlTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "trust-policy.json"

    def write(self, text: str, *, encoding: str = "utf-8") -> None:
        self.path.write_text(text, encoding=encoding)

    def test_missing_file_is_refused(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            pi.max_permit_ttl(self.path)
        self.assertIn("trust policy not found:", str(ctx.exception))

    def test_invalid_json_is_refused(self) -> None:
        self.write("{not-json")
        with self.assertRaises(ValueError) as ctx:
            pi.max_permit_ttl(self.path)
        self.assertIn("invalid max_permit_ttl_seconds in", str(ctx.exception))

    def test_missing_constraints_key_is_refused(self) -> None:
        self.write(json.dumps({}))
        with self.assertRaises(ValueError) as ctx:
            pi.max_permit_ttl(self.path)
        self.assertIn("invalid max_permit_ttl_seconds in", str(ctx.exception))

    def test_non_object_policy_is_refused(self) -> None:
        self.write(json.dumps([1, 2]))
        with self.assertRaises(ValueError):
            pi.max_permit_ttl(self.path)

    def test_missing_value_is_refused(self) -> None:
        self.write(json.dumps({"constraints": {}}))
        with self.assertRaises(ValueError):
            pi.max_permit_ttl(self.path)

    def test_string_value_is_refused(self) -> None:
        self.write(json.dumps({"constraints": {"max_permit_ttl_seconds": "600"}}))
        with self.assertRaises(ValueError) as ctx:
            pi.max_permit_ttl(self.path)
        self.assertIn("'600'", str(ctx.exception))

    def test_bool_value_is_refused(self) -> None:
        self.write(json.dumps({"constraints": {"max_permit_ttl_seconds": True}}))
        with self.assertRaises(ValueError):
            pi.max_permit_ttl(self.path)

    def test_zero_is_refused(self) -> None:
        self.write(json.dumps({"constraints": {"max_permit_ttl_seconds": 0}}))
        with self.assertRaises(ValueError):
            pi.max_permit_ttl(self.path)

    def test_above_ceiling_is_refused(self) -> None:
        self.write(json.dumps({"constraints": {"max_permit_ttl_seconds": 86401}}))
        with self.assertRaises(ValueError):
            pi.max_permit_ttl(self.path)

    def test_lower_bound_is_accepted(self) -> None:
        self.write(json.dumps({"constraints": {"max_permit_ttl_seconds": 1}}))
        self.assertEqual(pi.max_permit_ttl(self.path), 1)

    def test_upper_bound_is_accepted(self) -> None:
        self.write(json.dumps({"constraints": {"max_permit_ttl_seconds": 86400}}))
        self.assertEqual(pi.max_permit_ttl(self.path), 86400)

    def test_utf8_bom_is_tolerated(self) -> None:
        self.write(
            "\ufeff" + json.dumps({"constraints": {"max_permit_ttl_seconds": 42}})
        )
        self.assertEqual(pi.max_permit_ttl(self.path), 42)


class GatesAnchorTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "gates.lock"

    def test_missing_gates_file_has_no_digest(self) -> None:
        self.assertIsNone(pi._gates_digest(self.path))

    def test_missing_gates_file_has_no_epoch(self) -> None:
        self.assertIsNone(pi._gates_epoch(self.path))

    def test_digest_is_sha256_of_file_bytes(self) -> None:
        raw = b"schema: x\nepoch: 3\n"
        self.path.write_bytes(raw)
        self.assertEqual(
            pi._gates_digest(self.path),
            "sha256:" + hashlib.sha256(raw).hexdigest(),
        )

    def test_epoch_ignores_indented_lines(self) -> None:
        self.path.write_text("schema: x\n  epoch: 3\nepoch: 17\npins: {}\n", encoding="utf-8")
        self.assertEqual(pi._gates_epoch(self.path), 17)

    def test_epoch_absent_returns_none(self) -> None:
        self.path.write_text("schema: x\npins: {}\n", encoding="utf-8")
        self.assertIsNone(pi._gates_epoch(self.path))

    def test_non_numeric_epoch_line_returns_none(self) -> None:
        self.path.write_text("epoch: not-a-number\n", encoding="utf-8")
        self.assertIsNone(pi._gates_epoch(self.path))


class LoadRevocationsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "revocations.json"

    def write(self, doc: object) -> None:
        self.path.write_text(json.dumps(doc), encoding="utf-8")

    def test_absent_required_list_is_refused(self) -> None:
        errors, value = pi.load_revocations(self.path, required=True)
        self.assertEqual(errors, [f"revocation list is required but missing: {self.path}"])
        self.assertIsNone(value)

    def test_absent_optional_list_is_allowed(self) -> None:
        self.assertEqual(pi.load_revocations(self.path, required=False), ([], None))

    def test_unreadable_json_is_refused(self) -> None:
        self.path.write_text("{not-json", encoding="utf-8")
        errors, value = pi.load_revocations(self.path, required=True)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("revocation list is unreadable:"))
        self.assertIsNone(value)

    def test_non_object_document_is_refused(self) -> None:
        self.write([1, 2])
        self.assertEqual(
            pi.load_revocations(self.path, required=True),
            (["revocation list must be a JSON object"], None),
        )

    def test_wrong_schema_is_refused(self) -> None:
        self.write({"schema": "other/v9", "revoked": []})
        self.assertEqual(
            pi.load_revocations(self.path, required=True),
            (
                [f"revocation list schema must be {pi.REVOCATIONS_SCHEMA}"],
                None,
            ),
        )

    def test_missing_revoked_array_is_refused(self) -> None:
        self.write({"schema": pi.REVOCATIONS_SCHEMA})
        self.assertEqual(
            pi.load_revocations(self.path, required=True),
            (["revocation list must carry a revoked array"], None),
        )

    def test_non_object_entry_is_refused(self) -> None:
        self.write({"schema": pi.REVOCATIONS_SCHEMA, "revoked": ["oops"]})
        self.assertEqual(
            pi.load_revocations(self.path, required=True),
            (["revocation 0 must be an object"], None),
        )

    def test_entry_missing_all_fields_is_refused(self) -> None:
        self.write({"schema": pi.REVOCATIONS_SCHEMA, "revoked": [{}]})
        self.assertEqual(
            pi.load_revocations(self.path, required=True),
            (
                [
                    "revocation 0 is missing key_id",
                    "revocation 0 is missing reason",
                    "revocation 0 is missing revoked_at",
                ],
                None,
            ),
        )

    def test_entry_non_string_field_is_refused(self) -> None:
        self.write(
            {
                "schema": pi.REVOCATIONS_SCHEMA,
                "revoked": [
                    {"key_id": "k", "reason": 7, "revoked_at": "2026-01-01T00:00:00Z"}
                ],
            }
        )
        self.assertEqual(
            pi.load_revocations(self.path, required=True),
            (["revocation 0 is missing reason"], None),
        )

    def test_entry_blank_field_is_refused(self) -> None:
        self.write(
            {
                "schema": pi.REVOCATIONS_SCHEMA,
                "revoked": [
                    {"key_id": "  ", "reason": "r", "revoked_at": "t"}
                ],
            }
        )
        self.assertEqual(
            pi.load_revocations(self.path, required=True),
            (["revocation 0 is missing key_id"], None),
        )

    def test_multiple_entries_report_indexed_errors(self) -> None:
        self.write(
            {
                "schema": pi.REVOCATIONS_SCHEMA,
                "revoked": [
                    {"key_id": "k", "reason": "r", "revoked_at": "t"},
                    {"key_id": "k2"},
                    "oops",
                ],
            }
        )
        errors, value = pi.load_revocations(self.path, required=True)
        self.assertEqual(
            errors,
            [
                "revocation 1 is missing reason",
                "revocation 1 is missing revoked_at",
                "revocation 2 must be an object",
            ],
        )
        self.assertIsNone(value)

    def test_valid_empty_list_returns_its_digest(self) -> None:
        self.write(_REVOCATIONS_DOC)
        errors, value = pi.load_revocations(self.path, required=True)
        self.assertEqual(errors, [])
        self.assertEqual(value, pi.digest(_REVOCATIONS_DOC))

    def test_valid_nonempty_list_returns_its_digest(self) -> None:
        doc = {
            "schema": pi.REVOCATIONS_SCHEMA,
            "revoked": [
                {"key_id": "k1", "reason": "rotated", "revoked_at": "2026-01-01T00:00:00Z"}
            ],
        }
        self.write(doc)
        self.assertEqual(pi.load_revocations(self.path, required=False), ([], pi.digest(doc)))


class _MainHarness(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.gates = self.root / "gates.lock"
        self.gates.write_text(_GATES_TEXT, encoding="utf-8")
        self.trust_policy = self.root / "trust-policy.json"
        self.trust_policy.write_text(json.dumps(_TRUST_POLICY), encoding="utf-8")
        self.revocations = self.root / "revocations.json"
        self.revocations.write_text(json.dumps(_REVOCATIONS_DOC), encoding="utf-8")
        self.bundle_path = self.root / "evidence.json"
        self.out = self.root / "permit.json"

    def invoke(
        self,
        *extra: str,
        bundle: dict | None = None,
        bundle_text: str | None = None,
        gates: Path | None = None,
        trust_policy: Path | None = None,
        revocations: Path | None = None,
    ) -> tuple[int, dict]:
        if bundle_text is not None:
            self.bundle_path.write_text(bundle_text, encoding="utf-8")
        else:
            self.bundle_path.write_text(
                json.dumps(bundle if bundle is not None else _bundle("R0")),
                encoding="utf-8",
            )
        argv = [
            "permit-issue",
            "--bundle",
            str(self.bundle_path),
            "--out",
            str(self.out),
            "--gates",
            str(gates if gates is not None else self.gates),
            "--trust-policy",
            str(trust_policy if trust_policy is not None else self.trust_policy),
            "--revocations",
            str(revocations if revocations is not None else self.revocations),
            *extra,
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            rc = pi.main()
        return rc, json.loads(stdout.getvalue())

    def read_permit(self) -> dict:
        return json.loads(self.out.read_text(encoding="utf-8"))


class MainFailurePathTests(_MainHarness):
    def test_invalid_bundle_json_raises(self) -> None:
        with self.assertRaises(json.JSONDecodeError):
            self.invoke(bundle_text="{not-json")

    def test_gate_authority_errors_short_circuit_before_any_output(self) -> None:
        rc, payload = self.invoke(bundle=_bundle("R1"))
        self.assertEqual(rc, 1)
        self.assertEqual(
            payload, {"ok": False, "errors": ["R1 change requires an admission object"]}
        )
        self.assertFalse(self.out.exists())

    def test_revocation_errors_short_circuit_before_any_output(self) -> None:
        self.revocations.write_text("{not-json", encoding="utf-8")
        rc, payload = self.invoke(
            "--app-id", "1", "--installation-id", "2", bundle=_r1_bundle()
        )
        self.assertEqual(rc, 1)
        self.assertEqual(len(payload["errors"]), 1)
        self.assertTrue(payload["errors"][0].startswith("revocation list is unreadable:"))
        self.assertFalse(self.out.exists())

    def test_missing_trust_policy_is_reported_as_a_value_error(self) -> None:
        rc, payload = self.invoke(
            trust_policy=self.root / "absent.json", bundle=_bundle("R0")
        )
        self.assertEqual(rc, 1)
        self.assertTrue(payload["errors"][0].startswith("trust policy not found:"))
        self.assertFalse(self.out.exists())

    def test_ttl_above_the_policy_ceiling_is_refused(self) -> None:
        rc, payload = self.invoke("--ttl-seconds", "601", bundle=_bundle("R0"))
        self.assertEqual(rc, 1)
        self.assertIn("ttl_seconds must be in [1, 600]", payload["errors"][0])
        self.assertFalse(self.out.exists())

    def test_non_integer_ttl_is_rejected_by_argparse(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            self.invoke("--ttl-seconds", "abc", bundle=_bundle("R0"))
        self.assertEqual(ctx.exception.code, 2)

    def test_non_r0_without_app_ids_is_refused_by_the_permit_builder(self) -> None:
        rc, payload = self.invoke(bundle=_r1_bundle())
        self.assertEqual(rc, 1)
        self.assertIn("non-R0 permits require explicit app_id, installation_id", payload["errors"][0])
        self.assertFalse(self.out.exists())

    def test_non_r0_without_revocation_list_is_refused(self) -> None:
        rc, payload = self.invoke(
            "--app-id", "1", "--installation-id", "2",
            revocations=self.root / "missing.json",
            bundle=_r1_bundle(),
        )
        self.assertEqual(rc, 1)
        self.assertTrue(payload["errors"][0].startswith("revocation list is required"))
        self.assertFalse(self.out.exists())

    def test_explicit_revocation_digest_does_not_require_the_list(self) -> None:
        rc, payload = self.invoke(
            "--app-id", "1", "--installation-id", "2",
            "--revocation-digest", _HASH_A,
            revocations=self.root / "missing.json",
            bundle=_r1_bundle(),
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(self.read_permit()["revocation_digest"], _HASH_A)


class MainSuccessPathTests(_MainHarness):
    def test_r0_success_prints_ok_and_writes_permit(self) -> None:
        rc, payload = self.invoke(bundle=_bundle("R0"))
        self.assertEqual(rc, 0, payload)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["out"], str(self.out))
        self.assertEqual(payload["permit_id"], self.read_permit()["permit_id"])

    def test_r0_permit_carries_the_anchors_from_gates_lock(self) -> None:
        self.invoke(bundle=_bundle("R0"))
        permit = self.read_permit()
        self.assertEqual(permit["epoch"], 5)
        self.assertEqual(
            permit["gate_digest"],
            "sha256:" + hashlib.sha256(self.gates.read_bytes()).hexdigest(),
        )
        self.assertEqual(permit["revocation_digest"], pi.digest(_REVOCATIONS_DOC))

    def test_r0_permit_has_the_expected_schema_and_defaults(self) -> None:
        self.invoke(bundle=_bundle("R0"))
        permit = self.read_permit()
        self.assertEqual(permit["schema"], "change-harness/merge-permit/v0.1")
        self.assertEqual(permit["phase"], "consumption")
        self.assertEqual(permit["risk_class"], "R0")
        self.assertEqual(permit["app_id"], 0)
        self.assertEqual(permit["installation_id"], 0)
        self.assertEqual(permit["check_run_id"], 0)
        self.assertEqual(permit["ledger_seq"], 1)
        self.assertEqual(permit["signatures"], [])

    def test_candidate_tree_emits_a_v02_permit(self) -> None:
        rc, payload = self.invoke(
            "--candidate-tree-sha",
            "e" * 40,
            "--require-candidate-tree",
            bundle=_bundle("R0"),
        )
        self.assertEqual(rc, 0, payload)
        permit = self.read_permit()
        self.assertEqual(permit["schema"], "change-harness/merge-permit/v0.2")
        self.assertEqual(permit["candidate_tree_sha"], "e" * 40)
        self.assertEqual(permit["result_tree_sha"], "e" * 40)

    def test_r0_output_file_is_sorted_canonical_json(self) -> None:
        self.invoke(bundle=_bundle("R0"))
        raw = self.out.read_text(encoding="utf-8")
        self.assertEqual(raw, json.dumps(self.read_permit(), indent=2, sort_keys=True))

    def test_missing_gates_file_still_allows_an_r0_permit(self) -> None:
        rc, payload = self.invoke(gates=self.root / "absent.lock", bundle=_bundle("R0"))
        self.assertEqual(rc, 0, payload)
        permit = self.read_permit()
        self.assertEqual(permit["epoch"], 1)
        self.assertEqual(
            permit["gate_digest"],
            pi.digest({"gate": "change-harness", "version": "0.3.2"}),
        )

    def test_gates_file_without_epoch_still_allows_an_r0_permit(self) -> None:
        self.gates.write_text("schema: x\npins: {}\n", encoding="utf-8")
        rc, payload = self.invoke(bundle=_bundle("R0"))
        self.assertEqual(rc, 0, payload)
        self.assertEqual(self.read_permit()["epoch"], 1)

    def test_explicit_epoch_and_gate_digest_override_the_gates_lock(self) -> None:
        self.invoke(
            "--epoch", "9", "--gate-digest", _HASH_D, bundle=_bundle("R0")
        )
        permit = self.read_permit()
        self.assertEqual(permit["epoch"], 9)
        self.assertEqual(permit["gate_digest"], _HASH_D)

    def test_cli_scalars_are_forwarded_into_the_permit(self) -> None:
        self.invoke(
            "--ttl-seconds", "30",
            "--check-run-id", "77",
            "--ledger-seq", "12",
            "--merge-group-ref", "refs/heads/queue/pr-9",
            "--app-id", "321",
            "--installation-id", "654",
            bundle=_bundle("R0"),
        )
        permit = self.read_permit()
        self.assertEqual(permit["check_run_id"], 77)
        self.assertEqual(permit["ledger_seq"], 12)
        self.assertEqual(permit["merge_group_ref"], "refs/heads/queue/pr-9")
        self.assertEqual(permit["app_id"], 321)
        self.assertEqual(permit["installation_id"], 654)

    def test_r1_success_binds_admission_and_verification_digests(self) -> None:
        rc, payload = self.invoke(
            "--app-id", "1", "--installation-id", "2", bundle=_r1_bundle()
        )
        self.assertEqual(rc, 0, payload)
        permit = self.read_permit()
        self.assertEqual(permit["risk_class"], "R1")
        self.assertEqual(permit["authority_set_hash"], _HASH_A)
        self.assertEqual(permit["verification_digest"], _HASH_B)
        self.assertEqual(permit["artifact_digest"], _HASH_C)
        self.assertEqual(permit["app_id"], 1)
        self.assertEqual(permit["installation_id"], 2)

    def test_r1_permit_records_admission_and_quorum_digests(self) -> None:
        doc = _r1_bundle()
        self.invoke("--app-id", "1", "--installation-id", "2", bundle=doc)
        permit = self.read_permit()
        self.assertEqual(permit["admission_digest"], pi.digest(doc["admission"]))
        self.assertEqual(permit["admission_quorum_digest"], pi.digest(doc["admission_quorum"]))
        self.assertTrue(permit["admission_ok"])

    def test_lower_risk_case_is_normalized_before_decisions(self) -> None:
        doc = _bundle(" r0 ")
        rc, payload = self.invoke(bundle=doc)
        self.assertEqual(rc, 0, payload)
        self.assertEqual(self.read_permit()["risk_class"], " r0 ")

    def test_stdout_failure_payload_has_exactly_two_keys(self) -> None:
        _, payload = self.invoke(bundle=_bundle("R1"))
        self.assertEqual(set(payload), {"ok", "errors"})

    def test_stdout_success_payload_has_exactly_three_keys(self) -> None:
        _, payload = self.invoke(bundle=_bundle("R0"))
        self.assertEqual(set(payload), {"ok", "permit_id", "out"})

    def test_decision_receipt_digest_is_bound_and_required_when_requested(self) -> None:
        rc, payload = self.invoke(
            "--decision-receipt-digest", _HASH_A,
            "--require-decision-receipt",
            bundle=_bundle("R0"),
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(self.read_permit()["decision_receipt_digest"], _HASH_A)
        rc, payload = self.invoke(
            "--require-decision-receipt", bundle=_bundle("R0")
        )
        self.assertEqual(rc, 1)
        self.assertIn("decision_receipt_digest is required", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()
