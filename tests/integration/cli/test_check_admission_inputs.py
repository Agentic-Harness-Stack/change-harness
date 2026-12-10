from __future__ import annotations

try:
    from tests.paths import repo_root
except ImportError:
    from paths import repo_root

import base64
import contextlib
import hashlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO = repo_root()
SCRIPT = REPO / "scripts" / "check_admission_inputs.py"
SRC = REPO / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from change_harness.custody import registry as seat_registry  # noqa: E402
from change_harness.verification.attestation import Attestation  # noqa: E402
from change_harness.evidence.dsse import PAYLOAD_TYPE as DSSE_PAYLOAD_TYPE  # noqa: E402

BASE = "a" * 40
HEAD = "b" * 40
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
SIGNATURE = "c2lnbmF0dXJl"


def load_module():
    spec = importlib.util.spec_from_file_location("check_admission_inputs_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


def binding(
    seat: str = "primary_reviewer",
    principal: str = "agent:alpha",
    vendor: str = "vendor-a",
    model_family: str = "model-a",
    framework: str = "framework-a",
    context: str = "ctx-a",
    key_id: str | None = None,
) -> dict:
    return {
        "seat": seat,
        "principal": principal,
        "vendor": vendor,
        "model_family": model_family,
        "framework": framework,
        "context": context,
        "key_id": key_id or f"key-{principal.split(':')[-1]}",
    }


def attestation(**overrides: object) -> Attestation:
    values = {
        "attestation_id": "att-alpha",
        "change_id": "7",
        "repo": "owner/repo",
        "base_sha": BASE,
        "head_sha": HEAD,
        "seat": "primary_reviewer",
        "principal": "agent:alpha",
        "vendor": "vendor-a",
        "model_family": "model-a",
        "framework": "framework-a",
        "context": "ctx-a",
        "verdict": "APPROVE",
        "issued_at": "2026-11-24T11:00:00Z",
        "expires_at": "2026-11-24T13:00:00Z",
        "signature": SIGNATURE,
        "key_id": "key-alpha",
    }
    values.update(overrides)
    return Attestation(**values)


def accept(payload: bytes, signature: str) -> bool:
    return signature == SIGNATURE


def reject(payload: bytes, signature: str) -> bool:
    return False


class AdmissionInputsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.registry_path = self.root / "seat-registry.json"
        self.attestations_path = self.root / "attestations.json"

    def write_registry(self, *bindings: dict) -> None:
        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 1,
            "bindings": list(bindings),
        }
        signed = seat_registry.sign_registry(
            document,
            key_id="root-key",
            signer=lambda payload: SIGNATURE,
        )
        self.registry_path.write_text(json.dumps(signed), encoding="utf-8")

    def write_attestations(self, *items: Attestation) -> None:
        payload = [item.__dict__ for item in items]
        self.attestations_path.write_text(json.dumps(payload), encoding="utf-8")

    def cli_args(self, *extra: str, required_seats: int = 1) -> list[str]:
        return [
            "--seat-registry",
            str(self.registry_path),
            "--attestations",
            str(self.attestations_path),
            "--repo",
            "owner/repo",
            "--pr",
            "7",
            "--base",
            BASE,
            "--head",
            HEAD,
            "--required-seats",
            str(required_seats),
            "--public-key",
            str(self.root / "root.pem"),
            *extra,
        ]

    def run_cli(self, *extra: str, required_seats: int = 1) -> int:
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            return self.module.main(self.cli_args(*extra, required_seats=required_seats))

    def run_cli_json(self, *extra: str, required_seats: int = 1) -> tuple[int, dict]:
        stdout = io.StringIO()
        with (
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            status = self.module.main(
                self.cli_args(*extra, required_seats=required_seats)
            )
        return status, json.loads(stdout.getvalue())

    def evaluate(
        self,
        *,
        required_seats: int = 1,
        verifier=accept,
        review_policy=None,
        risk=None,
        **kwargs,
    ):
        return self.module.evaluate(
            registry_path=self.registry_path,
            attestations_path=self.attestations_path,
            repo="owner/repo",
            change_id="7",
            base_sha=BASE,
            head_sha=HEAD,
            required_seats=required_seats,
            review_policy=review_policy,
            risk=risk,
            registry_verifier=verifier,
            attestation_signature_verifier=lambda item: accept(
                self.module.canonical_attestation_bytes(item), item.signature
            ),
            now=NOW,
            **kwargs,
        )

    def policy(self, *, waivers: list[str] | None = None) -> dict:
        return {
            "schema": "change-harness/review-policy/v0.1",
            "allowed_seats": [
                "primary_reviewer",
                "adversarial_reviewer",
                "contracts_reviewer",
            ],
            "rules": {
                "R3": {
                    "required": 2,
                    "of": 3,
                    "waivers": waivers or [],
                }
            },
        }

    def test_missing_required_seats_without_a_policy_is_unusable(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        with self.assertRaises(self.module.InputError):
            self.evaluate(required_seats=None)

    def test_cli_without_required_seats_or_policy_is_exit_2(self) -> None:
        self.write_attestations(attestation())
        exit_code = self.module.main(
            [
                "--seat-registry",
                str(self.root / "missing.json"),
                "--attestations",
                str(self.attestations_path),
                "--repo",
                "owner/repo",
                "--pr",
                "7",
                "--base",
                BASE,
                "--head",
                HEAD,
                "--public-key",
                str(self.root / "root.pem"),
            ]
        )
        self.assertEqual(exit_code, 2)

    def test_three_seats_two_of_three_passes(self) -> None:
        self.write_registry(
            binding(),
            binding(seat="adversarial_reviewer", principal="agent:beta", vendor="vendor-b", model_family="model-b", framework="framework-b", context="ctx-b"),
            binding(seat="contracts_reviewer", principal="agent:gamma", vendor="vendor-c", framework="framework-c"),
        )
        self.write_attestations(attestation(), attestation(attestation_id="att-beta", seat="adversarial_reviewer", principal="agent:beta", vendor="vendor-b", model_family="model-b", framework="framework-b", context="ctx-b", key_id="key-beta"))
        result = self.evaluate(review_policy=self.policy(), risk="R3")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["required_seats"], 2)
        self.assertEqual(result["review_rule"]["of"], 3)

    def test_same_framework_needs_explicit_waiver(self) -> None:
        self.write_registry(
            binding(),
            binding(seat="adversarial_reviewer", principal="agent:beta", vendor="vendor-b", model_family="model-b", framework="framework-a", context="ctx-b"),
            binding(seat="contracts_reviewer", principal="agent:gamma", vendor="vendor-c", framework="framework-c"),
        )
        self.write_attestations(attestation(), attestation(attestation_id="att-beta", seat="adversarial_reviewer", principal="agent:beta", vendor="vendor-b", model_family="model-b", framework="framework-a", context="ctx-b", key_id="key-beta"))
        strict = self.evaluate(review_policy=self.policy(), risk="R3")
        self.assertFalse(strict["ok"])
        waived = self.evaluate(review_policy=self.policy(waivers=["framework"]), risk="R3")
        self.assertTrue(waived["ok"], waived)

    def test_single_registered_seat_passes(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        result = self.evaluate()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["accepted_principals"], ["agent:alpha"])
        self.assertEqual(result["missing_seats"], 0)
        self.assertTrue(result["registry"]["signature_verified"])
        self.assertEqual(result["registry"]["signature_key_id"], "root-key")
        self.assertTrue(result["authority_set_hash"].startswith("sha256:"))
        self.assertTrue(result["attestation_set_digest"].startswith("sha256:"))

    def test_shortfall_reports_missing_seats(self) -> None:
        self.write_registry(
            binding(),
            binding(seat="adversarial_reviewer", principal="agent:beta", vendor="vendor-b"),
        )
        self.write_attestations(attestation())
        result = self.evaluate(required_seats=2)
        self.assertFalse(result["ok"])
        self.assertEqual(result["missing_seats"], 1)

    def test_unregistered_principal_is_rejected(self) -> None:
        self.write_registry(binding(principal="agent:someone-else"))
        self.write_attestations(attestation())
        result = self.evaluate()
        self.assertFalse(result["ok"])
        self.assertTrue(result["rejections"])

    def test_author_like_registered_principal_counts(self) -> None:
        self.write_registry(binding(principal="author"))
        self.write_attestations(attestation(principal="author", key_id="key-author"))
        result = self.evaluate()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["accepted_principals"], ["author"])

    def test_author_is_excluded_and_quorum_fails(self) -> None:
        self.write_registry(binding(principal="author"))
        self.write_attestations(attestation(principal="author", key_id="key-author"))
        result = self.evaluate(authors=["author"])
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["accepted_principals"], [])
        self.assertEqual(result["author_excluded"], ["att-alpha"])
        self.assertEqual(result["missing_seats"], 1)
        self.assertIn(
            "AUTHOR_EXCLUDED",
            [item["code"] for item in result["rejections"]],
        )

    def test_github_author_principal_is_excluded(self) -> None:
        self.write_registry(binding(principal="github:octocat"))
        self.write_attestations(
            attestation(principal="github:octocat", key_id="key-octocat")
        )
        result = self.evaluate(authors=["github:octocat"])
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["accepted_principals"], [])
        self.assertEqual(result["author_excluded"], ["att-alpha"])
        self.assertIn(
            "AUTHOR_EXCLUDED",
            [item["code"] for item in result["rejections"]],
        )

    def test_github_author_alias_normalizes_only_the_login(self) -> None:
        self.write_registry(binding(principal="github:OctoCat"))
        self.write_attestations(
            attestation(principal="github:OctoCat", key_id="key-octocat")
        )
        result = self.evaluate(authors=["github:oCTOcat"])
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["accepted_principals"], [])
        self.assertEqual(result["author_excluded"], ["att-alpha"])
        details = [
            item["detail"]
            for item in result["rejections"]
            if item["code"] == "AUTHOR_EXCLUDED"
        ]
        self.assertEqual(details, ["principal matches author principal github:octocat"])

    def test_agent_author_alias_matches_exactly(self) -> None:
        self.write_registry(binding(principal="agent:alpha"))
        self.write_attestations(attestation(principal="agent:alpha"))
        result = self.evaluate(authors=["agent:alpha"])
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["accepted_principals"], [])
        self.assertEqual(result["author_excluded"], ["att-alpha"])

    def test_non_github_author_alias_is_case_sensitive(self) -> None:
        self.write_registry(binding(principal="agent:alpha"))
        self.write_attestations(attestation(principal="agent:alpha"))
        result = self.evaluate(authors=["agent:Alpha"])
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["accepted_principals"], ["agent:alpha"])
        self.assertEqual(result["author_excluded"], [])

    def test_repeated_authors_exclude_every_matching_principal(self) -> None:
        self.write_registry(
            binding(principal="agent:alpha"),
            binding(
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
            ),
            binding(
                seat="contracts_reviewer",
                principal="agent:gamma",
                vendor="vendor-c",
                model_family="model-c",
                framework="framework-c",
                context="ctx-c",
            ),
            binding(
                seat="observer",
                principal="agent:delta",
                vendor="vendor-d",
                model_family="model-d",
                framework="framework-d",
                context="ctx-d",
            ),
        )
        self.write_attestations(
            attestation(principal="agent:alpha"),
            attestation(
                attestation_id="att-beta",
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
                key_id="key-beta",
            ),
            attestation(
                attestation_id="att-gamma",
                seat="contracts_reviewer",
                principal="agent:gamma",
                vendor="vendor-c",
                model_family="model-c",
                framework="framework-c",
                context="ctx-c",
                key_id="key-gamma",
            ),
            attestation(
                attestation_id="att-delta",
                seat="observer",
                principal="agent:delta",
                vendor="vendor-d",
                model_family="model-d",
                framework="framework-d",
                context="ctx-d",
                key_id="key-delta",
            ),
        )
        result = self.evaluate(
            required_seats=2, authors=["agent:alpha", "agent:beta"]
        )
        self.assertTrue(result["ok"], result)
        self.assertEqual(
            result["accepted_principals"], ["agent:delta", "agent:gamma"]
        )
        self.assertEqual(result["author_excluded"], ["att-alpha", "att-beta"])
        details = [
            item["detail"]
            for item in result["rejections"]
            if item["code"] == "AUTHOR_EXCLUDED"
        ]
        self.assertEqual(
            details,
            [
                "principal matches author principal agent:alpha",
                "principal matches author principal agent:beta",
            ],
        )

    def test_author_with_only_one_other_reviewer_fails(self) -> None:
        self.write_registry(
            binding(principal="author"),
            binding(
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
            ),
        )
        self.write_attestations(
            attestation(principal="author", key_id="key-author"),
            attestation(
                attestation_id="att-beta",
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
                key_id="key-beta",
            ),
        )
        result = self.evaluate(required_seats=2, authors=["author"])
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["accepted_principals"], ["agent:beta"])
        self.assertEqual(result["author_excluded"], ["att-alpha"])
        self.assertEqual(result["missing_seats"], 1)

    def test_author_is_not_counted_with_two_other_reviewers(self) -> None:
        self.write_registry(
            binding(principal="author"),
            binding(
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
            ),
            binding(
                seat="contracts_reviewer",
                principal="agent:gamma",
                vendor="vendor-c",
                model_family="model-c",
                framework="framework-c",
                context="ctx-c",
            ),
        )
        self.write_attestations(
            attestation(principal="author", key_id="key-author"),
            attestation(
                attestation_id="att-beta",
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
                key_id="key-beta",
            ),
            attestation(
                attestation_id="att-gamma",
                seat="contracts_reviewer",
                principal="agent:gamma",
                vendor="vendor-c",
                model_family="model-c",
                framework="framework-c",
                context="ctx-c",
                key_id="key-gamma",
            ),
        )
        result = self.evaluate(required_seats=2, authors=["author"])
        self.assertTrue(result["ok"], result)
        self.assertEqual(
            result["accepted_principals"], ["agent:beta", "agent:gamma"]
        )
        self.assertEqual(result["author_excluded"], ["att-alpha"])

    def test_binding_mismatch_fails_closed(self) -> None:
        self.write_registry(binding())
        self.write_attestations(
            attestation(
                tree_sha="c" * 40,
                policy_digest="sha256:" + "1" * 64,
                evidence_bundle_digest="sha256:" + "2" * 64,
                grant_id="grant-1",
            )
        )
        wrong = {
            "tree_sha": "d" * 40,
            "policy_digest": "sha256:" + "3" * 64,
            "evidence_bundle_digest": "sha256:" + "4" * 64,
            "grant_id": "grant-2",
        }
        for name, value in wrong.items():
            with self.subTest(binding=name):
                result = self.evaluate(**{name: value})
                self.assertFalse(result["ok"], result)
                self.assertIn(
                    "BINDING_MISMATCH",
                    [item["code"] for item in result["rejections"]],
                )

    def test_provided_bindings_all_matching_pass(self) -> None:
        self.write_registry(binding())
        self.write_attestations(
            attestation(
                tree_sha="c" * 40,
                policy_digest="sha256:" + "1" * 64,
                evidence_bundle_digest="sha256:" + "2" * 64,
                grant_id="grant-1",
            )
        )
        result = self.evaluate(
            tree_sha="c" * 40,
            policy_digest="sha256:" + "1" * 64,
            evidence_bundle_digest="sha256:" + "2" * 64,
            grant_id="grant-1",
        )
        self.assertTrue(result["ok"], result)

    def test_binding_absent_when_required_fails_closed(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        required = {
            "tree_sha": "c" * 40,
            "policy_digest": "sha256:" + "1" * 64,
            "evidence_bundle_digest": "sha256:" + "2" * 64,
            "grant_id": "grant-1",
        }
        for name, value in required.items():
            with self.subTest(binding=name):
                result = self.evaluate(**{name: value})
                self.assertFalse(result["ok"], result)
                self.assertIn(
                    "BINDING_MISMATCH",
                    [item["code"] for item in result["rejections"]],
                )

    def test_attestation_ttl_over_limit_is_rejected(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        result = self.evaluate(max_attestation_ttl_seconds=3600)
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["ttl_rejected"], ["att-alpha"])
        self.assertEqual(result["accepted_principals"], [])
        self.assertIn(
            "TTL_EXCEEDED",
            [item["code"] for item in result["rejections"]],
        )

    def test_attestation_ttl_within_limit_counts(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        result = self.evaluate(max_attestation_ttl_seconds=7200)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["ttl_rejected"], [])

    def test_flags_absent_preserve_default_behavior(self) -> None:
        self.write_registry(binding(principal="author"))
        self.write_attestations(attestation(principal="author", key_id="key-author"))
        result = self.evaluate()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["accepted_principals"], ["author"])
        self.assertEqual(result["author_excluded"], [])
        self.assertEqual(result["ttl_rejected"], [])

    def test_registry_signature_must_verify(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        with self.assertRaises(seat_registry.SeatRegistryError):
            self.evaluate(verifier=reject)

    def test_expired_attestation_is_rejected(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        result = self.module.evaluate(
            registry_path=self.registry_path,
            attestations_path=self.attestations_path,
            repo="owner/repo",
            change_id="7",
            base_sha=BASE,
            head_sha=HEAD,
            required_seats=1,
            registry_verifier=accept,
            attestation_signature_verifier=lambda item: True,
            now=NOW + timedelta(days=30),
        )
        self.assertFalse(result["ok"])

    def test_load_attestations_requires_non_empty_array(self) -> None:
        self.attestations_path.write_text("[]", encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.module.load_attestations(self.attestations_path)

    def test_load_attestations_rejects_unknown_fields(self) -> None:
        payload = attestation().__dict__ | {"unexpected": True}
        self.attestations_path.write_text(json.dumps([payload]), encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.module.load_attestations(self.attestations_path)

    def test_attestation_set_digest_is_order_independent(self) -> None:
        alpha = attestation()
        beta = attestation(attestation_id="att-beta", seat="adversarial_reviewer", principal="agent:beta")
        first = self.module.attestation_set_digest([alpha, beta])
        second = self.module.attestation_set_digest([beta, alpha])
        self.assertEqual(first, second)
        self.assertNotEqual(first, self.module.attestation_set_digest([alpha]))

    def test_cli_reports_unreadable_registry_as_exit_2(self) -> None:
        self.write_attestations(attestation())
        exit_code = self.module.main(
            [
                "--seat-registry",
                str(self.root / "missing.json"),
                "--attestations",
                str(self.attestations_path),
                "--repo",
                "owner/repo",
                "--pr",
                "7",
                "--base",
                BASE,
                "--head",
                HEAD,
                "--required-seats",
                "1",
                "--public-key",
                str(self.root / "root.pem"),
            ]
        )
        self.assertEqual(exit_code, 2)

    def test_repeated_author_flags_exclude_every_principal(self) -> None:
        self.write_registry(
            binding(principal="agent:alpha"),
            binding(
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
            ),
            binding(
                seat="contracts_reviewer",
                principal="agent:gamma",
                vendor="vendor-c",
                model_family="model-c",
                framework="framework-c",
                context="ctx-c",
            ),
            binding(
                seat="observer",
                principal="agent:delta",
                vendor="vendor-d",
                model_family="model-d",
                framework="framework-d",
                context="ctx-d",
            ),
        )
        self.write_attestations(
            attestation(principal="agent:alpha"),
            attestation(
                attestation_id="att-beta",
                seat="adversarial_reviewer",
                principal="agent:beta",
                vendor="vendor-b",
                model_family="model-b",
                framework="framework-b",
                context="ctx-b",
                key_id="key-beta",
            ),
            attestation(
                attestation_id="att-gamma",
                seat="contracts_reviewer",
                principal="agent:gamma",
                vendor="vendor-c",
                model_family="model-c",
                framework="framework-c",
                context="ctx-c",
                key_id="key-gamma",
            ),
            attestation(
                attestation_id="att-delta",
                seat="observer",
                principal="agent:delta",
                vendor="vendor-d",
                model_family="model-d",
                framework="framework-d",
                context="ctx-d",
                key_id="key-delta",
            ),
        )
        with patch.object(self.module, "cosign_verifier", lambda *args, **kwargs: accept):
            status, verdict = self.run_cli_json(
                "--author",
                "agent:alpha",
                "--author",
                "agent:beta",
                "--now",
                NOW.isoformat(),
                required_seats=2,
            )
        self.assertEqual(status, 0)
        self.assertTrue(verdict["ok"], verdict)
        self.assertEqual(verdict["author_excluded"], ["att-alpha", "att-beta"])
        self.assertEqual(
            verdict["accepted_principals"], ["agent:delta", "agent:gamma"]
        )

    def test_missing_author_flag_value_exits_2(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        with self.assertRaises(SystemExit) as caught:
            self.run_cli("--author")
        self.assertEqual(caught.exception.code, 2)

    def test_malformed_hardening_flags_exit_2(self) -> None:
        self.write_registry(binding())
        self.write_attestations(attestation())
        cases = [
            ("--max-attestation-ttl-seconds", "0"),
            ("--max-attestation-ttl-seconds", "-5"),
            ("--max-attestation-ttl-seconds", "not-a-number"),
            ("--tree", "not-a-sha"),
            ("--policy-digest", "sha256:not-hex"),
            ("--evidence-digest", "md5:" + "a" * 64),
            ("--author", ""),
            ("--author", "   "),
            ("--author", "github:"),
            ("--author", "agent:alpha\x00"),
            ("--author", "agent:alpha\nagent:beta"),
            ("--grant-id", ""),
            (
                "--author",
                "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----",
            ),
            ("--author", "ghp_" + "a" * 36),
            ("--grant-id", "ghp_" + "a" * 36),
        ]
        for flag, value in cases:
            with self.subTest(flag=flag, value=value):
                try:
                    status = self.run_cli(flag, value)
                except SystemExit as exc:
                    status = exc.code
                self.assertEqual(status, 2)


class AgentKeyResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.keys = self.root / "agent-keys"
        self.keys.mkdir()
        self.registry_path = self.root / "seat-registry.json"
        self.attestations_path = self.root / "attestations.json"

    def write_key(self, name: str, payload: bytes) -> tuple[Path, str]:
        path = self.keys / name
        path.write_bytes(payload)
        return path, hashlib.sha256(payload).hexdigest()

    def write_registry(self, *bindings: dict) -> None:
        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 1,
            "bindings": list(bindings),
        }
        signed = seat_registry.sign_registry(
            document,
            key_id="root-key",
            signer=lambda payload: SIGNATURE,
        )
        self.registry_path.write_text(json.dumps(signed), encoding="utf-8")

    def test_keyring_maps_key_id_to_path(self) -> None:
        path, key_id = self.write_key("alpha.pub", b"-----BEGIN PUBLIC KEY-----\nAAAA\n-----END PUBLIC KEY-----\n")
        keyring = self.module.load_keyring(self.keys)
        self.assertEqual(keyring, {key_id: path})

    def test_keyring_rejects_private_material(self) -> None:
        (self.keys / "leak.pub").write_text("-----BEGIN PRIVATE KEY-----\nAAAA\n", encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.module.load_keyring(self.keys)

    def test_keyring_requires_public_keys(self) -> None:
        (self.keys / "notes.txt").write_text("not a key\n", encoding="utf-8")
        with self.assertRaises(self.module.InputError):
            self.module.load_keyring(self.keys)

    def test_per_seat_verifier_rejects_key_without_a_bound_public_key(self) -> None:
        registry = seat_registry.verify_registry(
            self._signed_registry(binding(key_id="unbound-key")),
            accept,
        )
        verifier = self.module.per_seat_attestation_verifier(
            registry,
            {},
            lambda path: accept,
        )
        self.assertFalse(verifier(attestation(key_id="unbound-key")))

    def test_per_seat_verifier_uses_the_bound_key(self) -> None:
        path, key_id = self.write_key("alpha.pub", b"alpha-key\n")
        registry = seat_registry.verify_registry(
            self._signed_registry(binding(key_id=key_id)),
            accept,
        )
        seen: list[Path] = []

        def verifier_for_key(key_path: Path):
            seen.append(key_path)
            return lambda payload, signature: signature == SIGNATURE

        verifier = self.module.per_seat_attestation_verifier(registry, {key_id: path}, verifier_for_key)
        self.assertTrue(verifier(attestation(key_id=key_id)))
        self.assertEqual(seen, [path])

    def test_evaluate_reports_per_agent_key_mode(self) -> None:
        path, key_id = self.write_key("alpha.pub", b"alpha-key\n")
        self.write_registry(binding(key_id=key_id))
        self.attestations_path.write_text(
            json.dumps([attestation(key_id=key_id).__dict__]), encoding="utf-8"
        )
        result = self.module.evaluate(
            registry_path=self.registry_path,
            attestations_path=self.attestations_path,
            repo="owner/repo",
            change_id="7",
            base_sha=BASE,
            head_sha=HEAD,
            required_seats=1,
            registry_verifier=accept,
            keyring={key_id: path},
            verifier_for_key=lambda key_path: (lambda payload, signature: signature == SIGNATURE),
            now=NOW,
        )
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["attestation_keys"], "per-agent")

    def _identity_binding(self, identity: str) -> dict:
        return {
            "seat": "primary_reviewer",
            "principal": "agent:alpha",
            "vendor": "vendor-a",
            "model_family": "model-a",
            "framework": "framework-a",
            "context": "ctx-a",
            "identity": identity,
        }

    def test_per_seat_verifier_uses_keyless_identity(self) -> None:
        identity = (
            "https://github.com/owner/repo/.github/workflows/review.yml@refs/heads/main"
        )
        registry = seat_registry.verify_registry(
            self._signed_registry(self._identity_binding(identity)), accept
        )
        captured: dict = {}

        class FakeKeyless:
            def __init__(self, expected_identity: str, **kwargs: object) -> None:
                captured["identity"] = expected_identity
                captured["kwargs"] = kwargs

            def verify(self, att: Attestation) -> bool:
                captured["attestation"] = att
                return True

        verifier = self.module.per_seat_attestation_verifier(
            registry,
            {},
            lambda path: accept,
            cosign="cosign-test",
            oidc_issuer="issuer-x",
        )
        keyless_att = attestation(
            identity=identity, key_id=None, bundle={"mediaType": "bundle"}
        )
        with patch.object(self.module, "KeylessVerifier", FakeKeyless):
            self.assertTrue(verifier(keyless_att))
        self.assertEqual(captured["identity"], identity)
        self.assertEqual(captured["kwargs"]["oidc_issuer"], "issuer-x")
        self.assertEqual(captured["kwargs"]["cosign"], "cosign-test")
        self.assertIs(captured["attestation"], keyless_att)

    def test_per_seat_verifier_keyless_failure_rejects(self) -> None:
        identity = (
            "https://github.com/owner/repo/.github/workflows/review.yml@refs/heads/main"
        )
        registry = seat_registry.verify_registry(
            self._signed_registry(self._identity_binding(identity)), accept
        )

        class FakeKeyless:
            def __init__(self, *_args: object, **_kwargs: object) -> None: ...

            def verify(self, _att: Attestation) -> bool:
                return False

        verifier = self.module.per_seat_attestation_verifier(
            registry, {}, lambda path: accept
        )
        keyless_att = attestation(
            identity=identity, key_id=None, bundle={"mediaType": "bundle"}
        )
        with patch.object(self.module, "KeylessVerifier", FakeKeyless):
            self.assertFalse(verifier(keyless_att))

    def _signed_registry(self, *bindings: dict) -> dict:
        document = {
            "schema": "change-harness/seat-registry/v0.1",
            "version": 1,
            "epoch": 1,
            "bindings": list(bindings),
        }
        return seat_registry.sign_registry(document, key_id="root-key", signer=lambda payload: SIGNATURE)


class DsseAttestationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = load_module()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.path = self.root / "attestations.json"

    def envelope(self, item: Attestation, **overrides: object) -> dict:
        payload = base64.b64encode(
            self.module.canonical_attestation_bytes(item)
        ).decode("ascii")
        envelope = {
            "payloadType": DSSE_PAYLOAD_TYPE,
            "payload": payload,
            "signatures": [{"keyid": "key-alpha", "sig": item.signature}],
        }
        envelope.update(overrides)
        return envelope

    def write(self, payload: object) -> None:
        self.path.write_text(json.dumps(payload), encoding="utf-8")

    def test_loads_an_envelope_and_keeps_the_signature(self) -> None:
        self.write([self.envelope(attestation())])
        items = self.module.load_attestations(self.path)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].signature, SIGNATURE)
        self.assertEqual(items[0].key_id, "key-alpha")

    def test_loads_a_bare_envelope_document(self) -> None:
        self.write(self.envelope(attestation()))
        items = self.module.load_attestations(self.path)
        self.assertEqual(len(items), 1)

    def test_rejects_an_envelope_with_two_signatures(self) -> None:
        envelope = self.envelope(attestation())
        envelope["signatures"] = envelope["signatures"] * 2
        self.write([envelope])
        with self.assertRaises(self.module.InputError):
            self.module.load_attestations(self.path)

    def test_rejects_an_unsupported_payload_type(self) -> None:
        self.write([self.envelope(attestation(), payloadType="application/json")])
        with self.assertRaises(self.module.InputError):
            self.module.load_attestations(self.path)

    def test_rejects_a_wrong_schema_discriminator(self) -> None:
        payload = dict(attestation().__dict__) | {"schema": "change-harness/attestation/v9"}
        self.write([payload])
        with self.assertRaises(self.module.InputError):
            self.module.load_attestations(self.path)

    def test_accepts_the_declared_schema(self) -> None:
        payload = dict(attestation().__dict__) | {"schema": "change-harness/attestation/v0.1"}
        self.write([payload])
        items = self.module.load_attestations(self.path)
        self.assertEqual(len(items), 1)

    def test_signed_bytes_are_dsse_pae(self) -> None:
        signed = self.module.signed_attestation_bytes(attestation())
        self.assertTrue(signed.startswith(b"DSSEv1 "))


if __name__ == "__main__":
    unittest.main()
