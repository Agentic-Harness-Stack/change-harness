from __future__ import annotations

try:
    from tests.paths import repo_root, TESTS_ROOT
except ImportError:
    from paths import repo_root, TESTS_ROOT

import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "permit_issue.py"

# `python -m unittest tests.test_<name>` loads this module as part of the
# `tests` package, where `tests/` is not on sys.path. This bounded
# bootstrap lets the shared `helpers` module resolve in BOTH discovery
# and package-style runs (CI `test` job / `make runtime`). See #317 for
# the layering change that would remove it entirely.
sys.path.insert(0, str(TESTS_ROOT))
from helpers import make_bundle  # noqa: E402

GATES = """schema: change-harness/gates-lock/v0.1
epoch: 5
created_at: "2026-11-24T00:00:00Z"
pins:
  gate_scripts_digest: sha256:REPLACE
"""


class PermitIssueAuditTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.gates = self.root / "gates.lock"
        self.gates.write_text(GATES, encoding="utf-8")
        self.revocations = self.root / "revocations.json"
        self.revocations.write_text(
            json.dumps(
                {"schema": "change-harness/revocations/v0.1", "epoch": 0, "revoked": []}
            ),
            encoding="utf-8",
        )
        self.bundle_path = self.root / "evidence.json"
        self.out = self.root / "permit.json"

    def write_bundle(self, bundle: dict) -> None:
        self.bundle_path.write_text(json.dumps(bundle), encoding="utf-8")

    def issue(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--bundle",
                str(self.bundle_path),
                "--out",
                str(self.out),
                "--gates",
                str(self.gates),
                "--revocations",
                str(self.revocations),
                *extra,
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    def r0_bundle(self) -> dict:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R0"
        return bundle

    def r1_bundle(self) -> dict:
        bundle = make_bundle()
        bundle["policy"]["risk_class"] = "R1"
        bundle["admission"] = {
            "ok": True,
            "verification_passed": True,
            "authority_set_hash": "sha256:" + "a" * 64,
        }
        bundle["verification"] = {
            "passed": True,
            "risk": "R1",
            "report_digest": "sha256:" + "b" * 64,
            "artifact_digest": "sha256:" + "c" * 64,
        }
        bundle["admission_quorum"] = {
            "verdict_digest": "sha256:" + "d" * 64,
            "authority_set_hash": "sha256:" + "a" * 64,
            "attestation_set_digest": "sha256:" + "e" * 64,
            "registry_digest": "sha256:" + "f" * 64,
            "accepted_principals": ["reviewer-a"],
            "required_seats": 1,
        }
        return bundle

    def gates_digest(self) -> str:
        return "sha256:" + hashlib.sha256(self.gates.read_bytes()).hexdigest()

    def read_permit(self) -> dict:
        return json.loads(self.out.read_text(encoding="utf-8"))

    def test_gate_digest_and_epoch_come_from_the_gates_lock(self) -> None:
        self.write_bundle(self.r0_bundle())
        result = self.issue()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        permit = self.read_permit()
        self.assertEqual(permit["gate_digest"], self.gates_digest())
        self.assertEqual(permit["epoch"], 5)

    def test_non_r0_without_app_ids_is_refused(self) -> None:
        self.write_bundle(self.r1_bundle())
        result = self.issue()
        self.assertEqual(result.returncode, 1)
        self.assertIn("app_id", result.stdout)

    def test_non_r0_records_app_and_installation(self) -> None:
        self.write_bundle(self.r1_bundle())
        result = self.issue("--app-id", "321", "--installation-id", "654")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        permit = self.read_permit()
        self.assertEqual(permit["app_id"], 321)
        self.assertEqual(permit["installation_id"], 654)
        self.assertEqual(permit["epoch"], 5)
        self.assertEqual(permit["gate_digest"], self.gates_digest())

    def test_explicit_flags_override_the_gates_lock(self) -> None:
        self.write_bundle(self.r0_bundle())
        result = self.issue("--epoch", "9", "--gate-digest", "sha256:" + "d" * 64)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        permit = self.read_permit()
        self.assertEqual(permit["epoch"], 9)
        self.assertEqual(permit["gate_digest"], "sha256:" + "d" * 64)

    def test_revocation_digest_comes_from_the_list(self) -> None:
        from change_harness.verification.verify import digest

        self.write_bundle(self.r0_bundle())
        result = self.issue()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        document = json.loads(self.revocations.read_text(encoding="utf-8"))
        self.assertEqual(self.read_permit()["revocation_digest"], digest(document))

    def test_non_r0_without_a_revocation_list_is_refused(self) -> None:
        self.write_bundle(self.r1_bundle())
        result = self.issue("--revocations", str(self.root / "missing.json"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("revocation list is required", result.stdout)

    def test_malformed_revocation_entry_is_refused(self) -> None:
        self.revocations.write_text(
            json.dumps(
                {
                    "schema": "change-harness/revocations/v0.1",
                    "revoked": [{"key_id": "key-1"}],
                }
            ),
            encoding="utf-8",
        )
        self.write_bundle(self.r1_bundle())
        result = self.issue("--app-id", "1", "--installation-id", "2")
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing reason", result.stdout)

    def write_ledger(self, events: int) -> Path:
        text = ""
        for index in range(1, events + 1):
            event = {
                "schema": "change-harness/ledger-event/v0.1",
                "seq": index,
                "prev": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "type": "CONSUMED",
                "repo": "owner/repo",
                "pr": index,
                "permit_id": f"permit-{index}",
                "at": "2026-11-24T00:00:00Z",
            }
            text += json.dumps(event) + "\n"
        path = self.root / "events.jsonl"
        path.write_text(text, encoding="utf-8")
        return path

    def test_ledger_seq_is_derived_from_a_validated_ledger(self) -> None:
        self.write_bundle(self.r0_bundle())
        path = self.write_ledger(2)
        result = self.issue("--ledger-events", str(path))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_permit()["ledger_seq"], 3)

    def test_an_explicit_ledger_seq_must_match_the_ledger(self) -> None:
        self.write_bundle(self.r0_bundle())
        path = self.write_ledger(2)
        result = self.issue("--ledger-events", str(path), "--ledger-seq", "1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not match the next ledger position 3", result.stdout)

    def test_a_broken_ledger_is_refused(self) -> None:
        self.write_bundle(self.r0_bundle())
        path = self.write_ledger(2)
        broken = path.read_text(encoding="utf-8").replace('"seq": 2', '"seq": 9')
        path.write_text(broken, encoding="utf-8")
        result = self.issue("--ledger-events", str(path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("does not validate", result.stdout)

    def test_an_empty_ledger_predicts_the_first_sequence(self) -> None:
        self.write_bundle(self.r0_bundle())
        path = self.root / "events.jsonl"
        path.write_text("", encoding="utf-8")
        result = self.issue("--ledger-events", str(path))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_permit()["ledger_seq"], 1)

    def write_r1_pilot_registry(self) -> tuple[Path, Path, Path]:
        from change_harness.custody import registry as seat_registry

        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 0,
            "bindings": [
                {
                    "seat": "r1-reviewer",
                    "principal": "agent:r1-reviewer",
                    "vendor": "vendor-a",
                    "model_family": "model-a",
                    "framework": "framework-a",
                    "context": "context-a",
                    "key_id": "reviewer-key-1",
                }
            ],
        }
        signed = seat_registry.sign_registry(
            document,
            key_id="root-key-1",
            signer=lambda _payload: base64.b64encode(b"s" * 64).decode("ascii"),
        )
        registry_path = self.root / "seat-registry.json"
        registry_path.write_text(json.dumps(signed), encoding="utf-8")
        public_key = self.root / "registry.pub"
        public_key.write_text("fake-public-key", encoding="utf-8")
        cosign = self.root / "cosign"
        cosign.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        cosign.chmod(0o755)
        return registry_path, public_key, cosign

    def r1_pilot_args(self, *extra: str) -> tuple[str, ...]:
        registry_path, public_key, cosign = self.write_r1_pilot_registry()
        return (
            "--r1-pilot",
            "--changed-path",
            "tests/test_feature.py",
            "--changed-path",
            "docs/guide/feature.md",
            "--seat-registry",
            str(registry_path),
            "--seat-registry-public-key",
            str(public_key),
            "--reviewer-seat",
            "r1-reviewer",
            "--reviewer-key-id",
            "reviewer-key-1",
            "--candidate-tree-sha",
            "d" * 40,
            "--decision-receipt-digest",
            "sha256:" + "9" * 64,
            "--app-id",
            "321",
            "--installation-id",
            "654",
            "--cosign",
            str(cosign),
            *extra,
        )

    def test_r1_pilot_issues_candidate_tree_permit_with_registry_seat(self) -> None:
        self.write_bundle(self.r1_bundle())
        result = self.issue(*self.r1_pilot_args())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        permit = self.read_permit()
        self.assertEqual(permit["schema"], "change-harness/merge-permit/v0.2")
        self.assertEqual(permit["risk_class"], "R1")
        self.assertEqual(permit["candidate_tree_sha"], "d" * 40)
        self.assertEqual(permit["result_tree_sha"], "d" * 40)
        self.assertEqual(permit["decision_receipt_digest"], "sha256:" + "9" * 64)

    def test_r1_pilot_requires_verified_registry_signature(self) -> None:
        self.write_bundle(self.r1_bundle())
        registry_path, public_key, cosign = self.write_r1_pilot_registry()
        cosign.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        result = self.issue(
            "--r1-pilot",
            "--changed-path",
            "tests/test_feature.py",
            "--seat-registry",
            str(registry_path),
            "--seat-registry-public-key",
            str(public_key),
            "--reviewer-seat",
            "r1-reviewer",
            "--reviewer-key-id",
            "reviewer-key-1",
            "--candidate-tree-sha",
            "d" * 40,
            "--decision-receipt-digest",
            "sha256:" + "9" * 64,
            "--app-id",
            "321",
            "--installation-id",
            "654",
            "--cosign",
            str(cosign),
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("seat registry invalid", result.stdout)

    def test_r1_pilot_refuses_out_of_scope_paths(self) -> None:
        self.write_bundle(self.r1_bundle())
        result = self.issue(*self.r1_pilot_args("--changed-path", "src/change_harness/cli.py"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("out of scope", result.stdout)

    def test_r1_pilot_requires_explicit_inputs(self) -> None:
        self.write_bundle(self.r1_bundle())
        result = self.issue("--r1-pilot")
        self.assertEqual(result.returncode, 1)
        self.assertIn("--r1-pilot requires", result.stdout)

    def test_explicit_revocation_digest_does_not_require_the_file(self) -> None:
        self.write_bundle(self.r1_bundle())
        digest_value = "sha256:" + "e" * 64
        result = self.issue(
            "--app-id",
            "1",
            "--installation-id",
            "2",
            "--revocations",
            str(self.root / "missing.json"),
            "--revocation-digest",
            digest_value,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read_permit()["revocation_digest"], digest_value)


if __name__ == "__main__":
    unittest.main()
